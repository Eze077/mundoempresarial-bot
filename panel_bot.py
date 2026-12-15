# -*- coding: utf-8 -*-
"""panel_bot.py — /estado, /pausa y los botones del harness que el bot solo despacha (fase 4 v2.0, Anexo O). v1.4 · 14/12/2026 (v1.0 · 18/11/2026)

Por qué existe
--------------
· /pausa: hoy no hay UN freno. /STOP solo frena el bot, no al harness, y se pierde en cada reinicio. La pausa general vive en
  el harness (`core/pausa.py`: un archivo en su carpeta que leen los dos) y frena bot, publicación, colas de difusión,
  boletín y mails, y la capa automática; persiste a los reinicios. Detrás de la bandera PAUSA_GENERAL (sin variable = apagada:
  /pausa contesta que todavía no está prendida y nada cambia). La bandera la leen el bot y el harness del mismo .env.
· /estado: en un mensaje, lo que hace falta para saber si el sistema anda (pausa, pipeline, editor automático, boletín,
  colas de X y Meta, gasto, incidentes, banderas). Lo arma el harness (`core/estado.py`, solo lee); acá solo se pide.
  No cambia nada de lo que existe: no lleva bandera.
· Botones que emite el harness y el bot solo despacha:
    h_bv2_…  «⛔ Frenar» del boletín v2  → agents/boletin.callback(data)   (los prefijos h_bol_ y h_ed_ son de esquemas viejos)
    h_bhg_…  higiene de inactivos del boletín (Confirmar envío / No mandar / Sacar a N, y los de /higiene deshacer: Devolverlos
             al boletín / Solo los N del DD/MM / No) → agents/boletin.callback(data). Sacar y devolver tocan el CRM contacto por
             contacto y pueden tardar más que PLAZO_S: van por boton_largo (v1.4), que pasado el plazo dice «sigue trabajando»,
             saca el teclado y manda el resultado cuando llega (antes decía «No pude… probá de nuevo» mientras lo hacía).
    h_ea_…   editor automático (Publicar una nota que espera, Revertir, Volver a vivo) → agents/editor_auto.callback(data)
    h_ea_etapa:<N>  (v1.3 · 30/11/2026) «pasar de etapa» del editor automático con un clic → agents/editor_auto.pasar_etapa(N,
             por="leo") → {ok, antes, despues, error}. Se edita el mismo mensaje con lo que pasó («✅ Etapa 2 → 3», o el error y
             el teclado queda para reintentar). Con un harness que todavía no trae pasar_etapa se dice eso y no se toca nada.
             Revisión 1 (30/11): el botón nuevo es h_ea_etapa:<desde>:<hasta> → pasar_etapa(hasta, por="leo", desde=desde) (el
             viejo h_ea_etapa:<N> se sigue atendiendo); «la etapa ya cambió» saca el teclado; si tarda más que PLAZO_S, «sigue
             trabajando» sin teclado y el resultado llega aparte.
    h_gd_…   la Guardia (v1.2 · 22/11/2026) → agents/guardia.callback(data): ▶️ correr / ✅ dejarlo así / 🔕 no avisar más de un
             aviso (se saca todo el teclado) y ✅ aprobar / ❌ descartar / 📦 al próximo parche de cada mejora del parte diario (se
             saca solo la fila tocada). El bot solo anota la decisión: el slot pedido lo corre el harness, nunca el bot.
· /pesos (v1.1 · 19/11/2026, pedido de Leo: «poneme probabilidades … y dame la posibilidad de que yo lo cambie ese peso»): el
  panel con los pesos del 🎯 «calza con ME» de las tarjetas del briefing y el piso del editor automático. TODO lo arma y lo
  guarda el harness (agents/editor_auto.panel_pesos y .callback_pesos, tabla editor_auto_pesos); acá solo se pide el panel,
  se despachan los botones h_pesos:… y se redibuja el mensaje. Con un harness viejo (sin editor_auto v1.2) /pesos avisa que
  falta desplegarlo y no cambia nada.
· /higiene deshacer (v1.4 · 14/12/2026): la vuelta atrás de la higiene de inactivos del boletín, en dos pasos. El comando solo
  muestra el panel que arma el harness (agents/boletin_higiene.deshacer_panel: cuántos están afuera del boletín y desde
  cuándo, con sus botones h_bhg_des…; sin nadie afuera, sin botones); nada cambia hasta que Leo toca «↩️ Devolverlos al
  boletín». Anda con la bandera de la higiene en cualquier valor (0, dry o 1): devolver es el sentido seguro. Toda la lógica
  es del harness; con uno que todavía no la trae, avisa y no toca nada.

Sin claves ni datos personales: el repo del bot es público. Toda llamada al harness va en un hilo con tope de tiempo.
"""
import asyncio
import html
import logging
import os
import re
import sys

