# -*- coding: utf-8 -*-
"""B4.5 (17/12/2026): las esperas del título, de programar y de la foto, con B4_TARJETA prendida: cada par (briefing / cola) llama a
UNA sola función. Las claves awaiting_* no cambian, se abren y se cierran por esperas_bot.poner/sacar y /cancelar las cierra.
Sin red ni harness (corre también en el CI): handle_link / handle_photo_message / handle_button de verdad con un broker, un
notas_harness.cambiar y un Telegram de mentira."""
import asyncio
import json
import os
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import esperas_bot as esp  # noqa: E402
import tarjeta_nota_bot as tj  # noqa: E402
from test_b4_divergencias_bot import CHAT, USUARIO, NS, _Broker, _Toque, _job, main  # noqa: E402,F401

FRENADA = {"estado": "frenada", "stage": "rejected", "content": {}, "title": "x", "wp_post_id": None}


def _run(c):
    return asyncio.run(c)


@pytest.fixture
def prendida(monkeypatch):
    monkeypatch.setenv("B4_TARJETA", "1")


class _Msg:
    def __init__(self, texto="", photo=False):
        self.text, self.message_id, self.chat_id = texto, 60, CHAT
        self.dichos, self.editados = [], []
        if photo:
            async def get_file(**k):
                return NS(file_path="https://telegram.invalid/f.jpg")
            self.photo = [NS(get_file=get_file)]

    async def reply_text(self, t, **k):
        self.dichos.append(t)
        m = _Msg(t)
        m.padre = self
        m.editados = self.editados
        return m

    async def edit_text(self, t, **k):
        self.editados.append(t)
        return self


def _update(texto="", photo=False):
    return NS(message=_Msg(texto, photo), effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT), callback_query=None)


def _ctx(user_data=None):
    borrados = []

    async def delete_message(chat_id=None, message_id=None, **k):
        borrados.append(message_id)
    return NS(user_data=dict(user_data or {}), chat_data={}, bot=NS(delete_message=delete_message, borrados=borrados))


def _mundo(main, monkeypatch, job=None, cambiar=None, broker=None):
    """Lo de afuera de las esperas: el broker, notas_harness.cambiar, WordPress y la ortografía de mentira. Devuelve lo anotado."""
    job = job or _job({})
    anotado = types.SimpleNamespace(cambios=[], web=[], orto=[], subidas=[], originales=[], confirmados=[])
    br = broker or _Broker(job)
    br.confirm_cola = lambda job_id, dest, **k: anotado.confirmados.append((job_id, dest, k)) or 1
    monkeypatch.setitem(sys.modules, "broker", br)

    def _cambiar(job_id, **kw):
        anotado.cambios.append((job_id, kw))
        if cambiar is not None:
            return cambiar(job_id, **kw)
        return {"estado": "ok", "stage": job["stage"], "title": job["title"], "wp_post_id": job.get("wp_post_id"),
                "content": json.loads(job["content_json"] or "{}")}
    monkeypatch.setattr(main._nh, "cambiar", _cambiar)
    monkeypatch.setattr(main, "update_post", lambda pid, payload: anotado.web.append((pid, payload)) or True)

    async def _orto(update, job_id, titulo):
        anotado.orto.append((job_id, titulo))
        return False
    monkeypatch.setattr(main, "_titulo_orto_revisar", _orto)
    monkeypatch.setattr(main, "_pausado", lambda: False)
    monkeypatch.setattr(main, "_foto_guardar_original", lambda jid, data: anotado.originales.append((jid, data)))
    monkeypatch.setattr(main.requests, "get", lambda url, *a, **k: NS(content=b"JPG", status_code=200, headers={"Content-Type": "image/jpeg"}))
    monkeypatch.setattr(main, "upload_image", lambda url, alt="", watermark=False: anotado.subidas.append(("url", url, watermark)) or 901)
    monkeypatch.setattr(main, "upload_image_bytes",
                        lambda b, ext="jpg", alt="", watermark=False: anotado.subidas.append(("bytes", b, watermark)) or 902)
    return anotado


def _link(main, texto, ctx):
    u = _update(texto)
    _run(main.handle_link(u, ctx))
    return u.message


def _boton(main, data, ctx, job):
    q = _Toque(data)
    br = _Broker(job)
    sys.modules["broker"] = br
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    return q


def _abre(ctx, clave, valor=1):
    esp.poner(ctx.user_data, clave, valor)


# ── título: briefing y cola, una sola función ───────────────────────────────────────────────────────────────────────────

PARES_TITULO = [("awaiting_brief_title_for", "briefing"), ("awaiting_cola_title_for", "cola")]


