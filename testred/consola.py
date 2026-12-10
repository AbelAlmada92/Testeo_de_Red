"""Salida por pantalla con colores y lectura de datos del usuario."""

import sys

from colorama import Fore, Style, init

# Si la salida se redirige a un archivo o a otro programa (tarea programada,
# "> salida.txt"), Windows usa una codificación que no tiene caracteres como "█":
# se escribe en UTF-8 y lo que no se pueda representar se reemplaza en vez de fallar.
for _flujo in (sys.stdout, sys.stderr):
    try:
        if _flujo is not None and not _flujo.isatty():
            _flujo.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError, ValueError):
        pass

init(autoreset=True)

# Cantidad de errores mostrados (sirve para el código de salida en modo línea de comandos).
contador_errores = 0


def ok(mensaje):
    print(Fore.GREEN + mensaje)


def aviso(mensaje):
    print(Fore.YELLOW + mensaje)


def error(mensaje):
    global contador_errores
    contador_errores += 1
    print(Fore.RED + mensaje)


def titulo(mensaje):
    print(Fore.CYAN + Style.BRIGHT + f"\n=== {mensaje} ===\n")


def resaltado(mensaje):
    print(Style.BRIGHT + mensaje)


def barra(porcentaje, ancho=10):
    llenos = max(0, min(ancho, round(porcentaje / 100 * ancho)))
    return "█" * llenos + "░" * (ancho - llenos)


def progreso(texto):
    """Línea de progreso que se reescribe; solo en pantalla (no en informes ni archivos)."""
    if sys.stdout.isatty():
        print(f"\r{texto}", end="", flush=True)


def fin_progreso():
    if sys.stdout.isatty():
        print()


def formato_ms(valor):
    """7 -> '7.0' | 0.045 -> '0.05' | 123.4 -> '123'"""
    if valor < 1:
        return f"{valor:.2f}"
    return f"{valor:.1f}" if valor < 100 else f"{valor:.0f}"


def leer_opcional(mensaje):
    """Lee una respuesta opcional: si no hay entrada disponible devuelve ''."""
    try:
        return input(mensaje).strip()
    except EOFError:
        return ""


def confirmar(pregunta):
    return leer_opcional(f"{pregunta} (s/N): ").lower() in ("s", "si", "sí", "y", "yes")


def pedir(mensaje, validador, por_defecto=None):
    """Pide un dato hasta que el validador lo acepte.

    por_defecto puede ser un texto o una función que lo calcula (se usa con Enter).
    """
    if callable(por_defecto):
        por_defecto = por_defecto()
    sufijo = f" [Enter = {por_defecto}]" if por_defecto else ""
    while True:
        valor = input(f"{mensaje}{sufijo}: ").strip()
        if not valor and por_defecto is not None:
            valor = por_defecto
        try:
            return validador(valor)
        except ValueError as e:
            print(Fore.RED + str(e))
