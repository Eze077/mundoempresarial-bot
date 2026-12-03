# -*- coding: utf-8 -*-
"""B2.2 (3/12/2026): el título (fijarlo desde el briefing, la tarjeta o la cola; restaurarlo; la corrección ortográfica), la
instrucción, la capa, la nota manual directa y las altas de notas desde un tweet o un evento pasan por el broker del harness
(`cambiar_nota` con `columnas`/`decidir`, y `alta_nota`) con NOTAS_HARNESS_2 prendida.

Corre los handlers REALES de main.py contra una harness.db REAL en tmp, con lo de mentira de test_notas_harness_bot.py (B2.1):
Telegram, WordPress y las subidas son de mentira, tg_notify está bloqueado y no se puede salir a la red. Por cada lugar:
  (a) frenada + banderas prendidas: no se mueve NADA y el bot contesta «Está frenada (⛔)…»;
  (b) no frenada: prendidas hace lo mismo que apagadas (y lo que se espera);
  (c) NOTAS_HARNESS_2 apagada: byte a byte el main.py de antes de B2.2 (con NOTAS_HARNESS prendida y apagada);
  (d) un harness sin B2.2 (no se bajó todavía): el camino de antes, y queda en el log.
Necesita una copia del harness con B2.2 (HARNESS_DIR_PRUEBA); sin ella el módulo se saltea con el motivo a la vista."""
import asyncio
import importlib.util
import json
import logging
import os
import subprocess
import sys
import tempfile
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import notas_harness as nh  # noqa: E402


def _b21():
    """test_notas_harness_bot.py (B2.1): Mundo, Caso, _correr y los fixtures. Si no puede correr, este tampoco (mismo motivo)."""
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
_cf_spec = importlib.util.spec_from_file_location("_conftest_b22", os.path.join(RAIZ_BOT, "tests", "conftest.py"))
_cf = importlib.util.module_from_spec(_cf_spec)
_cf_spec.loader.exec_module(_cf)
with open(os.path.join(_cf.copia_del_harness(), "broker.py"), encoding="utf-8") as _f:
    if "def alta_nota(" not in _f.read():
        pytest.skip("B2.2 · las pruebas NO corrieron: la copia del harness (%s) no tiene broker.alta_nota. Apuntá "
                    "HARNESS_DIR_PRUEBA a un harness con B2.2." % _cf.copia_del_harness(), allow_module_level=True)

main_mod, bot = B21.main_mod, B21.bot                                    # los fixtures de B2.1
Caso, boton, texto, MAL, BIEN, CONTENT = B21.Caso, B21.boton, B21.texto, B21.MAL, B21.BIEN, B21.CONTENT
_sin_updated_at, _byte_a_byte = B21._sin_updated_at, B21._byte_a_byte

BASE_B22 = "d138f33"            # main.py de antes de B2.2 (B2.1 + B3 paso 0)
LEO = "Un título que escribió Leo"


# ── correr con las dos banderas ─────────────────────────────────────────────────────────────────────────────────────

def _correr(bot, caso, *, b21, b22, m=None, frenar=False, broker_nh=None):
    """Una corrida de B2.1 (`_correr`: base nueva, Telegram y WordPress de mentira) con NOTAS_HARNESS=`b21` y
    NOTAS_HARNESS_2=`b22`. update_post (WordPress) queda anotado en mundo.llamadas."""
    m = m or bot.m
    if b22:
        bot.mp.setenv("NOTAS_HARNESS_2", "1")
    else:
        bot.mp.delenv("NOTAS_HARNESS_2", raising=False)
    previo = caso.antes

    def _antes(h, jid, mundo):
        bot.mp.setattr(m, "update_post", lambda pid, payload: mundo.llamadas.append(("update_post", pid, payload.get("title")))
                       or True)
        if previo:
            previo(h, jid, mundo)
    c2 = Caso(caso.nombre, caso.etapa, caso.correr, caso.efecto, content=caso.content, antes=_antes)
    return B21._correr(bot, c2, prendida=b21, m=m, frenar=frenar, broker_nh=broker_nh)


