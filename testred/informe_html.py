"""Página HTML del informe: resumen visual, recomendaciones según los resultados,
detalle por prueba y guía de buenas prácticas.

La página es un único archivo sin recursos externos: se ve igual sin internet,
se adapta al modo claro/oscuro del sistema y se puede imprimir o guardar como PDF.
"""

import html
import re

from .config import CONFIG

NOMBRES_ESTADO = {"ok": "Correcto", "aviso": "Revisar", "error": "Problema"}


# ---------------------------------------------------------------------------
# Datos clave extraídos del texto de cada prueba
# ---------------------------------------------------------------------------

def _buscar(patron, lineas, convertir=float):
    for linea in lineas:
        coincidencia = re.search(patron, linea)
        if coincidencia:
            try:
                valor = coincidencia.group(1).strip()
                return valor if convertir is str else convertir(valor.replace(",", "."))
            except ValueError:
                return None
    return None


def extraer_metricas(secciones):
    """Valores principales del informe (None si la prueba no se hizo o no los mostró)."""
    lineas = {s["titulo"]: s["lineas"] for s in secciones}
    velocidad = lineas.get("Test de velocidad", [])
    return {
        "descarga_mbps": _buscar(r"Descarga:\s+([\d.]+)\s*Mbps", velocidad),
        "subida_mbps": _buscar(r"Subida:\s+([\d.]+)\s*Mbps", velocidad),
        "medidor": _buscar(r"^(?:Medidor|Servidor):\s+(.+)$", velocidad[::-1], str),
        "latencia_ms": _buscar(r"Promedio:\s+([\d.]+)\s*ms", lineas.get("Latencia", [])),
        "perdida": _buscar(r"Pérdida:\s+([\d.]+)%", lineas.get("Latencia", [])),
        "jitter_ms": _buscar(r"Jitter:\s+([\d.]+)\s*ms", lineas.get("Latencia", [])),
        "router_ms": _buscar(r"Promedio:\s+([\d.]+)\s*ms", lineas.get("Puerta de enlace", [])),
        "senal": _buscar(r"Señal:\s+\S*\s*(\d+)%", lineas.get("Señal Wi-Fi", []), int),
        "dns_ms": _buscar(r"Latencia DNS promedio:.*\(([\d.]+)\s*ms\)",
                          lineas.get("Resolución DNS", [])),
        "dns_rapido": _buscar(r"El más rápido:\s+(.+?) con", lineas.get("Comparación de DNS", []), str),
        "ip_publica": _buscar(r"IP pública:\s+(\S+)", lineas.get("IP pública", []), str),
        "proveedor": _buscar(r"Proveedor:\s+(.+)$", lineas.get("IP pública", []), str),
    }


def _estado_por_umbral(valor, bueno, alto):
    if valor is None:
        return ""
    return "ok" if valor <= bueno else "aviso" if valor <= alto else "error"


def indicadores(metricas):
    """Tarjetas del resumen: (título, valor, unidad, estado, nota)."""
    u = CONFIG["umbrales"]
    m = metricas
    senal = m["senal"]
    tarjetas = [
        ("Descarga", m["descarga_mbps"], "Mbps", "ok" if m["descarga_mbps"] else "",
         (m["medidor"] or "Test de velocidad").split(" (")[0]),
        ("Subida", m["subida_mbps"], "Mbps", "ok" if m["subida_mbps"] else "", "Test de velocidad"),
        ("Latencia a internet", m["latencia_ms"], "ms",
         _estado_por_umbral(m["latencia_ms"], u["latencia_buena_ms"], u["latencia_alta_ms"]),
         f"Pérdida {m['perdida']:g}% · jitter {m['jitter_ms']:g} ms"
         if m["perdida"] is not None and m["jitter_ms"] is not None else "Ping a " + CONFIG["destino_internet"]),
        ("Latencia al router", m["router_ms"], "ms",
         _estado_por_umbral(m["router_ms"], u["gateway_bueno_ms"], u["gateway_alto_ms"]), "Red local"),
        ("Señal Wi-Fi", senal, "%",
         "" if senal is None else "ok" if senal >= 60 else "aviso" if senal >= 40 else "error",
         "Conexión inalámbrica" if senal is not None else "Sin Wi-Fi o por cable"),
        ("DNS", m["dns_ms"], "ms", _estado_por_umbral(m["dns_ms"], u["dns_bueno_ms"], u["dns_alto_ms"]),
         "Tiempo de resolución"),
    ]
    return tarjetas


