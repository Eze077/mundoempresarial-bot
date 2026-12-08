# -*- coding: utf-8 -*-
"""entradas_v2.py — lo que Leo manda suelto y antes se perdía (bot v2, plan v2.0 fase 4, Anexo O). v1.0 · 30/11/2026

Bandera ENTRADAS_V2 (en /etc/mundoempresarial-bot.env + reinicio del bot; sin variable = apagada). Apagada, ningún filtro de acá
se cumple y cada mensaje sigue exactamente adonde iba. Prendida, cada entrada usa lo que el código ya sabe hacer:

  · nota de voz suelta (sin reply, no reenviada) → se transcribe con el mismo `_whisper_from_file` y va al Jefe como un mensaje
    suyo (jefe_directivas_bot: el mismo camino que «Jefe, …», con su espera, su respuesta tardía y sus links derivados). Antes, una
    voz que no empezaba con «Jefe» se transcribía y se tiraba.
  · captura de pantalla / imagen suelta → OCR con tesseract (la misma herramienta que ya lee los PDF escaneados de /notamanual,
    instalada en el VPS el 19/11). El Jefe no tiene un camino para INTERPRETAR imágenes (su `foto` es para ponerla en una nota):
    se le muestra a Leo lo que se leyó y decide con un clic: «🧠 Al Jefe» (el texto leído + su epígrafe) o «📌 Guardar».
  · mensaje reenviado con links → sus links y su texto entran como «link + texto como instrucción» (abajo). Sin links, se ofrece.
  · link + texto (≥ 4 palabras además del link) → harness redactor.cargar_link(url, instrucciones): el mismo camino que el link
    que el Jefe carga (duplicados, LINK_LEO_DIRECTO, tomar_directo o la tarjeta), con el pedido de Leo como instrucción del
    redactor. Antes el texto se ignoraba. Con «hilo 3», «opinión»… sigue el camino de siempre (cargar_link no toma la capa).
  · varios links externos en un mensaje → UNA nota con varias fuentes: harness redactor.encargar_nota (la primera es la
    principal; las demás van a multi_source_urls, hasta 4, que el redactor ya consolida). Antes se tomaba solo el primero. Con
    LINK_LEO_DIRECTO=0 sigue el camino de siempre (encargar_nota aprueba directo y no mira esa bandera).
    Los de X, YouTube e Instagram no entran como fuente: van uno por uno por su camino del link pegado (como los deriva el Jefe).
  · PDF suelto → /notamanual: ya existía (19/11, main._nm_doc_sin_pedido ofrece «📝 Usarlo como nota manual»); acá no se toca.
  · «guardar para después»: lo que el bot no supo encaminar (texto sin link, imagen sin texto, archivo que no es PDF/.txt, audio o
    video sueltos, la voz con el Jefe apagado) recibe «📌 Guardar» (y «🧠 Al Jefe» si hay texto). /guardados los lista con
    👁 (el bot vuelve a mostrar el mensaje original), 🧠 y ✅ (sacarlo de la lista). Nunca un mensaje de Leo sin respuesta.

Revisión 1 (30/11/2026):
  · un link NUESTRO en el mensaje → el camino de siempre (es esa nota: nunca se carga ni se aprueba una nota NUEVA);
  · link + texto que el camino de siempre haría capa 3 (main.es_entrevista_opinion sobre main.scrape) → el camino de siempre;
  · varios links: fuera los que no son notas (WhatsApp, Telegram, Drive, mapas, perfiles de redes…), sin utm y sin repetidos; si
    alguno ya entró o ya está publicado (o no se puede mirar), el camino de siempre, que lo chequea;
  · un REENVÍO con varios links no se arma solo: «📰 Una nota con los N» (gv2_n) o «📌 Guardar»;
  · lo que escribió una PERSONA en un reenvío no viaja como instrucción del redactor (de un canal o grupo, sí);
  · «🧠 Al Jefe» con la reunión de agenda abierta va a la deliberación de la agenda, como /jefe.

Guardados: tabla `guardados` en guardados_bot.db, al lado del bot (fuera de git, como uso_bot.db). Se guarda el id del mensaje de
Leo (para volver a mostrarlo) y un texto corto para la lista; nada sale del VPS.

Lo que no cambia: un reply (a cualquier mensaje), un texto que empieza con «Jefe», un comando, un epígrafe que empieza con «/», la
reunión de agenda abierta (agenda_reunion_bot captura antes), un flujo del bot esperando respuesta (`awaiting_*`, un evento…) y
el bot en pausa (/STOP o la pausa general): todo eso sigue su camino de siempre.

Sin claves ni datos personales: el repo del bot es público. Del origen de un reenvío solo se usa el nombre de un canal o grupo;
de una persona, «un contacto».
"""
import asyncio
import html
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
from contextlib import closing
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from telegram.ext import CommandHandler, MessageHandler, filters

import agenda_reunion_bot as _AB
import comandos_menu
import jefe_directivas_bot as _JB

logger = logging.getLogger("entradas_v2")

HARNESS_DIR = os.environ.get("HARNESS_DIR", "/opt/me-harness")
PLAZO_LINK_S = 150             # cargar_link / encargar_nota leen la fuente y toman el link directo (tomar_directo + la cola)
PLAZO_OCR_S = 90
_URL = re.compile(r'https?://[^\s<>"\']+', re.I)
_PROPIO = re.compile(r"^https?://(?:[\w-]+\.)*mundoempresarial\.ar(?:[/:?#]|$)", re.I)
_SOCIAL = ("tweet", "youtube", "instagram")
# Links que no son una nota (revisión 1, 30/11): un chat, un archivo, un mapa, un perfil. No son fuente de nada. Los posteos de X e
# Instagram ya salieron antes como «social» (detect_url_kind); lo que queda de esos dominios es un perfil.
_NO_NOTA = re.compile(r"^https?://(?:www\.)?(?:wa\.me|(?:api|chat|web)\.whatsapp\.com|t\.me|telegram\.me|drive\.google\.com|"
                      r"docs\.google\.com|forms\.gle|calendar\.google\.com|meet\.google\.com|maps\.app\.goo\.gl|goo\.gl/maps|"
                      r"maps\.google\.[a-z.]+|google\.[a-z.]+/maps|(?:[\w-]+\.)?zoom\.us|(?:[\w-]+\.)?facebook\.com|fb\.com|"
                      r"(?:[\w-]+\.)?linkedin\.com|(?:[\w-]+\.)?tiktok\.com|x\.com|twitter\.com|(?:[\w-]+\.)?instagram\.com)(?:[/:?#]|$)",
                      re.I)
