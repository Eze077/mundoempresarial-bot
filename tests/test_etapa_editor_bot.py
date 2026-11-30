# -*- coding: utf-8 -*-
"""Botón «pasar de etapa» del editor automático (h_ea_etapa:<N>, panel_bot v1.3 · 30/11/2026). Sin red ni Telegram: el harness
es de mentira. Lo que se prueba: llama pasar_etapa(N, por="leo"), edita el MISMO mensaje con lo que devolvió el harness, y con un
harness que todavía no trae la función contesta «esta versión del harness no lo trae» sin romper."""
import asyncio
import os
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import panel_bot as B  # noqa: E402


class Mensaje:
    def __init__(self, texto="🤖 <b>Editor automático</b>: 14 días sin reversiones. ¿Pasamos de etapa?"):
        self.text = "Editor automático"
        self.text_html = texto
        self.reply_markup = {"inline_keyboard": [[{"text": "▶️ Pasar a la etapa 3", "callback_data": "h_ea_etapa:3"}]]}
        self.enviados = []

    async def reply_text(self, texto, **kw):
        self.enviados.append((texto, kw))


class Consulta:
    def __init__(self, data):
        self.data = data
        self.message = Mensaje()
        self.ediciones, self.respuestas = [], []

    async def answer(self, texto=None, show_alert=False):
        self.respuestas.append(texto)

    async def edit_message_text(self, texto, **kw):
        self.ediciones.append((texto, kw))

    async def edit_message_reply_markup(self, reply_markup=None):
        self.ediciones.append(("<solo el teclado>", {"reply_markup": reply_markup}))


class HarnessFalso:
    def __init__(self, res=None, exc=None):
        self.res, self.exc, self.llamadas = res, exc, []

    def pasar_etapa(self, n):
        self.llamadas.append(n)
        if self.exc:
            raise self.exc
        return self.res

    def callback(self, data):
        raise AssertionError("h_ea_etapa no va al callback genérico")


@pytest.fixture(autouse=True)
def _limpio():
    yield
    B.set_harness(None)


def tocar(data, h):
    B.set_harness(h)
    q = Consulta(data)
    asyncio.run(B.boton_harness(q))
    return q


def test_pasa_de_etapa_y_edita_el_mismo_mensaje_sin_teclado():
    h = HarnessFalso({"ok": True, "antes": 2, "despues": 3, "error": ""})
    q = tocar("h_ea_etapa:3", h)
    assert h.llamadas == [3]
    (texto, kw), = q.ediciones
    assert texto.startswith("🤖 <b>Editor automático</b>") and texto.endswith("✅ Etapa 2 → 3")
    assert kw["reply_markup"] is None and kw["parse_mode"] == "HTML"
    assert q.message.enviados == []


def test_el_error_del_harness_se_muestra_y_el_boton_queda():
    h = HarnessFalso({"ok": False, "antes": 2, "despues": 2, "error": "faltan 120 decisiones <300>"})
    q = tocar("h_ea_etapa:3", h)
    (texto, kw), = q.ediciones
    assert "⚠️ No pasé a la etapa 3: faltan 120 decisiones &lt;300&gt;" in texto
    assert kw["reply_markup"] is q.message.reply_markup


def test_harness_sin_pasar_etapa_lo_dice_y_no_rompe():
    q = tocar("h_ea_etapa:2", HarnessFalso(exc=B.HarnessSinEtapa("pasar_etapa")))
    (texto, kw), = q.ediciones
    assert "Esta versión del harness no lo trae" in texto and kw["reply_markup"] is q.message.reply_markup


def test_harness_real_sin_la_funcion_levanta_harness_sin_etapa(monkeypatch):
    """La clase de verdad: un agents/editor_auto sin pasar_etapa (AttributeError) → HarnessSinEtapa, no un error genérico."""
    agentes = types.ModuleType("agents")
    agentes.editor_auto = types.ModuleType("agents.editor_auto")
    monkeypatch.setitem(sys.modules, "agents", agentes)
    monkeypatch.setitem(sys.modules, "agents.editor_auto", agentes.editor_auto)
    with pytest.raises(B.HarnessSinEtapa):
        B._Harness().pasar_etapa(3)
    llamadas = []
    agentes.editor_auto.pasar_etapa = lambda n, por="": llamadas.append((n, por)) or {"ok": True, "antes": 1, "despues": 2}
    assert B._Harness().pasar_etapa(2)["despues"] == 2 and llamadas == [(2, "leo")]


def test_excepcion_del_harness_avisa_y_deja_el_boton():
    q = tocar("h_ea_etapa:3", HarnessFalso(exc=RuntimeError("se cayó la base")))
    (texto, kw), = q.ediciones
    assert "No pude pasar a la etapa 3 (RuntimeError)" in texto and kw["reply_markup"] is q.message.reply_markup


def test_ya_estaba_en_esa_etapa():
    q = tocar("h_ea_etapa:3", HarnessFalso({"ok": True, "antes": 3, "despues": 3}))
    assert q.ediciones[0][0].endswith("ℹ️ El editor automático ya estaba en la etapa 3.")


def test_otros_h_ea_siguen_al_callback_generico():
    class H(HarnessFalso):
        def callback(self, data):
            return "✅ Listo: «x» sigue a publicación."
    q = tocar("h_ea_lib:42", H())
    assert q.ediciones == [("<solo el teclado>", {"reply_markup": None})] and q.message.enviados[0][0].startswith("✅ Listo")
    # un h_ea_etapa mal formado no se toma como etapa
    assert B._RE_ETAPA.match("h_ea_etapa:x") is None and B._RE_ETAPA.match("h_ea_etapa:3:1") is None
