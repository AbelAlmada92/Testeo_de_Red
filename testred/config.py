"""Configuración del programa.

Los valores por defecto están en POR_DEFECTO. Para cambiarlos sin tocar el código,
copie config.ejemplo.json como config.json (junto a TestRed.py) y edítelo.
"""

import copy
import json
import re
import sys
from pathlib import Path

# Carpeta del programa (junto al .exe si está compilado con PyInstaller).
if getattr(sys, "frozen", False):
    CARPETA_BASE = Path(sys.executable).resolve().parent
else:
    CARPETA_BASE = Path(__file__).resolve().parent.parent

CARPETA_REGISTROS = CARPETA_BASE / "registros"
CARPETA_INFORMES = CARPETA_BASE / "informes"
CARPETA_DATOS = CARPETA_BASE / "datos"
ARCHIVO_CONFIG = CARPETA_BASE / "config.json"

POR_DEFECTO = {
    "destino_internet": "8.8.8.8",
    # Después de cada informe se conservan solo los N más recientes (0 = no borrar nunca).
    "informes_a_conservar": 20,
    "dominios_dns": [
        "www.google.com",
        "www.cloudflare.com",
        "www.microsoft.com",
        "www.amazon.com",
        "www.wikipedia.org",
    ],
    "servidores_dns": [
        {"nombre": "Google", "ip": "8.8.8.8"},
        {"nombre": "Cloudflare", "ip": "1.1.1.1"},
        {"nombre": "Quad9", "ip": "9.9.9.9"},
        {"nombre": "OpenDNS", "ip": "208.67.222.222"},
    ],
    "puertos_sensibles": {
        "21": "FTP",
        "23": "Telnet",
        "445": "SMB (archivos compartidos)",
        "3389": "Escritorio remoto (RDP)",
        "5900": "VNC",
    },
    "umbrales": {
        "gateway_bueno_ms": 5,
        "gateway_alto_ms": 20,
        "latencia_buena_ms": 60,
        "latencia_alta_ms": 100,
        "dns_bueno_ms": 40,
        "dns_alto_ms": 100,
        "conexiones_establecidas": 100,
        "conexiones_en_espera": 50,
        "conexiones_por_proceso": 50,
    },
    "velocidad": {
        # "auto": Cloudflare; si está bloqueado o falla, Speedtest CLI de Ookla (si está
        # instalado) y, si no, la red de servidores de Speedtest por HTTPS.
        # "cloudflare", "ookla" o "speedtest-web": usar solo ese medidor.
        "medidor": "auto",
        "duracion_segundos": 8,
        "conexiones": 4,
        # Datos máximos por sentido (descarga y subida) en Cloudflare: menos datos,
        # menos probabilidad de que Cloudflare limite pruebas seguidas.
        "limite_mb": 100,
    },
}

# Claves cuyo contenido se reemplaza completo (en las demás se combinan los valores).
REEMPLAZAR_COMPLETO = {"puertos_sensibles"}

# Los 100 puertos TCP más habituales para el escaneo rápido.
PUERTOS_COMUNES = [
    20, 21, 22, 23, 25, 53, 69, 80, 81, 88, 110, 111, 119, 123, 135, 137, 138, 139,
    143, 161, 162, 179, 389, 443, 445, 465, 500, 514, 515, 548, 554, 587, 631, 636,
    873, 902, 990, 993, 995, 1080, 1194, 1433, 1434, 1521, 1701, 1723, 1883, 1900,
    2049, 2082, 2083, 2181, 2375, 2376, 3000, 3128, 3268, 3306, 3389, 3478, 4443,
    4500, 5000, 5001, 5060, 5061, 5222, 5353, 5432, 5631, 5672, 5900, 5901, 5985,
    5986, 6379, 6443, 7001, 7070, 7547, 8000, 8008, 8080, 8081, 8086, 8088, 8443, 8888,
    9000, 9090, 9100, 9200, 9443, 10000, 11211, 27017, 32400, 37777, 49152, 50000,
]

