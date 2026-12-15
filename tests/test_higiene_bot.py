# -*- coding: utf-8 -*-
"""/higiene deshacer (panel_bot v1.4 · 14/12/2026): la vuelta atrás de la higiene de inactivos del boletín, en dos pasos. Sin
red ni Telegram: el harness y los mensajes son de mentira, salvo la última prueba (integración con la copia del harness al
lado, si está y ya trae deshacer_panel; tampoco sale a la red).

Lo que se prueba: el comando solo muestra el panel que arma el harness (no ejecuta nada); sin «deshacer» explica el uso; con
un harness que todavía no lo trae avisa; los botones h_bhg_des… van al harness y se dice lo que contestó; y si devolver (o
sacar) tarda más que PLAZO_S, el bot dice que sigue trabajando y manda el resultado cuando llega, en vez de «No pude… probá
de nuevo» mientras lo está haciendo. Fechas, cantidades y números de contacto inventados."""
import asyncio
import json
import os
import subprocess
import sys
import textwrap
import threading
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import panel_bot as B  # noqa: E402

DES, DES_ULT, DES_NO = "h_bhg_des:20260105100000", "h_bhg_desult:20260105100000", "h_bhg_desno"
PANEL = {"texto": "↩️ <b>Higiene del boletín · deshacer</b>\n\nHoy hay 7 contactos afuera del boletín por la higiene: salieron el 05/01.",
         "teclado": {"inline_keyboard": [[{"text": "↩️ Devolverlos al boletín", "callback_data": DES}],
                                         [{"text": "✖️ No", "callback_data": DES_NO}]]}}
LISTO = "↩️ Listo: 7 contactos vuelven a recibir el boletín desde la próxima edición."


class Mensaje:
    def __init__(self):
        self.enviados = []

    async def reply_text(self, texto, **kw):
        self.enviados.append((texto, kw))


class Consulta:
    def __init__(self, data):
        self.data = data
        self.respuestas, self.teclados = [], []
        self.message = Mensaje()

    async def answer(self, texto=None, show_alert=False):
        self.respuestas.append((texto, show_alert))

    async def edit_message_reply_markup(self, reply_markup=None):
        self.teclados.append(reply_markup)


class HarnessFalso:
    """`panel`: lo que devuelve higiene_panel (o la excepción que lanza). `respuesta`: lo que devuelve callback (o la excepción
    que lanza). Con `lento`, callback no vuelve hasta que la prueba lo suelta (`suelta`): tarda más que cualquier plazo, sin
    depender del reloj."""

    def __init__(self, panel=PANEL, respuesta=LISTO, lento=False):
        self.panel, self.respuesta = panel, respuesta
        self.paneles, self.despachos, self.suelta = 0, [], threading.Event()
        if not lento:
            self.suelta.set()

    def higiene_panel(self):
        self.paneles += 1
        if isinstance(self.panel, Exception):
            raise self.panel
        return self.panel

    def callback(self, data):
        self.despachos.append(data)
        self.suelta.wait(20)
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return self.respuesta


@pytest.fixture(autouse=True)
def _limpio():
    yield
    B.set_harness(None)


def pedir(h, *args):
    B.set_harness(h)
    m = Mensaje()
    asyncio.run(B.cmd_higiene(types.SimpleNamespace(message=m, callback_query=None), types.SimpleNamespace(args=list(args))))
    return m


def tocar(h, data, mensajes=0):
    """Toca el botón. Cuando boton_harness vuelve, suelta al harness (si era lento) y espera a que haya `mensajes` mensajes."""
    B.set_harness(h)
    q = Consulta(data)

    async def correr():
        await B.boton_harness(q)
        q.al_volver = [t for t, _kw in q.message.enviados]
        h.suelta.set()
        for _ in range(500):
            if len(q.message.enviados) >= mensajes:
                break
            await asyncio.sleep(0.02)
    asyncio.run(correr())
    return q


# ═══ 1. el comando: paso 1 de 2, solo muestra ════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("args", [(), ("ayuda",), ("deshacelo",)])
def test_sin_deshacer_explica_el_uso_y_no_llama_al_harness(args):
    h = HarnessFalso()
    m = pedir(h, *args)
    (texto, kw), = m.enviados
    assert "/higiene deshacer" in texto and "no cambia nada hasta que toques el botón" in texto and kw == {}
    assert h.paneles == 0 and h.despachos == []


@pytest.mark.parametrize("arg", ["deshacer", "DESHACER", " Deshacer "])
def test_deshacer_muestra_el_panel_del_harness_y_no_ejecuta_nada(arg):
    h = HarnessFalso()
    m = pedir(h, arg)
    (texto, kw), = m.enviados
    assert texto == PANEL["texto"] and kw["parse_mode"] == "HTML" and kw["reply_markup"] == PANEL["teclado"]
    assert h.paneles == 1 and h.despachos == []          # sin tocar el botón no se le pide nada más al harness


