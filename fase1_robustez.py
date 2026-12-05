# -*- coding: utf-8 -*-
"""Arreglos de robustez del bot (fase 1). Lógica pura, sin token ni red, para poder probarla.

- Manejador global de errores (no re-lanza; red transitoria en silencio; error de código: UN aviso
  por huella y por hora).
- Día de la semana de los jobs: en python-telegram-bot >= 20, run_daily(days=...) cuenta 0 = DOMINGO.
"""
import asyncio
import logging
import os
import re
import time as _time

from telegram import error as tg_error

# python-telegram-bot 21.6, JobQueue.run_daily: «0-6 correspond to sunday - saturday»
DIA_DOMINGO = 0
DIA_LUNES = 1

AVISO_ERROR_CADA_S = 3600    # un aviso por huella y por hora


# ── Descripción de un update SIN datos personales ─────────────────────────────
def describir_update(update):
    """«callback:edito_tema», «comando:briefing», «mensaje:texto»... Nunca el contenido."""
    if update is None:
        return "sin_update"
    try:
        q = getattr(update, "callback_query", None)
        if q is not None:
            m_ = re.match(r"[a-z_]+", q.data or "")   # solo el prefijo: lo demás puede traer ids/IPs
            return "callback:" + ((m_.group(0).rstrip("_")[:40]) if m_ else "?")
        m = getattr(update, "message", None) or getattr(update, "edited_message", None)
        if m is not None:
            txt = (getattr(m, "text", None) or getattr(m, "caption", None) or "")
            if txt.startswith("/"):
                return "comando:" + txt.split()[0][1:].split("@")[0][:40]
            if getattr(m, "photo", None):
                return "mensaje:foto"
            if getattr(m, "voice", None) or getattr(m, "audio", None) or getattr(m, "video", None):
                return "mensaje:audio_video"
            if getattr(m, "document", None):
                return "mensaje:documento"
            return "mensaje:link" if re.search(r"https?://", txt) else "mensaje:texto"
    except Exception:
        pass
    return "update:" + type(update).__name__


# ── Clasificación y huella de errores ─────────────────────────────────────────
_BENIGNOS = ("message is not modified", "query is too old", "query id is invalid")


def es_benigno(exc):
    """Errores de Telegram sin consecuencia (botón repetido, query vencida)."""
    if isinstance(exc, tg_error.BadRequest):
        msg = str(exc).lower()
        return any(b in msg for b in _BENIGNOS)
    return False


def _es_red_http(exc):
    """requests.Timeout/ConnectionError y los de lectura o conexión de httpx/httpcore."""
    try:
        import requests
        if isinstance(exc, (requests.Timeout, requests.ConnectionError)):
            return True
    except ImportError:
        pass
    for mod, nombres in (("httpx", ("TimeoutException", "ConnectError", "ReadError", "NetworkError")),
                         ("httpcore", ("TimeoutException", "ConnectError", "ReadError", "NetworkError"))):
        try:
            m = __import__(mod)
            clases = tuple(getattr(m, n) for n in nombres if hasattr(m, n))
            if clases and isinstance(exc, clases):
                return True
        except ImportError:
            pass
    return False


def es_transitorio(exc):
    """Red / Telegram caído / flood / otra instancia: se reintenta solo, no hay que avisar.

    OJO: en python-telegram-bot BadRequest hereda de NetworkError, pero es un error nuestro
    (p. ej. Markdown mal armado), no de red: NO es transitorio.
    """
    if isinstance(exc, tg_error.BadRequest):
        return False
    if isinstance(exc, (tg_error.NetworkError, tg_error.RetryAfter, tg_error.Conflict)):
        return True
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return True
    return _es_red_http(exc)


_DIR_BOT = os.path.dirname(os.path.abspath(__file__))


def _es_del_bot(ruta):
    ruta = os.path.abspath(ruta)
    return ruta.startswith(_DIR_BOT + os.sep) and "site-packages" not in ruta


