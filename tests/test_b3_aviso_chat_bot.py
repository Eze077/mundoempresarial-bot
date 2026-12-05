# -*- coding: utf-8 -*-
"""B3 paso 1 (5/12/2026, Leo: «1 no, 2 si»): una alerta que llega como SEGUNDA respuesta a un toque no se ve en Telegram, así
que además va como mensaje sin sonido al privado de quien tocó. Sin red, sin token: CallbackQuery y Message reales de
python-telegram-bot con un bot de mentira."""
import asyncio
import datetime
import logging
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fase1_robustez as f1  # noqa: E402

_NS = {}
# Telegram de mentira, compilado con una ruta FUERA del bot: si no, huella_error lo tomaría por «el lugar del error».
_SRC_TG = """
async def answer_callback_query(self, **kw):
    from telegram import error as tg_error
    self.respuestas.append(kw)
    if self.falla and len(self.respuestas) >= self.falla_desde:
        raise tg_error.BadRequest(self.falla)
    return True


async def send_message(self, **kw):
    import asyncio
    self.empezados += 1
    if self.demora:
        await asyncio.sleep(self.demora)
    if self.falla_envio:
        raise RuntimeError(self.falla_envio)
    self.mensajes.append(kw)
    return True
"""
exec(compile(_SRC_TG, os.path.join(tempfile.gettempdir(), "telegram_falso_b3_aviso.py"), "exec"), _NS)

VIEJA = "Bad Request: query is too old and response timeout expired or query ID is invalid"
MUY_LARGO = "Message is too long"
LEO = 1          # quien toca (pasó el control de acceso); su privado con el bot tiene el mismo id


class BotFalso:
    answer_callback_query = _NS["answer_callback_query"]
    send_message = _NS["send_message"]

    def __init__(self, falla=None, falla_desde=1, falla_envio=None, demora=0):
        self.respuestas, self.mensajes, self.empezados = [], [], 0
        self.falla, self.falla_desde, self.falla_envio, self.demora = falla, falla_desde, falla_envio, demora


@pytest.fixture(autouse=True)
def limpio(monkeypatch):
    """CallbackQuery.answer se restaura al final; la bandera arranca sin definir (= prendida); la memoria de avisos, vacía."""
    from telegram import CallbackQuery
    monkeypatch.setattr(CallbackQuery, "answer", CallbackQuery.answer)
    monkeypatch.delenv("B3_AVISO_CHAT", raising=False)
    monkeypatch.setattr(f1, "_b3_avisos_recientes", {}, raising=False)
    monkeypatch.setattr(f1, "_b3_tareas", set(), raising=False)
    assert f1.instalar_medicion_respuestas(logger=logging.getLogger("t_b3_aviso")) is True


def _mensaje(bot, chat_id=LEO, mid=55, tema=None, inaccesible=False):
    from telegram import Chat, InaccessibleMessage, Message
    chat = Chat(id=chat_id, type="private" if chat_id == LEO else "supergroup")
    if inaccesible:
        m = InaccessibleMessage(chat=chat, message_id=mid)
    else:
        extra = {"message_thread_id": tema, "is_topic_message": True} if tema else {}
        m = Message(message_id=mid, date=datetime.datetime(2026, 12, 5, 18, 0, tzinfo=datetime.timezone.utc), chat=chat, **extra)
    m.set_bot(bot)
    return m


def _query(data, bot, qid="4242", con_mensaje=True, **kw_mensaje):
    from telegram import CallbackQuery, User
    msg = _mensaje(bot, **kw_mensaje) if con_mensaje else None
    q = CallbackQuery(id=qid, from_user=User(id=LEO, first_name="x", is_bot=False), chat_instance="c", data=data, message=msg)
    q.set_bot(bot)
    return q


async def _esperar_avisos():
    esperar = getattr(f1, "b3_esperar_avisos", None)      # con el código de antes no existe
    if esperar:
        await esperar()


