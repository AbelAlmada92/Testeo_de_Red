"""Pruebas de las correcciones de la revisión general."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testred import cli, config, informe_html, sistema, velocidad


class TestValidacionDeConfiguracion(unittest.TestCase):
    def cargar(self, contenido, bom=False):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "config.json"
            ruta.write_text(json.dumps(contenido), encoding="utf-8-sig" if bom else "utf-8")
            return config.cargar(ruta)

    def test_tipos_invalidos_vuelven_al_valor_por_defecto(self):
        cfg, mensaje = self.cargar({"velocidad": {"duracion_segundos": "ocho", "medidor": "otro"},
                                    "umbrales": {"latencia_buena_ms": -5},
                                    "informes_a_conservar": True,
                                    "puertos_sensibles": {"abc": "x"}})
        self.assertEqual(cfg["velocidad"]["duracion_segundos"], 8)
        self.assertEqual(cfg["velocidad"]["medidor"], "auto")
        self.assertEqual(cfg["umbrales"]["latencia_buena_ms"], 60)
        self.assertEqual(cfg["informes_a_conservar"], 20)
        self.assertEqual(cfg["puertos_sensibles"], config.POR_DEFECTO["puertos_sensibles"])
        for clave in ("velocidad.duracion_segundos", "velocidad.medidor", "umbrales.latencia_buena_ms",
                      "informes_a_conservar", "puertos_sensibles"):
            self.assertIn(clave, mensaje)

    def test_claves_desconocidas_y_bom(self):
        cfg, mensaje = self.cargar({"informes_a_conserva": 5, "velocidad": {"limite_mb": 50}}, bom=True)
        self.assertEqual(cfg["velocidad"]["limite_mb"], 50)
        self.assertIn("informes_a_conserva", mensaje)
        self.assertNotIn("informes_a_conserva", cfg)

    def test_configuracion_valida_sin_mensaje(self):
        cfg, mensaje = self.cargar({"umbrales": {"latencia_buena_ms": 30.5},
                                    "dominios_dns": ["example.com"]})
        self.assertIsNone(mensaje)
        self.assertEqual(cfg["dominios_dns"], ["example.com"])

    def test_ejemplo_es_valido(self):
        ruta = Path(__file__).resolve().parents[1] / "config.ejemplo.json"
        _, mensaje = config.cargar(ruta)
        self.assertIsNone(mensaje)


class TestErroresInesperados(unittest.TestCase):
    def test_herramienta_con_error_no_cierra_el_programa(self):
        from testred.menu import Herramienta

        def rota():
            raise ZeroDivisionError("prueba")

        herramienta = Herramienta("rota", "Herramienta rota", rota)
        with mock.patch("testred.menu.buscar", return_value=herramienta), \
                mock.patch.object(sistema, "registrar_fallo", return_value=None), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as salida:
            codigo = cli.ejecutar_herramienta(["rota"])
        self.assertEqual(codigo, 1)
        self.assertIn("ZeroDivisionError", salida.getvalue())

    def test_registro_del_detalle(self):
        with tempfile.TemporaryDirectory() as carpeta, \
                mock.patch.object(config, "CARPETA_REGISTROS", Path(carpeta)):
            try:
                raise ValueError("detalle")
            except ValueError:
                archivo = sistema.registrar_fallo("Prueba")
            texto = archivo.read_text(encoding="utf-8")
        self.assertIn("Prueba", texto)
        self.assertIn("ValueError: detalle", texto)


class TestVelocidadRobusta(unittest.TestCase):
    def test_lista_de_servidores_inesperada(self):
        with self.assertRaises(ValueError):
            velocidad.parsear_servidores_speedtest({"error": "x"})
        self.assertEqual(velocidad.parsear_servidores_speedtest(["texto", {"host": "a.b:8080"}])[0]["puerto"],
                         8080)

    def test_mensaje_429_no_nombra_a_un_servicio_fijo(self):
        self.assertNotIn("Cloudflare", str(velocidad.ServidorRechazo(429, 120)))


class TestRecomendacionWifi(unittest.TestCase):
    def test_sin_wifi_no_recomienda_senal(self):
        secciones = [{"titulo": "Señal Wi-Fi", "estado": "aviso", "errores": 0, "avisos": 1,
                      "lineas": ["No se encontró un adaptador Wi-Fi disponible"], "consola": []}]
        lista = informe_html.recomendaciones(secciones, informe_html.extraer_metricas(secciones))
        self.assertNotIn("Señal Wi-Fi mejorable", [r["titulo"] for r in lista])


if __name__ == "__main__":
    unittest.main()
