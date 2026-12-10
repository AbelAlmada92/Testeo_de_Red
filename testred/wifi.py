"""Herramientas Wi-Fi: señal, redes cercanas con análisis de canales y contraseñas guardadas."""

from collections import Counter

from .consola import aviso, barra, error, leer_opcional, ok, resaltado, titulo
from .plataformas import plataforma
from .sistema import normalizar


def senal_wifi():
    titulo("Calidad de señal Wi-Fi")
    interfaces = plataforma.leer_wifi_actual()
    if not interfaces:
        # No es un error: puede ser un equipo conectado solo por cable.
        aviso("No se encontró un adaptador Wi-Fi disponible (equipo por cable o sin Wi-Fi).")
        print(plataforma.AYUDA_WIFI)
        return

    for interfaz in interfaces:
        resaltado(f"Interfaz: {interfaz['nombre']} ({interfaz['descripcion']})")
        if not interfaz["conectado"]:
            aviso(f"Estado: {interfaz['estado']} (no está conectado a ninguna red)\n")
            continue

        senal = interfaz["senal"]
        dbm = interfaz["rssi"] if interfaz["rssi"] is not None else senal // 2 - 100

        print(f"SSID:              {interfaz['ssid']}")
        print(f"Router (BSSID):    {interfaz['bssid']}")
        print(f"Banda / Canal:     {interfaz['banda']} / {interfaz['canal'] or '-'}")
        print(f"Tipo de radio:     {interfaz['radio']}")
        print(f"Seguridad:         {interfaz['seguridad']}")
        print(f"Velocidad enlace:  recepción {interfaz['rx']} Mbps | transmisión {interfaz['tx']} Mbps")

        linea = f"Señal:             {barra(senal)} {senal}% (~{dbm} dBm)"
        if senal >= 70:
            ok(linea + " EXCELENTE")
        elif senal >= 50:
            ok(linea + " BUENA")
        elif senal >= 30:
            aviso(linea + " DÉBIL")
        else:
            error(linea + " MUY DÉBIL")

        if senal < 50:
            aviso("Sugerencia: acérquese al router, evite paredes/metal o use un repetidor/mesh.")
        if interfaz["banda"] == "2.4 GHz":
            print("Nota: está conectado en 2.4 GHz. Si el router tiene 5 GHz, úsela cerca del router "
                  "para más velocidad y menos interferencias.")
        seguridad = normalizar(interfaz["seguridad"])
        if "abierta" in seguridad or "open" in seguridad or seguridad.startswith("wep"):
            error("¡Atención! La red no tiene cifrado seguro (abierta o WEP).")
        print()


def recomendar_canal_24(redes):
    """Canal 1, 6 u 11 con menos interferencia (los canales de 2.4 GHz se superponen)."""
    puntajes = {}
    for candidato in (1, 6, 11):
        puntajes[candidato] = sum(
            r["senal"] * (5 - abs(r["canal"] - candidato)) / 5
            for r in redes if abs(r["canal"] - candidato) < 5
        )
    return min(puntajes, key=puntajes.get), puntajes


def recomendar_canal_5(redes):
    """Canal de 5 GHz sin DFS menos usado."""
    uso = Counter(r["canal"] for r in redes)
    candidatos = [36, 40, 44, 48, 149, 153, 157, 161]
    return min(candidatos, key=lambda c: uso.get(c, 0)), uso


def redes_cercanas():
    titulo("Redes Wi-Fi cercanas y uso de canales")
    redes, mensaje = plataforma.escanear_wifi()
    if not redes:
        if mensaje:
            error(mensaje)
        else:
            aviso("No se detectaron redes Wi-Fi cercanas.")
        return

    interfaces = plataforma.leer_wifi_actual() or []
    propia_bssid = next((i["bssid"] for i in interfaces if i["conectado"]), "")

    def mismo_router(red):
        # Las distintas bandas de un router suelen compartir los octetos 2 a 5 del BSSID.
        return (bool(propia_bssid) and red["bssid"] != propia_bssid
                and red["bssid"][3:14] == propia_bssid[3:14])

    redes.sort(key=lambda r: -r["senal"])
    print(f"{'SSID':<28}{'BSSID':<19}{'Señal':<17}{'Canal':<7}{'Banda':<9}Seguridad")
    print("-" * 100)
    for red in redes:
        linea = (f"{red['ssid'][:27]:<28}{red['bssid']:<19}{barra(red['senal'], 8)} "
                 f"{red['senal']:>3}%  {str(red['canal'] or '-'):<7}{red['banda']:<9}{red['seguridad']}")
        if red["bssid"] == propia_bssid:
            ok(linea + "  <- su red")
        elif mismo_router(red):
            ok(linea + "  <- su router")
        else:
            print(linea)

    otras = [r for r in redes if r["bssid"] != propia_bssid and not mismo_router(r) and r["canal"]]
    propia = next((r for r in redes if r["bssid"] == propia_bssid), None)

    titulo("Análisis de canales 2.4 GHz")
    redes_24 = [r for r in otras if r["banda"] == "2.4 GHz"]
    recomendado, puntajes = recomendar_canal_24(redes_24)
    for canal, puntaje in puntajes.items():
        cantidad = sum(1 for r in redes_24 if abs(r["canal"] - canal) < 5)
        print(f"Canal {canal:>2}: {cantidad} redes cercanas | interferencia {puntaje:.0f}")
    ok(f"\nCanal recomendado en 2.4 GHz: {recomendado}")
    if propia and propia["banda"] == "2.4 GHz":
        if propia["canal"] == recomendado:
            ok(f"Su red ya usa el canal {recomendado}.")
        else:
            aviso(f"Su red usa el canal {propia['canal']}: puede cambiarlo al {recomendado} "
                  "desde la configuración del router.")

    redes_5 = [r for r in otras if r["banda"] == "5 GHz"]
    if redes_5 or (propia and propia["banda"] == "5 GHz"):
        titulo("Análisis de canales 5 GHz")
        libre, uso = recomendar_canal_5(redes_5)
        for canal, cantidad in sorted(uso.items()):
            print(f"Canal {canal:>3}: {cantidad} redes")
        ok(f"\nCanal recomendado en 5 GHz: {libre} ({uso.get(libre, 0)} redes)")

    print("\nNota: se muestra el último escaneo del sistema; si faltan redes, repita en unos segundos.")


def wifi_contrasenas():
    titulo("Redes Wi-Fi guardadas")
    redes = plataforma.redes_guardadas()
    if redes is None:
        error("No se pudo consultar Wi-Fi. " + plataforma.AYUDA_WIFI)
        return
    if not redes:
        aviso("No se encontraron redes Wi-Fi guardadas.")
        return

    for i, red in enumerate(redes, start=1):
        print(f"{i:>3} - {red}")

    opcion = leer_opcional("\nSeleccione una red (Enter para cancelar): ")
    if not opcion:
        return
    if not (opcion.isdigit() and 1 <= int(opcion) <= len(redes)):
        error("Opción inválida.")
        return
    ssid = redes[int(opcion) - 1]
    clave, mensaje = plataforma.contrasena_wifi(ssid)
    if clave:
        ok(f"\nContraseña de '{ssid}': {clave}")
    else:
        aviso(f"\n{mensaje}")