def _dos_respuestas(q, *args, **kwargs):
    """Como handle_button: contesta vacío al entrar y después la rama contesta otra vez. Espera los avisos antes de cerrar."""
    async def toque():
        try:
            a = await q.answer()
            b = await q.answer(*args, **kwargs)
            return a, b
        finally:
            await _esperar_avisos()
    return asyncio.run(toque())


def _lineas(caplog, clave="B3"):
    return [r.getMessage() for r in caplog.records if clave in r.getMessage()]


# ── lo que pidió Leo ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_una_alerta_en_la_segunda_respuesta_llega_como_mensaje_sin_sonido_respondiendo_al_boton(caplog):
    bot = BotFalso()
    q = _query("h_gsc_ok_123", bot)
    with caplog.at_level(logging.INFO):
        assert _dos_respuestas(q, "Error: el sitio no respondió", show_alert=True) == (True, True)
    assert [r["show_alert"] for r in bot.respuestas] == [None, True]        # Telegram recibe lo mismo que antes
    (m,) = bot.mensajes
    assert m["chat_id"] == LEO and m["text"] == "Error: el sitio no respondió" and m["disable_notification"] is True
    assert m["reply_parameters"].message_id == 55 and m["reply_parameters"].allow_sending_without_reply is True
    assert "message_thread_id" not in m
    assert any("B3 aviso al chat: mandado en callback:h_gsc_ok" in x for x in _lineas(caplog))
    assert not any("123" in x for x in _lineas(caplog))                     # nunca el resto del callback_data


def test_con_los_posicionales_text_y_show_alert_tambien():
    bot = BotFalso()
    assert _dos_respuestas(_query("h_cur_approve_9", bot), "La nota #9 ya no está en curado (cola).", True) == (True, True)
    assert [m["text"] for m in bot.mensajes] == ["La nota #9 ya no está en curado (cola)."]


@pytest.mark.parametrize("args,kwargs", [
    (("Aplicando el título SEO…",), {"show_alert": False}),   # toast: Leo ya ve la edición del mensaje
    (("✅ CAPA: Empresas",), {}),                              # toast sin show_alert
    ((), {"show_alert": True}),                                # alerta sin texto
    (("   ",), {"show_alert": True}),                          # texto en blanco
    ((None, True), {}),
])
def test_los_toasts_y_las_alertas_sin_texto_no_mandan_nada(args, kwargs):
    bot = BotFalso()
    _dos_respuestas(_query("h_cur_capa_1", bot), *args, **kwargs)
    assert bot.mensajes == [] and bot.empezados == 0 and len(bot.respuestas) == 2


def test_la_primera_respuesta_con_alerta_la_muestra_telegram_y_no_manda_mensaje():
    bot = BotFalso()
    q = _query("jcr_1", bot)

    async def toque():
        r = await q.answer("Guardado", show_alert=True)
        await _esperar_avisos()
        return r
    assert asyncio.run(toque()) is True
    assert bot.mensajes == [] and bot.respuestas[0]["show_alert"] is True


def test_si_telegram_rechaza_la_segunda_respuesta_el_mensaje_sale_igual_y_el_error_se_relanza(caplog):
    from telegram import error as tg_error
    bot = BotFalso(falla=VIEJA, falla_desde=2)
    q = _query("h_rw_apply_5", bot)
    with caplog.at_level(logging.INFO), pytest.raises(tg_error.BadRequest) as e:
        _dos_respuestas(q, "⚠️ No se pudo aplicar: 500", show_alert=True)
    assert f1.es_benigno(e.value)                                          # el manejador de errores lo sigue tomando igual
    assert [m["text"] for m in bot.mensajes] == ["⚠️ No se pudo aplicar: 500"]
    assert any("RECHAZADA BadRequest" in x for x in _lineas(caplog, "B3:"))


# ── a dónde va (revisión 1, 🔴1): solo al privado de quien tocó ─────────────────────────────────────────────────────────

