"""Implementación para Linux (iproute2, ss, NetworkManager/nmcli y /proc, /sys).

Los comandos que se interpretan se ejecutan con LC_ALL=C para que la salida
esté siempre en inglés. Las funciones 'parsear_*' solo interpretan texto y se
prueban en tests/ con salidas reales.
"""

import ipaddress
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
from pathlib import Path

from ..sistema import banda_normalizada, capturar, numero

NOMBRE = "Linux"
ENTORNO = {"LC_ALL": "C", "LANG": "C"}

AYUDA_TRAZA = ("Esta herramienta necesita 'traceroute' o 'tracepath'.\n"
               "Instálelo con el gestor de paquetes, por ejemplo: sudo apt install traceroute")
AYUDA_TRAZA_PERDIDAS = ("Esta herramienta necesita 'mtr' (equivalente a pathping).\n"
                        "Instálelo con el gestor de paquetes, por ejemplo: sudo apt install mtr-tiny")
AYUDA_NSLOOKUP = ("Esta herramienta necesita 'nslookup', 'dig' o 'host'.\n"
                  "Instálelos con el gestor de paquetes, por ejemplo: sudo apt install dnsutils")
AYUDA_WIFI = "En Linux se necesita NetworkManager (comando 'nmcli') y un adaptador Wi-Fi."

CAMPOS_WIFI = "IN-USE,SSID,BSSID,CHAN,FREQ,RATE,SIGNAL,SECURITY"

ESTADOS_SS = {"LISTEN": "LISTENING", "ESTAB": "ESTABLISHED", "UNCONN": ""}


def _ejecutar(comando, timeout=60):
    return capturar(comando, timeout=timeout, entorno=ENTORNO)


def _leer(ruta):
    try:
        return Path(ruta).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _existe(comando):
    return shutil.which(comando) is not None


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------

def _segundos(milisegundos):
    return str(max(1, round(milisegundos / 1000)))


def comando_ping(destino, cantidad, espera_ms):
    return ["ping", "-c", str(cantidad), "-W", _segundos(espera_ms), destino]


def comando_ping_continuo(destino):
    return ["ping", destino]


def comando_ping_mtu(destino, tamano):
    return ["ping", "-c", "1", "-M", "do", "-s", str(tamano), "-W", "2", destino]


def comandos_config_red():
    return [["ip", "addr"]] if _existe("ip") else [["ifconfig"]]


def comandos_config_completa():
    comandos = [["ip", "addr"], ["ip", "route"]]
    if _existe("resolvectl"):
        comandos.append(["resolvectl", "status"])
    else:
        comandos.append(["cat", "/etc/resolv.conf"])
    if _existe("nmcli"):
        comandos.append(["nmcli", "device", "show"])
    return comandos


def comandos_rutas():
    return [["ip", "route"], ["ip", "-6", "route"]]


def comando_vecinos():
    return ["ip", "neigh"]


def comando_traza(destino):
    if _existe("traceroute"):
        return ["traceroute", "-m", "30", destino]
    if _existe("tracepath"):
        return ["tracepath", "-m", "30", destino]
    return None


def comando_traza_perdidas(destino):
    return ["mtr", "-r", "-w", "-c", "10", destino] if _existe("mtr") else None


def comando_nslookup(dominio):
    for programa in ("nslookup", "dig", "host"):
        if _existe(programa):
            return [programa, dominio]
    return None


def comando_cambiar_mtu(mtu):
    return f"sudo ip link set dev <interfaz> mtu {mtu}"


# ---------------------------------------------------------------------------
# Gateway, máscara y DNS
# ---------------------------------------------------------------------------

