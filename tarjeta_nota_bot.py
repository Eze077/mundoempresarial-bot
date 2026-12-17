# -*- coding: utf-8 -*-
"""B4 (17/12/2026): lo que la tarjeta de una nota de la COLA tiene en común, en un solo lugar (opción C, decisión de Leo).

La cola sirve para VER y para DECIDIR el destino. Conserva solo lo que mueve la etapa: ✅ Publicar, 🔄 Cambiar destino (con la
fecha), ⏭ Ir a redacción, 🚫 Descartar, ❌ Cancelar y 🖼 Foto de las «sin imagen». El título se corrige también ahí, con UN solo
código compartido con el briefing (`fijar_titulo_nota`, `restaurar_titulo_nota`). Portada, formato, categorías, etiquetas y el
panel de palabras clave ya no se tocan desde la cola: «Esto se corrige desde la tarjeta del briefing o con /editar».

Todo va detrás de la bandera `B4_TARJETA` (en /etc/mundoempresarial-bot.env + reinicio del bot), APAGADA por defecto y estricta:
solo la prende un sí explícito (1, true, on, si, sí, yes), como `notas_harness.activo`. Se lee en el momento de usarla. Apagada,
main.py y esperas_texto.py ejecutan exactamente su código de siempre; el camino de antes se borra en B4.7, después de una semana
prendida.

Este módulo no importa main (en producción main.py corre como __main__) ni toca red: lo que necesita del bot (el broker de notas,
`update_post`, la ruta de la base) se le pasa. Sin claves ni datos personales: el repo del bot es público.
"""
import html
import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta

import notas_harness as _nh

logger = logging.getLogger("tarjeta_nota")

BANDERA = "B4_TARJETA"

AVISO_CONTENIDO = "Esto se corrige desde la tarjeta del briefing o con /editar"
AVISO_RETIRADO = "Ese botón ya no hace nada"

# Botones de la cola que tocaban el CONTENIDO de la nota: con la bandera prendida, un mensaje viejo que todavía los tiene contesta
# AVISO_CONTENIDO y no escribe nada.
RETIRADOS_CONTENIDO = frozenset((
    "h_cola_portada", "h_cola_formato", "h_cola_cats", "h_cola_setcat", "h_cola_tags",
    "h_cola_kw_add", "h_cola_kw_back", "h_cola_kw_up", "h_cola_kw_dn", "h_cola_kw_rm", "h_cola_kw_del",
))
# «Procesar listado / pendientes / todo» y «Cancelar publicador»: se fueron (la cola la procesa el harness solo, cada 2 minutos).
RETIRADOS_SIN_ACCION = frozenset((
    "h_cola_process_list", "h_cola_process_pend", "h_cola_process_all", "h_cola_stop_pub",
))

# Las etapas en que Publicar / Ir a redacción / Descartar tienen sentido. Un botón viejo sobre una nota que ya salió (o que Leo
# frenó: queda en 'rejected') no la mueve.
ETAPAS_DECIDIBLES = ("cola", "redaccion")

DEST_LABELS = {
    "ahora":         "⚡ AHORA",
    "hoy_portada":   "📌 HOY PORTADA",
    "hoy_normal":    "📰 HOY",
    "mejor_horario": "📊 MEJOR HORARIO",
    "finde":         "📅 FINDE",
    "fecha":         "🗓 FECHA ESPECÍFICA",
    "recurrencia_a": "🔁 FECHA ANUAL",
    "recurrencia_b": "📋 GUÍA NORMATIVA",
}

# Un solo mapa de categorías (el de la tarjeta, con tildes; el panel de la cola tenía 14 copias).
CATEGORIAS = {
    94: "Economía", 87: "Política", 96: "Empresas", 97: "Internacional", 100: "Gobierno", 95: "AFIP/ARCA", 90: "Industria",
    91: "Opinión", 89: "Comercio", 88: "Agro", 103: "Informes", 102: "Provincias", 93: "Sindicatos", 92: "Servicios",
    239: "Digital pymes", 1139: "Mundo del vino", 101: "Poder Judicial", 99: "Congreso", 98: "Nacional", 104: "ME TV",
    1048: "Coberturas",
}


def activa() -> bool:
    """¿Está prendida B4_TARJETA? Estricta (solo 1/true/on/si/sí/yes), leída en el momento. Nunca lanza."""
    return _nh.activo(BANDERA)