def test_un_boton_de_un_grupo_avisa_en_el_privado_y_nunca_en_el_grupo():
    bot = BotFalso()
    _dos_respuestas(_query("h_cola_skip_4", bot, chat_id=-100555, tema=42), "No cambió nada: frenada", show_alert=True)
    (m,) = bot.mensajes
    assert m["chat_id"] == LEO and "reply_parameters" not in m and "message_thread_id" not in m


def test_sin_el_mensaje_del_boton_va_al_privado_sin_responder_a_nada():
    bot = BotFalso()
    _dos_respuestas(_query("h_wp_publish_now_3", bot, con_mensaje=False), "❌ Error: 403", show_alert=True)
    (m,) = bot.mensajes
    assert m["chat_id"] == LEO and "reply_parameters" not in m


def test_un_mensaje_inaccesible_del_privado_igual_se_responde_y_si_no_esta_sale_suelto():
    bot = BotFalso()
    _dos_respuestas(_query("h_cur_approve_1", bot, inaccesible=True, mid=77), "La nota #1 ya no está en curado.", True)
    (m,) = bot.mensajes
    assert m["chat_id"] == LEO and m["reply_parameters"].message_id == 77
    assert m["reply_parameters"].allow_sending_without_reply is True


def test_sin_quien_toco_no_manda_nada():
    from telegram import CallbackQuery, User
    bot = BotFalso()
    q = CallbackQuery(id="9", from_user=User(id=LEO, first_name="x", is_bot=False), chat_instance="c", data="x")
    q.set_bot(bot)
    object.__setattr__(q, "_frozen", False)
    q.from_user = None
    _dos_respuestas(q, "Error: x", show_alert=True)
    assert bot.mensajes == [] and len(bot.respuestas) == 2


@pytest.mark.parametrize("sucio,limpio_", [
    ("Error: https://api.telegram.org/bot" + "1234567890" + ":" + "A" * 35 + "/sendPhoto", "bot<TOKEN>"),
    ("Error: https://graph.example/v19/me/feed?access_token=EAAB" + "x" * 30 + "&fields=id", "access_token=<oculto>&"),
    ("Error 401: https://wp.example/wp-json/x?token=abc123def456", "token=<oculto>"),
    ("Error: header Authorization: Bearer abcdef1234567890xyz", "Bearer <oculto>"),
])
def test_tapa_los_secretos_antes_de_mandarlos(sucio, limpio_):
    bot = BotFalso()
    _dos_respuestas(_query("h_evt_redes_2", bot), sucio, show_alert=True)
    (m,) = bot.mensajes
    assert limpio_ in m["text"]
    assert "A" * 35 not in m["text"] and "x" * 30 not in m["text"] and "abc123def456" not in m["text"]
    assert "abcdef1234567890xyz" not in m["text"]


# ── repetidos (revisión 1, 🔴2 y 🟡2) ───────────────────────────────────────────────────────────────────────────────────

def test_el_mismo_boton_con_el_mismo_aviso_en_un_minuto_sale_una_vez(monkeypatch, caplog):
    reloj = [1000.0]
    monkeypatch.setattr(f1._time, "monotonic", lambda: reloj[0])
    bot = BotFalso()
    with caplog.at_level(logging.INFO):
        _dos_respuestas(_query("h_vent_go_1", bot, qid="a"), "Error: timeout", show_alert=True)
        reloj[0] += 30
        _dos_respuestas(_query("h_vent_go_1", bot, qid="b"), "Error: timeout", show_alert=True)   # Leo vuelve a tocar
        _dos_respuestas(_query("h_vent_go_1", bot, qid="c"), "Error: otra cosa", show_alert=True)
        reloj[0] += 31
        _dos_respuestas(_query("h_vent_go_1", bot, qid="d"), "Error: timeout", show_alert=True)
    assert [m["text"] for m in bot.mensajes] == ["Error: timeout", "Error: otra cosa", "Error: timeout"]
    assert any("el mismo botón con el mismo aviso hace menos de 60 s" in x for x in _lineas(caplog))
    assert len(bot.respuestas) == 8                                         # las respuestas a Telegram, todas como antes


