"""Página HTML del informe y limpieza de informes guardados."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from testred import gestion_informes, informe_html


def seccion(titulo, estado, lineas, errores=0, avisos=0):
    return {"titulo": titulo, "estado": estado, "errores": errores, "avisos": avisos,
            "lineas": lineas, "consola": [("", l) for l in lineas]}


SECCIONES = [
    seccion("Señal Wi-Fi", "ok", ["Señal:             ████████░░ 75% (~-62 dBm) EXCELENTE"]),
    seccion("Puerta de enlace", "error",
            ["Mínimo: 5.0 ms | Máximo: 99.0 ms | Promedio: 62.8 ms | Jitter: 41.7 ms",
             "Latencia red local: MUY ALTA (62.8 ms)"], errores=1),
    seccion("Latencia", "ok", ["Recibidos: 10/10 | Pérdida: 0%",
                               "Mínimo: 8.0 ms | Máximo: 107 ms | Promedio: 53.1 ms | Jitter: 28.9 ms"]),
    seccion("Resolución DNS", "ok", ["Latencia DNS promedio: NORMAL (26.9 ms)"]),
    seccion("IP pública", "ok", ["IP pública:        186.12.169.7", "Proveedor:         AS11664 Techtel"]),
    seccion("Anomalías de conexiones", "aviso", ["Puerto sensible abierto: 445 (SMB)"], avisos=1),
    seccion("Test de velocidad", "aviso",
            ["Medidor: red de servidores de Speedtest (HTTPS, sin instalar nada).",
             "Servidor: Claro ARGENTINA (Buenos Aires, Argentina, a 17 km)",
             "Ping:     8.4 ms", "Descarga: 199.12 Mbps", "Subida:   223.24 Mbps"], avisos=1),
]


class TestMetricas(unittest.TestCase):
    def test_extraer(self):
        m = informe_html.extraer_metricas(SECCIONES)
        self.assertEqual((m["descarga_mbps"], m["subida_mbps"]), (199.12, 223.24))
        self.assertEqual((m["latencia_ms"], m["perdida"], m["jitter_ms"]), (53.1, 0.0, 28.9))
        self.assertEqual((m["router_ms"], m["senal"], m["dns_ms"]), (62.8, 75, 26.9))
        self.assertEqual(m["medidor"], "Claro ARGENTINA (Buenos Aires, Argentina, a 17 km)")
        self.assertEqual(m["proveedor"], "AS11664 Techtel")

    def test_sin_datos(self):
        m = informe_html.extraer_metricas([])
        self.assertTrue(all(v is None for v in m.values()))

    def test_recomendaciones_segun_resultados(self):
        lista = informe_html.recomendaciones(SECCIONES, informe_html.extraer_metricas(SECCIONES))
        titulos = [r["titulo"] for r in lista]
        self.assertIn("Demora alta dentro de su red", titulos)
        self.assertIn("Conexiones o puertos a revisar", titulos)
        self.assertNotIn("Señal Wi-Fi mejorable", titulos)
        puertos = next(r for r in lista if r["titulo"] == "Conexiones o puertos a revisar")
        self.assertIn("445", puertos["pasos"][0])

    def test_html_escapa_y_contiene_guia(self):
        secciones = SECCIONES + [seccion("<script>x</script>", "ok", ["<b>hola</b>"])]
        pagina = informe_html.armar_html({"encabezado": "Informe", "equipo": "PC<1>", "fecha": datetime(2026, 12, 9, 20, 30),
                                          "sistema": "Windows 11", "version": "3.0", "secciones": secciones})
        self.assertNotIn("<script>x</script>", pagina)
        self.assertNotIn("<b>hola</b>", pagina)
        self.assertIn("&lt;b&gt;hola&lt;/b&gt;", pagina)
        self.assertIn("PC&lt;1&gt;", pagina)
        self.assertIn("Buenas prácticas", pagina)
        self.assertIn("Hay puntos a revisar", pagina.replace("Se detectaron problemas", "Hay puntos a revisar"))


class TestLimpiezaDeInformes(unittest.TestCase):
    def crear(self, carpeta, nombres):
        for nombre in nombres:
            (carpeta / nombre).write_text("x", encoding="utf-8")

    def test_agrupa_y_borra_los_mas_viejos(self):
        with tempfile.TemporaryDirectory() as temporal:
            carpeta = Path(temporal)
            self.crear(carpeta, [f"informe_PC_2026120{d}_101010.{ext}" for d in (1, 2, 3)
                                 for ext in ("txt", "html", "json")])
            self.crear(carpeta, ["notas.txt", "informe_raro.txt"])  # no son informes: no se tocan
            informes = gestion_informes.listar_informes(carpeta)
            self.assertEqual([i["fecha"].day for i in informes], [3, 2, 1])
            self.assertEqual(len(informes[0]["archivos"]), 3)

            borrados = gestion_informes.limpiar_informes(1, sin_preguntar=True, carpeta=carpeta)
            self.assertEqual(borrados, 2)
            restantes = sorted(p.name for p in carpeta.iterdir())
            self.assertEqual(restantes, ["informe_PC_20261203_101010.html", "informe_PC_20261203_101010.json",
                                         "informe_PC_20261203_101010.txt", "informe_raro.txt", "notas.txt"])

    def test_cero_borra_todos_y_carpeta_inexistente(self):
        with tempfile.TemporaryDirectory() as temporal:
            carpeta = Path(temporal)
            self.crear(carpeta, ["informe_PC_20261201_101010.txt"])
            self.assertEqual(gestion_informes.limpiar_informes(0, sin_preguntar=True, carpeta=carpeta), 1)
            self.assertEqual(gestion_informes.listar_informes(carpeta / "no_existe"), [])

    def test_tamano_legible(self):
        self.assertEqual(gestion_informes.tamano_legible(500), "500 bytes")
        self.assertEqual(gestion_informes.tamano_legible(2048), "2.0 KB")


if __name__ == "__main__":
    unittest.main()
