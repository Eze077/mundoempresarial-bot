# -*- coding: utf-8 -*-
"""B4.3 (17/12/2026): pruebas unitarias PURAS de tarjeta_nota_bot.py (sin red, sin main, sin harness; corren también en el CI)."""
import asyncio
import json
import os
import sqlite3
import sys
import types
from datetime import datetime

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import tarjeta_nota_bot as tj  # noqa: E402

NS = types.SimpleNamespace


def _run(c):
    return asyncio.run(c)


# ── la bandera ───────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("v,esperado", [
    (None, False), ("", False), ("0", False), ("no", False), ("off", False), ("false", False), ("2", False), ("prendida", False),
    ("1", True), ("true", True), ("TRUE", True), (" on ", True), ("si", True), ("sí", True), ("Yes", True),
])
def test_la_bandera_es_estricta_y_empieza_apagada(monkeypatch, v, esperado):
    monkeypatch.delenv("B4_TARJETA", raising=False)
    if v is not None:
        monkeypatch.setenv("B4_TARJETA", v)
    assert tj.activa() is esperado


def test_la_bandera_se_lee_en_el_momento(monkeypatch):
    monkeypatch.delenv("B4_TARJETA", raising=False)
    assert not tj.activa()
    monkeypatch.setenv("B4_TARJETA", "1")
    assert tj.activa()
    monkeypatch.setenv("B4_TARJETA", "0")
    assert not tj.activa()


def test_un_boton_retirado_solo_contesta_con_la_bandera_prendida(monkeypatch):
    monkeypatch.delenv("B4_TARJETA", raising=False)
    assert tj.aviso_retirado("h_cola_portada") is None
    monkeypatch.setenv("B4_TARJETA", "1")
    for a in tj.RETIRADOS_CONTENIDO:
        assert tj.aviso_retirado(a) == "Esto se corrige desde la tarjeta del briefing o con /editar"
    for a in tj.RETIRADOS_SIN_ACCION:
        assert tj.aviso_retirado(a) == "Ese botón ya no hace nada"
    for vivo in ("h_cola_confirm", "h_cola_change", "h_cola_set", "h_cola_skip", "h_cola_discard", "h_cola_cancel_job",
                 "h_cola_change_title", "h_cola_restore_title", "h_cola_back", "h_cola_ver", "h_cola_main_panel",
                 "h_cola_notas_a_procesar", "h_cola_ver_pendientes", "h_cola_ver_programadas", "h_cola_redes"):
        assert tj.aviso_retirado(vivo) is None


# ── la tarjeta ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _job(contenido=None, **kw):
    j = {"id": 7, "title": "Una nota", "hilo": 2, "source_url": "https://www.ejemplo.test/a?x=1&y=2", "stage": "cola",
         "content_json": json.dumps(contenido or {}), "agent_suggestion": None, "pub_dest": None, "wp_post_id": None,
         "pub_date": None}
    j.update(kw)
    return j


def _cbs(teclado):
    return [b["callback_data"] for fila in teclado["inline_keyboard"] for b in fila]


def _txts(teclado):
    return [b["text"] for fila in teclado["inline_keyboard"] for b in fila]


def test_el_teclado_de_la_cola_solo_tiene_lo_que_mueve_la_etapa():
    cbs = _cbs(tj.teclado_cola(_job()))
    assert cbs == ["h_cola_confirm:7", "h_cola_change:7", "h_cola_change_title:7", "h_cola_discard:7", "h_cola_skip:7",
                   "h_cola_main_panel"]
    for retirado in tj.RETIRADOS_CONTENIDO | tj.RETIRADOS_SIN_ACCION:
        assert not [c for c in cbs if c.startswith(retirado + ":") or c == retirado]


def test_con_un_titulo_cambiado_el_boton_es_restaurar_original():
    kb = tj.teclado_cola(_job({"original_title": "El de antes"}, title="El de ahora"))
    assert "h_cola_restore_title:7" in _cbs(kb) and "↩ Restaurar original" in _txts(kb)
    assert "h_cola_change_title:7" not in _cbs(kb)
    kb2 = tj.teclado_cola(_job({"original_title": "Una nota"}, title="Una nota"))     # igual al original: no hay qué restaurar
    assert "h_cola_change_title:7" in _cbs(kb2)


def test_publicar_en_redes_solo_si_ya_salio_y_la_vuelta_depende_del_origen():
    assert "h_cola_redes:7" not in _cbs(tj.teclado_cola(_job()))
    assert "h_cola_redes:7" in _cbs(tj.teclado_cola(_job(wp_post_id=99)))
    assert _cbs(tj.teclado_cola(_job(), "pendientes"))[-1] == "h_cola_ver_pendientes"
    assert _cbs(tj.teclado_cola(_job(), ""))[-1] == "h_cola_main_panel"


