# -*- coding: utf-8 -*-
"""B2.1 (3/12/2026): lo de la guarda de frenado del bot que se prueba SIN el harness (corre también en el CI del bot): el módulo
notas_harness por dentro, que el botón «Publicar sin foto» ya no exista y que cada escritura de los grupos A, B, C y E pase por
notas_harness (con `desde` donde un botón viejo podría mover una nota que ya salió). Los handlers de verdad contra una harness.db
real están en test_notas_harness_bot.py (necesitan la copia del harness: en el CI del bot se saltean, con el motivo a la vista)."""
import asyncio
import logging
import os
import sys

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402


# ── lo que se borró ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_el_boton_publicar_sin_foto_ya_no_existe():
    src = "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))   # B1.5: y las ramas de handle_link
    for viejo in ("h_img_skip", "skip_image", "Publicar sin foto", "publicando sin imagen"):
        assert viejo not in src, viejo
    for queda in ('action_img == "h_img_search"', 'action_img == "h_img_url"', 'action_img == "h_img_wpid"',
                  'action_img == "h_img_use"'):
        assert queda in src, queda


def test_cada_escritura_de_etapa_o_content_de_los_grupos_A_B_C_E_pasa_por_notas_harness():
    """Las 13 escrituras viejas siguen (bandera apagada), pero cada una detrás de un `_nh.cambiar`/`_save_state` que corre antes."""
    src = "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))   # B1.5: y las ramas de handle_link
    assert src.count("_nh.cambiar(") >= 20 and src.count("_nh.no_se_movio(") >= 30
    assert "import notas_harness as _nh" in src


def test_los_botones_que_mueven_la_etapa_miran_desde_donde():
    """Revisión de B2.1 (🟡1 y 🟡4): la guarda de frenado no cubre un botón viejo sobre una nota que ya salió (o que volvió al
    circuito porque Leo reenvió el link). Cada uno dice desde qué etapas puede mover la nota."""
    src = "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))   # B1.5: y las ramas de handle_link
    assert src.count('desde=("descubrimiento",)') == 2                  # /edito: promover y descartar
    assert src.count("excepto=_nh.TERMINALES") == 1                     # cancelar un pendiente o una programada
    assert src.count("desde=_nh.DESDE_FOTO") == 4                       # h_img_wpid, h_img_use y la foto después de h_img_url + B4.5: _tj_subir_foto (3 en B4.7)
    assert src.count('desde=("curado",)') == 3                          # 🔀 Consolidar (la nota y los ecos) y, B2.2, la manual directa
    assert nh.TERMINALES == ("done", "rejected") and not hasattr(nh, "VIVAS")
    assert set(nh.DESDE_FOTO) == {"done", "sin_imagen", "publicacion"}
    assert "curado" not in nh.DESDE_FOTO and "cola" not in nh.DESDE_FOTO


# ── notas_harness por dentro ────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("valor,esperado", [(None, False), ("", False), ("0", False), ("dry", False), ("apagado", False),
                                            ("cualquiera", False), ("1", True), ("true", True), ("ON", True), ("sí", True),
                                            ("si", True), ("yes", True), (" 1 ", True)])
def test_la_bandera_es_estricta(monkeypatch, valor, esperado):
    if valor is None:
        monkeypatch.delenv("NOTAS_HARNESS", raising=False)
    else:
        monkeypatch.setenv("NOTAS_HARNESS", valor)
    assert nh.activo() is esperado


def test_apagada_no_toca_el_harness(monkeypatch):
    monkeypatch.delenv("NOTAS_HARNESS", raising=False)

    class Explota:
        def __getattr__(self, k):
            raise AssertionError("apagada no se mira el harness")
    monkeypatch.setattr(nh, "_BROKER", Explota())
    assert nh.cambiar(1, stage="curado") is None and nh.disponible() is False


def test_los_textos():
    assert nh.texto({"estado": "frenada"}, 7) == nh.FRENADA
    assert nh.texto({"estado": "no_existe"}, 7) == "No encontré la nota #7."
    assert nh.texto({"estado": "otra_etapa"}, 7) == "La nota #7 ya cambió de etapa: no toqué nada."
    for t in (nh.FRENADA, nh.texto({"estado": "no_existe"}, 7)):
        assert "_" not in t and "*" not in t                             # texto plano: sin Markdown que se rompa


def test_no_se_movio(caplog):
    class M:
        def __init__(self, falla=False):
            self.dichos, self.falla = [], falla

        async def reply_text(self, t, **kw):
            if self.falla:
                raise RuntimeError("Telegram caído")
            self.dichos.append(("reply", t, kw))

        async def edit_text(self, t, **kw):
            self.dichos.append(("edit", t, kw))
    m = M()
    assert asyncio.run(nh.no_se_movio(m, None, 1)) is False and m.dichos == []
    assert asyncio.run(nh.no_se_movio(m, {"estado": "ok"}, 1)) is False and m.dichos == []
    assert asyncio.run(nh.no_se_movio(m, {"estado": "frenada"}, 1)) is True
    assert asyncio.run(nh.no_se_movio(m, {"estado": "frenada"}, 1, editar=True)) is True
    assert m.dichos == [("reply", nh.FRENADA, {}), ("edit", nh.FRENADA, {})]  # sin parse_mode
    roto = M(falla=True)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        assert asyncio.run(nh.no_se_movio(roto, {"estado": "frenada"}, 1)) is True
    assert any("no pude avisar" in x.getMessage() for x in caplog.records)


def test_los_patch_de_listas_van_sobre_lo_que_hay():
    assert nh.sumar_a_lista("k", ["b", "c", "b"])({"k": ["a", "b"]}) == {"k": ["a", "b", "c"]}
    assert nh.sumar_a_lista("k", ["x"])({}) == {"k": ["x"]}
    assert nh.sacar_de_lista("k", "a")({"k": ["a", "b", "a"]}) == {"k": ["b"]}
    assert nh.sacar_de_lista("k", "a")({"k": None}) == {"k": []}
