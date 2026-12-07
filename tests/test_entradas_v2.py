# -*- coding: utf-8 -*-
"""Entradas nuevas del bot v2 (entradas_v2.py, ENTRADAS_V2, 30/11/2026). Sin red, sin Telegram, sin harness ni OpenAI: todo de
mentira. Lo central: con la bandera apagada (como hoy) ningún filtro se cumple y todo sigue su camino; prendida, cada entrada usa
lo que ya existía (el Jefe, cargar_link, encargar_nota, tesseract) y un mensaje que el bot no entiende recibe «📌 Guardar»."""
import asyncio
import datetime
import os
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)

import entradas_v2 as E  # noqa: E402
import jefe_directivas_bot as JB  # noqa: E402


# ── de mentira ─────────────────────────────────────────────────────────────────────────────────────────────────────────
class Enviado:
    def __init__(self, texto):
        self.texto, self.borrado, self.ediciones = texto, False, []

    async def edit_text(self, t, **kw):
        self.ediciones.append(t)

    async def delete(self):
        self.borrado = True


class Archivo:
    async def download_to_drive(self, path):
        with open(path, "wb") as f:
            f.write(b"x")


class Media:
    file_unique_id = "u1"
    file_name = None

    async def get_file(self, **kw):
        return Archivo()


class Msg:
    def __init__(self, text=None, caption=None, voice=None, photo=None, document=None, video=None, forward_origin=None, reply_to=None):
        self.text, self.caption, self.voice, self.photo, self.document, self.video = text, caption, voice, photo, document, video
        self.forward_origin, self.reply_to_message = forward_origin, reply_to
        self.chat_id, self.message_id, self.chat = 10, 99, types.SimpleNamespace(type="private")
        self.enviados = []

    async def reply_text(self, texto, **kw):
        self.enviados.append((texto, kw))
        return Enviado(texto)


def ctx(user_data=None):
    return types.SimpleNamespace(user_data=user_data or {}, args=[], bot=Bot())


class Bot:
    def __init__(self):
        self.copias = []

    async def copy_message(self, **kw):
        self.copias.append(kw)


class HarnessFalso:
    def __init__(self, cargar=None, encargar=None, viejo=False, duplicado=False):
        self.res_cargar = list(cargar or [])
        self.res_encargar = encargar
        self.viejo, self.cargas, self.encargos, self.duplicado, self.mirados = viejo, [], [], duplicado, []

    def duplicados(self, urls):
        self.mirados.append(list(urls))
        return self.duplicado

    def cargar(self, url, instr, forzar=False, reactivar=False):
        if self.viejo:
            raise E.HarnessViejo("cargar_link")
        self.cargas.append((url, instr, forzar, reactivar))
        return self.res_cargar.pop(0)

    def encargar(self, tema, fuentes, instr):
        if self.viejo:
            raise E.HarnessViejo("encargar_nota")
        self.encargos.append((tema, list(fuentes), instr))
        return self.res_encargar

    def aviso(self, res):
        return ("✅ <b>La tomé:</b> «%s» · #%s" % (res["titulo"], res["job_id"]),
                {"inline_keyboard": [[{"text": "⛔ Frenar", "callback_data": "h_cur_frenar:%s" % res["job_id"]}]]})


@pytest.fixture
def mundo(monkeypatch, tmp_path):
    """Bandera prendida, Jefe prendido y de mentira, base de guardados en un temporal, dependencias de main.py de mentira."""
    monkeypatch.setenv("ENTRADAS_V2", "1")
    monkeypatch.setenv("GUARDADOS_DB", str(tmp_path / "g.db"))
    monkeypatch.setenv("JEFE_DIRECTIVAS", "1")
    monkeypatch.delenv("LINK_LEO_DIRECTO", raising=False)
    reg = types.SimpleNamespace(caminos=[], jefe=[], transcribir="", derivados=[], pausado=False)

    def camino(nombre):
        async def h(update, context):
            reg.caminos.append((nombre, getattr(update.message, "text", None)))
        return h

    async def procesar(message, texto, tipo, canal, foto=None, derivar=None):
        reg.jefe.append((texto, tipo, canal))
        return True

    async def derivar_links(message, update, context, urls, link):
        reg.derivados.append(list(urls))

    monkeypatch.setattr(JB, "_procesar_y_responder", procesar)
    monkeypatch.setattr(JB, "derivar_links", derivar_links)
    kinds = {"x.com/u/status/": "tweet", "youtube.com": "youtube"}
    E._DEP.clear()
    E._DEP.update(transcribir=lambda p, c: reg.transcribir, link=camino("link"), media=camino("media"), foto=camino("foto"),
                  documento=camino("documento"), pausado=lambda: reg.pausado,
                  hilo=lambda t: 3 if "hilo 3" in (t or "") else None,
                  url_kind=lambda u: next((k for d, k in kinds.items() if d in u), "article"),
                  es_columna=lambda d: (d.file_name or "").lower().endswith((".pdf", ".txt")))
    yield reg
    E._DEP.clear()
    E.set_harness(None)