# ---------------------------------------------------------------------------
# Recomendaciones según lo detectado
# ---------------------------------------------------------------------------

def recomendaciones(secciones, metricas):
    """Lista de {titulo, nivel, motivo, pasos} para los problemas detectados."""
    estado = {s["titulo"]: s["estado"] for s in secciones}
    texto = {s["titulo"]: "\n".join(s["lineas"]) for s in secciones}
    u = CONFIG["umbrales"]
    m = metricas
    lista = []

    def agregar(titulo, nivel, motivo, pasos):
        lista.append({"titulo": titulo, "nivel": nivel, "motivo": motivo, "pasos": pasos})

    if estado.get("Salida a internet") == "error":
        agregar("Sin salida a internet", "error",
                "El equipo no logró comunicarse con servidores de internet.",
                ["Verifique que el cable de red o el Wi-Fi estén conectados.",
                 "Revise las luces del módem/ONT: una luz roja (LOS / PON) indica corte de la línea del proveedor.",
                 "Apague el módem y el router 30 segundos, enciéndalos y espere 2 a 3 minutos.",
                 "Pruebe con otro dispositivo: si tampoco navega, el problema es de la línea o del proveedor.",
                 "Use la herramienta «Reparación rápida de red» si solo falla este equipo."])

    if (m["router_ms"] is not None and m["router_ms"] > u["gateway_bueno_ms"]) \
            or estado.get("Puerta de enlace") in ("aviso", "error"):
        valor = f" ({m['router_ms']:g} ms; lo normal es menos de {u['gateway_bueno_ms']} ms)" \
            if m["router_ms"] is not None else ""
        agregar("Demora alta dentro de su red", estado.get("Puerta de enlace") or "aviso",
                f"El router tarda en responder{valor}. Suele deberse al Wi-Fi, no al proveedor.",
                ["Si puede, conecte el equipo por cable y repita la prueba para confirmarlo.",
                 "Acérquese al router o elimine obstáculos (paredes, espejos, electrodomésticos).",
                 "Desactive el ahorro de energía del adaptador Wi-Fi (Administrador de dispositivos "
                 "→ adaptador → Administración de energía).",
                 "Revise si otros dispositivos están descargando o transmitiendo video en ese momento.",
                 "Reinicie el router y actualice su firmware."])

    # Solo si hay una conexión Wi-Fi medida (sin adaptador o desconectado no aplica).
    if m["senal"] is not None and (m["senal"] < 60 or estado.get("Señal Wi-Fi") == "error"):
        agregar("Señal Wi-Fi mejorable", estado.get("Señal Wi-Fi") or "aviso",
                f"La señal es del {m['senal']}%." if m["senal"] is not None else "La señal Wi-Fi es baja.",
                ["Ubique el router en un lugar central, elevado y despejado.",
                 "Cerca del router use 5 GHz (más rápida); lejos, 2.4 GHz (más alcance).",
                 "Use la herramienta «Redes Wi-Fi cercanas» para elegir el canal menos ocupado.",
                 "En casas grandes considere un sistema mesh o un repetidor bien ubicado."])

    if estado.get("Latencia") in ("aviso", "error") or (m["perdida"] or 0) > 0:
        agregar("Latencia o pérdida hacia internet", estado.get("Latencia") or "aviso",
                "Las respuestas desde internet son lentas o se pierden paquetes: afecta "
                "videollamadas y juegos en línea.",
                ["Repita la prueba en otro horario: si solo pasa en horas pico, es congestión del proveedor.",
                 "Pausar descargas, actualizaciones y sincronización en la nube mientras usa videollamadas.",
                 "Use «Diagnóstico de latencia por servicio» para ver en qué tramo aparece la demora.",
                 "Si la pérdida persiste con cable, informe al proveedor adjuntando este informe."])

    if estado.get("Resolución DNS") in ("aviso", "error") or estado.get("Comparación de DNS") in ("aviso", "error"):
        pasos = ["Use «Comparar servidores DNS» para medir sin caché cuál responde más rápido.",
                 "Si un servidor público es claramente más rápido, configúrelo en el router "
                 "(así se aplica a todos los dispositivos)."]
        if m["dns_rapido"] and m["dns_rapido"].startswith("DNS del sistema"):
            pasos = ["El DNS configurado en su equipo fue el más rápido de la comparación: no hace "
                     "falta cambiarlo. La demora suele ser momentánea o venir del Wi-Fi.",
                     "Si las páginas tardan en empezar a cargar con frecuencia, repita la prueba por cable."]
        elif m["dns_rapido"]:
            pasos.insert(0, f"En esta prueba el más rápido fue: {m['dns_rapido']}.")
        agregar("Resolución de nombres (DNS) lenta o con fallos", "aviso",
                "El DNS traduce nombres como google.com a direcciones; si es lento, las páginas tardan en empezar a cargar.",
                pasos)

    anomalias = texto.get("Anomalías de conexiones", "")
    if estado.get("Anomalías de conexiones") in ("aviso", "error"):
        pasos = ["Cierre los programas que no reconozca y analice el equipo con su antivirus.",
                 "Mantenga activo el firewall del sistema."]
        if re.search(r"\b445\b", anomalias):
            pasos.insert(0, "El puerto 445 (archivos compartidos) está abierto: si no comparte carpetas, "
                            "desactive «Uso compartido de archivos e impresoras», y nunca lo use en redes públicas.")
        if re.search(r"\b3389\b", anomalias):
            pasos.insert(0, "El escritorio remoto (3389) está abierto: desactívelo si no lo usa o protéjalo con VPN.")
        agregar("Conexiones o puertos a revisar", estado.get("Anomalías de conexiones"),
                "Se detectaron puertos sensibles abiertos o una cantidad inusual de conexiones.", pasos)

    if estado.get("Adaptadores de red") in ("aviso", "error"):
        agregar("Adaptador de red a revisar", "aviso",
                "Algún adaptador tiene una configuración llamativa.",
                ["Una IP 169.254.x.x significa que el adaptador no obtuvo dirección del router "
                 "(normal si está desconectado, como el Bluetooth).",
                 "Si es el adaptador que usa para navegar: reinicie el router y ejecute «Reparación rápida de red».",
                 "Actualice el controlador del adaptador desde la web del fabricante."])

    if estado.get("Test de velocidad") == "error":
        agregar("No se pudo medir la velocidad", "error",
                "Ningún servidor de medición completó la prueba.",
                ["Repita la prueba en unos minutos.",
                 "Verifique que un antivirus o firewall no esté bloqueando al programa."])
    elif m["descarga_mbps"] is not None and m["descarga_mbps"] < 10:
        agregar("Velocidad de descarga baja", "aviso",
                f"Se midieron {m['descarga_mbps']:.1f} Mbps.",
                ["Compare con la velocidad de su plan: por Wi-Fi es normal obtener entre 50% y 70% de lo contratado.",
                 "Repita la prueba por cable y con el resto de los dispositivos en pausa.",
                 "Si por cable no llega al 80% del plan en varios horarios, reclame al proveedor con este informe."])

    return lista


