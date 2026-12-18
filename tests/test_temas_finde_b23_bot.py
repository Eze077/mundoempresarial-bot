# -*- coding: utf-8 -*-
"""B2.3 (3/12/2026): los temas del /edito y los botones del resumen finde los escribe el broker del harness con NOTAS_HARNESS_3.

Corre los handlers REALES de main.py (handle_edito_button, on_finde_approval_cb, handle_link) contra una harness.db REAL en tmp,
con lo de mentira de test_notas_harness_bot.py (B2.1): Telegram y WordPress de mentira, tg_notify bloqueado, sin red.
  (a) prendida hace lo mismo que apagada (la base fila por fila y lo que el bot contesta), salvo las dos reglas nuevas;
  (b) unificar dos veces: prendida no le vuelve a sumar las notas al destino (apagada sí, como siempre);
  (c) un botón del finde sobre un resumen que ya salió: prendida no cambia nada y lo dice (apagada, como siempre);
  (d) un harness sin B2.3 (no se bajó todavía): el camino de antes, y queda en el log.
Necesita una copia del harness con B2.3 (HARNESS_DIR_PRUEBA); sin ella el módulo se saltea con el motivo a la vista."""
import asyncio
import importlib.util
import logging
import os
import sqlite3
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402


@pytest.fixture(autouse=True)
def _avisos_b23_de_cero(monkeypatch):
    """`nh._AVISADO_3` anota el id() de cada broker sin B2.3 que ya quedó en el log. Python reusa el id de un objeto liberado,
    así que el broker falso de una prueba podía heredar el id del de la prueba anterior y el aviso no salía: la guarda diaria
    del CI falló así el 18/12 (corrida 18, `[alta_nivel_boton]`, 1 de 725). Cada prueba arranca con la cuenta vacía."""
    monkeypatch.setattr(nh, "_AVISADO_3", set())


