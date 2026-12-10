"""Informe completo: ejecuta las pruebas principales y guarda TXT, HTML y JSON."""

import io
import json
import platform
import re
import socket
import sys
from datetime import datetime

from colorama import Fore

from . import VERSION, conectividad, dns, info_sistema, red_local, rendimiento, velocidad, wifi
from .gestion_informes import limpieza_automatica
from .informe_html import armar_html
from .config import CARPETA_INFORMES, CONFIG
from .consola import aviso, confirmar, error, ok, titulo
from .plataformas import plataforma
from .sistema import registrar_fallo

# Códigos de color ANSI (para limpiar los informes y detectar errores/avisos).
PATRON_ANSI = re.compile(r"\x1b\[([0-9;]*)m")
COLORES = {"31": "error", "32": "ok", "33": "aviso", "36": "titulo"}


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
        # lo consultan y esperan este error para usar la salida normal.
        raise io.UnsupportedOperation("fileno")

    def isatty(self):
        return False

    def __getattr__(self, nombre):
        # Cualquier otro atributo (encoding, errors...) se toma de la consola real.
        return getattr(self.consola, nombre)


def lineas_de(texto):
    """Separa en líneas quedándose con lo último de cada '\\r' (barras de progreso)."""
    return [linea.rsplit("\r", 1)[-1] for linea in texto.splitlines()]


def clase_de(linea):
    """'ok', 'aviso', 'error', 'titulo' o '' según el último color de la línea."""
    codigos = [c for grupo in PATRON_ANSI.findall(linea) for c in grupo.split(";")]
    return next((COLORES[c] for c in reversed(codigos) if c in COLORES), "")


def sin_color(linea):
    return PATRON_ANSI.sub("", linea)


def analizar(texto):
    """Cuenta errores y avisos de un bloque de texto con colores."""
    clases = [clase_de(linea) for linea in lineas_de(texto)]
    errores, avisos = clases.count("error"), clases.count("aviso")
    estado = "error" if errores else "aviso" if avisos else "ok"
    return errores, avisos, estado


