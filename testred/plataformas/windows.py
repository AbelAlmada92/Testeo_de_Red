"""Implementación para Windows (comandos ipconfig, route, netstat, netsh, PowerShell).

Las funciones 'parsear_*' solo interpretan texto: se prueban en tests/ con
salidas reales de los comandos, en español y en inglés.
"""

import csv
import ctypes
import ipaddress
import json
import os
import re
import sys
from pathlib import Path

from ..sistema import banda_normalizada, capturar, normalizar, numero

NOMBRE = "Windows"
ENTORNO = None  # los comandos se ejecutan con el idioma del sistema

AYUDA_TRAZA = ""
AYUDA_TRAZA_PERDIDAS = ""
AYUDA_NSLOOKUP = ""
AYUDA_WIFI = "Verifique que el equipo tenga adaptador Wi-Fi y el servicio WLAN activo."

MENSAJE_UBICACION = (
    "Windows requiere permiso de ubicación para listar redes Wi-Fi.\n"
    "Actívelo en: Configuración > Privacidad y seguridad > Ubicación "
    "(y permita el acceso a las aplicaciones de escritorio)."
)

PATRON_PERFIL_WIFI = re.compile(
    r"(?:Perfil de todos los usuarios|Perfil de usuario actual|All User Profile|Current User Profile)"
    r"\s*:\s*(.+)"
)
PATRON_CLAVE_WIFI = re.compile(r"(?:Contenido de la clave|Key Content)\s*:\s*(.+)")
PATRON_ARP = re.compile(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+(\S+)")

# Estados de netstat por si Windows los muestra traducidos.
ESTADOS_NETSTAT = {"ESCUCHANDO": "LISTENING", "ESTABLECIDO": "ESTABLISHED"}


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------

def comando_ping(destino, cantidad, espera_ms):
    return ["ping", "-n", str(cantidad), "-w", str(espera_ms), destino]


def comando_ping_continuo(destino):
    return ["ping", "-t", destino]


def comando_ping_mtu(destino, tamano):
    return ["ping", "-n", "1", "-f", "-l", str(tamano), "-w", "1500", destino]


def comandos_config_red():
    return [["ipconfig"]]


def comandos_config_completa():
    return [["ipconfig", "/all"]]


def comandos_rutas():
    return [["route", "print"]]


def comando_vecinos():
    return ["arp", "-a"]


def comando_traza(destino):
    return ["tracert", "-h", "30", destino]


def comando_traza_perdidas(destino):
    return ["pathping", destino]


def comando_nslookup(dominio):
    return ["nslookup", dominio]


def comando_cambiar_mtu(mtu):
    return f'netsh interface ipv4 set subinterface "Nombre de la interfaz" mtu={mtu} store=persistent'


# ---------------------------------------------------------------------------
# Gateway, máscara y DNS
# ---------------------------------------------------------------------------

def parsear_rutas(salida):
    """Puerta de enlace IPv4 predeterminada (la de menor métrica) de 'route print'."""
    candidatos = []
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) >= 3 and partes[0] == "0.0.0.0" and partes[1] == "0.0.0.0":
            try:
                ipaddress.IPv4Address(partes[2])
            except ValueError:
                continue  # "En vínculo" / "On-link"
            metrica = int(partes[4]) if len(partes) >= 5 and partes[4].isdigit() else 9999
            candidatos.append((metrica, partes[2]))
    return min(candidatos)[1] if candidatos else None


def obtener_gateway():
    _, salida = capturar(["route", "print", "-4", "0.0.0.0"])
    return parsear_rutas(salida)


def parsear_prefijo(salida, ip):
    """Prefijo (24, 16...) de la IP según la máscara que muestra 'ipconfig'."""
    lineas = salida.splitlines()
    for i, linea in enumerate(lineas):
        if re.search(rf":\s*{re.escape(ip)}(?!\d)", linea):
            for siguiente in lineas[i + 1:i + 3]:
                mascara = re.search(r":\s*(\d+\.\d+\.\d+\.\d+)\s*$", siguiente)
                if mascara:
                    try:
                        return ipaddress.IPv4Network(f"0.0.0.0/{mascara.group(1)}").prefixlen
                    except ValueError:
                        return None
            return None
    return None


