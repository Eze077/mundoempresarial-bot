# -*- coding: utf-8 -*-
"""Leo le habla al Jefe de redacción durante todo el día — el lado del bot (v2.0, 17/11/2026).

El Jefe (agents/jefe_directivas.py, en el harness) interpreta lo que Leo dice y lo reparte en acciones que ya existen: plan del
día, veto («hoy nada de X»), enfoque para el redactor, una nota concreta (con clic), una regla permanente (con clic), frases.
Desde la v2.0 el Jefe razona con Claude Opus, pregunta si duda y sigue el hilo: cuando Leo contesta con un reply, el bot le pasa el id y el
texto del mensaje al que contesta (`hilo_kw`). Los botones nuevos (`jfd_otra`, `jfd_op`) entran por el mismo patrón `^jfd_`.
Este módulo solo decide CUÁNDO un mensaje de Leo es para el Jefe, sin robarle mensajes a ningún otro flujo:

  (a) un texto o un audio que es una RESPUESTA (reply de Telegram) a un mensaje del Jefe (plan, parte de las 20:00, informe del
      editor automático, avisos, frases del día, y sus propias respuestas)
  (b) un texto que empieza con «Jefe» («Jefe, hoy nada de Milei»), o un audio cuya transcripción empieza con «Jefe»
  (c) el comando oculto /jefe <texto>, de respaldo

Lo demás (un link, un mensaje normal, un audio cualquiera) sigue adonde iba: `handle_link` / `handle_evento_media`.
Con la reunión de agenda ABIERTA (antes de las 11:00) todo sigue como hoy: la captura la hace agenda_reunion_bot.
Mientras Leo está en medio de otro flujo (`awaiting_*`, un evento en curso) el mensaje tampoco se toca.

Bandera JEFE_DIRECTIVAS (0 | dry | 1; sin variable = 1): con 0 ningún handler captura nada ni responde; dry contesta con lo que
HARÍA, sin aplicar ni anotar nada (lo hace el harness).

Audios: fuera de la reunión el bot no transcribía ningún audio suelto (handle_evento_media solo lo hace con un evento en curso), así
que acá se transcribe UNA vez con el mismo `_whisper_from_file` y, si no es para el Jefe, el audio sigue su camino sin haberlo
molestado (con Leo fuera de otro flujo, ese camino no hace nada).

Fotos (27/11/2026): una foto con epígrafe «Jefe, …» (o que contesta, con epígrafe, a un mensaje del Jefe) va al Jefe con la foto:
«Jefe, poné esta foto en <link>» → el encargo al subagente de fotos del harness usa ESA foto (se pone con un clic de Leo). Sin
epígrafe para el Jefe, la foto sigue a `handle_photo_message` como siempre.

Jefe v3 (25/11/2026): los botones del tablero fijo del Jefe (`jen_ver`, `jen_fr`, `jen_re`) entran por `hacer_handler_tablero` y los
resuelve el harness (agents/jefe_encargos.boton). El tablero lo manda y lo edita el harness (bandera JEFE_TABLERO, apagada por
defecto): sin tablero, ningún mensaje lleva esos botones.

Deriva (27/11/2026, Leo: «quiero que el jefe se ocupe de derivar las gestiones a quien corresponda»): cuando el Jefe deriva un
link de X, YouTube o Instagram (`derivar_bot` en su respuesta o en la de un botón), el bot lo corre por el camino del link pegado
solo (handle_link: tweet a nota, agente social, duplicados, LINK_LEO_DIRECTO) con SOLO el link, después de la respuesta del Jefe;
antes el Jefe le decía «ese mandalo solo». La respuesta a un botón de los links de la reunión de agenda (`aparte`) sale en un
mensaje nuevo y no pisa el plan. Los comandos del bot (/editar, /borrar…) siguen como estaban.

El estado vive en harness.db (tabla jefe_directivas): un reinicio del bot no corta nada. Sin claves ni datos personales: repo público.
"""
import asyncio
import logging
import os
import re
import sys
import tempfile

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