def test_el_teclado_es_el_mismo_lo_arme_quien_lo_arme():
    j = _job({"portada": True, "category_ids": [94], "matched_kw": ["pymes"], "formato": "continua"})
    assert tj.teclado_cola(j) == tj.teclado_cola(dict(j))      # una sola función: no hay cinco copias que se desvíen


def test_la_tarjeta_que_solo_mira_tiene_cancelar_y_foto():
    assert _cbs(tj.teclado_ver(_job(stage="redaccion"), "p")) == ["h_cola_cancel_job:7", "h_cola_ver_pendientes"]
    assert _cbs(tj.teclado_ver(_job(stage="sin_imagen"), "p")) == ["h_img_url:7", "h_cola_cancel_job:7", "h_cola_ver_pendientes"]
    assert _cbs(tj.teclado_ver(_job(), "g"))[-1] == "h_cola_ver_programadas"


def test_las_filas_de_las_listas_miran_en_vez_de_editar():
    f = tj.fila_lista(7, "Un título largo para cortar", "sin_imagen", "p")
    assert [b["callback_data"] for b in f] == ["h_cola_ver:7:p", "h_img_url:7", "h_cola_cancel_job:7"]
    assert "✏️" not in f[0]["text"]
    g = tj.fila_lista(7, "x", "redaccion", "g")
    assert [b["callback_data"] for b in g] == ["h_cola_ver:7:g", "h_cola_cancel_job:7"]


def test_el_formato_que_muestra_es_el_que_se_publica():
    assert tj.formato_efectivo({}, 1) == "desplegable"
    assert tj.formato_efectivo({}, 2) == "continua"
    assert tj.formato_efectivo({"formato": "desplegable"}, 2) == "desplegable"
    assert "Continua" in tj.texto_cola(_job({}, hilo=2))
    assert "Continua" not in tj.texto_cola(_job({}, hilo=1))


def test_el_texto_de_la_tarjeta_escapa_el_html_y_muestra_el_destino():
    t = tj.texto_cola(_job({"original_title": "A <b> & B"}, title="Otro", agent_suggestion=json.dumps(
        {"pub_dest": "hoy_portada", "reasoning": "porque <sí>"})))
    assert "&lt;b&gt; &amp; B" in t and "📌 HOY PORTADA" in t and "porque &lt;sí&gt;" in t
    assert "CAPA 2  ·  ejemplo.test\n" in t and "x=1&amp;y=2" in t


# ── programar ────────────────────────────────────────────────────────────────────────────────────────────────────────────

AHORA = datetime(2026, 12, 17, 9, 0)


def test_la_fecha_se_lee_de_las_tres_maneras():
    assert tj.parsear_fecha("mañana 10:30", AHORA) == datetime(2026, 12, 18, 10, 30)
    assert tj.parsear_fecha("MANANA 8:05", AHORA) == datetime(2026, 12, 18, 8, 5)
    assert tj.parsear_fecha("30/05 18:30", AHORA) == datetime(2027, 5, 30, 18, 30)      # sin año y ya pasó: el año que viene
    assert tj.parsear_fecha("05/01 10:00", AHORA) == datetime(2027, 1, 5, 10, 0)       # caso del revisor: no 2026-01-05
    assert tj.parsear_fecha("20/12 10:00", AHORA) == datetime(2026, 12, 20, 10, 0)     # sin año y futura: este año
    assert tj.parsear_fecha("1/2/2027 07:00", AHORA) == datetime(2027, 2, 1, 7, 0)
    assert tj.parsear_fecha("mañana", AHORA) is None
    assert tj.parsear_fecha("cuando puedas", AHORA) is None
    assert tj.fecha_iso(datetime(2027, 2, 1, 7, 0)) == "2027-02-01T07:00:00"


def test_una_fecha_con_anio_que_ya_paso_se_rechaza():
    with pytest.raises(tj.FechaPasada):
        tj.parsear_fecha("05/01/2026 10:00", AHORA)
    assert tj.parsear_fecha("17/12/2026 12:00", AHORA) == datetime(2026, 12, 17, 12, 0)


def test_una_fecha_que_no_existe_lanza_para_que_quien_llama_lo_diga():
    with pytest.raises(ValueError):
        tj.parsear_fecha("31/02 10:00", AHORA)


# ── título compartido ────────────────────────────────────────────────────────────────────────────────────────────────────

class NH:
    """Un notas_harness de mentira: cambiar devuelve lo que se le diga; la API nueva apagada = None."""

    def __init__(self, r=None):
        self.r, self.pedidos = r, []

    def cambiar(self, job_id, **kw):
        self.pedidos.append((job_id, kw))
        return self.r

    @staticmethod
    def no_cambio(r):
        return r is not None and r.get("estado") != "ok"

    @staticmethod
    def fijar_titulo(n):
        return ("fijar", n)

    @staticmethod
    def restaurar_titulo():
        return ("restaurar",)


async def _hilo(f, *a, **k):
    return f(*a, **k)


def _web():
    llamadas = []

    def update_post(pid, payload):
        llamadas.append((pid, payload))
        return True
    return llamadas, update_post


