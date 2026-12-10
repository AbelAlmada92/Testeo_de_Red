"""Información y comandos del sistema: configuración, adaptadores, rutas y trazas."""

from .consola import aviso, error, ok, titulo
from .plataformas import plataforma
from .sistema import cache_temporal, mostrar, mostrar_varios


@cache_temporal(30)
def leer_adaptadores():
    return plataforma.leer_adaptadores()


def mostrar_config_red():
    titulo("Configuración de red")
    mostrar_varios(plataforma.comandos_config_red())


def mostrar_config_completa():
    titulo("Configuración de red completa")
    mostrar_varios(plataforma.comandos_config_completa())


def info_adaptadores():
    titulo("Adaptadores de red")
    print("Consultando adaptadores...\n")
    adaptadores = leer_adaptadores()
    if not adaptadores:
        error("No se pudo consultar los adaptadores de red.")
        return

    for a in sorted(adaptadores, key=lambda a: not a["conectado"]):
        encabezado = f"{a['nombre']} - {a['estado']}"
        if a["conectado"]:
            ok(encabezado)
        else:
            aviso(encabezado)
        print(f"  Descripción: {a['descripcion']}")
        print(f"  MAC:         {a['mac']}")
        print(f"  Tipo:        {a['tipo']}")
        print(f"  Velocidad:   {a['velocidad']}")
        if a["ips"]:
            print(f"  IPv4:        {', '.join(a['ips'])}")

        if a["conectado"] and a["tipo"] == "Cableado" and a["velocidad"] in ("10 Mbps", "100 Mbps"):
            aviso("  Enlace cableado limitado a 100 Mbps o menos: revise el cable "
                  "(categoría 5e o superior) o el puerto del router/switch.")
        if a["conectado"] and any(ip.startswith("169.254.") for ip in a["ips"]):
            aviso("  IP APIPA: este adaptador no obtuvo IP del DHCP.")
        print()


def mostrar_rutas():
    titulo("Tabla de ruteo")
    mostrar_varios(plataforma.comandos_rutas())


def ejecutar_traza(destino):
    titulo(f"Traza de ruta a {destino} (máximo 30 saltos)")
    comando = plataforma.comando_traza(destino)
    if not comando:
        error(plataforma.AYUDA_TRAZA)
        return
    print("Esto puede demorar unos segundos. CTRL + C para detener.\n")
    mostrar(comando)


def ejecutar_traza_perdidas(destino):
    titulo(f"Análisis de ruta con pérdidas a {destino}")
    comando = plataforma.comando_traza_perdidas(destino)
    if not comando:
        error(plataforma.AYUDA_TRAZA_PERDIDAS)
        return
    aviso("Puede demorar varios minutos. No cierre la ventana (CTRL + C para detener).\n")
    mostrar(comando)