def prefijo_de(ip):
    _, salida = capturar(["ipconfig"])
    return parsear_prefijo(salida, ip)


def parsear_dns(salida, ip):
    """Servidores DNS del adaptador que tiene la IP indicada ('ipconfig /all')."""
    servidores = []
    for bloque in re.split(r"\n(?=\S)", salida):  # cada adaptador empieza sin sangría
        if not ip or ip not in bloque:
            continue
        leyendo = False
        for linea in bloque.splitlines():
            clave = normalizar(linea.split(":", 1)[0]) if ":" in linea else ""
            if clave.startswith("servidores dns") or clave.startswith("dns servers"):
                leyendo = True
                candidato = linea.split(":", 1)[1].strip()
            elif leyendo and linea.strip() and " : " not in linea and ". :" not in linea:
                candidato = linea.strip()
            else:
                leyendo = False
                continue
            try:
                ipaddress.ip_address(candidato.split("%")[0])
                servidores.append(candidato)
            except ValueError:
                leyendo = False
        break
    return servidores


def obtener_dns_sistema(ip_local):
    _, salida = capturar(["ipconfig", "/all"])
    return parsear_dns(salida, ip_local)


def limpiar_cache_dns():
    codigo, _ = capturar(["ipconfig", "/flushdns"])
    return codigo == 0


# ---------------------------------------------------------------------------
# Conexiones y vecinos (ARP)
# ---------------------------------------------------------------------------

def parsear_netstat(salida):
    conexiones = []
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) == 5 and partes[0] == "TCP":
            conexiones.append({"proto": "TCP", "local": partes[1], "remota": partes[2],
                               "estado": ESTADOS_NETSTAT.get(partes[3], partes[3]),
                               "pid": partes[4], "proceso": "?"})
        elif len(partes) == 4 and partes[0] == "UDP":
            conexiones.append({"proto": "UDP", "local": partes[1], "remota": partes[2],
                               "estado": "", "pid": partes[3], "proceso": "?"})
    return conexiones


def parsear_tasklist(salida):
    """Diccionario PID -> nombre de proceso ('tasklist /fo csv /nh')."""
    procesos = {}
    for fila in csv.reader(salida.splitlines()):
        if len(fila) >= 2:
            procesos[fila[1]] = fila[0]
    return procesos


def leer_conexiones():
    """Lista de conexiones TCP/UDP o None si no se pudieron leer."""
    codigo, salida = capturar(["netstat", "-ano"])
    if codigo is None:
        return None
    conexiones = parsear_netstat(salida)
    _, salida = capturar(["tasklist", "/fo", "csv", "/nh"])
    procesos = parsear_tasklist(salida)
    for conexion in conexiones:
        conexion["proceso"] = procesos.get(conexion["pid"], "?")
    return conexiones


def parsear_arp(salida):
    """Tabla ARP como diccionario IP -> MAC (sin broadcast ni multicast)."""
    tabla = {}
    for ip, mac, _ in PATRON_ARP.findall(salida):
        mac = mac.upper()
        if mac == "FF-FF-FF-FF-FF-FF" or mac.startswith("01-00-5E"):
            continue
        tabla[ip] = mac
    return tabla


def leer_vecinos():
    _, salida = capturar(["arp", "-a"])
    return parsear_arp(salida)


# ---------------------------------------------------------------------------
# Wi-Fi
# ---------------------------------------------------------------------------

def parsear_netsh(salida):
    """Recorre las líneas 'Clave : valor' de netsh con la clave normalizada."""
    for linea in salida.splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            yield normalizar(clave), valor.strip()


def _campo(datos, *claves, defecto="-"):
    for clave in claves:
        if datos.get(clave):
            return datos[clave]
    return defecto


