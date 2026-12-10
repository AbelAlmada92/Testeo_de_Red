"""Latencia y rendimiento: latencia, diagnóstico por tramos, ping continuo, monitor de cortes y MTU."""

import csv
import socket
import time
from datetime import datetime

from colorama import Fore, Style

from .config import CARPETA_REGISTROS
from .consola import aviso, error, formato_ms, ok, resaltado, titulo
from .plataformas import plataforma
from .red import (calificar, destino_internet, medir_ping, obtener_gateway, responde_ping,
                  resumen_ping, umbral)
from .sistema import mostrar


def medicion_latencia(destino):
    titulo(f"Medición de latencia a {destino}")
    print("Enviando 10 paquetes, espere unos segundos...\n")
    resultado = resumen_ping(destino, cantidad=10, mostrar_salida=False)
    if resultado:
        print()
        calificar(resultado[0], umbral("latencia_buena_ms"), umbral("latencia_alta_ms"))


def diagnostico_latencia_servicio(destino):
    titulo(f"Diagnóstico de latencia hacia {destino}")
    problemas = []
    alta = umbral("latencia_alta_ms")

    # Tramo 1: red local
    resaltado("[1/3] Red local (puerta de enlace)")
    gateway = obtener_gateway()
    lat_gw = resumen_ping(gateway, mostrar_salida=False) if gateway else None
    if not gateway:
        error("Puerta de enlace no detectada.")
        problemas.append("No se detecta la puerta de enlace: revise cable/Wi-Fi.")
    elif not lat_gw:
        problemas.append("El router no responde: problema en la red local.")
    elif lat_gw[0] > umbral("gateway_alto_ms") or lat_gw[1] > 0:
        problemas.append("Red local lenta o con pérdidas: señal Wi-Fi débil o red saturada.")

    # Tramo 2: internet
    resaltado(f"\n[2/3] Internet ({destino_internet()})")
    lat_inet = resumen_ping(destino_internet(), mostrar_salida=False)
    if not lat_inet:
        problemas.append("Sin salida a internet: problema del router o del proveedor.")
    elif lat_inet[0] > alta or lat_inet[1] > 0:
        problemas.append("Latencia alta o pérdidas hacia internet: posible degradación del proveedor.")

    # Tramo 3: servicio
    resaltado(f"\n[3/3] Servicio ({destino})")
    try:
        socket.getaddrinfo(destino, None)
        lat_srv = resumen_ping(destino, mostrar_salida=False)
        if not lat_srv:
            if lat_inet:
                problemas.append(f"{destino} no responde al ping, aunque hay internet: el servicio "
                                 "puede estar caído o bloquear ICMP (pruebe la prueba de puertos).")
        elif lat_srv[0] > alta or lat_srv[1] > 0:
            problemas.append(f"Latencia alta o pérdidas hacia {destino}: el problema está en el "
                             "camino o en el servicio (pruebe la traza de ruta).")
    except socket.gaierror:
        error(f"No se pudo resolver {destino}.")
        problemas.append(f"Error de DNS al resolver {destino} (pruebe las herramientas de DNS).")

    titulo("Diagnóstico final")
    if problemas:
        for problema in problemas:
            error(f"- {problema}")
    else:
        ok("Todos los tramos responden con latencia normal.")
    print(f"\nReferencia: red local < {umbral('gateway_bueno_ms')} ms | internet < "
          f"{umbral('latencia_buena_ms')} ms | > {alta} ms posible degradación.")


def ping_infinito(destino):
    titulo(f"Ping continuo a {destino}")
    aviso("Presione CTRL + C para detener.\n")
    mostrar(plataforma.comando_ping_continuo(destino))
    print("\nPing detenido.")