def _columnas(**cols):
    def _a(h, jid, mundo):
        import sqlite3
        c = sqlite3.connect(h.db)
        with c:
            c.execute("UPDATE jobs SET %s WHERE id=?" % ", ".join("%s=?" % k for k in cols), (*cols.values(), jid))
        c.close()
    return _a


def _publicada(h, jid, mundo):
    _columnas(wp_post_id=4242, wp_url="https://ejemplo.com.ar/publicada")(h, jid, mundo)


async def _ortit(m, jid, mundo):
    await m.handle_ortit_button(mundo.boton("ortit:%d" % jid), mundo.ctx)


def _con_original(**extra):
    return dict(CONTENT, original_title="El título de la fuente", title_locked=True, **extra)


ORTO = dict(CONTENT, title=MAL, orto_titulo={"de": MAL, "a": BIEN})

CASOS = [
    # D · título
    Caso("brief_title", "curado", texto("awaiting_brief_title_for", LEO),
         lambda r, h: r.fila["title"] == LEO and r.content["title"] == LEO and r.content["title_locked"] is True
         and r.content["original_title"] == CONTENT["title"]),
    Caso("cur_inst_titulo", "curado", texto("awaiting_inst_for", "Título: " + LEO),
         lambda r, h: r.fila["title"] == LEO and r.content["title_locked"] is True and r.fila["instructions"] is None),
    Caso("cola_title", "cola", texto("awaiting_cola_title_for", LEO),
         lambda r, h: r.fila["title"] == LEO and r.content["original_title"] == CONTENT["title"]
         and not any(c[0] == "update_post" for c in r.mundo.llamadas)),
    Caso("cola_title_publicada", "done", texto("awaiting_cola_title_for", LEO),
         lambda r, h: r.fila["title"] == LEO and ("update_post", 4242, LEO) in r.mundo.llamadas, antes=_publicada),
    Caso("cola_restore_title", "cola", boton("h_cola_restore_title:{j}"),
         lambda r, h: r.fila["title"] == "El título de la fuente" and "original_title" not in r.content,
         content=_con_original()),
    Caso("ortit", "curado", _ortit,
         lambda r, h: r.fila["title"] == BIEN and r.content["title"] == BIEN and "orto_titulo" not in r.content,
         content=ORTO),
    Caso("ortit_publicada", "done", _ortit,
         lambda r, h: r.fila["title"] == BIEN and ("update_post", 4242, BIEN) in r.mundo.llamadas,
         content=ORTO, antes=_publicada),
    # F · instrucción
    Caso("cur_inst", "curado", texto("awaiting_inst_for", "Enfocá en el impacto para las pymes"),
         lambda r, h: r.fila["instructions"] == "Enfocá en el impacto para las pymes"
         and r.content["instructions"] == "Enfocá en el impacto para las pymes" and r.fila["title"] == CONTENT["title"]),
    # G · capa (prender y apagar)
    Caso("cur_capa", "curado", boton("h_cur_capa:{j}:3"), lambda r, h: r.content["hilo"] == 3 and r.fila["hilo"] == 3),
    Caso("cur_capa_apagar", "curado", boton("h_cur_capa:{j}:2"),
         lambda r, h: r.content["hilo"] is None and r.fila["hilo"] is None, content=dict(CONTENT, hilo=2)),
]
FRENABLES = [c for c in CASOS if c.etapa != "done"]                     # una publicada no se puede frenar (frenar_job)

# las que no tienen un handler propio que mirar en una frenada (la manual directa la frena antes h_cur_approve)
MANUAL = Caso("manual_directa", "curado", boton("h_cur_approve:{j}"),
              lambda r, h: r.fila["stage"] == "publicacion" and r.fila["instructions"] == "programar:2026-12-24T10:00"
              and r.content["es_nota_manual"] is True,
              content=dict(CONTENT, es_nota_manual=True, pub_date_override="2026-12-24T10:00"))
