"""Red local y seguridad: escaneo de dispositivos, vecinos, puertos, conexiones y anomalías."""

import ipaddress
import socket
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from .config import CONFIG
from .consola import aviso, error, fin_progreso, ok, progreso, titulo
from .plataformas import plataforma
from .red import (cargar_fabricantes, fabricante_de, medir_ping, nombre_puerto, obtener_gateway,
                  obtener_red_local, puerto_de, puertos_sensibles)
from .sistema import mostrar

AVISO_AUTORIZACION = "Use esta herramienta solo en redes y equipos propios o con autorización.\n"


def escanear_red_local():
    titulo("Escaneo de la red local")
    aviso(AVISO_AUTORIZACION)

    interfaz = obtener_red_local()
    if not interfaz:
        error("No se pudo detectar la red local.")
        return
    red = interfaz.network
    if red.prefixlen < 24:
        red = ipaddress.IPv4Network(f"{interfaz.ip}/24", strict=False)
        aviso(f"La red {interfaz.network} es muy grande: se escanea solo {red}.")

    fabricantes = cargar_fabricantes()
    hosts = [str(h) for h in red.hosts()]
    print(f"Escaneando {red} ({len(hosts)} direcciones)...")

    with ThreadPoolExecutor(max_workers=64) as ejecutor:
        respuestas = ejecutor.map(lambda h: bool(medir_ping(h, 1, 600)[0]), hosts)
        respondieron = {h for h, respondio in zip(hosts, respuestas) if respondio}

    # La tabla de vecinos (ARP) también muestra equipos que bloquean el ping.
    vecinos = {ip: mac for ip, mac in plataforma.leer_vecinos().items()
               if ipaddress.IPv4Address(ip) in red and ip != str(red.broadcast_address)}
    activos = sorted(respondieron | set(vecinos), key=ipaddress.IPv4Address)

    print("Buscando nombres de equipos...\n")

    def nombre_equipo(ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except OSError:
            return ""

    with ThreadPoolExecutor(max_workers=32) as ejecutor:
        nombres = dict(zip(activos, ejecutor.map(nombre_equipo, activos)))

    gateway = obtener_gateway()
    propia = str(interfaz.ip)

    print(f"{'IP':<17}{'MAC':<19}{'Fabricante':<32}Nombre / nota")
    print("-" * 96)
    for ip in activos:
        mac = vecinos.get(ip, "-")
        fabricante = fabricante_de(mac, fabricantes) if mac != "-" else ""
        notas = [nombres.get(ip, "")]
        if ip == propia:
            notas.append("(este equipo)")
        if ip == gateway:
            notas.append("(router)")
        if ip not in respondieron:
            notas.append("(no responde ping)")
        linea = f"{ip:<17}{mac:<19}{fabricante[:31]:<32}{' '.join(n for n in notas if n)}"
        if ip in (propia, gateway):
            ok(linea)
        else:
            print(linea)

    print(f"\nEquipos activos: {len(activos)}")
    if not fabricantes:
        print("(Sin base de fabricantes: se muestra solo la MAC.)")


def mostrar_vecinos():
    titulo("Tabla de vecinos / ARP (dispositivos de la red local)")
    mostrar(plataforma.comando_vecinos())


def probar_puerto(destino, puerto):
    titulo(f"Prueba de puerto {destino}:{puerto}")
    try:
        inicio = time.perf_counter()
        with socket.create_connection((destino, puerto), timeout=5):
            ms = (time.perf_counter() - inicio) * 1000
        ok(f"Puerto {puerto} ABIERTO y accesible ({ms:.0f} ms)")
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
    except ConnectionRefusedError:
        error(f"Puerto {puerto} CERRADO (el equipo rechazó la conexión).")
    except TimeoutError:
        aviso(f"Puerto {puerto} sin respuesta (filtrado por firewall o equipo inaccesible).")
    except OSError as e:
        error(f"No se pudo conectar: {e}")


def escanear_puertos(destino, puertos):
    titulo(f"Escaneo de puertos de {destino}")
    aviso(AVISO_AUTORIZACION)

    try:
        familia, _, _, _, direccion = socket.getaddrinfo(destino, None, type=socket.SOCK_STREAM)[0]
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
        return
    ip = direccion[0]

    def abierto(puerto):
        with socket.socket(familia, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            return s.connect_ex((ip, puerto, *direccion[2:])) == 0

    print(f"Escaneando {len(puertos)} puertos TCP en {ip}... (CTRL + C para detener)")
    abiertos = []
    ejecutor = ThreadPoolExecutor(max_workers=200)
    try:
        futuros = {ejecutor.submit(abierto, p): p for p in puertos}
        for hechos, futuro in enumerate(as_completed(futuros), start=1):
            if futuro.result():
                abiertos.append(futuros[futuro])
            if hechos % max(1, len(puertos) // 20) == 0 or hechos == len(puertos):
                progreso(f"Progreso: {hechos * 100 // len(puertos):>3}%")
        fin_progreso()
    except KeyboardInterrupt:
        aviso("\nEscaneo interrumpido: se muestran resultados parciales.")
    finally:
        ejecutor.shutdown(wait=False, cancel_futures=True)

    print()
    if not abiertos:
        aviso("No se encontraron puertos abiertos (o un firewall los filtra).")
        return

    sensibles = puertos_sensibles()
    print(f"{'Puerto':<9}Servicio")
    print("-" * 40)
    for puerto in sorted(abiertos):
        linea = f"{puerto:<9}{nombre_puerto(puerto)}"
        if str(puerto) in sensibles:
            aviso(linea + "  <- sensible")
        else:
            ok(linea)
    print(f"\nPuertos abiertos: {len(abiertos)} de {len(puertos)}")


def _leer_conexiones():
    conexiones = plataforma.leer_conexiones()
    if conexiones is None:
        error("No se pudieron leer las conexiones del sistema.")
    return conexiones


def mostrar_conexiones():
    titulo("Puertos TCP en escucha (LISTENING)")
    conexiones = _leer_conexiones()
    if conexiones is None:
        return

    sensibles = puertos_sensibles()
    escuchando = [c for c in conexiones if c["proto"] == "TCP" and c["estado"] == "LISTENING"]
    escuchando.sort(key=lambda c: int(puerto_de(c["local"])) if puerto_de(c["local"]).isdigit() else 0)

    print(f"{'Puerto':<8}{'Dirección':<28}{'PID':<8}Proceso")
    print("-" * 70)
    for c in escuchando:
        puerto = puerto_de(c["local"])
        linea = f"{puerto:<8}{c['local']:<28}{c['pid']:<8}{c['proceso']}"
        if puerto in sensibles:
            aviso(linea + f"  <- {sensibles[puerto]}")
        else:
            print(linea)

    puertos_unicos = {puerto_de(c["local"]) for c in escuchando}
    udp = sum(1 for c in conexiones if c["proto"] == "UDP")
    print(f"\nPuertos TCP en escucha: {len(puertos_unicos)} | Sockets UDP abiertos: {udp}")
    if plataforma.NOMBRE == "Linux" and any(c["pid"] == "-" for c in escuchando):
        print("(Algunos procesos solo se ven ejecutando el programa con sudo.)")


def deteccion_anomalias():
    titulo("Detección de anomalías")
    conexiones = _leer_conexiones()
    if conexiones is None:
        return
    conexiones = [c for c in conexiones if c["proto"] == "TCP"]
    umbrales = CONFIG["umbrales"]
    sensibles = puertos_sensibles()

    estados = Counter(c["estado"] for c in conexiones)
    anomalias = 0

    escuchando = {puerto_de(c["local"]) for c in conexiones if c["estado"] == "LISTENING"}
    for puerto in sorted(escuchando & sensibles.keys(), key=int):
        aviso(f"Puerto sensible abierto: {puerto} ({sensibles[puerto]})")
        anomalias += 1

    if estados["ESTABLISHED"] > umbrales["conexiones_establecidas"]:
        aviso(f"Muchas conexiones establecidas: {estados['ESTABLISHED']}")
        anomalias += 1

    for estado in ("CLOSE_WAIT", "TIME_WAIT"):
        if estados[estado] > umbrales["conexiones_en_espera"]:
            aviso(f"Exceso de conexiones en {estado}: {estados[estado]}")
            anomalias += 1

    procesos = {c["pid"]: c["proceso"] for c in conexiones}
    por_proceso = Counter(c["pid"] for c in conexiones
                          if c["estado"] == "ESTABLISHED" and c["pid"] != "-")
    for pid, cantidad in por_proceso.items():
        if cantidad > umbrales["conexiones_por_proceso"]:
            aviso(f"El proceso {procesos.get(pid, '?')} (PID {pid}) tiene {cantidad} conexiones abiertas")
            anomalias += 1

    if anomalias == 0:
        ok("No se detectaron anomalías.")

    print("\nResumen de estados TCP:")
    for estado, cantidad in estados.most_common():
        print(f"  {estado:<14} {cantidad}")
