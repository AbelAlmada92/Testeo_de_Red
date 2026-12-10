"""Validación de los datos que ingresa el usuario (menú o línea de comandos).

Cada función recibe un texto y devuelve el valor convertido, o lanza ValueError
con un mensaje para el usuario.
"""

import ipaddress
import re
import urllib.parse

from .config import PUERTOS_COMUNES

# IP o dominio: letras, números, puntos, guiones y ":" (IPv6). No puede empezar con "-".
PATRON_DESTINO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-:]*$")


def destino(valor):
    valor = valor.strip()
    if PATRON_DESTINO.match(valor) and len(valor) <= 253:
        return valor
    raise ValueError("Destino inválido. Use una IP (ej: 8.8.8.8) o un dominio (ej: google.com).")


def puerto(valor):
    valor = valor.strip()
    if valor.isdigit() and 1 <= int(valor) <= 65535:
        return int(valor)
    raise ValueError("Puerto inválido. Debe ser un número entre 1 y 65535.")


def rango_puertos(valor):
    """'' -> 100 más comunes | '1-1024' | '22,80,443' | combinaciones."""
    valor = valor.replace(" ", "")
    if not valor:
        return list(PUERTOS_COMUNES)
    try:
        puertos = set()
        for parte in valor.split(","):
            if "-" in parte:
                desde, hasta = (int(x) for x in parte.split("-", 1))
                puertos.update(range(desde, hasta + 1))
            else:
                puertos.add(int(parte))
        if puertos and min(puertos) >= 1 and max(puertos) <= 65535:
            return sorted(puertos)
    except ValueError:
        pass
    raise ValueError("Formato inválido. Ejemplos: 1-1024 | 22,80,443. Puertos entre 1 y 65535.")


def url(valor):
    valor = valor.strip()
    if "://" not in valor:
        valor = "https://" + valor
    try:
        partes = urllib.parse.urlsplit(valor)
        partes.port  # valida el puerto si lo hay
    except ValueError:
        partes = None
    if (partes and partes.scheme in ("http", "https") and partes.hostname
            and PATRON_DESTINO.match(partes.hostname)):
        return valor
    raise ValueError("Dirección inválida. Ejemplo: www.google.com o https://www.google.com")


def red(valor):
    """'192.168.1.10/24', '10.0.0.5 255.255.0.0' o '192.168.1.10' (se asume /24)."""
    valor = re.sub(r"\s+", "/", valor.strip())
    if valor and "/" not in valor:
        valor += "/24"
    try:
        return ipaddress.ip_interface(valor)
    except ValueError:
        raise ValueError("Valor inválido. Ejemplos: 192.168.1.10/24 | 10.0.0.5 255.255.0.0") from None


def mac(valor):
    limpio = re.sub(r"[-:. ]", "", valor.strip())
    if re.fullmatch(r"[0-9A-Fa-f]{12}", limpio):
        return limpio.upper()
    raise ValueError("MAC inválida. Debe tener 12 dígitos hexadecimales (ej: AA-BB-CC-DD-EE-FF).")


def entero(minimo, maximo):
    """Crea un validador de números enteros entre 'minimo' y 'maximo'."""
    def validar(valor):
        valor = valor.strip()
        if valor.isdigit() and minimo <= int(valor) <= maximo:
            return int(valor)
        raise ValueError(f"Valor inválido. Debe ser un número entre {minimo} y {maximo}.")
    return validar
