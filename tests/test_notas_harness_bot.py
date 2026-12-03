# -*- coding: utf-8 -*-
"""B2.1 (3/12/2026): una nota «frenada por Leo» no se mueve con ningún botón del bot. Cada lugar de main.py que le cambia la
etapa o le reescribe el content_json a un job pasa, con NOTAS_HARNESS prendida, por `broker.cambiar_nota` del harness.

Corre los handlers REALES de main.py contra una harness.db REAL en tmp (fixture `harness_real` de conftest: broker.init_db de la
copia local del harness). Telegram, WordPress y las subidas de fotos son de mentira; tg_notify está bloqueado y no se puede abrir
ningún socket hacia afuera. Por cada lugar tocado:
  (a) frenada + bandera prendida: no se mueve NADA en la base y el bot contesta «Está frenada (⛔)…»;
  (b) no frenada: prendida hace lo mismo que apagada (y lo que se espera de ese botón);
  (c) apagada: byte a byte lo mismo que el main.py de antes de B2.1 (git show de la base; sin la historia, se saltea);
  (d) un harness sin cambiar_nota (no se bajó todavía): el camino de antes, y queda anotado en el log.
Más la carrera del grupo E (Leo frena mientras se sube una foto: `rejected_reason` se conserva), «⏹ Cancelar publicador» y
los botones viejos sobre una nota que ya salió (revisión de B2.1: `desde`).

Necesita una copia del harness con broker.cambiar_nota (HARNESS_DIR_PRUEBA). En el CI del bot no hay (bajarla pide un secreto
nuevo en GitHub, lo decide Leo): el módulo entero se saltea con UN aviso a la vista (`pytest -rs`). Lo de notas_harness que no
necesita el harness está en test_notas_harness_unidad_bot.py y sí corre en el CI."""
import asyncio
import importlib.util
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import types
from datetime import datetime

import pytest
import requests

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402


def _sin_harness():
    """Por qué este módulo no puede correr acá (None si puede). Usa la misma búsqueda que el fixture harness_real (conftest), cargado
    por su ruta: con otro conftest delante (el de una revisión) el nombre «conftest» puede ser otro."""
    spec = importlib.util.spec_from_file_location("_conftest_notas_harness", os.path.join(RAIZ_BOT, "tests", "conftest.py"))
    cf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cf)
    d = cf.copia_del_harness()
    if not d:
        return ("B2.1 · las pruebas de la guarda de frenado NO corrieron: necesitan una copia del harness (HARNESS_DIR_PRUEBA) y "
                "acá no hay (en el CI del bot no la hay: bajarla pide un secreto nuevo en GitHub). Correrlas antes de desplegar: "
                "HARNESS_DIR_PRUEBA=<harness con B2.1> python -m pytest tests/test_notas_harness_bot.py -rs")
    with open(os.path.join(d, "broker.py"), encoding="utf-8") as f:
        if "def cambiar_nota(" not in f.read():
            return ("B2.1 · las pruebas de la guarda de frenado NO corrieron: la copia del harness (%s) todavía no tiene "
                    "broker.cambiar_nota. Apuntá HARNESS_DIR_PRUEBA a un harness con B2.1." % d)
    return None


_MOTIVO = _sin_harness()
if _MOTIVO:
    pytest.skip(_MOTIVO, allow_module_level=True)

BASE_B21 = "a4cebf7"          # main.py de antes de B2.1
MAL = "Diputados tratará la ley fe emergencia pyme"
BIEN = "Diputados tratará la ley de emergencia pyme"
FOTO_URL = "https://ejemplo.com.ar/foto.jpg"
CONTENT = {"title": "Inflación y año pyme: una nota de prueba", "matched_kw": ["pymes", "iva"], "card_msg_id": 77}


# ── Telegram, WordPress y el curador, de mentira ─────────────────────────────────────────────────────────────────────────

def _kb(markup):
    if markup is None:
        return None
    if hasattr(markup, "to_dict"):
        return markup.to_dict()
    return markup


class Foto:
    async def get_file(self, **kw):
        return types.SimpleNamespace(file_path="https://telegram.invalid/archivo/foto.jpg")


class Msg:
    def __init__(self, mundo, text="tarjeta", message_id=50):
        self.mundo, self.text, self.text_html, self.message_id, self.chat_id = mundo, text, text, message_id, 1
        self.chat = types.SimpleNamespace(id=1, type="private")
        self.photo = [Foto()]
        self.from_user = types.SimpleNamespace(id=1)

    async def reply_text(self, t, **kw):
        self.mundo.salida.append(t)
        return Msg(self.mundo, t, self.message_id + 1)

    async def edit_text(self, t, **kw):
        self.mundo.salida.append(t)
        return self

    async def delete(self):
        self.mundo.salida.append("(borró la tarjeta)")

    async def edit_reply_markup(self, reply_markup=None, **kw):
        self.mundo.teclados.append(_kb(reply_markup))