_RASTREO = ("fbclid", "gclid", "igshid", "mc_cid", "mc_eid", "ref_src")
_CONTEXTO_AUDIO = "nota de voz del director de un diario de negocios para pymes argentinas: temas, empresas, políticos, pedidos"
_ICONO = {"texto": "💬", "audio": "🎙️", "foto": "📷", "reenviado": "↪️", "reenviado_p": "↪️", "archivo": "📎", "video": "🎬"}
_DEP = {}                      # los handlers de main.py que pasa `registrar` (así este módulo no importa main)
_TAREAS = set()                # avisos tardíos (si no, el recolector puede matarlos)


def activo() -> bool:
    return comandos_menu.bandera("ENTRADAS_V2")


def registrado() -> bool:
    return bool(_DEP)


def _pausado() -> bool:
    try:
        return bool(_DEP.get("pausado") and _DEP["pausado"]())
    except Exception:
        return False


def _otro_flujo(context, tipo="texto", texto=None) -> bool:
    """`tipo="foto"` para una foto: con B1_ESPERAS, la espera de solo foto la frena a ella y a nada más (esperas_bot.py).
    B1.4 (B1_DIRIGIDO): "audio" para voz, audio o video y `texto` para ver si es un link de noticia: lo dirigido sigue acá."""
    return _AB.en_otro_flujo(getattr(context, "user_data", None), tipo, texto)


def _jefe_activo() -> bool:
    try:
        return _JB.modo() != "0"
    except Exception:
        return False


def _corto(s, n) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _e(s) -> str:
    return html.escape(str(s or ""), quote=False)


# ── acceso al harness (inyectable en las pruebas) ─────────────────────────────────────────────────────────────────────
class HarnessViejo(Exception):
    """El harness desplegado no trae redactor.cargar_link / encargar_nota (27/11): se sigue por el camino de siempre."""


class _Harness:
    def __init__(self):
        if HARNESS_DIR not in sys.path:
            sys.path.insert(0, HARNESS_DIR)
        from agents import curador, redactor
        self.redactor, self.curador = redactor, curador

    def _fn(self, nombre):
        fn = getattr(self.redactor, nombre, None)
        if fn is None:
            raise HarnessViejo(nombre)
        return fn

    def cargar(self, url, instrucciones, forzar=False, reactivar=False):
        return self._fn("cargar_link")(url, instrucciones, forzar, reactivar) or {}

    def encargar(self, tema, fuentes, instrucciones):
        return self._fn("encargar_nota")(tema, fuentes, instrucciones) or {}

    def aviso(self, res):
        return self.curador.aviso_directo(res)

    def duplicados(self, urls) -> bool:
        """¿Alguna de las fuentes ya entró (en cualquier etapa) o ya está publicada con el mismo slug? encargar_nota no lo mira;
        es el mismo chequeo que hace cargar_link (redactor._jobs_por_fuente, _estado_fuente y _slug_en_wp). HarnessViejo si este
        harness no trae esas funciones (no se pudo chequear)."""
        jf, ef, sw = (getattr(self.redactor, n, None) for n in ("_jobs_por_fuente", "_estado_fuente", "_slug_en_wp"))
        if not (jf and ef and sw):
            raise HarnessViejo("chequeo de duplicados")
        for u in urls:
            est, _j = ef(jf(u))
            if est or sw(u):
                return True
        return False


_H = None


def harness():
    global _H
    if _H is None:
        _H = _Harness()
    return _H


def set_harness(h):
    """Para las pruebas."""
    global _H
    _H = h


