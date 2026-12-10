"""Utilidades: calculadora de subredes, Wake-on-LAN y reparación rápida de red."""

import ipaddress
import socket
import sys

from .consola import aviso, confirmar, error, leer_opcional, ok, titulo
from .plataformas import plataforma
from .red import obtener_red_local
from .sistema import mostrar

RED_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def datos_subred(interfaz):
    """Datos calculados de una red IPv4 (se usa también en las pruebas automáticas)."""
    red = interfaz.network
    if red.prefixlen <= 30:
        primero, ultimo = red.network_address + 1, red.broadcast_address - 1
        utilizables = red.num_addresses - 2
    else:  # /31 (enlaces punto a punto) y /32 (un solo equipo)
        primero, ultimo = red.network_address, red.broadcast_address
        utilizables = red.num_addresses

    primer_octeto = int(str(interfaz.ip).split(".")[0])
    clase = ("A" if primer_octeto < 128 else "B" if primer_octeto < 192 else
             "C" if primer_octeto < 224 else "D (multicast)" if primer_octeto < 240 else "E")
    if interfaz.ip.is_loopback:
        tipo = "Loopback"
    elif interfaz.ip.is_link_local:
        tipo = "Link-local (APIPA)"
    elif interfaz.ip in RED_CGNAT:
        tipo = "CGNAT (compartida por el proveedor)"
    elif interfaz.ip.is_private:
        tipo = "Privada"
    else:
        tipo = "Pública"

    return {
        "ip": str(interfaz.ip), "red": f"{red.network_address}/{red.prefixlen}",
        "mascara": str(red.netmask), "wildcard": str(red.hostmask),
        "broadcast": str(red.broadcast_address), "primero": str(primero), "ultimo": str(ultimo),
        "utilizables": utilizables, "clase": clase, "tipo": tipo,
    }


def calculadora_subredes(interfaz):
    titulo(f"Calculadora de subredes: {interfaz}")
    red = interfaz.network

    if red.version == 6:
        print(f"Dirección:          {interfaz.ip}")
        print(f"Red:                {red}")
        print(f"Prefijo:            /{red.prefixlen}")
        print(f"Total direcciones:  {red.num_addresses:,}".replace(",", "."))
        return

    d = datos_subred(interfaz)
    print(f"Dirección IP:        {d['ip']}")
    print(f"Red:                 {d['red']}")
    print(f"Máscara:             {d['mascara']}")
    print(f"Wildcard:            {d['wildcard']}")
    print(f"Broadcast:           {d['broadcast']}")
    print(f"Primer equipo:       {d['primero']}")
    print(f"Último equipo:       {d['ultimo']}")
    print(f"Equipos utilizables: {d['utilizables']:,}".replace(",", "."))
    print(f"Clase / Tipo:        {d['clase']} / {d['tipo']}")

    nuevo = leer_opcional("\n¿Dividir en subredes? Ingrese el nuevo prefijo (Enter para omitir): ")
    if not nuevo:
        return
    nuevo = nuevo.lstrip("/")
    if not nuevo.isdigit() or not red.prefixlen < int(nuevo) <= 32:
        error(f"El prefijo debe ser mayor que /{red.prefixlen} y como máximo /32.")
        return
    nuevo = int(nuevo)
    cantidad = 2 ** (nuevo - red.prefixlen)
    print(f"\n{cantidad} subredes /{nuevo} ({2 ** (32 - nuevo)} direcciones cada una):")
    for i, subred in enumerate(red.subnets(new_prefix=nuevo)):
        if i == 32:
            print(f"... y {cantidad - 32} más.")
            break
        print(f"  {str(subred):<20} broadcast {subred.broadcast_address}")


def paquete_magico(mac):
    """6 bytes 0xFF seguidos de la MAC repetida 16 veces."""
    return b"\xff" * 6 + bytes.fromhex(mac) * 16


def wake_on_lan(mac):
    titulo("Wake-on-LAN")
    interfaz = obtener_red_local()
    destinos = ["255.255.255.255"]
    if interfaz:
        destinos.insert(0, str(interfaz.network.broadcast_address))

    paquete = paquete_magico(mac)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for destino in destinos:
                for puerto in (9, 7):
                    s.sendto(paquete, (destino, puerto))
    except OSError as e:
        error(f"No se pudo enviar el paquete: {e}")
        return

    mac_texto = "-".join(mac[i:i + 2] for i in range(0, 12, 2))
    ok(f"Paquete mágico enviado a {mac_texto} (destinos: {', '.join(destinos)}, puertos 9 y 7).")
    print("\nSi el equipo no enciende, verifique que tenga Wake-on-LAN activado en la BIOS y en")
    print("las propiedades del adaptador de red, y que esté conectado por cable.")


def reparar_red():
    titulo("Reparación rápida de red")
    admin = plataforma.es_administrador()
    print(f"Permisos de administrador: {'SÍ' if admin else 'NO'}\n")

    if not admin:
        aviso("Algunos pasos requieren permisos de administrador.")
        if confirmar("¿Reiniciar el programa como administrador?"):
            if plataforma.relanzar_como_admin():
                ok("Se abrió el programa como administrador. Continúe en la nueva ventana.")
                sys.exit(0)
            error("No se pudo abrir como administrador (permiso denegado).")
        print()

    pasos = plataforma.pasos_reparacion()
    if not pasos:
        aviso("No hay pasos de reparación disponibles en este sistema.")
        return

    reiniciar = False
    for nombre, comandos, requiere_admin, nota in pasos:
        if requiere_admin and not admin:
            aviso(f"- {nombre}: omitido (requiere administrador).")
            continue
        if not confirmar(f"¿{nombre}? {nota}".strip()):
            continue
        if all(mostrar(c) == 0 for c in comandos):
            ok(f"{nombre}: completado.")
            reiniciar = reiniciar or "reiniciar el equipo" in nota
        else:
            error(f"{nombre}: falló (puede requerir permisos de administrador).")
        print()

    if reiniciar:
        aviso("Reinicie el equipo para completar la reparación.")
