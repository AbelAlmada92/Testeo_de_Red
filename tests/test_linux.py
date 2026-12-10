"""Intérpretes de Linux con salidas reales (LC_ALL=C), probados desde cualquier sistema."""

import unittest

from testred.plataformas import linux

PROC_NET_ROUTE = """\
Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlp2s0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
enp3s0\t00000000\t0100000A\t0003\t0\t0\t100\t00000000\t0\t0\t0
wlp2s0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0
"""

PROC_NET_ARP = """\
IP address       HW type     Flags       HW address            Mask     Device
192.168.1.1      0x1         0x2         e0:cc:7a:c1:83:ea     *        wlp2s0
192.168.1.50     0x1         0x0         00:00:00:00:00:00     *        wlp2s0
192.168.1.77     0x1         0x2         26:5d:d3:5d:d6:9e     *        wlp2s0
"""

IP_ADDR = """\
1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever preferred_lft forever
3: wlp2s0    inet 192.168.1.34/24 brd 192.168.1.255 scope global dynamic noprefixroute wlp2s0\\       valid_lft 86000sec preferred_lft 86000sec
4: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\\       valid_lft forever preferred_lft forever
"""

RESOLVECTL_DNS = """\
Global:
Link 2 (enp3s0):
Link 3 (wlp2s0): 192.168.1.1 fe80::1%wlp2s0
Link 4 (docker0):
"""

RESOLV_CONF = """\
# This is /run/systemd/resolve/stub-resolv.conf managed by man:systemd-resolved(8).
nameserver 127.0.0.53
options edns0 trust-ad
search lan
"""

SS = """\
Netid State  Recv-Q Send-Q      Local Address:Port    Peer Address:Port Process
udp   UNCONN 0      0           127.0.0.53%lo:53           0.0.0.0:*     users:(("systemd-resolve",pid=612,fd=13))
tcp   LISTEN 0      4096        127.0.0.53%lo:53           0.0.0.0:*     users:(("systemd-resolve",pid=612,fd=14))
tcp   LISTEN 0      128               0.0.0.0:22           0.0.0.0:*
tcp   ESTAB  0      0            192.168.1.34:43210  140.82.112.26:443   users:(("firefox",pid=2000,fd=99))
tcp   TIME-WAIT 0   0            192.168.1.34:43211  140.82.112.26:443
tcp   LISTEN 0      511                  [::]:80              [::]:*
"""

NMCLI_WIFI = """\
*:MiRed:E0\\:CC\\:7A\\:C1\\:83\\:F0:6:2437 MHz:130 Mbit/s:80:WPA2
 :MiRed-5G:E6\\:CC\\:7A\\:C1\\:83\\:F4:149:5745 MHz:540 Mbit/s:65:WPA2 WPA3
 ::11\\:22\\:33\\:44\\:55\\:66:1:2412 MHz:54 Mbit/s:20:
 :Cafe\\:Bar:AA\\:BB\\:CC\\:DD\\:EE\\:FF:11:2462 MHz:65 Mbit/s:35:--
"""

NMCLI_DISPOSITIVOS = """\
wlp2s0:wifi:connected:MiRed
enp3s0:ethernet:unavailable:
lo:loopback:connected (externally):lo
"""

NMCLI_CONEXIONES = """\
MiRed:802-11-wireless
Wired connection 1:802-3-ethernet
Cafe\\:Bar:802-11-wireless
"""


class TestRutasYDireccion(unittest.TestCase):
    def test_gateway_menor_metrica(self):
        self.assertEqual(linux.parsear_proc_route(PROC_NET_ROUTE), "10.0.0.1")

    def test_sin_gateway(self):
        self.assertIsNone(linux.parsear_proc_route(PROC_NET_ROUTE.splitlines()[0]))

    def test_ip_addr(self):
        direcciones = linux.parsear_ip_addr(IP_ADDR)
        self.assertEqual(direcciones["wlp2s0"], [("192.168.1.34", 24)])
        self.assertEqual(direcciones["docker0"], [("172.17.0.1", 16)])

    def test_dns(self):
        self.assertEqual(linux.parsear_resolvectl(RESOLVECTL_DNS), ["192.168.1.1", "fe80::1%wlp2s0"])
        self.assertEqual(linux.parsear_resolv_conf(RESOLV_CONF), ["127.0.0.53"])