logger = logging.getLogger("panel_bot")

VERSION = "v1.4"
FECHA_VERSION = "14/12/2026"
HARNESS_DIR = os.environ.get("HARNESS_DIR", "/opt/me-harness")
PLAZO_S = 25
_PRENDIDA = {"1", "on", "si", "sí", "true", "vivo"}
_LEVANTAR = {"off", "no", "sigue", "seguir", "reanudar", "resume", "fin", "sacar", "saca", "levantar"}


# ── acceso al harness (reemplazable en las pruebas) ───────────────────────────────────────────────────────────────────
class _Harness:
    def __init__(self):
        if HARNESS_DIR not in sys.path:
            sys.path.insert(0, HARNESS_DIR)

    @property
    def pausa(self):
        from core import pausa
        return pausa

    @property
    def estado(self):
        from core import estado
        return estado

    def callback(self, data):
        """El despacho de los botones del harness. Devuelve el texto de la respuesta, o None si nadie lo atiende."""
        if data.startswith(("h_bv2_", "h_bhg_")):          # Frenar del boletín v2 y la higiene de inactivos (30/11/2026)
            from agents import boletin
            return boletin.callback(data, quien="leo")
        if data.startswith("h_ea_"):
            from agents import editor_auto
            return editor_auto.callback(data, quien="leo")
        if data.startswith("h_gd_"):
            from agents import guardia
            return guardia.callback(data, quien="leo")
        return None

    def guardia_activa(self):
        """¿La bandera GUARDIA está prendida? (la misma lectura que hace el harness)."""
        from core import flags
        return flags.activa("GUARDIA")

    def pesos_panel(self):
        """/pesos: {'texto': html, 'teclado': inline_keyboard} que arma el harness."""
        return _de_editor("panel_pesos")()

    def pesos_boton(self, data):
        """h_pesos:…: el harness guarda el cambio y devuelve el panel nuevo ({'texto', 'teclado', 'aviso'}) o None."""
        return _de_editor("callback_pesos")(data, quien="leo")

    def higiene_panel(self):
        """/higiene deshacer, paso 1: {'texto': html, 'teclado': inline_keyboard o None} que arma el harness (solo lee).
        HarnessSinHigiene si este harness todavía no lo trae."""
        try:
            from agents import boletin_higiene
            fn = boletin_higiene.deshacer_panel
        except (ImportError, AttributeError):
            raise HarnessSinHigiene("boletin_higiene.deshacer_panel")
        return fn()

    def pasar_etapa(self, n, desde=None):
        """h_ea_etapa:[<desde>:]<hasta> → editor_auto.pasar_etapa(hasta, por="leo"[, desde=desde]). HarnessSinEtapa si este harness
        no la trae, o (con `desde`) si su pasar_etapa no acepta ese argumento. Solo eso cuenta como «no la trae»: un error de
        ADENTRO de pasar_etapa es un error de verdad."""
        from agents import editor_auto
        try:
            fn = editor_auto.pasar_etapa
        except AttributeError:
            raise HarnessSinEtapa("pasar_etapa")
        if desde is None:
            return fn(n, por="leo")
        if not _acepta(fn, "desde"):
            raise HarnessSinEtapa("pasar_etapa(desde=)")
        return fn(n, por="leo", desde=desde)


def _acepta(fn, nombre) -> bool:
    """¿fn acepta el argumento `nombre` (o **kwargs)? Si no se puede saber, True (y el TypeError, si lo hay, es un error)."""
    import inspect
    try:
        ps = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return True
    return any(p.name == nombre or p.kind == p.VAR_KEYWORD for p in ps)


class HarnessSinEtapa(Exception):
    """El harness desplegado todavía no trae editor_auto.pasar_etapa."""


class HarnessSinPesos(Exception):
    """El harness desplegado es anterior a editor_auto v1.2 (no tiene el panel de pesos)."""


class HarnessSinHigiene(Exception):
    """El harness desplegado es anterior a boletin_higiene v1.2 (no tiene /higiene deshacer)."""