MANUAL_YA = Caso("manual_directa_publicar_ya", "curado", boton("h_cur_approve:{j}"),
                 lambda r, h: r.fila["stage"] == "publicacion" and r.fila["instructions"] is None,
                 content=dict(CONTENT, es_nota_manual=True))
TODOS = CASOS + [MANUAL, MANUAL_YA]


# ── main.py de antes de B2.2 ────────────────────────────────────────────────────────────────────────────────────────

_ANTES = {}


@pytest.fixture
def main_b21(main_mod):
    if "m" not in _ANTES:
        _ANTES["m"] = None
        try:
            src = subprocess.run(["git", "-C", RAIZ_BOT, "show", BASE_B22 + ":main.py"], capture_output=True,
                                 check=True, timeout=60).stdout
        except Exception:
            src = None
        if src:
            ruta = os.path.join(tempfile.mkdtemp(prefix="main-antes-b22-"), "main_antes_b22.py")
            with open(ruta, "wb") as f:
                f.write(src)
            spec = importlib.util.spec_from_file_location("main_antes_b22", ruta)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _ANTES["m"] = mod
    if _ANTES["m"] is None:
        pytest.skip("no está el main.py de antes de B2.2 (git show %s)" % BASE_B22)
    return _ANTES["m"]


# ── (a) frenada ─────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("caso", FRENABLES, ids=repr)
def test_una_frenada_no_cambia_y_el_bot_lo_dice(bot, caso):
    r = _correr(bot, caso, b21=True, b22=True, frenar=True)
    assert r.despues == r.antes                                          # ni título, ni instrucción, ni capa, ni content
    assert bot.h.broker.fue_frenado(r.jid) is True
    assert any(nh.FRENADA in str(t) for t in r.mundo.salida), r.mundo.salida
    assert not any(c[0] == "update_post" for c in r.mundo.llamadas)      # ni la web


def test_la_manual_directa_sobre_una_frenada_no_programa_nada(bot):
    """Antes: update_stage no tocaba la frenada, pero la instrucción «programar:…» se escribía igual y el bot decía «programada».
    (Al botón no llega: h_cur_approve frena antes lo que no está en 'curado'. Esto es la función, por si la llama otro lado.)"""
    h = bot.h
    _correr(bot, Caso("vacia", "curado", lambda m, j, mu: asyncio.sleep(0), None), b21=True, b22=True)
    jid = h.nota("curado", dict(CONTENT, es_nota_manual=True, pub_date_override="2026-12-24T10:00"))
    h.frenar(jid)
    antes = h.foto_db()
    txt = bot.m._publicar_nota_manual_directo(jid, h.content(jid))
    assert txt == nh.FRENADA and h.foto_db() == antes


# ── (b) prendidas = apagadas ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("caso", TODOS, ids=repr)
def test_prendidas_hace_lo_mismo_que_apagadas(bot, caso):
    apagada = _correr(bot, caso, b21=False, b22=False)
    assert caso.efecto(apagada, bot.h), (apagada.fila, apagada.content, apagada.mundo.salida)
    prendida = _correr(bot, caso, b21=True, b22=True)
    assert caso.efecto(prendida, bot.h), (prendida.fila, prendida.content, prendida.mundo.salida)
    assert _sin_updated_at(bot.h, prendida.despues) == _sin_updated_at(bot.h, apagada.despues)
    assert prendida.mundo.estado() == apagada.mundo.estado()
    assert nh.FRENADA not in prendida.mundo.salida


# ── (c) NOTAS_HARNESS_2 apagada: el main de antes ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("b21", [False, True], ids=["b21_apagada", "b21_prendida"])
@pytest.mark.parametrize("caso", TODOS, ids=repr)
def test_b22_apagada_es_byte_a_byte_el_main_de_antes(main_b21, bot, caso, b21):
    antes = _correr(bot, caso, b21=b21, b22=False, m=main_b21)
    ahora = _correr(bot, caso, b21=b21, b22=False)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)
    assert ahora.mundo.estado() == antes.mundo.estado()