import agenda_reunion_bot as _AB

logger = logging.getLogger("jefe_directivas_bot")

HARNESS_DIR = os.environ.get("HARNESS_DIR", "/opt/me-harness")
PLAZO_BOTON_S = 150            # frases del día baja páginas y llama modelos; el resto contesta al instante
PLAZO_PROCESAR_S = 240         # razonar (Opus o el respaldo) + lo que el Jefe deriva (un link a procesar, las fotos candidatas)
_CONTEXTO_AUDIO = "directivas del director de un diario de negocios para pymes argentinas a su jefe de redacción: temas, empresas, políticos"

# «Jefe, …» / «jefe: …». «Jefe de Gabinete dijo…» NO es un llamado al Jefe (salvo «Jefe de redacción»).
_LINK = {"f": None}            # handle_link del bot (lo pone `registrar`): el camino de los links que deriva el Jefe

_RE_JEFE = re.compile(r"^\s*jefe\b(?!\s+de\s+(?!redacci[oó]n))[\s,:;.\-–—¡!]*\S", re.I)


# ── bandera ───────────────────────────────────────────────────────────────────

def modo() -> str:
    """'0' | 'dry' | '1' — mismo criterio que agents/jefe_directivas.modo() del harness. Sin variable = '1'; lo desconocido = '0'."""
    v = (os.environ.get("JEFE_DIRECTIVAS") or "1").strip().lower()
    if v in ("1", "on", "si", "sí", "true", "vivo"):
        return "1"
    if v in ("dry", "prueba", "sombra"):
        return "dry"
    return "0"


# ── acceso al harness (inyectable en las pruebas) ─────────────────────────────

class _Harness:
    def __init__(self):
        if HARNESS_DIR not in sys.path:
            sys.path.insert(0, HARNESS_DIR)
        from agents import jefe_directivas
        self.dir = jefe_directivas
        try:                                    # Jefe v3 (25/11/2026): el tablero; un harness anterior no lo tiene
            from agents import jefe_encargos
            self.encargos = jefe_encargos
        except Exception:
            self.encargos = None


_H = None


def harness():
    global _H
    if _H is None:
        _H = _Harness()
    return _H


def set_harness(h):
    """Para las pruebas: reemplaza el acceso al harness."""
    global _H
    _H = h


# ── cuándo es para el Jefe ────────────────────────────────────────────────────

def empieza_con_jefe(texto) -> bool:
    return bool(_RE_JEFE.match(texto or ""))


def es_respuesta_al_jefe(message) -> bool:
    """¿Leo está contestando (reply) a un mensaje del Jefe? Falla cerrado: ante cualquier problema, no."""
    try:
        rt = getattr(message, "reply_to_message", None)
        if rt is None:
            return False
        autor = getattr(rt, "from_user", None)
        if autor is not None and not getattr(autor, "is_bot", False):
            return False
        texto = getattr(rt, "text", None) or getattr(rt, "caption", None) or ""
        return bool(harness().dir.es_mensaje_del_jefe(getattr(rt, "message_id", None), texto))
    except Exception as e:
        logger.debug("es_respuesta_al_jefe: %s", e)
        return False


def reunion_abierta() -> bool:
    """Con la reunión de agenda abierta captura agenda_reunion_bot: esto no se mete."""
    try:
        return _AB.abierta()
    except Exception:
        return False


class FiltroTexto(filters.MessageFilter):
    """Texto para el Jefe: empieza con «Jefe» o es la respuesta a un mensaje suyo. Un link pegado solo no (sigue al flujo de publicar)."""
    name = "jefe_directivas_texto"

    def filter(self, message) -> bool:
        try:
            if modo() == "0" or reunion_abierta():
                return False
            t = (getattr(message, "text", None) or "").strip()
            if not t or _AB.es_solo_links(t):
                return False
            return empieza_con_jefe(t) or es_respuesta_al_jefe(message)
        except Exception:
            return False