def run(coro):
    return asyncio.run(coro)


def upd(m):
    return types.SimpleNamespace(message=m, effective_message=m, callback_query=None)


def botones(m, i=-1):
    kb = (m.enviados[i][1].get("reply_markup") or {}).get("inline_keyboard") or [[]]
    return [b["callback_data"] for b in kb[0]]


# ── bandera apagada: nada cambia ───────────────────────────────────────────────────────────────────────────────────────
def test_apagada_ningun_filtro_se_cumple(monkeypatch):
    monkeypatch.delenv("ENTRADAS_V2", raising=False)
    casos = [(E.FiltroVoz(), Msg(voice=Media())), (E.FiltroTexto(), Msg(text="hola")),
             (E.FiltroFoto(), Msg(photo=[Media()])), (E.FiltroDocumento(), Msg(document=types.SimpleNamespace(file_name="a.zip"))),
             (E.FiltroCaptionReenviado(), Msg(caption="https://a.com/x", photo=[Media()], forward_origin=object()))]
    for f, m in casos:
        assert f.filter(m) is False


def test_apagada_audio_y_video_sueltos_siguen_su_camino(monkeypatch, mundo):
    monkeypatch.delenv("ENTRADAS_V2", raising=False)
    m = Msg(video=Media())
    run(E.media_o_guardar(E._DEP["media"])(upd(m), ctx()))
    assert mundo.caminos == [("media", None)] and m.enviados == []


def test_apagada_guardados_no_contesta(monkeypatch, mundo):
    monkeypatch.delenv("ENTRADAS_V2", raising=False)
    m = Msg(text="/guardados")
    run(E.cmd_guardados(upd(m), ctx()))
    assert m.enviados == []


# ── filtros prendidos ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_filtros_solo_toman_lo_suelto(mundo):
    assert E.FiltroVoz().filter(Msg(voice=Media()))
    assert not E.FiltroVoz().filter(Msg(voice=Media(), reply_to=Msg(text="x")))           # un reply sigue su camino (el Jefe)
    assert not E.FiltroVoz().filter(Msg(voice=Media(), forward_origin=object()))         # la voz de otro no es una orden de Leo
    assert E.FiltroTexto().filter(Msg(text="https://a.com/x mirá esto"))
    assert not E.FiltroTexto().filter(Msg(text="Jefe, hoy nada de Milei"))
    assert not E.FiltroTexto().filter(Msg(text="/notamanual"))
    assert not E.FiltroFoto().filter(Msg(photo=[Media()], caption="/set_frases_base"))
    assert not E.FiltroFoto().filter(Msg(photo=[Media()], caption="Jefe, poné esta foto"))
    assert E.FiltroCaptionReenviado().filter(Msg(photo=[Media()], caption="ver https://a.com/x", forward_origin=object()))
    assert not E.FiltroCaptionReenviado().filter(Msg(photo=[Media()], caption="ver https://a.com/x"))


def test_filtros_con_mensajes_de_telegram_de_verdad(mundo):
    """Los MessageHandler armados como en registrar, con objetos de python-telegram-bot (sin red)."""
    from telegram import Chat, Message, Update, User, Voice
    from telegram.ext import Application
    app = Application.builder().token("1:x").build()
    E.registrar(app, **{k: E._DEP[k] for k in ("transcribir", "link", "media", "foto", "documento", "pausado", "hilo",
                                                 "url_kind", "es_columna")})
    hs = app.handlers[0]
    chat, leo = Chat(10, "private"), User(1, "Leo", False)

    def msg(**kw):
        return Update(1, message=Message(1, datetime.datetime.now(), chat, from_user=leo, **kw))
    voz, texto = hs[1], hs[2]                                     # B1.2: el botón gv2_ ya no se registra acá (ruteo_botones)
    assert voz.check_update(msg(voice=Voice("f", "u", 3)))
    assert not voz.check_update(msg(voice=Voice("f", "u", 3), reply_to_message=Message(2, datetime.datetime.now(), chat, text="x")))
    assert texto.check_update(msg(text="hola"))
    assert not texto.check_update(msg(text="Jefe, hoy nada"))
    assert not texto.check_update(Update(1, message=Message(1, datetime.datetime.now(), Chat(-5, "group"), from_user=leo, text="hola")))


