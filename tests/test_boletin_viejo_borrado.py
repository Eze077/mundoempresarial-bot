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
    """B1.7 (14/12/2026): la rama de h_ed_ se borró de handle_button. Un botón h_ed_ que quedó en el chat es un botón sin
    rama: lo contesta la entrada de handle_button con la alerta «Ese botón ya no hace nada», y el mensaje queda como está."""
    import sys
    sys.path.insert(0, RAIZ_BOT)
    import ruteo_botones
    src = _src()
    assert '"h_ed_"' not in src and ruteo_botones.tiene_rama("h_ed_ok:5") is False
    assert ruteo_botones.ALERTA == "Ese botón ya no hace nada"
    entrada = src[src.index("async def handle_button("):]
    assert entrada.index("if not _rb.tiene_rama(query.data):") < entrada.index("await _rb.sin_dueno(query)") \
        < entrada.index("try:")
    # el despacho del boletín v2 (h_bv2_) se conserva
    assert 'if query.data.startswith(("h_bv2_", "h_bhg_", "h_ea_")):' in src
