"""Test de velocidad con respaldo automático entre tres medidores.

1. Cloudflare (speed.cloudflare.com). Cloudflare bloquea temporalmente las
   descargas si se hacen muchas pruebas seguidas (error 429). Para evitarlo se
   limita el volumen de datos de cada prueba (velocidad.limite_mb) y se reparten
   las conexiones entre t0..t3.speed.cloudflare.com. Si igual bloquea, el
   programa recuerda hasta cuándo dura el bloqueo y no lo vuelve a consultar.
2. Speedtest CLI oficial de Ookla, si está instalado (uso personal, no comercial;
   el usuario acepta la licencia la primera vez que ejecuta 'speedtest').
3. Red de servidores de Speedtest por HTTPS. No requiere instalar nada y usa
   servidores cercanos (por ejemplo, de proveedores de la misma ciudad).

En modo "auto" se usa Cloudflare y, si está bloqueado o falla, el siguiente
medidor disponible, de modo que la prueba se realiza igual.
"""

import http.client
import json
import os
import re
import shutil
import ssl
import statistics
import threading
import time
import urllib.parse

from . import VERSION
from .config import CARPETA_DATOS, CONFIG
from .consola import aviso, error, fin_progreso, formato_ms, ok, progreso, titulo
from .sistema import capturar

HOST = "speed.cloudflare.com"
HOSTS_TRANSFERENCIA = [f"t{i}.speed.cloudflare.com" for i in range(4)]
CABECERAS = {"User-Agent": f"TestRed/{VERSION}"}
TAMANO_DESCARGA = 10_000_000      # bytes por pedido de descarga
TAMANO_SUBIDA = 4 * 1024 * 1024   # bytes por pedido de subida
BLOQUE = 64 * 1024
CALENTAMIENTO = 0.5               # segundos iniciales que no se cuentan (arranque de TCP)
ARCHIVO_BLOQUEO = CARPETA_DATOS / "cloudflare_bloqueo.json"
LISTA_SERVIDORES_SPEEDTEST = ("https://www.speedtest.net/api/js/servers"
                              "?engine=js&https_functional=true&limit=10")
MEDIDORES = ("auto", "cloudflare", "ookla", "speedtest-web")


class _Detener(Exception):
    """Corta la subida en curso cuando termina la medición."""


class ServidorRechazo(Exception):
    """El servidor respondió con un error (por ejemplo 429: demasiadas pruebas seguidas)."""

    def __init__(self, codigo, espera_segundos=None):
        self.codigo = codigo
        self.espera_segundos = espera_segundos
        super().__init__(self.mensaje())

    def mensaje(self):
        if self.codigo == 429:
            texto = ("limitó temporalmente las mediciones desde su IP "
                     "(demasiadas pruebas seguidas).")
            if self.espera_segundos:
                texto += f" Se libera en unos {minutos(self.espera_segundos)} minutos."
            return texto
        return f"el servidor de medición respondió con el código HTTP {self.codigo}."


ERRORES_DE_RED = (OSError, http.client.HTTPException, ValueError, KeyError,
                  statistics.StatisticsError, ServidorRechazo)


def minutos(segundos):
    return max(1, round(segundos / 60))


def mostrar_resultado(ping, jitter, descarga, subida, medidor):
    print()
    ok(f"Ping:     {formato_ms(ping)} ms")
    ok(f"Jitter:   {formato_ms(jitter)} ms")
    ok(f"Descarga: {descarga:.2f} Mbps")
    ok(f"Subida:   {subida:.2f} Mbps")
    return {"ping_ms": ping, "jitter_ms": jitter, "descarga_mbps": descarga,
            "subida_mbps": subida, "medidor": medidor}


def jitter_de(tiempos):
    """Variación media entre mediciones consecutivas (ms)."""
    return statistics.mean(abs(a - b) for a, b in zip(tiempos, tiempos[1:]))


# ---------------------------------------------------------------------------
# Bloqueo de Cloudflare recordado entre ejecuciones
# ---------------------------------------------------------------------------

