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
    def __init__(self, cargar=None, encargar=None, viejo=False):
        self.res_cargar = list(cargar or [])
        self.res_encargar = encargar
        self.viejo, self.cargas, self.encargos = viejo, [], []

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
    kinds = {"x.com": "tweet", "youtube.com": "youtube"}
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
    voz, texto = hs[2], hs[3]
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
    m = Msg(text="https://mundoempresarial.ar/una/ mirá https://medio.com/nota y enfocala en pymes del interior")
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
    m = Msg(text="https://a.com/1 https://b.com/2 https://mundoempresarial.ar/vieja/ https://x.com/u/status/5 comparalas")
    run(E.h_texto(upd(m), ctx()))
    (tema, fuentes, instr), = h.encargos
    assert fuentes == ["https://a.com/1", "https://b.com/2"]          # ni la propia ni la de X como fuente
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


def test_reenviado_de_una_persona_no_lleva_su_nombre(mundo):
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 3, "titulo": "T"}])
    E.set_harness(h)
    origen = types.SimpleNamespace(sender_user=types.SimpleNamespace(first_name="Nombre", id=5))
    run(E.h_texto(upd(Msg(text="mirá lo que salió hoy sobre tasas https://medio.com/tasa", forward_origin=origen)), ctx()))
    assert "de un contacto" in h.cargas[0][1] and "Nombre" not in h.cargas[0][1]


def test_reenviado_sin_links_se_ofrece(mundo):
    m = Msg(text="mañana hay paro de transporte", forward_origin=types.SimpleNamespace(chat=None))
    run(E.h_texto(upd(m), ctx()))
    assert "reenviaste" in m.enviados[-1][0] and E.fila(1)["texto"].startswith("Te reenvío un mensaje de un contacto")


def test_foto_reenviada_con_link_en_el_epigrafe(mundo):
    h = HarnessFalso(cargar=[{"ok": True, "estado": "directo", "job_id": 4, "titulo": "T"}])
    E.set_harness(h)
    m = Msg(photo=[Media()], caption="Nueva línea de crédito para pymes https://banco.com/linea", forward_origin=types.SimpleNamespace(chat=None))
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
    assert i_agd < i_ev2 < i_jefe < src.index("handle_link))")
    assert "fallback_media=_media_suelta" in src and "MessageHandler(filters.VOICE | filters.AUDIO | filters.VIDEO, _media_suelta)" in src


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
