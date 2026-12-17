# -*- coding: utf-8 -*-
"""B4.4 y B4.5 (17/12/2026): lo que hace la cola con la bandera B4_TARJETA PRENDIDA, sin red ni harness (corre también en el CI).

handle_button de verdad con un broker, un notas_harness.cambiar y un Telegram de mentira (los de test_b4_divergencias_bot.py).
Con la bandera apagada (por defecto) todo es lo de siempre: eso lo prueba test_b4_tarjeta_harness_bot.py contra el main.py de antes
(git show 4def332) y contra una base real del harness; acá, que apagada no cambia lo que los xfail de test_b4_divergencias_bot.py
dicen que falla y que prendida hace lo nuevo."""
import asyncio
import json
import os
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tarjeta_nota_bot as tj  # noqa: E402
from test_b4_divergencias_bot import (  # noqa: E402,F401  (main es un fixture: pytest lo toma de acá)
    CHAT, USUARIO, NS, _Broker, _Toque, _callbacks, _job, _textos, main)


def _run(c):
    return asyncio.run(c)


@pytest.fixture
def prendida(monkeypatch):
    monkeypatch.setenv("B4_TARJETA", "1")


def _tocar(main, monkeypatch, data, job, *, cambiar=None, congelado=False, pesos=None, user_data=None):
    """Un botón tocado. `cambiar` (opcional) reemplaza a notas_harness.cambiar y anota cada llamada en q.cambios."""
    br = _Broker(job, pesos)
    if not hasattr(br, "dequeue_cola"):
        br.dequeue_cola = lambda limit=20: [job]
    monkeypatch.setitem(sys.modules, "broker", br)
    q = _Toque(data, congelado)
    q.cambios = []

    def _cambiar(job_id, **kw):
        q.cambios.append((job_id, kw))
        if cambiar is not None:
            return cambiar(job_id, **kw)
        actual = json.loads(job["content_json"] or "{}")
        p = kw.get("patch")
        q.escrituras.append(p(actual) if callable(p) else dict(p or {}))
        return {"estado": "ok", "content": actual, "wp_post_id": job.get("wp_post_id"), "stage": job["stage"],
                "title": job["title"]}
    monkeypatch.setattr(main._nh, "cambiar", _cambiar)
    ctx = NS(user_data=dict(user_data or {}), chat_data={}, bot=NS())
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    return q, br, ctx


# ── los botones retirados contestan y no hacen nada ─────────────────────────────────────────────────────────────────────

CONTENIDO = ["h_cola_portada:1", "h_cola_formato:1", "h_cola_cats:1", "h_cola_setcat:1:94", "h_cola_tags:1", "h_cola_kw_add:1",
             "h_cola_kw_back:1", "h_cola_kw_up:1:pymes", "h_cola_kw_dn:1:pymes", "h_cola_kw_rm:1:pymes", "h_cola_kw_del:1:pymes"]
SIN_ACCION = ["h_cola_process_list", "h_cola_process_pend", "h_cola_process_all", "h_cola_stop_pub"]


@pytest.mark.parametrize("data", CONTENIDO)
def test_un_boton_de_contenido_viejo_contesta_y_no_escribe(main, monkeypatch, prendida, data):
    q, br, ctx = _tocar(main, monkeypatch, data, _job({"matched_kw": ["pymes"], "category_ids": [94]}))
    assert "Esto se corrige desde la tarjeta del briefing o con /editar" in q.respuestas
    assert q.cambios == [] and q.escrituras == [] and br.llamadas == []
    assert not q.textos and not q.teclados and ctx.user_data == {}      # no abre esperas ni repinta nada


@pytest.mark.parametrize("data", SIN_ACCION)
def test_procesar_y_cancelar_publicador_ya_no_hacen_nada(main, monkeypatch, prendida, data):
    q, br, ctx = _tocar(main, monkeypatch, data, _job({}, etapa="publicacion"))
    assert "Ese botón ya no hace nada" in q.respuestas
    assert q.cambios == [] and br.llamadas == [] and not q.textos


def test_un_h_cola_que_ya_no_existe_contesta_con_la_bandera_prendida(main, monkeypatch, prendida):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_algo_viejo:1", _job({}))
    assert "Ese botón ya no hace nada" in q.respuestas and q.cambios == []


def test_el_aviso_llega_aunque_el_callback_ya_estaba_contestado(main, monkeypatch, prendida):
    """handle_button contesta el callback al entrar y Telegram acepta una sola respuesta: si la segunda falla, va como mensaje."""
    q = _Toque("h_cola_portada:1")
    visto = []

    async def _answer(texto=None, show_alert=False, **k):
        if texto:
            raise RuntimeError("query ya contestada")

    async def _reply(texto, **k):
        visto.append(texto)
    q.answer, q.message.reply_text = _answer, _reply
    _run(main._tj_avisar(q, tj.AVISO_CONTENIDO))
    assert visto == [tj.AVISO_CONTENIDO]


# ── D1, D9: una sola tarjeta y un solo teclado ──────────────────────────────────────────────────────────────────────────