class FiltroFoto(filters.MessageFilter):
    """Una foto para el Jefe: el epígrafe empieza con «Jefe» o contesta (con epígrafe) a un mensaje suyo. Lo demás sigue a
    handle_photo_message (la foto de /editar, de un evento, de una encuesta…)."""
    name = "jefe_directivas_foto"

    def filter(self, message) -> bool:
        try:
            if modo() == "0" or reunion_abierta():
                return False
            t = (getattr(message, "caption", None) or "").strip()
            return bool(t) and (empieza_con_jefe(t) or es_respuesta_al_jefe(message))
        except Exception:
            return False


class FiltroNoEsReenvioConLinks(filters.MessageFilter):
    """B1.6 (revisión 12/12, vueltas 1 y 2): el mismo orden que antes de B1.6, cuando el handler de reenvíos de entradas v2 se
    registraba ANTES que el del Jefe. El paso de foto del Jefe le deja exactamente lo que ese handler tomaba: una foto
    reenviada con links en el epígrafe, con ENTRADAS_V2 prendida (entradas_v2.FiltroCaptionReenviado). Lo demás (reenviada sin
    link, o entradas v2 apagada) sigue al Jefe como antes. El texto reenviado no pasa por acá: ya iba al Jefe antes de B1.6."""
    name = "jefe_directivas_no_reenvio_con_links"

    def filter(self, message) -> bool:
        try:
            import entradas_v2
            return not entradas_v2.FiltroCaptionReenviado().filter(message)
        except Exception:
            return True


class FiltroVoz(filters.MessageFilter):
    """Cualquier audio del chat privado con la bandera prendida y sin reunión abierta. El handler decide si es para el Jefe
    (reply a un mensaje suyo o transcripción que empieza con «Jefe») y, si no, lo devuelve a su camino."""
    name = "jefe_directivas_voz"

    def filter(self, message) -> bool:
        try:
            return modo() != "0" and not reunion_abierta()
        except Exception:
            return False


# ── respuesta ─────────────────────────────────────────────────────────────────

def _registrar(sent, res):
    try:
        mid = getattr(sent, "message_id", None)
        if mid and res.get("directiva_id") is not None:
            harness().dir.registrar_mensaje(mid, res.get("directiva_id"))
        elif mid:
            harness().dir.registrar_mensaje(mid, None)
    except Exception as e:
        logger.debug("registrar mensaje del Jefe: %s", e)


async def responder(message, res):
    """UNA respuesta del Jefe (partida solo si pasa los 4096 caracteres de Telegram; los botones van en el último pedazo).
    Cada mensaje enviado queda registrado como del Jefe: si Leo le contesta con un reply, el bot sabe a quién le habla."""
    pedazos = _AB.partir(res.get("texto") or "")
    for i, t in enumerate(pedazos):
        sent = await message.reply_text(t, parse_mode="HTML", reply_markup=res.get("botones") if i == len(pedazos) - 1 else None,
                                        disable_web_page_preview=True)
        _registrar(sent, res)


def hilo_kw(message) -> dict:
    """Si Leo contesta (reply) a un mensaje, el Jefe necesita saber a cuál para seguir el hilo de una pregunta abierta (v2.0): el id del
    mensaje y su texto (por si el Jefe no lo tenía registrado: el parte de las 20:00, un informe). Nunca lanza."""
    try:
        rt = getattr(message, "reply_to_message", None)
        if rt is None or not getattr(rt, "message_id", None):
            return {}
        return {"reply_a": rt.message_id, "reply_texto": (getattr(rt, "text", None) or getattr(rt, "caption", None) or "")[:900]}
    except Exception:
        return {}


async def _contestar_res(message, res) -> bool:
    if not res.get("ok"):
        if res.get("motivo") == "vacio" and res.get("texto"):
            await message.reply_text(res["texto"], parse_mode="HTML")
            return True
        return False
    await responder(message, res)
    return True


