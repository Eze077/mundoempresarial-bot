# -*- coding: utf-8 -*-
"""B4.4 y B4.5 (17/12/2026): la tarjeta de la cola contra una harness.db REAL (como test_notas_harness_bot.py: mismos Telegram,
WordPress y fotos de mentira, mismos handlers reales de main.py).

  (a) con B4_TARJETA APAGADA, byte a byte lo mismo que el main.py de 4def332 (git show; sin la historia de git se saltea): la base
      entera, y todo lo que el bot dijo, mostró y llamó;
  (b) con B4_TARJETA prendida, hace lo nuevo (descartar con filtro de etapa, destino sin «Error interno», título compartido);
  (c) con B4_TARJETA prendida, una nota frenada por Leo sigue sin moverse (la guarda de B2 se queda);
  (d) con B4_TARJETA prendida, los botones retirados no tocan la base.

Necesita una copia del harness con broker.cambiar_nota (HARNESS_DIR_PRUEBA): sin ella el módulo se saltea, como el de B2.1."""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_notas_harness_bot import (  # noqa: E402,F401  (los fixtures se toman de acá)
    CASOS, CONTENT, FOTO_URL, BIEN, Caso, _byte_a_byte, _correr, _sin_updated_at, boton, bot, foto, main_mod, texto)

BASE_B4 = "4def332"           # main.py de antes de B4.3 (lo que corre hoy en producción)
_ANTES = {}


@pytest.fixture
def main_antes_b4(main_mod):
    """El main.py de 4def332 (git show), cargado aparte. Sin la historia de git (CI con clon corto), se saltea."""
    if "m" not in _ANTES:
        _ANTES["m"] = None
        try:
            src = subprocess.run(["git", "-C", RAIZ_BOT, "show", BASE_B4 + ":main.py"], capture_output=True, check=True,
                                 timeout=60).stdout
        except Exception:
            src = None
        if src:
            carpeta = tempfile.mkdtemp(prefix="main-antes-b4-")
            ruta = os.path.join(carpeta, "main_antes_b4.py")
            try:      # las ramas de las esperas también son las de antes (main ata SU esperas_texto a sus globals)
                et = subprocess.run(["git", "-C", RAIZ_BOT, "show", BASE_B4 + ":esperas_texto.py"], capture_output=True,
                                    check=True, timeout=60).stdout
            except Exception:
                et = None
            if et:
                with open(os.path.join(carpeta, "esperas_texto_antes_b4.py"), "wb") as f:
                    f.write(et)
                src = src.replace(b"import esperas_texto as _et", b"import esperas_texto_antes_b4 as _et", 1)
                sys.path.insert(0, carpeta)
            with open(ruta, "wb") as f:
                f.write(src)
            spec = importlib.util.spec_from_file_location("main_antes_b4", ruta)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _ANTES["m"] = mod
    if _ANTES["m"] is None:
        pytest.skip("no está el main.py de antes de B4.3 (git show %s)" % BASE_B4)
    return _ANTES["m"]


def _sin(h, jid, mundo, sugerencia=None, **columnas):
    c = sqlite3.connect(h.db)
    with c:
        for k, v in dict(columnas, agent_suggestion=json.dumps(sugerencia or {"pub_dest": "hoy_normal", "reasoning": "el agente"})).items():
            c.execute("UPDATE jobs SET %s=? WHERE id=?" % k, (v, jid))
    c.close()


def _con_sugerencia(h, jid, mundo):
    _sin(h, jid, mundo)


def _vencida(h, jid, mundo):
    _sin(h, jid, mundo, pub_date="2027-01-05T10:00:00")


def _salio(h, jid, mundo):
    _sin(h, jid, mundo, wp_post_id=4321, wp_url="https://ejemplo.test/n")


CT = dict(CONTENT, original_title="El título de antes")
EFECTO = lambda r, h: True      # noqa: E731  (acá se compara contra el main de antes: el efecto lo dicen los otros tests)