def parsear_interfaces_wifi(salida):
    """Interfaces de 'netsh wlan show interfaces' en formato común."""
    crudas = []
    for clave, valor in parsear_netsh(salida):
        if clave in ("nombre", "name"):
            crudas.append({})
        if crudas:
            crudas[-1].setdefault(clave, valor)

    interfaces = []
    for d in crudas:
        estado = _campo(d, "estado", "state")
        canal = numero(_campo(d, "canal", "channel", defecto=""))
        interfaces.append({
            "nombre": _campo(d, "nombre", "name"),
            "descripcion": _campo(d, "descripcion", "description"),
            "estado": estado,
            "conectado": normalizar(estado) in ("conectado", "connected"),
            "ssid": _campo(d, "ssid"),
            "bssid": _campo(d, "ap bssid", "bssid").lower(),
            "banda": banda_normalizada(_campo(d, "banda", "band", defecto=""), canal),
            "canal": canal,
            "radio": _campo(d, "tipo de radio", "radio type"),
            "seguridad": _campo(d, "autenticacion", "authentication"),
            "rx": _campo(d, "velocidad de recepcion (mbps)", "receive rate (mbps)"),
            "tx": _campo(d, "velocidad de transmision (mbps)", "transmit rate (mbps)"),
            "senal": numero(_campo(d, "senal", "signal", defecto="0")) or 0,
            "rssi": numero(_campo(d, "rssi", defecto="")),
        })
    return interfaces


def leer_wifi_actual():
    """Lista de interfaces Wi-Fi, o None si no hay Wi-Fi disponible."""
    codigo, salida = capturar(["netsh", "wlan", "show", "interfaces"])
    if codigo != 0:
        return None
    return parsear_interfaces_wifi(salida)


def parsear_redes_wifi(salida):
    """Redes de 'netsh wlan show networks mode=bssid' (una entrada por BSSID)."""
    redes = []
    actual = punto = None
    for clave, valor in parsear_netsh(salida):
        if re.fullmatch(r"ssid \d+", clave):
            actual = {"ssid": valor or "(oculta)", "seguridad": "-"}
            punto = None
        elif actual is None:
            continue
        elif clave in ("autenticacion", "authentication"):
            actual["seguridad"] = valor
        elif re.fullmatch(r"bssid \d+", clave):
            punto = {"ssid": actual["ssid"], "seguridad": actual["seguridad"],
                     "bssid": valor.lower(), "senal": 0, "canal": None, "banda_texto": ""}
            redes.append(punto)
        elif punto is not None:
            if clave in ("senal", "signal"):
                punto["senal"] = numero(valor) or 0
            elif clave in ("canal", "channel"):
                punto["canal"] = numero(valor)
            elif clave in ("banda", "band"):
                punto["banda_texto"] = valor
    for red in redes:
        red["banda"] = banda_normalizada(red.pop("banda_texto"), red["canal"])
    return redes


def escanear_wifi():
    """Devuelve (redes, mensaje de error o None)."""
    codigo, salida = capturar(["netsh", "wlan", "show", "networks", "mode=bssid"])
    redes = parsear_redes_wifi(salida)
    if redes:
        return redes, None
    texto = normalizar(salida)
    if "ubicacion" in texto or "location" in texto:
        return [], MENSAJE_UBICACION
    if codigo != 0:
        return [], "No se pudo consultar Wi-Fi. " + AYUDA_WIFI
    return [], None


def redes_guardadas():
    codigo, salida = capturar(["netsh", "wlan", "show", "profiles"])
    if codigo != 0:
        return None
    return [red.strip() for red in PATRON_PERFIL_WIFI.findall(salida)]


def contrasena_wifi(ssid):
    """Devuelve (contraseña o None, mensaje si no se pudo obtener)."""
    # Se pasa como texto (sin shell) para que netsh reciba name="SSID con espacios".
    codigo, salida = capturar(f'netsh wlan show profile name="{ssid}" key=clear')
    if codigo != 0:
        return None, f"Error obteniendo los datos de '{ssid}'."
    coincidencia = PATRON_CLAVE_WIFI.search(salida)
    if coincidencia:
        return coincidencia.group(1).strip(), None
    return None, (f"No se encontró contraseña para '{ssid}' "
                  "(red abierta, o ejecute el programa como administrador).")


