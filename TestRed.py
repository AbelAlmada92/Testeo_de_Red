"""
TESTEO DE RED - Herramienta de diagnóstico de red para Windows.

Requisitos:
    pip install -r requirements.txt

Uso:
    python TestRed.py
"""

import csv
import ctypes
import html
import io
import ipaddress
import json
import os
import platform
import random
import re
import socket
import ssl
import struct
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from colorama import Fore, Style, init

init(autoreset=True)

# speedtest-cli inspecciona la consola al importarse: se importa al inicio, con la
# consola real, para que no falle si después se redirige la salida (informe completo).
try:
    import speedtest
except ImportError:
    speedtest = None

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

VERSION = "2.0"

DESTINO_INTERNET = "8.8.8.8"

CARPETA_BASE = Path(__file__).resolve().parent
CARPETA_REGISTROS = CARPETA_BASE / "registros"
CARPETA_INFORMES = CARPETA_BASE / "informes"
CARPETA_DATOS = CARPETA_BASE / "datos"

DOMINIOS_DNS = [
    "www.google.com",
    "www.cloudflare.com",
    "www.microsoft.com",
    "www.amazon.com",
    "www.wikipedia.org",
]

SERVIDORES_DNS_PUBLICOS = [
    ("Google", "8.8.8.8"),
    ("Cloudflare", "1.1.1.1"),
    ("Quad9", "9.9.9.9"),
    ("OpenDNS", "208.67.222.222"),
]

PUERTOS_SENSIBLES = {
    "21": "FTP",
    "23": "Telnet",
    "445": "SMB (archivos compartidos)",
    "3389": "Escritorio remoto (RDP)",
    "5900": "VNC",
}

# Los 100 puertos TCP más habituales para el escaneo rápido.
PUERTOS_COMUNES = [
    20, 21, 22, 23, 25, 53, 69, 80, 81, 88, 110, 111, 119, 123, 135, 137, 138, 139,
    143, 161, 162, 179, 389, 443, 445, 465, 500, 514, 515, 548, 554, 587, 631, 636,
    873, 902, 990, 993, 995, 1080, 1194, 1433, 1434, 1521, 1701, 1723, 1883, 1900,
    2049, 2082, 2083, 2181, 2375, 2376, 3000, 3128, 3268, 3306, 3389, 3478, 4443,
    4500, 5000, 5001, 5060, 5061, 5222, 5353, 5432, 5631, 5672, 5900, 5901, 5985,
    5986, 6379, 6443, 7001, 7070, 8000, 8008, 8080, 8081, 8086, 8088, 8443, 8888,
    9000, 9090, 9100, 9200, 9443, 10000, 11211, 27017, 32400, 37777, 49152, 50000,
]

NOMBRES_PUERTOS = {
    554: "RTSP (cámaras)", 1433: "SQL Server", 1883: "MQTT", 2375: "Docker",
    3306: "MySQL", 3389: "Escritorio remoto (RDP)", 5432: "PostgreSQL",
    5900: "VNC", 5985: "WinRM", 5986: "WinRM (HTTPS)", 6379: "Redis",
    8080: "HTTP alternativo", 8443: "HTTPS alternativo", 9100: "Impresora (RAW)",
    27017: "MongoDB", 32400: "Plex", 37777: "DVR / cámaras",
}

UMBRAL_ESTABLISHED = 100      # conexiones establecidas totales
UMBRAL_ESPERA = 50            # conexiones en CLOSE_WAIT / TIME_WAIT
UMBRAL_POR_PROCESO = 50       # conexiones establecidas de un mismo proceso

URL_FABRICANTES = "https://standards-oui.ieee.org/oui/oui.csv"
ARCHIVO_FABRICANTES = CARPETA_DATOS / "oui.csv"

# IP o dominio: letras, números, puntos, guiones y ":" (IPv6). No puede empezar con "-".
PATRON_DESTINO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-:]*$")

# Tiempo de respuesta del ping, en español o inglés: "tiempo=12ms", "time<1ms".
# Windows en español escribe "tiempo<1m" (sin la "s") cuando es menor a 1 ms.
PATRON_TIEMPO_PING = re.compile(r"(?:tiempo|time)\s*[=<]\s*(\d+)\s*ms?\b", re.IGNORECASE)

# Etiquetas de netsh en español o inglés.
PATRON_PERFIL_WIFI = re.compile(
    r"(?:Perfil de todos los usuarios|Perfil de usuario actual|All User Profile|Current User Profile)"
    r"\s*:\s*(.+)"
)
PATRON_CLAVE_WIFI = re.compile(r"(?:Contenido de la clave|Key Content)\s*:\s*(.+)")

# Línea de la tabla ARP: IP, MAC y tipo.
PATRON_ARP = re.compile(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+(\S+)")

# Códigos de color ANSI (para limpiar los informes).
PATRON_ANSI = re.compile(r"\x1b\[([0-9;]*)m")

# Estados de netstat por si Windows los muestra traducidos.
ESTADOS_NETSTAT = {
    "ESCUCHANDO": "LISTENING",
    "ESTABLECIDO": "ESTABLISHED",
}


# ---------------------------------------------------------------------------
# Utilidades de salida por pantalla
# ---------------------------------------------------------------------------

def ok(mensaje):
    print(Fore.GREEN + mensaje)


def aviso(mensaje):
    print(Fore.YELLOW + mensaje)


def error(mensaje):
    print(Fore.RED + mensaje)


def titulo(mensaje):
    print(Fore.CYAN + Style.BRIGHT + f"\n=== {mensaje} ===\n")


def barra(porcentaje, ancho=10):
    llenos = max(0, min(ancho, round(porcentaje / 100 * ancho)))
    return "█" * llenos + "░" * (ancho - llenos)


# ---------------------------------------------------------------------------
# Utilidades para ejecutar comandos
# ---------------------------------------------------------------------------

def decodificar(datos):
    """Algunos comandos (netsh, PowerShell) responden en UTF-8 y otros (ping,
    ipconfig) en la página de códigos de la consola: se prueban ambos."""
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        return datos.decode("oem", errors="replace")


def capturar(comando, timeout=60):
    """Ejecuta un comando sin shell y devuelve (codigo, salida).

    codigo es None si el comando no se pudo ejecutar.
    """
    try:
        resultado = subprocess.run(comando, capture_output=True, timeout=timeout)
        return resultado.returncode, decodificar(resultado.stdout) + decodificar(resultado.stderr)
    except FileNotFoundError:
        nombre = comando[0] if isinstance(comando, list) else comando.split()[0]
        return None, f"Comando no encontrado: {nombre}"
    except subprocess.TimeoutExpired:
        return None, "Tiempo de espera agotado."


def mostrar(comando):
    """Ejecuta un comando mostrando su salida en vivo. Ctrl+C lo detiene."""
    try:
        return subprocess.run(comando).returncode
    except FileNotFoundError:
        error(f"Comando no encontrado: {comando[0]}")
    except KeyboardInterrupt:
        aviso("\nComando detenido por el usuario.")
    return None


def powershell_json(script, timeout=60):
    """Ejecuta un script de PowerShell que devuelve JSON y lo convierte a Python."""
    comando = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script]
    codigo, salida = capturar(comando, timeout=timeout)
    if codigo != 0:
        return None
    try:
        return json.loads(salida)
    except json.JSONDecodeError:
        return None


def es_administrador():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def normalizar(texto):
    """'Señal ' -> 'senal' (sin acentos, minúsculas y espacios simples)."""
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().lower()


def numero(texto):
    coincidencia = re.search(r"-?\d+", texto or "")
    return int(coincidencia.group()) if coincidencia else None


# ---------------------------------------------------------------------------
# Utilidades de entrada de datos
# ---------------------------------------------------------------------------

def pedir_destino(mensaje="Ingrese IP o dominio", por_defecto=None):
    sufijo = f" [Enter = {por_defecto}]" if por_defecto else ""
    while True:
        valor = input(f"{mensaje}{sufijo}: ").strip()
        if not valor and por_defecto:
            return por_defecto
        if PATRON_DESTINO.match(valor) and len(valor) <= 253:
            return valor
        error("Destino inválido. Use una IP (ej: 8.8.8.8) o un dominio (ej: google.com).")


def pedir_puerto():
    while True:
        valor = input("Ingrese puerto (1-65535): ").strip()
        if valor.isdigit() and 1 <= int(valor) <= 65535:
            return int(valor)
        error("Puerto inválido. Debe ser un número entre 1 y 65535.")


def pedir_numero(mensaje, minimo, maximo, por_defecto):
    while True:
        valor = input(f"{mensaje} ({minimo}-{maximo}) [Enter = {por_defecto}]: ").strip()
        if not valor:
            return por_defecto
        if valor.isdigit() and minimo <= int(valor) <= maximo:
            return int(valor)
        error(f"Valor inválido. Debe ser un número entre {minimo} y {maximo}.")


def confirmar(pregunta):
    return input(f"{pregunta} (s/N): ").strip().lower() in ("s", "si", "sí", "y", "yes")


def pedir_rango_puertos():
    """Devuelve la lista de puertos a escanear."""
    while True:
        valor = input("Puertos [Enter = 100 más comunes | rango, ej: 1-1024 | lista, ej: 22,80,443]: ")
        valor = valor.replace(" ", "")
        if not valor:
            return PUERTOS_COMUNES
        try:
            puertos = set()
            for parte in valor.split(","):
                if "-" in parte:
                    desde, hasta = (int(x) for x in parte.split("-", 1))
                    puertos.update(range(desde, hasta + 1))
                else:
                    puertos.add(int(parte))
            if puertos and min(puertos) >= 1 and max(puertos) <= 65535:
                return sorted(puertos)
        except ValueError:
            pass
        error("Formato inválido. Los puertos deben estar entre 1 y 65535.")