def test_otro_boton_con_el_mismo_error_si_sale():
    """🔴2: publicar la #1 y pasar a borrador la #2 dan los dos «❌ Error: 403»: son dos avisos."""
    bot = BotFalso()
    _dos_respuestas(_query("h_wp_publish_now_1", bot, qid="a", mid=10), "❌ Error: 403", show_alert=True)
    _dos_respuestas(_query("h_wp_to_draft_2", bot, qid="b", mid=10), "❌ Error: 403", show_alert=True)
    _dos_respuestas(_query("h_wp_publish_now_1", bot, qid="c", mid=11), "❌ Error: 403", show_alert=True)  # otra tarjeta
    assert [m["text"] for m in bot.mensajes] == ["❌ Error: 403"] * 3


def test_dos_toques_seguidos_mientras_el_primero_sale_mandan_uno_solo():
    """🟡2: la clave se reserva antes de mandar."""
    bot = BotFalso(demora=0.2)

    async def dos_toques():
        try:
            for qid in ("a", "b"):
                q = _query("h_c1_undo_7", bot, qid=qid)
                await q.answer()
                await q.answer("No pude revertir: x", show_alert=True)
        finally:
            await f1.b3_esperar_avisos()
    asyncio.run(dos_toques())
    assert bot.empezados == 1 and [m["text"] for m in bot.mensajes] == ["No pude revertir: x"]


def test_si_no_salio_no_queda_como_repetido(monkeypatch):
    bot = BotFalso(falla_envio="Bad Gateway")
    _dos_respuestas(_query("h_c1_undo_1", bot, qid="a"), "No pude revertir: x", show_alert=True)
    bot.falla_envio = None
    _dos_respuestas(_query("h_c1_undo_1", bot, qid="b"), "No pude revertir: x", show_alert=True)
    assert [m["text"] for m in bot.mensajes] == ["No pude revertir: x"]


# ── el botón no espera el aviso (revisión 1, 🔴3 y 🟡1) ─────────────────────────────────────────────────────────────────

def test_el_boton_no_espera_el_envio():
    bot = BotFalso(demora=0.3)
    q = _query("h_gsc_ok_1", bot)

    async def toque():
        await q.answer()
        r = await q.answer("Error: x", show_alert=True)
        vio = list(bot.mensajes)                 # justo después de contestar: el aviso todavía está saliendo
        await f1.b3_esperar_avisos()
        return r, vio
    r, vio = asyncio.run(toque())
    assert r is True and vio == [] and [m["text"] for m in bot.mensajes] == ["Error: x"]


def test_cancelar_el_handler_no_corta_el_aviso_ni_cambia_la_cancelacion():
    bot = BotFalso(demora=0.2)
    q = _query("h_rw_apply_1", bot)

    async def handler():
        await q.answer()
        await q.answer("⏳ WP tarda en responder; verificá antes de reintentar.", show_alert=True)
        await asyncio.sleep(10)

    async def correr():
        t = asyncio.get_running_loop().create_task(handler())
        await asyncio.sleep(0.05)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        await f1.b3_esperar_avisos()
    asyncio.run(correr())
    assert [m["text"] for m in bot.mensajes] == ["⏳ WP tarda en responder; verificá antes de reintentar."]


@pytest.mark.parametrize("como", ["falla", "tarda"])
def test_si_el_mensaje_no_sale_el_boton_contesta_igual_y_no_lanza(monkeypatch, caplog, como):
    monkeypatch.setattr(f1, "_B3_AVISO_TIMEOUT_S", 0.05)
    bot = BotFalso(falla_envio="Forbidden: bot was blocked") if como == "falla" else BotFalso(demora=5)
    with caplog.at_level(logging.INFO):
        assert _dos_respuestas(_query("h_canalwa_ok_1", bot), "No pude anotarlo: x", show_alert=True) == (True, True)
    assert bot.mensajes == [] and len(bot.respuestas) == 2
    assert any("B3 aviso al chat: no salió en callback:h_canalwa_ok" in x for x in _lineas(caplog))


