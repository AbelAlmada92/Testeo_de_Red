"""Punto de entrada: menú interactivo o modo línea de comandos.

Ejemplos:
    python TestRed.py                              menú interactivo
    python TestRed.py --listar                     lista las herramientas
    python TestRed.py --herramienta latencia 1.1.1.1
    python TestRed.py --herramienta monitor 5 60   monitor cada 5 s durante 60 min
    python TestRed.py --informe --velocidad        informe completo sin preguntas

Código de salida: 0 = sin errores, 1 = se detectaron errores, 2 = uso incorrecto.
"""

import argparse
import sys

from . import VERSION, consola
from .config import ERROR_CONFIG
from .consola import aviso, error
from .plataformas import SISTEMAS_SOPORTADOS, plataforma
from .sistema import informar_fallo


def crear_parser():
    parser = argparse.ArgumentParser(
        prog="TestRed",
        description="Herramienta de diagnóstico de red para Windows y Linux. "
                    "Sin argumentos abre el menú interactivo.",
        epilog="Ejemplos: --herramienta latencia 1.1.1.1 | --herramienta monitor 5 60 | "
               "--informe --velocidad",
    )
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--listar", action="store_true",
                       help="lista las herramientas disponibles y sus datos")
    grupo.add_argument("--herramienta", nargs="+", metavar="ID",
                       help="ejecuta una herramienta: ID seguido de sus datos (ver --listar)")
    grupo.add_argument("--informe", action="store_true",
                       help="genera el informe completo sin hacer preguntas")
    grupo.add_argument("--limpiar-informes", type=int, metavar="N",
                       help="borra los informes guardados salvo los N más recientes "
                            "(0 = todos), sin pedir confirmación")
    parser.add_argument("--velocidad", action="store_true",
                        help="con --informe: incluye el test de velocidad")
    parser.add_argument("--abrir", action="store_true",
                        help="con --informe: abre el informe HTML al terminar")
    parser.add_argument("--version", action="version", version=f"TestRed {VERSION}")
    return parser


def listar():
    from .menu import CATEGORIAS, INFORME
    for nombre, herramientas in CATEGORIAS + [("Informe", [INFORME])]:
        print(f"\n{nombre}:")
        for h in herramientas:
            datos = " ".join(
                f"[{d.nombre}]" if d.por_defecto is not None else f"<{d.nombre}>" for d in h.datos
            )
            print(f"  {h.id:<17} {datos:<26} {h.texto}")
    print("\n<dato> = obligatorio | [dato] = opcional (usa el valor por defecto)")


def convertir_datos(herramienta, valores):
    """Convierte los textos de la línea de comandos con los validadores de la herramienta."""
    if len(valores) > len(herramienta.datos):
        raise ValueError(f"'{herramienta.id}' recibe como máximo {len(herramienta.datos)} datos.")
    argumentos = []
    for i, dato in enumerate(herramienta.datos):
        if i < len(valores):
            texto = valores[i]
        else:
            texto = dato.valor_por_defecto()
            if texto is None:
                raise ValueError(f"Falta el dato obligatorio <{dato.nombre}> para '{herramienta.id}'.")
        argumentos.append(dato.validador(texto))
    return argumentos


def ejecutar_herramienta(valores):
    from .menu import buscar
    herramienta = buscar(valores[0])
    if not herramienta:
        error(f"Herramienta desconocida: '{valores[0]}'. Use --listar para ver las disponibles.")
        return 2
    try:
        argumentos = convertir_datos(herramienta, valores[1:])
    except ValueError as e:
        error(str(e))
        return 2

    consola.contador_errores = 0
    try:
        herramienta.funcion(*argumentos)
    except KeyboardInterrupt:
        aviso("\nInterrumpido por el usuario.")
        return 130
    except EOFError:
        error("La herramienta necesita datos que no se pudieron leer (entrada no interactiva).")
        return 2
    except Exception as e:
        informar_fallo(herramienta.texto, e)
        return 1
    return 1 if consola.contador_errores else 0


def main(argumentos=None):
    args = crear_parser().parse_args(argumentos)

    if plataforma is None:
        error(f"Sistema operativo no soportado. TestRed funciona en {SISTEMAS_SOPORTADOS}.")
        return 2
    if ERROR_CONFIG:
        aviso(ERROR_CONFIG)

    if args.listar:
        listar()
        return 0
    if args.herramienta:
        return ejecutar_herramienta(args.herramienta)
    if args.limpiar_informes is not None:
        if args.limpiar_informes < 0:
            error("--limpiar-informes necesita un número mayor o igual a 0.")
            return 2
        from .gestion_informes import limpiar_informes
        limpiar_informes(args.limpiar_informes, sin_preguntar=True)
        return 0
    if args.informe:
        from .informe import generar_informe
        try:
            resultado = generar_informe(incluir_velocidad=args.velocidad, abrir=args.abrir)
        except KeyboardInterrupt:
            return 130
        except Exception as e:
            informar_fallo("Informe completo", e)
            return 1
        if resultado is None:
            return 1
        return 1 if resultado["errores"] else 0
    if args.velocidad or args.abrir:
        error("--velocidad y --abrir solo se usan junto con --informe.")
        return 2

    from .menu import principal
    principal()
    return 0


if __name__ == "__main__":
    sys.exit(main())
