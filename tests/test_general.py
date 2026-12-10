"""Funciones comunes: ping, DNS, validadores, configuración, informe, velocidad y CLI."""

import contextlib
import io
import ipaddress
import json
import tempfile
import time
import unittest
from pathlib import Path

from testred import cli, config, informe, red, utilidades, validadores, velocidad, wifi
from testred.sistema import banda_normalizada, cache_temporal, normalizar


class TestPing(unittest.TestCase):
    def test_tiempos_windows_y_linux(self):
        self.assertEqual(red.tiempos_ping("Respuesta desde 8.8.8.8: bytes=32 tiempo=8ms TTL=119"), [8.0])
        # Windows en español escribe "1m" sin la "s" cuando es menor a 1 ms.
        self.assertEqual(red.tiempos_ping("Respuesta desde 10.0.0.1: bytes=32 tiempo<1m TTL=128"), [1.0])
        self.assertEqual(red.tiempos_ping("Reply from 1.1.1.1: bytes=32 time<1ms TTL=57"), [1.0])
        self.assertEqual(red.tiempos_ping("64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=12.3 ms"), [12.3])
        self.assertEqual(red.tiempos_ping("64 bytes desde 1.1.1.1: icmp_seq=1 ttl=57 tiempo=0,045 ms"),
                         [0.045])

    def test_sin_respuesta(self):
        self.assertEqual(red.tiempos_ping("Respuesta desde 192.168.1.5: Host de destino inaccesible."), [])
        self.assertEqual(red.tiempos_ping("From 192.168.1.34 icmp_seq=1 Destination Host Unreachable"), [])


class TestDns(unittest.TestCase):
    def test_paquete_de_consulta(self):
        paquete = red.armar_consulta_dns(0x1234, "www.google.com")
        self.assertEqual(paquete[:2], b"\x12\x34")
        self.assertIn(b"\x03www\x06google\x03com\x00", paquete)
        self.assertEqual(paquete[-4:], b"\x00\x01\x00\x01")  # tipo A, clase IN

    def test_codigo_de_respuesta(self):
        respuesta = b"\x12\x34\x81\x80" + b"\x00" * 8
        self.assertEqual(red.codigo_respuesta_dns(respuesta, 0x1234), 0)
        self.assertIsNone(red.codigo_respuesta_dns(respuesta, 0x9999))
        self.assertEqual(red.codigo_respuesta_dns(b"\x12\x34\x81\x83" + b"\x00" * 8, 0x1234), 3)


class TestValidadores(unittest.TestCase):
    def test_destino(self):
        self.assertEqual(validadores.destino(" google.com "), "google.com")
        for invalido in ("", "-n 5", "a;rm", "a b"):
            with self.assertRaises(ValueError):
                validadores.destino(invalido)

    def test_puertos(self):
        self.assertEqual(validadores.rango_puertos("22,80-82"), [22, 80, 81, 82])
        self.assertEqual(len(validadores.rango_puertos("")), 100)
        for invalido in ("0", "70000", "a-b"):
            with self.assertRaises(ValueError):
                validadores.rango_puertos(invalido)

    def test_mac_url_red(self):
        self.assertEqual(validadores.mac("aa:bb:cc:dd:ee:ff"), "AABBCCDDEEFF")
        self.assertEqual(validadores.url("www.google.com"), "https://www.google.com")
        self.assertEqual(str(validadores.red("10.0.0.5 255.255.0.0")), "10.0.0.5/16")
        self.assertEqual(str(validadores.red("192.168.1.10")), "192.168.1.10/24")
        with self.assertRaises(ValueError):
            validadores.mac("12345")


class TestUtilidades(unittest.TestCase):
    def test_subred_26(self):
        d = utilidades.datos_subred(ipaddress.ip_interface("192.168.1.10/26"))
        self.assertEqual((d["red"], d["broadcast"], d["primero"], d["ultimo"], d["utilizables"]),
                         ("192.168.1.0/26", "192.168.1.63", "192.168.1.1", "192.168.1.62", 62))
        self.assertEqual((d["clase"], d["tipo"]), ("C", "Privada"))

    def test_subred_31_y_cgnat(self):
        d = utilidades.datos_subred(ipaddress.ip_interface("100.70.1.1/31"))
        self.assertEqual((d["utilizables"], d["tipo"]), (2, "CGNAT (compartida por el proveedor)"))

    def test_paquete_magico(self):
        paquete = utilidades.paquete_magico("001122334455")
        self.assertEqual(len(paquete), 102)
        self.assertTrue(paquete.startswith(b"\xff" * 6 + bytes.fromhex("001122334455")))