def _tarde(message, fut, contestar=None):
    """La respuesta del Jefe que llegó después del tope de espera: se manda igual, con sus botones (como _AB._TAREAS).
    `contestar(message, res)`: cómo se manda (por defecto, la respuesta de un mensaje; los botones pasan la suya)."""
    async def tarea():
        try:
            res = await fut
            await (contestar or _contestar_res)(message, res)
        except Exception as e:
            logger.warning("respuesta tardía del Jefe: %s", e)
            try:
                await message.reply_text("⚠️ El Jefe no pudo terminar (%s). No toqué nada más." % str(e)[:80])
            except Exception:
                pass
    t = asyncio.ensure_future(tarea())
    _AB._TAREAS.add(t)
    t.add_done_callback(_AB._TAREAS.discard)
    return t


class _MsgConLink:
    """El mensaje de Leo con SOLO el link (los de Telegram no se pueden modificar): lo demás es el mensaje de verdad."""
    def __init__(self, base, url):
        self._base, self.text = base, url

    def __getattr__(self, k):
        return getattr(self._base, k)


class _UpdConLink:
    def __init__(self, update, message):
        self._u, self.message, self.effective_message = update, message, message

    def __getattr__(self, k):
        return getattr(self._u, k)


async def derivar_links(message, update, context, urls, link) -> None:
    """Los links de X, YouTube e Instagram que el Jefe derivó (27/11, `derivar_bot`): se corren uno por uno por el camino del link
    pegado solo (`link` = handle_link del bot: tweet a nota, agente social, duplicados, LINK_LEO_DIRECTO), como si Leo los hubiera
    pegado solos. Antes el Jefe le decía «ese mandalo solo». Lo que pase lo cuenta ese camino. Nunca lanza."""
    for u in urls or []:
        try:
            if link is None or context is None:
                await message.reply_text("⚠️ No tengo a mano el camino de los links de X, YouTube e Instagram: %s queda pendiente." % u,
                                         disable_web_page_preview=True)
                continue
            if _AB.en_otro_flujo(getattr(context, "user_data", None), texto=u):     # B1.4: un link de noticia sigue igual
                await message.reply_text("⏸ Estás en medio de otro flujo del bot: %s quedó pendiente. Cuando termines, decime "
                                         "«Jefe, cargá este link» y lo mando." % u, disable_web_page_preview=True)
                continue
            await link(_UpdConLink(update, _MsgConLink(message, u)), context)
        except Exception as e:
            logger.warning("derivar link %s: %s", u, e)
            try:
                await message.reply_text("⚠️ No pude pasar %s a su camino (%s). No se cargó nada." % (u, str(e)[:80]), disable_web_page_preview=True)
            except Exception:
                pass


async def _procesar_y_responder(message, texto, tipo, canal, foto=None, derivar=None) -> bool:
    """Pasa el mensaje al Jefe y contesta. False si el Jefe no lo tomó (bandera apagada justo antes): el llamador sigue su camino.
    `foto`: el archivo de la foto que mandó Leo (el harness la copia). En un hilo y con tope de espera PLAZO_PROCESAR_S: si el Jefe
    tarda más, se le avisa a Leo y la respuesta (con sus botones) llega igual cuando termina (revisión 1, 27/11).
    `derivar(urls)`: corre los links que el Jefe derivó al camino del bot (X, YouTube, Instagram), después de su respuesta."""
    kw = hilo_kw(message)
    if foto:
        kw["foto"] = foto

    async def contestar(m, res):
        ok = await _contestar_res(m, res)
        if ok and derivar is not None and res.get("derivar_bot"):
            await derivar(res["derivar_bot"])
        return ok

    def lanzar(**k):
        return asyncio.ensure_future(asyncio.to_thread(harness().dir.procesar, texto, tipo, canal, **k))
    fut = lanzar(**kw)
    try:
        try:
            res = await asyncio.wait_for(asyncio.shield(fut), PLAZO_PROCESAR_S)
        except TypeError:
            if foto:
                await message.reply_text("⚠️ El harness todavía no sabe recibir fotos para el Jefe. No toqué nada.")
                return True
            if not kw:
                raise
            fut = lanzar()                                # un harness anterior a la v2.0 no sigue hilos
            res = await asyncio.wait_for(asyncio.shield(fut), PLAZO_PROCESAR_S)
    except asyncio.TimeoutError:
        await message.reply_text("⏱ El Jefe está tardando más de %d s. Sigue trabajando: te contesto acá cuando termine." % PLAZO_PROCESAR_S)
        _tarde(message, fut, contestar)
        return True
    return await contestar(message, res)