def parsear_proc_route(texto):
    """Puerta de enlace predeterminada (menor métrica) de /proc/net/route."""
    candidatos = []
    for linea in texto.splitlines()[1:]:
        partes = linea.split()
        if len(partes) < 7 or partes[1] != "00000000":
            continue
        try:
            banderas = int(partes[3], 16)
            if not banderas & 0x2:  # RTF_GATEWAY
                continue
            ip = socket.inet_ntoa(struct.pack("<L", int(partes[2], 16)))
            candidatos.append((int(partes[6]), ip))
        except (ValueError, struct.error):
            continue
    return min(candidatos)[1] if candidatos else None


def obtener_gateway():
    return parsear_proc_route(_leer("/proc/net/route"))


def parsear_ip_addr(salida):
    """'ip -o -4 addr show' -> {interfaz: [(ip, prefijo), ...]}"""
    resultado = {}
    for interfaz, ip, prefijo in re.findall(
            r"^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)/(\d+)", salida, re.MULTILINE):
        resultado.setdefault(interfaz, []).append((ip, int(prefijo)))
    return resultado


def prefijo_de(ip):
    _, salida = _ejecutar(["ip", "-o", "-4", "addr", "show"])
    for direcciones in parsear_ip_addr(salida).values():
        for direccion, prefijo in direcciones:
            if direccion == ip:
                return prefijo
    return None


def _es_ip(texto):
    try:
        ipaddress.ip_address(texto.split("%")[0])
        return True
    except ValueError:
        return False


def parsear_resolvectl(salida):
    """Servidores de 'resolvectl dns' (sin repetir, en orden)."""
    servidores = []
    for linea in salida.splitlines():
        if ":" not in linea:
            continue
        for candidato in linea.split(":", 1)[1].split():
            if _es_ip(candidato) and candidato not in servidores:
                servidores.append(candidato)
    return servidores


def parsear_resolv_conf(texto):
    return [partes[1] for partes in (linea.split() for linea in texto.splitlines())
            if len(partes) >= 2 and partes[0] == "nameserver" and _es_ip(partes[1])]


def obtener_dns_sistema(ip_local=None):
    if _existe("resolvectl"):
        codigo, salida = _ejecutar(["resolvectl", "dns"])
        servidores = parsear_resolvectl(salida) if codigo == 0 else []
        if servidores:
            return servidores
    return parsear_resolv_conf(_leer("/etc/resolv.conf"))


def limpiar_cache_dns():
    if not _existe("resolvectl"):
        return False
    codigo, _ = _ejecutar(["resolvectl", "flush-caches"])
    return codigo == 0


# ---------------------------------------------------------------------------
# Conexiones y vecinos (ARP)
# ---------------------------------------------------------------------------

def parsear_ss(salida):
    """Conexiones de 'ss -tuanp' en el mismo formato que netstat de Windows."""
    conexiones = []
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) < 6 or partes[0] not in ("tcp", "udp"):
            continue
        proto = partes[0].upper()
        estado = "" if proto == "UDP" else ESTADOS_SS.get(partes[1], partes[1].replace("-", "_"))
        proceso = " ".join(partes[6:])
        pid = re.search(r"pid=(\d+)", proceso)
        nombre = re.search(r'\(\("([^"]+)"', proceso)
        conexiones.append({
            "proto": proto, "local": partes[4], "remota": partes[5], "estado": estado,
            "pid": pid.group(1) if pid else "-",
            "proceso": nombre.group(1) if nombre else "?",
        })
    return conexiones


def leer_conexiones():
    codigo, salida = _ejecutar(["ss", "-tuanp"])
    if codigo is None:
        return None
    return parsear_ss(salida)


def parsear_proc_arp(texto):
    """/proc/net/arp -> {IP: MAC} (MAC en formato AA-BB-CC-DD-EE-FF)."""
    tabla = {}
    for linea in texto.splitlines()[1:]:
        partes = linea.split()
        if len(partes) < 4 or partes[2] == "0x0" or partes[3] == "00:00:00:00:00:00":
            continue
        mac = partes[3].upper().replace(":", "-")
        if mac == "FF-FF-FF-FF-FF-FF" or mac.startswith("01-00-5E"):
            continue
        tabla[partes[0]] = mac
    return tabla