def test_la_huella_del_manejador_de_errores_sigue_en_main_py_con_el_aviso_prendido():
    """Un error que sale de la SEGUNDA respuesta en un handler de main.py sigue diciendo «Dónde: main.py:N» (revisión 3)."""
    from telegram import error as tg_error
    ns = {}
    exec(compile("async def boton(q):\n    await q.answer()\n    await q.answer('x' * 300, show_alert=True)\n",
                 os.path.join(os.path.dirname(os.path.abspath(f1.__file__)), "main.py"), "exec"), ns)
    bot = BotFalso(falla=MUY_LARGO, falla_desde=2)

    async def correr():
        try:
            await ns["boton"](_query("pip_refresh", bot))
        finally:
            await _esperar_avisos()
    with pytest.raises(tg_error.BadRequest) as e:
        asyncio.run(correr())
    assert f1.huella_error(e.value).startswith("BadRequest@main.py:3"), f1.huella_error(e.value)
    assert [m["text"] for m in bot.mensajes] == ["x" * 300]


# ── la bandera apagada: idéntico al paso 0 ──────────────────────────────────────────────────────────────────────────────

def _escenario(caplog, rechaza, qid):
    from telegram import error as tg_error
    bot = BotFalso(falla=VIEJA if rechaza else None, falla_desde=2)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        try:
            salida = _dos_respuestas(_query("h_cur_approve_77", bot, qid=qid), "La nota #77 ya no está en curado.",
                                     show_alert=True)
        except tg_error.BadRequest as e:
            salida = ("BadRequest", str(e))
    for r in bot.respuestas:                       # el id del toque cambia entre los dos escenarios; lo demás tiene que ser igual
        r.pop("callback_query_id", None)
    return salida, bot.respuestas, bot.mensajes, _lineas(caplog)


@pytest.mark.parametrize("valor", ["0", "off", " NO ", "false"])
@pytest.mark.parametrize("rechaza", [False, True])
def test_con_la_bandera_apagada_queda_como_el_paso_0(monkeypatch, caplog, valor, rechaza):
    prendida = _escenario(caplog, rechaza, qid="p")
    monkeypatch.setenv("B3_AVISO_CHAT", valor)
    monkeypatch.setattr(f1, "_b3_avisos_recientes", {}, raising=False)
    assert f1.b3_aviso_prendido() is False
    apagada = _escenario(caplog, rechaza, qid="a")
    assert apagada[2] == [] and prendida[2] != []                             # la única diferencia: el mensaje
    assert apagada[0] == prendida[0] and apagada[1] == prendida[1]            # mismo resultado y mismas respuestas
    assert apagada[3] == [x for x in prendida[3] if not x.startswith("B3 aviso al chat")]   # mismas líneas del paso 0
    assert len(apagada[3]) == 1 and apagada[3][0].startswith("B3: segunda respuesta")


@pytest.mark.parametrize("valor", [None, "", "1", "si", "cualquier cosa"])
def test_sin_definir_o_con_otro_valor_queda_prendida(monkeypatch, valor):
    if valor is None:
        monkeypatch.delenv("B3_AVISO_CHAT", raising=False)
    else:
        monkeypatch.setenv("B3_AVISO_CHAT", valor)
    assert f1.b3_aviso_prendido() is True


def test_si_armar_el_aviso_falla_el_boton_contesta_igual_una_vez(monkeypatch):
    monkeypatch.setattr(f1, "_texto_alerta", lambda a, k: 1 / 0)
    bot = BotFalso()
    assert _dos_respuestas(_query("h_cur_living_1", bot), "Error: x", show_alert=True) == (True, True)
    assert len(bot.respuestas) == 2 and bot.mensajes == []