@pytest.mark.parametrize("clave,contexto", PARES_TITULO)
def test_el_titulo_se_fija_con_la_misma_funcion_y_actualiza_el_post_vivo(main, monkeypatch, prendida, clave, contexto):
    job = _job({}, etapa="done", wp_post_id=55)
    a = _mundo(main, monkeypatch, job)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "Un título nuevo", ctx)
    assert not esp.abierta(ctx.user_data, clave)                        # la espera se cerró (esperas_bot.sacar)
    assert [c for c in a.cambios if "decidir" in c[1]] and a.cambios[0][0] == 1
    assert a.web == [(55, {"title": "Un título nuevo", "meta": {"rank_math_title": main._meta_safe("Un título nuevo")}})]
    assert a.orto == [(1, "Un título nuevo")]
    texto = msg.dichos[-1]
    assert "Título fijado y <b>bloqueado</b>" in texto and "🌐 Actualizado también en la web" in texto
    assert ("Restaurar original" in texto) == (contexto == "cola")


def test_los_dos_titulos_dicen_lo_mismo_salvo_el_aviso_de_restaurar(main, monkeypatch, prendida):
    dichos = {}
    for clave, contexto in PARES_TITULO:
        _mundo(main, monkeypatch, _job({}, etapa="cola"))
        ctx = _ctx()
        _abre(ctx, clave)
        dichos[contexto] = _link(main, "Otro título", ctx).dichos[-1]
    assert dichos["cola"].startswith(dichos["briefing"])


@pytest.mark.parametrize("clave,contexto", PARES_TITULO)
def test_un_titulo_en_una_nota_frenada_no_toca_nada_ni_la_web(main, monkeypatch, prendida, clave, contexto):
    a = _mundo(main, monkeypatch, _job({}, etapa="done", wp_post_id=55), cambiar=lambda j, **k: FRENADA)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "Un título nuevo", ctx)
    assert msg.dichos == [tj._nh.FRENADA] and a.web == [] and a.orto == []


def test_la_espera_del_titulo_de_la_cola_cierra_tambien_sus_ids_auxiliares(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, "awaiting_cola_title_for")
    _abre(ctx, "awaiting_cola_title_msg_id", 77)
    _abre(ctx, "awaiting_cola_title_prompt_id", 78)
    _link(main, "Un título nuevo", ctx)
    for k in ("awaiting_cola_title_for", "awaiting_cola_title_msg_id", "awaiting_cola_title_prompt_id"):
        assert k not in ctx.user_data
    assert ctx.bot.borrados == [78]                                      # el mensaje que pedía el título no queda


def test_el_boton_de_cambiar_titulo_abre_la_misma_espera_de_siempre(main, monkeypatch, prendida):
    job = _job({})
    ctx = _ctx()
    mensaje_pedido = []

    async def _reply(t, **k):
        mensaje_pedido.append(t)
        return NS(message_id=88)
    q = _Toque("h_cola_change_title:1")
    q.message.reply_text = _reply
    sys.modules["broker"] = _Broker(job)
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    assert ctx.user_data["awaiting_cola_title_for"] == 1 and ctx.user_data["awaiting_cola_title_msg_id"] == 77
    assert ctx.user_data["awaiting_cola_title_prompt_id"] == 88
    assert esp.otro_flujo(ctx.user_data) and esp.que_toma(ctx.user_data) == "awaiting_cola_title_for"   # en_otro_flujo la ve
    cerradas, _ = esp.cancelar(ctx.user_data)                                                       # /cancelar la cierra
    assert cerradas and not esp.otro_flujo(ctx.user_data)
    for k in ("awaiting_cola_title_for", "awaiting_cola_title_msg_id", "awaiting_cola_title_prompt_id"):
        assert k not in ctx.user_data


# ── programar: briefing y cola, una sola función ────────────────────────────────────────────────────────────────────────

def test_programar_desde_el_briefing_guarda_el_override_y_espera_al_publicar(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, "awaiting_brief_prog_for")
    msg = _link(main, "30/05/2027 18:30", ctx)
    assert a.cambios == [(1, {"patch": {"pub_dest_override": "fecha", "pub_date_override": "2027-05-30T18:30:00"}})]
    assert a.confirmados == [] and "Aprobala con ✅ Publicar" in msg.dichos[-1] and not esp.abierta(ctx.user_data, "awaiting_brief_prog_for")


def test_programar_desde_la_cola_confirma_el_destino_fecha(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, "awaiting_cola_prog_for")
    msg = _link(main, "30/05/2027 18:30", ctx)
    assert a.confirmados == [(1, "fecha", {"por_leo": True, "pub_date": "2027-05-30T18:30:00"})] and a.cambios == []
    assert "→ redacción" in msg.dichos[-1] and not esp.abierta(ctx.user_data, "awaiting_cola_prog_for")