# Todo lo que la cola ofrece o ofrecía, más las esperas que B4.5 junta de a pares.
CASOS_B4 = [
    Caso("cola_confirm", "cola", boton("h_cola_confirm:{j}"), EFECTO, antes=_con_sugerencia),
    Caso("cola_change", "cola", boton("h_cola_change:{j}"), EFECTO, antes=_con_sugerencia),
    Caso("cola_set_ahora", "cola", boton("h_cola_set:{j}:ahora"), EFECTO, antes=_con_sugerencia),
    Caso("cola_set_fecha", "cola", boton("h_cola_set:{j}:fecha"), EFECTO),
    Caso("cola_skip", "cola", boton("h_cola_skip:{j}"), EFECTO),
    Caso("cola_portada", "cola", boton("h_cola_portada:{j}"), EFECTO),
    Caso("cola_formato", "cola", boton("h_cola_formato:{j}"), EFECTO),
    Caso("cola_cats", "cola", boton("h_cola_cats:{j}"), EFECTO),
    Caso("cola_setcat", "cola", boton("h_cola_setcat:{j}:94"), EFECTO),
    Caso("cola_tags", "cola", boton("h_cola_tags:{j}"), EFECTO),
    Caso("cola_kw_add", "cola", boton("h_cola_kw_add:{j}"), EFECTO),
    Caso("cola_kw_back", "cola", boton("h_cola_kw_back:{j}"), EFECTO),
    Caso("cola_kw_up", "cola", boton("h_cola_kw_up:{j}:pymes"), EFECTO),
    Caso("cola_kw_dn", "cola", boton("h_cola_kw_dn:{j}:pymes"), EFECTO),
    Caso("cola_kw_rm", "cola", boton("h_cola_kw_rm:{j}:pymes"), EFECTO),
    Caso("cola_kw_del", "cola", boton("h_cola_kw_del:{j}:pymes"), EFECTO),
    Caso("cola_restore_title", "cola", boton("h_cola_restore_title:{j}"), EFECTO, content=CT),
    Caso("cola_restore_title_sin_original", "cola", boton("h_cola_restore_title:{j}"), EFECTO),
    Caso("cola_change_title", "cola", boton("h_cola_change_title:{j}"), EFECTO),
    Caso("cola_discard", "cola", boton("h_cola_discard:{j}"), EFECTO),
    Caso("cola_discard_salida", "done", boton("h_cola_discard:{j}"), EFECTO, antes=_salio),
    Caso("cola_redes_sin_salir", "cola", boton("h_cola_redes:{j}"), EFECTO),
    Caso("cola_main_panel", "cola", boton("h_cola_main_panel"), EFECTO),
    Caso("cola_notas_a_procesar", "cola", boton("h_cola_notas_a_procesar"), EFECTO, antes=_con_sugerencia),
    Caso("cola_process_list", "cola", boton("h_cola_process_list"), EFECTO),
    Caso("cola_process_pend", "redaccion", boton("h_cola_process_pend"), EFECTO),
    Caso("cola_process_all", "cola", boton("h_cola_process_all"), EFECTO),
    Caso("cola_ver_programadas", "redaccion", boton("h_cola_ver_programadas"), EFECTO, antes=_vencida),
    Caso("cola_ver_pendientes", "redaccion", boton("h_cola_ver_pendientes"), EFECTO),
    Caso("cola_cancel_job", "redaccion", boton("h_cola_cancel_job:{j}"), EFECTO),
    Caso("cola_stop_pub", "publicacion", boton("h_cola_stop_pub"), EFECTO),
    Caso("cola_back", "cola", boton("h_cola_back:{j}"), EFECTO, antes=_con_sugerencia),
    Caso("cola_back_pendientes", "redaccion", boton("h_cola_back:{j}", lambda j: {"cola_back_src": "pendientes"}), EFECTO),
    Caso("img_url", "sin_imagen", boton("h_img_url:{j}"), EFECTO),
    Caso("brief_title", "curado", texto("awaiting_brief_title_for", BIEN), EFECTO),
    Caso("cola_title", "cola", texto("awaiting_cola_title_for", BIEN, {"awaiting_cola_title_prompt_id": 5}), EFECTO),
    Caso("cola_title_salida", "done", texto("awaiting_cola_title_for", BIEN), EFECTO, antes=_salio),
    Caso("cola_prog", "cola", texto("awaiting_cola_prog_for", "30/05/2027 18:30"), EFECTO),   # sin el año, el de antes falla (int(None))
    Caso("cola_prog_no_entiende", "cola", texto("awaiting_cola_prog_for", "cuando puedas"), EFECTO),
    Caso("brief_prog_no_entiende", "curado", texto("awaiting_brief_prog_for", "cuando puedas"), EFECTO),
    Caso("img_url_texto", "sin_imagen", texto("awaiting_img_url_for", FOTO_URL), EFECTO),
    Caso("wm_foto_url_mala", "curado", texto("awaiting_wm_foto_for", "no es una url"), EFECTO),
]
CASOS_OFF = CASOS_B4 + [c for c in CASOS if c.nombre not in {x.nombre for x in CASOS_B4}]