def pedir_url():
    while True:
        valor = input("Ingrese sitio web [Enter = https://www.google.com]: ").strip()
        valor = valor or "https://www.google.com"
        if "://" not in valor:
            valor = "https://" + valor
        try:
            partes = urllib.parse.urlsplit(valor)
            partes.port  # valida el puerto si lo hay
        except ValueError:
            partes = None
        if (partes and partes.scheme in ("http", "https") and partes.hostname
                and PATRON_DESTINO.match(partes.hostname)):
            return valor
        error("Dirección inválida. Ejemplo: www.google.com o https://www.google.com")


def pedir_red():
    defecto = obtener_red_local()
    sufijo = f" [Enter = {defecto}]" if defecto else ""
    while True:
        valor = input(f"Ingrese IP/prefijo (ej: 192.168.1.10/24) o IP y máscara{sufijo}: ").strip()
        if not valor and defecto:
            return defecto
        valor = re.sub(r"\s+", "/", valor)
        if valor and "/" not in valor:
            aviso("No indicó prefijo: se usa /24.")
            valor += "/24"
        try:
            return ipaddress.ip_interface(valor)
        except ValueError:
            error("Valor inválido. Ejemplos: 192.168.1.10/24 | 10.0.0.5 255.255.0.0")


def pedir_mac():
    while True:
        valor = input("Ingrese la MAC del equipo (ej: AA-BB-CC-DD-EE-FF): ").strip()
        limpio = re.sub(r"[-:. ]", "", valor)
        if re.fullmatch(r"[0-9A-Fa-f]{12}", limpio):
            return limpio.upper()
        error("MAC inválida. Debe tener 12 dígitos hexadecimales.")


# ---------------------------------------------------------------------------
# Funciones de red reutilizables
# ---------------------------------------------------------------------------

def medir_ping(destino, cantidad=4, espera_ms=2000):
    """Hace ping y devuelve (lista de tiempos en ms, salida completa)."""
    _, salida = capturar(
        ["ping", "-n", str(cantidad), "-w", str(espera_ms), destino],
        timeout=cantidad * (espera_ms / 1000 + 1) + 10,
    )
    tiempos = [int(t) for t in PATRON_TIEMPO_PING.findall(salida)]
    return tiempos, salida


def resumen_ping(destino, cantidad=4, mostrar_salida=True):
    """Hace ping, muestra estadísticas y devuelve (promedio_ms, perdida_%) o None."""
    print(f"Ping a {destino} ({cantidad} paquetes)...")
    tiempos, salida = medir_ping(destino, cantidad)

    if mostrar_salida:
        print(salida.strip())

    if not tiempos:
        error(f"\nSin respuesta de {destino}.")
        return None

    perdida = (cantidad - len(tiempos)) / cantidad * 100
    promedio = sum(tiempos) / len(tiempos)
    jitter = (
        sum(abs(a - b) for a, b in zip(tiempos, tiempos[1:])) / (len(tiempos) - 1)
        if len(tiempos) > 1 else 0
    )

    print(f"\nRecibidos: {len(tiempos)}/{cantidad} | Pérdida: {perdida:.0f}%")
    print(f"Mínimo: {min(tiempos)} ms | Máximo: {max(tiempos)} ms | "
          f"Promedio: {promedio:.1f} ms | Jitter: {jitter:.1f} ms")

    if perdida > 0:
        aviso(f"Atención: se perdió el {perdida:.0f}% de los paquetes.")
    return promedio, perdida


def calificar(ms, bueno, aceptable, nombre="Latencia"):
    """Muestra la latencia en verde, amarillo o rojo según los umbrales."""
    if ms <= bueno:
        ok(f"{nombre}: NORMAL ({ms:.1f} ms)")
    elif ms <= aceptable:
        aviso(f"{nombre}: ALTA ({ms:.1f} ms)")
    else:
        error(f"{nombre}: MUY ALTA ({ms:.1f} ms)")