def guardar_archivos(contenido, secciones, archivo_txt, archivo_html, archivo_json, datos):
    """Escribe el informe en TXT, HTML y JSON (lanza OSError si no se puede)."""
    CARPETA_INFORMES.mkdir(exist_ok=True)
    archivo_txt.write_text("\n".join(sin_color(l) for l in lineas_de(contenido)) + "\n",
                           encoding="utf-8")
    archivo_html.write_text(armar_html({
        "encabezado": datos["encabezado"], "equipo": datos["equipo"], "fecha": datos["fecha"],
        "sistema": datos["sistema"], "version": VERSION, "secciones": secciones,
    }), encoding="utf-8")
    archivo_json.write_text(json.dumps({
        "equipo": datos["equipo"],
        "fecha": datos["fecha"].isoformat(timespec="seconds"),
        "sistema": datos["sistema"],
        "version": VERSION,
        "resumen": {"errores": datos["errores"], "avisos": datos["avisos"],
                    "estado": "error" if datos["errores"] else "aviso" if datos["avisos"] else "ok"},
        "secciones": [{k: v for k, v in s.items() if k != "consola"} for s in secciones],
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def generar_informe(incluir_velocidad=None, abrir=None):
    """Genera el informe. Devuelve {'errores', 'avisos', 'archivos'}.

    incluir_velocidad / abrir: None = preguntar al usuario.
    """
    titulo("Informe completo de red")
    if incluir_velocidad is None:
        incluir_velocidad = confirmar("¿Incluir test de velocidad? (agrega unos 25 segundos)")

    destino = CONFIG["destino_internet"]
    pruebas = [
        ("Equipo e IP local", conectividad.mostrar_ip_local, ()),
        ("Adaptadores de red", info_sistema.info_adaptadores, ()),
        ("Señal Wi-Fi", wifi.senal_wifi, ()),
        ("Salida a internet", conectividad.verificar_internet, ()),
        ("Puerta de enlace", conectividad.testear_gateway, ()),
        ("Latencia", rendimiento.medicion_latencia, (destino,)),
        ("Resolución DNS", dns.verificar_dns, ()),
        ("Comparación de DNS", dns.comparar_dns, ()),
        ("IP pública", conectividad.ip_publica, ()),
        ("Anomalías de conexiones", red_local.deteccion_anomalias, ()),
    ]
    if incluir_velocidad:
        pruebas.append(("Test de velocidad", velocidad.test_velocidad, ()))

    fecha = datetime.now()
    equipo = socket.gethostname()
    encabezado = f"Informe de red - {equipo} - {fecha:%d/%m/%Y %H:%M}"
    sistema = f"{platform.system()} {platform.release()} ({platform.version()})"

    duplicador = Duplicador(sys.stdout)
    consola = sys.stdout
    sys.stdout = duplicador
    marcas = []
    try:
        print(encabezado)
        print(f"Sistema: {sistema}")
        print(f"Generado por TestRed {VERSION}")
        for nombre, prueba, argumentos in pruebas:
            inicio = duplicador.texto.tell()
            try:
                prueba(*argumentos)
            except KeyboardInterrupt:
                print(Fore.YELLOW + "\n[Informe interrumpido por el usuario]")
                marcas.append((nombre, inicio, duplicador.texto.tell()))
                break
            except Exception as e:  # una prueba fallida no debe cortar el informe
                registrar_fallo(f"Informe - {nombre}")
                print(Fore.RED + f"Error en '{nombre}': {type(e).__name__}: {e}")
            marcas.append((nombre, inicio, duplicador.texto.tell()))
    finally:
        sys.stdout = consola

    contenido = duplicador.texto.getvalue()
    secciones = []
    for nombre, inicio, fin in marcas:
        texto = contenido[inicio:fin]
        errores, avisos, estado = analizar(texto)
        secciones.append({"titulo": nombre, "estado": estado, "errores": errores, "avisos": avisos,
                          "lineas": [sin_color(l) for l in lineas_de(texto) if sin_color(l).strip()],
                          "consola": [(clase_de(l), sin_color(l)) for l in lineas_de(texto.strip())]})
    total_errores = sum(s["errores"] for s in secciones)
    total_avisos = sum(s["avisos"] for s in secciones)

    nombre_equipo = re.sub(r"[^\w-]", "_", equipo)
    base = CARPETA_INFORMES / f"informe_{nombre_equipo}_{fecha:%Y%m%d_%H%M%S}"
    archivo_txt, archivo_html, archivo_json = (base.with_suffix(s) for s in (".txt", ".html", ".json"))
    try:
        guardar_archivos(contenido, secciones, archivo_txt, archivo_html, archivo_json, {
            "encabezado": encabezado, "equipo": equipo, "fecha": fecha, "sistema": sistema,
            "errores": total_errores, "avisos": total_avisos})
    except OSError as e:
        error(f"\nNo se pudo guardar el informe en {CARPETA_INFORMES}: {e}")
        print("Verifique que la carpeta exista y que tenga permiso de escritura.")
        return None

    titulo("Informe guardado")
    print(f"Resultado: {total_errores} errores, {total_avisos} avisos.")
    ok(f"Texto: {archivo_txt}")
    ok(f"HTML:  {archivo_html}")
    ok(f"JSON:  {archivo_json}")
    limpieza_automatica()
    if abrir is None:
        abrir = confirmar("\n¿Abrir el informe HTML?")
    if abrir and not plataforma.abrir_archivo(archivo_html):
        aviso(f"No se pudo abrir el navegador automáticamente. Abra el archivo: {archivo_html}")

    return {"errores": total_errores, "avisos": total_avisos,
            "archivos": [archivo_txt, archivo_html, archivo_json]}