def huella_error(exc):
    """Tipo + archivo:línea del frame más profundo que sea del bot (no de la librería).

    Para BadRequest suma ~40 caracteres del texto de Telegram sin números (distingue «can't parse
    entities» de «chat not found»). Sin otro mensaje: puede traer datos.
    """
    tb = getattr(exc, "__traceback__", None)
    lugar = ultimo = None
    while tb is not None:
        if tb.tb_frame.f_code in _CODIGOS_MEDICION:      # el envoltorio de B3 no es el lugar del error (revisión 3)
            tb = tb.tb_next
            continue
        c = tb.tb_frame.f_code.co_filename
        ultimo = f"{os.path.basename(c)}:{tb.tb_lineno}"
        if _es_del_bot(c):
            lugar = ultimo
        tb = tb.tb_next
    h = f"{type(exc).__name__}@{lugar or ultimo or '?'}"
    if isinstance(exc, tg_error.BadRequest):
        h += "|" + re.sub(r"\d+", "", str(exc))[:40].strip()
    return h


class AvisosLimitados:
    """Deja pasar un aviso por huella cada `cada_s` segundos."""

    def __init__(self, cada_s=AVISO_ERROR_CADA_S, maximo=200):
        self.cada_s = cada_s
        self.maximo = maximo
        self._ultimo = {}

    def debe_avisar(self, huella, ahora=None):
        ahora = _time.time() if ahora is None else ahora
        previo = self._ultimo.get(huella)
        if previo is not None and (ahora - previo) < self.cada_s:
            return False
        if len(self._ultimo) >= self.maximo:
            vencidas = [k for k, t in self._ultimo.items() if (ahora - t) >= self.cada_s]
            for k in vencidas:
                self._ultimo.pop(k, None)
            if len(self._ultimo) >= self.maximo:
                self._ultimo.clear()
        self._ultimo[huella] = ahora
        return True


def crear_manejador_errores(admin_id_getter, logger=None, avisos=None):
    """Devuelve la corrutina para app.add_error_handler. Nunca lanza."""
    log = logger or logging.getLogger("fase1_robustez")
    limitador = avisos if avisos is not None else AvisosLimitados()

    async def _on_error(update, context):
        try:
            exc = getattr(context, "error", None)
            donde = describir_update(update)
            job = getattr(context, "job", None)
            if job is not None and update is None:
                donde = "job:" + str(getattr(job, "name", "?"))[:40]
            if exc is None:
                log.error("Error sin excepción en %s", donde)
                return
            if es_benigno(exc):
                log.info("Error benigno de Telegram en %s: %s", donde, type(exc).__name__)
                return
            if es_transitorio(exc):
                log.warning("Error transitorio en %s: %s (sin aviso)", donde, type(exc).__name__)
                return
            huella = huella_error(exc)
            log.error("Error no controlado en %s [%s]", donde, huella, exc_info=exc)
            if limitador.debe_avisar(huella):
                admin = admin_id_getter()
                if admin and str(admin).lstrip("-").isdigit():
                    texto = ("⚠️ Error de código en el bot\n"
                             f"Qué: {type(exc).__name__}\n"
                             f"Dónde: {huella.split('@', 1)[-1]}\n"
                             f"Al procesar: {donde}\n"
                             "Detalle en el journal. Un solo aviso por error y por hora.")
                    await context.bot.send_message(chat_id=int(admin), text=texto)
        except Exception as e:  # el manejador de errores jamás puede tirar el proceso
            try:
                log.error("Falló el manejador de errores: %s", type(e).__name__)
            except Exception:
                pass

    return _on_error


