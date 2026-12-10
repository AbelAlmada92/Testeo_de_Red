"""Ejecución de comandos del sistema y utilidades de texto generales."""

import functools
import locale
import os
import platform
import re
import subprocess
import time
import unicodedata

from .consola import aviso, error

ES_WINDOWS = platform.system() == "Windows"


def decodificar(datos):
    """Algunos comandos (netsh, PowerShell, Linux) responden en UTF-8 y otros
    (ping, ipconfig de Windows) en la página de códigos de la consola."""
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        codificacion = "oem" if ES_WINDOWS else (locale.getpreferredencoding(False) or "latin-1")
        return datos.decode(codificacion, errors="replace")


def capturar(comando, timeout=60, entorno=None):
    """Ejecuta un comando sin shell y devuelve (codigo, salida).

    codigo es None si el comando no se pudo ejecutar.
    'entorno' agrega variables de entorno (por ejemplo LC_ALL=C en Linux).
    """
    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            env={**os.environ, **entorno} if entorno else None,
        )
        return resultado.returncode, decodificar(resultado.stdout) + decodificar(resultado.stderr)
    except FileNotFoundError:
        nombre = comando[0] if isinstance(comando, list) else comando.split()[0]
        return None, f"Comando no encontrado: {nombre}"
    except subprocess.TimeoutExpired:
        return None, "Tiempo de espera agotado."
    except OSError as e:
        return None, f"No se pudo ejecutar el comando: {e}"


def mostrar(comando):
    """Ejecuta un comando mostrando su salida en vivo. Ctrl+C lo detiene."""
    try:
        return subprocess.run(comando).returncode
    except FileNotFoundError:
        error(f"Comando no encontrado: {comando[0]}")
    except KeyboardInterrupt:
        aviso("\nComando detenido por el usuario.")
    except OSError as e:
        error(f"No se pudo ejecutar el comando: {e}")
    return None


def mostrar_varios(comandos, ayuda=""):
    """Muestra la salida de una lista de comandos (o la ayuda si no hay ninguno)."""
    if not comandos:
        error(ayuda or "Esta herramienta no está disponible en este sistema.")
        return
    for comando in comandos:
        if len(comandos) > 1:
            print(f"\n$ {' '.join(comando)}")
        mostrar(comando)


def registrar_fallo(contexto):
    """Guarda el detalle técnico de un error inesperado en registros/errores.log.

    Se llama desde un 'except': el usuario ve un mensaje breve y el detalle queda
    disponible para corregir el problema. Devuelve la ruta del registro (o None).
    """
    from datetime import datetime
    import traceback

    from .config import CARPETA_REGISTROS
    try:
        CARPETA_REGISTROS.mkdir(exist_ok=True)
        archivo = CARPETA_REGISTROS / "errores.log"
        with open(archivo, "a", encoding="utf-8") as registro:
            registro.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] {contexto} "
                           f"({platform.system()} {platform.release()}, Python {platform.python_version()})\n")
            registro.write(traceback.format_exc())
        return archivo
    except OSError:
        return None


def informar_fallo(contexto, excepcion):
    """Muestra un error inesperado de forma breve y lo registra."""
    archivo = registrar_fallo(contexto)
    error(f"\nError inesperado en '{contexto}': {type(excepcion).__name__}: {excepcion}")
    if archivo:
        print(f"El detalle técnico quedó guardado en: {archivo}")


def cache_temporal(segundos):
    """Guarda el resultado de una función durante unos segundos.

    Evita repetir consultas lentas (gateway, DNS, adaptadores) dentro de un mismo
    informe. Los resultados vacíos no se guardan, para reintentar si falló.
    """
    def decorador(funcion):
        guardado = {}

        @functools.wraps(funcion)
        def envoltura(*argumentos):
            ahora = time.monotonic()
            if argumentos in guardado and ahora - guardado[argumentos][0] < segundos:
                return guardado[argumentos][1]
            valor = funcion(*argumentos)
            if valor:
                guardado[argumentos] = (ahora, valor)
            return valor

        envoltura.limpiar = guardado.clear
        return envoltura
    return decorador


def normalizar(texto):
    """'Señal ' -> 'senal' (sin acentos, minúsculas y espacios simples)."""
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().lower()


def numero(texto):
    coincidencia = re.search(r"-?\d+", texto or "")
    return int(coincidencia.group()) if coincidencia else None


def banda_normalizada(texto="", canal=None, frecuencia_mhz=None):
    """Devuelve '2.4 GHz', '5 GHz' o '6 GHz' a partir de la banda, la frecuencia o el canal."""
    if frecuencia_mhz:
        if frecuencia_mhz >= 5925:
            return "6 GHz"
        return "5 GHz" if frecuencia_mhz >= 5000 else "2.4 GHz"
    texto = normalizar(texto or "")
    if texto.startswith("6"):
        return "6 GHz"
    if texto.startswith("5") or (canal or 0) > 14:
        return "5 GHz"
    return "2.4 GHz"