NOMBRES_PUERTOS = {
    554: "RTSP (cámaras)", 1433: "SQL Server", 1883: "MQTT", 2375: "Docker",
    3306: "MySQL", 3389: "Escritorio remoto (RDP)", 5432: "PostgreSQL",
    5900: "VNC", 5985: "WinRM", 5986: "WinRM (HTTPS)", 6379: "Redis",
    8080: "HTTP alternativo", 8443: "HTTPS alternativo", 9100: "Impresora (RAW)",
    7547: "TR-069 (gestión remota del router)", 27017: "MongoDB", 32400: "Plex",
    37777: "DVR / cámaras",
}


def combinar(base, cambios):
    """Devuelve una copia de 'base' con los valores de 'cambios' aplicados."""
    resultado = copy.deepcopy(base)
    for clave, valor in cambios.items():
        if (isinstance(valor, dict) and isinstance(resultado.get(clave), dict)
                and clave not in REEMPLAZAR_COMPLETO):
            resultado[clave] = combinar(resultado[clave], valor)
        else:
            resultado[clave] = valor
    return resultado


MEDIDORES_VALIDOS = ("auto", "cloudflare", "ookla", "speedtest-web")


def _es_numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _valor_valido(ruta, valor, defecto):
    """Comprueba el tipo (y el rango cuando corresponde) de un valor de la configuración."""
    if ruta == "puertos_sensibles":
        return isinstance(valor, dict) and all(
            str(k).isdigit() and 1 <= int(k) <= 65535 and isinstance(v, str) for k, v in valor.items())
    if ruta == "dominios_dns":
        return isinstance(valor, list) and bool(valor) and all(isinstance(d, str) and d for d in valor)
    if ruta == "servidores_dns":
        return isinstance(valor, list) and all(
            isinstance(s, dict) and isinstance(s.get("nombre"), str) and isinstance(s.get("ip"), str)
            for s in valor)
    if ruta == "velocidad.medidor":
        return isinstance(valor, str) and valor.lower() in MEDIDORES_VALIDOS
    if ruta == "destino_internet":
        return isinstance(valor, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.\-:]*", valor))
    if _es_numero(defecto):
        return _es_numero(valor) and valor >= 0
    return isinstance(valor, type(defecto))


def validar(configuracion, base=POR_DEFECTO, prefijo=""):
    """Reemplaza por el valor por defecto lo que tenga tipo o rango inválido.

    Devuelve (claves inválidas, claves desconocidas) para avisar al usuario.
    """
    invalidas, desconocidas = [], []
    for clave in list(configuracion):
        if clave not in base:
            desconocidas.append(prefijo + clave)
            del configuracion[clave]
    for clave, defecto in base.items():
        ruta = prefijo + clave
        valor = configuracion.get(clave)
        if isinstance(defecto, dict) and clave not in REEMPLAZAR_COMPLETO:
            if not isinstance(valor, dict):
                configuracion[clave] = copy.deepcopy(defecto)
                invalidas.append(ruta)
                continue
            mas_invalidas, mas_desconocidas = validar(valor, defecto, ruta + ".")
            invalidas += mas_invalidas
            desconocidas += mas_desconocidas
        elif not _valor_valido(ruta, valor, defecto):
            configuracion[clave] = copy.deepcopy(defecto)
            invalidas.append(ruta)
    return invalidas, desconocidas


def cargar(ruta=ARCHIVO_CONFIG):
    """Devuelve (configuración, mensaje para el usuario o None)."""
    if not ruta.exists():
        return copy.deepcopy(POR_DEFECTO), None
    try:
        with open(ruta, encoding="utf-8-sig") as archivo:  # acepta archivos guardados con BOM
            cambios = json.load(archivo)
        if not isinstance(cambios, dict):
            raise ValueError("el contenido debe ser un objeto JSON { ... }")
    except (OSError, ValueError) as e:
        return (copy.deepcopy(POR_DEFECTO),
                f"No se pudo leer {ruta.name} ({e}). Se usan los valores por defecto.")

    configuracion = combinar(POR_DEFECTO, cambios)
    invalidas, desconocidas = validar(configuracion)
    mensajes = []
    if invalidas:
        mensajes.append(f"Valores inválidos en {ruta.name} (se usan los valores por defecto): "
                        + ", ".join(invalidas) + ".")
    if desconocidas:
        mensajes.append(f"Claves desconocidas en {ruta.name} (se ignoran; ¿error de escritura?): "
                        + ", ".join(desconocidas) + ".")
    return configuracion, "\n".join(mensajes) or None


CONFIG, ERROR_CONFIG = cargar()
