# -*- coding: utf-8 -*-
"""B2.2 (3/12/2026): lo de notas_harness que se prueba SIN el harness (corre también en el CI del bot): la bandera aparte
(NOTAS_HARNESS_2), qué llamada va por qué bandera, que una llamada de B2.1 no le pasa nada nuevo a un harness de B2.1, el título
de Leo y su restauración, y que cada escritura de los grupos D, F, G y H esté detrás de notas_harness. Los handlers de verdad
contra una harness.db real están en test_notas_harness_b22_bot.py."""
import logging
import os
import sys

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402


class BrokerFalso:
    """Anota cada llamada. `b22=False`: un harness de B2.1 (cambiar_nota sin columnas ni decidir, sin alta_nota)."""

    def __init__(self, b22=True):
        self.llamadas = []
        if b22:
            self.COLUMNAS_NOTA = ("title", "instructions", "hilo")
            self.alta_nota = lambda *a: self.llamadas.append(("alta_nota", a)) or 41

    def cambiar_nota(self, job_id, **kw):
        self.llamadas.append(("cambiar_nota", job_id, kw))
        return {"estado": "ok"}


@pytest.fixture
def banderas(monkeypatch):
    def _poner(b21, b22, broker=None):
        for nombre, v in (("NOTAS_HARNESS", b21), ("NOTAS_HARNESS_2", b22)):
            if v:
                monkeypatch.setenv(nombre, "1")
            else:
                monkeypatch.delenv(nombre, raising=False)
        monkeypatch.setattr(nh, "_BROKER", broker)
        return broker
    return _poner


@pytest.mark.parametrize("valor,esperado", [(None, False), ("0", False), ("dry", False), ("apagada", False), ("1", True),
                                            ("sí", True), ("ON", True)])
def test_la_bandera_2_es_estricta_y_aparte(monkeypatch, valor, esperado):
    monkeypatch.setenv("NOTAS_HARNESS", "1")
    if valor is None:
        monkeypatch.delenv("NOTAS_HARNESS_2", raising=False)
    else:
        monkeypatch.setenv("NOTAS_HARNESS_2", valor)
    assert nh.activo(nh.BANDERA_2) is esperado and nh.activo() is True


def test_cada_llamada_va_por_su_bandera(banderas):
    b = banderas(True, False, BrokerFalso())
    assert nh.cambiar(1, stage="curado") == {"estado": "ok"}             # B2.1: NOTAS_HARNESS
    assert nh.cambiar(1, columnas={"hilo": 3}) is None                    # B2.2 con NOTAS_HARNESS_2 apagada
    assert nh.cambiar(1, decidir=nh.fijar_titulo("x")) is None
    assert nh.alta("curado", "u", "", {}, 8.0, 3, "i") is None
    assert [c[0] for c in b.llamadas] == ["cambiar_nota"]
    b = banderas(False, True, BrokerFalso())
    assert nh.cambiar(1, stage="curado") is None                          # B2.1 apagada
    assert nh.cambiar(1, columnas={"hilo": 3}) == {"estado": "ok"}
    assert nh.alta("curado", "u", "", {}, 8.0, 3, "i") == 41


def test_una_llamada_de_b21_no_le_pasa_nada_nuevo_al_harness(banderas):
    """El bot nuevo con un harness de B2.1: lo de B2.1 sigue andando (sin `columnas` ni `decidir` en la llamada)."""
    b = banderas(True, True, BrokerFalso(b22=False))
    nh.cambiar(5, stage="rejected", excepto=nh.TERMINALES)
    assert b.llamadas == [("cambiar_nota", 5, {"stage": "rejected", "patch": None, "quitar": (), "desde": None,
                                               "excepto": ("done", "rejected")})]


def test_un_harness_sin_b22_va_por_el_camino_de_antes_y_lo_anota(banderas, caplog):
    b = banderas(True, True, BrokerFalso(b22=False))
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        assert nh.cambiar(1, columnas={"title": "x"}) is None
        assert nh.alta("curado", "u", "", {}, 8.0, 3, "i") is None
    assert b.llamadas == []
    assert sum("no tiene B2.2" in r.getMessage() for r in caplog.records) == 2


def test_apagadas_no_miran_el_harness(banderas):
    class Explota:
        def __getattr__(self, k):
            raise AssertionError("apagada no se mira el harness")
    banderas(False, False, Explota())
    assert nh.cambiar(1, columnas={"title": "x"}) is None and nh.alta("c", "u", "", {}, 0, 0, None) is None
    assert nh.disponible(2) is False


def test_fijar_titulo_guarda_el_original_una_sola_vez():
    d = nh.fijar_titulo("De Leo")
    primera = d({"stage": "curado", "title": "De la fuente", "wp_post_id": None, "content": {"title": "De la fuente"}})
    assert primera == {"patch": {"title": "De Leo", "title_locked": True, "original_title": "De la fuente"},
                       "columnas": {"title": "De Leo"}}
    segunda = d({"stage": "curado", "title": "Otro", "wp_post_id": None, "content": {"original_title": "De la fuente"}})
    assert "original_title" not in segunda["patch"]
    assert d({"stage": "curado", "title": None, "wp_post_id": None, "content": {}})["patch"]["original_title"] == ""


def test_restaurar_titulo():
    d = nh.restaurar_titulo()
    assert d({"title": "De Leo", "content": {"original_title": "De la fuente", "title": "De Leo"}}) == {
        "quitar": ("original_title",), "columnas": {"title": "De la fuente"}}
    assert d({"title": "De Leo", "content": {}}) == "sin_original"


def test_cada_escritura_de_los_grupos_D_F_G_H_pasa_por_notas_harness():
    """Las escrituras viejas siguen (NOTAS_HARNESS_2 apagada), cada una detrás de un `_nh.cambiar`/`_nh.alta` que corre antes."""
    # B1.5: las ramas de las esperas de handle_link viven en esperas_texto.py: se cuentan los dos archivos, cada uno por su lado
    srcs = [open(os.path.join(RAIZ_BOT, f), encoding="utf-8").read() for f in ("main.py", "esperas_texto.py")]

    def cuenta(s):
        return sum(src.count(s) for src in srcs)
    assert cuenta("decidir=_nh.fijar_titulo(") == 3                       # briefing, tarjeta («título: …») y cola
    assert cuenta("decidir=_nh.restaurar_titulo()") == 1
    assert cuenta("decidir=_orto_decidir") == 1
    assert cuenta('columnas={"instructions": text_in}') == 1
    assert cuenta('columnas={"instructions": instr} if instr else {}') == 1
    assert cuenta('columnas={"hilo": _nuevo_hilo}') == 1
    assert cuenta("_nh.alta(") == 2                                      # tweet y evento
    # cada INSERT/UPDATE de título, instrucción o capa que queda está en el camino de la bandera apagada
    for src in srcs:
        for viejo in ("UPDATE jobs SET hilo", "UPDATE jobs SET instructions", "INSERT INTO jobs"):
            for i in [k for k in range(len(src)) if src.startswith(viejo, k)]:
                antes = src[max(0, i - 1500):i]
                assert "NOTAS_HARNESS_2 apagada" in antes or "_nh.alta(" in antes, (viejo, src[i - 200:i + 60])