# ── nota de voz suelta → Jefe ──────────────────────────────────────────────────────────────────────────────────────────
def test_voz_suelta_se_transcribe_y_va_al_jefe(mundo):
    mundo.transcribir = "hoy quiero más pymes exportadoras"
    m = Msg(voice=Media())
    run(E.h_voz(upd(m), ctx()))
    assert mundo.jefe == [("hoy quiero más pymes exportadoras", "audio", "voz_suelta")]


def test_voz_que_empieza_con_jefe_va_por_el_canal_jefe(mundo):
    mundo.transcribir = "Jefe, hoy nada de Milei"
    run(E.h_voz(upd(Msg(voice=Media())), ctx()))
    assert mundo.jefe[0][2] == "jefe"


def test_voz_en_otro_flujo_sigue_su_camino_sin_transcribir(mundo):
    mundo.transcribir = "no debería transcribirse"
    run(E.h_voz(upd(Msg(voice=Media())), ctx({"evento": {"nombre": "x"}})))
    assert mundo.caminos == [("media", None)] and mundo.jefe == []


def test_voz_con_el_jefe_apagado_ofrece_guardarla(monkeypatch, mundo):
    monkeypatch.setenv("JEFE_DIRECTIVAS", "0")
    mundo.transcribir = "algo"
    m = Msg(voice=Media())
    run(E.h_voz(upd(m), ctx()))
    assert mundo.jefe == [] and botones(m) == ["gv2_g:1"]


def test_voz_que_no_se_pudo_transcribir_ofrece_guardarla(mundo):
    m = Msg(voice=Media())
    run(E.h_voz(upd(m), ctx()))
    assert mundo.jefe == [] and "No pude transcribir" in m.enviados[-1][0] and botones(m) == ["gv2_g:1"]


# ── texto ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_texto_sin_link_ofrece_guardar_o_pasarlo_al_jefe(mundo):
    m = Msg(text="acordate de llamar al de la cámara")
    run(E.h_texto(upd(m), ctx()))
    assert mundo.caminos == [] and botones(m) == ["gv2_g:1", "gv2_j:1"]
    assert E.fila(1)["texto"] == "acordate de llamar al de la cámara" and E.fila(1)["estado"] == "ofrecido"


def test_link_solo_sigue_el_camino_de_siempre(mundo):
    E.set_harness(HarnessFalso())
    m = Msg(text="https://medio.com/nota")
    run(E.h_texto(upd(m), ctx()))
    assert mundo.caminos == [("link", "https://medio.com/nota")]


def test_link_mas_texto_va_con_el_texto_como_instruccion(mundo):
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 7, "titulo": "Suba de tasas", "destino": None}])
    E.set_harness(h)
    m = Msg(text="https://medio.com/nota enfocala en lo que le pega a las pymes")
    run(E.h_texto(upd(m), ctx()))
    (url, instr, forzar, reac), = h.cargas
    assert url == "https://medio.com/nota" and "enfocala en lo que le pega a las pymes" in instr and not forzar
    assert mundo.caminos == []
    aviso = m.enviados[-1]
    assert "La tomé" in aviso[0] and "instrucción" in aviso[0] and botones(m) == ["h_cur_frenar:7"]


def test_link_mas_texto_parecida_se_toma_igual_avisando(mundo):
    h = HarnessFalso(cargar=[{"estado": "parecida", "titulo": "Otra parecida"},
                             {"ok": True, "estado": "directo", "job_id": 8, "titulo": "T"}])
    E.set_harness(h)
    m = Msg(text="https://medio.com/nota enfocala en lo que le pega a las pymes")
    run(E.h_texto(upd(m), ctx()))
    assert [c[2] for c in h.cargas] == [False, True] and any("Posible duplicado" in t for t, _ in m.enviados)


def test_link_mas_texto_que_no_se_puede_leer_va_por_el_camino_de_siempre_con_ese_link(mundo):
    E.set_harness(HarnessFalso(cargar=[{"ok": False, "estado": "sin_titulo"}]))
    m = Msg(text="https://wa.me/message/EJEMPLO mirá https://medio.com/nota y enfocala en pymes del interior")
    run(E.h_texto(upd(m), ctx()))
    assert mundo.caminos == [("link", "https://medio.com/nota")]
    assert any("tu texto no viaja" in t for t, _ in m.enviados)