# ---------------------------------------------------------------------------
# Guía de buenas prácticas (fija)
# ---------------------------------------------------------------------------

PASOS_DIAGNOSTICO = [
    ("¿Falla en un dispositivo o en todos?",
     "Si solo falla uno, el problema está en ese equipo (controladores, configuración, antivirus). "
     "Si fallan todos, está en el router o en la línea."),
    ("Reinicie en orden",
     "Apague el módem/ONT y el router, espere 30 segundos, encienda primero el módem y luego el router. "
     "Espere 2 a 3 minutos antes de probar."),
    ("Pruebe por cable",
     "Si por cable funciona bien y por Wi-Fi no, el problema es la señal inalámbrica, no el proveedor."),
    ("Mire las luces del módem",
     "Luz roja o parpadeando en LOS / PON / DSL indica un problema en la línea: corresponde llamar al proveedor."),
    ("Consulte si hay cortes en su zona",
     "Muchos proveedores informan caídas masivas en su web, aplicación o redes sociales."),
    ("Genere este informe y compártalo",
     "Si debe reclamar, el informe con fecha, latencia, pérdida y velocidad agiliza la atención técnica."),
]

GUIA = [
    ("wifi", "Wi-Fi", [
        "Ubique el router en un lugar central, elevado y fuera de muebles cerrados.",
        "Aléjelo de microondas, teléfonos inalámbricos, espejos, peceras y paredes gruesas.",
        "Use 5 GHz para velocidad cerca del router y 2.4 GHz para mayor alcance.",
        "Elija el canal menos ocupado; en 2.4 GHz use solo 1, 6 u 11.",
        "Para casas grandes, un sistema mesh rinde mejor que varios repetidores.",
    ]),
    ("router", "Router y equipos", [
        "Actualice el firmware del router y los controladores de red del equipo.",
        "Reinícielo cada tanto y manténgalo ventilado: el calor lo vuelve inestable.",
        "Cambie la contraseña de administración que trae de fábrica.",
        "Para teletrabajo, videollamadas o juegos, prefiera siempre el cable.",
    ]),
    ("seguridad", "Seguridad", [
        "Use cifrado WPA2 o WPA3 con una contraseña larga; desactive WPS.",
        "Cree una red de invitados para visitas y dispositivos inteligentes.",
        "No comparta carpetas ni impresoras en redes públicas; use VPN en Wi-Fi de bares o aeropuertos.",
        "Mantenga el sistema y el antivirus actualizados y el firewall activo.",
        "Revise periódicamente los dispositivos conectados con «Escanear red local».",
    ]),
    ("uso", "Uso eficiente de la conexión", [
        "Programe actualizaciones y descargas grandes fuera del horario de uso.",
        "Pause la sincronización en la nube durante videollamadas.",
        "Limite la calidad de video en el streaming si varios lo usan a la vez.",
        "Si el router lo permite, active QoS para priorizar videollamadas y juegos.",
    ]),
]