# ── handlers ──────────────────────────────────────────────────────────────────

def _derivador(update, context, link):
    return lambda urls: derivar_links(update.message, update, context, urls, link)


def cede(tipo, pausado=None):
    """Lo que un handler del Jefe le deja a su fallback antes de mirar nada: la pausa, o lo que se queda una pregunta abierta
    (`tipo` "jefe" para el texto, B1.4: una pregunta no se lo come, salvo que sea un reply a ella; "audio"; "foto").
    B1.6: con B1_MENSAJES, eso es lo que su paso no quiere. Devuelve cede(update, context) -> bool."""
    def cede_(update, context) -> bool:
        if pausado and pausado():
            return True
        if tipo == "jefe":
            return bool(_AB.en_otro_flujo(context.user_data, "jefe", mensaje=update.message))
        return bool(_AB.en_otro_flujo(context.user_data, tipo))
    return cede_


def hacer_handler_texto(fallback, pausado=None, link=None):
    """`link`: el camino del link pegado solo (handle_link); por defecto, `fallback` (en main.py es el mismo)."""
    cede_ = cede("jefe", pausado)

    async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if cede_(update, context):
            return await fallback(update, context)
        texto = (update.message.text or "").strip()
        canal = "jefe" if empieza_con_jefe(texto) else "respuesta"
        try:
            if await _procesar_y_responder(update.message, texto, "texto", canal, derivar=_derivador(update, context, link or fallback)):
                return
        except Exception as e:
            logger.exception("directiva al Jefe (texto): %s", e)
            try:
                await update.message.reply_text("⚠️ No pude pasarle tu mensaje al Jefe (%s). No toqué nada." % str(e)[:80])
            except Exception:
                pass
            return
        return await fallback(update, context)
    return handle


def hacer_handler_voz(transcribir, fallback, pausado=None, link=None):
    """`transcribir(path, contexto) -> str` es `_whisper_from_file` del bot. Se transcribe una sola vez."""
    cede_ = cede("audio", pausado)

    async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if cede_(update, context):
            return await fallback(update, context)
        m = update.message
        media = m.voice or m.audio
        a_jefe = es_respuesta_al_jefe(m)               # un reply a un mensaje del Jefe es para él sin más
        path, status = None, None
        try:
            if a_jefe:
                status = await m.reply_text("🎙️ Escuchando…")
            f = await media.get_file(read_timeout=90, connect_timeout=30)
            ext = os.path.splitext(getattr(media, "file_name", None) or "")[1].lower() or ".ogg"
            path = os.path.join(tempfile.gettempdir(), "jfd_%s%s" % (media.file_unique_id, ext))
            await f.download_to_drive(path)
            texto = await asyncio.to_thread(transcribir, path, _CONTEXTO_AUDIO)
        except Exception as e:
            logger.debug("audio para el Jefe: %s", e)
            texto = ""
            if a_jefe and status is not None:
                await status.edit_text("❌ No pude bajar o transcribir el audio (%s)." % str(e)[:80])
                return
        finally:
            if path:
                try:
                    os.remove(path)
                except Exception:
                    pass
        texto = (texto or "").strip()
        if not a_jefe and not empieza_con_jefe(texto):
            return await fallback(update, context)    # no era para el Jefe: sigue su camino, ya transcripto y sin molestar a nadie
        if not texto:
            await status.edit_text("⚠️ No pude transcribir el audio. Probá reenviarlo o escribilo.")
            return
        if status is None:
            status = await m.reply_text("🎙️ …")
        await status.edit_text("🎙️ Entendí: «%s»" % texto[:900])
        canal = "jefe" if empieza_con_jefe(texto) else "respuesta"
        try:
            if not await _procesar_y_responder(m, texto, "audio", canal, derivar=_derivador(update, context, link)):
                return await fallback(update, context)
        except Exception as e:
            logger.exception("directiva al Jefe (audio): %s", e)
            await m.reply_text("⚠️ No pude pasarle tu audio al Jefe (%s). No toqué nada." % str(e)[:80])
    return handle


