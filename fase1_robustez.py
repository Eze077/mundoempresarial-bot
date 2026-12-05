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
# de error o de «no pasó nada»), además de contestar igual que antes se manda ese texto como mensaje sin sonido. Sale tanto si
# Telegram aceptó la respuesta como si la rechazó. Los toasts (sin alerta) siguen como estaban: son confirmaciones que Leo ya
# ve por otro lado (mensaje editado, tilde, tanda nueva).
# - Destino: SOLO el privado de quien tocó (pasó el control de acceso). Si el botón está en ese privado, el aviso le responde;
#   un botón de un grupo o un canal nunca escribe ahí (revisión 1, 🔴1).
# - Sale en una tarea aparte: el botón no lo espera, no se demora el toque siguiente y cancelar el handler no lo toca (🔴3).
# - UN aviso por toque (el id del toque es único): si una rama contesta dos alertas al mismo toque, va la primera. Cada toque
#   nuevo es otro aviso. Sin ventanas de tiempo ni claves compartidas entre botones (revisión 2: la deduplicación por texto
#   dio dos 🔴 seguidos, se simplificó).
# Bandera B3_AVISO_CHAT: prendida si no está; «0» (o off/no/false) la apaga y todo queda como en el paso 0, que solo mide.
_B3_AVISO_APAGADA = {"0", "off", "no", "false", "apagado", "apagada"}
_B3_AVISO_MAX_CHARS = 1000      # las alertas de Telegram llegan a 200; el tope es por las dudas
_B3_AVISO_TIMEOUT_S = 10        # tope del envío (en su tarea: el botón no lo espera)
_b3_tareas = set()              # los envíos en curso (referencia fuerte: si no, el recolector se puede llevar la tarea)
# Valor de una clave en una URL o en un texto (`token=…`, `access_token=…`): hasta &, #, espacio o comilla.
_RE_CLAVE_EN_URL = re.compile(r"(?i)\b(access_token|token|api_key|apikey|key|secret|password|passwd|pwd|signature|sig|auth)"
                              r"=([^&#\s\"']+)")
_RE_USUARIO_EN_URL = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/?#\s:@]+:[^/?#\s@]+@")    # https://usuario:clave@host
_RE_BEARER = re.compile(r"(?i)\bbearer\s+[^\s\"',]+")
# `Authorization: Basic …` suelto o entre comillas (JSON, repr de un dict): `"Authorization": "Basic …"` (revisión 3, 🔴).
_RE_BASIC = re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?\s*basic)\s+[^\s\"',}]+")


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


def _tapar_aviso(texto):
    """log_filtro.tapar (tokens de bot y claves conocidas) + claves en URLs (`token=…`, `usuario:clave@`) y cabeceras
    `Bearer …` / `Authorization: Basic …`. El destino es el privado de quien tocó: esto es por las dudas."""
    import log_filtro
    texto = log_filtro.tapar(texto)
    texto = _RE_USUARIO_EN_URL.sub(lambda m: m.group(1) + "<oculto>@", texto)   # antes que `key=`: si no, se come el @
    texto = _RE_CLAVE_EN_URL.sub(lambda m: m.group(1) + "=<oculto>", texto)
    texto = _RE_BEARER.sub("Bearer <oculto>", texto)
    return _RE_BASIC.sub(lambda m: m.group(1) + " <oculto>", texto)


def _programar_aviso(q, texto, donde, log):
    """Agenda el aviso en una tarea aparte, al privado de quien tocó. Sincrónica y nunca lanza: el botón sigue igual aunque
    el aviso no salga."""
    envio = None
    try:
        destino = getattr(getattr(q, "from_user", None), "id", None)
        if not isinstance(destino, int):
            return
        msg = getattr(q, "message", None)
        mid = getattr(msg, "message_id", None)
        kw = {"chat_id": destino, "text": _tapar_aviso(texto)[:_B3_AVISO_MAX_CHARS], "disable_notification": True}
        if getattr(getattr(msg, "chat", None), "id", None) == destino and isinstance(mid, int):   # el botón está en el privado
            from telegram import ReplyParameters
            kw["reply_parameters"] = ReplyParameters(message_id=mid, allow_sending_without_reply=True)
        envio = _mandar_aviso(q.get_bot(), kw, donde, log)
        tarea = asyncio.get_running_loop().create_task(envio)
        envio = None                                       # ya es de la tarea
        _b3_tareas.add(tarea)
        tarea.add_done_callback(_b3_tareas.discard)
    except Exception as e:
        try:
            if envio is not None:
                envio.close()                              # no se llegó a agendar: que no quede «never awaited»
            log.info("B3 aviso al chat: no salió en callback:%s: %s", donde, type(e).__name__)
        except Exception:
            pass


async def _mandar_aviso(bot, kw, donde, log):
    """Manda el aviso con tope de tiempo. No lanza (salvo la cancelación, que se anota y sigue): así la tarea nunca deja
    una excepción sin recoger."""
    try:
        await asyncio.wait_for(bot.send_message(**kw), timeout=_B3_AVISO_TIMEOUT_S)
    except asyncio.CancelledError:
        try:
            log.info("B3 aviso al chat: cortado (el bot se está cerrando) en callback:%s", donde)
        except Exception:
            pass
        raise
    except Exception as e:
        try:
            log.info("B3 aviso al chat: no salió en callback:%s: %s", donde, type(e).__name__)
        except Exception:
            pass
        return
    try:
        log.info("B3 aviso al chat: mandado en callback:%s", donde)
    except Exception:
        pass


async def b3_esperar_avisos():
    """Espera los avisos que estén saliendo (para las pruebas)."""
    while _b3_tareas:
        await asyncio.gather(*list(_b3_tareas), return_exceptions=True)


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
    avisados = {}                                 # id del toque → ya mandó su aviso al privado (paso 1): uno por toque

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
            if b3_aviso_prendido() and qid not in avisados:
                aviso = _texto_alerta(args, kwargs)
                if aviso:
                    avisados[qid] = True
                    while len(avisados) > _B3_MAX_TOQUES:
                        avisados.pop(next(iter(avisados)))
        except Exception:
            aviso = None
        try:
            r = await original(self, *args, **kwargs)
        except Exception as e:
            log.info("B3: segunda respuesta al mismo toque en callback:%s (n=%d, alerta=%s, texto=%s): RECHAZADA %s: %s",
                     donde, n, alerta, texto, type(e).__name__, str(e)[:80])
            if aviso:
                _programar_aviso(self, aviso, donde, log)   # sincrónica, no lanza: el raise de abajo relanza lo mismo
            raise
        log.info("B3: segunda respuesta al mismo toque en callback:%s (n=%d, alerta=%s, texto=%s): aceptada",
                 donde, n, alerta, texto)
        if aviso:
            _programar_aviso(self, aviso, donde, log)
        return r

    _CODIGOS_MEDICION.add(answer.__code__)
    answer._b3_medido = True
    clase.answer = answer
    return True
