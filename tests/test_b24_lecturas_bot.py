# -*- coding: utf-8 -*-
"""B2.4 (4/12/2026): limpieza sin cambio de conducta. Las lecturas de notas pasan por el broker (`get_job`, `dequeue`), la ruta
de la base y el `sys.path` del harness quedan en notas_harness.py y main.py ya no los escribe a mano.

Dos grupos:
  (1) sin harness: main.py no tiene la ruta literal, ni `sys.path.insert`, ni `_EDITO_DB`; `en_path` y `DB`;
  (2) con la copia del harness (HARNESS_DIR_PRUEBA; sin ella se saltea): cada lectura nueva devuelve LO MISMO que el SQL de antes,
      sobre una harness.db real en tmp; y un lugar de main.py convertido (`_borrar_cards_briefing`) hace lo mismo que hacía.
Sin red ni Telegram."""
import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402

RUTA = "/opt/me-harness/harness.db"


def _fuente():
    # B1.5: con las ramas de las esperas de handle_link, que viven en esperas_texto.py
    return "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))


@pytest.fixture
def main(monkeypatch):
    for k in ("TELEGRAM_TOKEN", "WP_USER", "WP_PASS"):
        monkeypatch.setenv(k, "falso")
    import main as m
    return m


# ── (1) sin harness ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_main_no_escribe_la_ruta_de_la_base_ni_el_sys_path():
    src = _fuente()
    assert '"%s"' % RUTA not in src, "main.py vuelve a tener la ruta de la base escrita a mano: usá _HDB"
    assert "_EDITO_DB" not in src, "_EDITO_DB se fue: es _HDB"
    assert not re.search(r"\.path\.(insert|append)\(", src), "main.py vuelve a tocar sys.path a mano: usá _nh.en_path()"


def test_lecturas_de_notas_por_el_broker():
    """CONTROL DE CANTIDAD, nada más (no verifica que lean y escriban en la misma conexión). Quedan 11 consultas a `jobs` con SQL
    propio y TODAS son la primera mitad de un leer-y-escribir en la misma conexión (las ramas de siempre con la bandera apagada).
    Contar, listar y buscar notas va por _nh.contar / listar / listar_filas / promedio; leer una por id, por _nh.leer_job."""
    src = _fuente()
    n = len(re.findall(r"FROM jobs\b", src))
    assert n <= 11, "hay %d consultas a jobs con SQL propio (eran 11, todas de un leer-y-escribir): usá el broker vía _nh" % n
    assert len(re.findall(r"FROM jobs WHERE id=\?", src)) == n, "toda consulta de lectura que queda debe ser por id"
    assert "COUNT(*) FROM jobs" not in src and "AVG(" not in src


def test_base_y_sys_path_en_un_solo_lugar(main, monkeypatch):
    assert nh.DB == os.environ.get("HARNESS_DB", RUTA)
    assert main._HDB == nh.DB
    assert not hasattr(main, "_EDITO_DB")
    monkeypatch.setattr(nh, "HARNESS_DIR", "/x/harness")
    monkeypatch.setattr(sys, "path", ["/otro"])
    nh.en_path()
    nh.en_path()
    assert sys.path == ["/x/harness", "/otro"]            # una sola vez, adelante
    nh.en_path(agents=True)
    nh.en_path(agents=True)
    assert sys.path == ["/x/harness/agents", "/x/harness", "/otro"]


# ── (2) con la copia del harness ─────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def h(harness_real):
    nh.set_broker(harness_real.broker)
    yield harness_real
    nh.set_broker(None)


def _viejo(h, sql, args=()):
    c = sqlite3.connect(h.db)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def test_leer_job_es_la_fila_de_siempre(h):
    jid = h.nota("curado", {"title": "Una", "card_msg_id": 7})
    fila = h.fila(jid)
    assert nh.leer_job(jid) == fila
    assert nh.leer_job(str(jid)) == fila                   # los ids de los botones llegan como texto
    assert nh.leer_job(jid + 99) is None


def test_leer_content_igual_que_el_loads_de_antes(h):
    a = h.nota("curado", {"title": "A", "card_msg_id": 7, "similar_job_ids": [3, 4]})
    b = h.nota("curado", {"title": "B"})
    c = sqlite3.connect(h.db)
    with c:
        c.execute("UPDATE jobs SET content_json=NULL WHERE id=?", (b,))
    c.close()
    d = h.nota("curado", {"title": "D"})
    c = sqlite3.connect(h.db)
    with c:
        c.execute("UPDATE jobs SET content_json='' WHERE id=?", (d,))
    c.close()
    for jid in (a, b, d, d + 50):
        row = _viejo(h, "SELECT content_json FROM jobs WHERE id=?", (jid,))
        row = row[0] if row else None
        antes = json.loads(row[0]) if row and row[0] else {}
        assert nh.leer_content(jid) == antes
    assert nh.leer_content(a)["card_msg_id"] == 7


