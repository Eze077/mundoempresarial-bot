# -*- coding: utf-8 -*-
"""B3 paso 0 (3/12/2026): la medición de las respuestas repetidas a un mismo toque. Sin red, sin token."""
import asyncio
import logging
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fase1_robustez as f1  # noqa: E402


def _clase(falla_desde=None):
    """Una CallbackQuery de juguete: `answer` anota las llamadas y, desde la respuesta N, falla como Telegram."""
    class Q:
        llamadas = []

        def __init__(self, qid, data):
            self.id, self.data = qid, data

        async def answer(self, text=None, show_alert=None, **kw):
            Q.llamadas.append((self.id, text, show_alert))
            if falla_desde and sum(1 for c in Q.llamadas if c[0] == self.id) >= falla_desde:
                raise RuntimeError("Query is too old and response timeout expired or query id is invalid")
            return True
    return Q


def _log(caplog):
    return [r.getMessage() for r in caplog.records if "B3:" in r.getMessage()]


def test_la_primera_respuesta_no_anota_nada_y_pasa_igual(caplog):
    Q = _clase()
    assert f1.instalar_medicion_respuestas(Q, logging.getLogger("t_b3"))
    with caplog.at_level(logging.INFO):
        assert asyncio.run(Q("1", "h_cur_approve_123").answer()) is True
    assert Q.llamadas == [("1", None, None)] and _log(caplog) == []


def test_la_segunda_respuesta_aceptada_se_anota_con_el_prefijo_y_sin_el_id(caplog):
    Q = _clase()
    f1.instalar_medicion_respuestas(Q, logging.getLogger("t_b3"))
    q = Q("7", "h_cur_approve_23710")

    async def toque():
        await q.answer()
        return await q.answer("La nota ya no está en curado", show_alert=True)
    with caplog.at_level(logging.INFO):
        assert asyncio.run(toque()) is True
    (linea,) = _log(caplog)
    assert "callback:h_cur_approve" in linea and "alerta=True" in linea and "texto=True" in linea and "aceptada" in linea
    assert "23710" not in linea                                 # nunca el resto del callback_data


def test_la_segunda_respuesta_rechazada_se_anota_y_se_relanza_igual(caplog):
    Q = _clase(falla_desde=2)
    f1.instalar_medicion_respuestas(Q, logging.getLogger("t_b3"))
    q = Q("9", "pip_close")

    async def toque():
        await q.answer()
        await q.answer()
    with caplog.at_level(logging.INFO), pytest.raises(RuntimeError):
        asyncio.run(toque())
    (linea,) = _log(caplog)
    assert "callback:pip_close" in linea and "RECHAZADA RuntimeError" in linea and "alerta=False" in linea


def test_es_idempotente_y_toques_distintos_no_se_mezclan(caplog):
    Q = _clase()
    assert f1.instalar_medicion_respuestas(Q) is True
    assert f1.instalar_medicion_respuestas(Q) is False          # no se envuelve dos veces
    with caplog.at_level(logging.INFO):
        asyncio.run(Q("a", "x").answer())
        asyncio.run(Q("b", "x").answer())
    assert _log(caplog) == []


def test_la_memoria_de_toques_tiene_tope(monkeypatch):
    monkeypatch.setattr(f1, "_B3_MAX_TOQUES", 5)
    Q = _clase()
    f1.instalar_medicion_respuestas(Q)
    for i in range(50):
        asyncio.run(Q(str(i), "x").answer())
    nombres = Q.answer.__code__.co_freevars                         # el dict de toques vive en el cierre (por nombre:
    vistos = Q.answer.__closure__[nombres.index("vistos")].cell_contents   # desde el paso 1 hay otro dict, `avisados`)
    assert len(vistos) == 5


def test_main_instala_la_medicion_despues_del_manejador_de_errores():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"), encoding="utf-8").read()
    i = src.index("app.add_error_handler(_f1.crear_manejador_errores(")
    assert src.index("_f1.instalar_medicion_respuestas(logger=logger)") > i


def test_con_la_clase_real_de_telegram_envuelve_y_restaura(monkeypatch):
    from telegram import CallbackQuery
    monkeypatch.setattr(CallbackQuery, "answer", CallbackQuery.answer)   # monkeypatch la restaura al final
    assert f1.instalar_medicion_respuestas() is True
    assert getattr(CallbackQuery.answer, "_b3_medido", False)


# ── revisión 3 de B3 ────────────────────────────────────────────────────────────────────────────────────────────────

MUY_LARGO = "Message is too long"
VIEJA = "Bad Request: query is too old and response timeout expired or query ID is invalid"


_NS_TG = {}
# Telegram de mentira, compilado con una ruta FUERA del bot: si no, huella_error lo tomaría por «el lugar del error».
_SRC_TG = """
async def answer_callback_query(self, **kw):
    from telegram import error as tg_error
    self.llamadas.append(kw)
    if self.falla and len(self.llamadas) >= self.falla_desde:
        raise tg_error.BadRequest(self.falla)
    return True
"""
exec(compile(_SRC_TG, os.path.join(tempfile.gettempdir(), "telegram_falso_b3.py"), "exec"), _NS_TG)


