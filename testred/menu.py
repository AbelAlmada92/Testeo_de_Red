"""Registro de herramientas y menú interactivo.

Cada herramienta tiene un identificador (para la línea de comandos), un texto
para el menú, la función que la ejecuta y los datos que necesita.
"""

import sys
from dataclasses import dataclass, field
from typing import Callable

from colorama import Fore, Style

from . import (VERSION, conectividad, dns, gestion_informes, info_sistema, informe, red_local,
               rendimiento, utilidades, validadores, velocidad, wifi)
from .config import CONFIG
from .consola import aviso, pedir
from .plataformas import plataforma
from .red import obtener_red_local
from .sistema import informar_fallo


@dataclass
class Dato:
    """Un dato que pide la herramienta: se usa en el menú y en la línea de comandos."""
    nombre: str
    mensaje: str
    validador: Callable
    por_defecto: object = None  # texto, función que lo calcula, o None si es obligatorio

    def valor_por_defecto(self):
        return self.por_defecto() if callable(self.por_defecto) else self.por_defecto


@dataclass
class Herramienta:
    id: str
    texto: str
    funcion: Callable
    datos: list = field(default_factory=list)


def _destino(por_defecto=None, mensaje="Ingrese IP o dominio"):
    return Dato("destino", mensaje, validadores.destino, por_defecto)


def _destino_internet():
    return CONFIG["destino_internet"]


def _red_local_texto():
    red = obtener_red_local()
    return str(red) if red else None


CATEGORIAS = [
    ("Conectividad", [
        Herramienta("ping", "Verificar conexión a internet (ping)", conectividad.ping_google),
        Herramienta("ip-local", "Mostrar IP local", conectividad.mostrar_ip_local),
        Herramienta("salida-internet", "Verificación de salida a internet",
                    conectividad.verificar_internet),
        Herramienta("gateway", "Obtener y testear puerta de enlace", conectividad.testear_gateway),
        Herramienta("ip-publica", "IP pública y proveedor", conectividad.ip_publica),
        Herramienta("sitio", "Chequeo de sitio web (HTTP y certificado SSL)",
                    conectividad.chequear_sitio,
                    [Dato("url", "Ingrese sitio web", validadores.url, "https://www.google.com")]),
    ]),
    ("Latencia y rendimiento", [
        Herramienta("latencia", "Medición de latencia", rendimiento.medicion_latencia,
                    [_destino(_destino_internet)]),
        Herramienta("diagnostico", "Diagnóstico de latencia de un servicio",
                    rendimiento.diagnostico_latencia_servicio, [_destino("www.google.com")]),
        Herramienta("ping-continuo", "Ping infinito", rendimiento.ping_infinito,
                    [_destino(_destino_internet)]),
        Herramienta("monitor", "Monitor de cortes (con registro CSV)", rendimiento.monitor_cortes,
                    [Dato("intervalo", "Segundos entre chequeos (1-60)",
                          validadores.entero(1, 60), "5"),
                     Dato("duracion", "Duración en minutos (0 = hasta CTRL+C)",
                          validadores.entero(0, 10080), "0")]),
        Herramienta("velocidad", "Test de velocidad (descarga / subida / ping)",
                    velocidad.test_velocidad),
        Herramienta("mtu", "Prueba de MTU", rendimiento.prueba_mtu, [_destino(_destino_internet)]),
    ]),
    ("DNS", [
        Herramienta("dns", "Resolución y latencia de DNS", dns.verificar_dns),
        Herramienta("comparar-dns", "Comparar servidores DNS", dns.comparar_dns),
        Herramienta("nslookup", "Consulta DNS (nslookup)", dns.ejecutar_nslookup,
                    [_destino("www.google.com", "Ingrese dominio")]),
    ]),
    ("Wi-Fi", [
        Herramienta("wifi-senal", "Calidad de señal Wi-Fi", wifi.senal_wifi),
        Herramienta("wifi-redes", "Redes cercanas y saturación de canales", wifi.redes_cercanas),
        Herramienta("wifi-claves", "Ver redes Wi-Fi guardadas y su contraseña",
                    wifi.wifi_contrasenas),
    ]),
    ("Red local y seguridad", [
        Herramienta("escaneo-red", "Escaneo de la red local (dispositivos conectados)",
                    red_local.escanear_red_local),
        Herramienta("vecinos", "Tabla ARP / vecinos de la red local", red_local.mostrar_vecinos),
        Herramienta("puerto", "Prueba de un puerto (Telnet)", red_local.probar_puerto,
                    [_destino(), Dato("puerto", "Ingrese puerto (1-65535)", validadores.puerto)]),
        Herramienta("escaneo-puertos", "Escaneo de puertos de un equipo",
                    red_local.escanear_puertos,
                    [_destino(),
                     Dato("puertos", "Puertos [Enter = 100 más comunes | rango, ej: 1-1024 | "
                                     "lista, ej: 22,80,443]", validadores.rango_puertos, "")]),
        Herramienta("conexiones", "Puertos en escucha y procesos (netstat / ss)",
                    red_local.mostrar_conexiones),
        Herramienta("anomalias", "Detección de anomalías", red_local.deteccion_anomalias),
    ]),
    ("Información del sistema", [
        Herramienta("config-red", "Mostrar configuración de red", info_sistema.mostrar_config_red),
        Herramienta("config-completa", "Configuración de red completa",
                    info_sistema.mostrar_config_completa),
        Herramienta("adaptadores", "Información de adaptadores (MAC, velocidad, estado)",
                    info_sistema.info_adaptadores),
        Herramienta("rutas", "Tabla de ruteo", info_sistema.mostrar_rutas),
        Herramienta("traza", "Traza de ruta (tracert / traceroute)", info_sistema.ejecutar_traza,
                    [_destino("www.google.com")]),
        Herramienta("traza-perdidas", "Ruta con pérdidas por salto (pathping / mtr)",
                    info_sistema.ejecutar_traza_perdidas, [_destino("www.google.com")]),
    ]),
    ("Utilidades", [
        Herramienta("subred", "Calculadora de subredes", utilidades.calculadora_subredes,
                    [Dato("red", "Ingrese IP/prefijo (ej: 192.168.1.10/24) o IP y máscara",
                          validadores.red, _red_local_texto)]),
        Herramienta("wol", "Wake-on-LAN (encender un equipo por red)", utilidades.wake_on_lan,
                    [Dato("mac", "Ingrese la MAC del equipo (ej: AA-BB-CC-DD-EE-FF)",
                          validadores.mac)]),
        Herramienta("reparar", "Reparación rápida de red", utilidades.reparar_red),
        Herramienta("limpiar-informes", "Borrar informes guardados", gestion_informes.limpiar_informes,
                    [Dato("conservar", "¿Cuántos informes recientes conservar? (0 = borrar todos)",
                          validadores.entero(0, 10000), gestion_informes.conservar_por_defecto)]),
    ]),
]

