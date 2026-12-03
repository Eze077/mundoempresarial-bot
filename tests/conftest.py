# -*- coding: utf-8 -*-
"""Configuración común de las pruebas del bot."""
import importlib
import json
import os
import socket
import sqlite3
import sys
import tempfile
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_LITERAL = "/opt/me-harness/harness.db"     # la ruta escrita a mano en main.py (27 lugares)


def pytest_configure(config):
    # Ninguna prueba escribe la configuración real. El 19/11/2026 las pruebas corrieron como root en el VPS con el entorno
    # vacío: cmd_start, sin ADMIN_CHAT_ID, llamó a _persist_admin_chat_id y dejó un ADMIN_CHAT_ID de prueba en
    # /etc/mundoempresarial-bot.env (el harness no pudo mandar avisos hasta que se restauró).
    os.environ["ME_BOT_ENV_FILE"] = os.path.join(tempfile.mkdtemp(prefix="bot-env-"), "mundoempresarial-bot.env")


# ── harness.db REAL en un archivo temporal (B2.1, 3/12/2026) ─────────────────────────────────────────────────────────────

def copia_del_harness():
    """La copia local del harness para las pruebas: HARNESS_DIR_PRUEBA o me-harness al lado del bot. None si no hay."""
    for d in (os.environ.get("HARNESS_DIR_PRUEBA"), os.path.join(os.path.dirname(RAIZ_BOT), "me-harness"),
              os.path.join(os.path.dirname(os.path.dirname(RAIZ_BOT)), "me-harness")):
        if d and os.path.exists(os.path.join(d, "broker.py")):
            return d
    return None


class HarnessReal:
    """El broker de la copia del harness sobre una base temporal (broker.init_db), y lo que las pruebas necesitan de ella."""

    def __init__(self, directorio, db, broker):
        self.dir, self.db, self.broker, self._n = directorio, db, broker, 0

    def nueva_base(self):
        """Otra base vacía (init_db) y todo pasa a apuntar a ella: el broker y la ruta escrita a mano en main.py. Sirve para
        correr lo mismo dos veces con los mismos ids (bandera apagada / prendida, main de antes / de ahora)."""
        self._n += 1
        self.db = os.path.join(os.path.dirname(self.db), "harness-%d.db" % self._n)
        self.broker.HARNESS_DB = self.db          # el fixture lo puso con monkeypatch: al final vuelve al original
        self.broker.init_db(self.db)
        return self.db

    def foto_db(self):
        """Todas las tablas, fila por fila (para ver que no se movió NADA)."""
        c = sqlite3.connect(self.db)
        try:
            tablas = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            return {t: c.execute('SELECT * FROM "%s" ORDER BY rowid' % t).fetchall() for t in tablas}
        finally:
            c.close()

    def nota(self, stage="curado", content=None, url=None, **columnas):
        content = {"title": "Una nota de prueba"} if content is None else content
        jid = self.broker.enqueue(stage, url or "https://medio.com.ar/nota-%d" % len(self.filas()), content.get("title", "x"),
                                  content, score=5.0, hilo=2)
        if columnas:
            c = sqlite3.connect(self.db)
            with c:
                c.execute("UPDATE jobs SET %s WHERE id=?" % ", ".join("%s=?" % k for k in columnas), (*columnas.values(), jid))
            c.close()
        return jid

    def frenar(self, jid):
        assert self.broker.frenar_job(jid) == 1
        assert self.broker.fue_frenado(jid)

    def fila(self, jid):
        c = sqlite3.connect(self.db)
        try:
            c.row_factory = sqlite3.Row
            r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            return dict(r) if r else None
        finally:
            c.close()

    def content(self, jid):
        return json.loads(self.fila(jid)["content_json"] or "{}")

    def filas(self):
        c = sqlite3.connect(self.db)
        try:
            return [r[0] for r in c.execute("SELECT id FROM jobs")]
        finally:
            c.close()


@pytest.fixture
def harness_real(tmp_path, monkeypatch):
    """Base real del harness en tmp (broker.init_db) con el broker de la copia local, cargado de cero y descargado al final.
    Además: la ruta literal de main.py va a esa base, tg_notify está bloqueado y no se puede abrir ningún socket."""
    d = copia_del_harness()
    if not d:
        pytest.skip("no está la copia del harness (HARNESS_DIR_PRUEBA)")
    previos = {k: sys.modules[k] for k in ("broker", "config", "tg_notify") if k in sys.modules}
    for k in previos:
        del sys.modules[k]
    monkeypatch.setattr(sys, "path", [d] + list(sys.path))
    monkeypatch.setenv("OPENAI_API_KEY", os.environ.get("OPENAI_API_KEY") or "test-no-real")

    def _bloqueado(*a, **k):
        raise AssertionError("una prueba quiso mandar algo a Telegram")
    tg = types.ModuleType("tg_notify")
    tg.send = tg.notify_error = tg.notify = _bloqueado
    sys.modules["tg_notify"] = tg

    conectar_socket = socket.socket.connect

    def _sin_red(self, direccion, *a, **k):
        # solo la máquina propia: en Windows asyncio arma su socketpair interno con un connect a 127.0.0.1
        if isinstance(direccion, tuple) and direccion and direccion[0] in ("127.0.0.1", "::1"):
            return conectar_socket(self, direccion, *a, **k)
        raise AssertionError("una prueba quiso salir a la red")
    monkeypatch.setattr(socket.socket, "connect", _sin_red)
    # broker, al importarse, reemplaza sqlite3.connect para todo el proceso (timeout de 30 s): al final vuelve el de siempre
    monkeypatch.setattr(sqlite3, "connect", sqlite3.connect)

    try:
        broker = importlib.import_module("broker")
        db = str(tmp_path / "harness.db")
        monkeypatch.setattr(broker, "HARNESS_DB", db)
        broker.init_db(db)
        h = HarnessReal(d, db, broker)
        conectar = sqlite3.connect

        def _connect(base, *a, **k):
            return conectar(h.db if base == DB_LITERAL else base, *a, **k)
        monkeypatch.setattr(sqlite3, "connect", _connect)
        yield h
    finally:
        for k in ("broker", "config", "tg_notify"):
            sys.modules.pop(k, None)
        sys.modules.update(previos)
