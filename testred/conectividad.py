"""Herramientas de conectividad: ping, IP local, salida a internet, gateway, IP pública y sitios web."""

import ipaddress
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from .consola import aviso, error, ok, titulo
from .red import (calificar, destino_internet, obtener_gateway, obtener_ip_local, obtener_json,
                  resumen_ping, umbral)

RED_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def ping_google():
    titulo(f"Conexión a internet (ping a {destino_internet()})")
    if resumen_ping(destino_internet()):
        ok("\nConexión a internet OK")
    else:
        error("\nSin conexión a internet")


def mostrar_ip_local():
    titulo("IP local")
    ip_local = obtener_ip_local()
    gateway = obtener_gateway()

    print(f"Hostname:          {socket.gethostname()}")
    print(f"IP local:          {ip_local or 'No detectada'}")
    print(f"Puerta de enlace:  {gateway or 'No detectada'}")

    if ip_local and ip_local.startswith("169.254."):
        aviso("\nIP APIPA (169.254.x.x): el equipo no obtuvo IP del DHCP/router.")


def verificar_internet():
    titulo("Verificación de salida a internet")
    pruebas = [
        ("Google DNS", "8.8.8.8", 53),
        ("Cloudflare DNS", "1.1.1.1", 53),
        ("Web HTTPS", "www.google.com", 443),
    ]
    exitos = 0

    for nombre, host, puerto in pruebas:
        etiqueta = f"{nombre:<16} {host + ':' + str(puerto):<22}"
        try:
            inicio = time.perf_counter()
            with socket.create_connection((host, puerto), timeout=5):
                ms = (time.perf_counter() - inicio) * 1000
            ok(f"{etiqueta} OK ({ms:.0f} ms)")
            exitos += 1
        except socket.gaierror:
            error(f"{etiqueta} ERROR (no se pudo resolver el DNS)")
        except OSError:
            error(f"{etiqueta} ERROR (sin respuesta)")

    if exitos == len(pruebas):
        ok("\nSalida a internet correcta.")
    elif exitos:
        aviso("\nSalida a internet parcial: revise DNS o firewall.")
    else:
        error("\nSin salida a internet.")


def testear_gateway():
    titulo("Puerta de enlace")
    gateway = obtener_gateway()
    if not gateway:
        error("No se pudo detectar la puerta de enlace.")
        return

    print(f"Puerta de enlace detectada: {gateway}\n")
    resultado = resumen_ping(gateway)
    if resultado:
        ok("\nPuerta de enlace: OK")
        calificar(resultado[0], umbral("gateway_bueno_ms"), umbral("gateway_alto_ms"),
                  "Latencia red local")
    else:
        error("\nPuerta de enlace: ERROR (el router no responde)")


def ip_publica():
    titulo("IP pública y proveedor")
    try:
        datos = obtener_json("https://ipinfo.io/json")
        filas = [
            ("IP pública", datos.get("ip")),
            ("Proveedor", datos.get("org")),
            ("Ciudad", datos.get("city")),
            ("Región", datos.get("region")),
            ("País", datos.get("country")),
            ("Zona horaria", datos.get("timezone")),
            ("Nombre inverso", datos.get("hostname")),
        ]
    except (urllib.error.URLError, OSError, ValueError):
        try:
            datos = obtener_json("http://ip-api.com/json/?lang=es&fields="
                                 "status,query,isp,org,as,city,regionName,country,timezone")
            filas = [
                ("IP pública", datos.get("query")),
                ("Proveedor", datos.get("isp")),
                ("Organización", datos.get("org")),
                ("Sistema autónomo", datos.get("as")),
                ("Ciudad", datos.get("city")),
                ("Región", datos.get("regionName")),
                ("País", datos.get("country")),
                ("Zona horaria", datos.get("timezone")),
            ]
        except (urllib.error.URLError, OSError, ValueError) as e:
            error(f"No se pudo consultar la IP pública (¿sin internet?): {e}")
            return

    for nombre, valor in filas:
        if valor:
            print(f"{nombre + ':':<18} {valor}")

    ip = next((valor for nombre, valor in filas if nombre == "IP pública"), None)
    try:
        if ip and ipaddress.ip_address(ip) in RED_CGNAT:
            aviso("\nIP de CGNAT (100.64.x.x): el proveedor comparte la IP pública; "
                  "no podrá abrir puertos hacia este equipo.")
    except ValueError:
        pass