class TestWifiCanales(unittest.TestCase):
    def test_canal_24(self):
        redes = [{"canal": 1, "senal": 80}, {"canal": 6, "senal": 60}, {"canal": 3, "senal": 50}]
        self.assertEqual(wifi.recomendar_canal_24(redes)[0], 11)

    def test_canal_5(self):
        self.assertEqual(wifi.recomendar_canal_5([{"canal": 36}, {"canal": 149}])[0], 40)

    def test_banda(self):
        self.assertEqual(banda_normalizada("2,4 GHz"), "2.4 GHz")
        self.assertEqual(banda_normalizada("", 149), "5 GHz")
        self.assertEqual(banda_normalizada("", 5, 5975), "6 GHz")
        self.assertEqual(normalizar(" Señal  de Red "), "senal de red")


class TestConfiguracion(unittest.TestCase):
    def test_combina_y_reemplaza(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "config.json"
            ruta.write_text(json.dumps({"umbrales": {"latencia_buena_ms": 30},
                                        "puertos_sensibles": {"22": "SSH"}}), encoding="utf-8")
            cfg, mensaje = config.cargar(ruta)
        self.assertIsNone(mensaje)
        self.assertEqual(cfg["umbrales"]["latencia_buena_ms"], 30)
        self.assertEqual(cfg["umbrales"]["latencia_alta_ms"], 100)  # se conserva el resto
        self.assertEqual(cfg["puertos_sensibles"], {"22": "SSH"})  # esta clave se reemplaza

    def test_json_invalido_usa_valores_por_defecto(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "config.json"
            ruta.write_text("{ esto no es json", encoding="utf-8")
            cfg, mensaje = config.cargar(ruta)
        self.assertIsNotNone(mensaje)
        self.assertEqual(cfg, config.POR_DEFECTO)


class TestCache(unittest.TestCase):
    def test_no_guarda_resultados_vacios(self):
        llamadas = []

        @cache_temporal(60)
        def consultar():
            llamadas.append(1)
            return None if len(llamadas) == 1 else "dato"

        self.assertIsNone(consultar())
        self.assertEqual(consultar(), "dato")
        self.assertEqual(consultar(), "dato")
        self.assertEqual(len(llamadas), 2)


class TestInforme(unittest.TestCase):
    def test_duplicador_fileno_compatible(self):
        # Librerías como speedtest-cli llaman a fileno() y solo esperan OSError.
        duplicador = informe.Duplicador(io.StringIO())
        with self.assertRaises(OSError):
            duplicador.fileno()
        duplicador.write("hola")
        self.assertEqual(duplicador.texto.getvalue(), "hola")

    def test_analizar_colores_y_progreso(self):
        texto = "\x1b[32mbien\n\x1b[31mmal\n\x1b[33mojo\nProgreso: 10%\rProgreso: 100%\n"
        self.assertEqual(informe.analizar(texto), (1, 1, "error"))
        self.assertEqual(informe.lineas_de(texto)[-1], "Progreso: 100%")


class TestVelocidad(unittest.TestCase):
    def test_latencia_con_rtt_del_servidor(self):
        cabecera = 'cfSpeedEdge;dur=5, cfL4;desc="?proto=TCP&rtt=6506&min_rtt=6445"'
        self.assertAlmostEqual(velocidad.latencia_de_respuesta(cabecera, 40), 6.506)

    def test_latencia_sin_rtt(self):
        self.assertAlmostEqual(velocidad.latencia_de_respuesta("cfRequestDuration;dur=2.5", 10), 7.5)

    def test_respuesta_429(self):
        class Respuesta:
            status = 429

            def read(self):
                return b"0"

            def getheader(self, nombre):
                return "3386" if nombre == "Retry-After" else None

        with self.assertRaises(velocidad.ServidorRechazo) as contexto:
            velocidad.verificar_respuesta(Respuesta())
        self.assertIn("56 minutos", str(contexto.exception))

    def test_ookla_json(self):
        salida = ('{"type":"log","level":"info","message":"x"}\n'
                  '{"type":"result","ping":{"jitter":0.8,"latency":5.2},'
                  '"download":{"bandwidth":37500000},"upload":{"bandwidth":12500000},'
                  '"server":{"name":"Telecom","location":"Buenos Aires","country":"Argentina"},'
                  '"result":{"url":"https://www.speedtest.net/result/c/abc"}}\n')
        datos, problema = velocidad.parsear_ookla(salida)
        self.assertIsNone(problema)
        self.assertEqual((datos["ping_ms"], datos["descarga_mbps"], datos["subida_mbps"]), (5.2, 300.0, 100.0))
        self.assertIn("Buenos Aires", datos["servidor"])

    def test_ookla_sin_resultado(self):
        datos, problema = velocidad.parsear_ookla(
            '{"type":"log","level":"error","message":"Configuration - Could not retrieve"}')
        self.assertIsNone(datos)
        self.assertIn("Could not retrieve", problema)

    def test_bloqueo_recordado(self):
        original = velocidad.ARCHIVO_BLOQUEO
        with tempfile.TemporaryDirectory() as carpeta:
            velocidad.ARCHIVO_BLOQUEO = Path(carpeta) / "bloqueo.json"
            try:
                self.assertEqual(velocidad.segundos_de_bloqueo(), 0)
                velocidad.ARCHIVO_BLOQUEO.write_text('{"hasta": 1000}', encoding="utf-8")
                self.assertEqual(velocidad.segundos_de_bloqueo(ahora=400), 600)
                self.assertEqual(velocidad.segundos_de_bloqueo(ahora=2000), 0)
                velocidad.borrar_bloqueo()
                self.assertFalse(velocidad.ARCHIVO_BLOQUEO.exists())
            finally:
                velocidad.ARCHIVO_BLOQUEO = original

    def test_transferencia_se_corta_al_limite_de_datos(self):
        def trabajo(indice, contador, detener):
            while not detener.is_set():
                contador[indice] += 100_000
                time.sleep(0.01)

        inicio = time.monotonic()
        velocidad.medir_transferencia(trabajo, duracion=10, conexiones=2,
                                      limite_bytes=3_000_000, etiqueta="Prueba")
        self.assertLess(time.monotonic() - inicio, 5)

    def test_transferencia_rechazada(self):
        def trabajo(indice, contador, detener):
            raise velocidad.ServidorRechazo(429, 60)

        with self.assertRaises(velocidad.ServidorRechazo):
            velocidad.medir_transferencia(trabajo, duracion=5, conexiones=2,
                                          limite_bytes=10**9, etiqueta="Prueba")

    def test_trace(self):
        self.assertEqual(velocidad.parsear_trace("fl=1\ncolo=EZE\nloc=AR\n")["colo"], "EZE")


class TestRespaldoDeVelocidad(unittest.TestCase):
    """La cadena de medidores: si Cloudflare bloquea, se mide con otro."""

    def setUp(self):
        self.originales = {n: getattr(velocidad, n) for n in
                           ("test_cloudflare", "test_speedtest_web", "buscar_ookla",
                            "segundos_de_bloqueo", "guardar_bloqueo")}
        self.guardado = []
        velocidad.buscar_ookla = lambda: None
        velocidad.guardar_bloqueo = self.guardado.append
        velocidad.test_speedtest_web = lambda: {"medidor": "web"}

    def tearDown(self):
        for nombre, valor in self.originales.items():
            setattr(velocidad, nombre, valor)

    def ejecutar(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return velocidad.test_velocidad()

    def test_429_pasa_al_respaldo_y_recuerda_bloqueo(self):
        velocidad.segundos_de_bloqueo = lambda ahora=None: 0

        def bloqueado():
            raise velocidad.ServidorRechazo(429, 1800)

        velocidad.test_cloudflare = bloqueado
        self.assertEqual(self.ejecutar(), {"medidor": "web"})
        self.assertEqual(self.guardado, [1800])

    def test_bloqueo_recordado_no_consulta_cloudflare(self):
        velocidad.segundos_de_bloqueo = lambda ahora=None: 1200
        velocidad.test_cloudflare = lambda: self.fail("no debía consultar a Cloudflare")
        self.assertEqual(self.ejecutar(), {"medidor": "web"})

    def test_todos_fallan(self):
        velocidad.segundos_de_bloqueo = lambda ahora=None: 0

        def falla():
            raise OSError("sin conexión")

        velocidad.test_cloudflare = velocidad.test_speedtest_web = falla
        self.assertIsNone(self.ejecutar())

    def test_lista_de_servidores(self):
        servidores = velocidad.parsear_servidores_speedtest([
            {"name": "Buenos Aires", "country": "Argentina", "sponsor": "Claro",
             "host": "speedtest.claro.com.ar.prod.hosts.ooklaserver.net:8080", "distance": 17},
            {"name": "Sin host", "host": ""},
        ])
        self.assertEqual(len(servidores), 1)
        self.assertEqual((servidores[0]["host"], servidores[0]["puerto"], servidores[0]["proveedor"]),
                         ("speedtest.claro.com.ar.prod.hosts.ooklaserver.net", 8080, "Claro"))


class TestLineaDeComandos(unittest.TestCase):
    def test_convertir_datos(self):
        from testred.menu import buscar
        self.assertEqual(cli.convertir_datos(buscar("puerto"), ["host.local", "443"]), ["host.local", 443])
        self.assertEqual(cli.convertir_datos(buscar("monitor"), []), [5, 0])
        with self.assertRaises(ValueError):
            cli.convertir_datos(buscar("puerto"), ["host.local"])
        with self.assertRaises(ValueError):
            cli.convertir_datos(buscar("ping"), ["sobra"])

    def test_ids_unicos(self):
        from testred.menu import todas_las_herramientas
        ids = [h.id for h in todas_las_herramientas()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 35)


if __name__ == "__main__":
    unittest.main()