def test_si_el_harness_manda_el_panel_sin_botones_el_bot_no_le_agrega_ninguno():
    """Lo decide el harness (sin nadie afuera del boletín no hay nada que devolver); el bot muestra lo que le llega."""
    h = HarnessFalso(panel={"texto": "↩️ Hoy no hay nadie afuera del boletín por la higiene: no hay nada que deshacer.",
                            "teclado": None})
    (texto, kw), = pedir(h, "deshacer").enviados
    assert "no hay nada que deshacer" in texto and kw["reply_markup"] is None and h.despachos == []


@pytest.mark.parametrize("con_modulo", [True, False])
def test_con_un_harness_que_todavia_no_lo_trae_avisa_y_no_toca_nada(monkeypatch, tmp_path, con_modulo):
    """El _Harness de verdad contra un harness viejo: sin deshacer_panel (o sin el módulo de la higiene)."""
    agentes = types.ModuleType("agents")
    monkeypatch.setitem(sys.modules, "agents", agentes)
    monkeypatch.delitem(sys.modules, "agents.boletin_higiene", raising=False)
    if con_modulo:
        viejo = types.ModuleType("agents.boletin_higiene")
        viejo.callback = lambda data, quien="leo": pytest.fail("el comando no despacha botones")
        agentes.boletin_higiene = viejo
        monkeypatch.setitem(sys.modules, "agents.boletin_higiene", viejo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(B, "HARNESS_DIR", str(tmp_path))
    (texto, kw), = pedir(B._Harness(), "deshacer").enviados
    assert texto == "⚠️ El harness todavía no trae /higiene deshacer (falta desplegarlo). No toqué nada." and kw == {}


def test_si_el_panel_falla_lo_dice():
    h = HarnessFalso(panel=RuntimeError("base bloqueada"))
    (texto, _kw), = pedir(h, "deshacer").enviados
    assert "No pude armar el panel de la higiene (RuntimeError)" in texto and "No toqué nada" in texto and h.despachos == []


def test_higiene_esta_en_la_ayuda_y_fuera_del_menu(monkeypatch):
    import comandos_menu
    assert "higiene" in [c for c, _d in comandos_menu.OCULTOS]
    assert "higiene" not in [c for _g, c, _d in comandos_menu.MENU] + [c for c, _d in comandos_menu.MENU_V2]
    for menu_v2 in ("0", "1"):
        monkeypatch.setenv("MENU_V2", menu_v2)
        assert "/higiene deshacer — " in comandos_menu.texto_ayuda()


# ═══ 2. los botones: paso 2 de 2 ═════════════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("data", [DES, DES_ULT, DES_NO])
def test_los_botones_van_al_harness_y_se_dice_lo_que_contesto(data):
    h = HarnessFalso()
    q = tocar(h, data)
    assert h.despachos == [data] and q.teclados == [None]
    assert q.message.enviados == [(LISTO, {"disable_web_page_preview": True})]


@pytest.mark.parametrize("data", [DES, DES_ULT, "h_bhg_sup:4"])
def test_si_tarda_mas_que_el_plazo_dice_que_sigue_y_el_resultado_llega_despues(monkeypatch, data):
    """Devolver (o sacar) es un pedido al CRM por contacto: con una tanda grande tarda más que PLAZO_S y el hilo no se corta.
    Antes el bot decía «No pude hacerlo ahora (TimeoutError): probá de nuevo» con el botón puesto, mientras lo hacía, y el
    resultado no llegaba nunca."""
    monkeypatch.setattr(B, "PLAZO_S", 0.1)
    h = HarnessFalso(lento=True)
    q = tocar(h, data, mensajes=2)
    textos = [t for t, _kw in q.message.enviados]
    assert q.al_volver == textos[:1] and "Sigue trabajando" in textos[0] and "te aviso acá cuando termine" in textos[0]
    assert textos[1:] == [LISTO] and not [t for t in textos if "probá de nuevo" in t or "No pude" in t]
    assert q.teclados == [None] and h.despachos == [data]              # sin teclado: no se toca dos veces; una sola llamada


def test_si_lo_lento_termina_mal_tambien_se_dice(monkeypatch):
    monkeypatch.setattr(B, "PLAZO_S", 0.1)
    h = HarnessFalso(respuesta=RuntimeError("se cortó"), lento=True)
    q = tocar(h, DES, mensajes=2)
    textos = [t for t, _kw in q.message.enviados]
    assert "Sigue trabajando" in textos[0] and "No pude terminarlo (RuntimeError)" in textos[1] and "a medias" in textos[1]
    assert q.teclados == [None]


def test_si_falla_enseguida_el_teclado_queda_para_reintentar():
    h = HarnessFalso(respuesta=RuntimeError("base bloqueada"))
    q = tocar(h, DES)
    (texto, _kw), = q.message.enviados
    assert texto == "⚠️ No pude hacerlo ahora (RuntimeError): probá de nuevo." and q.teclados == []


def test_un_boton_que_el_harness_no_atiende_lo_dice():
    q = tocar(HarnessFalso(respuesta=None), DES)
    assert q.message.enviados[0][0] == "Este botón ya no hace nada." and q.teclados == []


def test_los_demas_botones_del_harness_siguen_con_su_tope(monkeypatch):
    """Solo sacar y devolver esperan el resultado tardío: «Confirmar envío» sigue como estaba."""
    monkeypatch.setattr(B, "PLAZO_S", 0.1)
    q = tocar(HarnessFalso(lento=True), "h_bhg_ok:3", mensajes=1)
    (texto, _kw), = q.message.enviados
    assert "No pude hacerlo ahora" in texto and "probá de nuevo" in texto and q.teclados == []
    assert B._LARGOS == ("h_bhg_sup:", "h_bhg_des:", "h_bhg_desult:")


def test_callback_data_de_los_botones_entra_en_64_bytes():
    for d in (DES, DES_ULT, DES_NO):
        assert len(d.encode()) <= 64


# ═══ 3. integración con el harness real (copia al lado) ══════════════════════════════════════════════════════════════

HARNESS = os.environ.get("HARNESS_DIR_PRUEBA") or os.path.join(os.path.dirname(RAIZ_BOT), "me-harness")


def _harness_con_deshacer() -> bool:
    try:
        with open(os.path.join(HARNESS, "agents", "boletin_higiene.py"), encoding="utf-8") as f:
            return "def deshacer_panel" in f.read()
    except OSError:
        return False


@pytest.mark.skipif(not _harness_con_deshacer(), reason="no está la copia del harness con /higiene deshacer")
def test_integracion_con_el_harness_real(tmp_path):
    """El comando y los botones contra agents/boletin_higiene de verdad, sobre una base temporal con tres contactos afuera en
    dos tandas. Revisión del 14/12/2026: el panel trae los mismos botones con la bandera de la higiene en 1, en dry, en 0 o
    sin variable, y el botón ya no se niega por la bandera (antes, en 0 o en dry, contestaba «no toco nada»). La red está
    cortada: el botón llega hasta el pedido a FluentCRM, dice que no pudo y no anota a nadie."""
    script = textwrap.dedent("""
        import asyncio, json, os, sqlite3, sys, types
        import requests
        def _sin_red(*a, **k):
            raise AssertionError("esta prueba no sale a la red")
        requests.sessions.Session.request = _sin_red
        sys.path.insert(0, %(bot)r)
        import panel_bot as B
        B.HARNESS_DIR = %(harness)r
        h = B.harness()
        from agents import boletin_higiene as H
        H.asegurar_tablas()
        def sql(q, filas=None):
            c = sqlite3.connect(os.environ["HARNESS_DB"])
            try:
                r = c.executemany(q, filas).fetchall() if filas else c.execute(q).fetchall()
                c.commit()
                return r
            finally:
                c.close()
        sql("insert into boletin_higiene(contacto_id, estado, modo, suprimido_ts) values (?, 'suprimido', '1', ?)",
            [(901, "2026-01-05 10:00:00"), (902, "2026-01-05 10:00:00"), (903, "2026-01-12 10:00:00")])
        class M:
            def __init__(s): s.enviados = []
            async def reply_text(s, t, **k): s.enviados.append((t, k))
        def pedir():
            m = M()
            asyncio.run(B.cmd_higiene(types.SimpleNamespace(message=m), types.SimpleNamespace(args=["deshacer"])))
            return m.enviados[0]
        paneles, botones = {}, {}
        for valor in ("1", "dry", "0", None):
            os.environ.pop("BOLETIN_HIGIENE", None)
            if valor is not None:
                os.environ["BOLETIN_HIGIENE"] = valor
            paneles[str(valor)] = pedir()
            botones[str(valor)] = h.callback("h_bhg_des:20260112100000")
        print(json.dumps({"paneles": paneles, "botones": botones, "no": h.callback("h_bhg_desno"),
                          "filas": sql("select contacto_id, estado from boletin_higiene order by contacto_id")}))
    """) % {"bot": RAIZ_BOT, "harness": HARNESS}
    env = dict(os.environ, HARNESS_DB=str(tmp_path / "h.db"), OPENAI_API_KEY="x", HARNESS_DIR=HARNESS, PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, cwd=HARNESS, timeout=120,
                       encoding="utf-8")
    assert p.returncode == 0, p.stderr[-2000:]
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert sorted(out["paneles"]) == ["0", "1", "None", "dry"]
    for valor, (texto, kw) in out["paneles"].items():
        assert "Hoy hay 3 contactos afuera del boletín por la higiene, en 2 tandas" in texto and kw["parse_mode"] == "HTML", valor
        assert [b["callback_data"] for fila in kw["reply_markup"]["inline_keyboard"] for b in fila] == [
            "h_bhg_des:20260112100000", "h_bhg_desult:20260112100000", "h_bhg_desno"], valor
        assert "no toco nada" not in texto and "BOLETIN_HIGIENE" not in texto, valor
    for valor, texto in out["botones"].items():
        assert "No pude leer la etiqueta" in texto and "no devolví a nadie" in texto, valor      # llegó a FluentCRM (cortado)
        assert "no devuelvo a nadie" not in texto and "BOLETIN_HIGIENE" not in texto, valor       # …y no se negó por la bandera
    assert out["no"].startswith("✖️ Listo: no toqué nada")
    assert out["filas"] == [[901, "suprimido"], [902, "suprimido"], [903, "suprimido"]]