class Query:
    def __init__(self, mundo, data):
        self.mundo, self.data, self.message = mundo, data, Msg(mundo)
        self.from_user = types.SimpleNamespace(id=1)

    async def answer(self, text=None, show_alert=False, **kw):
        if text:
            self.mundo.respuestas.append(text)

    async def edit_message_text(self, text, **kw):
        self.mundo.salida.append(text)

    async def edit_message_reply_markup(self, reply_markup=None, **kw):
        self.mundo.teclados.append(_kb(reply_markup))


class Bot:
    def __init__(self, mundo):
        self.mundo = mundo

    async def send_message(self, chat_id=None, text=None, **kw):
        self.mundo.salida.append(text)
        return Msg(self.mundo, text, 200)

    async def delete_message(self, chat_id=None, message_id=None, **kw):
        self.mundo.borrados.append(message_id)

    async def edit_message_reply_markup(self, chat_id=None, message_id=None, reply_markup=None, **kw):
        self.mundo.teclados.append(_kb(reply_markup))

    async def edit_message_text(self, text=None, chat_id=None, message_id=None, **kw):
        self.mundo.salida.append(text)


class Mundo:
    """Lo que el bot ve afuera en UNA corrida: Telegram, WordPress, las subidas y el curador."""

    def __init__(self, fotos):
        self.salida, self.teclados, self.respuestas, self.borrados = [], [], [], []
        self.red, self.llamadas = [], []
        self.subidas, self.al_subir, self.devuelto = 0, None, None
        self.approve_no_rechaza = False
        self.fotos = fotos
        self.user_data = {}
        self.ctx = types.SimpleNamespace(user_data=self.user_data, bot=Bot(self), bot_data={})

    def _quien(self):
        return {"effective_user": types.SimpleNamespace(id=1), "effective_chat": types.SimpleNamespace(id=1)}

    def boton(self, data):
        return types.SimpleNamespace(callback_query=Query(self, data), message=None, **self._quien())

    def texto(self, t):
        return types.SimpleNamespace(message=Msg(self, t, 60), callback_query=None, **self._quien())

    # las subidas de fotos a WordPress (main.upload_image, upload_image_bytes y agents.publicador.upload_image)
    def subir(self, *a, **k):
        self.subidas += 1
        if self.al_subir:
            self.al_subir()           # la carrera: Leo frena mientras sube
        return 9000 + self.subidas

    def get(self, url, *a, **k):
        self.red.append(("get", url))
        return types.SimpleNamespace(content=b"JPG", ok=True, status_code=200, json=lambda: [])

    def delete(self, url, *a, **k):
        self.red.append(("delete", url))
        return types.SimpleNamespace(ok=True, status_code=200)

    def estado(self):
        return {"salida": self.salida, "teclados": self.teclados, "respuestas": self.respuestas, "borrados": self.borrados,
                "red": self.red, "llamadas": self.llamadas, "subidas": self.subidas, "devuelto": self.devuelto}


def _agentes(mundo):
    """agents.* de mentira (el curador real es del harness; acá alcanza con lo que el bot llama). `approve` hace lo que hace el
    de verdad con la nota y sus ecos (a 'cola' y cada eco rechazado con broker.reject_job y motivo eco_de:<id>): el de verdad se
    prueba en el harness (tests/test_cambiar_nota.py)."""
    def approve(job_id, instructions="", **k):
        b = sys.modules["broker"]
        mundo.llamadas.append(("approve", job_id))
        b.update_stage(job_id, "cola", approved_by="leo")
        if mundo.approve_no_rechaza:      # el try de approve se tragó el rechazo (base ocupada): sigue y devuelve True
            return True
        for eid in b.get_content(b.get_job(job_id)).get("similar_job_ids") or []:
            b.reject_job(int(eid), "eco_de:%d" % job_id)
        return True

    cur = types.ModuleType("agents.curador")
    cur.build_card_keyboard = lambda jid, st, *a, **k: {"inline_keyboard": [[{
        "text": json.dumps(st, sort_keys=True, ensure_ascii=False), "callback_data": "h_cur_more:%s" % jid}]]}
    cur.approve = approve
    cur.run_briefing_single = lambda j, *a, **k: mundo.llamadas.append(("briefing", j))
    pub = types.ModuleType("agents.publicador")
    pub.upload_image = mundo.subir
    lu = types.ModuleType("agents.living_update")
    lu.fuentes_de_ln = lambda ln: []
    lu.evaluar_y_corregir = lambda *a, **k: None
    ag = types.ModuleType("agents")
    ag.__path__ = []            # paquete vacío: `from agents import ingesta` (embeddings del ruteo) falla y el broker sigue
    ag.curador, ag.publicador, ag.living_update = cur, pub, lu
    return {"agents": ag, "agents.curador": cur, "agents.publicador": pub, "agents.living_update": lu}


# ── main.py: el de ahora y el de antes ───────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def main_mod(monkeypatch):
    for k in ("TELEGRAM_TOKEN", "WP_USER", "WP_PASS"):
        monkeypatch.setenv(k, "falso")
    import main as m
    return m


_ANTES = {}