def obtener_ip_local():
    """IP de la interfaz que sale a internet (no envía datos)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((DESTINO_INTERNET, 80))
            return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None


def obtener_red_local():
    """IP local con su máscara, por ejemplo 192.168.100.63/24."""
    ip = obtener_ip_local()
    if not ip:
        return None

    prefijo = 24
    _, salida = capturar(["ipconfig"])
    lineas = salida.splitlines()
    for i, linea in enumerate(lineas):
        if re.search(rf":\s*{re.escape(ip)}(?!\d)", linea):
            for siguiente in lineas[i + 1:i + 3]:
                mascara = re.search(r":\s*(\d+\.\d+\.\d+\.\d+)\s*$", siguiente)
                if mascara:
                    try:
                        prefijo = ipaddress.IPv4Network(f"0.0.0.0/{mascara.group(1)}").prefixlen
                    except ValueError:
                        pass
                    break
            break
    return ipaddress.IPv4Interface(f"{ip}/{prefijo}")


def obtener_gateway():
    """Puerta de enlace IPv4 predeterminada (la de menor métrica)."""
    _, salida = capturar(["route", "print", "-4", "0.0.0.0"])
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


def obtener_dns_sistema():
    """Servidores DNS configurados en el adaptador que sale a internet."""
    ip = obtener_ip_local()
    _, salida = capturar(["ipconfig", "/all"])
    servidores = []

    # Cada adaptador empieza en una línea sin sangría.
    for bloque in re.split(r"\n(?=\S)", salida):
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


def consulta_dns(servidor, dominio, timeout=2.0):
    """Consulta DNS tipo A directa al servidor (sin caché de Windows).

    Devuelve el tiempo de respuesta en ms o None si falla.
    """
    identificador = random.randint(0, 0xFFFF)
    cabecera = struct.pack(">HHHHHH", identificador, 0x0100, 1, 0, 0, 0)
    pregunta = b"".join(bytes([len(parte)]) + parte.encode("ascii")
                        for parte in dominio.rstrip(".").split("."))
    pregunta += b"\x00" + struct.pack(">HH", 1, 1)

    try:
        familia, _, _, _, direccion = socket.getaddrinfo(servidor, 53, type=socket.SOCK_DGRAM)[0]
        with socket.socket(familia, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            inicio = time.perf_counter()
            s.sendto(cabecera + pregunta, direccion)
            while True:
                datos, _ = s.recvfrom(4096)
                if len(datos) >= 12 and struct.unpack(">H", datos[:2])[0] == identificador:
                    break
            ms = (time.perf_counter() - inicio) * 1000
    except OSError:
        return None

    codigo_respuesta = datos[3] & 0x0F
    return ms if codigo_respuesta == 0 else None


def leer_netstat():
    """Devuelve la lista de conexiones de 'netstat -ano' como diccionarios."""
    codigo, salida = capturar(["netstat", "-ano"])
    if codigo is None:
        error(salida)
        return []

    conexiones = []
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) == 5 and partes[0] == "TCP":
            estado = ESTADOS_NETSTAT.get(partes[3], partes[3])
            conexiones.append({"proto": "TCP", "local": partes[1], "remota": partes[2],
                               "estado": estado, "pid": partes[4]})
        elif len(partes) == 4 and partes[0] == "UDP":
            conexiones.append({"proto": "UDP", "local": partes[1], "remota": partes[2],
                               "estado": "", "pid": partes[3]})
    return conexiones


def leer_arp():
    """Tabla ARP como diccionario IP -> MAC (sin broadcast ni multicast)."""
    _, salida = capturar(["arp", "-a"])
    tabla = {}
    for ip, mac, _ in PATRON_ARP.findall(salida):
        mac = mac.upper()
        if mac == "FF-FF-FF-FF-FF-FF" or mac.startswith("01-00-5E"):
            continue
        tabla[ip] = mac
    return tabla


def puerto_de(direccion):
    """'0.0.0.0:135' o '[::]:135' -> '135'."""
    return direccion.rsplit(":", 1)[-1]


def nombre_puerto(puerto):
    if puerto in NOMBRES_PUERTOS:
        return NOMBRES_PUERTOS[puerto]
    try:
        return socket.getservbyport(puerto, "tcp").upper()
    except OSError:
        return ""


def obtener_procesos():
    """Diccionario PID -> nombre de proceso."""
    _, salida = capturar(["tasklist", "/fo", "csv", "/nh"])
    procesos = {}
    for fila in csv.reader(salida.splitlines()):
        if len(fila) >= 2:
            procesos[fila[1]] = fila[0]
    return procesos


def parsear_netsh(salida):
    """Recorre las líneas 'Clave : valor' de netsh con la clave normalizada."""
    for linea in salida.splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            yield normalizar(clave), valor.strip()


def campo(datos, *claves, defecto="-"):
    for clave in claves:
        if datos.get(clave):
            return datos[clave]
    return defecto


def leer_interfaces_wifi():
    """Lista de interfaces Wi-Fi (dict) o None si no hay Wi-Fi disponible."""
    codigo, salida = capturar(["netsh", "wlan", "show", "interfaces"])
    if codigo != 0:
        return None
    interfaces = []
    for clave, valor in parsear_netsh(salida):
        if clave in ("nombre", "name"):
            interfaces.append({})
        if interfaces:
            interfaces[-1].setdefault(clave, valor)
    return interfaces


def banda_de(red):
    banda = red.get("banda", "")
    if banda.startswith("6"):
        return "6 GHz"
    if banda.startswith("5") or (red.get("canal") or 0) > 14:
        return "5 GHz"
    return "2.4 GHz"


# Base de fabricantes (se carga una sola vez por ejecución).
_fabricantes = None


def cargar_fabricantes():
    """Diccionario prefijo MAC (6 hex) -> fabricante, desde la base de la IEEE."""
    global _fabricantes
    if _fabricantes is not None:
        return _fabricantes
    _fabricantes = {}

    if not ARCHIVO_FABRICANTES.exists():
        print("Para mostrar el fabricante de cada equipo se necesita la base pública de la IEEE.")
        if not confirmar("¿Descargarla ahora? (unos 3 MB, solo la primera vez)"):
            return _fabricantes
        try:
            CARPETA_DATOS.mkdir(exist_ok=True)
            pedido = urllib.request.Request(URL_FABRICANTES, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(pedido, timeout=60) as respuesta:
                ARCHIVO_FABRICANTES.write_bytes(respuesta.read())
            ok("Base de fabricantes descargada.\n")
        except (urllib.error.URLError, OSError) as e:
            error(f"No se pudo descargar la base de fabricantes: {e}\n")
            return _fabricantes

    with open(ARCHIVO_FABRICANTES, encoding="utf-8", errors="replace", newline="") as archivo:
        for fila in csv.reader(archivo):
            if len(fila) >= 3 and re.fullmatch(r"[0-9A-Fa-f]{6}", fila[1]):
                _fabricantes[fila[1].upper()] = fila[2].strip()
    return _fabricantes


def fabricante_de(mac, fabricantes):
    limpio = mac.replace("-", "").replace(":", "").upper()
    if len(limpio) == 12 and limpio[1] in "26AE":
        return "MAC aleatoria (privada)"
    return fabricantes.get(limpio[:6], "")


def obtener_json(url, timeout=8):
    pedido = urllib.request.Request(url, headers={"User-Agent": f"TestRed/{VERSION}",
                                                  "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=timeout) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# CONECTIVIDAD
# ---------------------------------------------------------------------------

def ping_google():
    titulo(f"Conexión a internet (ping a {DESTINO_INTERNET})")
    if resumen_ping(DESTINO_INTERNET):
        ok("\nConexión a internet OK")
    else:
        error("\nSin conexión a internet")


def mostrar_ip_local():
    titulo("IP local")
    ip_local = obtener_ip_local()
    gateway = obtener_gateway()

    print(f"Hostname:          {socket.gethostname()}")
    print(f"IP local:          {ip_local or 'No detectada'}")
    print(f"Puerta de enlace:  {gateway or 'No detectada'}")

    if ip_local and ip_local.startswith("169.254."):
        aviso("\nIP APIPA (169.254.x.x): el equipo no obtuvo IP del DHCP/router.")


def verificar_internet():
    titulo("Verificación de salida a internet")
    pruebas = [
        ("Google DNS", "8.8.8.8", 53),
        ("Cloudflare DNS", "1.1.1.1", 53),
        ("Web HTTPS", "www.google.com", 443),
    ]
    exitos = 0

    for nombre, host, puerto in pruebas:
        etiqueta = f"{nombre:<16} {host + ':' + str(puerto):<22}"
        try:
            inicio = time.perf_counter()
            with socket.create_connection((host, puerto), timeout=5):
                ms = (time.perf_counter() - inicio) * 1000
            ok(f"{etiqueta} OK ({ms:.0f} ms)")
            exitos += 1
        except socket.gaierror:
            error(f"{etiqueta} ERROR (no se pudo resolver el DNS)")
        except OSError:
            error(f"{etiqueta} ERROR (sin respuesta)")

    if exitos == len(pruebas):
        ok("\nSalida a internet correcta.")
    elif exitos:
        aviso("\nSalida a internet parcial: revise DNS o firewall.")
    else:
        error("\nSin salida a internet.")


def testear_gateway():
    titulo("Puerta de enlace")
    gateway = obtener_gateway()
    if not gateway:
        error("No se pudo detectar la puerta de enlace.")
        return

    print(f"Puerta de enlace detectada: {gateway}\n")
    resultado = resumen_ping(gateway)
    if resultado:
        ok("\nPuerta de enlace: OK")
        calificar(resultado[0], 5, 20, "Latencia red local")
    else:
        error("\nPuerta de enlace: ERROR (el router no responde)")


def ip_publica():
    titulo("IP pública y proveedor")
    try:
        datos = obtener_json("https://ipinfo.io/json")
        filas = [
            ("IP pública", datos.get("ip")),
            ("Proveedor", datos.get("org")),
            ("Ciudad", datos.get("city")),
            ("Región", datos.get("region")),
            ("País", datos.get("country")),
            ("Zona horaria", datos.get("timezone")),
            ("Nombre inverso", datos.get("hostname")),
        ]
    except (urllib.error.URLError, OSError, ValueError):
        try:
            datos = obtener_json("http://ip-api.com/json/?lang=es&fields="
                                 "status,query,isp,org,as,city,regionName,country,timezone")
            filas = [
                ("IP pública", datos.get("query")),
                ("Proveedor", datos.get("isp")),
                ("Organización", datos.get("org")),
                ("Sistema autónomo", datos.get("as")),
                ("Ciudad", datos.get("city")),
                ("Región", datos.get("regionName")),
                ("País", datos.get("country")),
                ("Zona horaria", datos.get("timezone")),
            ]
        except (urllib.error.URLError, OSError, ValueError) as e:
            error(f"No se pudo consultar la IP pública (¿sin internet?): {e}")
            return

    for nombre, valor in filas:
        if valor:
            print(f"{nombre + ':':<18} {valor}")

    ip = next((valor for nombre, valor in filas if nombre == "IP pública"), None)
    try:
        if ip and ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10"):
            aviso("\nIP de CGNAT (100.64.x.x): el proveedor comparte la IP pública; "
                  "no podrá abrir puertos hacia este equipo.")
    except ValueError:
        pass


def chequear_sitio(url):
    partes = urllib.parse.urlsplit(url)
    host = partes.hostname
    seguro = partes.scheme == "https"
    puerto = partes.port or (443 if seguro else 80)
    titulo(f"Chequeo de {url}")

    # 1. DNS
    try:
        inicio = time.perf_counter()
        familia, _, _, _, direccion = socket.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)[0]
        ms = (time.perf_counter() - inicio) * 1000
        ok(f"DNS:          {host} -> {direccion[0]} ({ms:.0f} ms)")
    except socket.gaierror:
        error(f"DNS:          no se pudo resolver {host}")
        return

    # 2. Conexión TCP y 3. Certificado
    try:
        with socket.socket(familia, socket.SOCK_STREAM) as s:
            s.settimeout(8)
            inicio = time.perf_counter()
            s.connect(direccion)
            ok(f"Conexión TCP: puerto {puerto} OK ({(time.perf_counter() - inicio) * 1000:.0f} ms)")

            if seguro:
                contexto = ssl.create_default_context()
                inicio = time.perf_counter()
                with contexto.wrap_socket(s, server_hostname=host) as tls:
                    ms = (time.perf_counter() - inicio) * 1000
                    certificado = tls.getpeercert()
                    version = tls.version()
                sujeto = dict(x[0] for x in certificado.get("subject", ()))
                emisor = dict(x[0] for x in certificado.get("issuer", ()))
                vence = ssl.cert_time_to_seconds(certificado["notAfter"])
                dias = int((vence - time.time()) // 86400)
                fecha = datetime.fromtimestamp(vence).strftime("%d/%m/%Y")

                ok(f"TLS:          {version} ({ms:.0f} ms)")
                print(f"Certificado:  {sujeto.get('commonName', '-')}")
                print(f"Emitido por:  {emisor.get('organizationName', emisor.get('commonName', '-'))}")
                mensaje = f"Vence:        {fecha} (en {dias} días)"
                if dias < 15:
                    error(mensaje + " <- ¡renovar urgente!")
                elif dias < 30:
                    aviso(mensaje + " <- vence pronto")
                else:
                    ok(mensaje)
    except ssl.SSLCertVerificationError as e:
        error(f"Certificado:  INVÁLIDO ({e.verify_message})")
        return
    except ssl.SSLError as e:
        error(f"TLS:          error en la conexión segura ({e.reason})")
        return
    except OSError as e:
        error(f"Conexión TCP: sin respuesta en el puerto {puerto} ({e})")
        return

    # 4. Respuesta HTTP
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(pedido, timeout=15) as respuesta:
            codigo = respuesta.status
            destino_final = respuesta.geturl()
            servidor = respuesta.headers.get("Server", "-")
    except urllib.error.HTTPError as e:
        codigo, destino_final, servidor = e.code, url, e.headers.get("Server", "-")
    except (urllib.error.URLError, OSError) as e:
        error(f"HTTP:         sin respuesta ({e})")
        return
    ms = (time.perf_counter() - inicio) * 1000

    mensaje = f"HTTP:         código {codigo} ({ms:.0f} ms)"
    if codigo < 400:
        ok(mensaje)
    elif codigo < 500:
        aviso(mensaje + " <- error del lado del cliente (página inexistente o acceso denegado)")
    else:
        error(mensaje + " <- error del servidor")
    print(f"Servidor web: {servidor}")
    if destino_final != url:
        print(f"Redirige a:   {destino_final}")


# ---------------------------------------------------------------------------
# LATENCIA Y RENDIMIENTO
# ---------------------------------------------------------------------------

def medicion_latencia(destino):
    titulo(f"Medición de latencia a {destino}")
    print("Enviando 10 paquetes, espere unos segundos...\n")
    resultado = resumen_ping(destino, cantidad=10, mostrar_salida=False)
    if resultado:
        print()
        calificar(resultado[0], 60, 100)


def diagnostico_latencia_servicio(destino):
    titulo(f"Diagnóstico de latencia hacia {destino}")
    problemas = []

    # Tramo 1: red local
    print(Style.BRIGHT + "[1/3] Red local (puerta de enlace)")
    gateway = obtener_gateway()
    lat_gw = resumen_ping(gateway, mostrar_salida=False) if gateway else None
    if not gateway:
        error("Puerta de enlace no detectada.")
        problemas.append("No se detecta la puerta de enlace: revise cable/Wi-Fi.")
    elif not lat_gw:
        problemas.append("El router no responde: problema en la red local.")
    elif lat_gw[0] > 20 or lat_gw[1] > 0:
        problemas.append("Red local lenta o con pérdidas: señal Wi-Fi débil o red saturada.")

    # Tramo 2: internet
    print(Style.BRIGHT + f"\n[2/3] Internet ({DESTINO_INTERNET})")
    lat_inet = resumen_ping(DESTINO_INTERNET, mostrar_salida=False)
    if not lat_inet:
        problemas.append("Sin salida a internet: problema del router o del proveedor.")
    elif lat_inet[0] > 100 or lat_inet[1] > 0:
        problemas.append("Latencia alta o pérdidas hacia internet: posible degradación del proveedor.")

    # Tramo 3: servicio
    print(Style.BRIGHT + f"\n[3/3] Servicio ({destino})")
    try:
        socket.getaddrinfo(destino, None)
        lat_srv = resumen_ping(destino, mostrar_salida=False)
        if not lat_srv:
            if lat_inet:
                problemas.append(f"{destino} no responde al ping, aunque hay internet: "
                                 "el servicio puede estar caído o bloquear ICMP (pruebe la prueba de puertos).")
        elif lat_srv[0] > 100 or lat_srv[1] > 0:
            problemas.append(f"Latencia alta o pérdidas hacia {destino}: el problema está en el camino "
                             "o en el servicio (pruebe tracert o pathping).")
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
        problemas.append(f"Error de DNS al resolver {destino} (pruebe las herramientas de DNS).")

    # Conclusión
    titulo("Diagnóstico final")
    if problemas:
        for problema in problemas:
            error(f"- {problema}")
    else:
        ok("Todos los tramos responden con latencia normal.")
    print("\nReferencia: red local < 5 ms | internet < 60 ms | > 100 ms posible degradación.")


def ping_infinito(destino):
    titulo(f"Ping continuo a {destino}")
    aviso("Presione CTRL + C para detener.\n")
    mostrar(["ping", "-t", destino])
    print("\nPing detenido.")


def monitor_cortes(intervalo):
    titulo("Monitor de cortes")
    gateway = obtener_gateway()
    CARPETA_REGISTROS.mkdir(exist_ok=True)
    archivo = CARPETA_REGISTROS / f"cortes_{datetime.now():%Y%m%d_%H%M%S}.csv"

    print(f"Puerta de enlace: {gateway or 'no detectada'} | Internet: {DESTINO_INTERNET} | "
          f"Cada {intervalo} s")
    print(f"Registro: {archivo}")
    aviso("Presione CTRL + C para detener y ver el resumen.\n")

    inicio_monitor = datetime.now()
    chequeos = fallos = 0
    latencias = []
    cortes = []
    corte_actual = None

    def formato(tiempos):
        return f"{tiempos[0]:>4} ms" if tiempos else Fore.RED + "  FALLA" + Style.RESET_ALL

    with open(archivo, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["Inicio", "Fin", "Duración (s)", "Tramo afectado"])

        def cerrar_corte(fin):
            duracion = (fin - corte_actual["inicio"]).total_seconds()
            cortes.append((corte_actual["inicio"], fin, duracion, corte_actual["tramo"]))
            escritor.writerow([f"{corte_actual['inicio']:%Y-%m-%d %H:%M:%S}", f"{fin:%Y-%m-%d %H:%M:%S}",
                               f"{duracion:.0f}", corte_actual["tramo"]])
            f.flush()
            return duracion

        try:
            while True:
                ciclo = time.monotonic()
                ahora = datetime.now()
                gw = medir_ping(gateway, 1, 1000)[0] if gateway else []
                inet = medir_ping(DESTINO_INTERNET, 1, 1000)[0]
                chequeos += 1

                if inet:
                    latencias.append(inet[0])
                    if corte_actual:
                        duracion = cerrar_corte(ahora)
                        ok(f"{ahora:%H:%M:%S}  Servicio restablecido (corte de {duracion:.0f} s)")
                        corte_actual = None
                else:
                    fallos += 1
                    if not corte_actual:
                        tramo = ("Red local (router / Wi-Fi)" if gateway and not gw
                                 else "Internet (proveedor)")
                        corte_actual = {"inicio": ahora, "tramo": tramo}
                        error(f"{ahora:%H:%M:%S}  CORTE detectado en: {tramo}")

                print(f"{ahora:%H:%M:%S}  Gateway: {formato(gw)}   Internet: {formato(inet)}")
                time.sleep(max(0.0, intervalo - (time.monotonic() - ciclo)))
        except KeyboardInterrupt:
            pass
        finally:
            if corte_actual:
                cerrar_corte(datetime.now())

    duracion_total = (datetime.now() - inicio_monitor).total_seconds()
    sin_servicio = sum(c[2] for c in cortes)
    disponibilidad = (1 - sin_servicio / duracion_total) * 100 if duracion_total else 100

    titulo("Resumen del monitoreo")
    print(f"Tiempo monitoreado:   {duracion_total / 60:.1f} min ({chequeos} chequeos)")
    print(f"Chequeos fallidos:    {fallos}")
    print(f"Cortes detectados:    {len(cortes)}")
    print(f"Tiempo sin servicio:  {sin_servicio:.0f} s")
    if latencias:
        print(f"Latencia a internet:  promedio {sum(latencias) / len(latencias):.1f} ms | "
              f"máxima {max(latencias)} ms")
    mensaje = f"Disponibilidad:       {disponibilidad:.2f}%"
    ok(mensaje) if not cortes else aviso(mensaje)
    for inicio, fin, duracion, tramo in cortes:
        print(f"  - {inicio:%H:%M:%S} a {fin:%H:%M:%S} ({duracion:.0f} s) - {tramo}")
    print(f"\nRegistro guardado en: {archivo}")


def test_velocidad():
    titulo("Test de velocidad")
    if speedtest is None:
        error("Falta la librería 'speedtest-cli'. Instálela con: pip install speedtest-cli")
        return

    print("Este proceso puede demorar de 30 a 60 segundos.\n")
    try:
        st = speedtest.Speedtest(secure=True)
        servidor = st.get_best_server()
        print(f"Servidor: {servidor['sponsor']} ({servidor['name']}, {servidor['country']})")

        print("Midiendo descarga...")
        descarga = st.download() / 1_000_000
        print("Midiendo subida...")
        subida = st.upload() / 1_000_000
        ping = st.results.ping

        print()
        ok(f"Ping:     {ping:.1f} ms")
        ok(f"Descarga: {descarga:.2f} Mbps")
        ok(f"Subida:   {subida:.2f} Mbps")
    except Exception as e:  # speedtest-cli lanza varias excepciones propias
        error(f"Error ejecutando la medición: {e}")


def prueba_mtu(destino):
    titulo(f"Prueba de MTU hacia {destino}")

    def pasa(tamano):
        _, salida = capturar(["ping", "-n", "1", "-f", "-l", str(tamano), "-w", "1500", destino],
                             timeout=10)
        return bool(PATRON_TIEMPO_PING.search(salida))

    if not pasa(64):
        error("El destino no responde al ping: no se puede medir la MTU.")
        return

    if pasa(1472):
        mtu = 1500
        print("Paquete de 1472 bytes: OK")
    else:
        bajo, alto = 64, 1472  # 'bajo' pasa, 'alto' no
        while alto - bajo > 1:
            medio = (bajo + alto) // 2
            resultado = pasa(medio)
            print(f"Paquete de {medio} bytes: {'OK' if resultado else 'necesita fragmentarse'}")
            if resultado:
                bajo = medio
            else:
                alto = medio
        mtu = bajo + 28  # 20 bytes de cabecera IP + 8 de ICMP

    print()
    if mtu >= 1500:
        ok("MTU máxima sin fragmentar: 1500 bytes (valor estándar, todo correcto).")
    else:
        aviso(f"MTU máxima sin fragmentar: {mtu} bytes (menor al estándar de 1500).")
        print("Es normal con PPPoE (1492) o VPN. Si hay páginas que no cargan o cortes en la VPN,")
        print("se puede ajustar la MTU de la interfaz (como administrador) con:")
        print(Style.BRIGHT + f'  netsh interface ipv4 set subinterface "Nombre de la interfaz" '
                             f'mtu={mtu} store=persistent')

    _, salida = capturar(["netsh", "interface", "ipv4", "show", "subinterfaces"])
    print("\nMTU actual de las interfaces:")
    print(salida.strip())


# ---------------------------------------------------------------------------
# DNS
# ---------------------------------------------------------------------------

def verificar_dns():
    titulo("Resolución y latencia de DNS")

    # Se limpia la caché para medir al servidor DNS y no a la memoria local.
    codigo, _ = capturar(["ipconfig", "/flushdns"])
    if codigo != 0:
        aviso("No se pudo limpiar la caché DNS: los tiempos pueden ser menores a los reales.")
        aviso("(Para una medición exacta use 'Comparar servidores DNS').\n")

    resultados = []
    for dominio in DOMINIOS_DNS:
        inicio = time.perf_counter()
        try:
            ip = socket.getaddrinfo(dominio, None, socket.AF_INET)[0][4][0]
        except socket.gaierror:
            error(f"{dominio:<25} -> ERROR (no resuelve)")
            continue

        latencia = (time.perf_counter() - inicio) * 1000
        resultados.append(latencia)

        if latencia <= 40:
            estado, color = "NORMAL", Fore.GREEN
        elif latencia <= 100:
            estado, color = "ALTA", Fore.YELLOW
        else:
            estado, color = "MUY ALTA", Fore.RED
        print(color + f"{dominio:<25} -> {ip:<16} {estado} ({latencia:.1f} ms)")

    if not resultados:
        error("\nNo se pudo resolver ningún dominio: problema de DNS o sin conexión.")
        return

    promedio = sum(resultados) / len(resultados)
    print()
    calificar(promedio, 40, 100, "Latencia DNS promedio")
    if len(resultados) < len(DOMINIOS_DNS):
        aviso(f"Fallaron {len(DOMINIOS_DNS) - len(resultados)} de {len(DOMINIOS_DNS)} dominios.")


def comparar_dns():
    titulo("Comparación de servidores DNS")
    servidores = [("DNS del sistema", ip) for ip in obtener_dns_sistema()]
    vistos = {ip for _, ip in servidores}
    servidores += [(n, ip) for n, ip in SERVIDORES_DNS_PUBLICOS if ip not in vistos]

    print(f"Consultando {len(DOMINIOS_DNS)} dominios x 2 veces en {len(servidores)} servidores...\n")

    def medir(servidor):
        tiempos = [consulta_dns(servidor[1], dominio) for _ in range(2) for dominio in DOMINIOS_DNS]
        validos = [t for t in tiempos if t is not None]
        promedio = sum(validos) / len(validos) if validos else None
        return servidor[0], servidor[1], promedio, len(tiempos) - len(validos), len(tiempos)

    with ThreadPoolExecutor(max_workers=len(servidores)) as ejecutor:
        resultados = list(ejecutor.map(medir, servidores))

    resultados.sort(key=lambda r: (r[2] is None, r[2] or 0))
    print(f"{'Servidor':<18}{'IP':<26}{'Promedio':>10}   Fallos")
    print("-" * 64)
    for nombre, ip, promedio, fallos, total in resultados:
        texto_promedio = f"{promedio:.1f} ms" if promedio is not None else "sin resp."
        linea = f"{nombre:<18}{ip:<26}{texto_promedio:>10}   {fallos}/{total}"
        if promedio is None or fallos:
            error(linea)
        elif promedio <= 40:
            ok(linea)
        else:
            aviso(linea)

    validos = [r for r in resultados if r[2] is not None]
    if not validos:
        error("\nNingún servidor DNS respondió: revise la conexión o el firewall (puerto 53/UDP).")
        return

    mejor = validos[0]
    print()
    ok(f"El más rápido: {mejor[0]} ({mejor[1]}) con {mejor[2]:.1f} ms de promedio.")
    sistema = [r for r in resultados if r[0] == "DNS del sistema"]
    if not sistema:
        aviso("No se detectaron los DNS configurados en el equipo.")
    elif all(r[2] is None for r in sistema):
        error("El DNS configurado en el equipo NO responde: conviene cambiarlo.")
    elif all(r[2] is None or r[2] - mejor[2] > 20 for r in sistema):
        aviso(f"El DNS del sistema es más lento que {mejor[0]}: considere cambiarlo en el router "
              "o en la configuración del adaptador.")
    else:
        ok("El DNS configurado en el equipo tiene un buen rendimiento.")


def ejecutar_nslookup(dominio):
    titulo(f"NSLOOKUP de {dominio}")
    mostrar(["nslookup", dominio])


# ---------------------------------------------------------------------------
# WI-FI
# ---------------------------------------------------------------------------

def senal_wifi():
    titulo("Calidad de señal Wi-Fi")
    interfaces = leer_interfaces_wifi()
    if not interfaces:
        error("No se encontró un adaptador Wi-Fi (o el servicio WLAN está detenido).")
        return

    for interfaz in interfaces:
        estado = campo(interfaz, "estado", "state")
        print(Style.BRIGHT + f"Interfaz: {campo(interfaz, 'nombre', 'name')} "
                             f"({campo(interfaz, 'descripcion', 'description')})")
        if "conectado" != normalizar(estado) and "connected" != normalizar(estado):
            aviso(f"Estado: {estado} (no está conectado a ninguna red)\n")
            continue

        senal = numero(campo(interfaz, "senal", "signal", defecto="0")) or 0
        rssi = numero(campo(interfaz, "rssi", defecto=""))
        dbm = rssi if rssi is not None else senal // 2 - 100
        banda = campo(interfaz, "banda", "band")

        print(f"SSID:              {campo(interfaz, 'ssid')}")
        print(f"Router (BSSID):    {campo(interfaz, 'ap bssid', 'bssid')}")
        print(f"Banda / Canal:     {banda} / {campo(interfaz, 'canal', 'channel')}")
        print(f"Tipo de radio:     {campo(interfaz, 'tipo de radio', 'radio type')}")
        print(f"Seguridad:         {campo(interfaz, 'autenticacion', 'authentication')}")
        print(f"Velocidad enlace:  recepción {campo(interfaz, 'velocidad de recepcion (mbps)', 'receive rate (mbps)')} Mbps | "
              f"transmisión {campo(interfaz, 'velocidad de transmision (mbps)', 'transmit rate (mbps)')} Mbps")

        linea = f"Señal:             {barra(senal)} {senal}% (~{dbm} dBm)"
        if senal >= 70:
            ok(linea + " EXCELENTE")
        elif senal >= 50:
            ok(linea + " BUENA")
        elif senal >= 30:
            aviso(linea + " DÉBIL")
        else:
            error(linea + " MUY DÉBIL")

        if senal < 50:
            aviso("Sugerencia: acérquese al router, evite paredes/metal o use un repetidor/mesh.")
        if normalizar(banda).startswith("2"):
            print("Nota: está conectado en 2.4 GHz. Si el router tiene 5 GHz, úsela cerca del router "
                  "para más velocidad y menos interferencias.")
        auth = normalizar(campo(interfaz, "autenticacion", "authentication"))
        if "abierta" in auth or "open" in auth or auth.startswith("wep"):
            error("¡Atención! La red no tiene cifrado seguro (abierta o WEP).")
        print()


def redes_cercanas():
    titulo("Redes Wi-Fi cercanas y uso de canales")
    codigo, salida = capturar(["netsh", "wlan", "show", "networks", "mode=bssid"])

    redes = []
    actual = punto = None
    for clave, valor in parsear_netsh(salida):
        if re.fullmatch(r"ssid \d+", clave):
            actual = {"ssid": valor or "(oculta)", "auth": "-"}
            punto = None
        elif actual is None:
            continue
        elif clave in ("autenticacion", "authentication"):
            actual["auth"] = valor
        elif re.fullmatch(r"bssid \d+", clave):
            punto = {"ssid": actual["ssid"], "auth": actual["auth"], "bssid": valor.lower(),
                     "senal": 0, "canal": None, "banda": ""}
            redes.append(punto)
        elif punto is not None:
            if clave in ("senal", "signal"):
                punto["senal"] = numero(valor) or 0
            elif clave in ("canal", "channel"):
                punto["canal"] = numero(valor)
            elif clave in ("banda", "band"):
                punto["banda"] = normalizar(valor)

    if not redes:
        texto = normalizar(salida)
        if "ubicacion" in texto or "location" in texto:
            error("Windows requiere permiso de ubicación para listar redes Wi-Fi.")
            print("Actívelo en: Configuración > Privacidad y seguridad > Ubicación "
                  "(y permita el acceso a las aplicaciones de escritorio).")
        elif codigo != 0:
            error("No se pudo consultar Wi-Fi (sin adaptador inalámbrico o servicio WLAN detenido).")
        else:
            aviso("No se detectaron redes Wi-Fi cercanas.")
        return

    interfaces = leer_interfaces_wifi() or [{}]
    propia_bssid = campo(interfaces[0], "ap bssid", "bssid", defecto="").lower()

    def mismo_router(red):
        # Las distintas bandas de un router suelen compartir los octetos 2 a 5 del BSSID.
        return bool(propia_bssid) and red["bssid"] != propia_bssid and \
            red["bssid"][3:14] == propia_bssid[3:14]

    redes.sort(key=lambda r: -r["senal"])
    print(f"{'SSID':<28}{'BSSID':<19}{'Señal':<17}{'Canal':<7}{'Banda':<9}Seguridad")
    print("-" * 100)
    for red in redes:
        linea = (f"{red['ssid'][:27]:<28}{red['bssid']:<19}{barra(red['senal'], 8)} {red['senal']:>3}%  "
                 f"{str(red['canal'] or '-'):<7}{banda_de(red):<9}{red['auth']}")
        if red["bssid"] == propia_bssid:
            ok(linea + "  <- su red")
        elif mismo_router(red):
            ok(linea + "  <- su router")
        else:
            print(linea)

    otras = [r for r in redes
             if r["bssid"] != propia_bssid and not mismo_router(r) and r["canal"]]
    propia = next((r for r in redes if r["bssid"] == propia_bssid), None)

    # 2.4 GHz: los canales se superponen, solo 1, 6 y 11 son independientes.
    redes_24 = [r for r in otras if banda_de(r) == "2.4 GHz"]
    titulo("Análisis de canales 2.4 GHz")
    puntajes = {}
    for candidato in (1, 6, 11):
        puntajes[candidato] = sum(
            r["senal"] * (5 - abs(r["canal"] - candidato)) / 5
            for r in redes_24 if abs(r["canal"] - candidato) < 5
        )
        cantidad = sum(1 for r in redes_24 if abs(r["canal"] - candidato) < 5)
        print(f"Canal {candidato:>2}: {cantidad} redes cercanas | interferencia {puntajes[candidato]:.0f}")
    recomendado = min(puntajes, key=puntajes.get)
    ok(f"\nCanal recomendado en 2.4 GHz: {recomendado}")
    if propia and banda_de(propia) == "2.4 GHz":
        if propia["canal"] == recomendado:
            ok(f"Su red ya usa el canal {recomendado}.")
        else:
            aviso(f"Su red usa el canal {propia['canal']}: puede cambiarlo al {recomendado} "
                  "desde la configuración del router.")

    # 5 GHz: canales independientes; se recomiendan los no-DFS menos usados.
    redes_5 = [r for r in otras if banda_de(r) == "5 GHz"]
    if redes_5 or (propia and banda_de(propia) == "5 GHz"):
        titulo("Análisis de canales 5 GHz")
        uso = Counter(r["canal"] for r in redes_5)
        for canal, cantidad in sorted(uso.items()):
            print(f"Canal {canal:>3}: {cantidad} redes")
        candidatos = [36, 40, 44, 48, 149, 153, 157, 161]
        libre = min(candidatos, key=lambda c: uso.get(c, 0))
        ok(f"\nCanal recomendado en 5 GHz: {libre} ({uso.get(libre, 0)} redes)")

    print("\nNota: Windows muestra el último escaneo; si faltan redes, repita la prueba en unos segundos.")


def obtener_redes_wifi_guardadas():
    codigo, salida = capturar(["netsh", "wlan", "show", "profiles"])
    if codigo != 0:
        return None
    return [red.strip() for red in PATRON_PERFIL_WIFI.findall(salida)]


def mostrar_password_wifi(ssid):
    # Se pasa como texto (sin shell) para que netsh reciba name="SSID con espacios".
    codigo, salida = capturar(f'netsh wlan show profile name="{ssid}" key=clear')
    if codigo != 0:
        error(f"\nError obteniendo los datos de '{ssid}'.")
        return

    coincidencia = PATRON_CLAVE_WIFI.search(salida)
    if coincidencia:
        ok(f"\nContraseña de '{ssid}': {coincidencia.group(1).strip()}")
    else:
        aviso(f"\nNo se encontró contraseña para '{ssid}' "
              "(red abierta, o ejecute el programa como administrador).")


def wifi_contrasenas():
    titulo("Redes Wi-Fi guardadas")
    redes = obtener_redes_wifi_guardadas()
    if redes is None:
        error("No se pudo consultar Wi-Fi (sin adaptador inalámbrico o servicio WLAN detenido).")
        return
    if not redes:
        aviso("No se encontraron redes Wi-Fi guardadas.")
        return

    for i, red in enumerate(redes, start=1):
        print(f"{i:>3} - {red}")

    opcion = input("\nSeleccione una red (Enter para cancelar): ").strip()
    if not opcion:
        return
    if opcion.isdigit() and 1 <= int(opcion) <= len(redes):
        mostrar_password_wifi(redes[int(opcion) - 1])
    else:
        error("Opción inválida.")


# ---------------------------------------------------------------------------
# RED LOCAL Y SEGURIDAD
# ---------------------------------------------------------------------------

def escanear_red_local():
    titulo("Escaneo de la red local")
    aviso("Use esta herramienta solo en redes propias o con autorización.\n")

    interfaz = obtener_red_local()
    if not interfaz:
        error("No se pudo detectar la red local.")
        return
    red = interfaz.network
    if red.prefixlen < 24:
        red = ipaddress.IPv4Network(f"{interfaz.ip}/24", strict=False)
        aviso(f"La red {interfaz.network} es muy grande: se escanea solo {red}.")

    fabricantes = cargar_fabricantes()
    hosts = [str(h) for h in red.hosts()]
    print(f"Escaneando {red} ({len(hosts)} direcciones)...")

    with ThreadPoolExecutor(max_workers=64) as ejecutor:
        respondieron = {h for h, r in zip(hosts, ejecutor.map(
            lambda h: bool(medir_ping(h, 1, 600)[0]), hosts)) if r}

    # La tabla ARP también muestra equipos que bloquean el ping (firewall).
    arp = {ip: mac for ip, mac in leer_arp().items()
           if ipaddress.IPv4Address(ip) in red and ip != str(red.broadcast_address)}
    activos = sorted(respondieron | set(arp), key=lambda ip: ipaddress.IPv4Address(ip))

    print("Buscando nombres de equipos...\n")

    def nombre_equipo(ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except OSError:
            return ""

    with ThreadPoolExecutor(max_workers=32) as ejecutor:
        nombres = dict(zip(activos, ejecutor.map(nombre_equipo, activos)))

    gateway = obtener_gateway()
    propia = str(interfaz.ip)

    print(f"{'IP':<17}{'MAC':<19}{'Fabricante':<32}Nombre / nota")
    print("-" * 96)
    for ip in activos:
        mac = arp.get(ip, "-")
        fabricante = fabricante_de(mac, fabricantes) if mac != "-" else ""
        notas = [nombres.get(ip, "")]
        if ip == propia:
            notas.append("(este equipo)")
        if ip == gateway:
            notas.append("(router)")
        if ip not in respondieron:
            notas.append("(no responde ping)")
        linea = f"{ip:<17}{mac:<19}{fabricante[:31]:<32}{' '.join(n for n in notas if n)}"
        if ip in (propia, gateway):
            ok(linea)
        else:
            print(linea)

    print(f"\nEquipos activos: {len(activos)}")
    if not fabricantes:
        print("(Sin base de fabricantes: se muestra solo la MAC.)")


def ejecutar_arp():
    titulo("Tabla ARP (dispositivos de la red local)")
    mostrar(["arp", "-a"])


def probar_puerto(destino, puerto):
    titulo(f"Prueba de puerto {destino}:{puerto}")
    try:
        inicio = time.perf_counter()
        with socket.create_connection((destino, puerto), timeout=5):
            ms = (time.perf_counter() - inicio) * 1000
        ok(f"Puerto {puerto} ABIERTO y accesible ({ms:.0f} ms)")
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
    except ConnectionRefusedError:
        error(f"Puerto {puerto} CERRADO (el equipo rechazó la conexión).")
    except TimeoutError:
        aviso(f"Puerto {puerto} sin respuesta (filtrado por firewall o equipo inaccesible).")
    except OSError as e:
        error(f"No se pudo conectar: {e}")


def escanear_puertos(destino, puertos):
    titulo(f"Escaneo de puertos de {destino}")
    aviso("Use esta herramienta solo en equipos propios o con autorización.\n")

    try:
        familia, _, _, _, direccion = socket.getaddrinfo(destino, None, type=socket.SOCK_STREAM)[0]
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
        return
    ip = direccion[0]

    def abierto(puerto):
        with socket.socket(familia, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            return s.connect_ex((ip, puerto, *direccion[2:])) == 0

    print(f"Escaneando {len(puertos)} puertos TCP en {ip}... (CTRL + C para detener)")
    abiertos = []
    ejecutor = ThreadPoolExecutor(max_workers=200)
    try:
        futuros = {ejecutor.submit(abierto, p): p for p in puertos}
        for hechos, futuro in enumerate(as_completed(futuros), start=1):
            if futuro.result():
                abiertos.append(futuros[futuro])
            if hechos % max(1, len(puertos) // 20) == 0 or hechos == len(puertos):
                print(f"\rProgreso: {hechos * 100 // len(puertos):>3}%", end="", flush=True)
        print()
    except KeyboardInterrupt:
        aviso("\nEscaneo interrumpido: se muestran resultados parciales.")
    finally:
        ejecutor.shutdown(wait=False, cancel_futures=True)

    print()
    if not abiertos:
        aviso("No se encontraron puertos abiertos (o un firewall los filtra).")
        return

    print(f"{'Puerto':<9}Servicio")
    print("-" * 40)
    for puerto in sorted(abiertos):
        linea = f"{puerto:<9}{nombre_puerto(puerto)}"
        if str(puerto) in PUERTOS_SENSIBLES:
            aviso(linea + "  <- sensible")
        else:
            ok(linea)
    print(f"\nPuertos abiertos: {len(abiertos)} de {len(puertos)}")


def mostrar_netstat():
    titulo("Puertos TCP en escucha (LISTENING)")
    conexiones = leer_netstat()
    procesos = obtener_procesos()

    escuchando = [c for c in conexiones if c["proto"] == "TCP" and c["estado"] == "LISTENING"]
    escuchando.sort(key=lambda c: int(puerto_de(c["local"])) if puerto_de(c["local"]).isdigit() else 0)

    print(f"{'Puerto':<8}{'Dirección':<28}{'PID':<8}Proceso")
    print("-" * 70)
    for c in escuchando:
        puerto = puerto_de(c["local"])
        linea = f"{puerto:<8}{c['local']:<28}{c['pid']:<8}{procesos.get(c['pid'], '?')}"
        if puerto in PUERTOS_SENSIBLES:
            aviso(linea + f"  <- {PUERTOS_SENSIBLES[puerto]}")
        else:
            print(linea)

    puertos_unicos = {puerto_de(c["local"]) for c in escuchando}
    udp = sum(1 for c in conexiones if c["proto"] == "UDP")
    print(f"\nPuertos TCP en escucha: {len(puertos_unicos)} | Sockets UDP abiertos: {udp}")


def deteccion_anomalias():
    titulo("Detección de anomalías")
    conexiones = [c for c in leer_netstat() if c["proto"] == "TCP"]
    if not conexiones:
        error("No se pudieron leer las conexiones.")
        return

    estados = Counter(c["estado"] for c in conexiones)
    anomalias = 0

    escuchando = {puerto_de(c["local"]) for c in conexiones if c["estado"] == "LISTENING"}
    for puerto in sorted(escuchando & PUERTOS_SENSIBLES.keys(), key=int):
        aviso(f"Puerto sensible abierto: {puerto} ({PUERTOS_SENSIBLES[puerto]})")
        anomalias += 1

    if estados["ESTABLISHED"] > UMBRAL_ESTABLISHED:
        aviso(f"Muchas conexiones establecidas: {estados['ESTABLISHED']}")
        anomalias += 1

    for estado in ("CLOSE_WAIT", "TIME_WAIT"):
        if estados[estado] > UMBRAL_ESPERA:
            aviso(f"Exceso de conexiones en {estado}: {estados[estado]}")
            anomalias += 1

    por_proceso = Counter(c["pid"] for c in conexiones if c["estado"] == "ESTABLISHED")
    sospechosos = [(pid, n) for pid, n in por_proceso.items() if n > UMBRAL_POR_PROCESO]
    if sospechosos:
        procesos = obtener_procesos()
        for pid, n in sospechosos:
            aviso(f"El proceso {procesos.get(pid, '?')} (PID {pid}) tiene {n} conexiones abiertas")
            anomalias += 1

    if anomalias == 0:
        ok("No se detectaron anomalías.")

    print("\nResumen de estados TCP:")
    for estado, cantidad in estados.most_common():
        print(f"  {estado:<14} {cantidad}")


# ---------------------------------------------------------------------------
# INFORMACIÓN Y COMANDOS DE WINDOWS
# ---------------------------------------------------------------------------

def mostrar_config_red():
    titulo("Configuración de red")
    mostrar(["ipconfig"])


def ejecutar_ipconfig():
    titulo("IPCONFIG /ALL")
    mostrar(["ipconfig", "/all"])


def info_adaptadores():
    titulo("Adaptadores de red")
    print("Consultando adaptadores...\n")
    datos = powershell_json(
        "@{a=@(Get-NetAdapter | Select-Object Name,InterfaceDescription,Status,MacAddress,"
        "LinkSpeed,MediaType); i=@(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction "
        "SilentlyContinue | Select-Object InterfaceAlias,IPAddress,PrefixLength)} "
        "| ConvertTo-Json -Depth 3 -Compress"
    )
    if not datos:
        error("No se pudo consultar los adaptadores (PowerShell no disponible).")
        return

    adaptadores = datos.get("a") or []
    direcciones = datos.get("i") or []
    if isinstance(adaptadores, dict):
        adaptadores = [adaptadores]
    if isinstance(direcciones, dict):
        direcciones = [direcciones]

    estados = {"Up": "Conectado", "Disconnected": "Desconectado", "Disabled": "Deshabilitado",
               "Not Present": "No presente"}

    for adaptador in sorted(adaptadores, key=lambda a: a.get("Status") != "Up"):
        estado = adaptador.get("Status", "-")
        ips = [f"{d['IPAddress']}/{d['PrefixLength']}" for d in direcciones
               if d.get("InterfaceAlias") == adaptador.get("Name")]
        encabezado = f"{adaptador.get('Name')} - {estados.get(estado, estado)}"
        ok(encabezado) if estado == "Up" else aviso(encabezado)
        print(f"  Descripción: {adaptador.get('InterfaceDescription', '-')}")
        print(f"  MAC:         {adaptador.get('MacAddress', '-')}")
        print(f"  Tipo:        {adaptador.get('MediaType', '-')}")
        print(f"  Velocidad:   {adaptador.get('LinkSpeed', '-')}")
        if ips:
            print(f"  IPv4:        {', '.join(ips)}")

        velocidad = adaptador.get("LinkSpeed", "")
        if (estado == "Up" and adaptador.get("MediaType") == "802.3"
                and velocidad in ("10 Mbps", "100 Mbps")):
            aviso("  Enlace cableado limitado a 100 Mbps o menos: revise el cable "
                  "(categoría 5e o superior) o el puerto del router/switch.")
        if any(ip.startswith("169.254.") for ip in ips) and estado == "Up":
            aviso("  IP APIPA: este adaptador no obtuvo IP del DHCP.")
        print()


def mostrar_rutas():
    titulo("Tabla de ruteo")
    mostrar(["route", "print"])


def ejecutar_tracert(destino):
    titulo(f"Tracert a {destino} (máximo 30 saltos)")
    print("Esto puede demorar unos segundos. CTRL + C para detener.\n")
    mostrar(["tracert", "-h", "30", destino])


def ejecutar_pathping(destino):
    titulo(f"Pathping a {destino}")
    aviso("Puede demorar varios minutos. No cierre la ventana (CTRL + C para detener).\n")
    mostrar(["pathping", destino])


# ---------------------------------------------------------------------------
# UTILIDADES
# ---------------------------------------------------------------------------

def calculadora_subredes(interfaz):
    titulo(f"Calculadora de subredes: {interfaz}")
    red = interfaz.network

    if red.version == 6:
        print(f"Dirección:          {interfaz.ip}")
        print(f"Red:                {red}")
        print(f"Prefijo:            /{red.prefixlen}")
        print(f"Total direcciones:  {red.num_addresses:,}".replace(",", "."))
        return

    prefijo = red.prefixlen
    if prefijo <= 30:
        primero, ultimo = red.network_address + 1, red.broadcast_address - 1
        utilizables = red.num_addresses - 2
    else:  # /31 (enlaces punto a punto) y /32 (un solo equipo)
        primero, ultimo = red.network_address, red.broadcast_address
        utilizables = red.num_addresses

    primer_octeto = int(str(interfaz.ip).split(".")[0])
    clase = ("A" if primer_octeto < 128 else "B" if primer_octeto < 192 else
             "C" if primer_octeto < 224 else "D (multicast)" if primer_octeto < 240 else "E")
    if interfaz.ip.is_loopback:
        tipo = "Loopback"
    elif interfaz.ip.is_link_local:
        tipo = "Link-local (APIPA)"
    elif interfaz.ip in ipaddress.ip_network("100.64.0.0/10"):
        tipo = "CGNAT (compartida por el proveedor)"
    elif interfaz.ip.is_private:
        tipo = "Privada"
    else:
        tipo = "Pública"

    print(f"Dirección IP:        {interfaz.ip}")
    print(f"Red:                 {red.network_address}/{prefijo}")
    print(f"Máscara:             {red.netmask}")
    print(f"Wildcard:            {red.hostmask}")
    print(f"Broadcast:           {red.broadcast_address}")
    print(f"Primer equipo:       {primero}")
    print(f"Último equipo:       {ultimo}")
    print(f"Equipos utilizables: {utilizables:,}".replace(",", "."))
    print(f"Clase / Tipo:        {clase} / {tipo}")

    nuevo = input("\n¿Dividir en subredes? Ingrese el nuevo prefijo (Enter para omitir): ").strip()
    if not nuevo:
        return
    if not nuevo.lstrip("/").isdigit() or not prefijo < int(nuevo.lstrip("/")) <= 32:
        error(f"El prefijo debe ser mayor que /{prefijo} y como máximo /32.")
        return
    nuevo = int(nuevo.lstrip("/"))
    cantidad = 2 ** (nuevo - prefijo)
    print(f"\n{cantidad} subredes /{nuevo} ({2 ** (32 - nuevo)} direcciones cada una):")
    for i, subred in enumerate(red.subnets(new_prefix=nuevo)):
        if i == 32:
            print(f"... y {cantidad - 32} más.")
            break
        print(f"  {str(subred):<20} broadcast {subred.broadcast_address}")


def wake_on_lan(mac):
    titulo("Wake-on-LAN")
    interfaz = obtener_red_local()
    destinos = ["255.255.255.255"]
    if interfaz:
        destinos.insert(0, str(interfaz.network.broadcast_address))

    paquete = b"\xff" * 6 + bytes.fromhex(mac) * 16
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for destino in destinos:
                for puerto in (9, 7):
                    s.sendto(paquete, (destino, puerto))
    except OSError as e:
        error(f"No se pudo enviar el paquete: {e}")
        return

    mac_texto = "-".join(mac[i:i + 2] for i in range(0, 12, 2))
    ok(f"Paquete mágico enviado a {mac_texto} (destinos: {', '.join(destinos)}, puertos 9 y 7).")
    print("\nSi el equipo no enciende, verifique que tenga Wake-on-LAN activado en la BIOS y en")
    print("las propiedades del adaptador de red, y que esté conectado por cable.")


def reparar_red():
    titulo("Reparación rápida de red")
    admin = es_administrador()
    print(f"Permisos de administrador: {'SÍ' if admin else 'NO'}\n")

    if not admin:
        aviso("La mayoría de los pasos requieren permisos de administrador.")
        if confirmar("¿Abrir el programa como administrador en una ventana nueva?"):
            script = str(Path(__file__).resolve())
            resultado = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, f'"{script}"', str(CARPETA_BASE), 1)
            if resultado > 32:
                ok("Se abrió una nueva ventana como administrador. Continúe allí.")
                salir()
            error("No se pudo abrir como administrador (permiso denegado).")
        print()

    pasos = [
        ("Limpiar la caché DNS", [["ipconfig", "/flushdns"]], False, ""),
        ("Liberar y renovar la IP", [["ipconfig", "/release"], ["ipconfig", "/renew"]], True,
         "La conexión se cortará unos segundos."),
        ("Resetear Winsock", [["netsh", "winsock", "reset"]], True, "Requiere reiniciar el equipo."),
        ("Resetear la pila TCP/IP", [["netsh", "int", "ip", "reset"]], True,
         "Requiere reiniciar el equipo."),
    ]
    reiniciar = False
    for nombre, comandos, requiere_admin, nota in pasos:
        if requiere_admin and not admin:
            aviso(f"- {nombre}: omitido (requiere administrador).")
            continue
        if not confirmar(f"¿{nombre}? {nota}".strip()):
            continue
        exito = all(mostrar(c) == 0 for c in comandos)
        if exito:
            ok(f"{nombre}: completado.")
            reiniciar = reiniciar or "reiniciar" in nota
        else:
            error(f"{nombre}: falló (puede requerir permisos de administrador).")
        print()

    if reiniciar:
        aviso("Reinicie el equipo para completar la reparación.")


# ---------------------------------------------------------------------------
# INFORME COMPLETO
# ---------------------------------------------------------------------------

class Duplicador:
    """Escribe en la consola y a la vez guarda el texto para el informe."""

    def __init__(self, consola):
        self.consola = consola
        self.texto = io.StringIO()

    def write(self, texto):
        self.consola.write(texto)
        self.texto.write(texto)
        return len(texto)

    def flush(self):
        self.consola.flush()

    def fileno(self):
        # Igual que io.StringIO: no hay un archivo real detrás. Algunas librerías
        # (speedtest-cli) lo consultan y esperan este error para usar print normal.
        raise io.UnsupportedOperation("fileno")

    def isatty(self):
        return False

    def __getattr__(self, nombre):
        # Cualquier otro atributo (encoding, errors...) se toma de la consola real.
        return getattr(self.consola, nombre)


def texto_a_html(texto, encabezado):
    colores = {"31": "rojo", "32": "verde", "33": "amarillo", "36": "cian"}
    lineas = []
    for linea in texto.splitlines():
        codigos = [c for grupo in PATRON_ANSI.findall(linea) for c in grupo.split(";")]
        clase = next((colores[c] for c in reversed(codigos) if c in colores), "")
        limpio = html.escape(PATRON_ANSI.sub("", linea))
        lineas.append(f'<span class="{clase}">{limpio}</span>' if clase else limpio)
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>{html.escape(encabezado)}</title>
<style>
body {{ background:#1e1e1e; color:#ddd; font-family:Consolas,monospace; margin:2em; }}
h1 {{ color:#4ec9b0; font-family:Segoe UI,sans-serif; }}
pre {{ font-size:14px; line-height:1.4; white-space:pre-wrap; }}
.verde {{ color:#6a9955; }} .rojo {{ color:#f44747; }} .amarillo {{ color:#dcdcaa; }}
.cian {{ color:#4ec9b0; font-weight:bold; }}
</style></head><body><h1>{html.escape(encabezado)}</h1><pre>
{chr(10).join(lineas)}
</pre></body></html>"""