def aviso_retirado(accion):
    """Lo que contesta un botón retirado de la cola con la bandera prendida, o None si el botón sigue vivo (o la bandera está
    apagada: el camino de siempre)."""
    if not activa():
        return None
    if accion in RETIRADOS_CONTENIDO:
        return AVISO_CONTENIDO
    if accion in RETIRADOS_SIN_ACCION:
        return AVISO_RETIRADO
    return None


# ── la tarjeta de la cola ───────────────────────────────────────────────────────────────────────────────────────────────

def _json(crudo):
    try:
        v = json.loads(crudo) if isinstance(crudo, (str, bytes)) and crudo else (crudo if isinstance(crudo, dict) else {})
    except Exception:
        return {}
    return v if isinstance(v, dict) else {}


def contenido_de(job) -> dict:
    return _json((job or {}).get("content_json"))


def sugerencia_de(job) -> dict:
    return _json((job or {}).get("agent_suggestion"))


def formato_efectivo(cj, hilo) -> str:
    """El formato que de verdad se publica: el elegido; si no, «desplegable» en capa 1 y «continua» en las demás (D1: la cola
    decía «desplegable» siempre)."""
    return (cj or {}).get("formato") or ("desplegable" if hilo == 1 else "continua")


def esc(t) -> str:
    return html.escape(str(t or ""), quote=False)


def _dominio(url) -> str:
    return url.split("//", 1)[-1].split("/")[0].replace("www.", "") if url else ""


def tiene_titulo_cambiado(job) -> bool:
    cj = contenido_de(job)
    orig = cj.get("original_title", "")
    return bool(orig and orig != ((job or {}).get("title") or "Sin título"))


def texto_cola(job) -> str:
    """La tarjeta (HTML) de una nota de la cola. UNA sola, para volver, para el destino nuevo y para «Ver notas en cola». Muestra
    portada, categorías, etiquetas y formato, pero solo como información: ya no se cambian desde acá."""
    job = job or {}
    titulo = job.get("title") or "Sin título"
    hilo = job.get("hilo") or 2
    url = job.get("source_url", "") or ""
    cj, sg = contenido_de(job), sugerencia_de(job)
    dest = sg.get("pub_dest") or job.get("pub_dest") or "sin_asignar"
    razon = sg.get("reasoning", "")
    linea_dest = "\n🤖 <b>%s</b>" % esc(DEST_LABELS.get(dest, dest)) + ("\n<i>%s</i>" % esc(razon) if razon else "")
    tags = cj.get("matched_kw") or []
    cats = cj.get("category_ids") or []
    fmt = formato_efectivo(cj, hilo)
    orig, prop = cj.get("original_title", ""), cj.get("proposed_title", "")
    lineas_titulo = ""
    if orig and orig != titulo:
        lineas_titulo += "\n<s>%s</s>" % esc(orig[:70])
    if prop and prop != titulo:
        lineas_titulo += "\n💡 <i>%s</i>" % esc(prop[:70])
    portada = "\n📌 <b>PORTADA DEL DÍA</b>" if cj.get("portada") else ""
    cats_l = ("\n🗂 <i>%s</i>" % " · ".join(esc(CATEGORIAS.get(c, str(c))) for c in cats[:3])) if cats else ""
    tags_l = ("\n🏷 <i>%s</i>" % " · ".join(esc(t).title() for t in tags[:5])) if tags else ""
    fmt_l = "\n📄 <i>%s</i>" % fmt.title() if fmt != "desplegable" else ""
    fecha = ("\n🗓 <i>%s</i>" % esc(job.get("pub_date"))) if job.get("pub_date") else ""
    inst = ("\n📝 <i>%s</i>" % esc(cj.get("instructions"))) if cj.get("instructions") else ""
    return ("<b>%s</b>%s\n%s  ·  %s%s%s%s%s%s%s%s\n<a href='%s'>📎 fuente</a>"
            % (esc(titulo), lineas_titulo, {1: "CAPA 1", 2: "CAPA 2", 3: "CAPA 3"}.get(hilo, "CAPA %s" % hilo), esc(_dominio(url)),
               linea_dest, portada, cats_l, tags_l, fmt_l, fecha, inst, esc(url).replace("'", "%27")))