def test_d1_la_cola_muestra_el_formato_que_de_verdad_se_publica(main, monkeypatch, prendida):
    q, _, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job({}, hilo=2))
    assert "Continua" in q.textos[-1]
    q1, _, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job({}, hilo=1))
    assert "Continua" not in q1.textos[-1]


def test_d9_volver_y_destino_repintan_exactamente_el_mismo_teclado(main, monkeypatch, prendida):
    cont = {"original_title": "El título de antes"}                     # título cambiado: «↩ Restaurar original»
    j = _job(cont, title="El título nuevo")
    q_back, _, _ = _tocar(main, monkeypatch, "h_cola_back:1", j)
    esperado = tj.teclado_cola(j)
    assert q_back.teclados[-1] == esperado
    for data in ("h_cola_set:1:ahora", "h_cola_set:1:finde", "h_cola_set:1:auto"):
        q, _, _ = _tocar(main, monkeypatch, data, j)
        assert q.teclados[-1] == esperado, data
    cbs = _callbacks(esperado)
    assert "h_cola_restore_title:1" in cbs and "h_cola_change_title:1" not in cbs


def test_el_teclado_de_la_cola_vuelve_al_origen(main, monkeypatch, prendida):
    q, _, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job({}), user_data={"cola_back_src": "pendientes"})
    assert _callbacks(q.teclados[-1])[-1] == "h_cola_ver_pendientes"
    q, _, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job({}, wp_post_id=5))
    assert "h_cola_redes:1" in _callbacks(q.teclados[-1]) and _callbacks(q.teclados[-1])[-1] == "h_cola_main_panel"


# ── D12: el destino ya no termina en «Error interno» ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("dest", ["auto", "ahora", "hoy_portada", "hoy_normal", "mejor_horario", "finde", "recurrencia_a"])
def test_d12_cambiar_el_destino_no_termina_en_error_interno(main, monkeypatch, prendida, dest):
    j = _job({}, agent_suggestion=json.dumps({"pub_dest": "hoy_normal", "reasoning": "el agente"}))
    q, br, _ = _tocar(main, monkeypatch, "h_cola_set:1:" + dest, j, congelado=True)       # PTB: CallbackQuery inmutable
    assert "Error interno" not in q.respuestas
    sugerencias = [kw for t, kw in br.llamadas if t == "sugerencia"]
    assert len(sugerencias) == 1
    assert sugerencias[0]["pub_dest"] == ("hoy_normal" if dest == "auto" else dest)
    assert q.teclados and q.textos                                         # la tarjeta quedó repintada


def test_un_destino_que_no_existe_no_escribe_nada(main, monkeypatch, prendida):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_set:1:inventado", _job({}), congelado=True)
    assert "Ese botón ya no hace nada" in q.respuestas and not [x for x in br.llamadas if x[0] == "sugerencia"]


def test_programar_una_fecha_abre_la_misma_espera_de_siempre(main, monkeypatch, prendida):
    q, _, ctx = _tocar(main, monkeypatch, "h_cola_set:1:fecha", _job({}), congelado=True)
    assert ctx.user_data.get("awaiting_cola_prog_for") == 1


# ── D11: descartar solo en cola o redacción ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("etapa", ["done", "rejected", "curado", "publicacion", "sin_imagen"])
def test_d11_descartar_no_toca_una_nota_que_no_esta_en_cola_ni_en_redaccion(main, monkeypatch, prendida, etapa):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_discard:1", _job({}, etapa=etapa, wp_post_id=123))
    assert q.cambios == [] and not [x for x in br.llamadas if x[0] == "etapa"]
    assert any(r and r.startswith("No cambió nada") for r in q.respuestas)


@pytest.mark.parametrize("etapa", ["cola", "redaccion"])
def test_d11_descartar_una_nota_de_cola_o_redaccion_la_rechaza_con_la_guarda(main, monkeypatch, prendida, etapa):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_discard:1", _job({}, etapa=etapa))
    assert q.cambios == [(1, {"stage": "rejected", "desde": ("cola", "redaccion")})]
    assert "🚫 Descartado" in q.respuestas


def test_descartar_una_nota_frenada_entre_la_lectura_y_la_escritura_no_la_toca(main, monkeypatch, prendida):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_discard:1", _job({}, etapa="cola"),
                      cambiar=lambda j, **k: {"estado": "frenada", "stage": "cola", "content": {}, "title": "x", "wp_post_id": None})
    assert not [x for x in br.llamadas if x[0] == "etapa"]
    assert q.avisos == [tj._nh.FRENADA] and "🚫 Descartado" not in q.respuestas


def test_descartar_sin_la_api_de_notas_usa_el_broker_como_siempre(main, monkeypatch, prendida):
    q, br, _ = _tocar(main, monkeypatch, "h_cola_discard:1", _job({}, etapa="cola"), cambiar=lambda j, **k: None)
    assert [x for x in br.llamadas if x[0] == "etapa"] == [("etapa", "rejected")]