@pytest.fixture
def main_antes(main_mod, monkeypatch):
    """El main.py de antes de B2.1 (git show de la base), cargado aparte. Sin la historia de git (CI con clon corto), se saltea."""
    if "m" not in _ANTES:
        _ANTES["m"] = None
        try:
            src = subprocess.run(["git", "-C", RAIZ_BOT, "show", BASE_B21 + ":main.py"], capture_output=True,
                                 check=True, timeout=60).stdout
        except Exception:
            src = None
        if src:
            ruta = os.path.join(tempfile.mkdtemp(prefix="main-antes-b21-"), "main_antes_b21.py")
            with open(ruta, "wb") as f:
                f.write(src)
            spec = importlib.util.spec_from_file_location("main_antes_b21", ruta)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _ANTES["m"] = mod
    if _ANTES["m"] is None:
        pytest.skip("no está el main.py de antes de B2.1 (git show %s)" % BASE_B21)
    return _ANTES["m"]


@pytest.fixture
def bot(main_mod, harness_real, monkeypatch, tmp_path):
    return types.SimpleNamespace(m=main_mod, h=harness_real, mp=monkeypatch, tmp=tmp_path, n=[0])


def _correr(bot, caso, *, prendida, m=None, frenar=False, al_subir=None, broker_nh=None):
    """Una corrida del caso sobre una base NUEVA (así dos corridas tienen los mismos ids)."""
    m, h, mp = m or bot.m, bot.h, bot.mp
    h.nueva_base()
    if prendida:
        mp.setenv("NOTAS_HARNESS", "1")
    else:
        mp.delenv("NOTAS_HARNESS", raising=False)
    mp.setattr(nh, "_BROKER", broker_nh or h.broker)
    bot.n[0] += 1
    mundo = Mundo(str(bot.tmp / ("fotos-%d" % bot.n[0])))
    for k, v in _agentes(mundo).items():
        mp.setitem(sys.modules, k, v)
    mp.setattr(requests, "get", mundo.get)
    mp.setattr(requests, "delete", mundo.delete)
    mp.setattr(m, "_pausado", lambda: False)
    mp.setattr(m, "ADMIN_CHAT_ID", "1")
    mp.setattr(m, "_FOTOS_ORIG", mundo.fotos)
    mp.setattr(m, "upload_image", mundo.subir)
    mp.setattr(m, "upload_image_bytes", mundo.subir)
    mp.setattr(m, "_ortografia_cambios", lambda t: [{"de": "fe", "a": "de"}] if " fe " in t else [])
    jid = h.nota(caso.etapa, json.loads(json.dumps(caso.content)))
    if caso.antes:
        caso.antes(h, jid, mundo)
    if frenar:
        h.frenar(jid)
    if al_subir:
        mundo.al_subir = lambda: al_subir(jid)
    antes = h.foto_db()
    asyncio.run(caso.correr(m, jid, mundo))
    r = types.SimpleNamespace(jid=jid, antes=antes, despues=h.foto_db(), mundo=mundo, fila=h.fila(jid), content=h.content(jid))
    for t in mundo.salida + mundo.respuestas:     # un error tragado por el handler también es una falla
        assert not re.match(r"(❌|⚠️) Error|Error interno", str(t or "")), t
    return r


# ── los lugares tocados ─────────────────────────────────────────────────────────────────────────────────────────────────

class Caso:
    def __init__(self, nombre, etapa, correr, efecto, content=None, antes=None):
        self.nombre, self.etapa, self.correr, self.efecto, self.antes = nombre, etapa, correr, efecto, antes
        self.content = dict(CONTENT) if content is None else content

    def __repr__(self):
        return self.nombre


def boton(data, user_data=None):
    async def _c(m, jid, mundo):
        mundo.user_data.update(user_data(jid) if user_data else {})
        await m.handle_button(mundo.boton(data.format(j=jid)), mundo.ctx)
    return _c


def texto(clave, t, extra=None):
    async def _c(m, jid, mundo):
        mundo.user_data[clave] = jid
        mundo.user_data.update(extra or {})
        await m.handle_link(mundo.texto(t), mundo.ctx)
    return _c


def foto(clave):
    async def _c(m, jid, mundo):
        mundo.user_data[clave] = jid
        await m.handle_photo_message(mundo.texto(""), mundo.ctx)
    return _c


def edito(data):
    async def _c(m, jid, mundo):
        await m.handle_edito_button(mundo.boton(data.format(j=jid)), mundo.ctx)
    return _c


async def _orto(m, jid, mundo):
    mundo.devuelto = await m._titulo_orto_revisar(mundo.texto(MAL), jid, MAL)


def _original(h, jid, mundo):
    """El original de la foto, para que «🎨 marca de agua» la rehaga (_foto_rehacer)."""
    os.makedirs(mundo.fotos, exist_ok=True)
    with open(os.path.join(mundo.fotos, "%d.bin" % jid), "wb") as f:
        f.write(b"JPG")


def _ecos(h, jid, mundo):
    """Dos ecos de la nota (para 🔀 Consolidar)."""
    e1 = h.nota("curado", {"title": "Eco uno"}, url="https://otro.com.ar/eco-uno")
    e2 = h.nota("curado", {"title": "Eco dos"}, url="https://tercero.com.ar/eco-dos")
    h.broker.guardar_en_content(jid, "similar_job_ids", [e1, e2])