@pytest.mark.parametrize("caso", [c for c in CASOS if c.nombre in ("brief_title", "cur_inst", "ortit", "cola_restore_title")],
                         ids=repr)
def test_b22_apagada_sobre_una_frenada_hace_lo_de_antes(main_b21, bot, caso):
    antes = _correr(bot, caso, b21=False, b22=False, m=main_b21, frenar=True)
    ahora = _correr(bot, caso, b21=False, b22=False, frenar=True)
    assert _byte_a_byte(ahora.despues) == _byte_a_byte(antes.despues)
    assert ahora.mundo.estado() == antes.mundo.estado()


# ── (d) harness sin B2.2 ────────────────────────────────────────────────────────────────────────────────────────────

def _broker_b21(h):
    """El broker de B2.1: cambiar_nota sin columnas ni decidir, y sin alta_nota."""
    sin = types.ModuleType("broker_b21")
    sin.__dict__.update({k: v for k, v in vars(h.broker).items() if k not in ("alta_nota", "COLUMNAS_NOTA")})
    real = h.broker.cambiar_nota

    def cambiar_nota(job_id, *, stage=None, patch=None, quitar=(), desde=None, excepto=None):
        return real(job_id, stage=stage, patch=patch, quitar=quitar, desde=desde, excepto=excepto)
    sin.cambiar_nota = cambiar_nota
    return sin


@pytest.mark.parametrize("caso", TODOS, ids=repr)
def test_harness_sin_b22_cae_al_camino_de_antes_y_lo_anota(main_b21, bot, caso, caplog):
    antes = _correr(bot, caso, b21=True, b22=False, m=main_b21, broker_nh=None)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        ahora = _correr(bot, caso, b21=True, b22=True, broker_nh=_broker_b21(bot.h))
    assert _sin_updated_at(bot.h, ahora.despues) == _sin_updated_at(bot.h, antes.despues)
    assert ahora.mundo.estado() == antes.mundo.estado()
    assert any("no tiene B2.2" in x.getMessage() for x in caplog.records if x.name == "notas_harness")


# ── lo que depende de la fila de ahora ──────────────────────────────────────────────────────────────────────────────

def test_la_correccion_no_se_aplica_si_el_titulo_cambio_despues(bot):
    caso = Caso("ortit_titulo_cambio", "curado", _ortit, None, content=ORTO, antes=_columnas(title="Leo lo cambió a mano"))
    r = _correr(bot, caso, b21=True, b22=True)
    assert r.despues == r.antes and r.fila["title"] == "Leo lo cambió a mano"
    assert "El título cambió después de la sugerencia: no apliqué nada." in r.mundo.salida


def test_la_correccion_ya_aplicada(bot):
    r = _correr(bot, Caso("ortit_ya", "curado", _ortit, None), b21=True, b22=True)
    assert r.despues == r.antes and "Esa sugerencia ya no está (¿ya la aplicaste?)." in r.mundo.salida


def test_restaurar_sin_original(bot):
    r = _correr(bot, Caso("restore_sin", "cola", boton("h_cola_restore_title:{j}"), None), b21=True, b22=True)
    assert r.despues == r.antes and "No hay título original guardado" in r.mundo.respuestas


def test_el_original_se_guarda_una_sola_vez_aunque_leo_cambie_dos_veces(bot):
    async def _dos(m, jid, mundo):
        for t in ("Primero de Leo", "Segundo de Leo"):
            mundo.user_data["awaiting_brief_title_for"] = jid
            await m.handle_link(mundo.texto(t), mundo.ctx)
    r = _correr(bot, Caso("dos_titulos", "curado", _dos, None), b21=True, b22=True)
    assert r.fila["title"] == "Segundo de Leo" and r.content["original_title"] == CONTENT["title"]