def teclado_cola(job, origen="") -> dict:
    """El teclado de la tarjeta de la cola. UNO solo (D9: había cinco copias y tocar un botón lo repintaba distinto).
    origen = «pendientes»: la vuelta es a esa lista; si no, al menú."""
    job = job or {}
    jid = job.get("id")
    filas = [
        [{"text": "✅ Publicar", "callback_data": "h_cola_confirm:%s" % jid},
         {"text": "🔄 Cambiar destino", "callback_data": "h_cola_change:%s" % jid}],
        [{"text": "↩ Restaurar original", "callback_data": "h_cola_restore_title:%s" % jid} if tiene_titulo_cambiado(job)
         else {"text": "✏️ Cambiar título", "callback_data": "h_cola_change_title:%s" % jid}],
        [{"text": "🚫 Descartar", "callback_data": "h_cola_discard:%s" % jid},
         {"text": "⏭ Ir a redacción", "callback_data": "h_cola_skip:%s" % jid}],
    ]
    if job.get("wp_post_id"):
        filas.append([{"text": "📢 Publicar en redes", "callback_data": "h_cola_redes:%s" % jid}])
    if origen == "pendientes":
        filas.append([{"text": "↩ Ver pendientes", "callback_data": "h_cola_ver_pendientes"}])
    else:
        filas.append([{"text": "↩ Menú", "callback_data": "h_cola_main_panel"}])
    return {"inline_keyboard": filas}


def teclado_ver(job, origen="p") -> dict:
    """La tarjeta que SOLO MIRA (el ✏️ de Pendientes y Programadas): ❌ Cancelar y, si espera foto, 🖼 Foto. origen: «p»
    (pendientes) o «g» (programadas), para volver a esa lista."""
    jid = (job or {}).get("id")
    fila = []
    if (job or {}).get("stage") == "sin_imagen":
        fila.append({"text": "🖼 Foto", "callback_data": "h_img_url:%s" % jid})
    fila.append({"text": "❌ Cancelar", "callback_data": "h_cola_cancel_job:%s" % jid})
    vuelta = "h_cola_ver_programadas" if origen == "g" else "h_cola_ver_pendientes"
    return {"inline_keyboard": [fila, [{"text": "↩ Volver", "callback_data": vuelta}]]}


def fila_lista(jid, titulo, etapa, origen, largo=20) -> list:
    """Una fila de las listas Pendientes (origen «p») y Programadas («g»): el botón que MIRA la nota (antes ✏️ abría la tarjeta
    editable), 🖼 Foto si espera foto, y ❌ Cancelar."""
    fila = [{"text": "👁 #%s %s" % (jid, (titulo or "")[:largo]), "callback_data": "h_cola_ver:%s:%s" % (jid, origen)}]
    if etapa == "sin_imagen" and origen == "p":
        fila.append({"text": "🖼 Foto", "callback_data": "h_img_url:%s" % jid})
    fila.append({"text": "❌ Cancelar", "callback_data": "h_cola_cancel_job:%s" % jid})
    return fila


# ── programar: una sola lectura de la fecha ─────────────────────────────────────────────────────────────────────────────

_RE_HORA = re.compile(r"(\d{1,2}):(\d{2})")
_RE_FECHA = re.compile(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s+(\d{1,2}):(\d{2})")


class FechaPasada(ValueError):
    """Una fecha con año explícito que ya pasó: no se programa (saldría ya, con fecha vieja)."""


def parsear_fecha(texto, ahora=None):
    """«mañana 10:00», «30/05 18:30» o «30/05/2027 18:30» → datetime; None si no se entiende. Lanza ValueError si la fecha no
    existe (31/02) y FechaPasada si trae año y ya pasó. Sin año y ya pasada, es la del año que viene (hoy 17/12, «05/01 10:00» =
    5/1 del año próximo). Es la lectura que las dos esperas de programar tenían copiada."""
    txt = (texto or "").strip().lower()
    ahora = ahora or datetime.now()
    if "mañana" in txt or "manana" in txt:
        m = _RE_HORA.search(txt)
        if m:
            return (ahora + timedelta(days=1)).replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    m = _RE_FECHA.search(txt)
    if m:
        d, mo, yr, hh, mm = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4)), int(m.group(5))
        dt = datetime(int(yr) if yr else ahora.year, mo, d, hh, mm)
        if dt < ahora:
            if yr:
                raise FechaPasada(dt.strftime("%d/%m/%Y %H:%M"))
            dt = datetime(ahora.year + 1, mo, d, hh, mm)
        return dt
    return None