def generar_informe():
    titulo("Informe completo de red")
    incluir_velocidad = confirmar("¿Incluir test de velocidad? (agrega unos 60 segundos)")

    pruebas = [
        (mostrar_ip_local, ()),
        (info_adaptadores, ()),
        (senal_wifi, ()),
        (verificar_internet, ()),
        (testear_gateway, ()),
        (medicion_latencia, (DESTINO_INTERNET,)),
        (verificar_dns, ()),
        (comparar_dns, ()),
        (ip_publica, ()),
        (deteccion_anomalias, ()),
    ]
    if incluir_velocidad:
        pruebas.append((test_velocidad, ()))

    fecha = datetime.now()
    encabezado = f"Informe de red - {socket.gethostname()} - {fecha:%d/%m/%Y %H:%M}"
    duplicador = Duplicador(sys.stdout)
    consola = sys.stdout
    sys.stdout = duplicador
    try:
        print(encabezado)
        print(f"Sistema: {platform.system()} {platform.release()} ({platform.version()})")
        print(f"Generado por TestRed {VERSION}")
        for prueba, argumentos in pruebas:
            try:
                prueba(*argumentos)
            except KeyboardInterrupt:
                print("\n[Informe interrumpido por el usuario]")
                break
            except Exception as e:  # una prueba fallida no debe cortar el informe
                print(Fore.RED + f"Error en '{prueba.__name__}': {e}")
    finally:
        sys.stdout = consola

    CARPETA_INFORMES.mkdir(exist_ok=True)
    equipo = re.sub(r"[^\w-]", "_", socket.gethostname())
    base = CARPETA_INFORMES / f"informe_{equipo}_{fecha:%Y%m%d_%H%M%S}"
    contenido = duplicador.texto.getvalue()
    base.with_suffix(".txt").write_text(PATRON_ANSI.sub("", contenido), encoding="utf-8")
    base.with_suffix(".html").write_text(texto_a_html(contenido, encabezado), encoding="utf-8")

    titulo("Informe guardado")
    ok(f"Texto: {base.with_suffix('.txt')}")
    ok(f"HTML:  {base.with_suffix('.html')}")
    if confirmar("\n¿Abrir el informe HTML?"):
        os.startfile(base.with_suffix(".html"))