@pytest.mark.parametrize("clave", ["awaiting_brief_prog_for", "awaiting_cola_prog_for"])
def test_la_fecha_sin_anio_se_entiende_en_los_dos(main, monkeypatch, prendida, clave):
    """El ejemplo que el bot mismo da («30/05 18:30»): en la cola de antes terminaba en «Error: int() …» (int(None))."""
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "30/05 18:30", ctx)
    assert "Error" not in msg.dichos[-1] and ("Programad" in msg.dichos[-1])
    assert "-05-30T18:30:00" in json.dumps([a.cambios, a.confirmados])


@pytest.mark.parametrize("clave", ["awaiting_brief_prog_for", "awaiting_cola_prog_for"])
def test_una_fecha_que_no_se_entiende_se_dice_igual_en_los_dos(main, monkeypatch, prendida, clave):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "cuando puedas", ctx)
    assert msg.dichos == ["⚠️ No entendí la fecha. Usá: <code>30/05 18:30</code>"] and a.cambios == [] and a.confirmados == []


@pytest.mark.parametrize("clave", ["awaiting_brief_prog_for", "awaiting_cola_prog_for"])
def test_una_fecha_que_no_existe_da_un_error_claro_y_no_escribe(main, monkeypatch, prendida, clave):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "31/02/2027 10:00", ctx)
    assert msg.dichos[-1].startswith("❌ Error") and a.cambios == [] and a.confirmados == []


def test_programar_una_nota_frenada_desde_el_briefing_no_la_toca(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch, cambiar=lambda j, **k: FRENADA)
    ctx = _ctx()
    _abre(ctx, "awaiting_brief_prog_for")
    assert _link(main, "30/05/2027 18:30", ctx).dichos == [tj._nh.FRENADA]


# ── foto: briefing y rescate de «sin imagen», una sola función ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("sin_marca,con_marca", [(False, True), (True, False)])
def test_la_foto_por_url_del_briefing_respeta_la_marca_y_guarda_el_original(main, monkeypatch, prendida, sin_marca, con_marca):
    a = _mundo(main, monkeypatch, _job({"sin_watermark": sin_marca}, etapa="curado"))
    ctx = _ctx()
    _abre(ctx, "awaiting_wm_foto_for")
    msg = _link(main, "https://ejemplo.test/f.jpg", ctx)
    assert a.subidas == [("url", "https://ejemplo.test/f.jpg", con_marca)] and a.originales == [(1, b"JPG")]
    assert a.cambios == [(1, {"patch": {"image_id_override": 901}})]                 # no cambia la etapa
    assert msg.editados[-1].startswith("✅ Foto cargada (#901)") and msg.editados[-1].endswith(
        " con watermark." if con_marca else " sin watermark.")


def test_una_url_que_no_es_una_url_no_sube_nada_y_sigue_esperando(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, "awaiting_wm_foto_for")
    msg = _link(main, "no es una url", ctx)
    assert esp.abierta(ctx.user_data, "awaiting_wm_foto_for") and a.subidas == [] and a.cambios == []
    assert "Mandá una URL válida" in msg.dichos[-1]


@pytest.mark.parametrize("clave,a_publicacion", [("awaiting_wm_foto_for", False), ("awaiting_img_url_for", True)])
def test_la_foto_que_llega_usa_la_funcion_unica(main, monkeypatch, prendida, clave, a_publicacion):
    a = _mundo(main, monkeypatch, _job({"sin_watermark": True}, etapa="sin_imagen"))
    ctx = _ctx()
    _abre(ctx, clave)
    if clave == "awaiting_img_url_for":
        _abre(ctx, "awaiting_img_msg_id", 5)
    u = _update(photo=True)
    _run(main.handle_photo_message(u, ctx))
    assert a.subidas == [("bytes", b"JPG", False)]                      # la marca de la nota se respeta en las dos (D10)
    assert a.originales == [(1, b"JPG")]
    esperado = {"stage": "publicacion", "patch": {"image_id_override": 902}, "desde": tj._nh.DESDE_FOTO} if a_publicacion \
        else {"patch": {"image_id_override": 902}}
    assert a.cambios == [(1, esperado)]
    assert not esp.abierta(ctx.user_data, clave) and "awaiting_img_msg_id" not in ctx.user_data


def test_una_foto_en_una_nota_frenada_no_se_guarda(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch, cambiar=lambda j, **k: FRENADA)
    ctx = _ctx()
    _abre(ctx, "awaiting_img_url_for")
    u = _update(photo=True)
    _run(main.handle_photo_message(u, ctx))
    assert u.message.editados == [tj._nh.FRENADA]