def segundos_de_bloqueo(ahora=None):
    """Segundos que faltan para que Cloudflare vuelva a aceptar pruebas (0 si no hay bloqueo)."""
    try:
        hasta = json.loads(ARCHIVO_BLOQUEO.read_text(encoding="utf-8"))["hasta"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return max(0, hasta - (ahora or time.time()))


def guardar_bloqueo(espera_segundos):
    try:
        CARPETA_DATOS.mkdir(exist_ok=True)
        ARCHIVO_BLOQUEO.write_text(json.dumps({"hasta": time.time() + (espera_segundos or 3600)}),
                                   encoding="utf-8")
    except OSError:
        pass


def borrar_bloqueo():
    try:
        ARCHIVO_BLOQUEO.unlink()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Transferencia genérica (sirve para Cloudflare y para los servidores de Speedtest)
# ---------------------------------------------------------------------------

def _conexion(host=HOST, puerto=443):
    return http.client.HTTPSConnection(host, puerto, timeout=15, context=ssl.create_default_context())


def verificar_respuesta(respuesta):
    """Lanza ServidorRechazo si la respuesta no es 200 (el cuerpo de error no es una medición)."""
    if respuesta.status != 200:
        respuesta.read()
        espera = respuesta.getheader("Retry-After")
        raise ServidorRechazo(respuesta.status, int(espera) if espera and espera.isdigit() else None)


def trabajo_descarga(destinos, ruta):
    """destinos: lista de (host, puerto). ruta(): camino del pedido de descarga."""
    def descargar(indice, contador, detener):
        conexion = _conexion(*destinos[indice % len(destinos)])
        try:
            while not detener.is_set():
                conexion.request("GET", ruta(), headers=CABECERAS)
                respuesta = conexion.getresponse()
                verificar_respuesta(respuesta)
                while True:
                    bloque = respuesta.read(BLOQUE)
                    if not bloque:
                        break
                    contador[indice] += len(bloque)
                    if detener.is_set():
                        return
        finally:
            conexion.close()
    return descargar


def trabajo_subida(destinos, ruta):
    def subir(indice, contador, detener):
        datos = os.urandom(BLOQUE)
        cantidad_bloques = TAMANO_SUBIDA // BLOQUE

        def cuerpo():
            for _ in range(cantidad_bloques):
                if detener.is_set():
                    raise _Detener
                yield datos
                contador[indice] += BLOQUE

        cabeceras = {**CABECERAS, "Content-Type": "application/octet-stream",
                     "Content-Length": str(cantidad_bloques * BLOQUE)}
        conexion = _conexion(*destinos[indice % len(destinos)])
        try:
            while not detener.is_set():
                conexion.request("POST", ruta(), body=cuerpo(), headers=cabeceras)
                respuesta = conexion.getresponse()
                verificar_respuesta(respuesta)
                respuesta.read()
        except _Detener:
            pass
        finally:
            conexion.close()
    return subir


def medir_transferencia(trabajo, duracion, conexiones, limite_bytes, etiqueta):
    """Ejecuta 'trabajo' en varias conexiones y devuelve los Mbps medidos.

    Termina al cumplirse 'duracion' segundos o al transferir 'limite_bytes'
    (lo que ocurra primero), para no gastar datos de más. No cuenta el primer
    medio segundo (arranque de TCP).
    """
    contador = [0] * conexiones
    errores = []
    detener = threading.Event()

    def ejecutar(indice):
        try:
            trabajo(indice, contador, detener)
        except Exception as e:  # se informa al final
            errores.append(e)
            if isinstance(e, ServidorRechazo):
                detener.set()

    hilos = [threading.Thread(target=ejecutar, args=(i,), daemon=True) for i in range(conexiones)]
    inicio = time.monotonic()
    for hilo in hilos:
        hilo.start()

    fin = inicio + duracion
    bytes_base, tiempo_base = 0, inicio
    medido = False
    ultimo_aviso = inicio
    while time.monotonic() < fin and not detener.is_set():
        time.sleep(0.1)
        ahora = time.monotonic()
        total = sum(contador)
        if not medido and ahora - inicio >= CALENTAMIENTO:
            bytes_base, tiempo_base, medido = total, ahora, True
        if total >= limite_bytes or not any(h.is_alive() for h in hilos):
            break
        if ahora - ultimo_aviso >= 1 and ahora > tiempo_base:
            progreso(f"{etiqueta}: {(total - bytes_base) * 8 / (ahora - tiempo_base) / 1e6:8.2f} Mbps")
            ultimo_aviso = ahora
    detener.set()
    bytes_fin, tiempo_fin = sum(contador), time.monotonic()
    fin_progreso()

    for hilo in hilos:
        hilo.join(timeout=5)
    rechazo = next((e for e in errores if isinstance(e, ServidorRechazo)), None)
    if rechazo:
        raise rechazo
    if bytes_fin == bytes_base:
        raise errores[0] if errores else OSError("no se recibieron datos del servidor")
    return (bytes_fin - bytes_base) * 8 / max(0.001, tiempo_fin - tiempo_base) / 1_000_000


def parametros():
    configuracion = CONFIG["velocidad"]
    return (max(3, int(configuracion["duracion_segundos"])),
            max(1, int(configuracion["conexiones"])),
            max(10, int(configuracion.get("limite_mb", 100))) * 1_000_000)


# ---------------------------------------------------------------------------
# 1. Cloudflare
# ---------------------------------------------------------------------------

def latencia_de_respuesta(server_timing, total_ms):
    """Latencia de red (ms) de un pedido.

    Cloudflare informa en 'Server-Timing' el RTT de TCP que mide el servidor
    ('cfL4;desc="?proto=TCP&rtt=6506..."', en microsegundos): es el valor más
    preciso. Si no está, se usa el tiempo total menos el tiempo de proceso ('dur=').
    """
    rtt = re.search(r"[?&]rtt=(\d+)", server_timing or "")
    if rtt:
        return int(rtt.group(1)) / 1000
    proceso = sum(float(d) for d in re.findall(r"dur=([\d.]+)", server_timing or ""))
    return max(0.0, total_ms - proceso)


def parsear_trace(texto):
    """'colo=EZE\\nloc=AR\\n...' (cdn-cgi/trace) -> diccionario."""
    return dict(linea.split("=", 1) for linea in texto.splitlines() if "=" in linea)


def info_servidor():
    """Centro de datos de Cloudflare usado (código de aeropuerto) y país del cliente."""
    conexion = _conexion()
    try:
        conexion.request("GET", "/cdn-cgi/trace", headers=CABECERAS)
        return parsear_trace(conexion.getresponse().read().decode("utf-8", errors="replace"))
    finally:
        conexion.close()


def medir_latencia(cantidad=10):
    """Mide sobre una conexión ya abierta. Devuelve (latencias, tiempos totales) en ms.

    El jitter se calcula con los tiempos totales: el RTT del servidor es un promedio
    suavizado y casi no muestra la variación real.
    """
    conexion = _conexion()
    tiempos = []
    totales = []
    try:
        conexion.connect()
        for _ in range(cantidad):
            inicio = time.perf_counter()
            conexion.request("GET", "/__down?bytes=0", headers=CABECERAS)
            respuesta = conexion.getresponse()
            verificar_respuesta(respuesta)
            respuesta.read()
            total = (time.perf_counter() - inicio) * 1000
            server_timing = ", ".join(valor for nombre, valor in respuesta.getheaders()
                                      if nombre.lower() == "server-timing")
            tiempos.append(latencia_de_respuesta(server_timing, total))
            totales.append(total)
    finally:
        conexion.close()
    return tiempos, totales


def test_cloudflare():
    """Devuelve el resultado o lanza ServidorRechazo / OSError."""
    duracion, conexiones, limite = parametros()
    print(f"Medidor: Cloudflare ({HOST}).")
    try:
        datos = info_servidor()
        print(f"Centro de datos: {datos.get('colo', '-')} (código de aeropuerto) | "
              f"País detectado: {datos.get('loc', '-')}")
    except (OSError, http.client.HTTPException):  # la ubicación es solo informativa
        pass

    latencias, totales = medir_latencia()
    destinos = [(host, 443) for host in HOSTS_TRANSFERENCIA]
    print(f"Midiendo descarga y subida (hasta {duracion} s o {limite // 1_000_000} MB cada una)...")
    descarga = medir_transferencia(trabajo_descarga(destinos, lambda: f"/__down?bytes={TAMANO_DESCARGA}"),
                                   duracion, conexiones, limite, "Descarga")
    subida = medir_transferencia(trabajo_subida(destinos, lambda: "/__up"),
                                 duracion, conexiones, limite, "Subida")
    borrar_bloqueo()
    return mostrar_resultado(statistics.median(latencias), jitter_de(totales),
                             descarga, subida, "Cloudflare")


# ---------------------------------------------------------------------------
# 2. Speedtest CLI de Ookla (programa instalado)
# ---------------------------------------------------------------------------

def buscar_ookla():
    """Ruta del Speedtest CLI oficial de Ookla, o None.

    Se distingue del comando 'speedtest' de la librería Python speedtest-cli,
    que tiene el mismo nombre.
    """
    ruta = shutil.which("speedtest")
    if not ruta:
        return None
    _, salida = capturar([ruta, "--version"], timeout=15)
    return ruta if "ookla" in salida.lower() else None


def parsear_ookla(salida):
    """Resultado JSON de 'speedtest --format=json' -> (dict, None) o (None, mensaje de error)."""
    resultado = None
    mensajes = []
    for linea in salida.splitlines():
        linea = linea.strip()
        if not linea.startswith("{"):
            if linea:
                mensajes.append(linea)
            continue
        try:
            datos = json.loads(linea)
        except ValueError:
            continue
        if datos.get("type") == "result":
            resultado = datos
        elif datos.get("level") == "error" or datos.get("error"):
            mensajes.append(datos.get("message") or datos.get("error"))
    if not resultado:
        return None, " ".join(str(m) for m in mensajes) or "sin resultado"
    servidor = resultado.get("server", {})
    return {
        "ping_ms": float(resultado["ping"]["latency"]),
        "jitter_ms": float(resultado["ping"].get("jitter", 0)),
        "descarga_mbps": resultado["download"]["bandwidth"] * 8 / 1_000_000,
        "subida_mbps": resultado["upload"]["bandwidth"] * 8 / 1_000_000,
        "servidor": f"{servidor.get('name', '-')} ({servidor.get('location', '-')}, "
                    f"{servidor.get('country', '-')})",
        "url": resultado.get("result", {}).get("url", ""),
    }, None


def test_ookla(ruta):
    """Devuelve el resultado o lanza OSError con el motivo."""
    print("Medidor: Speedtest CLI de Ookla. Demora unos 30 segundos...")
    _, salida = capturar([ruta, "--format=json", "--progress=no"], timeout=180)
    datos, problema = parsear_ookla(salida)
    if not datos:
        if "licen" in (problema + salida).lower():
            raise OSError("falta aceptar la licencia de Ookla: ejecute 'speedtest' una vez en "
                          "una terminal, lea los términos y responda 'YES'")
        raise OSError(f"Speedtest de Ookla no pudo medir: {problema}")
    print(f"Servidor: {datos['servidor']}")
    resultado = mostrar_resultado(datos["ping_ms"], datos["jitter_ms"], datos["descarga_mbps"],
                                  datos["subida_mbps"], "Speedtest CLI (Ookla)")
    if datos["url"]:
        print(f"Resultado en línea: {datos['url']}")
    return resultado


# ---------------------------------------------------------------------------
# 3. Red de servidores de Speedtest por HTTPS (sin instalar nada)
# ---------------------------------------------------------------------------

def parsear_servidores_speedtest(datos):
    """Lista JSON de speedtest.net -> [{nombre, proveedor, host, puerto, distancia}]."""
    if not isinstance(datos, list):
        raise ValueError("la lista de servidores de Speedtest tiene un formato inesperado")
    servidores = []
    for s in datos:
        if not isinstance(s, dict):
            continue
        host, _, puerto = str(s.get("host", "")).partition(":")
        if not host:
            continue
        servidores.append({
            "nombre": f"{s.get('name', '?')}, {s.get('country', '?')}",
            "proveedor": s.get("sponsor", "?"),
            "host": host,
            "puerto": int(puerto) if puerto.isdigit() else 443,
            "distancia": s.get("distance"),
        })
    return servidores


def obtener_servidores_speedtest():
    url = urllib.parse.urlsplit(LISTA_SERVIDORES_SPEEDTEST)
    conexion = _conexion(url.hostname)
    try:
        conexion.request("GET", f"{url.path}?{url.query}", headers=CABECERAS)
        respuesta = conexion.getresponse()
        verificar_respuesta(respuesta)
        return parsear_servidores_speedtest(json.loads(respuesta.read().decode("utf-8")))
    finally:
        conexion.close()


def latencias_speedtest(servidor, cantidad):
    """Tiempos (ms) de pedidos a /latency.txt sobre una conexión ya abierta."""
    conexion = _conexion(servidor["host"], servidor["puerto"])
    tiempos = []
    try:
        conexion.connect()
        for _ in range(cantidad):
            inicio = time.perf_counter()
            conexion.request("GET", f"/latency.txt?x={time.time_ns()}", headers=CABECERAS)
            respuesta = conexion.getresponse()
            verificar_respuesta(respuesta)
            respuesta.read()
            tiempos.append((time.perf_counter() - inicio) * 1000)
    finally:
        conexion.close()
    return tiempos


def elegir_servidor_speedtest(servidores, candidatos=5):
    """El de menor latencia entre los más cercanos, con sus tiempos medidos."""
    mejor = None
    for servidor in servidores[:candidatos]:
        try:
            tiempos = latencias_speedtest(servidor, 3)
        except ERRORES_DE_RED:
            continue
        if mejor is None or min(tiempos) < min(mejor[1]):
            mejor = (servidor, tiempos)
    if not mejor:
        raise OSError("ningún servidor de Speedtest respondió")
    return mejor


def test_speedtest_web():
    """Devuelve el resultado o lanza OSError."""
    duracion, conexiones, limite = parametros()
    print("Medidor: red de servidores de Speedtest (HTTPS, sin instalar nada).")
    servidor, _ = elegir_servidor_speedtest(obtener_servidores_speedtest())
    distancia = f", a {servidor['distancia']} km" if servidor["distancia"] is not None else ""
    print(f"Servidor: {servidor['proveedor']} ({servidor['nombre']}{distancia})")

    tiempos = latencias_speedtest(servidor, 10)
    destinos = [(servidor["host"], servidor["puerto"])]
    print(f"Midiendo descarga y subida (hasta {duracion} s o {limite // 1_000_000} MB cada una)...")
    descarga = medir_transferencia(
        trabajo_descarga(destinos, lambda: f"/download?nocache={time.time_ns()}&size={TAMANO_DESCARGA}"),
        duracion, conexiones, limite, "Descarga")
    subida = medir_transferencia(trabajo_subida(destinos, lambda: f"/upload?nocache={time.time_ns()}"),
                                 duracion, conexiones, limite, "Subida")
    return mostrar_resultado(statistics.median(tiempos), jitter_de(tiempos), descarga, subida,
                             f"Speedtest ({servidor['proveedor']})")


# ---------------------------------------------------------------------------
# Test de velocidad (elige el medidor y usa respaldos)
# ---------------------------------------------------------------------------

def test_velocidad():
    titulo("Test de velocidad")
    medidor = str(CONFIG["velocidad"].get("medidor", "auto")).lower()
    if medidor not in MEDIDORES:
        aviso(f"Medidor '{medidor}' desconocido en config.json (opciones: {', '.join(MEDIDORES)}). "
              "Se usa 'auto'.\n")
        medidor = "auto"

    intentos = []  # (nombre, función) en orden de preferencia
    if medidor in ("auto", "cloudflare"):
        bloqueo = segundos_de_bloqueo()
        if bloqueo:
            # No se consulta: cada intento durante el bloqueo puede alargarlo.
            aviso(f"Cloudflare limitó temporalmente las mediciones desde su IP "
                  f"(se libera en unos {minutos(bloqueo)} minutos).")
        else:
            intentos.append(("Cloudflare", test_cloudflare))
    if medidor in ("auto", "ookla"):
        ruta = buscar_ookla()
        if ruta:
            intentos.append(("Speedtest CLI", lambda: test_ookla(ruta)))
        elif medidor == "ookla":
            aviso("No está instalado el Speedtest CLI de Ookla "
                  "(Windows: winget install Ookla.Speedtest.CLI).")
    if medidor in ("auto", "speedtest-web"):
        intentos.append(("servidores de Speedtest", test_speedtest_web))

    for posicion, (nombre, funcion) in enumerate(intentos):
        if posicion or (medidor == "auto" and segundos_de_bloqueo()):
            aviso(f"Se usa como alternativa: {nombre}.\n")
        try:
            return funcion()
        except ERRORES_DE_RED as e:
            fin_progreso()
            if isinstance(e, ServidorRechazo) and e.codigo == 429 and nombre == "Cloudflare":
                guardar_bloqueo(e.espera_segundos)
            aviso(f"\n{nombre}: {e}")

    if not intentos:
        error("No hay ningún medidor disponible con la configuración actual.")
    else:
        error("No se pudo medir la velocidad con ningún medidor.")
    return None
