"""Intérpretes de Windows con salidas reales (español e inglés)."""

import unittest

from testred.plataformas import windows

ROUTE_PRINT_ES = """\
===========================================================================
IPv4 Tabla de enrutamiento
===========================================================================
Rutas activas:
Destino de red        Máscara de red   Puerta de enlace   Interfaz  Métrica
          0.0.0.0          0.0.0.0    192.168.100.1   192.168.100.63     35
          0.0.0.0          0.0.0.0         10.0.0.1        10.0.0.20     50
===========================================================================
Rutas persistentes:
  Ninguno
"""

ROUTE_PRINT_EN_ON_LINK = """\
Active Routes:
Network Destination        Netmask          Gateway       Interface  Metric
          0.0.0.0          0.0.0.0         On-link        10.8.0.2     5
          0.0.0.0          0.0.0.0      192.168.1.1    192.168.1.34     25
"""

IPCONFIG_ES = """\
Adaptador de LAN inalámbrica Wi-Fi:

   Sufijo DNS específico para la conexión. . :
   Dirección IPv4. . . . . . . . . . . . . . : 192.168.100.63
   Máscara de subred . . . . . . . . . . . . : 255.255.255.0
   Puerta de enlace predeterminada . . . . . : fe80::1%12
                                       192.168.100.1
"""

IPCONFIG_EN = """\
Ethernet adapter Ethernet:

   IPv4 Address. . . . . . . . . . . : 10.1.2.30
   Subnet Mask . . . . . . . . . . . : 255.255.0.0
   Default Gateway . . . . . . . . . : 10.1.0.1
"""

IPCONFIG_ALL_ES = """\
Configuración IP de Windows

   Nombre de host. . . . . . . . . : Abel

Adaptador de Ethernet Conexión de red Bluetooth:

   Estado de los medios. . . . . . . . . . . : medios desconectados
   Servidores DNS. . . . . . . . . . . . . . : 9.9.9.9

Adaptador de LAN inalámbrica Wi-Fi:

   Dirección IPv4. . . . . . . . . . . . . . : 192.168.100.63(Preferido)
   Máscara de subred . . . . . . . . . . . . : 255.255.255.0
   Servidores DNS. . . . . . . . . . . . . . : fe80::1%12
                                       192.168.100.1
   NetBIOS sobre TCP/IP. . . . . . . . . . . : habilitado
"""

IPCONFIG_ALL_EN = """\
Wireless LAN adapter Wi-Fi:

   IPv4 Address. . . . . . . . . . . : 192.168.1.34(Preferred)
   DNS Servers . . . . . . . . . . . : 1.1.1.1
                                       8.8.8.8
   NetBIOS over Tcpip. . . . . . . . : Enabled
"""

NETSTAT = """\

Conexiones activas

  Proto  Dirección local          Dirección remota        Estado           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1312
  TCP    0.0.0.0:445            0.0.0.0:0              ESCUCHANDO      4
  TCP    192.168.100.63:50000   142.250.1.1:443        ESTABLECIDO     900
  TCP    [::]:135               [::]:0                 LISTENING       1312
  UDP    0.0.0.0:5353           *:*                                    2000
"""

TASKLIST = '"System","4","Services","0","144 KB"\n"svchost.exe","1312","Services","0","10.000 KB"\n'

ARP_ES = """\
Interfaz: 192.168.100.63 --- 0xc
  Dirección de Internet          Dirección física      Tipo
  192.168.100.1         e0-cc-7a-c1-83-ea     dinámico
  192.168.100.99        64-bb-1e-2a-24-56     dinámico
  192.168.100.255       ff-ff-ff-ff-ff-ff     estático
  224.0.0.22            01-00-5e-00-00-16     estático
"""

NETSH_INTERFACES_ES = """\
Hay 1 interfaz en el sistema:

    Nombre                   : Wi-Fi
    Descripción            : Intel(R) Dual Band Wireless-AC 7265
    Estado                  : conectado
    SSID                   : MiRed
    AP BSSID               : e0:cc:7a:c1:83:f0
    Banda                 : 2,4 GHz
    Canal: 11
    Tipo de radio          : 802.11n
    Autenticación          : WPA2-Personal
    Velocidad de recepción (Mbps)   : 52
    Velocidad de transmisión (Mbps) : 52
    Señal                           : 73%
    Rssi           : -53
"""

NETSH_INTERFACES_EN = """\
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Realtek 8822CE
    State                  : connected
    SSID                   : Office
    BSSID                  : aa:bb:cc:dd:ee:ff
    Radio type             : 802.11ac
    Authentication         : WPA2-Personal
    Channel                : 44
    Receive rate (Mbps)    : 866.7
    Transmit rate (Mbps)   : 866.7
    Signal                 : 91%
"""

NETSH_REDES_ES = """\
Nombre de interfaz : Wi-Fi
Actualmente hay 2 redes visibles.

SSID 1 : MiRed
    Tipo de red             : Infraestructura
    Autenticación           : WPA2-Personal
    Cifrado                 : CCMP
    BSSID 1                 : e0:cc:7a:c1:83:f0
         Señal             : 73%
         Tipo de radio         : 802.11n
         Banda               : 2,4 GHz
         Canal            : 11
    BSSID 2                 : e6:cc:7a:c1:83:f4
         Señal             : 65%
         Banda               : 5 GHz
         Canal            : 149

SSID 2 :
    Autenticación           : Abierta
    BSSID 1                 : 11:22:33:44:55:66
         Señal             : 20%
         Canal            : 6
"""