# ── guardados ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ruta_db() -> str:
    return os.environ.get("GUARDADOS_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "guardados_bot.db")


def _con():
    c = sqlite3.connect(_ruta_db(), timeout=5)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS guardados (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, tipo TEXT, texto TEXT, "
              "chat_id INTEGER, msg_id INTEGER, estado TEXT)")
    return c


def nueva_fila(tipo, texto, chat_id, msg_id) -> int:
    """Lo que el bot no supo encaminar queda «ofrecido»; pasa a «guardado» con 📌. Las ofrecidas de hace más de 7 días se borran."""
    with closing(_con()) as c, c:
        c.execute("DELETE FROM guardados WHERE estado='ofrecido' AND ts < datetime('now', '-3 hours', '-7 days')")
        cur = c.execute("INSERT INTO guardados (ts, tipo, texto, chat_id, msg_id, estado) VALUES "
                        "(datetime('now', '-3 hours'), ?, ?, ?, ?, 'ofrecido')", (tipo, (texto or "")[:6000], chat_id, msg_id))
        return cur.lastrowid


def fila(gid):
    with closing(_con()) as c:
        r = c.execute("SELECT * FROM guardados WHERE id=?", (gid,)).fetchone()
        return dict(r) if r else None


def marcar(gid, estado) -> None:
    with closing(_con()) as c, c:
        c.execute("UPDATE guardados SET estado=? WHERE id=?", (estado, gid))


def listar(limite=15) -> list:
    with closing(_con()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM guardados WHERE estado='guardado' ORDER BY id DESC LIMIT ?", (limite,))]


async def ofrecer(message, tipo, texto, aviso, jefe=True, antes=()):
    """El bot no supo qué hacer con un mensaje de Leo: se lo dice y le ofrece guardarlo (y pasárselo al Jefe si hay texto y el
    Jefe está prendido). `aviso` va en HTML. `antes`: [(texto, prefijo)] de botones que van primero (p. ej. «📰 Una nota con
    todas», gv2_n). Devuelve el id o None. Nunca lanza."""
    try:
        gid = await asyncio.to_thread(nueva_fila, tipo, texto, getattr(message, "chat_id", None), getattr(message, "message_id", None))
    except Exception as e:
        logger.warning("guardados: no pude anotar: %s", e)
        try:
            await message.reply_text(aviso + "\n⚠️ Tampoco pude anotarlo para después (%s)." % type(e).__name__, parse_mode="HTML")
        except Exception:
            pass
        return None
    fila_kb = [{"text": t, "callback_data": "%s:%d" % (p, gid)} for t, p in antes]
    fila_kb.append({"text": "📌 Guardar", "callback_data": "gv2_g:%d" % gid})
    if jefe and (texto or "").strip() and _jefe_activo():
        fila_kb.append({"text": "🧠 Al Jefe", "callback_data": "gv2_j:%d" % gid})
    try:
        await message.reply_text(aviso, parse_mode="HTML", reply_markup={"inline_keyboard": [fila_kb]}, disable_web_page_preview=True)
    except Exception as e:
        logger.warning("guardados: no pude ofrecer: %s", e)
    return gid


def texto_lista(filas) -> str:
    if not filas:
        return "📌 No hay nada guardado para después."
    out = ["📌 <b>Guardados para después</b> (%d%s)" % (len(filas), ", los últimos" if len(filas) >= 15 else ""), ""]
    for f in filas:
        ts = str(f.get("ts") or "")
        cuando = "%s/%s %s" % (ts[8:10], ts[5:7], ts[11:16]) if len(ts) >= 16 else "?"
        out.append("#%d · %s · %s %s" % (f["id"], cuando, _ICONO.get(f.get("tipo"), "•"),
                                          _e(_corto(f.get("texto"), 140)) if f.get("texto") else "<i>(sin texto)</i>"))
    out += ["", "👁 lo vuelvo a mostrar · 🧠 se lo paso al Jefe · ✅ lo saco de la lista"]
    return "\n".join(out)


def teclado_lista(filas):
    kb = []
    for f in filas:
        fila_kb = [{"text": "👁 #%d" % f["id"], "callback_data": "gv2_v:%d" % f["id"]}]
        if (f.get("texto") or "").strip():
            fila_kb.append({"text": "🧠 #%d" % f["id"], "callback_data": "gv2_j:%d" % f["id"]})
        fila_kb.append({"text": "✅ #%d" % f["id"], "callback_data": "gv2_x:%d" % f["id"]})
        kb.append(fila_kb)
    return {"inline_keyboard": kb} if kb else None


async def cmd_guardados(update, context):
    """/guardados: lo guardado con 📌. Con la bandera apagada no contesta (el comando no existe todavía para Leo)."""
    if not activo():
        return
    try:
        filas = await asyncio.to_thread(listar)
    except Exception as e:
        await update.message.reply_text("⚠️ No pude leer los guardados (%s)." % type(e).__name__)
        return
    await update.message.reply_text(texto_lista(filas), parse_mode="HTML", reply_markup=teclado_lista(filas),
                                    disable_web_page_preview=True)


async def _al_jefe(message, update, context, texto, tipo) -> bool:
    """El texto al Jefe por el camino de siempre (jefe_directivas_bot): respuesta, espera con tope y links derivados."""
    if _JB.reunion_abierta():                 # como /jefe: con la reunión de agenda abierta, va a la deliberación de la agenda
        if await _AB._deliberar_y_responder(types.SimpleNamespace(message=message), texto, "audio" if tipo == "audio" else "texto"):
            return True
    derivar = lambda urls: _JB.derivar_links(message, update, context, urls, _DEP.get("link"))   # noqa: E731
    canal = "jefe" if _JB.empieza_con_jefe(texto) else ("voz_suelta" if tipo == "audio" else "guardado")
    return await _JB._procesar_y_responder(message, texto, tipo, canal, derivar=derivar)


async def _contestar(q, texto=None, alerta=False):
    try:
        await q.answer(texto, show_alert=alerta)
    except Exception as e:
        logger.debug("guardados: answer: %s", e)


async def _sumar_al_mensaje(q, linea, teclado=None):
    msg = q.message
    base = (getattr(msg, "text_html", None) or "") if getattr(msg, "text", None) else ""
    try:
        await q.edit_message_text(((base + "\n\n") if base else "") + linea, parse_mode="HTML", reply_markup=teclado,
                                  disable_web_page_preview=True)
    except Exception as e:
        logger.debug("guardados: no pude editar: %s", e)


async def boton(update, context):
    """gv2_g (📌 Guardar) · gv2_j (🧠 Al Jefe) · gv2_v (👁 volver a mostrar) · gv2_x (✅ sacar de la lista)."""
    q = update.callback_query
    accion, _, sid = (q.data or "").partition(":")
    try:
        f = await asyncio.to_thread(fila, int(sid))
    except Exception as e:
        logger.warning("guardados %s: %s", q.data, e)
        await _contestar(q, "No pude leer los guardados: probá de nuevo.", True)
        return
    if not f:
        await _contestar(q, "Ese ya no lo tengo.", True)
        return
    gid = f["id"]
    if accion == "gv2_g":
        if f["estado"] == "ofrecido":
            await asyncio.to_thread(marcar, gid, "guardado")
        await _contestar(q, "📌 Guardado")
        await _sumar_al_mensaje(q, "📌 <b>Guardado para después</b> (#%d). Está en /guardados." % gid)
    elif accion == "gv2_j":
        texto = (f.get("texto") or "").strip()
        if _pausado():
            await _contestar(q, "⏸ En pausa: no le paso nada al Jefe. Queda para cuando se levante.", True)
            return
        if not texto:
            await _contestar(q, "No tiene texto para pasarle al Jefe.", True)
            return
        if not _jefe_activo():
            await _contestar(q, "El Jefe está apagado (JEFE_DIRECTIVAS=0). Queda guardado.", True)
            await asyncio.to_thread(marcar, gid, "guardado")
            return
        if f["estado"] == "jefe":
            await _contestar(q, "Ya se lo pasé al Jefe.")
            return
        await asyncio.to_thread(marcar, gid, "jefe")
        await _contestar(q, "🧠 Se lo paso al Jefe")
        if f["estado"] == "ofrecido":            # desde el aviso (no desde la lista de /guardados): se saca el teclado
            await _sumar_al_mensaje(q, "🧠 Se lo pasé al Jefe (#%d)." % gid)
        try:
            ok = await _al_jefe(q.message, update, context, texto, "audio" if f.get("tipo") == "audio" else "texto")
        except Exception as e:
            logger.exception("guardados → Jefe: %s", e)
            ok = False
        if not ok:
            await asyncio.to_thread(marcar, gid, "guardado")
            await q.message.reply_text("⚠️ El Jefe no lo tomó. Queda guardado (#%d)." % gid)
    elif accion == "gv2_n":
        await _boton_una_nota(q, f)
    elif accion == "gv2_v":
        await _contestar(q)
        try:
            await context.bot.copy_message(chat_id=q.message.chat_id, from_chat_id=f["chat_id"], message_id=f["msg_id"])
        except Exception as e:
            logger.info("guardados: no pude volver a mostrar #%d: %s", gid, e)
            await q.message.reply_text("El mensaje original ya no está en el chat. Lo que guardé: %s" % (f.get("texto") or "(sin texto)")[:3500])
    elif accion == "gv2_x":
        await asyncio.to_thread(marcar, gid, "hecho")
        await _contestar(q, "✅ Fuera de la lista")
        filas = await asyncio.to_thread(listar)
        try:
            await q.edit_message_text(texto_lista(filas), parse_mode="HTML", reply_markup=teclado_lista(filas),
                                      disable_web_page_preview=True)
        except Exception as e:
            logger.debug("guardados: no pude redibujar: %s", e)
    else:
        await _contestar(q, "Botón desconocido.", True)


async def _boton_una_nota(q, f):
    """gv2_n «📰 Una nota con todas»: el reenvío con varios links que Leo eligió hacer UNA nota (revisión 1: nada directo sin su
    clic). Con el texto de una persona, el texto no viaja como instrucción."""
    gid = f["id"]
    if f["estado"] not in ("ofrecido", "guardado"):
        await _contestar(q, "Ya lo resolví antes.")
        return
    if _pausado():
        await _contestar(q, "⏸ En pausa: no encargo nada. Queda para cuando se levante.", True)
        return
    origen, adentro = _partir_reenvio(f.get("texto") or "")
    c = _clasificar(adentro)
    art = c["art"]
    if len(art) < 2 or c["propios"]:
        await _contestar(q, "No encuentro varios links para una nota nueva.", True)
        return
    await _contestar(q, "📰 Armo la nota")
    await asyncio.to_thread(marcar, gid, "nota")
    await _sumar_al_mensaje(q, "📰 Armo una nota con los %d links (#%d)." % (len(art), gid))
    dup = "" if not _link_directo_activo() else await _hay_duplicado(art)
    if not _link_directo_activo() or dup:
        await asyncio.to_thread(marcar, gid, "guardado")
        await q.message.reply_text("⚠️ No la armé: %s. Queda guardado (#%d)." % (
            "el link directo está apagado (LINK_LEO_DIRECTO=0)" if not _link_directo_activo() else _MOTIVO_DUP[dup], gid))
        return
    persona = f.get("tipo") == "reenviado_p"
    resto = "" if persona else c["resto"]          # lo que escribió una persona no viaja: ni instrucción, ni tema, ni título
    instr = "" if persona or not c["hay_texto"] else (
        "Leo eligió hacer UNA nota con los links de un mensaje reenviado%s: «%s». Tomalo como contexto; los datos salen SOLO "
        "de las fuentes." % (origen, _corto(resto, 1500)))
    await _una_nota_varias_fuentes(q.message, art[:5], instr, resto, f.get("texto") or "")


_RE_REENVIO = re.compile(r"^Te reenvío un mensaje( de .*?): «(.*)»$", re.S)


def _partir_reenvio(texto):
    """(« de «canal»» o « de un contacto», el texto de adentro) de lo que se guardó como «Te reenvío un mensaje …: «…»». Si no
    tiene esa forma, ("", texto)."""
    m = _RE_REENVIO.match(texto or "")
    return (m.group(1), m.group(2)) if m else ("", texto or "")


# ── links: «link + texto como instrucción» y «varios links → UNA nota» ───────────────────────────────────────────────
def _urls(texto) -> list:
    out = []
    for u in _URL.findall(texto or ""):
        u = u.rstrip(".,;:!?)]}»\"'")
        if u not in out:
            out.append(u)
    return out


def _sin_rastreo(u) -> str:
    """El link sin utm_*, fbclid y compañía, ni el #fragmento (el mismo link con otro utm es la misma fuente)."""
    try:
        p = urlsplit(u)
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in _RASTREO]
        return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))
    except Exception:
        return u


