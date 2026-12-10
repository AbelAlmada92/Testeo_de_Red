"""Limpieza de informes guardados para que no se acumulen.

Solo se tocan archivos con el formato que genera el programa
(informe_<equipo>_AAAAMMDD_HHMMSS.txt / .html / .json) dentro de la carpeta de informes.
"""

import re
from datetime import datetime

from .config import CARPETA_INFORMES, CONFIG
from .consola import aviso, confirmar, ok, titulo

PATRON_INFORME = re.compile(r"^(informe_.+_(\d{8}_\d{6}))\.(txt|html|json)$")


def listar_informes(carpeta=CARPETA_INFORMES):
    """Informes agrupados (los 3 archivos de una misma ejecución), del más nuevo al más viejo."""
    grupos = {}
    if not carpeta.is_dir():
        return []
    for archivo in carpeta.iterdir():
        coincidencia = PATRON_INFORME.match(archivo.name)
        if not coincidencia or not archivo.is_file():
            continue
        try:
            fecha = datetime.strptime(coincidencia.group(2), "%Y%m%d_%H%M%S")
        except ValueError:
            continue
        grupo = grupos.setdefault(coincidencia.group(1), {"nombre": coincidencia.group(1), "fecha": fecha,
                                                         "archivos": [], "bytes": 0})
        grupo["archivos"].append(archivo)
        grupo["bytes"] += archivo.stat().st_size
    return sorted(grupos.values(), key=lambda g: g["fecha"], reverse=True)


def informes_sobrantes(informes, conservar):
    """Los informes que quedan fuera de los 'conservar' más recientes."""
    return informes[max(0, conservar):]


def borrar(informes):
    """Borra los archivos de los informes indicados. Devuelve (archivos borrados, bytes liberados)."""
    archivos = liberados = 0
    for informe in informes:
        for archivo in informe["archivos"]:
            try:
                tamano = archivo.stat().st_size
                archivo.unlink()
            except OSError:
                continue
            archivos += 1
            liberados += tamano
    return archivos, liberados


def tamano_legible(cantidad):
    for unidad in ("bytes", "KB", "MB"):
        if cantidad < 1024 or unidad == "MB":
            return f"{cantidad:.0f} {unidad}" if unidad == "bytes" else f"{cantidad:.1f} {unidad}"
        cantidad /= 1024
    return f"{cantidad:.1f} GB"


def conservar_por_defecto():
    return str(CONFIG["informes_a_conservar"] or 0)


def limpieza_automatica(carpeta=CARPETA_INFORMES):
    """Se ejecuta después de cada informe: deja solo los N más recientes (config).

    Con 'informes_a_conservar' = 0 no se borra nada automáticamente.
    """
    conservar = int(CONFIG["informes_a_conservar"] or 0)
    if conservar <= 0:
        return 0
    sobrantes = informes_sobrantes(listar_informes(carpeta), conservar)
    if sobrantes:
        borrar(sobrantes)
        aviso(f"Se borraron {len(sobrantes)} informes antiguos (se conservan los {conservar} más "
              "recientes; se cambia con 'informes_a_conservar' en config.json).")
    return len(sobrantes)


def limpiar_informes(conservar, sin_preguntar=False, carpeta=CARPETA_INFORMES):
    """Herramienta del menú: borra los informes salvo los 'conservar' más recientes (0 = todos)."""
    titulo("Limpieza de informes")
    informes = listar_informes(carpeta)
    if not informes:
        ok(f"No hay informes guardados en {carpeta}.")
        return 0
    total = sum(i["bytes"] for i in informes)
    print(f"Informes guardados: {len(informes)} ({tamano_legible(total)}) en {carpeta}")
    print(f"Más reciente: {informes[0]['fecha']:%d/%m/%Y %H:%M} | "
          f"más antiguo: {informes[-1]['fecha']:%d/%m/%Y %H:%M}\n")

    sobrantes = informes_sobrantes(informes, conservar)
    if not sobrantes:
        ok(f"Hay {len(informes)} informes y se pidió conservar {conservar}: no hay nada para borrar.")
        return 0
    descripcion = ("todos los informes" if conservar == 0 else
                   f"{len(sobrantes)} informes (desde el {sobrantes[0]['fecha']:%d/%m/%Y %H:%M} "
                   f"hacia atrás), conservando los {conservar} más recientes")
    if not sin_preguntar and not confirmar(f"¿Borrar {descripcion}? No se puede deshacer."):
        print("No se borró nada.")
        return 0
    archivos, liberados = borrar(sobrantes)
    ok(f"Se borraron {len(sobrantes)} informes ({archivos} archivos, {tamano_legible(liberados)} liberados).")
    return len(sobrantes)