def test_la_manual_directa_que_ya_salio_de_curado_no_se_vuelve_a_mover(bot):
    """Doble toque: la primera la mandó a 'publicacion'; la segunda (con la copia de antes) no la toca."""
    h = bot.h
    _correr(bot, Caso("vacia", "curado", lambda m, j, mu: asyncio.sleep(0), None), b21=True, b22=True)
    jid = h.nota("curado", dict(CONTENT, es_nota_manual=True))
    copia = h.content(jid)
    bot.m._publicar_nota_manual_directo(jid, dict(copia))
    antes = h.foto_db()
    assert bot.m._publicar_nota_manual_directo(jid, dict(copia)) == "La nota #%d ya cambió de etapa: no toqué nada." % jid
    assert h.foto_db() == antes


# ── H · altas ───────────────────────────────────────────────────────────────────────────────────────────────────────

TWEET = {"author_name": "Una Cámara Pyme", "handle": "camarapyme", "date": "3/12", "text": "Señales de reactivación en pymes",
         "url": "https://x.com/camarapyme/status/1"}
EVENTO = {"nombre": "Encuentro de pymes", "fotos": [91, 92], "links": ["https://youtu.be/x"], "notas": ["Nota de campo"],
          "transcripts": [{"orador": "Ana", "texto": "Hola"}, {"orador": "Beto", "texto": "Chau"}], "instr": "Tono cálido"}


def _altas(bot, b22, m=None, b21=False, broker_nh=None):
    m = m or bot.m
    r = _correr(bot, Caso("vacia", "curado", lambda mm, j, mu: asyncio.sleep(0), None), b21=b21, b22=b22, m=m,
                broker_nh=broker_nh)
    h = bot.h
    ids = [m._enqueue_tweet_nota(TWEET, "Destacá la reactivación", "un gráfico", 55)]
    ids += m._enqueue_evento(dict(EVENTO), "multi")
    ids += m._enqueue_evento(dict(EVENTO), "one")
    ids.append(m._enqueue_tweet_nota(TWEET, "", "", None))                  # el mismo tweet otra vez: nota nueva, como antes
    return r.jid, ids, h.foto_db()


def test_las_altas_prendida_hacen_lo_mismo_que_apagada(bot):
    _, ids_ap, foto_ap = _altas(bot, False)
    _, ids_pr, foto_pr = _altas(bot, True)
    assert ids_pr == ids_ap and len(set(ids_pr)) == 5
    assert _sin_updated_at(bot.h, foto_pr) == _sin_updated_at(bot.h, foto_ap)
    f = bot.h.fila(ids_pr[0])
    assert (f["stage"], f["source_url"], f["score"], f["hilo"]) == ("curado", TWEET["url"], 8.0, 3)
    assert "Señales" in f["content_json"] and "Destacá la reactivación" in f["instructions"]


def test_las_altas_apagada_son_byte_a_byte_las_de_antes(main_b21, bot):
    _, ids_antes, foto_antes = _altas(bot, False, m=main_b21)
    _, ids_ahora, foto_ahora = _altas(bot, False)
    assert ids_ahora == ids_antes and _byte_a_byte(foto_ahora) == _byte_a_byte(foto_antes)


def test_las_altas_con_un_harness_sin_b22_van_por_el_insert_de_antes(main_b21, bot, caplog):
    _, _, foto_antes = _altas(bot, False, m=main_b21)
    with caplog.at_level(logging.WARNING, logger="notas_harness"):
        _, _, foto_ahora = _altas(bot, True, broker_nh=_broker_b21(bot.h))
    assert _byte_a_byte(foto_ahora) == _byte_a_byte(foto_antes)
    assert any("no tiene B2.2" in x.getMessage() for x in caplog.records if x.name == "notas_harness")


def test_titulo_en_la_cola_sobre_una_frenada_borra_el_mensaje_que_lo_pedia(bot):
    """Revisión B2.2 (⚪4): el aviso «Está frenada» sale y el mensaje que pedía el título no queda en el chat."""
    caso = Caso("cola_title_prompt", "cola", texto("awaiting_cola_title_for", LEO, {"awaiting_cola_title_prompt_id": 71}), None)
    r = _correr(bot, caso, b21=True, b22=True, frenar=True)
    assert r.despues == r.antes and 71 in r.mundo.borrados
    assert any(nh.FRENADA in str(t) for t in r.mundo.salida)