REFERENCIAS = [
    ("Latencia (ping)", "Menos de 30 ms excelente · 30 a 60 ms bueno · más de 100 ms se nota en videollamadas y juegos"),
    ("Jitter", "Menos de 10 ms ideal · más de 30 ms produce cortes en llamadas"),
    ("Pérdida de paquetes", "0% es lo esperado · más de 1% causa cortes"),
    ("Latencia al router", f"Menos de {CONFIG['umbrales']['gateway_bueno_ms']} ms por cable o buen Wi-Fi"),
    ("Señal Wi-Fi", "Más de 60% buena · 40 a 60% aceptable · menos de 40% inestable"),
    ("Velocidad necesaria", "Videollamada HD 3–4 Mbps · streaming HD 5 Mbps · 4K 25 Mbps (por usuario)"),
]


# ---------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------

ESTILOS = """
:root {
  --fondo: #f4f6fb; --superficie: #ffffff; --superficie-2: #f8fafc; --borde: #e3e8f0;
  --texto: #1c2434; --suave: #5b6578; --marca: #3056d3; --marca-suave: #e8eefc;
  --ok: #15803d; --ok-fondo: #e7f6ec; --aviso: #b45309; --aviso-fondo: #fdf3e2;
  --error: #c2261c; --error-fondo: #fdeceb; --sombra: 0 1px 2px rgba(16,24,40,.05), 0 4px 16px rgba(16,24,40,.06);
  --consola: #0f172a; --consola-texto: #d7deea;
}
@media (prefers-color-scheme: dark) {
  :root {
    --fondo: #0d1117; --superficie: #161b24; --superficie-2: #1b2230; --borde: #2a3242;
    --texto: #e6eaf2; --suave: #9aa4b6; --marca: #7c9cff; --marca-suave: #1f2a44;
    --ok: #4ade80; --ok-fondo: #12301f; --aviso: #fbbf24; --aviso-fondo: #33270f;
    --error: #f87171; --error-fondo: #3a1616; --sombra: 0 1px 2px rgba(0,0,0,.3);
    --consola: #0a0e14;
  }
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body { margin: 0; background: var(--fondo); color: var(--texto);
  font: 15px/1.55 "Segoe UI", system-ui, -apple-system, Ubuntu, Roboto, sans-serif; }
.contenedor { max-width: 1120px; margin: 0 auto; padding: 0 24px 48px; }
header.portada { background: linear-gradient(135deg, #1e3a8a, #3056d3 55%, #0ea5e9); color: #fff;
  padding: 36px 0 84px; }
header.portada .contenedor { padding-bottom: 0; }
.marca { font-size: 13px; letter-spacing: .08em; text-transform: uppercase; opacity: .85; font-weight: 600; }
header h1 { margin: 6px 0 6px; font-size: 30px; font-weight: 700; letter-spacing: -.01em; }
.datos-equipo { display: flex; flex-wrap: wrap; gap: 8px 22px; opacity: .92; font-size: 14px; }
nav.indice { position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--superficie) 88%, transparent);
  backdrop-filter: blur(8px); border-bottom: 1px solid var(--borde); }
nav.indice .contenedor { display: flex; gap: 4px; padding: 8px 24px; overflow-x: auto; scrollbar-width: none; }
nav.indice .contenedor::-webkit-scrollbar { display: none; }
nav.indice a { color: var(--suave); text-decoration: none; padding: 6px 12px; border-radius: 8px;
  font-size: 14px; font-weight: 600; white-space: nowrap; }
nav.indice a:hover { background: var(--marca-suave); color: var(--marca); }
.estado-general { margin-top: -60px; background: var(--superficie); border-radius: 16px; box-shadow: var(--sombra);
  border: 1px solid var(--borde); padding: 22px 24px; display: flex; gap: 18px; align-items: center; }
.icono-estado { flex: none; width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center;
  font-size: 26px; font-weight: 700; }
.estado-general.ok .icono-estado { background: var(--ok-fondo); color: var(--ok); }
.estado-general.aviso .icono-estado { background: var(--aviso-fondo); color: var(--aviso); }
.estado-general.error .icono-estado { background: var(--error-fondo); color: var(--error); }
.estado-general h2 { margin: 0; font-size: 20px; }
.estado-general p { margin: 2px 0 0; color: var(--suave); }
.contadores { margin-left: auto; display: flex; gap: 10px; }
.contador { text-align: center; padding: 6px 14px; border-radius: 10px; background: var(--superficie-2);
  border: 1px solid var(--borde); min-width: 78px; }
.contador b { display: block; font-size: 20px; }
.contador span { font-size: 12px; color: var(--suave); }
section { margin-top: 36px; scroll-margin-top: 60px; }
section > h2 { font-size: 20px; margin: 0 0 4px; }
section > p.bajada { margin: 0 0 16px; color: var(--suave); }
.tarjetas { display: grid; grid-template-columns: repeat(6, 1fr); gap: 14px; }
@media (max-width: 1000px) { .tarjetas { grid-template-columns: repeat(3, 1fr); } }
@media (max-width: 560px) { .tarjetas { grid-template-columns: repeat(2, 1fr); } }
.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 16px;
  box-shadow: var(--sombra); border-top: 4px solid var(--borde); }
.tarjeta.ok { border-top-color: var(--ok); } .tarjeta.aviso { border-top-color: var(--aviso); }
.tarjeta.error { border-top-color: var(--error); }
.tarjeta .etiqueta { font-size: 13px; color: var(--suave); font-weight: 600; }
.tarjeta .valor { font-size: 28px; font-weight: 700; margin: 4px 0 2px; font-variant-numeric: tabular-nums; }
.tarjeta .valor small { font-size: 14px; font-weight: 600; color: var(--suave); margin-left: 3px; }
.tarjeta .valor.vacio { color: var(--suave); font-size: 22px; }
.tarjeta .nota { font-size: 12px; color: var(--suave); overflow-wrap: anywhere; }
.tabla { width: 100%; border-collapse: separate; border-spacing: 0; background: var(--superficie);
  border: 1px solid var(--borde); border-radius: 14px; overflow: hidden; box-shadow: var(--sombra); }
.tabla th, .tabla td { padding: 11px 16px; text-align: left; border-bottom: 1px solid var(--borde); }
.tabla th { background: var(--superficie-2); font-size: 12px; text-transform: uppercase; letter-spacing: .05em;
  color: var(--suave); }
.tabla tr:last-child td { border-bottom: none; }
.tabla td.num { text-align: center; font-variant-numeric: tabular-nums; }
.tabla a { color: var(--texto); text-decoration: none; font-weight: 600; }
.tabla a:hover { color: var(--marca); }
.pastilla { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 999px;
  font-size: 12px; font-weight: 700; white-space: nowrap; }
.pastilla::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.pastilla.ok { background: var(--ok-fondo); color: var(--ok); }
.pastilla.aviso { background: var(--aviso-fondo); color: var(--aviso); }
.pastilla.error { background: var(--error-fondo); color: var(--error); }
.recomendaciones { display: grid; gap: 14px; }
.recomendacion { background: var(--superficie); border: 1px solid var(--borde); border-left: 5px solid var(--aviso);
  border-radius: 12px; padding: 16px 20px; box-shadow: var(--sombra); }
.recomendacion.error { border-left-color: var(--error); }
.recomendacion.ok { border-left-color: var(--ok); }
.recomendacion h3 { margin: 0 0 4px; font-size: 16px; display: flex; gap: 10px; align-items: center; }
.recomendacion p { margin: 0 0 8px; color: var(--suave); }
.recomendacion ol, .guia ul { margin: 0; padding-left: 20px; }
.recomendacion li, .guia li { margin: 4px 0; }
details.prueba { background: var(--superficie); border: 1px solid var(--borde); border-radius: 12px;
  margin-bottom: 10px; box-shadow: var(--sombra); overflow: hidden; scroll-margin-top: 60px; }
details.prueba summary { list-style: none; cursor: pointer; padding: 14px 18px; display: flex; align-items: center;
  gap: 12px; font-weight: 600; }
details.prueba summary::-webkit-details-marker { display: none; }
details.prueba summary::after { content: "›"; margin-left: auto; font-size: 22px; color: var(--suave);
  transition: transform .2s; }
details.prueba[open] summary::after { transform: rotate(90deg); }
details.prueba summary:hover { background: var(--superficie-2); }
.conteo { color: var(--suave); font-size: 13px; font-weight: 500; }
pre.consola { margin: 0; padding: 16px 18px; background: var(--consola); color: var(--consola-texto);
  font: 13px/1.5 "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace; white-space: pre-wrap;
  overflow-wrap: anywhere; }
pre.consola .ok { color: #4ade80; } pre.consola .error { color: #f87171; }
pre.consola .aviso { color: #fbbf24; } pre.consola .titulo { color: #67e8f9; font-weight: 700; }
.acciones { display: flex; gap: 8px; margin-bottom: 12px; }
button { font: inherit; font-size: 13px; font-weight: 600; padding: 7px 14px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--borde); background: var(--superficie); color: var(--texto); }
button:hover { border-color: var(--marca); color: var(--marca); }
.pasos { counter-reset: paso; display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px;
  margin-bottom: 18px; }
.paso { counter-increment: paso; background: var(--superficie); border: 1px solid var(--borde); border-radius: 12px;
  padding: 14px 16px 14px 60px; position: relative; box-shadow: var(--sombra); }
.paso::before { content: counter(paso); position: absolute; left: 16px; top: 14px; width: 30px; height: 30px;
  border-radius: 50%; background: var(--marca-suave); color: var(--marca); display: grid; place-items: center;
  font-weight: 700; }
.paso b { display: block; margin-bottom: 2px; }
.paso span { color: var(--suave); font-size: 14px; }
.guia { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; margin-bottom: 18px; }
.guia article { background: var(--superficie); border: 1px solid var(--borde); border-radius: 12px; padding: 16px 18px;
  box-shadow: var(--sombra); }
.guia h3 { margin: 0 0 8px; font-size: 16px; display: flex; gap: 10px; align-items: center; }
.guia .simbolo { width: 30px; height: 30px; border-radius: 8px; background: var(--marca-suave); color: var(--marca);
  display: grid; place-items: center; }
.guia .simbolo svg { width: 18px; height: 18px; }
.guia li { font-size: 14px; }
h3.subtitulo { font-size: 16px; margin: 22px 0 10px; }
footer { margin-top: 40px; color: var(--suave); font-size: 13px; text-align: center; }
@media (max-width: 640px) {
  .estado-general { flex-wrap: wrap; } .contadores { margin-left: 0; }
  header h1 { font-size: 24px; } .pasos { grid-template-columns: 1fr; }
}
@media print {
  body { background: #fff; } nav.indice, .acciones { display: none; }
  header.portada { padding: 20px 0 70px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .tarjeta, .recomendacion, details.prueba, .paso, .guia article { box-shadow: none; break-inside: avoid; }
  pre.consola { background: #f5f5f5; color: #111; }
}
"""

