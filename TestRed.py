"""
TESTEO DE RED - Herramienta de diagnóstico de red para Windows y Linux.

Requisitos:
    pip install -r requirements.txt

Uso:
    python TestRed.py            menú interactivo
    python TestRed.py --help     opciones de línea de comandos

El código está en la carpeta 'testred/'.
"""

import sys

if sys.version_info < (3, 9):
    sys.exit("TestRed necesita Python 3.9 o superior "
             f"(está usando {sys.version.split()[0]}).")

try:
    from testred.cli import main
except ImportError as e:
    if getattr(e, "name", None) == "colorama":
        sys.exit("Falta instalar las dependencias. Ejecute:\n    pip install -r requirements.txt")
    raise

if __name__ == "__main__":
    sys.exit(main())