class TestConexionesYVecinos(unittest.TestCase):
    def test_ss(self):
        conexiones = linux.parsear_ss(SS)
        self.assertEqual(len(conexiones), 6)
        self.assertEqual(conexiones[0]["estado"], "")  # UDP sin estado, como en Windows
        self.assertEqual((conexiones[1]["estado"], conexiones[1]["pid"], conexiones[1]["proceso"]),
                         ("LISTENING", "612", "systemd-resolve"))
        self.assertEqual((conexiones[2]["pid"], conexiones[2]["proceso"]), ("-", "?"))
        self.assertEqual(conexiones[3]["estado"], "ESTABLISHED")
        self.assertEqual(conexiones[4]["estado"], "TIME_WAIT")
        self.assertEqual(conexiones[5]["local"], "[::]:80")

    def test_arp_sin_incompletos(self):
        self.assertEqual(linux.parsear_proc_arp(PROC_NET_ARP),
                         {"192.168.1.1": "E0-CC-7A-C1-83-EA", "192.168.1.77": "26-5D-D3-5D-D6-9E"})


class TestWifi(unittest.TestCase):
    def test_dividir_con_escapes(self):
        self.assertEqual(linux.dividir_nmcli(r"*:Cafe\:Bar:AA\:BB:6"), ["*", "Cafe:Bar", "AA:BB", "6"])

    def test_redes(self):
        redes = linux.parsear_nmcli_wifi(NMCLI_WIFI)
        self.assertEqual(len(redes), 4)
        self.assertTrue(redes[0]["en_uso"])
        self.assertEqual((redes[0]["bssid"], redes[0]["banda"], redes[0]["canal"], redes[0]["senal"]),
                         ("e0:cc:7a:c1:83:f0", "2.4 GHz", 6, 80))
        self.assertEqual((redes[1]["banda"], redes[1]["velocidad"]), ("5 GHz", 540))
        self.assertEqual((redes[2]["ssid"], redes[2]["seguridad"]), ("(oculta)", "Abierta"))
        self.assertEqual((redes[3]["ssid"], redes[3]["seguridad"]), ("Cafe:Bar", "Abierta"))

    def test_dispositivos(self):
        dispositivos = linux.parsear_nmcli_dispositivos(NMCLI_DISPOSITIVOS)
        self.assertEqual(dispositivos[0], ("wlp2s0", "wifi", "connected", "MiRed"))
        self.assertEqual(len(dispositivos), 3)

    def test_conexiones_guardadas_con_dos_puntos(self):
        nombres = [c[0] for c in map(linux.dividir_nmcli, NMCLI_CONEXIONES.splitlines())
                   if len(c) >= 2 and c[1] == "802-11-wireless"]
        self.assertEqual(nombres, ["MiRed", "Cafe:Bar"])


class TestComandos(unittest.TestCase):
    def test_ping(self):
        self.assertEqual(linux.comando_ping("8.8.8.8", 4, 2000), ["ping", "-c", "4", "-W", "2", "8.8.8.8"])
        self.assertEqual(linux.comando_ping("8.8.8.8", 1, 600)[4], "1")  # mínimo 1 segundo

    def test_ping_mtu(self):
        self.assertEqual(linux.comando_ping_mtu("1.1.1.1", 1472),
                         ["ping", "-c", "1", "-M", "do", "-s", "1472", "-W", "2", "1.1.1.1"])


if __name__ == "__main__":
    unittest.main()