SCRIPT = """
function todos(abrir) { document.querySelectorAll('details.prueba').forEach(d => d.open = abrir); }
window.addEventListener('beforeprint', () => todos(true));
document.querySelectorAll('a[data-abrir]').forEach(a => a.addEventListener('click', () => {
  const d = document.getElementById(a.dataset.abrir); if (d) d.open = true;
}));
"""

ICONOS = {
    "wifi": '<path d="M5 12.55a11 11 0 0 1 14 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/>'
            '<circle cx="12" cy="20" r="1"/>',
    "router": '<rect x="2" y="13" width="20" height="8" rx="2"/><path d="M6 17h.01M10 17h.01M15 13l3-8M9 13 6 5"/>',
    "seguridad": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "uso": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
}


def _icono(nombre):
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONOS[nombre]}</svg>')


def _pastilla(estado):
    return f'<span class="pastilla {estado}">{NOMBRES_ESTADO[estado]}</span>'


def _numero(valor):
    if valor is None:
        return None
    return f"{valor:.0f}" if isinstance(valor, int) or valor >= 100 else f"{valor:.1f}"


def _lineas_consola(lineas):
    salida = []
    for clase, texto in lineas:
        limpio = html.escape(texto)
        salida.append(f'<span class="{clase}">{limpio}</span>' if clase else limpio)
    return "\n".join(salida)