class BotFalso:
    """Lo único que CallbackQuery.answer usa del bot: answer_callback_query."""
    answer_callback_query = _NS_TG["answer_callback_query"]

    def __init__(self, falla=None, falla_desde=1):
        self.llamadas, self.falla, self.falla_desde = [], falla, falla_desde


@pytest.fixture
def clase_real(monkeypatch):
    from telegram import CallbackQuery
    monkeypatch.setattr(CallbackQuery, "answer", CallbackQuery.answer)   # se restaura al final
    return CallbackQuery


def _query(data, bot):
    from telegram import CallbackQuery, User
    q = CallbackQuery(id="4242", from_user=User(id=1, first_name="x", is_bot=False), chat_instance="c", data=data)
    q.set_bot(bot)
    return q


def test_las_lineas_salen_en_info_para_que_el_auditor_no_las_tome_por_timeouts(clase_real, caplog):
    """🟡1: el auditor del harness lee los WARNING del journal del bot; el «timeout» del texto de Telegram parecía de red."""
    from telegram import error as tg_error
    f1.instalar_medicion_respuestas(logger=logging.getLogger("t_b3"))
    q = _query("pip_close", BotFalso(falla=VIEJA, falla_desde=2))

    async def toque():
        await q.answer()
        await q.answer()
    with caplog.at_level(logging.INFO), pytest.raises(tg_error.BadRequest) as e:
        asyncio.run(toque())
    assert f1.es_benigno(e.value)
    (rec,) = [r for r in caplog.records if "B3:" in r.getMessage()]
    assert rec.levelno == logging.INFO and "RECHAZADA BadRequest" in rec.getMessage()


def test_la_huella_del_manejador_de_errores_no_cambia(clase_real):
    """🟡2: un error que sale de query.answer en un handler de main.py sigue diciendo «Dónde: main.py:N»."""
    from telegram import error as tg_error
    ns = {}
    exec(compile("async def boton(q):\n    await q.answer('x' * 300, show_alert=True)\n",
                 os.path.join(os.path.dirname(os.path.abspath(f1.__file__)), "main.py"), "exec"), ns)   # misma ruta que _DIR_BOT

    def huella():
        q = _query("pip_refresh", BotFalso(falla=MUY_LARGO))
        with pytest.raises(tg_error.BadRequest) as e:
            asyncio.run(ns["boton"](q))
        return f1.huella_error(e.value)

    antes = huella()
    assert antes.startswith("BadRequest@main.py:2"), antes
    f1.instalar_medicion_respuestas(logger=logging.getLogger("t_b3"))
    assert huella() == antes


def test_ptb_real_posicionales_y_valor_de_retorno(clase_real, caplog):
    assert f1.instalar_medicion_respuestas(logger=logging.getLogger("t_b3")) is True
    bot = BotFalso()
    q = _query("h_cur_approve_123", bot)

    async def toque():
        a = await q.answer()
        b = await q.answer("La nota ya no está", True)          # posicionales: text, show_alert
        return a, b
    with caplog.at_level(logging.INFO):
        assert asyncio.run(toque()) == (True, True)
    assert bot.llamadas[1]["text"] == "La nota ya no está" and bot.llamadas[1]["show_alert"] is True
    (linea,) = [r.getMessage() for r in caplog.records if "B3:" in r.getMessage()]
    assert "alerta=True" in linea and "texto=True" in linea and "123" not in linea


def test_si_medir_falla_el_boton_contesta_igual(caplog):
    """⚪1: lo que mide va en un try: un objeto raro (un id que no se puede usar de clave) no cambia lo que hace el bot."""
    Q = _clase()
    f1.instalar_medicion_respuestas(Q, logging.getLogger("t_b3"))
    q = Q("1", "x")
    q.id = ["no", "hasheable"]
    assert asyncio.run(q.answer("hola")) is True and Q.llamadas == [(["no", "hasheable"], "hola", None)]


@pytest.mark.parametrize("donde_falla", ["prefijo", "poda"])
def test_si_medir_falla_en_la_segunda_respuesta_el_boton_contesta_una_vez(clase_real, monkeypatch, caplog, donde_falla):
    """Revisión 4 de B3 (⚪): n>1 y algo de lo que mide falla a mitad de camino: sin NameError, una sola llamada a Telegram."""
    f1.instalar_medicion_respuestas(logger=logging.getLogger("t_b3"))
    bot = BotFalso()
    q = _query("pip_close", bot)

    async def toque():
        a = await q.answer()
        if donde_falla == "prefijo":
            monkeypatch.setattr(f1, "_prefijo_toque", lambda d: 1 / 0)
        else:
            monkeypatch.setattr(f1, "_B3_MAX_TOQUES", "x")          # len(vistos) > "x": TypeError en la poda
        b = await q.answer("hola", True)
        return a, b
    with caplog.at_level(logging.DEBUG):
        assert asyncio.run(toque()) == (True, True)
    assert len(bot.llamadas) == 2 and bot.llamadas[1]["text"] == "hola" and bot.llamadas[1]["show_alert"] is True
    assert not [r for r in caplog.records if "B3:" in r.getMessage()]