def _peso(h, kw):
    return h.broker.get_keyword_weight(kw)


PANEL = {"awaiting_kw_panel_msg_id": 70, "awaiting_kw_panel_chat_id": 1, "awaiting_kw_prompt_msg_id": 71}
PANEL_COLA = {"awaiting_cola_kw_panel_msg_id": 70, "awaiting_cola_kw_panel_chat_id": 1, "awaiting_cola_kw_prompt_msg_id": 71}
ANIO = datetime.now().year

CASOS = [
    # grupo E · handle_link (texto)
    Caso("brief_prog", "curado", texto("awaiting_brief_prog_for", "30/05 18:30"),
         lambda r, h: r.content["pub_dest_override"] == "fecha" and r.content["pub_date_override"] == "%d-05-30T18:30:00" % ANIO),
    Caso("cola_kw_texto", "cola", texto("awaiting_cola_kw_for", "Ganancias, pymes", PANEL_COLA),
         lambda r, h: r.content["matched_kw"] == ["pymes", "iva", "ganancias"] and _peso(h, "ganancias") > 0),
    Caso("kw_texto", "curado", texto("awaiting_kw_for", "Ganancias, pymes", PANEL),
         lambda r, h: r.content["matched_kw"] == ["pymes", "iva", "ganancias"] and _peso(h, "ganancias") > 0),
    Caso("tags_texto", "curado", texto("awaiting_tags_for", "Pymes, IVA"),
         lambda r, h: r.content["tags"] == ["Pymes", "IVA"]),
    Caso("wm_foto_url", "curado", texto("awaiting_wm_foto_for", FOTO_URL),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "curado"),
    # grupo E · handle_photo_message
    Caso("wm_foto", "curado", foto("awaiting_wm_foto_for"),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "curado"),
    Caso("img_url_foto", "sin_imagen", foto("awaiting_img_url_for"),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "publicacion"),
    # grupo A · botones de foto (el aviso «Publicada con el logo de ME» los sigue usando)
    Caso("img_wpid", "sin_imagen", boton("h_img_wpid:{j}:77"),
         lambda r, h: r.content["image_id_override"] == 77 and r.fila["stage"] == "publicacion"),
    Caso("img_use", "sin_imagen", boton("h_img_use:{j}", lambda j: {"pending_img_url_%d" % j: FOTO_URL}),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "publicacion"),
    # grupo E · tarjeta de la cola
    Caso("cola_portada", "cola", boton("h_cola_portada:{j}"), lambda r, h: r.content["portada"] is True),
    Caso("cola_formato", "cola", boton("h_cola_formato:{j}"), lambda r, h: r.content["formato"] == "continua"),
    Caso("cola_setcat", "cola", boton("h_cola_setcat:{j}:94"), lambda r, h: r.content["category_ids"] == [94]),
    Caso("cola_kw_rm", "cola", boton("h_cola_kw_rm:{j}:pymes"), lambda r, h: r.content["matched_kw"] == ["iva"]),
    Caso("cola_kw_del", "cola", boton("h_cola_kw_del:{j}:pymes"),
         lambda r, h: r.content["matched_kw"] == ["iva"] and _peso(h, "pymes") == -1.0),
    # grupo B · cancelar desde pendientes
    Caso("cola_cancel_job", "redaccion", boton("h_cola_cancel_job:{j}"), lambda r, h: r.fila["stage"] == "rejected"),
    # nutrición → briefing
    Caso("nut_rebrief", "nutrir", boton("h_nut_rebrief:{j}"),
         lambda r, h: r.fila["stage"] == "curado" and "living_note_id" not in r.content
         and ("briefing", r.jid) in r.mundo.llamadas,
         content=dict(CONTENT, living_note_id=12)),
    # grupo E · tarjeta del briefing (h_cur_)
    Caso("cur_setdest_auto", "curado", boton("h_cur_setdest:{j}:auto"),
         lambda r, h: "pub_dest_override" not in r.content and "pub_date_override" not in r.content,
         content=dict(CONTENT, pub_dest_override="fecha", pub_date_override="2026-12-24T10:00:00")),
    Caso("cur_setdest_finde", "curado", boton("h_cur_setdest:{j}:finde"),
         lambda r, h: r.content["pub_dest_override"] == "finde" and "pub_date_override" not in r.content,
         content=dict(CONTENT, pub_date_override="2026-12-24T10:00:00")),
    Caso("cur_like", "curado", boton("h_cur_like:{j}"), lambda r, h: r.content["liked"] is True),
    Caso("cur_dislike", "curado", boton("h_cur_dislike:{j}"), lambda r, h: r.content["liked"] is False),
    Caso("cur_portada", "curado", boton("h_cur_portada:{j}"), lambda r, h: r.content["portada"] is True),
    Caso("cur_formato", "curado", boton("h_cur_formato:{j}"), lambda r, h: r.content["formato"] == "desplegable"),
    Caso("cur_setliving_cot", "curado", boton("h_cur_setliving:{j}:cot_blue"),
         lambda r, h: r.content["living_note_id"] == "cot:blue" and r.fila["stage"] == "nutrir"),
    Caso("cur_setliving_ln", "curado", boton("h_cur_setliving:{j}:5"), lambda r, h: r.content["living_note_id"] == 5),
    Caso("cur_capa", "curado", boton("h_cur_capa:{j}:3"), lambda r, h: r.content["hilo"] == 3 and r.fila["hilo"] == 3),
    Caso("cur_wm", "curado", boton("h_cur_wm:{j}"),
         lambda r, h: r.content["sin_watermark"] is True and r.content["image_id_override"] == 9001
         and any(v == "delete" and "/media/500" in u for v, u in r.mundo.red),
         content=dict(CONTENT, image_id_override=500), antes=_original),
    Caso("cur_setcat", "curado", boton("h_cur_setcat:{j}:94"), lambda r, h: r.content["category_ids"] == [94]),
    Caso("cur_fmt", "curado", boton("h_cur_fmt:{j}:continua"), lambda r, h: r.content["formato"] == "continua"),
    Caso("cur_kw_rm", "curado", boton("h_cur_kw_rm:{j}:pymes"), lambda r, h: r.content["matched_kw"] == ["iva"]),
    Caso("cur_kw_del", "curado", boton("h_cur_kw_del:{j}:pymes"),
         lambda r, h: r.content["matched_kw"] == ["iva"] and _peso(h, "pymes") == -1.0),
    # grupo B · 🔀 Consolidar (los ecos los rechaza approve, con motivo)
    Caso("cur_consolidar", "curado", boton("h_cur_consolidar:{j}"),
         lambda r, h: r.fila["stage"] == "cola"
         and r.content["multi_source_urls"] == ["https://otro.com.ar/eco-uno", "https://tercero.com.ar/eco-dos"]
         and all(h.fila(e)["stage"] == "rejected" and h.content(e)["rejected_reason"] == "eco_de:%d" % r.jid
                 for e in r.content["similar_job_ids"]),
         antes=_ecos),
    # grupos B y C · /edito, descubrimientos
    Caso("edito_discok", "descubrimiento", edito("edito_discok_{j}_0"), lambda r, h: r.fila["stage"] == "curado"),
    Caso("edito_discdel", "descubrimiento", edito("edito_discdel_{j}_0"),
         lambda r, h: r.fila["stage"] == "rejected" and r.content["rejected_reason"] == "descartado_leo"),
    # corrector del título
    Caso("titulo_orto", "curado", _orto,
         lambda r, h: r.content["orto_titulo"] == {"de": MAL, "a": BIEN} and r.mundo.devuelto is True),
]