def armar_html(datos):
    """datos: encabezado, equipo, fecha (datetime), sistema, version, secciones
    (con 'lineas' limpias y 'consola': [(clase, texto)]) y 'cabecera' (líneas previas)."""
    e = html.escape
    secciones = datos["secciones"]
    metricas = extraer_metricas(secciones)
    errores = sum(s["errores"] for s in secciones)
    avisos = sum(s["avisos"] for s in secciones)
    estado = "error" if errores else "aviso" if avisos else "ok"
    titular, bajada, simbolo = {
        "ok": ("Todo en orden", "Las pruebas no detectaron problemas en la conexión.", "✓"),
        "aviso": ("Hay puntos a revisar", "La conexión funciona, pero algunas pruebas marcaron avisos.", "!"),
        "error": ("Se detectaron problemas", "Revise las recomendaciones para solucionarlos.", "✕"),
    }[estado]

    tarjetas = []
    for nombre, valor, unidad, clase, nota in indicadores(metricas):
        numero = _numero(valor)
        cuerpo = (f'<div class="valor">{numero}<small>{unidad}</small></div>' if numero is not None
                  else '<div class="valor vacio">—</div>')
        tarjetas.append(f'<div class="tarjeta {clase}"><div class="etiqueta">{e(nombre)}</div>{cuerpo}'
                        f'<div class="nota">{e(nota)}</div></div>')

    filas = []
    detalles = []
    for i, s in enumerate(secciones):
        ancla = f"prueba-{i}"
        filas.append(f'<tr><td><a href="#{ancla}" data-abrir="{ancla}">{e(s["titulo"])}</a></td>'
                     f'<td>{_pastilla(s["estado"])}</td><td class="num">{s["errores"]}</td>'
                     f'<td class="num">{s["avisos"]}</td></tr>')
        conteo = []
        if s["errores"]:
            conteo.append(f'{s["errores"]} error{"es" if s["errores"] > 1 else ""}')
        if s["avisos"]:
            conteo.append(f'{s["avisos"]} aviso{"s" if s["avisos"] > 1 else ""}')
        abierto = " open" if s["estado"] != "ok" else ""
        detalles.append(
            f'<details class="prueba" id="{ancla}"{abierto}><summary>{_pastilla(s["estado"])}'
            f'{e(s["titulo"])}<span class="conteo">{" · ".join(conteo)}</span></summary>'
            f'<pre class="consola">{_lineas_consola(s["consola"])}</pre></details>')

    lista_recomendaciones = recomendaciones(secciones, metricas)
    if lista_recomendaciones:
        bloques_recomendacion = "".join(
            f'<article class="recomendacion {r["nivel"]}"><h3>{_pastilla(r["nivel"])}{e(r["titulo"])}</h3>'
            f'<p>{e(r["motivo"])}</p><ol>{"".join(f"<li>{e(p)}</li>" for p in r["pasos"])}</ol></article>'
            for r in lista_recomendaciones)
    else:
        bloques_recomendacion = ('<article class="recomendacion ok"><h3>' + _pastilla("ok") +
                                 'Sin acciones necesarias</h3><p>No se detectaron problemas. '
                                 'Repase igualmente la guía de buenas prácticas.</p></article>')

    pasos = "".join(f'<div class="paso"><b>{e(t)}</b><span>{e(d)}</span></div>' for t, d in PASOS_DIAGNOSTICO)
    guia = "".join(
        f'<article><h3><span class="simbolo">{_icono(icono)}</span>{e(nombre)}</h3>'
        f'<ul>{"".join(f"<li>{e(c)}</li>" for c in consejos)}</ul></article>'
        for icono, nombre, consejos in GUIA)
    referencias = "".join(f"<tr><td>{e(a)}</td><td>{e(b)}</td></tr>" for a, b in REFERENCIAS)
    proveedor = ""
    if metricas["proveedor"]:
        proveedor = f'<span>Proveedor: {e(metricas["proveedor"])}</span>'

    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{e(datos["encabezado"])}</title>