PERFILES_ES = """\
Perfiles de usuario
-------------------
    Perfil de todos los usuarios     : Casa
    Perfil de todos los usuarios     : Red con espacios
"""


class TestRutasYMascara(unittest.TestCase):
    def test_gateway_menor_metrica(self):
        self.assertEqual(windows.parsear_rutas(ROUTE_PRINT_ES), "192.168.100.1")

    def test_gateway_ignora_en_vinculo(self):
        self.assertEqual(windows.parsear_rutas(ROUTE_PRINT_EN_ON_LINK), "192.168.1.1")

    def test_sin_gateway(self):
        self.assertIsNone(windows.parsear_rutas("Rutas activas:\nNinguno\n"))

    def test_prefijo_es_en(self):
        self.assertEqual(windows.parsear_prefijo(IPCONFIG_ES, "192.168.100.63"), 24)
        self.assertEqual(windows.parsear_prefijo(IPCONFIG_EN, "10.1.2.30"), 16)
        self.assertIsNone(windows.parsear_prefijo(IPCONFIG_ES, "192.168.100.6"))

    def test_dns_del_adaptador_activo(self):
        self.assertEqual(windows.parsear_dns(IPCONFIG_ALL_ES, "192.168.100.63"),
                         ["fe80::1%12", "192.168.100.1"])
        self.assertEqual(windows.parsear_dns(IPCONFIG_ALL_EN, "192.168.1.34"), ["1.1.1.1", "8.8.8.8"])


class TestConexiones(unittest.TestCase):
    def test_netstat(self):
        conexiones = windows.parsear_netstat(NETSTAT)
        self.assertEqual(len(conexiones), 5)
        self.assertEqual(conexiones[1]["estado"], "LISTENING")    # ESCUCHANDO traducido
        self.assertEqual(conexiones[2]["estado"], "ESTABLISHED")  # ESTABLECIDO traducido
        self.assertEqual(conexiones[4], {"proto": "UDP", "local": "0.0.0.0:5353", "remota": "*:*",
                                         "estado": "", "pid": "2000", "proceso": "?"})

    def test_tasklist(self):
        self.assertEqual(windows.parsear_tasklist(TASKLIST), {"4": "System", "1312": "svchost.exe"})

    def test_arp_sin_broadcast_ni_multicast(self):
        self.assertEqual(windows.parsear_arp(ARP_ES), {"192.168.100.1": "E0-CC-7A-C1-83-EA",
                                                       "192.168.100.99": "64-BB-1E-2A-24-56"})


class TestWifi(unittest.TestCase):
    def test_interfaz_es(self):
        (i,) = windows.parsear_interfaces_wifi(NETSH_INTERFACES_ES)
        self.assertTrue(i["conectado"])
        self.assertEqual((i["ssid"], i["bssid"], i["banda"], i["canal"]),
                         ("MiRed", "e0:cc:7a:c1:83:f0", "2.4 GHz", 11))
        self.assertEqual((i["senal"], i["rssi"], i["rx"]), (73, -53, "52"))

    def test_interfaz_en(self):
        (i,) = windows.parsear_interfaces_wifi(NETSH_INTERFACES_EN)
        self.assertTrue(i["conectado"])
        self.assertEqual((i["bssid"], i["banda"], i["canal"], i["senal"]),
                         ("aa:bb:cc:dd:ee:ff", "5 GHz", 44, 91))
        self.assertIsNone(i["rssi"])

    def test_redes_cercanas(self):
        redes = windows.parsear_redes_wifi(NETSH_REDES_ES)
        self.assertEqual(len(redes), 3)
        self.assertEqual((redes[0]["banda"], redes[1]["banda"]), ("2.4 GHz", "5 GHz"))
        self.assertEqual((redes[2]["ssid"], redes[2]["seguridad"], redes[2]["canal"]),
                         ("(oculta)", "Abierta", 6))

    def test_perfiles(self):
        self.assertEqual([p.strip() for p in windows.PATRON_PERFIL_WIFI.findall(PERFILES_ES)],
                         ["Casa", "Red con espacios"])


class TestAdaptadores(unittest.TestCase):
    def test_un_solo_adaptador_como_objeto(self):
        datos = {"a": {"Name": "Ethernet", "InterfaceDescription": "Intel I219", "Status": "Up",
                       "MacAddress": "AA-BB-CC-DD-EE-FF", "LinkSpeed": "100 Mbps",
                       "MediaType": "802.3"},
                 "i": {"InterfaceAlias": "Ethernet", "IPAddress": "10.0.0.5", "PrefixLength": 24}}
        (a,) = windows.parsear_adaptadores(datos)
        self.assertEqual((a["tipo"], a["estado"], a["conectado"], a["ips"]),
                         ("Cableado", "Conectado", True, ["10.0.0.5/24"]))


if __name__ == "__main__":
    unittest.main()