# ── normalizar para comparar ────────────────────────────────────────────────────────────────────────────────────────────

_FECHA = re.compile(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(\.\d+)?([+-]\d\d:\d\d|Z)?")


def _forma(v):
    """Una fecha de «ahora» cambia de una corrida a otra: queda su forma (dígitos en 0), que sí tiene que ser la misma."""
    return re.sub(r"\d", "0", v) if isinstance(v, str) and _FECHA.fullmatch(v) else v


def _byte_a_byte(foto):
    return {t: [tuple(_forma(v) for v in fila) for fila in filas] for t, filas in foto.items()}


def _sin_updated_at(h, foto):
    """La API nueva siempre pone updated_at (isoformat) y escribe el content con ensure_ascii=False: para comparar prendida con
    apagada, el content va parseado y updated_at no cuenta."""
    c = sqlite3.connect(h.db)
    try:
        cols = {t: [r[1] for r in c.execute('PRAGMA table_info("%s")' % t)] for t in foto}
    finally:
        c.close()
    out = {}
    for t, filas in foto.items():
        out[t] = []
        for fila in filas:
            d = dict(zip(cols[t], fila))
            if t == "jobs":
                d.pop("updated_at", None)
                d["content_json"] = json.loads(d["content_json"] or "{}")
            out[t].append({k: _forma(v) for k, v in d.items()})
    return out


# ── (a) frenada: no se mueve nada ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("caso", CASOS, ids=repr)
def test_una_frenada_no_se_mueve_y_el_bot_lo_dice(bot, caso):
    r = _correr(bot, caso, prendida=True, frenar=True)
    assert r.despues == r.antes                                          # ninguna tabla, ninguna fila
    assert bot.h.broker.fue_frenado(r.jid) is True
    assert nh.FRENADA in r.mundo.salida, r.mundo.salida
    assert nh.FRENADA == "Está frenada (⛔). Si querés que salga, mandame de nuevo el link"
    assert not any(c[0] in ("approve", "briefing") for c in r.mundo.llamadas)


# ── (b) no frenada: prendida hace lo mismo que apagada ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("caso", CASOS, ids=repr)
def test_una_no_frenada_prendida_hace_lo_mismo_que_apagada(bot, caso):
    apagada = _correr(bot, caso, prendida=False)
    assert caso.efecto(apagada, bot.h), (apagada.fila, apagada.content)
    foto_apagada = _sin_updated_at(bot.h, apagada.despues)
    prendida = _correr(bot, caso, prendida=True)
    assert caso.efecto(prendida, bot.h), (prendida.fila, prendida.content)
    assert prendida.jid == apagada.jid
    assert _sin_updated_at(bot.h, prendida.despues) == foto_apagada
    assert prendida.mundo.estado() == apagada.mundo.estado()
    assert nh.FRENADA not in prendida.mundo.salida


# ── (c) apagada: byte a byte lo de antes ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("caso", CASOS, ids=repr)
def test_apagada_es_byte_a_byte_el_main_de_antes(main_antes, bot, caso):
    antes = _correr(bot, caso, prendida=False, m=main_antes)
    ahora = _correr(bot, caso, prendida=False)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)     # content_json crudo incluido
    assert ahora.mundo.estado() == antes.mundo.estado()