def test_harness_viejo_sigue_el_camino_de_siempre(mundo):
    E.set_harness(HarnessFalso(viejo=True))
    m = Msg(text="https://medio.com/nota enfocala en lo que le pega a las pymes")
    run(E.h_texto(upd(m), ctx()))
    assert mundo.caminos == [("link", "https://medio.com/nota")]


def test_con_hilo_pedido_sigue_el_camino_de_siempre(mundo):
    h = HarnessFalso()
    E.set_harness(h)
    run(E.h_texto(upd(Msg(text="https://medio.com/nota hilo 3 que sea una opinión fuerte")), ctx()))
    assert h.cargas == [] and mundo.caminos[0][0] == "link"


def test_varios_links_son_una_sola_nota_con_varias_fuentes(mundo):
    h = HarnessFalso(encargar={"ok": True, "job_id": 9, "modo": "directo", "titulo": "Tasas", "destino": None})
    E.set_harness(h)
    m = Msg(text="https://a.com/1 https://b.com/2?utm_source=tw https://a.com/1/?utm_medium=x https://wa.me/message/EJEMPLO "
                 "https://x.com/u/status/5 https://x.com/perfil comparalas")
    run(E.h_texto(upd(m), ctx()))
    (tema, fuentes, instr), = h.encargos
    # ni wa.me ni un perfil de X ni el posteo de X como fuente; sin utm y sin el mismo link repetido (revisión 1)
    assert fuentes == ["https://a.com/1", "https://b.com/2"] and h.mirados == [fuentes]
    assert mundo.derivados == [["https://x.com/u/status/5"]]          # la de X va por su camino
    assert "2 fuentes en una sola nota" in m.enviados[-1][0] and botones(m) == ["h_cur_frenar:9"]
    assert mundo.caminos == []


def test_varios_links_con_link_directo_apagado_sigue_el_camino_de_siempre(monkeypatch, mundo):
    monkeypatch.setenv("LINK_LEO_DIRECTO", "0")
    h = HarnessFalso()
    E.set_harness(h)
    run(E.h_texto(upd(Msg(text="https://a.com/1 https://b.com/2")), ctx()))
    assert h.encargos == [] and mundo.caminos[0][0] == "link"


def test_varios_links_que_fallan_ofrecen_guardar(mundo):
    E.set_harness(HarnessFalso(encargar={"ok": False, "error": "no hay fuentes"}))
    m = Msg(text="https://a.com/1 https://b.com/2")
    run(E.h_texto(upd(m), ctx()))
    assert "No pude armar la nota" in m.enviados[-1][0] and botones(m)[0].startswith("gv2_g:")


def test_texto_en_otro_flujo_o_en_pausa_sigue_su_camino(mundo):
    h = HarnessFalso()
    E.set_harness(h)
    run(E.h_texto(upd(Msg(text="Título nuevo de la nota")), ctx({"awaiting_manual_harness_title": True})))
    mundo.pausado = True
    run(E.h_texto(upd(Msg(text="https://a.com/1 https://b.com/2")), ctx()))
    assert [c[0] for c in mundo.caminos] == ["link", "link"] and h.encargos == []


# ── reenviados ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_reenviado_de_un_canal_entra_como_link_mas_texto(mundo):
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 3, "titulo": "T"}])
    E.set_harness(h)
    origen = types.SimpleNamespace(chat=types.SimpleNamespace(title="Canal de Noticias"))
    m = Msg(text="El BCRA bajó la tasa de referencia otra vez https://medio.com/tasa", forward_origin=origen)
    run(E.h_texto(upd(m), ctx()))
    instr = h.cargas[0][1]
    assert "reenvió un mensaje de «Canal de Noticias»" in instr and "El BCRA bajó la tasa" in instr


def test_reenviado_de_una_persona_no_pasa_su_texto_al_redactor(mundo):
    """Invertida de la revisión 1 (6): lo que escribió un contacto no viaja como instrucción ni queda en el content_json; el link
    va por el camino de siempre."""
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 3, "titulo": "T"}])
    E.set_harness(h)
    origen = types.SimpleNamespace(sender_user=types.SimpleNamespace(first_name="Nombre", id=5))
    m = Msg(text="te paso lo que me contaron en privado sobre tasas https://medio.com/tasa", forward_origin=origen)
    run(E.h_texto(upd(m), ctx()))
    assert h.cargas == [] and mundo.caminos == [("link", m.text)]