def chequear_sitio(url):
    partes = urllib.parse.urlsplit(url)
    host = partes.hostname
    seguro = partes.scheme == "https"
    puerto = partes.port or (443 if seguro else 80)
    titulo(f"Chequeo de {url}")

    # 1. DNS
    try:
        inicio = time.perf_counter()
        direcciones = socket.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)
        ms = (time.perf_counter() - inicio) * 1000
        ips = list(dict.fromkeys(d[4][0] for d in direcciones))
        otras = f" (+{len(ips) - 1} más)" if len(ips) > 1 else ""
        ok(f"DNS:          {host} -> {ips[0]}{otras} ({ms:.0f} ms)")
    except socket.gaierror:
        error(f"DNS:          no se pudo resolver {host}")
        return

    # 2. Conexión TCP (prueba todas las direcciones, IPv4 e IPv6) y 3. Certificado
    try:
        inicio = time.perf_counter()
        with socket.create_connection((host, puerto), timeout=8) as s:
            ok(f"Conexión TCP: puerto {puerto} OK con {s.getpeername()[0]} "
               f"({(time.perf_counter() - inicio) * 1000:.0f} ms)")

            if seguro:
                contexto = ssl.create_default_context()
                inicio = time.perf_counter()
                with contexto.wrap_socket(s, server_hostname=host) as tls:
                    ms = (time.perf_counter() - inicio) * 1000
                    certificado = tls.getpeercert()
                    version = tls.version()
                sujeto = dict(x[0] for x in certificado.get("subject", ()))
                emisor = dict(x[0] for x in certificado.get("issuer", ()))
                vence = ssl.cert_time_to_seconds(certificado["notAfter"])
                dias = int((vence - time.time()) // 86400)
                fecha = datetime.fromtimestamp(vence).strftime("%d/%m/%Y")

                ok(f"TLS:          {version} ({ms:.0f} ms)")
                print(f"Certificado:  {sujeto.get('commonName', '-')}")
                print(f"Emitido por:  {emisor.get('organizationName', emisor.get('commonName', '-'))}")
                mensaje = f"Vence:        {fecha} (en {dias} días)"
                if dias < 15:
                    error(mensaje + " <- ¡renovar urgente!")
                elif dias < 30:
                    aviso(mensaje + " <- vence pronto")
                else:
                    ok(mensaje)
    except ssl.SSLCertVerificationError as e:
        error(f"Certificado:  INVÁLIDO ({e.verify_message})")
        return
    except ssl.SSLError as e:
        error(f"TLS:          error en la conexión segura ({e.reason})")
        return
    except OSError as e:
        error(f"Conexión TCP: sin respuesta en el puerto {puerto} ({e})")
        return

    # 4. Respuesta HTTP
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(pedido, timeout=15) as respuesta:
            codigo = respuesta.status
            destino_final = respuesta.geturl()
            servidor = respuesta.headers.get("Server", "-")
    except urllib.error.HTTPError as e:
        codigo, destino_final, servidor = e.code, url, e.headers.get("Server", "-")
    except (urllib.error.URLError, OSError) as e:
        error(f"HTTP:         sin respuesta ({e})")
        return
    ms = (time.perf_counter() - inicio) * 1000

    mensaje = f"HTTP:         código {codigo} ({ms:.0f} ms)"
    if codigo < 400:
        ok(mensaje)
    elif codigo < 500:
        aviso(mensaje + " <- error del lado del cliente (página inexistente o acceso denegado)")
    else:
        error(mensaje + " <- error del servidor")
    print(f"Servidor web: {servidor}")
    if destino_final != url:
        print(f"Redirige a:   {destino_final}")