def _espera(user_data):
    """user_data sin la hora a la que se abrió cada espera (cambia de una corrida a otra)."""
    d = json.loads(json.dumps(user_data, default=str))
    for e in (d.get("_b1_esperas") or {}).get("entradas", []):
        e.pop("desde", None)
    return d


def _prender(bot, **extra):
    bot.mp.setenv("B4_TARJETA", "1")
    for k, v in extra.items():
        bot.mp.setenv(k, v)


# ── (a) apagada: byte a byte el main de antes ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("prendida_b2", [False, True], ids=["B2_apagada", "B2_prendida"])
@pytest.mark.parametrize("caso", CASOS_OFF, ids=repr)
def test_apagada_es_byte_a_byte_el_main_de_4def332(main_antes_b4, bot, caso, prendida_b2):
    bot.mp.delenv("B4_TARJETA", raising=False)
    bot.mp.setenv("NOTAS_HARNESS_2", "1") if prendida_b2 else bot.mp.delenv("NOTAS_HARNESS_2", raising=False)
    antes = _correr(bot, caso, prendida=prendida_b2, m=main_antes_b4)
    ahora = _correr(bot, caso, prendida=prendida_b2)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)        # content_json crudo incluido
    assert ahora.mundo.estado() == antes.mundo.estado()
    assert _espera(ahora.mundo.user_data) == _espera(antes.mundo.user_data)


@pytest.mark.parametrize("valor", ["0", "no", "off", "false", "", "2", "prendida"])
def test_una_bandera_que_no_es_un_si_explicito_es_apagada(main_antes_b4, bot, valor):
    caso = next(c for c in CASOS_B4 if c.nombre == "cola_discard_salida")
    bot.mp.setenv("B4_TARJETA", valor)
    ahora = _correr(bot, caso, prendida=False)
    bot.mp.delenv("B4_TARJETA")
    antes = _correr(bot, caso, prendida=False, m=main_antes_b4)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues) and ahora.fila["stage"] == "rejected"


# ── (b) prendida: lo nuevo ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("prendida_b2", [False, True], ids=["B2_apagada", "B2_prendida"])
def test_descartar_rechaza_una_nota_de_la_cola_y_de_redaccion(bot, prendida_b2):
    _prender(bot)
    for etapa in ("cola", "redaccion"):
        r = _correr(bot, Caso("d", etapa, boton("h_cola_discard:{j}"), EFECTO), prendida=prendida_b2)
        assert r.fila["stage"] == "rejected" and "🚫 Descartado" in r.mundo.respuestas


@pytest.mark.parametrize("etapa", ["done", "curado", "publicacion", "sin_imagen", "rejected"])
@pytest.mark.parametrize("prendida_b2", [False, True], ids=["B2_apagada", "B2_prendida"])
def test_d11_descartar_una_tarjeta_vieja_no_toca_una_nota_de_otra_etapa(bot, etapa, prendida_b2):
    _prender(bot)
    r = _correr(bot, Caso("d", etapa, boton("h_cola_discard:{j}"), EFECTO, antes=_salio), prendida=prendida_b2)
    assert r.despues == r.antes
    assert any(x.startswith("No cambió nada") for x in r.mundo.respuestas)