def _b21():
    ya = sys.modules.get("test_notas_harness_bot")
    if ya is not None:
        return ya
    spec = importlib.util.spec_from_file_location("test_notas_harness_bot", os.path.join(RAIZ_BOT, "tests", "test_notas_harness_bot.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["test_notas_harness_bot"] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop("test_notas_harness_bot", None)
        raise
    return mod


B21 = _b21()
_cf_spec = importlib.util.spec_from_file_location("_conftest_b23", os.path.join(RAIZ_BOT, "tests", "conftest.py"))
_cf = importlib.util.module_from_spec(_cf_spec)
_cf_spec.loader.exec_module(_cf)
with open(os.path.join(_cf.copia_del_harness(), "broker.py"), encoding="utf-8") as _f:
    if "def unificar_temas(" not in _f.read():
        pytest.skip("B2.3 · las pruebas NO corrieron: la copia del harness (%s) no tiene broker.unificar_temas. Apuntá "
                    "HARNESS_DIR_PRUEBA a un harness con B2.3." % _cf.copia_del_harness(), allow_module_level=True)

main_mod, bot = B21.main_mod, B21.bot                                    # los fixtures de B2.1
Caso = B21.Caso

FECHA = "2026-11-29"
SALIO = "Ese resumen ya salió al canal: no cambié nada."


# ── base: temas y finde ───────────────────────────────────────────────────────────────────────────────────────────────

def _tema(h, nombre, nivel="dia", estado="activo", n_notas=0, parent_id=None):
    c = sqlite3.connect(h.db)
    with c:
        cur = c.execute("INSERT INTO temas (nombre, nivel, estado, n_notas, primera_vez, ultima_vez, creado_por, parent_id) "
                        "VALUES (?,?,?,?,?,?,?,?)", (nombre, nivel, estado, n_notas, "2026-11-01T10:00:00",
                                                     "2026-11-02T10:00:00", "editor", parent_id))
    c.close()
    return cur.lastrowid


def _sembrar(h):
    ids = {}
    ids["a"] = _tema(h, "Inflación", "semana", n_notas=9)
    ids["b"] = _tema(h, "Dólar", "dia", n_notas=4)
    ids["b1"] = _tema(h, "Dólar blue", "dia", n_notas=2, parent_id=ids["b"])
    ids["c"] = _tema(h, "Monotributo", "mes", n_notas=4, parent_id=0)
    ids["e"] = _tema(h, "Viejo", "anio", estado="cerrado", n_notas=3)
    ids["f"] = _tema(h, "Ñandú", "dia", estado="lista_negra", n_notas=1)
    ids["g"] = _tema(h, "Ácido", "dia", estado="lista_negra", n_notas=0)
    return ids


def _finde(h, status="pending"):
    c = sqlite3.connect(h.db)
    with c:
        c.execute("INSERT INTO finde_approval (date, status, summary_text, publish_at, feedback, tg_msg_id, updated_at) "
                  "VALUES (?,?,?,?,?,?,?)", (FECHA, status, "Un resumen", FECHA + "T09:00:00", None, 77,
                                             "2026-11-29T11:00:00+00:00"))
    c.close()


def _finde_fila(h):
    c = sqlite3.connect(h.db)
    try:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM finde_approval WHERE date=?", (FECHA,)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def _n_notas(h, tid):
    c = sqlite3.connect(h.db)
    try:
        return c.execute("SELECT n_notas FROM temas WHERE id=?", (tid,)).fetchone()[0]
    finally:
        c.close()


def _comparable(h, foto):
    """Como B2.1 (_sin_updated_at: content parseado, sin updated_at de jobs, fechas de «ahora» por su forma) y además sin el
    updated_at de finde_approval: el broker lo escribe con zona (+00:00) y el bot de antes sin zona; nadie lo lee."""
    out = B21._sin_updated_at(h, foto)
    for f in out.get("finde_approval", []):
        f.pop("updated_at", None)
    return out


# ── correr ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _correr(bot, correr, *, b23, sembrar=None, finde=None, broker_nh=None):
    """Una corrida sobre una base NUEVA (mismos ids en cada corrida), con NOTAS_HARNESS y NOTAS_HARNESS_2 prendidas (como en
    producción) y NOTAS_HARNESS_3 = `b23`. `correr(m, mundo, ids)` hace lo del caso."""
    bot.mp.setenv("NOTAS_HARNESS_2", "1")
    if b23:
        bot.mp.setenv("NOTAS_HARNESS_3", "1")
    else:
        bot.mp.delenv("NOTAS_HARNESS_3", raising=False)
    ids = {}

    def _antes(h, jid, mundo):
        ids.update(_sembrar(h) if sembrar is not False else {})
        if finde:
            _finde(h, finde)

    async def _c(m, jid, mundo):
        await correr(m, mundo, ids)
    return B21._correr(bot, Caso("b23", "curado", _c, None, antes=_antes), prendida=True, broker_nh=broker_nh), ids


def _edito(data):
    async def _c(m, mundo, ids):
        await m.handle_edito_button(mundo.boton(data.format(**ids)), mundo.ctx)
    return _c


def _fap(accion):
    async def _c(m, mundo, ids):
        await m.on_finde_approval_cb(mundo.boton("fap_%s:%s" % (accion, FECHA)), mundo.ctx)
    return _c


def _texto_finde(clave, t):
    async def _c(m, mundo, ids):
        mundo.user_data[clave] = FECHA
        await m.handle_link(mundo.texto(t), mundo.ctx)
    return _c


def _con_ids(ud, ids):
    return {k: (ids[v] if isinstance(v, str) and v in ids else v) for k, v in ud.items()}


def _texto_edito(ud, t):
    async def _c(m, mundo, ids):
        mundo.user_data.update(_con_ids(ud, ids))
        await m.handle_link(mundo.texto(t), mundo.ctx)
    return _c


def _edito_con(ud, data):
    async def _c(m, mundo, ids):
        mundo.user_data.update(_con_ids(ud, ids))
        await m.handle_edito_button(mundo.boton(data.format(**ids)), mundo.ctx)
    return _c


def _helper(nombre, *args):
    """Una función _edito_* directa (lo que llaman los handlers), con argumentos que pueden ser claves de ids."""
    async def _c(m, mundo, ids):
        reales = [ids[a] if isinstance(a, str) and a in ids else a for a in args]
        mundo.devuelto = await asyncio.to_thread(getattr(m, nombre), *reales)
    return _c


# ── (a) prendida = apagada ────────────────────────────────────────────────────────────────────────────────────────────

IGUALES = [
    ("lista_temas", _edito("edito_main")),
    ("lista_negra", _edito("edito_negras")),
    ("ficha_tema", _edito("edito_tema_{b}")),
    ("subtemas", _edito("edito_subtemas_{b}")),
    ("hacer_independiente", _edito("edito_indep_{b1}")),
    ("cambiar_padre", _edito("edito_setpadre_{c}_{a}")),
    ("nivel", _edito("edito_setnivel_{a}_breaking")),
    ("cerrar", _edito("edito_cerrar_{a}")),
    ("lista_negra_poner", _edito("edito_negra_{a}")),
    ("reactivar", _edito("edito_activar_{f}")),
    ("renombrar_texto", _texto_edito({"edito_rename_id": "a"}, "  IPC mayorista  ")),
    ("alta_nivel_boton", _edito_con({"edito_add_nombre": "Tarifas", "edito_add_parent_id": None}, "edito_addnivel_semana")),
    ("alta_sub_nivel_boton", _edito_con({"edito_add_nombre": "Dólar cripto", "edito_add_parent_id": "b"}, "edito_addnivel_dia")),
    ("unificar_selector", _edito("edito_unificar_{b}")),
    ("unificar", _edito("edito_unif_{b}_{a}")),
    ("get_temas", _helper("_edito_get_temas")),
    ("get_negras", _helper("_edito_get_negras")),
    ("get_subtemas", _helper("_edito_get_subtemas", "b")),
    ("count_subtemas", _helper("_edito_count_subtemas", "b")),
    ("get_tema", _helper("_edito_get_tema", "a")),
    ("get_tema_no_existe", _helper("_edito_get_tema", 999)),
    ("set_parent", _helper("_edito_set_parent", "c", "a")),
    ("set_estado", _helper("_edito_set_tema_estado", "f", "activo")),
    ("set_nivel", _helper("_edito_set_tema_nivel", "a", "mes")),
    ("renombrar", _helper("_edito_rename_tema", "a", "  IPC  ")),
    ("alta_nueva", _helper("_edito_upsert_tema", "Tarifas", "semana", None)),
    ("alta_existente", _helper("_edito_upsert_tema", "Ñandú", "mes", None)),
    ("alta_con_padre", _helper("_edito_upsert_tema", "Dólar blue", "semana", "a")),
    ("finde_aprobar", _fap("aprobar")),
    ("finde_nopub", _fap("nopub")),
    ("finde_cancel", _fap("cancel")),
    ("finde_corregir_boton", _fap("corregir")),
    ("finde_reprog_boton", _fap("reprog")),
    ("finde_corregir_texto", _texto_finde("awaiting_finde_corr", "Más corto y sin adjetivos")),
    ("finde_reprog_texto", _texto_finde("awaiting_finde_reprog", "10:30")),
    ("finde_reprog_texto_malo", _texto_finde("awaiting_finde_reprog", "diez y media")),
]


@pytest.mark.parametrize("nombre,correr", IGUALES, ids=[n for n, _ in IGUALES])
def test_prendida_hace_lo_mismo_que_apagada(bot, nombre, correr):
    finde = "pending" if nombre.startswith("finde") else None
    apagada, _ = _correr(bot, correr, b23=False, finde=finde)
    prendida, _ = _correr(bot, correr, b23=True, finde=finde)
    assert _comparable(bot.h, prendida.despues) == _comparable(bot.h, apagada.despues)
    assert prendida.mundo.salida == apagada.mundo.salida
    assert prendida.mundo.teclados == apagada.mundo.teclados
    assert prendida.mundo.devuelto == apagada.mundo.devuelto or nombre == "unificar"
    if nombre.startswith("finde") and nombre not in ("finde_corregir_boton", "finde_reprog_boton", "finde_reprog_texto_malo"):
        assert prendida.despues != prendida.antes          # cambió algo (no es una prueba vacía)


def test_la_ficha_de_un_tema_que_no_existe_da_none_igual(bot):
    r, _ = _correr(bot, _helper("_edito_get_tema", 999), b23=True)
    assert r.mundo.devuelto is None


# ── (b) unificar dos veces ────────────────────────────────────────────────────────────────────────────────────────────

async def _dos_veces(m, mundo, ids):
    for _ in range(2):
        await m.handle_edito_button(mundo.boton("edito_unif_%d_%d" % (ids["b"], ids["a"])), mundo.ctx)


def test_unificar_dos_veces_prendida_no_suma_dos_veces(bot):
    r, ids = _correr(bot, _dos_veces, b23=True)
    assert _n_notas(bot.h, ids["a"]) == 9 + 4
    assert r.mundo.salida[-1] == nh.texto_tema("ya_cerrado")


def test_unificar_dos_veces_apagada_suma_dos_veces_como_siempre(bot):
    _r, ids = _correr(bot, _dos_veces, b23=False)
    assert _n_notas(bot.h, ids["a"]) == 9 + 4 + 4


def test_unificar_un_tema_cerrado_prendida_no_toca_nada(bot):
    r, ids = _correr(bot, _edito("edito_unif_{e}_{a}"), b23=True)
    assert r.despues == r.antes
    assert r.mundo.salida == [nh.texto_tema("ya_cerrado")]


# ── (c) el finde que ya salió ─────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("correr", [_fap("aprobar"), _fap("nopub"), _fap("cancel"), _fap("corregir"), _fap("reprog"),
                                    _texto_finde("awaiting_finde_corr", "Otro texto"),
                                    _texto_finde("awaiting_finde_reprog", "11:15")],
                         ids=["aprobar", "nopub", "cancel", "corregir", "reprog", "texto_corregir", "texto_reprog"])