def _de_editor(nombre):
    from agents import editor_auto
    fn = getattr(editor_auto, nombre, None)
    if fn is None:
        raise HarnessSinPesos(nombre)
    return fn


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


# ── la pausa general ──────────────────────────────────────────────────────────────────────────────────────────────────
def bandera_pausa() -> bool:
    try:
        return (os.environ.get("PAUSA_GENERAL") or "").strip().lower() in _PRENDIDA
    except Exception:
        return False


def _ruta_pausa() -> str:
    return os.environ.get("PAUSA_GENERAL_PATH") or os.path.join(HARNESS_DIR, "pausa_general.flag")


def pausa_activa() -> bool:
    """La mira el bot en cada link y en cada programada: bandera prendida Y el archivo del harness puesto. No importa nada del
    harness (es barata y anda aunque el harness esté a medio desplegar). Nunca lanza."""
    try:
        return bandera_pausa() and os.path.exists(_ruta_pausa())
    except Exception:
        return False


def _teclado(pausada: bool) -> dict:
    if pausada:
        return {"inline_keyboard": [[{"text": "▶️ Reanudar todo", "callback_data": "pz_off"}]]}
    return {"inline_keyboard": [[{"text": "⏸ Pausar todo", "callback_data": "pz_on"}]]}


def _cubre() -> str:
    try:
        return html.escape(harness().pausa.texto_cubre(), quote=False)
    except Exception:
        return ""


def _texto_pausada(st: dict, recien: bool) -> str:
    t = ("⏸ <b>Pausa general puesta</b>" if recien else "⏸ <b>La pausa general ya estaba puesta</b>")
    t += " desde %s (%s)." % (html.escape(str(st.get("desde") or "?")[5:16], quote=False), html.escape(str(st.get("por") or "?"), quote=False))
    if st.get("motivo"):
        t += "\nMotivo: %s" % html.escape(str(st["motivo"])[:200], quote=False)
    t += "\nSigue puesta aunque se reinicie todo. /pausa off o el botón la sacan.\n\n" + _cubre()
    return t


async def _hilo(fn, *a, **k):
    return await asyncio.wait_for(asyncio.to_thread(fn, *a, **k), PLAZO_S)


async def cmd_pausa(update, context):
    """/pausa [motivo] pone la pausa general; /pausa off la saca."""
    msg = update.message
    args = [a for a in (getattr(context, "args", None) or [])]
    if not bandera_pausa():
        await msg.reply_text("El freno general todavía no está prendido (falta PAUSA_GENERAL=1 en el .env del bot y del harness). "
                             "Mientras tanto /STOP frena solo el bot y se pierde al reiniciar.")
        return
    try:
        p = harness().pausa
    except Exception as e:
        logger.warning("/pausa: no pude cargar core.pausa del harness: %s", e)
        await msg.reply_text("⚠️ El harness todavía no tiene el freno general (falta desplegarlo). /STOP frena solo el bot.")
        return
    try:
        if args and args[0].strip().lower() in _LEVANTAR:
            r = await _hilo(p.levantar, "leo")
            if not r.get("ok"):
                await msg.reply_text("⚠️ No pude sacar la pausa: %s" % r.get("motivo", "?"))
            elif r.get("ya_estaba"):
                await msg.reply_text("▶️ No había pausa general.", reply_markup=_teclado(False))
            else:
                await msg.reply_text("▶️ <b>Pausa general levantada.</b> Todo vuelve a correr: las colas de X y Meta retoman "
                                     "lo que no venció y los slots salteados no salen tarde.",
                                     parse_mode="HTML", reply_markup=_teclado(False))
            return
        r = await _hilo(p.poner, "leo", " ".join(args)[:200])
    except Exception as e:
        logger.warning("/pausa: %s", e)
        await msg.reply_text("⚠️ No pude tocar la pausa general (%s). Probá de nuevo; /STOP frena al menos el bot." % type(e).__name__)
        return
    if not r.get("ok"):
        await msg.reply_text("⚠️ No pude poner la pausa: %s" % r.get("motivo", "?"))
        return
    await msg.reply_text(_texto_pausada(r.get("estado") or {}, not r.get("ya_estaba")), parse_mode="HTML",
                         reply_markup=_teclado(True))


async def _responder(query, texto=None, alerta=False):
    """query.answer sin explotar: main.py ya puede haber respondido el callback (Telegram deja una sola vez)."""
    try:
        await query.answer(texto, show_alert=alerta)
    except Exception as e:
        logger.debug("answer: %s", e)


