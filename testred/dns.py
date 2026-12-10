"""Herramientas de DNS: resolución, comparación de servidores y nslookup."""

import socket
import time
from concurrent.futures import ThreadPoolExecutor

from colorama import Fore

from .config import CONFIG
from .consola import aviso, error, ok, titulo
from .plataformas import plataforma
from .red import calificar, consulta_dns, obtener_dns_sistema, umbral
from .sistema import mostrar


def verificar_dns():
    titulo("Resolución y latencia de DNS")
    dominios = CONFIG["dominios_dns"]
    bueno, alto = umbral("dns_bueno_ms"), umbral("dns_alto_ms")

    # Se limpia la caché para medir al servidor DNS y no a la memoria local.
    if not plataforma.limpiar_cache_dns():
        aviso("No se pudo limpiar la caché DNS: los tiempos pueden ser menores a los reales.")
        aviso("(Para una medición exacta use 'Comparar servidores DNS').\n")

    resultados = []
    for dominio in dominios:
        inicio = time.perf_counter()
        try:
            ip = socket.getaddrinfo(dominio, None, socket.AF_INET)[0][4][0]
        except socket.gaierror:
            error(f"{dominio:<25} -> ERROR (no resuelve)")
            continue

        latencia = (time.perf_counter() - inicio) * 1000
        resultados.append(latencia)
        if latencia <= bueno:
            estado, color = "NORMAL", Fore.GREEN
        elif latencia <= alto:
            estado, color = "ALTA", Fore.YELLOW
        else:
            estado, color = "MUY ALTA", Fore.RED
        print(color + f"{dominio:<25} -> {ip:<16} {estado} ({latencia:.1f} ms)")

    if not resultados:
        error("\nNo se pudo resolver ningún dominio: problema de DNS o sin conexión.")
        return

    print()
    calificar(sum(resultados) / len(resultados), bueno, alto, "Latencia DNS promedio")
    if len(resultados) < len(dominios):
        aviso(f"Fallaron {len(dominios) - len(resultados)} de {len(dominios)} dominios.")


def comparar_dns():
    titulo("Comparación de servidores DNS")
    dominios = CONFIG["dominios_dns"]
    servidores = [("DNS del sistema", ip) for ip in obtener_dns_sistema()]
    vistos = {ip for _, ip in servidores}
    servidores += [(s["nombre"], s["ip"]) for s in CONFIG["servidores_dns"] if s["ip"] not in vistos]

    print(f"Consultando {len(dominios)} dominios x 2 veces en {len(servidores)} servidores...\n")

    def medir(servidor):
        tiempos = [consulta_dns(servidor[1], dominio) for _ in range(2) for dominio in dominios]
        validos = [t for t in tiempos if t is not None]
        promedio = sum(validos) / len(validos) if validos else None
        return servidor[0], servidor[1], promedio, len(tiempos) - len(validos), len(tiempos)

    with ThreadPoolExecutor(max_workers=max(1, len(servidores))) as ejecutor:
        resultados = list(ejecutor.map(medir, servidores))

    resultados.sort(key=lambda r: (r[2] is None, r[2] or 0))
    print(f"{'Servidor':<18}{'IP':<26}{'Promedio':>10}   Fallos")
    print("-" * 64)
    for nombre, ip, promedio, fallos, total in resultados:
        texto_promedio = f"{promedio:.1f} ms" if promedio is not None else "sin resp."
        linea = f"{nombre:<18}{ip:<26}{texto_promedio:>10}   {fallos}/{total}"
        if promedio is None:
            error(linea)
        elif fallos:  # alguna consulta UDP perdida: no es un fallo del servidor
            aviso(linea)
        elif promedio <= umbral("dns_bueno_ms"):
            ok(linea)
        else:
            aviso(linea)

    validos = [r for r in resultados if r[2] is not None]
    if not validos:
        error("\nNingún servidor DNS respondió: revise la conexión o el firewall (puerto 53/UDP).")
        return

    mejor = validos[0]
    print()
    ok(f"El más rápido: {mejor[0]} ({mejor[1]}) con {mejor[2]:.1f} ms de promedio.")
    sistema = [r for r in resultados if r[0] == "DNS del sistema"]
    if not sistema:
        aviso("No se detectaron los DNS configurados en el equipo.")
    elif all(r[2] is None for r in sistema):
        error("El DNS configurado en el equipo NO responde: conviene cambiarlo.")
    elif all(r[2] is None or r[2] - mejor[2] > 20 for r in sistema):
        aviso(f"El DNS del sistema es más lento que {mejor[0]}: considere cambiarlo en el router "
              "o en la configuración del adaptador.")
    else:
        ok("El DNS configurado en el equipo tiene un buen rendimiento.")


def ejecutar_nslookup(dominio):
    titulo(f"Consulta DNS de {dominio}")
    comando = plataforma.comando_nslookup(dominio)
    if comando:
        mostrar(comando)
    else:
        error(plataforma.AYUDA_NSLOOKUP)