def test_filas_sin_imagen_igual_que_el_select_de_antes(h):
    ids = [h.nota("sin_imagen", {"title": "S%d" % i, "source": "https://x/%d" % i}) for i in range(4)]
    h.nota("curado", {"title": "no"})
    h.nota("done", {"title": "tampoco"})
    c = sqlite3.connect(h.db)
    with c:     # fechas distintas y dos iguales, puestas al revés del id
        for jid, ts in zip(ids, ("2026-12-01 10:00:00", "2026-12-01 09:00:00", "2026-12-01 09:00:00", "2026-11-30 23:00:00")):
            c.execute("UPDATE jobs SET created_at=? WHERE id=?", (ts, jid))
    c.close()
    antes = _viejo(h, "SELECT id, title, source_url, content_json FROM jobs WHERE stage='sin_imagen' ORDER BY created_at")
    assert len(antes) == 4
    assert nh.filas_sin_imagen() == antes
    assert [j["id"] for j in nh.jobs_de("curado")] == [r[0] for r in _viejo(h, "SELECT id FROM jobs WHERE stage='curado'")]
    assert nh.jobs_de("nada") == []


class _Bot:
    def __init__(self):
        self.borrados = []

    async def delete_message(self, chat_id, message_id):
        self.borrados.append((chat_id, message_id))


class _Ctx:
    def __init__(self):
        self.bot = _Bot()


def test_borrar_cards_briefing_hace_lo_de_siempre(main, h, monkeypatch):
    con = h.nota("curado", {"title": "Con tarjeta", "card_msg_id": 555})
    sin = h.nota("curado", {"title": "Sin tarjeta"})
    c = sqlite3.connect(h.db)
    with c:
        c.execute("UPDATE jobs SET content_json=NULL WHERE id=?", (sin,))
    c.close()
    ctx = _Ctx()
    antes = h.foto_db()
    asyncio.run(main._borrar_cards_briefing(ctx, 42, [con, sin, 9999, "x"], encabezado=False))
    assert ctx.bot.borrados == [(42, 555)]                  # la que tiene tarjeta; el resto (sin content, sin nota, id roto) sigue sin error
    assert h.foto_db() == antes                              # leer no toca la base


def test_ids_raros_dan_lo_mismo_que_el_sql_de_antes(h):
    """«7», «7.0», 7.5 y «abc»: SQLite recibía el valor tal cual (7.0 encontraba la nota 7, 7.5 no encontraba ninguna). Ahora
    también, y sin excepción (revisión 1: int() cortaba la consolidación de ecos con un id raro)."""
    for _ in range(7):
        h.nota("curado", {"title": "n"})
    for valor in ("7", "7.0", 7.5, "abc", 7, 7.0):
        fila = _viejo(h, "SELECT source_url FROM jobs WHERE id=?", (valor,))
        antes = fila[0][0] if fila else None
        job = nh.leer_job(valor)
        assert (job or {}).get("source_url") == antes, valor
        assert (nh.leer_content(valor) != {}) == bool(fila and _viejo(h, "SELECT content_json FROM jobs WHERE id=?", (valor,))[0][0]), valor


def test_cancelar_briefing_mismo_conjunto_de_tarjetas(h):
    """El SQL viejo no tenía ORDER BY y dequeue ordena por created_at: el orden no importa, el CONJUNTO sí."""
    ids = [h.nota("curado", {"title": "c%d" % i, "card_msg_id": 100 + i}) for i in range(4)]
    h.nota("curado", {"title": "sin tarjeta"})
    h.nota("cola", {"title": "otra etapa", "card_msg_id": 999})
    c = sqlite3.connect(h.db)
    with c:
        for jid, ts in zip(ids, ("2026-12-03 10:00:00", "2026-12-01 10:00:00", "2026-12-04 10:00:00", "2026-12-02 10:00:00")):
            c.execute("UPDATE jobs SET created_at=? WHERE id=?", (ts, jid))
    c.close()
    antes = {json.loads(r[0]).get("card_msg_id") for r in _viejo(h, "SELECT content_json FROM jobs WHERE stage='curado'")}
    ahora = {json.loads(j["content_json"]).get("card_msg_id") for j in nh.jobs_de("curado")}
    assert ahora == antes == {100, 101, 102, 103, None}


@pytest.mark.parametrize("entorno", [{}, {"HARNESS_DB": "/otra/base.db"}, {"HARNESS_DIR": "/copia/local"},
                                      {"HARNESS_DB": "/otra/base.db", "HARNESS_DIR": "/copia/local"}], ids=str)
def test_la_base_del_bot_es_la_del_broker(harness_real, entorno):
    """Con cualquier combinación de HARNESS_DB y HARNESS_DIR, nh.DB es el archivo que abre el broker (config.HARNESS_DB del
    harness), con el config REAL en un proceso aparte: no lo esquiva el fixture que inyecta el broker."""
    env = {k: v for k, v in os.environ.items() if k not in ("HARNESS_DB", "HARNESS_DIR")}
    env.update(entorno)
    codigo = ("import sys; sys.path.insert(0, %r); sys.path.insert(0, %r); import config, notas_harness; "
              "print(config.HARNESS_DB); print(notas_harness.DB)" % (RAIZ_BOT, harness_real.dir))
    r = subprocess.run([sys.executable, "-c", codigo], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    broker_db, bot_db = r.stdout.splitlines()[:2]
    assert bot_db == broker_db
    assert bot_db == entorno.get("HARNESS_DB", RUTA)