def test_d12_el_destino_se_guarda_y_la_tarjeta_se_repinta(bot):
    _prender(bot)
    for dest in ("ahora", "finde", "hoy_portada"):
        r = _correr(bot, Caso("s", "cola", boton("h_cola_set:{j}:" + dest), EFECTO, antes=_con_sugerencia), prendida=True)
        sug = json.loads(r.fila["agent_suggestion"])
        assert sug["pub_dest"] == dest and "Destino cambiado manualmente" in sug["reasoning"]
        assert r.fila["stage"] == "cola"                                  # el destino NO mueve la nota
        assert any("🤖" in x and "CAPA" in x for x in r.mundo.salida)
    r = _correr(bot, Caso("s", "cola", boton("h_cola_set:{j}:auto"), EFECTO, antes=_con_sugerencia), prendida=True)
    assert json.loads(r.fila["agent_suggestion"])["pub_dest"] == "hoy_normal" and r.fila["stage"] == "cola"


def test_restaurar_el_titulo_con_la_api_nueva(bot):
    _prender(bot, NOTAS_HARNESS_2="1")
    r = _correr(bot, Caso("t", "cola", boton("h_cola_restore_title:{j}"), EFECTO, content=CT), prendida=True)
    assert r.fila["title"] == "El título de antes" and "original_title" not in r.content
    assert any("🤖" in x or "CAPA" in x for x in r.mundo.salida)          # repintó la tarjeta


def test_las_listas_miran_en_vez_de_editar(bot):
    _prender(bot)
    r = _correr(bot, Caso("l", "sin_imagen", boton("h_cola_ver_pendientes"), EFECTO), prendida=True)
    kb = r.mundo.estado()
    assert r.despues == r.antes and kb["salida"]            # solo mira


# ── (c) prendida: una nota frenada sigue sin moverse ────────────────────────────────────────────────────────────────────

FRENADA = [
    ("confirm", "h_cola_confirm:{j}"), ("skip", "h_cola_skip:{j}"), ("discard", "h_cola_discard:{j}"),
    ("set_ahora", "h_cola_set:{j}:ahora"), ("set_auto", "h_cola_set:{j}:auto"), ("restore_title", "h_cola_restore_title:{j}"),
    ("cancel_job", "h_cola_cancel_job:{j}"), ("ver", "h_cola_ver:{j}:p"), ("back", "h_cola_back:{j}"),
]


@pytest.mark.parametrize("prendida_b2", [False, True], ids=["B2_apagada", "B2_prendida"])
@pytest.mark.parametrize("nombre,data", FRENADA, ids=[n for n, _ in FRENADA])
def test_una_frenada_no_se_mueve_con_la_tarjeta_nueva(bot, nombre, data, prendida_b2):
    if nombre == "cancel_job" and not prendida_b2:
        pytest.skip("❌ Cancelar es de B2.1 y no cambia: con NOTAS_HARNESS apagada escribe como siempre (lo prueba test_notas_harness_bot)")
    _prender(bot, NOTAS_HARNESS_2="1")
    caso = Caso(nombre, "cola", boton(data), EFECTO, content=CT, antes=_con_sugerencia)
    r = _correr(bot, caso, prendida=prendida_b2, frenar=True)
    assert bot.h.broker.fue_frenado(r.jid) is True
    assert r.despues == r.antes, "se movió: " + nombre


# ── (d) los botones retirados no tocan la base ──────────────────────────────────────────────────────────────────────────

RETIRADOS = [(n.replace("h_cola_", ""), d) for n, d in (
    ("h_cola_portada", "h_cola_portada:{j}"), ("h_cola_formato", "h_cola_formato:{j}"), ("h_cola_cats", "h_cola_cats:{j}"),
    ("h_cola_setcat", "h_cola_setcat:{j}:94"), ("h_cola_tags", "h_cola_tags:{j}"), ("h_cola_kw_add", "h_cola_kw_add:{j}"),
    ("h_cola_kw_back", "h_cola_kw_back:{j}"), ("h_cola_kw_up", "h_cola_kw_up:{j}:pymes"), ("h_cola_kw_dn", "h_cola_kw_dn:{j}:pymes"),
    ("h_cola_kw_rm", "h_cola_kw_rm:{j}:pymes"), ("h_cola_kw_del", "h_cola_kw_del:{j}:pymes"),
    ("h_cola_process_list", "h_cola_process_list"), ("h_cola_process_pend", "h_cola_process_pend"),
    ("h_cola_process_all", "h_cola_process_all"), ("h_cola_stop_pub", "h_cola_stop_pub"))]