@pytest.mark.parametrize("caso", [c for c in CASOS if c.nombre in ("cur_wm", "img_use", "edito_discdel", "cola_kw_del")],
                         ids=repr)
def test_apagada_sobre_una_frenada_hace_lo_de_antes(main_antes, bot, caso):
    """Con la bandera apagada la frenada se sigue moviendo como hoy (lo que B2.1 cierra al prenderla): igual que el main viejo."""
    antes = _correr(bot, caso, prendida=False, m=main_antes, frenar=True)
    ahora = _correr(bot, caso, prendida=False, frenar=True)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)
    assert ahora.mundo.estado() == antes.mundo.estado()
    assert nh.FRENADA not in ahora.mundo.salida


# ── (d) harness sin cambiar_nota: el camino de antes y queda en el log ─────────────────────────────────────────────────

@pytest.mark.parametrize("caso", CASOS, ids=repr)
def test_harness_sin_cambiar_nota_cae_al_camino_de_antes_y_lo_anota(bot, caso, caplog):
    sin = types.ModuleType("broker_sin_cambiar_nota")
    sin.__dict__.update({k: v for k, v in vars(bot.h.broker).items() if k != "cambiar_nota"})
    apagada = _correr(bot, caso, prendida=False)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        viejo = _correr(bot, caso, prendida=True, broker_nh=sin)
    assert _byte_a_byte(viejo.despues) == _byte_a_byte(apagada.despues)
    assert viejo.mundo.estado() == apagada.mundo.estado()
    assert any("no tiene broker.cambiar_nota" in x.getMessage() for x in caplog.records if x.name == "notas_harness")


# ── la carrera del grupo E: Leo frena mientras se sube la foto ──────────────────────────────────────────────────────────

CARRERA = [c for c in CASOS if c.nombre in ("wm_foto_url", "wm_foto", "img_url_foto", "img_use", "cur_wm")]


@pytest.mark.parametrize("caso", CARRERA, ids=repr)
def test_la_carrera_del_grupo_E_conserva_el_frenado(bot, caso):
    h = bot.h
    r = _correr(bot, caso, prendida=True, al_subir=h.frenar)
    assert r.mundo.subidas == 1                                          # la foto se subió (queda suelta en WordPress)
    assert h.broker.fue_frenado(r.jid) is True
    assert r.fila["stage"] == "rejected" and r.content["rejected_reason"] == "frenado_por_leo"
    assert r.content.get("image_id_override") == caso.content.get("image_id_override")   # no se guardó la nueva
    assert not any(v == "delete" for v, _ in r.mundo.red)                # ni se borró la vieja
    assert nh.FRENADA in r.mundo.salida


@pytest.mark.parametrize("caso", CARRERA, ids=repr)
def test_la_carrera_con_la_bandera_apagada_es_el_bug_de_hoy(bot, caso):
    """Lo que B2.1 cierra: apagada, la escritura de después de la subida destraba la nota (borra el motivo con la copia vieja,
    o la manda a 'publicacion')."""
    r = _correr(bot, caso, prendida=False, al_subir=bot.h.frenar)
    assert bot.h.broker.fue_frenado(r.jid) is False
    assert r.content["image_id_override"] == 9001


# ── ⏹ Cancelar publicador (grupo C) ────────────────────────────────────────────────────────────────────────────────────

def _stop_pub(bot, prendida, durante=None):
    h = bot.h
    caso = Caso("stop_pub", "publicacion", boton("h_cola_stop_pub", lambda j: {"cola_msg_ids": [40, 41]}), None)

    def _otras(h, jid, mundo):
        ids = {"pub2": h.nota("publicacion", {"title": "Otra"}, url="https://medio.com.ar/otra"),
               "cola": h.nota("cola", {"title": "En cola"}, url="https://medio.com.ar/cola"),
               "frenada": h.nota("redaccion", {"title": "Frenada"}, url="https://medio.com.ar/frenada"),
               "done": h.nota("done", {"title": "Salió"}, url="https://medio.com.ar/salio")}
        h.frenar(ids["frenada"])
        mundo.ids = ids
    caso.antes = _otras
    if durante:
        real = h.broker.cambiar_nota

        def _con_carrera(job_id, **kw):
            durante(h, job_id)
            return real(job_id, **kw)
        bot.mp.setattr(h.broker, "cambiar_nota", _con_carrera)
    return _correr(bot, caso, prendida=prendida)


