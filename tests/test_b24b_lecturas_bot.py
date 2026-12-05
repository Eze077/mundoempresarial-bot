# -*- coding: utf-8 -*-
"""B2.4b (4/12/2026): los conteos y listados de notas del bot (/pipeline, duplicado de un link, descubrimientos y notas de un tema
del /edito) pasan por `broker.contar_notas` / `listar_notas` / `promedio_notas` y dan LO MISMO que el SQL propio de antes
(copiado acá). Corre las funciones REALES de main.py contra una harness.db real en tmp. Necesita una copia del harness con B2.4b
(HARNESS_DIR_PRUEBA); sin ella se saltea con el motivo a la vista. Sin red ni Telegram."""
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402

HOY = datetime.now().strftime("%Y-%m-%d")
AYER = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

# las condiciones de /pipeline, tal cual estaban en main.py
PIP_VIEJO = {
    "ingesta": "stage='ingesta'", "descubrimiento": "stage='descubrimiento'", "curado": "stage='curado'", "cola": "stage='cola'",
    "redaccion": "stage='redaccion'", "revision": "stage='revision'", "publicacion": "stage='publicacion'",
    "sin_imagen": "stage='sin_imagen'", "publinota": "stage='publinota'", "programadas": "stage='done' AND tg_pending=1",
    "sin_evaluar": "stage='done' AND (tg_pending IS NULL OR tg_pending=0) AND lector_evaluated=0",
    "evaluadas": "stage='done' AND lector_evaluated=1 AND lector_score IS NOT NULL", "rechazadas": "stage='rejected'",
}


@pytest.fixture
def main(monkeypatch):
    for k in ("TELEGRAM_TOKEN", "WP_USER", "WP_PASS"):
        monkeypatch.setenv(k, "falso")
    import main as m
    return m


@pytest.fixture
def h(harness_real):
    with open(os.path.join(harness_real.dir, "broker.py"), encoding="utf-8") as f:
        if "def contar_notas(" not in f.read():
            pytest.skip("B2.4b · NO corrió: la copia del harness (%s) no tiene broker.contar_notas. Apuntá HARNESS_DIR_PRUEBA a "
                        "un harness con B2.4b." % harness_real.dir)
    nh.set_broker(harness_real.broker)
    c = sqlite3.connect(harness_real.db)
    with c:
        for i, e in enumerate(("ingesta", "descubrimiento", "curado", "cola", "redaccion", "revision", "publicacion", "sin_imagen",
                               "publinota", "done", "rejected") * 2):
            c.execute("INSERT INTO jobs (stage, title, source_url, content_json, score, created_at, updated_at, pub_date)"
                      " VALUES (?,?,?,?,?,?,?,?)",
                      (e, "Título %s número %d" % (e, i), "https://medio.com.ar/%d" % i, json.dumps({"title": "t"}), float(i % 5),
                       "%s 10:%02d:00" % (HOY, i), "%s 11:%02d:00" % (HOY, i), "" if i % 3 else "2026-12-%02d" % (10 + i)))
        for i in range(5):
            c.execute("INSERT INTO jobs (stage, title, source_url, content_json, tg_pending, lector_evaluated, lector_score,"
                      " updated_at, created_at, wp_url) VALUES ('done',?,?,?,?,?,?,?,?,?)",
                      ("Hecha %d dólar y vino" % i, "https://medio.com.ar/h%d" % i,
                       "{roto" if i == 2 else json.dumps({"categories": [3, "4"]}), 1 if i % 2 else None, 1 if i < 3 else 0,
                       None if i == 1 else 6.5 + i, "%s 09:0%d:00" % (HOY if i < 3 else AYER, i), "%s 08:00:00" % HOY,
                       "https://me.ar/h%d" % i))
        c.execute("INSERT INTO jobs (stage, title, source_url, created_at, updated_at) VALUES ('curado','Tenreyro renuncia al "
                  "directorio de la empresa estatal','https://x/ten',datetime('now'),datetime('now'))")
        c.execute("INSERT INTO jobs (stage, title, source_url, created_at, updated_at) VALUES ('done','Tenreyro renuncia viejo "
                  "directorio','https://x/vie','2026-01-01 00:00:00','2026-01-01 00:00:00')")
        c.execute("INSERT INTO temas (nombre, nivel, estado, n_notas, primera_vez, ultima_vez, creado_por, wp_cat_id)"
                  " VALUES ('dólar vino', 'dia', 'activo', 0, '2026-11-01', '2026-11-02', 'editor', NULL)")
        c.execute("INSERT INTO temas (nombre, nivel, estado, n_notas, primera_vez, ultima_vez, creado_por, wp_cat_id)"
                  " VALUES ('con categoría', 'dia', 'activo', 0, '2026-11-01', '2026-11-02', 'editor', 3)")
        for nombre in ("", "   "):       # temas sin nombre (y sin categoría)
            c.execute("INSERT INTO temas (nombre, nivel, estado, n_notas, primera_vez, ultima_vez, creado_por, wp_cat_id)"
                      " VALUES (?, 'dia', 'activo', 0, '2026-11-01', '2026-11-02', 'editor', NULL)", (nombre,))
        for t, u in (("Solo el dólar sube", "12:01"), ("Solo el vino baja", "12:02"), ("Sin ninguna de las palabras", "12:03")):
            c.execute("INSERT INTO jobs (stage, title, source_url, content_json, updated_at, created_at) VALUES ('done',?,?,?,?,?)",
                      (t, "https://medio.com.ar/" + t[:4], json.dumps({"title": t}), "%s %s:00" % (HOY, u), "%s 08:00:00" % HOY))
    c.close()
    yield harness_real
    nh.set_broker(None)