def _fijar(nh, hdb="x", **extra):
    llamadas, up = _web()
    r = _run(tj.fijar_titulo_nota(7, "Nuevo título", nh=nh, hdb=hdb, update_post=up, meta_safe=lambda t: "M:" + t, a_hilo=_hilo))
    return r, llamadas


def test_fijar_titulo_con_la_api_actualiza_el_post_vivo_solo_si_la_nota_salio():
    r, web = _fijar(NH({"estado": "ok", "wp_post_id": 55, "stage": "done", "title": "Nuevo título", "content": {}}))
    assert r["estado"] == "ok" and r["web"] is True
    assert web == [(55, {"title": "Nuevo título", "meta": {"rank_math_title": "M:Nuevo título"}})]
    r, web = _fijar(NH({"estado": "ok", "wp_post_id": 55, "stage": "redaccion", "title": "x", "content": {}}))
    assert r["web"] is False and web == []
    r, web = _fijar(NH({"estado": "ok", "wp_post_id": None, "stage": "done", "title": "x", "content": {}}))
    assert web == []


def test_fijar_titulo_en_una_nota_frenada_no_toca_ni_la_web():
    for estado in ("frenada", "no_existe", "otra_etapa"):
        r, web = _fijar(NH({"estado": estado, "wp_post_id": 55, "stage": "done", "title": "x", "content": {}}))
        assert r["estado"] == "no_se_movio" and r["r"]["estado"] == estado and web == []


def test_fijar_titulo_sin_la_api_va_por_el_sql_de_siempre(tmp_path):
    db = str(tmp_path / "h.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT, content_json TEXT, wp_post_id INTEGER, stage TEXT, updated_at TEXT)")
    c.execute("INSERT INTO jobs VALUES (7, 'Viejo', '{}', NULL, 'cola', NULL)")
    c.commit()
    c.close()
    r, web = _fijar(NH(None), hdb=db)
    assert r["estado"] == "ok" and r["r"] is None and web == []
    c = sqlite3.connect(db)
    t, cj = c.execute("SELECT title, content_json FROM jobs WHERE id=7").fetchone()
    c.close()
    cj = json.loads(cj)
    assert t == "Nuevo título" and cj["original_title"] == "Viejo" and cj["title_locked"] is True and cj["title"] == "Nuevo título"
    r, _ = _fijar(NH(None), hdb=db)                  # una segunda vez no pisa el original
    c = sqlite3.connect(db)
    assert json.loads(c.execute("SELECT content_json FROM jobs WHERE id=7").fetchone()[0])["original_title"] == "Viejo"
    c.close()


def _restaurar(nh, hdb="x"):
    llamadas, up = _web()
    r = _run(tj.restaurar_titulo_nota(7, nh=nh, hdb=hdb, update_post=up, meta_safe=lambda t: "M:" + t, a_hilo=_hilo))
    return r, llamadas


def test_restaurar_el_titulo_tambien_corrige_el_post_vivo():
    r, web = _restaurar(NH({"estado": "ok", "wp_post_id": 55, "stage": "done", "title": "El original", "content": {}}))
    assert r["estado"] == "ok" and r["titulo"] == "El original" and r["web"] is True
    assert web == [(55, {"title": "El original", "meta": {"rank_math_title": "M:El original"}})]


def test_restaurar_sin_original_o_con_la_nota_frenada_no_hace_nada():
    r, web = _restaurar(NH({"estado": "sin_original", "wp_post_id": 55, "stage": "done", "title": "x", "content": {}}))
    assert r["estado"] == "sin_original" and web == []
    r, web = _restaurar(NH({"estado": "frenada", "wp_post_id": 55, "stage": "done", "title": "x", "content": {}}))
    assert r["estado"] == "no_se_movio" and web == []


def test_restaurar_sin_la_api_va_por_el_sql_de_siempre(tmp_path):
    db = str(tmp_path / "h.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT, content_json TEXT, wp_post_id INTEGER, stage TEXT, updated_at TEXT)")
    c.execute("INSERT INTO jobs VALUES (7, 'Cambiado', ?, NULL, 'cola', NULL)", (json.dumps({"original_title": "Original"}),))
    c.commit()
    c.close()
    r, _ = _restaurar(NH(None), hdb=db)
    assert r["estado"] == "ok" and r["titulo"] == "Original"
    c = sqlite3.connect(db)
    t, cj = c.execute("SELECT title, content_json FROM jobs WHERE id=7").fetchone()
    c.close()
    assert t == "Original" and "original_title" not in json.loads(cj)
    r, _ = _restaurar(NH(None), hdb=db)               # ya no hay original guardado
    assert r["estado"] == "sin_original"
    r, _ = _restaurar(NH(None), hdb=str(tmp_path / "h.db"))
    c = sqlite3.connect(db)
    c.execute("DELETE FROM jobs")
    c.commit()
    c.close()
    assert _restaurar(NH(None), hdb=db)[0]["estado"] == "no_existe"