def hacer_handler_foto(fallback, pausado=None, link=None):
    """La foto con epígrafe para el Jefe: se baja la más grande a un temporal, se le pasa al Jefe con el epígrafe y se borra."""
    cede_ = cede("foto", pausado)

    async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if cede_(update, context):
            return await fallback(update, context)
        m = update.message
        texto = (m.caption or "").strip()
        canal = "jefe" if empieza_con_jefe(texto) else "respuesta"
        path = None
        try:
            foto = m.photo[-1]
            f = await foto.get_file(read_timeout=60, connect_timeout=30)
            path = os.path.join(tempfile.gettempdir(), "jfd_foto_%s.jpg" % foto.file_unique_id)
            await f.download_to_drive(path)
            if not await _procesar_y_responder(m, texto, "texto", canal, foto=path, derivar=_derivador(update, context, link)):
                return await fallback(update, context)
        except Exception as e:
            logger.exception("foto para el Jefe: %s", e)
            await m.reply_text("⚠️ No pude pasarle tu foto al Jefe (%s). No toqué nada." % str(e)[:80])
        finally:
            if path:
                try:
                    os.remove(path)
                except Exception:
                    pass
    return handle


async def cmd_jefe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/jefe <texto> — respaldo. Con la bandera en 0 no responde (el comando no existe todavía para Leo)."""
    if modo() == "0":
        return
    m = update.message
    texto = " ".join(context.args or []).strip() if getattr(context, "args", None) else ""
    if not texto:
        texto = re.sub(r"^/jefe(?:@\w+)?\s*", "", (m.text or "").strip(), flags=re.I)
    try:
        if reunion_abierta() and texto:       # con la reunión abierta, todo sigue como hoy: la deliberación de la agenda
            if await _AB._deliberar_y_responder(update, texto, "texto"):
                return
        if not await _procesar_y_responder(m, texto, "texto", "comando", derivar=_derivador(update, context, _LINK.get("f"))):
            return
    except Exception as e:
        logger.exception("/jefe: %s", e)
        await m.reply_text("⚠️ No pude pasarle tu mensaje al Jefe (%s). No toqué nada." % str(e)[:80])


def hacer_handler_boton(link=None):
    """Botones `jfd_si` (el clic), `jfd_no` (descartar) y `jfd_un` (deshacer). Se contesta el callback primero y recién ahí se trabaja.
    27/11 (deriva): si el clic derivó un link de X, YouTube o Instagram (`derivar_bot`), se corre por `link` (handle_link); si la
    directiva es de la reunión de agenda (`aparte`), la respuesta va en un mensaje aparte y no pisa el plan."""
    async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        data = q.data or ""
        if modo() != "1":
            await q.answer("Las directivas al Jefe no están activas.", show_alert=False)
            return
        await q.answer()
        derivar = lambda urls: derivar_links(q.message, update, context, urls, link or _LINK.get("f"))   # noqa: E731

        async def tarde(message, res):
            await _contestar_boton_tarde(message, res)
            if res.get("ok") and res.get("derivar_bot"):
                await derivar(res["derivar_bot"])
        fut = asyncio.ensure_future(asyncio.to_thread(harness().dir.boton, data))
        try:
            res = await asyncio.wait_for(asyncio.shield(fut), PLAZO_BOTON_S)
        except asyncio.TimeoutError:
            # revisión 2 (27/11): como en procesar, la respuesta llega igual cuando termina, en un mensaje aparte y con sus
            # botones (si «✅ Esa» tarda buscando fotos, el «✅ Poner esta» no se pierde)
            await q.message.reply_text("⏱ Está tardando más de %d s. Sigue trabajando: te lo mando acá cuando termine." % PLAZO_BOTON_S)
            _tarde(q.message, fut, tarde)
            return
        except Exception as e:
            logger.exception("botón del Jefe %s: %s", data, e)
            await q.message.reply_text("⚠️ No pude resolver el botón (%s). No toqué nada." % str(e)[:80])
            return
        if not res.get("ok") or not res.get("texto"):
            if res.get("toast"):
                await q.message.reply_text(res["toast"])
            return
        texto, botones = res["texto"], res.get("botones")
        editado = False
        if len(texto) <= _AB.LIMITE_TG and not res.get("aparte"):
            try:
                await q.edit_message_text(texto, parse_mode="HTML", reply_markup=botones, disable_web_page_preview=True)
                _registrar(q.message, res)
                editado = True
            except Exception as e:      # «message is not modified» u otro: se manda aparte
                logger.debug("editar: %s", e)
        if not editado:
            await responder(q.message, res)
        if res.get("derivar_bot"):
            await derivar(res["derivar_bot"])
    return handle


async def _contestar_boton_tarde(message, res) -> None:
    """La respuesta tardía de un botón: el mensaje nuevo con sus botones (el original puede haber cambiado), o el aviso."""
    if res.get("ok") and res.get("texto"):
        await responder(message, res)
    elif res.get("toast"):
        await message.reply_text(res["toast"])


async def _contestar(q, texto=None):
    """query.answer sin explotar (Telegram deja contestar una sola vez y un callback viejo ya no se puede contestar)."""
    try:
        await q.answer((texto or "")[:190] or None)
    except Exception as e:
        logger.debug("tablero: answer: %s", e)


async def _avisar(q, texto):
    """Lo que no se pudo hacer desde el tablero, en un mensaje aparte SIN sonido (el callback ya se contestó)."""
    try:
        await q.message.reply_text(texto, disable_notification=True)
    except Exception as e:
        logger.debug("tablero: aviso: %s", e)


def hacer_handler_tablero():
    """Botones del tablero fijo del Jefe v3 (harness agents/jefe_encargos.boton): `jen_ver:<id>` 👉 Ver, `jen_fr:<id>` ⛔ Frenar y
    `jen_re:<id>` 🔁 Reintentar. Lo que hacen lo decide el harness, por los caminos que ya existen (jfd_no, jfd_un, el «⛔ Frenar» de
    la nota, el Jefe otra vez). Si el harness devuelve `nuevo`, el mensaje del Jefe sale aparte SIN sonido y queda registrado como
    suyo (un reply le sigue hablando al Jefe); si devuelve `editar`, se repinta el tablero en el mismo mensaje (nunca suena).
    El callback se contesta ANTES de trabajar (un segundo toque no queda colgado y el harness tiene su candado); lo que no se
    pudo hacer se dice en un mensaje aparte sin sonido. Con JEFE_TABLERO apagada en el harness, lo dice y no toca nada."""
    async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        data = q.data or ""
        enc = getattr(harness(), "encargos", None)
        if enc is None:
            await _contestar(q, "El tablero del Jefe no está en este harness.")
            return
        await _contestar(q)
        try:
            res = await asyncio.wait_for(asyncio.to_thread(enc.boton, data), PLAZO_BOTON_S)
        except asyncio.TimeoutError:
            await _avisar(q, "⏱ Está tardando más de %d s. Sigue en segundo plano." % PLAZO_BOTON_S)
            return
        except Exception as e:
            logger.exception("tablero del Jefe %s: %s", data, e)
            await _avisar(q, "⚠️ No pude resolver el botón (%s). No toqué nada." % str(e)[:80])
            return
        if not res.get("ok") or not res.get("texto"):
            if res.get("toast"):
                await _avisar(q, res["toast"])
            return
        if res.get("nuevo"):
            pedazos = _AB.partir(res["texto"])
            for i, t in enumerate(pedazos):
                sent = await q.message.reply_text(t, parse_mode="HTML", reply_markup=res.get("botones") if i == len(pedazos) - 1 else None,
                                                  disable_web_page_preview=True, disable_notification=True)
                _registrar(sent, res)
            return
        if res.get("editar"):
            try:
                await q.edit_message_text(res["texto"][:_AB.LIMITE_TG], parse_mode="HTML", reply_markup=res.get("botones"),
                                          disable_web_page_preview=True)
            except Exception as e:      # «message is not modified»: el tablero ya decía eso
                logger.debug("tablero: editar: %s", e)
    return handle


# Jefe v3 (25/11/2026): los botones del tablero fijo. Sin tablero en el harness (JEFE_TABLERO apagada) ningún mensaje los lleva.
PATRON_TABLERO = r"^jen_(ver|fr|re):\d+$"


def botones(fallback_texto):
    """Para ruteo_botones.TABLA (B1.2): jfd_ (directivas) y jen_ (tablero, con su formato estricto)."""
    return {"jfd_": hacer_handler_boton(fallback_texto), "jen_": (hacer_handler_tablero(), PATRON_TABLERO)}


def registrar(app, *, transcribir, fallback_texto, fallback_media, pausado=None, fallback_foto=None, pasos=None):
    """Registra los handlers. Llamar DESPUÉS de registrar agenda_reunion_bot y ANTES de `handle_link` y `handle_evento_media`:
    dentro de un mismo grupo gana el primero que coincide, y estos solo coinciden con lo que es para el Jefe. Los botones
    (jfd_, jen_) los registra ruteo_botones con botones() (B1.2).
    B1.6: con `pasos` (una lista; main.py con B1_MENSAJES) no registra handlers de mensajes: suma a la lista sus pasos para
    mensajes_bot (el texto y la foto, `dirigido`; la voz, `escucha`): el filtro de antes y no lo que cede, y el mismo handler."""
    _LINK["f"] = fallback_texto                  # el camino del link pegado solo (handle_link): los links que deriva el Jefe
    app.add_handler(CommandHandler("jefe", cmd_jefe))
    privado = filters.ChatType.PRIVATE
    texto = hacer_handler_texto(fallback_texto, pausado, link=fallback_texto)
    voz = hacer_handler_voz(transcribir, fallback_media, pausado, link=fallback_texto)
    foto = hacer_handler_foto(fallback_foto, pausado, link=fallback_texto) if fallback_foto is not None else None
    if pasos is not None:
        import mensajes_bot as _mb
        pasos.append(_mb.paso("dirigido", ("texto",), _mb.si(privado, FiltroTexto(), cede=cede("jefe", pausado)), texto,
                              "Jefe (texto)"))
        pasos.append(_mb.paso("escucha", ("voz",), _mb.si(privado, FiltroVoz(), cede=cede("audio", pausado)), voz, "Jefe (voz)"))
        if foto is not None:
            pasos.append(_mb.paso("dirigido", ("foto",), _mb.si(privado, FiltroNoEsReenvioConLinks(), FiltroFoto(),
                                                                     cede=cede("foto", pausado)),
                                  foto, "Jefe (foto)"))
    else:
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & ~filters.UpdateType.EDITED & privado & FiltroTexto(),
                                       texto))
        app.add_handler(MessageHandler((filters.VOICE | filters.AUDIO) & ~filters.UpdateType.EDITED & privado & FiltroVoz(),
                                       voz))
        if foto is not None:                 # 27/11: «Jefe, poné esta foto en <link>» con la foto adjunta
            app.add_handler(MessageHandler(filters.PHOTO & ~filters.UpdateType.EDITED & privado & FiltroFoto(), foto))
    logger.info("directivas al Jefe registradas (JEFE_DIRECTIVAS=%s)", modo())