# ── B3, paso 0: medir las respuestas repetidas a un mismo toque (3/12/2026) ───────────────────────────────────────────
# Telegram acepta UNA respuesta por toque (answerCallbackQuery). handle_button contesta al entrar, así que una alerta o un
# aviso que un handler manda después con query.answer(...) probablemente nunca le llega a Leo. Antes de arreglarlo (B3 del
# plan v2.0), se mide con uso real: cada SEGUNDA respuesta al mismo toque deja una línea en el journal con el prefijo del
# botón (nunca el resto del callback_data, que puede traer ids), si era alerta o texto, y si Telegram la aceptó o la rechazó.
# No cambia nada: llama a la respuesta original y devuelve o relanza lo mismo. Se busca con `grep "B3: segunda respuesta"`.
_B3_MAX_TOQUES = 1000
# El código del envoltorio de `answer`: `huella_error` lo saltea, así el aviso de un error sigue diciendo la línea de main.py
# (y dos botones distintos no comparten la huella ni el cupo de avisos). Revisión 3 de B3, 🟡2.
_CODIGOS_MEDICION = set()


def _prefijo_toque(data):
    m_ = re.match(r"[a-z_]+", data or "")
    return (m_.group(0).rstrip("_")[:40]) if m_ else "?"


# ── B3, paso 1: lo que una segunda respuesta no muestra va por mensaje (5/12/2026) ─────────────────────────────────────────
# Leo, 5/12 («1 no, 2 si»): el cartelito de una segunda respuesta no le aparece, y si un botón falla quiere enterarse con un
# mensaje en el chat, sin sonido. Así que cuando una respuesta POSTERIOR a la primera trae texto con show_alert=True (los avisos
# de error o de «no pasó nada»), además de contestar igual que antes se manda ese texto como mensaje sin sonido, respondiendo al
# mensaje del botón si todavía está. Sale tanto si Telegram aceptó la respuesta como si la rechazó. Los toasts (sin alerta)
# siguen como estaban: son confirmaciones que Leo ya ve por otro lado (mensaje editado, tilde, tanda nueva).
# Bandera B3_AVISO_CHAT: prendida si no está; «0» (o off/no/false) la apaga y todo queda como en el paso 0, que solo mide.
_B3_AVISO_APAGADA = {"0", "off", "no", "false", "apagado", "apagada"}
_B3_AVISO_MISMO_S = 60          # el mismo texto al mismo chat dentro de este lapso sale una sola vez (toques repetidos)
_B3_AVISO_MAX_CHARS = 1000      # las alertas de Telegram llegan a 200; el tope es por las dudas
_B3_AVISO_TIMEOUT_S = 10        # el botón espera el envío: que una red lenta no lo cuelgue
_b3_avisos_recientes = {}       # (chat, texto) → time.monotonic() del último envío


def b3_aviso_prendido():
    try:
        return (os.environ.get("B3_AVISO_CHAT") or "").strip().lower() not in _B3_AVISO_APAGADA
    except Exception:
        return False


def _texto_alerta(args, kwargs):
    """El texto de query.answer(text, show_alert) si es una alerta con texto (por nombre o por posición); si no, None."""
    alerta = kwargs["show_alert"] if "show_alert" in kwargs else (args[1] if len(args) > 1 else None)
    texto = kwargs["text"] if "text" in kwargs else (args[0] if args else None)
    if not alerta or texto is None:
        return None
    texto = str(texto).strip()
    return texto or None