def _clave(u) -> str:
    p = urlsplit(_sin_rastreo(u))
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    return host + (p.path.rstrip("/") or "/") + ("?" + p.query if p.query else "")


def _clasificar(texto) -> dict:
    """Los links del mensaje: propios (de ME), social (X, YouTube, Instagram: su camino), art (posibles fuentes: sin los que no son
    notas, sin rastreo y sin repetidos) y el texto que queda."""
    kind = _DEP.get("url_kind") or (lambda u: "article")
    propios, social, art, vistos = [], [], [], set()
    for u in _urls(texto):
        if _PROPIO.match(u):
            propios.append(u)
            continue
        k = _clave(u)
        if k in vistos:
            continue
        vistos.add(k)
        if kind(u) in _SOCIAL:
            social.append(u)
        elif not _NO_NOTA.match(u):
            art.append(_sin_rastreo(u))
    resto = re.sub(r"\s+", " ", _URL.sub(" ", texto or "")).strip()
    return {"propios": propios, "social": social, "art": art, "resto": resto, "hay_texto": len(re.findall(r"\w+", resto)) >= 4}


def _origen(m):
    """De dónde viene un reenvío, sin datos de personas: (« de «canal o grupo»», False) o (« de un contacto», True). ("", False)
    si no es un reenvío. Lo que escribió una persona no viaja como instrucción del redactor (revisión 1)."""
    o = getattr(m, "forward_origin", None)
    if o is None:
        return "", False
    chat = getattr(o, "chat", None) or getattr(o, "sender_chat", None)
    titulo = getattr(chat, "title", None)
    return (" de «%s»" % _corto(titulo, 80), False) if titulo else (" de un contacto", True)


