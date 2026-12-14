# -*- coding: utf-8 -*-
"""Menú de 7 entradas (MENU_V2, menu_v2.py + comandos_menu.py, 30/11/2026). Sin red ni Telegram.
Lo central: con la bandera apagada (como hoy) el menú y /help son los de siempre y /nota y /propio no contestan."""
import asyncio
import os
import re
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import comandos_menu as CM  # noqa: E402
import menu_v2 as MV  # noqa: E402


@pytest.fixture(autouse=True)
def _sin_banderas(monkeypatch):
    monkeypatch.delenv("MENU_V2", raising=False)
    monkeypatch.delenv("ENTRADAS_V2", raising=False)


class Mensaje:
    def __init__(self, texto=""):
        self.text, self.enviados = texto, []

    async def reply_text(self, texto, **kw):
        self.enviados.append(texto)


def llamadas():
    reg = []

    def hacer(nombre):
        async def h(update, context):
            reg.append((nombre, getattr(update.message, "text", None), list(getattr(context, "args", None) or [])))
        return h
    MV._DEP.update({k: hacer(k) for k in ("publicador", "link", "notamanual", "evento", "encuesta")})
    return reg


def correr(fn, *args, texto="/x", user_data=None):
    m = Mensaje(texto)
    ctx = types.SimpleNamespace(args=list(args), user_data=user_data or {})
    asyncio.run(fn(types.SimpleNamespace(message=m), ctx))
    return m


# ── bandera apagada: todo como siempre ─────────────────────────────────────────────────────────────────────────────────

def test_apagada_el_menu_es_el_de_siempre():
    assert CM.menu_telegram() == [(c, d) for _g, c, d in CM.MENU]
    t = CM.texto_ayuda()
    assert "<b>Pipeline editorial</b>" in t and "/rutina —" in t
    for solo_v2 in ("/nota —", "/propio —", "/guardados —"):
        assert solo_v2 not in t


def test_apagada_nota_y_propio_no_contestan():
    reg = llamadas()
    assert correr(MV.cmd_nota, "https://ejemplo.com/a").enviados == [] and reg == []
    assert correr(MV.cmd_propio).enviados == [] and reg == []


# ── bandera prendida ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_prendida_el_menu_son_las_7_entradas_del_plan(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    assert [c for c, _d in CM.menu_telegram()] == ["briefing", "nota", "estado", "propio", "frases", "agenda", "pausa"]
    for c, d in CM.menu_telegram():                       # límites de Telegram para set_my_commands
        assert re.fullmatch(r"[a-z0-9_]{1,32}", c) and 1 <= len(d) <= 256


def test_prendida_el_help_tiene_el_menu_y_lo_viejo_queda_fuera(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    t = CM.texto_ayuda()
    menu, fuera = t.split("<b>Fuera del menú</b>")
    assert "/nota —" in menu and "/propio evento &lt;nombre&gt;" in menu
    for viejo in ("/rutina —", "/pipeline —", "/notamanual —", "/publicador —", "/STOP —", "/jefe —"):
        assert viejo in fuera, viejo
    assert "/estado —" not in fuera and "/pausa —" not in fuera      # están en el menú: no se repiten
    assert "/guardados" not in t                                     # es de ENTRADAS_V2


def test_los_7_comandos_tienen_un_handler_registrado():
    """Cada entrada del menú nuevo tiene su CommandHandler (en main.py o en el módulo que la registra)."""
    fuentes = ""
    for f in ("main.py", "panel_bot.py", "agenda_reunion_bot.py", "menu_v2.py"):
        fuentes += open(os.path.join(RAIZ_BOT, f), encoding="utf-8").read()
    for c, _d in CM.MENU_V2:
        assert ('CommandHandler("%s"' % c) in fuentes, c
    # y todo lo que está en el menú de siempre sigue registrado (nada se borró)
    for _g, c, _d in CM.MENU:
        assert ('CommandHandler("%s"' % c) in fuentes, c


def test_nota_con_link_o_numero_propio_va_al_publicador(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    reg = llamadas()
    correr(MV.cmd_nota, "https://mundoempresarial.ar/una-nota/")
    correr(MV.cmd_nota, "42538")
    correr(MV.cmd_nota, "https://www.mundoempresarial.ar/otra/?utm_source=x")
    assert [r[0] for r in reg] == ["publicador"] * 3


def test_nota_con_link_externo_va_al_camino_del_link_con_el_texto(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    reg = llamadas()
    correr(MV.cmd_nota, "https://ejemplo.com/a", "enfocala", "en", "pymes", texto="/nota https://ejemplo.com/a enfocala en pymes")
    assert reg == [("link", "https://ejemplo.com/a enfocala en pymes", ["https://ejemplo.com/a", "enfocala", "en", "pymes"])]
    # un dominio que solo CONTIENE el nuestro no es nuestro
    reg.clear()
    correr(MV.cmd_nota, "https://mundoempresarial.ar.falso.com/x")
    assert reg[0][0] == "link"


def test_nota_en_medio_de_otro_flujo_no_carga_nada(monkeypatch):
    """Otro flujo = una pregunta que pide un link (acá, la URL de una foto): handle_link tomaría el de /nota como su
    respuesta. Con una que pide un texto, el link es una nota nueva y se carga (B1.4; el caso, en tests/test_ruteo_b1.py)."""
    monkeypatch.setenv("MENU_V2", "1")
    reg = llamadas()
    m = correr(MV.cmd_nota, "https://ejemplo.com/a", user_data={"awaiting_img_url_for": 101})
    assert reg == [] and "otro paso" in m.enviados[0]


def test_nota_sola_explica(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    reg = llamadas()
    m = correr(MV.cmd_nota)
    assert reg == [] and "/nota" in m.enviados[0]


def test_propio_delega_en_notamanual_evento_y_encuesta(monkeypatch):
    monkeypatch.setenv("MENU_V2", "1")
    reg = llamadas()
    correr(MV.cmd_propio)
    correr(MV.cmd_propio, "evento", "Día", "Pyme")
    correr(MV.cmd_propio, "Encuesta")
    assert [(r[0], r[2]) for r in reg] == [("notamanual", []), ("evento", ["Día", "Pyme"]), ("encuesta", [])]


def test_registrar_agrega_nota_y_propio():
    from telegram.ext import Application, CommandHandler
    app = Application.builder().token("1:x").build()
    MV.registrar(app, publicador=None, link=None, notamanual=None, evento=None, encuesta=None)
    hs = app.handlers[0]
    assert all(isinstance(h, CommandHandler) for h in hs)
    assert {c for h in hs for c in h.commands} == {"nota", "propio"}


def test_main_manda_el_menu_que_corresponde_y_registra_menu_v2():
    src = open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8").read()
    assert "comandos_menu.menu_telegram()" in src and "for _g, c, d in comandos_menu.MENU]" not in src
    assert "_mv2.registrar(app, publicador=cmd_publicador, link=handle_link" in src
    assert src.index("_mv2.registrar(") < src.index("_rb.registrar(app, _botones, handle_button)")