def test_cancelar_publicador_devuelve_a_cola_lo_que_esta_en_publicacion(bot):
    apagada = _stop_pub(bot, False)
    prendida = _stop_pub(bot, True)
    for r in (apagada, prendida):
        h, ids = bot.h, r.mundo.ids
        assert r.fila["stage"] == "cola" and h.fila(ids["pub2"])["stage"] == "cola"
        assert h.fila(ids["cola"])["stage"] == "cola" and h.fila(ids["done"])["stage"] == "done"
        assert h.broker.fue_frenado(ids["frenada"]) is True
        assert set(r.mundo.borrados) == {40, 41, 50} and "🛑 Cancelado" in r.mundo.respuestas
    assert _sin_updated_at(bot.h, prendida.despues) == _sin_updated_at(bot.h, apagada.despues)
    assert prendida.mundo.estado() == apagada.mundo.estado()


def test_cancelar_publicador_no_devuelve_una_que_salio_en_el_medio(bot):
    """Prendida va de a una y solo si SIGUE en 'publicacion': si otra salió entre la lista y la escritura, no vuelve a la cola."""
    salidas = []

    def _sale_la_otra(h, job_id):
        if not salidas:
            otra = [j for j in h.filas() if j != job_id and h.fila(j)["stage"] == "publicacion"][0]
            h.broker.update_stage(otra, "done")
            salidas.append(otra)
    r = _stop_pub(bot, True, durante=_sale_la_otra)
    assert r.fila["stage"] == "cola" and bot.h.fila(salidas[0])["stage"] == "done"


# ── 🔀 Consolidar: un eco frenado sigue frenado ─────────────────────────────────────────────────────────────────────────

def test_consolidar_no_destraba_un_eco_frenado(bot):
    def _ecos_uno_frenado(h, jid, mundo):
        _ecos(h, jid, mundo)
        h.frenar(h.content(jid)["similar_job_ids"][1])
    caso = Caso("consolidar_eco_frenado", "curado", boton("h_cur_consolidar:{j}"), None, antes=_ecos_uno_frenado)
    r = _correr(bot, caso, prendida=True)
    e1, e2 = r.content["similar_job_ids"]
    assert r.fila["stage"] == "cola" and bot.h.content(e1)["rejected_reason"] == "eco_de:%d" % r.jid
    assert bot.h.broker.fue_frenado(e2) is True


# ── revisión de B2.1 (🟡1): un botón viejo no mueve una nota que ya salió ──────────────────────────────────────────────

YA_CAMBIO = "ya cambió de etapa: no toqué nada"


def _publicada(h, jid, mundo):
    """La nota ya salió: 'done' con su post en WordPress."""
    c = sqlite3.connect(h.db)
    with c:
        c.execute("UPDATE jobs SET wp_post_id=4242, wp_url='https://ejemplo.com.ar/publicada' WHERE id=?", (jid,))
    c.close()


def _publicada_con_ecos(h, jid, mundo):
    _publicada(h, jid, mundo)
    e1 = h.nota("curado", {"title": "Eco uno"}, url="https://otro.com.ar/eco-uno")
    h.broker.guardar_en_content(jid, "similar_job_ids", [e1])


# un botón de una lista vieja de /edito, de pendientes o de una tarjeta del briefing, sobre una nota que YA salió
VIEJOS = [
    (Caso("edito_discok_sobre_done", "done", edito("edito_discok_{j}_0"), None, antes=_publicada), YA_CAMBIO),
    (Caso("edito_discdel_sobre_done", "done", edito("edito_discdel_{j}_0"), None, antes=_publicada), YA_CAMBIO),
    (Caso("cola_cancel_job_sobre_done", "done", boton("h_cola_cancel_job:{j}"), None, antes=_publicada), YA_CAMBIO),
    (Caso("cur_consolidar_sobre_done", "done", boton("h_cur_consolidar:{j}"), None, antes=_publicada_con_ecos),
     "La nota #%d ya no está en curado (done)."),
]


@pytest.mark.parametrize("caso,dice", VIEJOS, ids=[c.nombre for c, _ in VIEJOS])
def test_un_boton_viejo_no_mueve_una_nota_que_ya_salio(bot, caso, dice):
    r = _correr(bot, caso, prendida=True)
    assert r.fila["stage"] == "done", "%s movió una nota publicada a %r" % (caso.nombre, r.fila["stage"])
    assert r.despues == r.antes                                          # ni la nota ni sus ecos
    dice = dice % r.jid if "%d" in dice else dice
    assert any(dice in str(t) for t in r.mundo.salida), r.mundo.salida
    assert ("approve", r.jid) not in r.mundo.llamadas


# ── revisión de B2.1 (🟡4): los botones de foto solo mandan a publicación desde done / sin_imagen / publicacion ─────────

FOTO = [c for c in CASOS if c.nombre in ("img_wpid", "img_use", "img_url_foto")]