# ---------------------------------------------------------------------------
# Menú
# ---------------------------------------------------------------------------

# Cada opción: (texto, función de la prueba, función que pide los datos o None)
CATEGORIAS = [
    ("Conectividad", [
        ("Verificar conexión a internet (ping a Google)", ping_google, None),
        ("Mostrar IP local", mostrar_ip_local, None),
        ("Verificación de salida a internet", verificar_internet, None),
        ("Obtener y testear puerta de enlace", testear_gateway, None),
        ("IP pública y proveedor", ip_publica, None),
        ("Chequeo de sitio web (HTTP y certificado SSL)", chequear_sitio,
         lambda: (pedir_url(),)),
    ]),
    ("Latencia y rendimiento", [
        ("Medición de latencia", medicion_latencia,
         lambda: (pedir_destino(por_defecto=DESTINO_INTERNET),)),
        ("Diagnóstico de latencia de un servicio", diagnostico_latencia_servicio,
         lambda: (pedir_destino(por_defecto="www.google.com"),)),
        ("Ping infinito", ping_infinito,
         lambda: (pedir_destino(por_defecto=DESTINO_INTERNET),)),
        ("Monitor de cortes (con registro CSV)", monitor_cortes,
         lambda: (pedir_numero("Intervalo entre chequeos en segundos", 1, 60, 5),)),
        ("Test de velocidad (descarga / subida / ping)", test_velocidad, None),
        ("Prueba de MTU", prueba_mtu,
         lambda: (pedir_destino(por_defecto=DESTINO_INTERNET),)),
    ]),
    ("DNS", [
        ("Resolución y latencia de DNS", verificar_dns, None),
        ("Comparar servidores DNS", comparar_dns, None),
        ("NSLOOKUP", ejecutar_nslookup,
         lambda: (pedir_destino("Ingrese dominio", por_defecto="www.google.com"),)),
    ]),
    ("Wi-Fi", [
        ("Calidad de señal Wi-Fi", senal_wifi, None),
        ("Redes cercanas y saturación de canales", redes_cercanas, None),
        ("Ver redes Wi-Fi guardadas y su contraseña", wifi_contrasenas, None),
    ]),
    ("Red local y seguridad", [
        ("Escaneo de la red local (dispositivos conectados)", escanear_red_local, None),
        ("ARP - tabla de red local", ejecutar_arp, None),
        ("Prueba de un puerto (Telnet)", probar_puerto,
         lambda: (pedir_destino(), pedir_puerto())),
        ("Escaneo de puertos de un equipo", escanear_puertos,
         lambda: (pedir_destino(), pedir_rango_puertos())),
        ("Netstat - puertos en escucha", mostrar_netstat, None),
        ("Detección de anomalías", deteccion_anomalias, None),
    ]),
    ("Información y comandos de Windows", [
        ("Mostrar configuración de red (ipconfig)", mostrar_config_red, None),
        ("IPCONFIG completo (/all)", ejecutar_ipconfig, None),
        ("Información de adaptadores (MAC, velocidad, estado)", info_adaptadores, None),
        ("Tabla de ruteo", mostrar_rutas, None),
        ("Tracert", ejecutar_tracert,
         lambda: (pedir_destino(por_defecto="www.google.com"),)),
        ("Pathping", ejecutar_pathping,
         lambda: (pedir_destino(por_defecto="www.google.com"),)),
    ]),
    ("Utilidades", [
        ("Calculadora de subredes", calculadora_subredes, lambda: (pedir_red(),)),
        ("Wake-on-LAN (encender un equipo por red)", wake_on_lan, lambda: (pedir_mac(),)),
        ("Reparación rápida de red", reparar_red, None),
    ]),
    ("Generar informe completo (TXT y HTML)", generar_informe),
]