def test_reenviado_sin_links_se_ofrece(mundo):
    m = Msg(text="mañana hay paro de transporte", forward_origin=types.SimpleNamespace(chat=None))
    run(E.h_texto(upd(m), ctx()))
    assert "reenviaste" in m.enviados[-1][0] and E.fila(1)["texto"].startswith("Te reenvío un mensaje de un contacto")


def test_foto_reenviada_con_link_en_el_epigrafe(mundo):
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 4, "titulo": "T"}])
    E.set_harness(h)
    m = Msg(photo=[Media()], caption="Nueva línea de crédito para pymes https://banco.com/linea",
            forward_origin=types.SimpleNamespace(chat=types.SimpleNamespace(title="Canal del banco")))
    run(E.h_reenviado_con_caption(upd(m), ctx()))
    assert h.cargas[0][0] == "https://banco.com/linea"


# ── imágenes ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_captura_con_texto_se_lee_y_se_ofrece_al_jefe(monkeypatch, mundo):
    monkeypatch.setattr(E, "ocr_imagen", lambda p: "ARCA prorroga el vencimiento\n\n\n del monotributo  hasta el lunes")
    m = Msg(photo=[Media()], caption="ojo con esto")
    run(E.h_foto(upd(m), ctx()))
    assert "Leí en la imagen" in m.enviados[-1][0] and botones(m) == ["gv2_g:1", "gv2_j:1"]
    t = E.fila(1)["texto"]
    assert t.startswith("ojo con esto") and "OCR" in t and "ARCA prorroga" in t


def test_imagen_sin_texto_ni_epigrafe_solo_se_ofrece_guardar(monkeypatch, mundo):
    monkeypatch.setattr(E, "ocr_imagen", lambda p: "")
    m = Msg(photo=[Media()])
    run(E.h_foto(upd(m), ctx()))
    assert botones(m) == ["gv2_g:1"]


def test_foto_de_un_flujo_sigue_su_camino(monkeypatch, mundo):
    monkeypatch.setattr(E, "ocr_imagen", lambda p: (_ for _ in ()).throw(AssertionError("no hace falta OCR")))
    run(E.h_foto(upd(Msg(photo=[Media()])), ctx({"waiting_for_edit_photo": True})))
    assert mundo.caminos == [("foto", None)]


def test_ocr_sin_tesseract_devuelve_vacio(monkeypatch):
    import shutil
    monkeypatch.setattr(shutil, "which", lambda b: None)
    assert E.ocr_imagen("x.jpg") == ""
    assert E._limpiar_ocr("a | b") == ""                     # basura de OCR no cuenta como texto


# ── documentos, audio y video ──────────────────────────────────────────────────────────────────────────────────────────
def test_pdf_suelto_sigue_a_nota_manual_y_otro_archivo_se_ofrece(mundo):
    run(E.h_documento(upd(Msg(document=types.SimpleNamespace(file_name="columna.pdf"))), ctx()))
    assert mundo.caminos == [("documento", None)]
    m = Msg(document=types.SimpleNamespace(file_name="planilla.xlsx"))
    run(E.h_documento(upd(m), ctx()))
    assert "planilla.xlsx" in m.enviados[-1][0] and botones(m) == ["gv2_g:1"]


def test_video_suelto_se_ofrece_y_en_un_evento_sigue_su_camino(mundo):
    h = E.media_o_guardar(E._DEP["media"])
    m = Msg(video=Media())
    run(h(upd(m), ctx()))
    assert "video" in m.enviados[-1][0] and botones(m) == ["gv2_g:1"]
    run(h(upd(Msg(video=Media())), ctx({"evento": {}})))
    assert mundo.caminos == [("media", None)]


# ── guardados ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class Q:
    def __init__(self, data, message=None):
        self.data, self.message = data, message or Msg(text="No encontré un link")
        self.message.text_html = self.message.text
        self.respuestas, self.ediciones = [], []

    async def answer(self, texto=None, show_alert=False):
        self.respuestas.append(texto)

    async def edit_message_text(self, texto, **kw):
        self.ediciones.append((texto, kw))


def tocar(data, c=None):
    q = Q(data)
    run(E.boton(types.SimpleNamespace(callback_query=q, message=None), c or ctx()))
    return q