@pytest.mark.parametrize("etapa", ["curado", "cola"])
@pytest.mark.parametrize("caso", FOTO, ids=repr)
def test_un_boton_de_foto_viejo_no_salta_a_publicacion_una_nota_que_volvio_al_circuito(bot, caso, etapa):
    """Leo reenvió el link de una nota que tenía un aviso de foto viejo: la nota está en 'curado' o 'cola'. El botón (o la foto
    que llega después de «🔗 Agregar URL») no la manda a 'publicacion' sin pasar por el redactor ni por el Lector."""
    r = _correr(bot, Caso("%s_en_%s" % (caso.nombre, etapa), etapa, caso.correr, None), prendida=True)
    assert r.fila["stage"] == etapa and "image_id_override" not in r.content
    assert r.despues == r.antes
    assert any(YA_CAMBIO in str(t) for t in r.mundo.salida), r.mundo.salida


@pytest.mark.parametrize("caso", FOTO, ids=repr)
def test_un_boton_de_foto_sobre_una_publicada_con_el_logo_la_vuelve_a_publicar(bot, caso):
    """El aviso «Publicada con el logo de ME» ofrece estos botones para una nota en 'done': ahí sí vuelve a 'publicacion'."""
    r = _correr(bot, Caso(caso.nombre + "_en_done", "done", caso.correr, None, antes=_publicada), prendida=True)
    assert r.fila["stage"] == "publicacion" and r.content["image_id_override"] in (77, 9001)
    assert nh.FRENADA not in r.mundo.salida and not any(YA_CAMBIO in str(t) for t in r.mundo.salida)


NUEVOS = [c for c, _ in VIEJOS] + [Caso(c.nombre + "_en_curado", "curado", c.correr, None) for c in FOTO]


@pytest.mark.parametrize("caso", NUEVOS, ids=repr)
def test_los_botones_viejos_con_la_bandera_apagada_hacen_lo_de_antes(main_antes, bot, caso):
    antes = _correr(bot, caso, prendida=False, m=main_antes)
    ahora = _correr(bot, caso, prendida=False)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)
    assert ahora.mundo.estado() == antes.mundo.estado()


# ── revisión de B2.1 (🟡2): 🔀 Consolidar no deja ecos vivos si approve no pudo rechazarlos ─────────────────────────────

def test_consolidar_rechaza_los_ecos_que_approve_no_pudo_rechazar(bot):
    """approve rechaza los ecos adentro de un try: si no puede (base ocupada), lo anota en el log y devuelve True igual. Con
    NOTAS_HARNESS el bot ya no los rechaza antes a mano: los que siguen en 'curado' los rechaza después, con la guarda y el
    mismo motivo. Un eco frenado sigue frenado."""
    def _ecos_y_approve_no_rechaza(h, jid, mundo):
        _ecos(h, jid, mundo)
        h.frenar(h.content(jid)["similar_job_ids"][1])
        mundo.approve_no_rechaza = True
    caso = Caso("consolidar_approve_no_rechaza", "curado", boton("h_cur_consolidar:{j}"), None, antes=_ecos_y_approve_no_rechaza)
    r = _correr(bot, caso, prendida=True)
    e1, e2 = r.content["similar_job_ids"]
    assert r.fila["stage"] == "cola" and ("approve", r.jid) in r.mundo.llamadas
    assert bot.h.fila(e1)["stage"] == "rejected" and bot.h.content(e1)["rejected_reason"] == "eco_de:%d" % r.jid
    assert bot.h.broker.fue_frenado(e2) is True


# ── Revisión 2 de B2.1: «❌ Cancelar» de «Notas programadas» sobre 'rechazada' (gate PRE) y 'publinota' ──────────────────
def _programada(h, jid, mundo):
    """Leo la programó para una fecha (pub_date) y después la nota quedó en otra etapa (gate PRE → 'rechazada', o publinota)."""
    c = sqlite3.connect(h.db)
    with c:
        c.execute("UPDATE jobs SET pub_date='2026-12-24T10:00:00' WHERE id=?", (jid,))
    c.close()


@pytest.mark.parametrize("etapa", ["rechazada", "publinota"])
def test_programadas_lista_la_nota_con_cancelar(bot, etapa):
    caso = Caso("ver_programadas_" + etapa, etapa, boton("h_cola_ver_programadas"), None, antes=_programada)
    r = _correr(bot, caso, prendida=True)
    assert any(("·  %s" % etapa) in str(t) for t in r.mundo.salida), r.mundo.salida


@pytest.mark.parametrize("etapa", ["rechazada", "publinota"])
def test_cancelar_una_programada_en_esa_etapa_hace_lo_mismo_que_apagada(bot, etapa):
    caso = Caso("cancel_" + etapa, etapa, boton("h_cola_cancel_job:{j}"), None, antes=_programada)
    apagada = _correr(bot, caso, prendida=False)
    prendida = _correr(bot, caso, prendida=True)
    assert apagada.fila["stage"] == "rejected"
    assert prendida.fila["stage"] == "rejected", "prendida: %r y el bot dijo %r" % (prendida.fila["stage"], prendida.mundo.salida)