def salir():
    print("\nSaliendo del programa...")
    sys.exit(0)


def preguntar_accion():
    print("\nSeleccione una acción:")
    print("1. Repetir prueba")
    print("2. Volver al menú")
    print("3. Salir del programa")
    while True:
        opcion = input("Opción: ").strip()
        if opcion in ("1", "2", "3"):
            return opcion
        error("Opción inválida.")


def ejecutar_con_repeticion(prueba, argumentos):
    """Ejecuta la prueba y ofrece repetirla, volver al menú o salir."""
    while True:
        try:
            prueba(*argumentos)
        except KeyboardInterrupt:
            aviso("\nPrueba interrumpida por el usuario.")

        accion = preguntar_accion()
        if accion == "2":
            return
        if accion == "3":
            salir()


def ejecutar_opcion(prueba, pedir_datos=None):
    try:
        argumentos = pedir_datos() if pedir_datos else ()
        ejecutar_con_repeticion(prueba, argumentos)
    except KeyboardInterrupt:
        aviso("\nVolviendo al menú...")


def submenu(nombre, opciones):
    while True:
        print(Fore.CYAN + Style.BRIGHT + f"\n <<< {nombre.upper()} >>>\n")
        for i, (texto, _, _) in enumerate(opciones, start=1):
            print(f"{i:>3}. {texto}")
        print("  0. Volver al menú principal")

        try:
            opcion = input("\nSeleccione una opción: ").strip()
        except KeyboardInterrupt:
            return
        if opcion == "0":
            return
        if opcion.isdigit() and 1 <= int(opcion) <= len(opciones):
            _, prueba, pedir_datos = opciones[int(opcion) - 1]
            ejecutar_opcion(prueba, pedir_datos)
        else:
            error("Opción incorrecta, intente nuevamente.")


def mostrar_menu():
    print(Fore.CYAN + Style.BRIGHT + f"\n <<< TESTEO DE RED v{VERSION} >>>\n")
    for i, (nombre, contenido) in enumerate(CATEGORIAS, start=1):
        cantidad = f" ({len(contenido)})" if isinstance(contenido, list) else ""
        print(f"{i:>3}. {nombre}{cantidad}")
    print("  0. Salir")


def main():
    if platform.system() != "Windows":
        error("Esta herramienta usa comandos de Windows (ipconfig, netsh, tracert...).")
        sys.exit(1)

    try:
        while True:
            mostrar_menu()
            try:
                opcion = input("\nSeleccione una categoría: ").strip()
            except KeyboardInterrupt:
                salir()

            if opcion == "0":
                salir()
            if not (opcion.isdigit() and 1 <= int(opcion) <= len(CATEGORIAS)):
                error("Opción incorrecta, intente nuevamente.")
                continue

            nombre, contenido = CATEGORIAS[int(opcion) - 1]
            if isinstance(contenido, list):
                submenu(nombre, contenido)
            else:
                ejecutar_opcion(contenido)
    except EOFError:
        salir()


if __name__ == "__main__":
    main()