def test_guardar_listar_ver_y_sacar(mundo):
    m = Msg(text="idea para el lunes")
    run(E.h_texto(upd(m), ctx()))
    q = tocar("gv2_g:1")
    assert E.fila(1)["estado"] == "guardado" and "Guardado para después" in q.ediciones[0][0] and q.ediciones[0][1]["reply_markup"] is None
    lista = Msg(text="/guardados")
    run(E.cmd_guardados(upd(lista), ctx()))
    assert "idea para el lunes" in lista.enviados[0][0]
    assert [b["callback_data"] for b in lista.enviados[0][1]["reply_markup"]["inline_keyboard"][0]] == ["gv2_v:1", "gv2_j:1", "gv2_x:1"]
    c = ctx()
    tocar("gv2_v:1", c)
    assert c.bot.copias == [{"chat_id": 10, "from_chat_id": 10, "message_id": 99}]
    q = tocar("gv2_x:1")
    assert E.fila(1)["estado"] == "hecho" and "No hay nada guardado" in q.ediciones[0][0]


def test_al_jefe_desde_el_aviso(mundo):
    run(E.h_texto(upd(Msg(text="hoy quiero algo de economías regionales")), ctx()))
    tocar("gv2_j:1")
    assert mundo.jefe == [("hoy quiero algo de economías regionales", "texto", "guardado")] and E.fila(1)["estado"] == "jefe"
    tocar("gv2_j:1")                                        # segundo toque: no se lo pasa dos veces
    assert len(mundo.jefe) == 1


def test_boton_de_un_guardado_que_no_existe(mundo):
    q = tocar("gv2_g:999")
    assert q.respuestas == ["Ese ya no lo tengo."]


# ── registro en main.py ────────────────────────────────────────────────────────────────────────────────────────────────
def test_main_registra_entre_la_reunion_y_el_jefe():
    src = open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8").read()
    i_agd, i_ev2, i_jefe = src.index("_agenda_bot.registrar("), src.index("_ev2.registrar("), src.index("_jefe_bot.registrar(")
    assert i_agd < i_ev2 < i_jefe < src.index("~filters.UpdateType.EDITED, handle_link))")
    assert "fallback_media=_media_suelta" in src and "MessageHandler(filters.VOICE | filters.AUDIO | filters.VIDEO, _media_suelta)" in src


def test_botones_da_gv2_con_su_formato_estricto():
    """B1.2: ruteo_botones registra ^gv2_ y valida el formato adentro; con otro formato, el botón sigue a handle_button."""
    import re
    import ruteo_botones as RBT
    assert E.botones() == {"gv2_": (E.boton, E.PATRON_BOTON)} and ("gv2_",) in RBT.TABLA
    fmt = re.compile(E.PATRON_BOTON)
    assert all(fmt.match(d) for d in ("gv2_g:1", "gv2_j:22", "gv2_v:3", "gv2_x:4", "gv2_n:5"))
    assert not any(fmt.match(d) for d in ("gv2_g:", "gv2_g:a", "gv2_z:1", "gv2_g:1:2", "xgv2_g:1"))


def test_la_base_de_guardados_queda_fuera_de_git():
    assert "guardados_bot.db*" in open(os.path.join(RAIZ_BOT, ".gitignore"), encoding="utf-8").read().splitlines()


def test_nota_del_menu_v2_usa_las_entradas_nuevas(monkeypatch, mundo):
    """/nota <varios links> con MENU_V2 y ENTRADAS_V2 prendidas: UNA nota con varias fuentes (no solo el primer link)."""
    import menu_v2
    monkeypatch.setenv("MENU_V2", "1")
    h = HarnessFalso(encargar={"ok": True, "job_id": 11, "modo": "directo", "titulo": "T"})
    E.set_harness(h)
    m = Msg(text="/nota https://a.com/1 https://b.com/2")
    c = ctx()
    c.args = ["https://a.com/1", "https://b.com/2"]
    run(menu_v2.cmd_nota(upd(m), c))
    assert h.encargos[0][1] == ["https://a.com/1", "https://b.com/2"] and mundo.caminos == []


# ── revisión 1 (30/11): pruebas del revisor, invertidas para que pasen con el arreglo ───────────────────────────────────
def test_devolucion_al_comite_idx0_llega_a_handle_link(mundo):
    """2: «🔁 Reevaluar» de la living note #0 deja awaiting_ln_feedback = 0; la devolución tiene que llegar al comité."""
    import agenda_reunion_bot as AB
    assert AB.en_otro_flujo({"awaiting_ln_feedback": 0}) is True
    assert AB.en_otro_flujo({"waiting_for_edit_photo": False}) is False      # los waiting_* apagados con False siguen apagados
    E.set_harness(HarnessFalso())
    m = Msg(text="les falta el contexto del sector textil y datos de empleo")
    run(E.h_texto(upd(m), ctx({"awaiting_ln_feedback": 0})))
    assert mundo.caminos == [("link", m.text)] and m.enviados == []