def test_el_rescate_de_una_sin_imagen_sube_con_el_subidor_del_harness_y_respeta_la_marca(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch, _job({"sin_watermark": True}, etapa="sin_imagen"))
    llamadas = []
    pub = types.ModuleType("agents.publicador")
    pub.upload_image = lambda url, *x, **k: llamadas.append((url, k)) or 903
    ag = types.ModuleType("agents")
    ag.__path__ = []
    ag.publicador = pub
    monkeypatch.setitem(sys.modules, "agents", ag)
    monkeypatch.setitem(sys.modules, "agents.publicador", pub)
    ctx = _ctx({"pending_img_url_1": "https://ejemplo.test/g.jpg"})
    q = _Toque("h_img_use:1")
    sys.modules["broker"] = _Broker(_job({"sin_watermark": True}, etapa="sin_imagen"))
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    assert llamadas == [("https://ejemplo.test/g.jpg", {"watermark": False})]        # D10: el rescate ignoraba sin_watermark (el del harness sube SIN marca por defecto: watermark=False); ahora la pide según la nota
    assert a.originales == [(1, b"JPG")]
    assert a.cambios == [(1, {"stage": "publicacion", "patch": {"image_id_override": 903}, "desde": tj._nh.DESDE_FOTO})]
    assert "pending_img_url_1" not in ctx.user_data and "Imagen subida" in q.textos[-1]


def test_el_rescate_sin_la_url_guardada_lo_dice(main, monkeypatch, prendida):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    q = _Toque("h_img_use:1")
    sys.modules["broker"] = _Broker(_job({}, etapa="sin_imagen"))
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    assert "No se encontró la URL — pegá la imagen de nuevo" in q.respuestas and a.subidas == []


# ── sin la bandera, nada de esto se llama ───────────────────────────────────────────────────────────────────────────────

def test_apagada_las_esperas_hacen_lo_de_siempre(main, monkeypatch):
    monkeypatch.delenv("B4_TARJETA", raising=False)
    a = _mundo(main, monkeypatch, _job({}, etapa="done", wp_post_id=55))
    ctx = _ctx()
    _abre(ctx, "awaiting_brief_title_for")
    msg = _link(main, "Un título nuevo", ctx)
    assert "Título fijado y <b>bloqueado</b>" in msg.dichos[-1] and a.web == []          # el briefing de antes no tocaba la web


# ── ronda 2: fecha pasada, original de la foto, avisos ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("clave", ["awaiting_brief_prog_for", "awaiting_cola_prog_for"])
def test_una_fecha_con_anio_pasado_no_mueve_nada_y_lo_dice(main, monkeypatch, prendida, clave):
    a = _mundo(main, monkeypatch)
    ctx = _ctx()
    _abre(ctx, clave)
    msg = _link(main, "05/01/2020 10:00", ctx)
    assert "ya pasó" in msg.dichos[-1] and "05/01/2020" in msg.dichos[-1] and a.cambios == [] and a.confirmados == []


def test_el_original_de_la_foto_solo_se_guarda_si_la_descarga_es_una_imagen(main, monkeypatch, prendida):
    for status, tipo, cuerpo, guarda in [(200, "image/jpeg", b"JPG", True), (403, "text/html", b"<html>", False),
                                         (200, "text/html", b"<html>", False), (200, "image/png", b"", False),
                                         (200, "image/png", b"x" * (15 * 1024 * 1024 + 1), False)]:
        a = _mundo(main, monkeypatch, _job({}, etapa="curado"))
        monkeypatch.setattr(main.requests, "get", lambda url, *x, **k: NS(content=cuerpo, status_code=status, headers={"Content-Type": tipo}))
        ctx = _ctx()
        _abre(ctx, "awaiting_wm_foto_for")
        _link(main, "https://ejemplo.test/f.jpg", ctx)
        assert bool(a.originales) is guarda, (status, tipo)
        assert a.subidas                                           # la foto se sube igual


def test_set_destino_en_una_nota_que_no_cambio_no_contesta_exito(main, monkeypatch, prendida):
    from test_b4_tarjeta_bot import _tocar
    j = _job({}, etapa="done")
    monkeypatch.setattr(_Broker, "set_cola_suggestion", lambda self, job_id, **kw: 0, raising=False)
    q, br, _ = _tocar(main, monkeypatch, "h_cola_set:1:ahora", j)
    assert any(r and r.startswith("No cambió nada") for r in q.respuestas) and not q.textos
    assert not [r for r in q.respuestas if r and r.startswith("✅")]
