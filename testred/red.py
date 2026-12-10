"""Funciones de red compartidas por todas las herramientas."""

import csv
import ipaddress
import json
import random
import re
import socket
import struct
import time
import urllib.error
import urllib.request

from . import VERSION
from .config import CARPETA_DATOS, CONFIG, NOMBRES_PUERTOS
from .consola import aviso, confirmar, error, formato_ms, ok
from .plataformas import plataforma
from .sistema import cache_temporal, capturar

# Tiempo de respuesta del ping en Windows (español/inglés) y Linux:
# "tiempo=12ms", "tiempo<1m" (Windows en español), "time<1ms", "time=0.045 ms".
PATRON_TIEMPO_PING = re.compile(r"(?:tiempo|time)\s*[=<]\s*(\d+(?:[.,]\d+)?)\s*ms?\b",
                                re.IGNORECASE)

URL_FABRICANTES = "https://standards-oui.ieee.org/oui/oui.csv"
ARCHIVO_FABRICANTES = CARPETA_DATOS / "oui.csv"


def destino_internet():
    return CONFIG["destino_internet"]


def umbral(nombre):
    return CONFIG["umbrales"][nombre]


# ---------------------------------------------------------------------------
# Ping
# ---------------------------------------------------------------------------

def tiempos_ping(salida):
    return [float(t.replace(",", ".")) for t in PATRON_TIEMPO_PING.findall(salida)]


def medir_ping(destino, cantidad=4, espera_ms=2000):
    """Hace ping y devuelve (lista de tiempos en ms, salida completa)."""
    _, salida = capturar(plataforma.comando_ping(destino, cantidad, espera_ms),
                         timeout=cantidad * (espera_ms / 1000 + 1) + 10,
                         entorno=plataforma.ENTORNO)
    return tiempos_ping(salida), salida


def responde_ping(comando):
    _, salida = capturar(comando, timeout=10, entorno=plataforma.ENTORNO)
    return bool(PATRON_TIEMPO_PING.search(salida))


def resumen_ping(destino, cantidad=4, mostrar_salida=True):
    """Hace ping, muestra estadísticas y devuelve (promedio_ms, perdida_%) o None."""
    print(f"Ping a {destino} ({cantidad} paquetes)...")
    tiempos, salida = medir_ping(destino, cantidad)

    if mostrar_salida:
        print(salida.strip())

    if not tiempos:
        error(f"\nSin respuesta de {destino}.")
        return None

    perdida = max(0.0, (cantidad - len(tiempos)) / cantidad * 100)
    promedio = sum(tiempos) / len(tiempos)
    jitter = (
        sum(abs(a - b) for a, b in zip(tiempos, tiempos[1:])) / (len(tiempos) - 1)
        if len(tiempos) > 1 else 0
    )

    print(f"\nRecibidos: {len(tiempos)}/{cantidad} | Pérdida: {perdida:.0f}%")
    print(f"Mínimo: {formato_ms(min(tiempos))} ms | Máximo: {formato_ms(max(tiempos))} ms | "
          f"Promedio: {formato_ms(promedio)} ms | Jitter: {formato_ms(jitter)} ms")

    if perdida > 0:
        aviso(f"Atención: se perdió el {perdida:.0f}% de los paquetes.")
    return promedio, perdida


def calificar(ms, bueno, aceptable, nombre="Latencia"):
    """Muestra la latencia en verde, amarillo o rojo según los umbrales."""
    if ms <= bueno:
        ok(f"{nombre}: NORMAL ({formato_ms(ms)} ms)")
    elif ms <= aceptable:
        aviso(f"{nombre}: ALTA ({formato_ms(ms)} ms)")
    else:
        error(f"{nombre}: MUY ALTA ({formato_ms(ms)} ms)")


# ---------------------------------------------------------------------------
# Datos de la red local (con caché de unos segundos)
# ---------------------------------------------------------------------------

@cache_temporal(30)
def obtener_ip_local():
    """IP de la interfaz que sale a internet (no envía datos)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((destino_internet(), 80))
            return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None


@cache_temporal(30)
def obtener_red_local():
    """IP local con su máscara, por ejemplo 192.168.100.63/24."""
    ip = obtener_ip_local()
    if not ip:
        return None
    prefijo = plataforma.prefijo_de(ip) or 24
    return ipaddress.IPv4Interface(f"{ip}/{prefijo}")


@cache_temporal(30)
def obtener_gateway():
    return plataforma.obtener_gateway()


@cache_temporal(60)
def obtener_dns_sistema():
    return plataforma.obtener_dns_sistema(obtener_ip_local())


# ---------------------------------------------------------------------------
# DNS directo (sin caché del sistema)
# ---------------------------------------------------------------------------

def armar_consulta_dns(identificador, dominio):
    """Paquete de consulta DNS tipo A con recursión."""
    cabecera = struct.pack(">HHHHHH", identificador, 0x0100, 1, 0, 0, 0)
    pregunta = b"".join(bytes([len(parte)]) + parte.encode("ascii")
                        for parte in dominio.rstrip(".").split("."))
    return cabecera + pregunta + b"\x00" + struct.pack(">HH", 1, 1)


def codigo_respuesta_dns(datos, identificador):
    """Código de respuesta (0 = correcto) o None si el paquete no corresponde."""
    if len(datos) < 12 or struct.unpack(">H", datos[:2])[0] != identificador:
        return None
    return datos[3] & 0x0F


def consulta_dns(servidor, dominio, timeout=2.0):
    """Consulta DNS directa al servidor. Devuelve el tiempo en ms o None si falla."""
    identificador = random.randint(0, 0xFFFF)
    paquete = armar_consulta_dns(identificador, dominio)
    try:
        familia, _, _, _, direccion = socket.getaddrinfo(servidor, 53, type=socket.SOCK_DGRAM)[0]
        with socket.socket(familia, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            inicio = time.perf_counter()
            s.sendto(paquete, direccion)
            while True:
                datos, _ = s.recvfrom(4096)
                codigo = codigo_respuesta_dns(datos, identificador)
                if codigo is not None:
                    break
            ms = (time.perf_counter() - inicio) * 1000
    except OSError:
        return None
    return ms if codigo == 0 else None


# ---------------------------------------------------------------------------
# Puertos, fabricantes y servicios web
# ---------------------------------------------------------------------------

def puerto_de(direccion):
    """'0.0.0.0:135', '[::]:135' o '127.0.0.53%lo:53' -> '135' / '53'."""
    return direccion.rsplit(":", 1)[-1]


def nombre_puerto(puerto):
    if puerto in NOMBRES_PUERTOS:
        return NOMBRES_PUERTOS[puerto]
    try:
        return socket.getservbyport(puerto, "tcp").upper()
    except OSError:
        return ""


def puertos_sensibles():
    return CONFIG["puertos_sensibles"]


_fabricantes = None


def cargar_fabricantes():
    """Diccionario prefijo MAC (6 hex) -> fabricante, desde la base pública de la IEEE."""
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