async def _avisar_en_chat(q, texto, donde, log):
    """Manda `texto` como mensaje sin sonido al chat del botón (o al privado de quien tocó, si el mensaje no se conoce).
    Tapa secretos con log_filtro.tapar. Nunca lanza: el botón sigue igual aunque el aviso no salga."""
    try:
        msg = getattr(q, "message", None)
        chat_id = getattr(getattr(msg, "chat", None), "id", None)
        if chat_id is None:
            chat_id = getattr(getattr(q, "from_user", None), "id", None)
        if chat_id is None:
            return
        import log_filtro
        texto = log_filtro.tapar(texto)[:_B3_AVISO_MAX_CHARS]
        ahora = _time.monotonic()
        for k in [k for k, t in _b3_avisos_recientes.items() if ahora - t >= _B3_AVISO_MISMO_S]:
            _b3_avisos_recientes.pop(k, None)
        if (chat_id, texto) in _b3_avisos_recientes:
            log.info("B3 aviso al chat: repetido hace menos de %d s en callback:%s, no lo mando de nuevo", _B3_AVISO_MISMO_S, donde)
            return
        kw = {"chat_id": chat_id, "text": texto, "disable_notification": True}
        mid = getattr(msg, "message_id", None)
        if isinstance(mid, int) and getattr(msg, "chat", None) is not None:
            from telegram import ReplyParameters
            kw["reply_parameters"] = ReplyParameters(message_id=mid, allow_sending_without_reply=True)
        if getattr(msg, "is_topic_message", False) and getattr(msg, "message_thread_id", None):
            kw["message_thread_id"] = msg.message_thread_id
        await asyncio.wait_for(q.get_bot().send_message(**kw), timeout=_B3_AVISO_TIMEOUT_S)
        _b3_avisos_recientes[(chat_id, texto)] = _time.monotonic()
        log.info("B3 aviso al chat: mandado en callback:%s", donde)
    except Exception as e:
        try:
            log.info("B3 aviso al chat: no salió en callback:%s: %s", donde, type(e).__name__)
        except Exception:
            pass


def instalar_medicion_respuestas(clase=None, logger=None):
    """Envuelve `clase.answer` (por defecto telegram.CallbackQuery) para anotar las respuestas repetidas y, con B3_AVISO_CHAT
    prendida (paso 1), mandar al chat las alertas que una segunda respuesta no muestra. Idempotente."""
    if clase is None:
        from telegram import CallbackQuery as clase
    if getattr(clase.answer, "_b3_medido", False):
        return False
    original = clase.answer
    log = logger or logging.getLogger("fase1_robustez")
    vistos = {}                                   # id del toque → respuestas (orden de inserción: se poda lo más viejo)

    # En INFO (revisión 3, 🟡1): el auditor del harness lee los WARNING del journal del bot y el «timeout» del texto de Telegram
    # le parecía un timeout de red (gasto en GPT y un aviso falso a Leo). En INFO queda en el journal para el grep y nadie avisa.
    async def answer(self, *args, **kwargs):
        n = 1
        try:                                      # medir nunca cambia lo que hace el bot
            qid = getattr(self, "id", None)
            n = vistos.pop(qid, 0) + 1
            vistos[qid] = n
            while len(vistos) > _B3_MAX_TOQUES:
                vistos.pop(next(iter(vistos)))
            if n > 1:
                donde = _prefijo_toque(getattr(self, "data", None))
                alerta = bool(kwargs.get("show_alert") or (len(args) > 1 and args[1]))
                texto = bool(kwargs.get("text") or (args and args[0]))
        except Exception:
            n = 1
        if n == 1:
            return await original(self, *args, **kwargs)
        aviso = None
        try:                                      # paso 1: lo que va al chat (si algo falla acá, el botón contesta igual)
            if b3_aviso_prendido():
                aviso = _texto_alerta(args, kwargs)
        except Exception:
            aviso = None
        try:
            r = await original(self, *args, **kwargs)
        except Exception as e:
            log.info("B3: segunda respuesta al mismo toque en callback:%s (n=%d, alerta=%s, texto=%s): RECHAZADA %s: %s",
                     donde, n, alerta, texto, type(e).__name__, str(e)[:80])
            if aviso:
                await _avisar_en_chat(self, aviso, donde, log)
            raise
        log.info("B3: segunda respuesta al mismo toque en callback:%s (n=%d, alerta=%s, texto=%s): aceptada",
                 donde, n, alerta, texto)
        if aviso:
            await _avisar_en_chat(self, aviso, donde, log)
        return r

    _CODIGOS_MEDICION.add(answer.__code__)
    answer._b3_medido = True
    clase.answer = answer
    return True