def test_finde_que_ya_salio_prendida_no_cambia_nada_y_lo_dice(bot, correr):
    r, _ = _correr(bot, correr, b23=True, sembrar=False, finde="posted")
    assert r.despues == r.antes
    assert r.mundo.salida == [SALIO]
    assert "awaiting_finde_corr" not in r.mundo.user_data and "awaiting_finde_reprog" not in r.mundo.user_data


def test_finde_que_ya_salio_apagada_lo_aprueba_como_siempre(bot):
    """Lo de antes, para que se vea qué cambia: el botón lo pasa a 'aprobado' y le dice a Leo que sale a las 09:00 (ya salió).
    No se publica dos veces: el publicador ya desmarcó las notas del día (finde_tg=0) y lo vuelve a cerrar sin postear."""
    r, _ = _correr(bot, _fap("aprobar"), b23=False, sembrar=False, finde="posted")
    assert _finde_fila(bot.h)["status"] == "aprobado"
    assert r.mundo.salida[-1].startswith("✅ Aprobado")


def test_finde_sin_registro_prendida_no_inventa_uno(bot):
    r, _ = _correr(bot, _fap("aprobar"), b23=True, sembrar=False)
    assert _finde_fila(bot.h) is None
    assert r.mundo.salida == [nh.texto_finde("no_existe")]