@pytest.mark.parametrize("nombre,data", RETIRADOS, ids=[n for n, _ in RETIRADOS])
def test_un_boton_retirado_no_toca_la_base_ni_abre_una_espera(bot, nombre, data):
    _prender(bot)
    r = _correr(bot, Caso(nombre, "publicacion", boton(data), EFECTO), prendida=True)
    assert r.despues == r.antes
    assert r.mundo.user_data == {}
    assert any(x in ("Esto se corrige desde la tarjeta del briefing o con /editar", "Ese botón ya no hace nada")
               for x in r.mundo.respuestas)
    assert not r.mundo.llamadas and not r.mundo.subidas


# ── B4.5: las esperas de a pares, con la bandera prendida y una base real ────────────────────────────────────────────────

ESPERAS = [
    Caso("brief_title", "curado", texto("awaiting_brief_title_for", BIEN),
         lambda r, h: r.fila["title"] == BIEN and r.content["title_locked"] is True and r.content["original_title"]),
    Caso("cola_title", "cola", texto("awaiting_cola_title_for", BIEN),
         lambda r, h: r.fila["title"] == BIEN and r.content["title_locked"] is True and r.content["original_title"]),
    Caso("brief_prog", "curado", texto("awaiting_brief_prog_for", "30/05/2027 18:30"),
         lambda r, h: r.content["pub_dest_override"] == "fecha" and r.content["pub_date_override"] == "2027-05-30T18:30:00"),
    Caso("cola_prog_sin_anio", "cola", texto("awaiting_cola_prog_for", "30/05 18:30"),
         lambda r, h: r.fila["stage"] == "redaccion" and r.fila["pub_dest"] == "fecha" and r.fila["pub_date"].endswith("-05-30T18:30:00")),
    Caso("wm_foto_url", "curado", texto("awaiting_wm_foto_for", FOTO_URL),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "curado"),
    Caso("wm_foto", "curado", foto("awaiting_wm_foto_for"),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "curado"),
    Caso("img_url_foto", "sin_imagen", foto("awaiting_img_url_for"),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "publicacion"),
    Caso("img_use", "sin_imagen", boton("h_img_use:{j}", lambda j: {"pending_img_url_%d" % j: FOTO_URL}),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "publicacion"),
    Caso("img_use_sin_marca", "sin_imagen", boton("h_img_use:{j}", lambda j: {"pending_img_url_%d" % j: FOTO_URL}),
         lambda r, h: r.content["image_id_override"] == 9001 and r.fila["stage"] == "publicacion", content=dict(CONTENT, sin_watermark=True)),
]


@pytest.mark.parametrize("prendida_b2", [False, True], ids=["B2_apagada", "B2_prendida"])
@pytest.mark.parametrize("caso", ESPERAS, ids=repr)
def test_las_esperas_de_a_pares_hacen_lo_esperado_con_una_base_real(bot, caso, prendida_b2):
    _prender(bot, NOTAS_HARNESS_2="1" if prendida_b2 else "0")
    r = _correr(bot, caso, prendida=prendida_b2)
    assert caso.efecto(r, bot.h), (r.fila, r.content)


@pytest.mark.parametrize("caso", ESPERAS, ids=repr)
def test_una_frenada_no_se_mueve_con_las_esperas_nuevas(bot, caso):
    _prender(bot, NOTAS_HARNESS_2="1")
    r = _correr(bot, caso, prendida=True, frenar=True)
    assert bot.h.broker.fue_frenado(r.jid) is True
    assert r.despues == r.antes, "se movió: " + caso.nombre