INFORME = Herramienta("informe", "Generar informe completo (TXT, HTML y JSON)",
                      informe.generar_informe)


def todas_las_herramientas():
    return [h for _, herramientas in CATEGORIAS for h in herramientas] + [INFORME]


def buscar(identificador):
    return next((h for h in todas_las_herramientas() if h.id == identificador), None)


def salir():
    print("\nSaliendo del programa...")
    sys.exit(0)


def preguntar_accion():
    print("\nSeleccione una acción:")
    print("1. Repetir prueba")
    print("2. Volver al menú")
    print("3. Salir del programa")
    while True:
        opcion = input("Opción: ").strip()
        if opcion in ("1", "2", "3"):
            return opcion
        print(Fore.RED + "Opción inválida.")


def ejecutar_con_repeticion(herramienta):
    """Pide los datos, ejecuta la herramienta y ofrece repetirla, volver o salir."""
    try:
        argumentos = [pedir(d.mensaje, d.validador, d.por_defecto) for d in herramienta.datos]
        while True:
            try:
                herramienta.funcion(*argumentos)
            except KeyboardInterrupt:
                aviso("\nPrueba interrumpida por el usuario.")
            except (SystemExit, EOFError):
                raise
            except Exception as e:  # un error de una herramienta no debe cerrar el programa
                informar_fallo(herramienta.texto, e)
            accion = preguntar_accion()
            if accion == "2":
                return
            if accion == "3":
                salir()
    except KeyboardInterrupt:
        aviso("\nVolviendo al menú...")


def submenu(nombre, herramientas):
    while True:
        print(Fore.CYAN + Style.BRIGHT + f"\n <<< {nombre.upper()} >>>\n")
        for i, herramienta in enumerate(herramientas, start=1):
            print(f"{i:>3}. {herramienta.texto}")
        print("  0. Volver al menú principal")

        try:
            opcion = input("\nSeleccione una opción: ").strip()
        except KeyboardInterrupt:
            return
        if opcion == "0":
            return
        if opcion.isdigit() and 1 <= int(opcion) <= len(herramientas):
            ejecutar_con_repeticion(herramientas[int(opcion) - 1])
        else:
            print(Fore.RED + "Opción incorrecta, intente nuevamente.")


def principal():
    """Menú interactivo."""
    try:
        while True:
            print(Fore.CYAN + Style.BRIGHT +
                  f"\n <<< TESTEO DE RED v{VERSION} ({plataforma.NOMBRE}) >>>\n")
            for i, (nombre, herramientas) in enumerate(CATEGORIAS, start=1):
                print(f"{i:>3}. {nombre} ({len(herramientas)})")
            print(f"{len(CATEGORIAS) + 1:>3}. {INFORME.texto}")
            print("  0. Salir")

            try:
                opcion = input("\nSeleccione una categoría: ").strip()
            except KeyboardInterrupt:
                salir()

            if opcion == "0":
                salir()
            elif opcion == str(len(CATEGORIAS) + 1):
                ejecutar_con_repeticion(INFORME)
            elif opcion.isdigit() and 1 <= int(opcion) <= len(CATEGORIAS):
                submenu(*CATEGORIAS[int(opcion) - 1])
            else:
                print(Fore.RED + "Opción incorrecta, intente nuevamente.")
    except EOFError:
        salir()
