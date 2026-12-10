"""Selección de la implementación según el sistema operativo.

Ambos módulos (windows y linux) ofrecen las mismas funciones; el resto del
programa usa siempre 'plataforma.funcion()' sin preocuparse del sistema.
"""

import platform as _platform

SISTEMAS_SOPORTADOS = "Windows y Linux"

if _platform.system() == "Windows":
    from . import windows as plataforma
elif _platform.system() == "Linux":
    from . import linux as plataforma
else:
    plataforma = None