def leer_vecinos():
    return parsear_proc_arp(_leer("/proc/net/arp"))


# ---------------------------------------------------------------------------
# Wi-Fi (NetworkManager)
# ---------------------------------------------------------------------------

def dividir_nmcli(linea):
    """Divide una línea de 'nmcli -t' por ':' respetando los '\\:' escapados."""
    return [campo.replace("\\:", ":").replace("\\\\", "\\")
            for campo in re.split(r"(?<!\\):", linea)]


def parsear_nmcli_wifi(salida):
    redes = []
    for linea in salida.splitlines():
        campos = dividir_nmcli(linea)
        if len(campos) < 8:
            continue
        en_uso, ssid, bssid, canal, frecuencia, velocidad, senal, seguridad = campos[:8]
        canal = numero(canal)
        redes.append({
            "en_uso": en_uso.strip() == "*",
            "ssid": ssid or "(oculta)",
            "bssid": bssid.lower(),
            "canal": canal,
            "banda": banda_normalizada("", canal, numero(frecuencia)),
            "senal": numero(senal) or 0,
            "seguridad": seguridad if seguridad and seguridad != "--" else "Abierta",
            "velocidad": numero(velocidad),
        })
    return redes


def parsear_nmcli_dispositivos(salida):
    """'nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device' -> lista de tuplas."""
    dispositivos = []
    for linea in salida.splitlines():
        campos = dividir_nmcli(linea)
        if len(campos) >= 4:
            dispositivos.append(tuple(campos[:4]))
    return dispositivos


def _lista_wifi():
    return _ejecutar(["nmcli", "-t", "-f", CAMPOS_WIFI, "device", "wifi", "list"], timeout=30)