_MOTIVO_DUP = {"ya": "alguno de esos links ya entró o ya está publicado",
               "no_pude": "no pude chequear si esos links ya entraron o están publicados"}


async def _hay_duplicado(urls) -> str:
    """'' si ninguna fuente entró ni está publicada; 'ya' si alguna sí; 'no_pude' si no se pudo chequear (falla, tarda, harness sin
    el chequeo). Con 'ya' o 'no_pude' el llamador no arma nada directo (el camino de siempre sí chequea)."""
    try:
        return "ya" if await asyncio.wait_for(asyncio.to_thread(harness().duplicados, list(urls)), 60) else ""
    except Exception as e:
        logger.info("chequeo de duplicados: %s", e)
        return "no_pude"


async def _es_capa3(url) -> bool:
    """¿El camino de siempre le daría capa 3 (entrevista u opinión, main.es_entrevista_opinion sobre lo que lee main.scrape)?
    cargar_link encola con capa 2 fija. Si no se puede leer, False: cargar_link tampoco va a poder y cae al camino de siempre."""
    leer, opinion = _DEP.get("scrape"), _DEP.get("opinion")
    if not (leer and opinion):
        return False
    try:
        sc = await asyncio.wait_for(asyncio.to_thread(leer, url), 45) or {}
        return bool(opinion(url, sc.get("title") or "", sc.get("text") or ""))
    except Exception as e:
        logger.info("capa del link %s: %s", url[:80], e)
        return False


def _link_directo_activo() -> bool:
    try:
        import link_directo_bot
        return link_directo_bot.activo()
    except Exception:
        return True


def _con_texto(update, texto):
    import menu_v2
    return menu_v2.con_texto(update, texto)


async def _harness_en_hilo(message, fn, *a):
    """Corre fn en un hilo con tope. Si pasa el tope, el hilo sigue y su resultado se le avisa a Leo cuando llega (tarde)."""
    fut = asyncio.ensure_future(asyncio.to_thread(fn, *a))
    try:
        return await asyncio.wait_for(asyncio.shield(fut), PLAZO_LINK_S)
    except asyncio.TimeoutError:
        async def tarde():
            try:
                r = await fut or {}
                if not await _avisar_resultado(message, r, ""):
                    await message.reply_text("⚠️ Terminó tarde y no quedó cargada (%s). Si la querés, mandame el link de nuevo."
                                             % (r.get("estado") or r.get("error") or "sin detalle"))
            except Exception as e:
                logger.warning("entradas: resultado tardío: %s", e)
        t = asyncio.ensure_future(tarde())
        _TAREAS.add(t)
        t.add_done_callback(_TAREAS.discard)
        raise