# ── (d) harness sin B2.3 ──────────────────────────────────────────────────────────────────────────────────────────────

class _BrokerSinB23:
    """El broker de B2.2 (sin unificar_temas ni finde_approval_cambiar): todo lo demás, del de verdad."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, k):
        if k in ("unificar_temas", "finde_approval_cambiar", "get_temas_raiz", "get_temas_lista_negra", "contar_subtemas",
                 "get_tema", "set_tema_nivel", "renombrar_tema", "alta_tema_leo"):
            raise AttributeError(k)
        return getattr(self._real, k)


_POR_NOMBRE = dict(IGUALES)


@pytest.mark.parametrize("nombre", ["unificar", "finde_aprobar", "finde_corregir_texto", "alta_nivel_boton"])
def test_harness_sin_b23_va_por_el_camino_de_antes_y_lo_anota(bot, caplog, nombre):
    correr = _POR_NOMBRE[nombre]
    finde = "pending" if nombre.startswith("finde") else None
    apagada, _ = _correr(bot, correr, b23=False, finde=finde)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        sin, _ = _correr(bot, correr, b23=True, finde=finde, broker_nh=_BrokerSinB23(bot.h.broker))
    assert B21._byte_a_byte(sin.despues) == B21._byte_a_byte(apagada.despues)
    assert sin.mundo.salida == apagada.mundo.salida
    assert any("no tiene B2.3" in r.getMessage() for r in caplog.records)


def test_apagada_no_toca_el_broker(bot):
    """Con NOTAS_HARNESS_3 apagada, ningún lugar de B2.3 le pide nada nuevo al broker (ni siquiera lo mira)."""
    class Vigilado:
        def __init__(self, real):
            self._real = real

        def __getattr__(self, k):
            if k in ("unificar_temas", "finde_approval_cambiar", "finde_approval_get", "get_temas_raiz", "alta_tema_leo"):
                raise AssertionError("con la bandera apagada se llamó a broker.%s" % k)
            return getattr(self._real, k)
    for _n, correr in IGUALES:
        _correr(bot, correr, b23=False, finde="pending", broker_nh=Vigilado(bot.h.broker))


def test_el_bloque_muerto_de_etiquetas_en_la_cola_ya_no_esta():
    """awaiting_cola_tags_for: nadie lo ponía (B2.3 lo borró en vez de pasarlo por el broker)."""
    src = "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))   # B1.5: y las ramas de handle_link
    assert "awaiting_cola_tags_for" not in src


def test_harness_sin_b23_queda_en_el_log_una_sola_vez(monkeypatch, caplog):
    """Revisión B2.3, ⚪1: /edito cuenta los subtemas de cada tema de la página; con la bandera prendida y el harness viejo, el
    aviso salía una vez por tema (y el auditor lee los WARNING del journal). Ahora, una vez por harness cargado."""
    viejo = types.SimpleNamespace()                      # sin unificar_temas ni finde_approval_cambiar
    monkeypatch.setenv("NOTAS_HARNESS_3", "1")
    monkeypatch.setattr(nh, "_BROKER", viejo)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        assert [nh.broker_3() for _ in range(10)] == [None] * 10
    assert sum("no tiene B2.3" in r.getMessage() for r in caplog.records) == 1