<style>{ESTILOS}</style></head>
<body>
<nav class="indice"><div class="contenedor">
  <a href="#resumen">Resumen</a><a href="#recomendaciones">Recomendaciones</a>
  <a href="#pruebas">Pruebas</a><a href="#detalle">Detalle</a><a href="#guia">Buenas prácticas</a>
</div></nav>
<header class="portada"><div class="contenedor">
  <div class="marca">TestRed {e(datos["version"])} · Informe de red</div>
  <h1>Diagnóstico de {e(datos["equipo"])}</h1>
  <div class="datos-equipo"><span>{datos["fecha"]:%d/%m/%Y · %H:%M}</span><span>{e(datos["sistema"])}</span>{proveedor}</div>
</div></header>
<main class="contenedor">
  <div class="estado-general {estado}">
    <div class="icono-estado">{simbolo}</div>
    <div><h2>{titular}</h2><p>{bajada}</p></div>
    <div class="contadores">
      <div class="contador"><b>{len(secciones)}</b><span>pruebas</span></div>
      <div class="contador"><b>{avisos}</b><span>avisos</span></div>
      <div class="contador"><b>{errores}</b><span>errores</span></div>
    </div>
  </div>

  <section id="resumen"><h2>Resumen</h2>
    <p class="bajada">Valores principales medidos. El color indica si están dentro de lo esperado.</p>
    <div class="tarjetas">{"".join(tarjetas)}</div>
  </section>

  <section id="recomendaciones"><h2>Recomendaciones</h2>
    <p class="bajada">Acciones sugeridas según lo que detectaron las pruebas.</p>
    <div class="recomendaciones">{bloques_recomendacion}</div>
  </section>

  <section id="pruebas"><h2>Resultado por prueba</h2>
    <p class="bajada">Haga clic en una prueba para ver su detalle.</p>
    <table class="tabla"><thead><tr><th>Prueba</th><th>Estado</th><th>Errores</th><th>Avisos</th></tr></thead>
    <tbody>{"".join(filas)}</tbody></table>
  </section>

  <section id="detalle"><h2>Detalle de las pruebas</h2>
    <p class="bajada">Salida completa de cada prueba. Las que tienen avisos o errores aparecen abiertas.</p>
    <div class="acciones"><button onclick="todos(true)">Expandir todo</button>
      <button onclick="todos(false)">Contraer todo</button><button onclick="print()">Imprimir / PDF</button></div>
    {"".join(detalles)}
  </section>

  <section id="guia"><h2>Buenas prácticas y solución de problemas</h2>
    <p class="bajada">Recomendaciones generales para aprovechar y cuidar su conexión a internet.</p>
    <h3 class="subtitulo">Si algo falla: diagnóstico paso a paso</h3>
    <div class="pasos">{pasos}</div>
    <h3 class="subtitulo">Consejos de uso</h3>
    <div class="guia">{guia}</div>
    <h3 class="subtitulo">Valores de referencia</h3>
    <table class="tabla"><thead><tr><th>Indicador</th><th>Qué esperar</th></tr></thead>
    <tbody>{referencias}</tbody></table>
  </section>

  <footer>Generado por TestRed {e(datos["version"])} el {datos["fecha"]:%d/%m/%Y a las %H:%M}.
  Los resultados reflejan el estado de la red en ese momento.</footer>
</main>
<script>{SCRIPT}</script>
</body></html>"""