def _sql(h, sql, par=()):
    c = sqlite3.connect(h.db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, par).fetchall()]
    finally:
        c.close()


def test_pipeline_stats_como_el_sql_de_antes(main, h):
    texto, counts = main._pipeline_stats()
    for k, cond in PIP_VIEJO.items():
        assert counts[k] == _sql(h, "SELECT COUNT(*) AS n FROM jobs WHERE %s" % cond)[0]["n"], k
    assert counts["rechazadas_hoy"] == _sql(h, "SELECT COUNT(*) AS n FROM jobs WHERE stage='rejected' AND DATE(updated_at)='%s'" % HOY)[0]["n"]
    ev = "stage='done' AND lector_evaluated=1 AND lector_score IS NOT NULL AND DATE(updated_at)='%s'" % HOY
    assert counts["evaluadas_hoy"] == _sql(h, "SELECT COUNT(*) AS n FROM jobs WHERE %s" % ev)[0]["n"] > 0
    avg = round((_sql(h, "SELECT AVG(lector_score) AS a FROM jobs WHERE %s" % ev)[0]["a"] or 0), 1)
    assert "avg %s/10" % avg in texto
    assert counts["sin_imagen"] > 0 and counts["programadas"] > 0 and counts["sin_evaluar"] > 0


@pytest.mark.parametrize("clave", list(PIP_VIEJO))
def test_pipeline_detalle_de_cada_etapa(main, h, clave):
    cond = PIP_VIEJO[clave]
    if clave == "evaluadas":
        filas = _sql(h, "SELECT id, title, lector_score, updated_at FROM jobs WHERE %s ORDER BY updated_at DESC LIMIT 10" % cond)
    elif clave == "programadas":
        filas = _sql(h, "SELECT id, title, tg_pending_at, updated_at FROM jobs WHERE %s ORDER BY tg_pending_at ASC LIMIT 10" % cond)
    else:
        filas = _sql(h, "SELECT id, title, updated_at FROM jobs WHERE %s ORDER BY updated_at DESC LIMIT 10" % cond)
    assert filas
    texto = main._pipeline_stage_detail(clave)
    assert re.findall(r"^#(\d+) ", texto, re.M) == [str(f["id"]) for f in filas]
    assert "últimas %d" % len(filas) in texto


def test_descubrimientos_del_edito(main, h):
    viejo = _sql(h, "SELECT id, title, score, updated_at, content_json FROM jobs WHERE stage='descubrimiento' "
                    "ORDER BY score DESC, id DESC LIMIT ?", (30,))
    assert viejo and main._edito_get_descubrimientos() == viejo
    assert main._edito_get_descubrimientos(1) == viejo[:1]


def test_notas_de_un_tema_del_edito(main, h):
    ids = {r["nombre"]: r["id"] for r in _sql(h, "SELECT id, nombre FROM temas")}
    # por palabras del nombre (sin wp_cat_id): el LIKE sobre el título, las más recientes primero
    viejo = _sql(h, "SELECT title, wp_url, updated_at FROM jobs WHERE stage='done' AND (LOWER(title) LIKE ? OR LOWER(title) LIKE ?) "
                    "ORDER BY updated_at DESC LIMIT ?", ("%dólar%", "%vino%", 20))
    assert viejo
    titulos = [r["title"] for r in main._edito_get_notas_tema(ids["dólar vino"])]
    # OR, no AND: la de solo «dólar» y la de solo «vino» salen, la que no tiene ninguna no
    assert "Solo el dólar sube" in titulos and "Solo el vino baja" in titulos and "Sin ninguna de las palabras" not in titulos
    assert main._edito_get_notas_tema(ids["dólar vino"]) == [
        {"title": r["title"], "url": r["wp_url"], "date": (r["updated_at"] or "")[:10]} for r in viejo]
    # por categoría: content_json válido con la categoría; el roto y el nulo se saltean
    esperado = []
    for r in _sql(h, "SELECT title, wp_url, updated_at, content_json FROM jobs WHERE stage='done' ORDER BY updated_at DESC LIMIT 500"):
        if not r["content_json"]:
            continue
        try:
            cats = json.loads(r["content_json"]).get("categories") or []
        except Exception:
            continue
        if 3 in cats:
            esperado.append({"title": r["title"], "url": r["wp_url"], "date": (r["updated_at"] or "")[:10]})
    assert esperado and main._edito_get_notas_tema(ids["con categoría"]) == esperado


def test_duplicado_de_un_link_manual(main, h):
    r = main._dup_manual_hl("Tenreyro renuncia al directorio de la empresa estatal")
    assert r and r[1]["title"].startswith("Tenreyro renuncia al directorio") and r[1]["stage"] == "curado"
    assert r[1]["id"] == _sql(h, "SELECT id FROM jobs WHERE source_url='https://x/ten'")[0]["id"]     # la de enero queda afuera (7 días)
    assert main._dup_manual_hl("Algo totalmente distinto sobre otra cosa") is None


def test_un_tema_sin_nombre_no_muestra_notas_ajenas(main, h):
    """Nombre '' o solo espacios, sin categoría: ninguna nota (con la lista vacía el broker omitía el filtro y devolvía las últimas 20
    `done` de cualquier tema; antes, el SQL con «AND ()» fallaba y el panel quedaba vacío)."""
    ids = {r["nombre"]: r["id"] for r in _sql(h, "SELECT id, nombre FROM temas")}
    assert ids[""] and ids["   "]
    assert _sql(h, "SELECT COUNT(*) AS n FROM jobs WHERE stage='done'")[0]["n"] > 3
    assert main._edito_get_notas_tema(ids[""]) == []
    assert main._edito_get_notas_tema(ids["   "]) == []