async def boton_pausa(update, context):
    """Botones pz_on / pz_off de /pausa y /estado."""
    query = update.callback_query
    if not bandera_pausa():
        await _responder(query, "El freno general no está prendido (PAUSA_GENERAL).", True)
        return
    try:
        p = harness().pausa
        if query.data == "pz_off":
            r = await _hilo(p.levantar, "leo")
            texto = "▶️ <b>Pausa general levantada.</b>" if r.get("ok") else "⚠️ No pude sacarla: %s" % html.escape(str(r.get("motivo")))
            kb = _teclado(False) if r.get("ok") else _teclado(True)
        elif query.data == "pz_on":
            r = await _hilo(p.poner, "leo", "")
            texto = _texto_pausada(r.get("estado") or {}, not r.get("ya_estaba")) if r.get("ok") else \
                "⚠️ No pude ponerla: %s" % html.escape(str(r.get("motivo")))
            kb = _teclado(bool(r.get("ok")))
        else:
            await _responder(query, "Botón desconocido.", True)
            return
    except Exception as e:
        logger.warning("boton pausa %s: %s", query.data, e)
        await _responder(query, "No pude tocar la pausa: probá de nuevo.", True)
        return
    await _responder(query)
    try:
        await query.edit_message_text(texto, parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        logger.debug("boton pausa: no pude editar: %s", e)


# ── /estado ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def cmd_estado(update, context):
    msg = update.message
    try:
        texto = await _hilo(harness().estado.texto)
    except Exception as e:
        logger.warning("/estado: %s", e)
        await msg.reply_text("⚠️ No pude armar el estado (%s). ¿El harness tiene core/estado.py?" % type(e).__name__)
        return
    kb = _teclado(pausa_activa()) if bandera_pausa() else None
    await msg.reply_text(texto, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


# ── botones del harness ───────────────────────────────────────────────────────────────────────────────────────────────
async def _avisar(query, texto):
    """Un aviso que Leo SIEMPRE ve. handle_button (main.py) ya contestó el callback al entrar y Telegram rechaza un segundo
    answer(): el error de «Frenar» se perdía en el log (hallazgo del 21/11). Va como mensaje aparte."""
    await _responder(query)
    try:
        await query.message.reply_text(texto, disable_web_page_preview=True)
    except Exception as e:
        logger.warning("boton harness: no pude avisar: %s", e)


_RE_ETAPA = re.compile(r"^h_ea_etapa:(?:(\d{1,2}):)?(\d{1,2})$")      # h_ea_etapa:<desde>:<hasta>, o el viejo h_ea_etapa:<N>
_SIN_ETAPA = "⚠️ Esta versión del harness no lo trae (falta editor_auto.pasar_etapa). No cambié la etapa."


async def _editar_con(query, linea, dejar_teclado):
    """Suma `linea` (HTML) al mensaje del botón. Con `dejar_teclado` el botón queda para reintentar; si no, se saca (un solo uso).
    Si no se puede editar (mensaje viejo, muy largo), va aparte."""
    msg = getattr(query, "message", None)
    base = (getattr(msg, "text_html", None) or "") if getattr(msg, "text", None) else ""
    teclado = getattr(msg, "reply_markup", None) if dejar_teclado else None
    nuevo = (base + "\n\n" + linea) if base else linea
    if len(nuevo) <= 4000:
        try:
            await query.edit_message_text(nuevo, parse_mode="HTML", reply_markup=teclado, disable_web_page_preview=True)
            return
        except Exception as e:
            logger.debug("etapa: no pude editar: %s", e)
    try:
        await msg.reply_text(linea, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:
        logger.warning("etapa: no pude avisar: %s", e)


_TAREAS = set()                 # resultados tardíos de pasar_etapa (si no, el recolector puede matarlos)


def _linea_etapa(r, n):
    """(línea HTML, dejar_teclado) con lo que devolvió pasar_etapa. «La etapa ya cambió» (otro la movió desde que salió el aviso)
    no se reintenta: se saca el teclado."""
    r = r or {}
    antes, despues = r.get("antes"), r.get("despues")
    if r.get("ok"):
        if antes is not None and antes == despues:
            return "ℹ️ El editor automático ya estaba en la etapa %s." % html.escape(str(despues), quote=False), False
        return "✅ Etapa %s → %s" % (html.escape(str("?" if antes is None else antes), quote=False),
                                     html.escape(str(n if despues is None else despues), quote=False)), False
    err = str(r.get("error") or "sin detalle")
    if "ya cambi" in err.lower():
        return "ℹ️ %s" % html.escape(err[:300], quote=False), False
    return "⚠️ No pasé a la etapa %d: %s" % (n, html.escape(err[:300], quote=False)), True


async def boton_etapa(query, n, desde=None) -> None:
    """h_ea_etapa:[<desde>:]<N>: pasa el editor automático a la etapa N y lo dice en el mismo mensaje: lo que devolvió el harness,
    no lo que se esperaba. Si tarda más que PLAZO_S, el hilo sigue (y puede cambiar la etapa): se dice «sigue trabajando», se saca
    el teclado (un reintento lanzaría otra llamada) y el resultado llega aparte cuando termina (revisión 1, 30/11)."""
    await _responder(query)
    h = harness()
    fut = asyncio.ensure_future(asyncio.to_thread(h.pasar_etapa, n) if desde is None
                                else asyncio.to_thread(h.pasar_etapa, n, desde))
    try:
        r = await asyncio.wait_for(asyncio.shield(fut), PLAZO_S) or {}
    except asyncio.TimeoutError:
        await _editar_con(query, "⏱ Sigue trabajando (tarda más de %d s): mirá /estado. Te aviso acá cuando termine." % PLAZO_S, False)

        async def tarde():
            try:
                linea, _t = _linea_etapa(await fut, n)
            except HarnessSinEtapa:
                linea = _SIN_ETAPA
            except Exception as e:
                linea = "⚠️ No pude pasar a la etapa %d (%s)." % (n, type(e).__name__)
            try:
                await query.message.reply_text(linea, parse_mode="HTML", disable_web_page_preview=True)
            except Exception as e:
                logger.warning("etapa: no pude mandar el resultado tardío: %s", e)
        t = asyncio.ensure_future(tarde())
        _TAREAS.add(t)
        t.add_done_callback(_TAREAS.discard)
        return
    except HarnessSinEtapa:
        await _editar_con(query, _SIN_ETAPA, True)
        return
    except Exception as e:
        logger.warning("boton etapa %s: %s", n, e)
        await _editar_con(query, "⚠️ No pude pasar a la etapa %d (%s): probá de nuevo." % (n, type(e).__name__), True)
        return
    linea, dejar = _linea_etapa(r, n)
    await _editar_con(query, linea, dejar)


async def _sacar_teclado(query):
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception as e:
        logger.debug("boton harness: no pude sacar el teclado: %s", e)


async def _contestar(query, texto):
    """Lo que contestó el harness: se saca el teclado (un solo uso) y el texto va como mensaje aparte."""
    if texto is None:
        await _avisar(query, "Este botón ya no hace nada.")
        return
    await _responder(query)
    await _sacar_teclado(query)
    try:
        await query.message.reply_text(str(texto)[:3500], disable_web_page_preview=True)
    except Exception as e:
        logger.debug("boton harness: no pude contestar: %s", e)


# Botones de la higiene del boletín que tocan el CRM contacto por contacto (sacar del boletín, devolver): con una tanda grande
# tardan más que PLAZO_S y el hilo no se puede cortar.
_LARGOS = ("h_bhg_sup:", "h_bhg_des:", "h_bhg_desult:")


async def boton_largo(query, data) -> None:
    """Un botón de _LARGOS. Si termina dentro de PLAZO_S, como cualquier otro del harness. Si no, el hilo sigue (y sigue
    cambiando cosas): se dice «sigue trabajando», se saca el teclado (otro clic no arranca otra pasada: el harness lo rechaza) y
    lo que contestó el harness llega aparte cuando termina. Nunca «No pude… probá de nuevo» mientras lo está haciendo."""
    try:
        fut = asyncio.ensure_future(asyncio.to_thread(harness().callback, data))
        listo, _sigue = await asyncio.wait({fut}, timeout=PLAZO_S)          # al vencer no corta el hilo ni lanza
        texto = fut.result() if listo else None
    except Exception as e:
        logger.warning("boton harness %s: %s", data[:20], e)
        await _avisar(query, "⚠️ No pude hacerlo ahora (%s): probá de nuevo." % type(e).__name__)
        return
    if listo:
        await _contestar(query, texto)
        return
    await _responder(query)
    await _sacar_teclado(query)
    try:
        await query.message.reply_text("⏱ Sigue trabajando (tarda más de %d s: es un pedido por contacto). No hace falta tocar de "
                                       "nuevo: te aviso acá cuando termine." % PLAZO_S, disable_web_page_preview=True)
    except Exception as e:
        logger.warning("boton harness: no pude avisar que sigue: %s", e)

    async def tarde():
        try:
            r = await fut
            linea = "Este botón ya no hace nada." if r is None else str(r)[:3500]
        except Exception as e:
            logger.warning("boton harness %s (tardío): %s", data[:20], e)
            linea = ("⚠️ No pude terminarlo (%s). Puede haber quedado a medias: mirá cómo quedó antes de repetirlo."
                     % type(e).__name__)
        try:
            await query.message.reply_text(linea, disable_web_page_preview=True)
        except Exception as e:
            logger.warning("boton harness: no pude mandar el resultado tardío: %s", e)
    t = asyncio.ensure_future(tarde())
    _TAREAS.add(t)
    t.add_done_callback(_TAREAS.discard)


async def boton_harness(query) -> None:
    """h_bv2_…, h_bhg_… y h_ea_…: le pasa el callback al harness y le dice a Leo lo que el harness contestó (no lo que se
    esperaba). Saca el teclado del mensaje para que no se toque dos veces. h_ea_etapa:<N> va a boton_etapa (edita el mismo
    mensaje) y los de _LARGOS a boton_largo (pueden tardar más que PLAZO_S)."""
    data = query.data or ""
    m = _RE_ETAPA.match(data)
    if m:
        await boton_etapa(query, int(m.group(2)), None if m.group(1) is None else int(m.group(1)))
        return
    if data.startswith(_LARGOS):
        await boton_largo(query, data)
        return
    try:
        texto = await _hilo(harness().callback, data)
    except Exception as e:
        logger.warning("boton harness %s: %s", data[:20], e)
        await _avisar(query, "⚠️ No pude hacerlo ahora (%s): probá de nuevo." % type(e).__name__)
        return
    await _contestar(query, texto)


_AVISO_GUARDIA = ("h_gd_run:", "h_gd_ok:", "h_gd_mute:")


def _teclado_sin_la_fila(query, data):
    """Un aviso de la Guardia es UNA decisión (▶️ ✅ 🔕): se saca todo el teclado. En el parte diario cada mejora tiene su fila
    (✅ ❌ 📦): se saca solo la fila tocada, para que Leo siga con las otras. None = sin teclado."""
    if data.startswith(_AVISO_GUARDIA):
        return None
    filas = getattr(getattr(getattr(query, "message", None), "reply_markup", None), "inline_keyboard", None) or ()
    quedan = [tuple(f) for f in filas if not any(getattr(b, "callback_data", None) == data for b in f)]
    if not quedan:
        return None
    from telegram import InlineKeyboardMarkup
    return InlineKeyboardMarkup(quedan)


async def boton_guardia(query) -> None:
    """h_gd_…: los botones de la Guardia (agents/guardia.callback, en un hilo con tope de tiempo). Como boton_harness: Leo ve lo
    que el harness contestó, no lo que se esperaba; el harness solo anota la decisión (un slot pedido lo corre él mismo)."""
    data = query.data or ""
    try:
        texto = await _hilo(harness().callback, data)
    except Exception as e:
        logger.warning("boton guardia %s: %s", data[:20], e)
        await _avisar(query, "⚠️ No pude hacerlo ahora (%s): probá de nuevo." % type(e).__name__)
        return
    if texto is None:
        await _avisar(query, "Este botón ya no hace nada.")
        return
    await _responder(query)
    try:
        activa = getattr(harness(), "guardia_activa", lambda: True)()
    except Exception:
        activa = True
    if activa:            # con la Guardia apagada el botón no hizo nada: el teclado queda para cuando se prenda
        try:
            await query.edit_message_reply_markup(reply_markup=_teclado_sin_la_fila(query, data))
        except Exception as e:
            logger.debug("boton guardia: no pude cambiar el teclado: %s", e)
    try:
        await query.message.reply_text(str(texto)[:3500], disable_web_page_preview=True)
    except Exception as e:
        logger.debug("boton guardia: no pude contestar: %s", e)


# ── /pesos ────────────────────────────────────────────────────────────────────────────────────────────────────────────
_SIN_PESOS = "⚠️ El harness todavía no tiene el panel de pesos (falta desplegar editor_auto v1.2). No cambié nada."


async def cmd_pesos(update, context):
    """/pesos: el panel de pesos del 🎯 y del piso del editor automático (lo arma el harness)."""
    msg = update.message
    try:
        r = await _hilo(harness().pesos_panel)
    except HarnessSinPesos as e:
        logger.warning("/pesos: harness sin %s", e)
        await msg.reply_text(_SIN_PESOS)
        return
    except Exception as e:
        logger.warning("/pesos: %s", e)
        await msg.reply_text("⚠️ No pude armar el panel de pesos (%s). Probá de nuevo." % type(e).__name__)
        return
    await msg.reply_text(r["texto"], parse_mode="HTML", reply_markup=r.get("teclado"), disable_web_page_preview=True)


async def boton_pesos(update, context):
    """Botones h_pesos:… del panel: el harness guarda el cambio; acá se avisa en una línea y se redibuja el mismo mensaje."""
    query = update.callback_query
    try:
        r = await _hilo(harness().pesos_boton, query.data or "")
    except HarnessSinPesos as e:
        logger.warning("boton pesos: harness sin %s", e)
        await _responder(query, _SIN_PESOS, True)
        return
    except Exception as e:
        logger.warning("boton pesos %s: %s", (query.data or "")[:30], e)
        await _responder(query, "No pude cambiarlo (%s): probá de nuevo." % type(e).__name__, True)
        return
    if not r:
        await _responder(query, "Este botón ya no hace nada.", True)
        return
    await _responder(query, r.get("aviso"))
    try:
        await query.edit_message_text(r["texto"], parse_mode="HTML", reply_markup=r.get("teclado"),
                                      disable_web_page_preview=True)
    except Exception as e:                       # p. ej. «message is not modified» si el botón no cambió nada
        logger.debug("boton pesos: no pude redibujar: %s", e)


# ── /higiene deshacer ─────────────────────────────────────────────────────────────────────────────────────────────────
_SIN_HIGIENE = "⚠️ El harness todavía no trae /higiene deshacer (falta desplegarlo). No toqué nada."
_USO_HIGIENE = ("🧹 /higiene deshacer — devuelve al boletín a los que sacó la higiene de inactivos. Primero te muestro cuántos son y "
                "desde cuándo; no cambia nada hasta que toques el botón.")


async def cmd_higiene(update, context):
    """/higiene deshacer, paso 1 de 2: muestra el panel que arma el harness (cuántos salieron del boletín por la higiene y desde
    cuándo, con «↩️ Devolverlos al boletín» / «✖️ No»). Acá no se cambia nada: devuelve el botón (h_bhg_des…, por boton_harness).
    El harness lo arma igual con la bandera de la higiene en 0, en dry o en 1; si no hay nadie afuera, viene sin botones."""
    msg = update.message
    args = [str(a).strip().lower() for a in (getattr(context, "args", None) or [])]
    if args[:1] != ["deshacer"]:
        await msg.reply_text(_USO_HIGIENE)
        return
    try:
        r = await _hilo(harness().higiene_panel)
    except HarnessSinHigiene as e:
        logger.warning("/higiene: harness sin %s", e)
        await msg.reply_text(_SIN_HIGIENE)
        return
    except Exception as e:
        logger.warning("/higiene: %s", e)
        await msg.reply_text("⚠️ No pude armar el panel de la higiene (%s). No toqué nada; probá de nuevo." % type(e).__name__)
        return
    await msg.reply_text(r["texto"], parse_mode="HTML", reply_markup=r.get("teclado"), disable_web_page_preview=True)


def registrar(app):
    """Registra /estado, /pausa, /pesos y /higiene. Sus botones (pz_, h_pesos) los registra ruteo_botones con botones() (B1.2);
    los de /higiene deshacer son h_bhg_…, que ya despacha handle_button → boton_harness."""
    from telegram.ext import CommandHandler
    app.add_handler(CommandHandler("estado", cmd_estado))
    app.add_handler(CommandHandler("pausa", cmd_pausa))
    app.add_handler(CommandHandler("pesos", cmd_pesos))
    app.add_handler(CommandHandler("higiene", cmd_higiene))


def botones():
    """Para ruteo_botones.TABLA (B1.2): primer prefijo → handler."""
    return {"pz_": boton_pausa, "h_pesos": boton_pesos}
