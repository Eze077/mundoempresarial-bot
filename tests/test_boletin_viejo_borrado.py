# -*- coding: utf-8 -*-
"""Boletín viejo (edición semanal, h_ed_*) borrado del bot el 30/11/2026, junto con eventos.edicion_semanal del harness.
Que no quede ningún camino que lo llame y que un botón viejo que quedó en el chat conteste algo cierto."""
import os

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src():
    return "\n".join(open(os.path.join(RAIZ_BOT, _f), encoding="utf-8").read() for _f in ("main.py", "esperas_texto.py"))   # B1.5: y las ramas de handle_link


def test_no_queda_el_flujo_viejo():
    src = _src()
    for simbolo in ("_edicion_callback", "def _ed_mod", "def _ed_kb", "_ed_mod()", "_ed_kb(", '"awaiting_ed"',
                    "awaiting_bol_pregunta", "E.ajustar_edicion", "E.confirmar_edicion", "from agents import eventos as _e\n"):
        assert simbolo not in src, simbolo


def test_un_boton_h_ed_viejo_dice_que_ya_no_hace_nada():
    src = _src()
    i = src.index('if query.data.startswith("h_ed_"):')
    bloque = src[i:src.index("return", i) + 6]
    assert "ya no funciona" in bloque and "se retiró" in bloque and "Frenar" not in bloque and "return" in bloque
    # el despacho del boletín v2 (h_bv2_) se conserva
    assert 'if query.data.startswith(("h_bv2_", "h_bhg_", "h_ea_")):' in src