def test_actualizar_nota_propia_no_crea_nota_nueva(mundo):
    """1: un link nuestro + uno externo es ESA nota (camino de siempre), nunca una nota nueva aprobada directo."""
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 11, "titulo": "Otra", "destino": None}])
    E.set_harness(h)
    m = Msg(text="Actualizá https://mundoempresarial.ar/tasas-pymes/ con lo que dice https://medio.com/tasa-nueva")
    run(E.h_texto(upd(m), ctx()))
    assert h.cargas == [] and mundo.caminos == [("link", m.text)]


def test_actualizar_nota_propia_con_dos_externos_no_encarga(mundo):
    h = HarnessFalso(encargar={"ok": True, "job_id": 12, "modo": "directo", "titulo": "T", "destino": None})
    E.set_harness(h)
    m = Msg(text="Sumale a https://mundoempresarial.ar/tasas-pymes/ esto https://a.com/1 y esto https://b.com/2")
    run(E.h_texto(upd(m), ctx()))
    assert h.encargos == [] and mundo.caminos == [("link", m.text)]


def test_links_que_no_son_notas_no_son_fuentes(mundo):
    """4: wa.me no es fuente; queda un solo link de nota + el pedido → link con instrucción."""
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 13, "titulo": "T"}],
                     encargar={"ok": True, "job_id": 13, "modo": "directo", "titulo": "T", "destino": None})
    E.set_harness(h)
    run(E.h_texto(upd(Msg(text="mirá esta https://medio.com/nota y escribile https://wa.me/message/ABCDEF")), ctx()))
    assert h.encargos == [] and [c[0] for c in h.cargas] == ["https://medio.com/nota"]


def test_varios_links_con_duda_de_duplicado_siguen_el_camino_de_siempre(mundo):
    h = HarnessFalso(encargar={"ok": True, "job_id": 15, "modo": "directo", "titulo": "T"}, duplicado=True)
    E.set_harness(h)
    m = Msg(text="https://a.com/1 https://b.com/2 comparalas")
    run(E.h_texto(upd(m), ctx()))
    assert h.encargos == [] and mundo.caminos == [("link", m.text)] and "ya entró o ya está publicado" in m.enviados[-1][0]


def test_varios_links_sin_poder_chequear_duplicados_lo_dice(mundo):
    class SinChequeo(HarnessFalso):
        def duplicados(self, urls):
            raise E.HarnessViejo("chequeo de duplicados")
    h = SinChequeo(encargar={"ok": True, "job_id": 15, "modo": "directo", "titulo": "T"})
    E.set_harness(h)
    m = Msg(text="https://a.com/1 https://b.com/2 comparalas")
    run(E.h_texto(upd(m), ctx()))
    assert h.encargos == [] and "No pude chequear" in m.enviados[-1][0] and "ya entró o" not in m.enviados[-1][0]


def test_reenvio_con_varios_links_no_mezcla_temas_sin_clic(mundo):
    """5: un reenvío con varios links no se arma solo; con «📰 Una nota con los N» se arma."""
    h = HarnessFalso(encargar={"ok": True, "job_id": 14, "modo": "directo", "titulo": "T", "destino": None})
    E.set_harness(h)
    origen = types.SimpleNamespace(chat=types.SimpleNamespace(title="Resumen diario"))
    m = Msg(text="Lo más leído: dólar https://a.com/dolar · fútbol https://b.com/futbol · clima https://c.com/clima",
            forward_origin=origen)
    run(E.h_texto(upd(m), ctx()))
    assert h.encargos == [] and botones(m) == ["gv2_n:1", "gv2_g:1"]
    q = tocar("gv2_n:1")
    assert [e[1] for e in h.encargos] == [["https://a.com/dolar", "https://b.com/futbol", "https://c.com/clima"]]
    assert "Resumen diario" in h.encargos[0][2] and E.fila(1)["estado"] == "nota"
    assert h.encargos[0][0] == "Lo más leído: dólar · fútbol · clima"          # el tema, sin «Te reenvío un mensaje…»
    assert any("La tomé" in t for t, _ in q.message.enviados)
    q = tocar("gv2_n:1")                                    # segundo toque: no arma otra
    assert len(h.encargos) == 1 and q.respuestas == ["Ya lo resolví antes."]


def test_reenvio_de_una_persona_con_varios_links_no_pasa_su_texto(mundo):
    h = HarnessFalso(encargar={"ok": True, "job_id": 16, "modo": "directo", "titulo": "T"})
    E.set_harness(h)
    m = Msg(text="mirá estas dos que te digo en privado https://a.com/1 https://b.com/2",
            forward_origin=types.SimpleNamespace(sender_user_name="Oculto"))
    run(E.h_texto(upd(m), ctx()))
    tocar("gv2_n:1")
    assert h.encargos[0][2] == "" and "Oculto" not in str(h.encargos)