async def _avisar_resultado(message, r, extra) -> bool:
    """El aviso de un link tomado (el mismo de siempre, con «⛔ Frenar») o la tarjeta. False si no se cargó nada."""
    est = r.get("estado") or ("directo" if r.get("ok") and r.get("modo") in ("directo", "en_camino") else None)
    if est == "directo":
        try:
            texto, kb = harness().aviso({"modo": r.get("modo") or "directo", "job_id": r.get("job_id"), "titulo": r.get("titulo"),
                                         "destino": r.get("destino")})
        except Exception as e:
            logger.warning("entradas: aviso: %s", e)
            texto, kb = "✅ <b>La tomé:</b> «%s» · #%s" % (_e(r.get("titulo")), r.get("job_id")), None
        await message.reply_text(texto + extra, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
        return True
    if est == "tarjeta":
        await message.reply_text("📰 La cargué: «%s» · #%s. Te llega la tarjeta para decidir.%s" % (_e(r.get("titulo")), r.get("job_id"), extra),
                                 parse_mode="HTML", disable_web_page_preview=True)
        return True
    return False


async def _link_con_instruccion(update, context, url, instr) -> bool:
    """Un link externo + el pedido de Leo → redactor.cargar_link(url, instrucciones). False = el llamador sigue por el camino de
    siempre (harness viejo, o el link no se pudo leer: ese camino pide el título)."""
    m = update.message
    status = await m.reply_text("⏳ Leyendo el link (tu texto va como instrucción para el redactor)…")
    h = harness()
    reactivar = False
    try:
        r = await _harness_en_hilo(m, h.cargar, url, instr)
        if r.get("estado") == "reactivable":                # ya entró y la rechazaron sin publicarla: como el link pegado, de nuevo
            reactivar = True
            r = await _harness_en_hilo(m, h.cargar, url, instr, False, True)
        if r.get("estado") == "parecida":                   # el link pegado también la toma igual, con este mismo aviso
            await m.reply_text("⚠️ Posible duplicado: se parece a «%s», que ya salió o está en camino. La tomé igual — si es la "
                               "misma noticia, tocá ⛔ Frenar en el aviso que sigue." % _corto(r.get("titulo"), 90))
            r = await _harness_en_hilo(m, h.cargar, url, instr, True, reactivar)
    except HarnessViejo:
        await _borrar(status)
        return False
    except asyncio.TimeoutError:
        await status.edit_text("⏱ Está tardando más de %d s. Sigue trabajando: te aviso acá cuando quede cargada." % PLAZO_LINK_S)
        return True
    except Exception as e:
        logger.warning("link + instrucción %s: %s", url[:80], e)
        await _borrar(status)
        await m.reply_text("⚠️ No pude cargarlo con tu pedido (%s): va por el camino de siempre y tu texto no viaja." % type(e).__name__)
        return False
    await _borrar(status)
    if await _avisar_resultado(m, r, "\n📝 Con tu texto como instrucción para el redactor."):
        return True
    est, j = r.get("estado"), r.get("job") or {}
    if est == "ya":
        await m.reply_text("ℹ️ Ese link ya entró: «%s» · #%s (%s). No cargué nada." % (_corto(j.get("title"), 90), j.get("id"), j.get("stage")),
                           disable_web_page_preview=True)
        return True
    if est == "ya_wp":
        p = r.get("post") or {}
        await m.reply_text("⚠️ Esta nota ya está publicada: %s" % (p.get("link") or url), disable_web_page_preview=True)
        return True
    await m.reply_text("⚠️ No pude leer ese link con tu pedido: va por el camino de siempre y tu texto no viaja con la nota.")
    return False


async def _una_nota_varias_fuentes(m, urls, instr, resto, original) -> bool:
    """Varios links externos → UNA nota (redactor.encargar_nota: el primero es la fuente principal, los otros multi_source_urls).
    `m`: el mensaje al que se contesta; `original`: el texto de Leo (para ofrecer guardarlo si no se pudo)."""
    status = await m.reply_text("⏳ Armo UNA nota con %d fuentes (la primera es la principal)…" % len(urls))
    tema = _corto(resto, 120) or "nota de Leo con %d fuentes" % len(urls)
    try:
        r = await _harness_en_hilo(m, harness().encargar, tema, urls, instr)
    except HarnessViejo:
        await _borrar(status)
        return False
    except asyncio.TimeoutError:
        await status.edit_text("⏱ Está tardando más de %d s. Sigue trabajando: te aviso acá cuando quede cargada." % PLAZO_LINK_S)
        return True
    except Exception as e:
        logger.warning("varios links: %s", e)
        r = {"ok": False, "error": type(e).__name__}
    await _borrar(status)
    extra = "\n🔗 %d fuentes en una sola nota%s." % (len(urls), " · 📝 con tu texto como instrucción" if instr else "")
    if r.get("ok") and await _avisar_resultado(m, dict(r, estado="directo"), extra):
        return True
    jid = r.get("job_id")
    await ofrecer(m, "texto", original,
                  "⚠️ No pude armar la nota con las %d fuentes: %s.%s" % (
                      len(urls), _e(r.get("error") or "sin detalle"), (" Quedó como #%s, sin aprobar." % jid) if jid else " No cargué nada."))
    return True


async def _borrar(msg):
    try:
        await msg.delete()
    except Exception:
        pass


async def enrutar_links(update, context, texto, origen=None, persona=False) -> bool:
    """Lo que tiene links: varios externos → UNA nota; uno solo + texto → link con instrucción. True = ya se atendió (o se avisó);
    False = sigue por el camino de siempre (handle_link). `origen` (un reenvío): el texto va como contexto, no como pedido; si es
    de una persona (`persona`), no viaja; y un reenvío con varios links no se arma solo: se ofrece con un clic.
    Revisión 1 (30/11): con un link NUESTRO en el mensaje es el camino de siempre (es esa nota, nunca una nueva); con duda de
    duplicado o capa 3 (entrevista u opinión), también."""
    m = update.message
    c = _clasificar(texto)
    if c["propios"]:
        return False
    art, social, resto = c["art"], c["social"], c["resto"]
    if origen is None:
        if _DEP.get("hilo") and _DEP["hilo"](texto):
            return False                     # «hilo 3», «opinión»: el camino de siempre respeta la capa pedida
        instr = ("Leo pegó %s con este pedido: «%s». Usá SOLO lo que dicen las fuentes."
                 % ("estos links" if len(art) > 1 else "este link", _corto(resto, 1500))) if c["hay_texto"] else ""
    elif persona:
        instr = ""                           # lo que escribió un contacto no va al redactor ni queda en la nota
    else:
        instr = ("Leo reenvió un mensaje%s con este texto: «%s». Tomalo como contexto de lo que le interesa; los datos salen SOLO "
                 "de las fuentes." % (origen, _corto(resto, 1500))) if c["hay_texto"] else ""
    if len(art) >= 2 and origen is not None:
        await ofrecer(m, "reenviado_p" if persona else "reenviado", "Te reenvío un mensaje%s: «%s»" % (origen, texto),
                      "↪️ Me reenviaste un mensaje con %d links. ¿Hago UNA nota con todos o lo guardo?" % len(art),
                      jefe=False, antes=[("📰 Una nota con los %d" % len(art), "gv2_n")])
        return True
    if len(art) >= 2:
        if not _link_directo_activo():
            return False
        dup = await _hay_duplicado(art)
        if dup:
            await m.reply_text("⚠️ %s: sigo por el camino de siempre, que lo chequea (toma solo el primero)."
                               % _MOTIVO_DUP[dup].capitalize())
            return False
        hecho = await _una_nota_varias_fuentes(m, art[:5], instr, resto, texto)
    elif len(art) == 1 and instr:
        if await _es_capa3(art[0]):
            await m.reply_text("ℹ️ Es una entrevista u opinión (capa 3): va por el camino de siempre, que le pone esa capa. Tu texto "
                               "no viaja con la nota.")
            hecho = False
        else:
            hecho = await _link_con_instruccion(update, context, art[0], instr)
        if not hecho:
            await _DEP["link"](_con_texto(update, art[0]), context)     # el camino de siempre, con ESE link (no el primero del texto)
            hecho = True
    else:
        return False
    if hecho and social:
        await _JB.derivar_links(update.message, update, context, social, _DEP.get("link"))
    return hecho


# ── handlers ──────────────────────────────────────────────────────────────────────────────────────────────────────────
# cede_*: lo que cada handler le deja a su camino de siempre antes de mirar nada (la pausa, o lo que se queda una pregunta
# abierta). B1.6: con B1_MENSAJES, eso es lo que su paso no quiere.
def cede_texto(update, context) -> bool:
    return bool(_pausado() or _otro_flujo(context, texto=(update.message.text or "").strip()))


def _tipo_reenviado(m) -> str:
    return "foto" if getattr(m, "photo", None) else (     # el de su fallback (_fallback_de): un video va a "media"
        "texto" if getattr(m, "document", None) or getattr(m, "text", None) else "audio")


def cede_reenviado(update, context) -> bool:
    return bool(_pausado() or _otro_flujo(context, _tipo_reenviado(update.message)))


def cede_voz(update, context) -> bool:
    return bool(_pausado() or _otro_flujo(context, "audio"))


def cede_foto(update, context) -> bool:
    return bool(_pausado() or _otro_flujo(context, "foto"))


def cede_documento(update, context) -> bool:
    es_columna = _DEP.get("es_columna") or (lambda d: False)
    return bool(_pausado() or _otro_flujo(context) or es_columna(update.message.document))


async def h_texto(update, context):
    m = update.message
    if cede_texto(update, context):
        return await _DEP["link"](update, context)
    t = (m.text or "").strip()
    origen, persona = _origen(m)
    if not _URL.search(t):
        if getattr(m, "forward_origin", None) is not None:
            await ofrecer(m, "reenviado_p" if persona else "reenviado", "Te reenvío un mensaje%s: «%s»" % (origen, t),
                          "↪️ Me reenviaste un mensaje sin links. ¿Qué hago con él?")
        else:
            await ofrecer(m, "texto", t, "No encontré un link en el mensaje. ¿Qué hago con esto?")
        return
    if await enrutar_links(update, context, t, origen=origen or None, persona=persona):
        return
    return await _DEP["link"](update, context)


async def h_reenviado_con_caption(update, context):
    """Foto, video o archivo reenviado con links en el epígrafe: los links entran como con un texto reenviado."""
    m = update.message
    if cede_reenviado(update, context):
        return await _fallback_de(m)(update, context)
    t = (m.caption or "").strip()
    origen, persona = _origen(m)
    if await enrutar_links(update, context, t, origen=origen or " de un contacto", persona=persona or not origen):
        return
    c = _clasificar(t)
    link = None if c["propios"] else (c["art"] or c["social"] or [None])[0]
    if link:
        return await _DEP["link"](_con_texto(update, link), context)
    # un link de WhatsApp, un perfil, una nota nuestra: no es una nota nueva. Antes de v2 la foto se ignoraba; ahora se ofrece.
    await ofrecer(m, "reenviado_p" if persona or not origen else "reenviado",
                  "Te reenvío un mensaje%s: «%s»" % (origen or " de un contacto", t),
                  "↪️ Me reenviaste algo con un link que no es una nota. ¿Lo guardo para después?", jefe=False)


def _fallback_de(m):
    if getattr(m, "photo", None):
        return _DEP["foto"]
    if getattr(m, "document", None):
        return _DEP["documento"]
    if getattr(m, "text", None):
        return _DEP["link"]
    return _DEP["media"]


async def h_voz(update, context):
    m = update.message
    if cede_voz(update, context):
        return await _DEP["media"](update, context)       # lo mismo que haría el handler de voz del Jefe en este caso
    media = m.voice
    status = await m.reply_text("🎙️ Escuchando…")
    path, texto = None, ""
    try:
        f = await media.get_file(read_timeout=90, connect_timeout=30)
        path = os.path.join(tempfile.gettempdir(), "ev2_%s.ogg" % media.file_unique_id)
        await f.download_to_drive(path)
        texto = (await asyncio.to_thread(_DEP["transcribir"], path, _CONTEXTO_AUDIO) or "").strip()
    except Exception as e:
        logger.info("voz suelta: %s", e)
    finally:
        if path:
            try:
                os.remove(path)
            except Exception:
                pass
    if not texto:
        await _borrar(status)
        await ofrecer(m, "audio", "", "⚠️ No pude transcribir la nota de voz. ¿La guardo para después?", jefe=False)
        return
    await status.edit_text("🎙️ Entendí: «%s»" % texto[:900])
    if not _jefe_activo():
        await ofrecer(m, "audio", texto, "El Jefe está apagado (JEFE_DIRECTIVAS=0): no tengo adónde mandarla. ¿La guardo?", jefe=False)
        return
    try:
        ok = await _al_jefe(m, update, context, texto, "audio")
    except Exception as e:
        logger.exception("voz suelta → Jefe: %s", e)
        ok = False
    if not ok:
        await ofrecer(m, "audio", texto, "⚠️ El Jefe no la tomó. ¿La guardo para después?", jefe=False)


def ocr_imagen(path) -> str:
    """Texto de una imagen con tesseract en castellano (lo mismo que main._pdf_ocr hace página por página). '' si no está o falla."""
    if not shutil.which("tesseract"):
        return ""
    try:
        r = subprocess.run(["tesseract", path, "-", "-l", "spa"], capture_output=True, text=True, timeout=60)
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception as e:
        logger.info("ocr imagen: %s", e)
        return ""


def _limpiar_ocr(t) -> str:
    t = "\n".join(re.sub(r"[ \t]+", " ", x).strip() for x in (t or "").splitlines())
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t if len(re.findall(r"\w{2,}", t)) >= 3 else ""


async def h_foto(update, context):
    m = update.message
    if cede_foto(update, context):
        return await _DEP["foto"](update, context)
    caption = (m.caption or "").strip()
    path, leido = None, ""
    try:
        ph = m.photo[-1]
        f = await ph.get_file(read_timeout=60, connect_timeout=30)
        path = os.path.join(tempfile.gettempdir(), "ev2_foto_%s.jpg" % ph.file_unique_id)
        await f.download_to_drive(path)
        leido = await asyncio.wait_for(asyncio.to_thread(ocr_imagen, path), PLAZO_OCR_S)
    except Exception as e:
        logger.info("imagen suelta: %s", e)
    finally:
        if path:
            try:
                os.remove(path)
            except Exception:
                pass
    leido = _limpiar_ocr(leido)
    if not leido and not caption:
        await ofrecer(m, "foto", "", "📷 Recibí la imagen, pero no leo texto en ella y no sé qué hacer. ¿La guardo para después?",
                      jefe=False)
        return
    partes = [caption] if caption else []
    if leido:
        partes.append("Texto de una captura que mandé (leído con OCR, puede tener errores): «%s»" % leido[:3000])
    if leido:
        aviso = "🔎 Leí en la imagen:\n<i>%s</i>\n\n¿Qué hago?" % _e(_corto(leido, 700))
    else:
        aviso = "📷 Recibí la imagen con tu epígrafe, pero no leo texto en ella. ¿Qué hago?"
    await ofrecer(m, "foto", "\n\n".join(partes), aviso)


async def h_documento(update, context):
    m = update.message
    doc = m.document
    if cede_documento(update, context):
        return await _DEP["documento"](update, context)     # el PDF o .txt suelto: «📝 Usarlo como nota manual», como siempre
    await ofrecer(m, "archivo", "", "📎 Recibí «%s», pero solo sé usar PDF o .txt (como nota manual). ¿Lo guardo para después?"
                  % _e(getattr(doc, "file_name", None) or "el archivo"), jefe=False)


def media_o_guardar(fallback):
    """El camino de audio y video sueltos (handle_evento_media): fuera de una cobertura o una nota manual no hacía nada. Con
    ENTRADAS_V2 se ofrece guardarlo; en cualquier otro caso, el camino de siempre."""
    async def handle(update, context):
        m = getattr(update, "message", None)
        privado = getattr(getattr(m, "chat", None), "type", None) == "private"
        if not activo() or m is None or not privado or _pausado() or _otro_flujo(context, "audio"):
            return await fallback(update, context)
        tipo = "video" if getattr(m, "video", None) else "audio"
        await ofrecer(m, tipo, "", "%s Recibí el %s, pero fuera de una cobertura (/evento) o una nota manual no sé qué hacer con él. "
                      "¿Lo guardo para después?" % (_ICONO[tipo], tipo), jefe=False)
    return handle


# ── filtros ───────────────────────────────────────────────────────────────────────────────────────────────────────────
class _Suelto(filters.MessageFilter):
    """Con la bandera prendida, un mensaje que no contesta a otro (reply). Lo demás lo decide cada filtro."""
    def filter(self, message) -> bool:
        try:
            if not activo() or getattr(message, "reply_to_message", None) is not None:
                return False
            return self.mas(message)
        except Exception:
            return False

    def mas(self, m) -> bool:
        return True


class FiltroVoz(_Suelto):
    name = "entradas_v2_voz"

    def mas(self, m):
        return getattr(m, "voice", None) is not None and getattr(m, "forward_origin", None) is None


class FiltroTexto(_Suelto):
    name = "entradas_v2_texto"

    def mas(self, m):
        t = (getattr(m, "text", None) or "").strip()
        return bool(t) and not t.startswith("/") and not _JB.empieza_con_jefe(t)


class FiltroCaptionReenviado(_Suelto):
    """Una foto, video o archivo REENVIADO con links en el epígrafe (un texto reenviado lo toma FiltroTexto)."""
    name = "entradas_v2_reenviado"

    def mas(self, m):
        return (getattr(m, "forward_origin", None) is not None and not getattr(m, "text", None)
                and bool(_URL.search(getattr(m, "caption", None) or "")))


class FiltroFoto(_Suelto):
    name = "entradas_v2_foto"

    def mas(self, m):
        c = (getattr(m, "caption", None) or "").strip()
        return bool(getattr(m, "photo", None)) and not c.startswith("/") and not _JB.empieza_con_jefe(c)


class FiltroDocumento(_Suelto):
    name = "entradas_v2_documento"

    def mas(self, m):
        return getattr(m, "document", None) is not None


PATRON_BOTON = r"^gv2_(g|j|v|x|n):\d+$"


def botones():
    """Para ruteo_botones.TABLA (B1.2): los botones gv2_, con su formato estricto."""
    return {"gv2_": (boton, PATRON_BOTON)}


def registrar(app, *, transcribir, link, media, foto, documento, pausado, hilo, url_kind, es_columna, scrape=None, opinion=None,
              pasos=None):
    """Registra /guardados y las entradas (sus botones gv2_, ruteo_botones con botones()). Llamar DESPUÉS de la reunión de
    agenda (que captura primero con la reunión abierta) y ANTES de las directivas al Jefe (su filtro de audios toma cualquier
    voz) y de handle_link y compañía.
    `scrape` y `opinion` (main.scrape y main.es_entrevista_opinion): para ver si un link + texto sería capa 3.
    B1.6: con `pasos` (una lista; main.py con B1_MENSAJES) no registra handlers de mensajes: suma a la lista sus cinco pasos
    para mensajes_bot (el filtro de antes y no lo que cede, y el mismo handler; el reenviado con links, para los cuatro tipos
    que pueden traer epígrafe)."""
    _DEP.update(transcribir=transcribir, link=link, media=media, foto=foto, documento=documento, pausado=pausado, hilo=hilo,
                url_kind=url_kind, es_columna=es_columna, scrape=scrape, opinion=opinion)
    privado = filters.ChatType.PRIVATE
    nuevo = ~filters.UpdateType.EDITED
    app.add_handler(CommandHandler("guardados", cmd_guardados))
    if pasos is not None:
        import mensajes_bot as _mb
        pasos += [_mb.paso("entradas", ("voz",), _mb.si(privado, FiltroVoz(), cede=cede_voz), h_voz, "entradas v2 (nota de voz)"),
                  _mb.paso("entradas", ("texto",), _mb.si(privado, FiltroTexto(), cede=cede_texto), h_texto,
                           "entradas v2 (texto)"),
                  _mb.paso("entradas", ("voz", "foto", "documento", "video"),
                           _mb.si(privado, FiltroCaptionReenviado(), cede=cede_reenviado), h_reenviado_con_caption,
                           "entradas v2 (reenviado con links)"),
                  _mb.paso("entradas", ("foto",), _mb.si(privado, FiltroFoto(), cede=cede_foto), h_foto, "entradas v2 (foto)"),
                  _mb.paso("entradas", ("documento",), _mb.si(privado, FiltroDocumento(), cede=cede_documento), h_documento,
                           "entradas v2 (documento)")]
    else:
        app.add_handler(MessageHandler(filters.VOICE & privado & nuevo & FiltroVoz(), h_voz))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & privado & nuevo & FiltroTexto(), h_texto))
        app.add_handler(MessageHandler(privado & nuevo & FiltroCaptionReenviado(), h_reenviado_con_caption))
        app.add_handler(MessageHandler(filters.PHOTO & privado & nuevo & FiltroFoto(), h_foto))
        app.add_handler(MessageHandler(filters.Document.ALL & privado & nuevo & FiltroDocumento(), h_documento))
    logger.info("entradas v2 registradas (ENTRADAS_V2=%s)", "prendida" if activo() else "apagada")