# ---------------------------------------------------------------------------
# Adaptadores y MTU
# ---------------------------------------------------------------------------

def _powershell_json(script, timeout=60):
    comando = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script]
    codigo, salida = capturar(comando, timeout=timeout)
    if codigo != 0:
        return None
    try:
        return json.loads(salida)
    except json.JSONDecodeError:
        return None


def parsear_adaptadores(datos):
    adaptadores = datos.get("a") or []
    direcciones = datos.get("i") or []
    if isinstance(adaptadores, dict):
        adaptadores = [adaptadores]
    if isinstance(direcciones, dict):
        direcciones = [direcciones]

    estados = {"Up": "Conectado", "Disconnected": "Desconectado", "Disabled": "Deshabilitado",
               "Not Present": "No presente"}
    resultado = []
    for a in adaptadores:
        descripcion = a.get("InterfaceDescription") or "-"
        medio = a.get("MediaType") or ""
        if "bluetooth" in descripcion.lower():
            tipo = "Bluetooth"
        elif "802.11" in medio:
            tipo = "Wi-Fi"
        elif medio == "802.3":
            tipo = "Cableado"
        else:
            tipo = medio or "Otro"
        resultado.append({
            "nombre": a.get("Name") or "-",
            "descripcion": descripcion,
            "estado": estados.get(a.get("Status"), a.get("Status") or "-"),
            "conectado": a.get("Status") == "Up",
            "mac": a.get("MacAddress") or "-",
            "tipo": tipo,
            "velocidad": a.get("LinkSpeed") or "-",
            "ips": [f"{d['IPAddress']}/{d['PrefixLength']}" for d in direcciones
                    if d.get("InterfaceAlias") == a.get("Name")],
        })
    return resultado


def leer_adaptadores():
    datos = _powershell_json(
        "@{a=@(Get-NetAdapter | Select-Object Name,InterfaceDescription,Status,MacAddress,"
        "LinkSpeed,MediaType); i=@(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction "
        "SilentlyContinue | Select-Object InterfaceAlias,IPAddress,PrefixLength)} "
        "| ConvertTo-Json -Depth 3 -Compress"
    )
    return parsear_adaptadores(datos) if datos else None


def texto_mtu_interfaces():
    _, salida = capturar(["netsh", "interface", "ipv4", "show", "subinterfaces"])
    return salida.strip()


# ---------------------------------------------------------------------------
# Permisos, reparación y archivos
# ---------------------------------------------------------------------------

def es_administrador():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def relanzar_como_admin():
    """Abre el programa como administrador en una ventana nueva (pide confirmación UAC)."""
    # Se usa "-m testred" desde la carpeta del proyecto: funciona tanto si se abrió con
    # "python TestRed.py" como con "python -m testred".
    carpeta = Path(__file__).resolve().parents[2]
    parametros = "" if getattr(sys, "frozen", False) else "-m testred"
    try:
        resultado = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, parametros, str(carpeta), 1)
    except (AttributeError, OSError):
        return False
    return resultado > 32


def pasos_reparacion():
    """(nombre, comandos, requiere administrador, nota)"""
    return [
        ("Limpiar la caché DNS", [["ipconfig", "/flushdns"]], False, ""),
        ("Liberar y renovar la IP", [["ipconfig", "/release"], ["ipconfig", "/renew"]], True,
         "La conexión se cortará unos segundos."),
        ("Resetear Winsock", [["netsh", "winsock", "reset"]], True,
         "Requiere reiniciar el equipo."),
        ("Resetear la pila TCP/IP", [["netsh", "int", "ip", "reset"]], True,
         "Requiere reiniciar el equipo."),
    ]


def abrir_archivo(ruta):
    try:
        os.startfile(ruta)
        return True
    except OSError:
        return False