# ── el ✏️ de las listas solo mira ───────────────────────────────────────────────────────────────────────────────────────

def test_ver_una_nota_de_pendientes_solo_deja_cancelar_y_foto(main, monkeypatch, prendida):
    q, _, _ = _tocar(main, monkeypatch, "h_cola_ver:1:p", _job({}, etapa="sin_imagen"))
    assert _callbacks(q.teclados[-1]) == ["h_img_url:1", "h_cola_cancel_job:1", "h_cola_ver_pendientes"]
    assert q.cambios == []
    q, _, _ = _tocar(main, monkeypatch, "h_cola_ver:1:g", _job({}, etapa="redaccion"))
    assert _callbacks(q.teclados[-1]) == ["h_cola_cancel_job:1", "h_cola_ver_programadas"]


def test_el_menu_de_la_cola_es_solo_para_ver(main, monkeypatch, prendida):
    nh = main._nh
    monkeypatch.setattr(nh, "contar", lambda **k: 2)
    q, _, _ = _tocar(main, monkeypatch, "h_cola_main_panel", _job({}))
    cbs = _callbacks(q.teclados[-1])
    assert "h_cola_notas_a_procesar" in cbs and "h_cola_ver_pendientes" in cbs and "h_cola_ver_programadas" in cbs
    assert not [c for c in cbs if "process" in c or "stop_pub" in c]


def test_ver_las_notas_en_cola_manda_una_tarjeta_con_el_teclado_unico(main, monkeypatch, prendida):
    j = _job({"portada": True, "category_ids": [94]})
    br_bot = []

    async def _send(**k):
        br_bot.append(k)
        return NS(message_id=9)
    monkeypatch.setattr(main._nh, "cambiar", lambda *a, **k: None)
    q = _Toque("h_cola_notas_a_procesar")
    br = _Broker(j)
    br.dequeue_cola = lambda limit=20: [j]
    monkeypatch.setitem(sys.modules, "broker", br)
    ctx = NS(user_data={}, chat_data={}, bot=NS(send_message=_send))
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    assert len(br_bot) == 1 and br_bot[0]["reply_markup"] == tj.teclado_cola(j, "notas")
    cabecera = _callbacks(q.teclados[-1])
    assert "h_cola_process_all" not in cabecera and "🚀" not in q.textos[-1]
    assert "PORTADA DEL DÍA" in br_bot[0]["text"] and "Economía" in br_bot[0]["text"]       # informa, no se toca


# ── el título: restaurar con el código compartido ───────────────────────────────────────────────────────────────────────

def test_restaurar_el_titulo_de_una_nota_que_ya_salio_corrige_tambien_el_post_vivo(main, monkeypatch, prendida):
    web = []
    monkeypatch.setattr(main, "update_post", lambda pid, payload: web.append((pid, payload)) or True)
    j = _job({"original_title": "El original"}, title="El nuevo", etapa="done", wp_post_id=55)
    q, _, _ = _tocar(main, monkeypatch, "h_cola_restore_title:1", j,
                     cambiar=lambda i, **k: {"estado": "ok", "stage": "done", "title": "El original", "content": {},
                                             "wp_post_id": 55})
    assert web == [(55, {"title": "El original", "meta": {"rank_math_title": main._meta_safe("El original")}})]
    assert any("también en la web" in (r or "") for r in q.respuestas)


def test_restaurar_sin_original_lo_dice(main, monkeypatch, prendida):
    q, _, _ = _tocar(main, monkeypatch, "h_cola_restore_title:1", _job({}),
                     cambiar=lambda i, **k: {"estado": "sin_original", "stage": "cola", "title": "x", "content": {}, "wp_post_id": None})
    assert "No hay título original guardado" in q.respuestas


def test_restaurar_un_titulo_de_una_nota_frenada_no_toca_nada(main, monkeypatch, prendida):
    web = []
    monkeypatch.setattr(main, "update_post", lambda *a: web.append(a) or True)
    q, _, _ = _tocar(main, monkeypatch, "h_cola_restore_title:1", _job({}, etapa="done", wp_post_id=5),
                     cambiar=lambda i, **k: {"estado": "frenada", "stage": "rejected", "title": "x", "content": {}, "wp_post_id": 5})
    assert web == [] and q.avisos == [tj._nh.FRENADA]


# ── lo que no cambia: Publicar, Ir a redacción y el título nuevo siguen igual ───────────────────────────────────────────

def test_publicar_y_la_cola_sin_la_bandera_no_cambian(main, monkeypatch):
    monkeypatch.delenv("B4_TARJETA", raising=False)
    j = _job({}, etapa="done", wp_post_id=1)
    q, br, _ = _tocar(main, monkeypatch, "h_cola_discard:1", j)       # apagada: rechaza en cualquier etapa, como siempre (D11)
    assert [x for x in br.llamadas if x[0] == "etapa"] == [("etapa", "rejected")]
    q, br, _ = _tocar(main, monkeypatch, "h_cola_portada:1", _job({}))
    assert "Esto se corrige desde la tarjeta del briefing o con /editar" not in q.respuestas