def monitor_cortes(intervalo, duracion_minutos=0):
    """Vigila la conexión y registra los cortes. Devuelve la cantidad de cortes."""
    titulo("Monitor de cortes")
    gateway = obtener_gateway()
    destino = destino_internet()
    CARPETA_REGISTROS.mkdir(exist_ok=True)
    archivo = CARPETA_REGISTROS / f"cortes_{datetime.now():%Y%m%d_%H%M%S}.csv"

    print(f"Puerta de enlace: {gateway or 'no detectada'} | Internet: {destino} | Cada {intervalo} s")
    if duracion_minutos:
        print(f"Duración: {duracion_minutos} min")
    print(f"Registro: {archivo}")
    aviso("Presione CTRL + C para detener y ver el resumen.\n")

    inicio_monitor = datetime.now()
    limite = time.monotonic() + duracion_minutos * 60 if duracion_minutos else None
    chequeos = fallos = 0
    latencias = []
    cortes = []
    corte_actual = None

    def formato(tiempos):
        return f"{formato_ms(tiempos[0]):>6} ms" if tiempos else Fore.RED + "   FALLA" + Style.RESET_ALL

    with open(archivo, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["Inicio", "Fin", "Duración (s)", "Tramo afectado"])

        def cerrar_corte(fin):
            duracion = (fin - corte_actual["inicio"]).total_seconds()
            cortes.append((corte_actual["inicio"], fin, duracion, corte_actual["tramo"]))
            escritor.writerow([f"{corte_actual['inicio']:%Y-%m-%d %H:%M:%S}",
                               f"{fin:%Y-%m-%d %H:%M:%S}", f"{duracion:.0f}", corte_actual["tramo"]])
            f.flush()
            return duracion

        try:
            while limite is None or time.monotonic() < limite:
                ciclo = time.monotonic()
                ahora = datetime.now()
                gw = medir_ping(gateway, 1, 1000)[0] if gateway else []
                inet = medir_ping(destino, 1, 1000)[0]
                chequeos += 1

                if inet:
                    latencias.append(inet[0])
                    if corte_actual:
                        duracion = cerrar_corte(ahora)
                        ok(f"{ahora:%H:%M:%S}  Servicio restablecido (corte de {duracion:.0f} s)")
                        corte_actual = None
                else:
                    fallos += 1
                    if not corte_actual:
                        tramo = ("Red local (router / Wi-Fi)" if gateway and not gw
                                 else "Internet (proveedor)")
                        corte_actual = {"inicio": ahora, "tramo": tramo}
                        error(f"{ahora:%H:%M:%S}  CORTE detectado en: {tramo}")

                print(f"{ahora:%H:%M:%S}  Gateway: {formato(gw)}   Internet: {formato(inet)}")
                time.sleep(max(0.0, intervalo - (time.monotonic() - ciclo)))
        except KeyboardInterrupt:
            pass
        finally:
            if corte_actual:
                cerrar_corte(datetime.now())

    duracion_total = (datetime.now() - inicio_monitor).total_seconds()
    sin_servicio = sum(c[2] for c in cortes)
    disponibilidad = (1 - sin_servicio / duracion_total) * 100 if duracion_total else 100

    titulo("Resumen del monitoreo")
    print(f"Tiempo monitoreado:   {duracion_total / 60:.1f} min ({chequeos} chequeos)")
    print(f"Chequeos fallidos:    {fallos}")
    print(f"Cortes detectados:    {len(cortes)}")
    print(f"Tiempo sin servicio:  {sin_servicio:.0f} s")
    if latencias:
        print(f"Latencia a internet:  promedio {formato_ms(sum(latencias) / len(latencias))} ms | "
              f"máxima {formato_ms(max(latencias))} ms")
    mensaje = f"Disponibilidad:       {disponibilidad:.2f}%"
    if cortes:
        aviso(mensaje)
    else:
        ok(mensaje)
    for inicio, fin, duracion, tramo in cortes:
        print(f"  - {inicio:%H:%M:%S} a {fin:%H:%M:%S} ({duracion:.0f} s) - {tramo}")
    print(f"\nRegistro guardado en: {archivo}")
    return len(cortes)


def prueba_mtu(destino):
    titulo(f"Prueba de MTU hacia {destino}")

    def pasa(tamano):
        return responde_ping(plataforma.comando_ping_mtu(destino, tamano))

    if not pasa(64):
        error("El destino no responde al ping: no se puede medir la MTU.")
        return

    if pasa(1472):
        mtu = 1500
        print("Paquete de 1472 bytes: OK")
    else:
        bajo, alto = 64, 1472  # 'bajo' pasa, 'alto' no
        while alto - bajo > 1:
            medio = (bajo + alto) // 2
            resultado = pasa(medio)
            print(f"Paquete de {medio} bytes: {'OK' if resultado else 'necesita fragmentarse'}")
            if resultado:
                bajo = medio
            else:
                alto = medio
        mtu = bajo + 28  # 20 bytes de cabecera IP + 8 de ICMP

    print()
    if mtu >= 1500:
        ok("MTU máxima sin fragmentar: 1500 bytes (valor estándar, todo correcto).")
    else:
        aviso(f"MTU máxima sin fragmentar: {mtu} bytes (menor al estándar de 1500).")
        print("Es normal con PPPoE (1492) o VPN. Si hay páginas que no cargan o cortes en la VPN,")
        print("se puede ajustar la MTU de la interfaz (como administrador) con:")
        resaltado("  " + plataforma.comando_cambiar_mtu(mtu))

    texto = plataforma.texto_mtu_interfaces()
    if texto:
        print("\nMTU actual de las interfaces:")
        print(texto)