def leer_wifi_actual():
    if not _existe("nmcli"):
        return None
    codigo, salida = _ejecutar(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    if codigo != 0:
        return None
    dispositivos = [d for d in parsear_nmcli_dispositivos(salida) if d[1] == "wifi"]
    if not dispositivos:
        return []

    _, salida = _lista_wifi()
    activa = next((r for r in parsear_nmcli_wifi(salida) if r["en_uso"]), None)

    interfaces = []
    for nombre, _, estado, _ in dispositivos:
        conectado = estado.startswith("connected")
        datos = {"nombre": nombre, "descripcion": _driver(nombre), "estado": estado,
                 "conectado": conectado, "ssid": "-", "bssid": "-", "banda": "-",
                 "canal": None, "radio": "-", "seguridad": "-", "rx": "-", "tx": "-",
                 "senal": 0, "rssi": None}
        if conectado and activa:
            datos.update(ssid=activa["ssid"], bssid=activa["bssid"], banda=activa["banda"],
                         canal=activa["canal"], seguridad=activa["seguridad"],
                         rx=str(activa["velocidad"] or "-"), senal=activa["senal"])
            if _existe("iw"):
                _, enlace = _ejecutar(["iw", "dev", nombre, "link"])
                rssi = re.search(r"signal:\s*(-?\d+)\s*dBm", enlace)
                datos["rssi"] = int(rssi.group(1)) if rssi else None
        interfaces.append(datos)
    return interfaces


def escanear_wifi():
    if not _existe("nmcli"):
        return [], AYUDA_WIFI
    codigo, salida = _lista_wifi()
    if codigo != 0:
        return [], "No se pudo consultar Wi-Fi. " + AYUDA_WIFI
    return parsear_nmcli_wifi(salida), None


def redes_guardadas():
    if not _existe("nmcli"):
        return None
    codigo, salida = _ejecutar(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    if codigo != 0:
        return None
    return [campos[0] for campos in map(dividir_nmcli, salida.splitlines())
            if len(campos) >= 2 and campos[1] == "802-11-wireless"]


def contrasena_wifi(ssid):
    codigo, salida = _ejecutar(["nmcli", "-s", "-g", "802-11-wireless-security.psk",
                                "connection", "show", "id", ssid])
    clave = salida.strip() if codigo == 0 else ""
    if clave:
        return clave, None
    return None, (f"No se encontró contraseña para '{ssid}' "
                  "(red abierta, o ejecute el programa con sudo).")


# ---------------------------------------------------------------------------
# Adaptadores y MTU (/sys/class/net)
# ---------------------------------------------------------------------------

def _driver(interfaz):
    try:
        return os.path.basename(os.readlink(f"/sys/class/net/{interfaz}/device/driver"))
    except OSError:
        return "-"


def leer_adaptadores():
    base = Path("/sys/class/net")
    if not base.is_dir():
        return None
    _, salida = _ejecutar(["ip", "-o", "-4", "addr", "show"])
    direcciones = parsear_ip_addr(salida)

    estados = {"up": "Conectado", "down": "Desconectado", "dormant": "Inactivo",
               "unknown": "Desconocido"}
    adaptadores = []
    for carpeta in sorted(base.iterdir()):
        nombre = carpeta.name
        if nombre == "lo":
            continue
        estado = _leer(carpeta / "operstate")
        if (carpeta / "wireless").exists() or (carpeta / "phy80211").exists():
            tipo = "Wi-Fi"
        elif (carpeta / "device").exists():
            tipo = "Cableado"
        else:
            tipo = "Virtual"
        velocidad = _leer(carpeta / "speed")
        ips = [f"{ip}/{prefijo}" for ip, prefijo in direcciones.get(nombre, [])]
        adaptadores.append({
            "nombre": nombre,
            "descripcion": _driver(nombre),
            "estado": estados.get(estado, estado or "-"),
            "conectado": estado == "up" or (estado == "unknown" and bool(ips)),
            "mac": (_leer(carpeta / "address") or "-").upper().replace(":", "-"),
            "tipo": tipo,
            "velocidad": f"{velocidad} Mbps" if velocidad.isdigit() and int(velocidad) > 0 else "-",
            "ips": ips,
        })
    return adaptadores


def texto_mtu_interfaces():
    base = Path("/sys/class/net")
    if not base.is_dir():
        return ""
    lineas = [f"{'Interfaz':<20}MTU", "-" * 28]
    for carpeta in sorted(base.iterdir()):
        lineas.append(f"{carpeta.name:<20}{_leer(carpeta / 'mtu') or '-'}")
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Permisos, reparación y archivos
# ---------------------------------------------------------------------------

def es_administrador():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def relanzar_como_admin():
    """Reinicia el programa con sudo en la misma terminal (pide la contraseña)."""
    if not _existe("sudo"):
        return False
    argumentos = [sys.executable]
    if not getattr(sys, "frozen", False):
        # "-m testred" desde la carpeta del proyecto sirve para ambas formas de abrirlo.
        os.chdir(Path(__file__).resolve().parents[2])
        argumentos += ["-m", "testred"]
    try:
        os.execvp("sudo", ["sudo", *argumentos])  # reemplaza el proceso actual
    except OSError:
        return False
    return True


def pasos_reparacion():
    """(nombre, comandos, requiere administrador, nota)"""
    pasos = []
    if _existe("resolvectl"):
        pasos.append(("Limpiar la caché DNS", [["resolvectl", "flush-caches"]], False, ""))
    if _existe("nmcli"):
        pasos.append(("Reiniciar la red (NetworkManager)",
                      [["nmcli", "networking", "off"], ["nmcli", "networking", "on"]], False,
                      "La conexión se cortará unos segundos."))
    if _existe("systemctl"):
        pasos.append(("Reiniciar el servicio NetworkManager",
                      [["systemctl", "restart", "NetworkManager"]], True,
                      "La conexión se cortará unos segundos."))
    return pasos


def abrir_archivo(ruta):
    if not _existe("xdg-open"):
        return False
    try:
        subprocess.Popen(["xdg-open", str(ruta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True