def test_link_mas_texto_de_capa_3_va_por_el_camino_de_siempre(mundo):
    """3: cargar_link encola con capa 2; si el camino de siempre le daría capa 3 (entrevista u opinión), va por ahí."""
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 17, "titulo": "T"}])
    E.set_harness(h)
    E._DEP["scrape"] = lambda u: {"title": "Entrevista al presidente de la UIA", "text": "..."}
    E._DEP["opinion"] = lambda u, t, x: "entrevista" in t.lower()
    m = Msg(text="https://medio.com/entrevista-uia sacale lo que dice de las pymes")
    run(E.h_texto(upd(m), ctx()))
    assert h.cargas == [] and mundo.caminos == [("link", "https://medio.com/entrevista-uia")]
    E._DEP["scrape"] = lambda u: {"title": "Suben las tasas", "text": "..."}
    run(E.h_texto(upd(Msg(text="https://medio.com/tasas sacale lo que le pega a las pymes")), ctx()))
    assert [c[0] for c in h.cargas] == ["https://medio.com/tasas"]


def test_al_jefe_con_la_reunion_abierta_va_a_la_agenda(monkeypatch, mundo):
    """«🧠 Al Jefe» con la reunión de agenda abierta va a la deliberación de la agenda, como /jefe."""
    import agenda_reunion_bot as AB
    delib = []

    async def deliberar(update, texto, tipo):
        delib.append((texto, tipo))
        return True
    run(E.h_texto(upd(Msg(text="sumá algo de economías regionales")), ctx()))
    monkeypatch.setattr(JB, "reunion_abierta", lambda: True)
    monkeypatch.setattr(AB, "_deliberar_y_responder", deliberar)
    tocar("gv2_j:1")
    assert delib == [("sumá algo de economías regionales", "texto")] and mundo.jefe == []


# ── revisión 2 (30/11): pruebas del revisor, invertidas ─────────────────────────────────────────────────────────────────
def test_texto_de_una_persona_no_viaja_como_tema(mundo):
    """1: en un reenvío de una persona con varios links, su texto no va ni como instrucción ni como tema (encargar_nota usa el
    tema de título si no puede leer la principal)."""
    h = HarnessFalso(encargar={"ok": True, "job_id": 16, "modo": "directo", "titulo": "T"})
    E.set_harness(h)
    m = Msg(text="mirá estas dos que te digo en privado https://a.com/1 https://b.com/2",
            forward_origin=types.SimpleNamespace(sender_user_name="Oculto"))
    run(E.h_texto(upd(m), ctx()))
    tocar("gv2_n:1")
    tema, fuentes, instr = h.encargos[0]
    assert instr == "" and tema == "nota de Leo con 2 fuentes"


def test_foto_reenviada_con_solo_wame_no_va_al_camino_del_link(mundo):
    """2: una foto reenviada cuyo epígrafe solo trae un link de WhatsApp no entra como link de nota: se ofrece guardarla."""
    E.set_harness(HarnessFalso())
    m = Msg(photo=[Media()], caption="Pedidos y consultas por acá https://wa.me/message/EJEMPLO",
            forward_origin=types.SimpleNamespace(chat=types.SimpleNamespace(title="Canal de un comercio")))
    run(E.h_reenviado_con_caption(upd(m), ctx()))
    assert mundo.caminos == [] and botones(m) == ["gv2_g:1"]


def test_con_la_pausa_puesta_un_clic_no_encarga_ni_pasa_al_jefe(mundo):
    h = HarnessFalso(encargar={"ok": True, "job_id": 18, "modo": "directo", "titulo": "T"})
    E.set_harness(h)
    m = Msg(text="Notas https://a.com/1 https://b.com/2", forward_origin=types.SimpleNamespace(chat=types.SimpleNamespace(title="C")))
    run(E.h_texto(upd(m), ctx()))
    run(E.h_texto(upd(Msg(text="una idea para mañana")), ctx()))
    mundo.pausado = True
    q1, q2 = tocar("gv2_n:1"), tocar("gv2_j:2")
    assert h.encargos == [] and mundo.jefe == []
    assert "En pausa" in q1.respuestas[0] and "En pausa" in q2.respuestas[0]
    assert E.fila(1)["estado"] == "ofrecido" and E.fila(2)["estado"] == "ofrecido"