def fecha_iso(dt) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:00")


# ── título: un solo código para el briefing y la cola ────────────────────────────────────────────────────────────────────

async def _actualizar_web(wp_post_id, etapa, titulo, update_post, meta_safe, a_hilo) -> bool:
    """Si la nota YA salió, el post vivo de WordPress (sin tocar el slug: la URL queda). Sin [:60]: el ≤60 es un dogma falso y
    cortaba el <title> a mitad de palabra justo en el camino por el que Leo ARREGLA un título malo."""
    if not (wp_post_id and etapa == "done"):
        return False
    try:
        return bool(await a_hilo(update_post, int(wp_post_id), {"title": titulo, "meta": {"rank_math_title": meta_safe(titulo)}}))
    except Exception as e:
        logger.warning("update_post título del post %s: %s", wp_post_id, e)
        return False


async def fijar_titulo_nota(job_id, nuevo, *, nh, hdb, update_post, meta_safe, a_hilo) -> dict:
    """Fija y bloquea el título que escribió Leo (el redactor lo usa tal cual), guarda el original la primera vez y, si la nota
    ya salió, actualiza el post vivo. Con la guarda de frenado del broker (NOTAS_HARNESS_2); sin ella, el SQL de siempre.
    Devuelve {'estado': 'ok'|'no_se_movio', 'r': resultado del broker (None sin la API), 'web': bool}."""
    r = nh.cambiar(job_id, decidir=nh.fijar_titulo(nuevo))
    if nh.no_cambio(r):
        return {"estado": "no_se_movio", "r": r, "web": False}
    wp, etapa = None, ""
    if r is not None:
        wp, etapa = r["wp_post_id"], r["stage"] or ""
    else:
        with sqlite3.connect(hdb) as c:
            fila = c.execute("SELECT title, content_json, wp_post_id, stage FROM jobs WHERE id=?", (job_id,)).fetchone()
            if fila:
                cj = _json(fila[1])
                if "original_title" not in cj:      # guardar solo la primera vez
                    cj["original_title"] = fila[0] or ""
                cj["title"], cj["title_locked"] = nuevo, True
                wp, etapa = fila[2], fila[3] or ""
                c.execute("UPDATE jobs SET title=?, content_json=?, updated_at=datetime('now') WHERE id=?",
                          (nuevo, json.dumps(cj), job_id))
    web = await _actualizar_web(wp, etapa, nuevo, update_post, meta_safe, a_hilo)
    return {"estado": "ok", "r": r, "web": web}


async def restaurar_titulo_nota(job_id, *, nh, hdb, update_post, meta_safe, a_hilo) -> dict:
    """«↩ Restaurar original»: la columna vuelve al título guardado y se borra el guardado; si la nota ya salió, el post vivo
    también. Devuelve {'estado': 'ok'|'sin_original'|'no_existe'|'no_se_movio', 'r', 'web', 'titulo'}."""
    r = nh.cambiar(job_id, decidir=nh.restaurar_titulo())
    wp, etapa, titulo = None, "", ""
    if r is not None:
        if r["estado"] == "sin_original":
            return {"estado": "sin_original", "r": r, "web": False, "titulo": ""}
        if r["estado"] != "ok":
            return {"estado": "no_se_movio", "r": r, "web": False, "titulo": ""}
        wp, etapa, titulo = r["wp_post_id"], r["stage"] or "", r["title"] or ""
    else:
        with sqlite3.connect(hdb) as c:
            fila = c.execute("SELECT content_json, wp_post_id, stage FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not fila:
                return {"estado": "no_existe", "r": None, "web": False, "titulo": ""}
            cj = _json(fila[0])
            titulo = cj.pop("original_title", "")
            if not titulo:
                return {"estado": "sin_original", "r": None, "web": False, "titulo": ""}
            wp, etapa = fila[1], fila[2] or ""
            c.execute("UPDATE jobs SET title=?, content_json=?, updated_at=datetime('now') WHERE id=?",
                      (titulo, json.dumps(cj), job_id))
    web = await _actualizar_web(wp, etapa, titulo, update_post, meta_safe, a_hilo)
    return {"estado": "ok", "r": r, "web": web, "titulo": titulo}
