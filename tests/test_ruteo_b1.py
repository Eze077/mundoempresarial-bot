# -*- coding: utf-8 -*-
"""B1.0 (7/12/2026): la red de pruebas del ruteo de entradas. No cambia nada de lo que hace el bot: lo fija.

Arma la Application con el main() REAL (todos los registrar(), en su orden) sin arrancarla, y fija:
  1. el registro de handlers, grupo por grupo (en PTB, dentro de un grupo atiende el PRIMERO que coincide);
  2. quién atiende cada callback_data que arman el bot (leído de su código en cada corrida) y el harness (lista fija en
     tests/ruteo_b1_botones.py): el handler de PTB y, si es handle_button, la rama;
  3. la matriz de 11 entradas × 6 estados: quién termina atendiendo cada mensaje, con la reunión, las entradas v2 y el Jefe
     corriendo de verdad, y los handlers de main.py, el Jefe, la reunión y la transcripción reemplazados por espías;
  4. la línea de medición de handle_link («B1: la espera X tomó un mensaje (link / texto / jefe)»), sin contenido ni ids;
  5. los casos del punto 4 del relevamiento B1 como xfail(strict=True) con su número: se dan vuelta en B1.1-B1.4;
  6. B1.1: toda espera de user_data está declarada en esperas_bot.py, y cada una en su lugar (texto, foto o auxiliar).

1 y 2 están en tests/ruteo_b1_esperado.txt. Si cambia a propósito: RUTEO_B1_REGENERAR=1 lo reescribe; el diff del archivo en el
commit muestra qué cambió de dueño. Sin red, sin Telegram, sin harness (salvo la prueba que compara la lista fija con una copia
local, que se saltea si no la hay). Ids inventados."""
import ast
import asyncio
import datetime
import difflib
import glob
import logging
import os
import re
import socket
import sys
import types

import pytest
import requests
from telegram import Audio, CallbackQuery, Chat, Document, Message, MessageEntity, PhotoSize, Update, User, Video, Voice
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import esperas_bot  # noqa: E402
import ruteo_b1_botones as RB  # noqa: E402

ESPERADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ruteo_b1_esperado.txt")
CHAT = USUARIO = 1000001                      # inventados
ID_JEFE = 900                                 # un mensaje del Jefe (el doble del harness lo reconoce)
BANDERAS = {"AGENDA_REUNION": "1", "MENU_V2": "1", "ENTRADAS_V2": "1", "JEFE_DIRECTIVAS": "1"}   # producción, 30/11
FINAL = "main.handle_button [FINAL «Error: no hay nota pendiente.»]"
NS = types.SimpleNamespace


def run(coro):
    return asyncio.run(coro)


# ── sin red (propio de este archivo: el bloqueo de conftest vive en el fixture harness_real, que acá no se usa) ─────────────

class SalioALaRed(BaseException):
    """BaseException a propósito: no la tapa un `except Exception` del bot, y un xfail(raises=AssertionError) no la toma como
    la falla esperada. Una prueba que quiera salir a la red termina en error."""


_LOCAL = ("127.0.0.1", "::1", "localhost")


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    """`connect` solo a la máquina propia (en Windows asyncio arma su socketpair con un connect a 127.0.0.1) y `getaddrinfo` solo
    de la máquina propia (lo usan requests y httpx antes de conectar; también cubre el loop de Windows, que conecta sin
    socket.connect)."""
    conectar, resolver = socket.socket.connect, socket.getaddrinfo

    def _connect(self, direccion, *a, **k):
        if isinstance(direccion, tuple) and direccion and direccion[0] in _LOCAL:
            return conectar(self, direccion, *a, **k)
        raise SalioALaRed("connect a %r" % (direccion,))

    def _getaddrinfo(host, *a, **k):
        if host in _LOCAL or host in (None, b"localhost"):
            return resolver(host, *a, **k)
        raise SalioALaRed("getaddrinfo de %r" % (host,))
    monkeypatch.setattr(socket.socket, "connect", _connect)
    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)


def test_el_bloqueo_de_red_actua():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(SalioALaRed):
            s.connect(("192.0.2.1", 9))                  # TEST-NET-1 (RFC 5737): no es de nadie
    finally:
        s.close()
    with pytest.raises(SalioALaRed):
        socket.getaddrinfo("api.telegram.org", 443)
    with pytest.raises(SalioALaRed):
        requests.get("https://api.telegram.org/", timeout=1)        # requests no la convierte en su error de conexión
    a, b = socket.socketpair()                                       # el loopback sigue andando
    a.close()
    b.close()
    assert run(asyncio.sleep(0, result="ok")) == "ok"


@pytest.fixture
def main(monkeypatch):
    for k in ("TELEGRAM_TOKEN", "WP_USER", "WP_PASS"):
        monkeypatch.setenv(k, "falso")
    for k, v in BANDERAS.items():
        monkeypatch.setenv(k, v)
    for k in ("PAUSA_GENERAL", "HARNESS_DIR"):
        monkeypatch.delenv(k, raising=False)
    import main as m
    monkeypatch.setattr(m, "BOT_PAUSED", False)
    monkeypatch.setattr(m, "ADMIN_CHAT_ID", str(CHAT))     # handle_link no persiste nada
    return m


def armar(m, monkeypatch, **espias):
    """La Application de main() sin arrancarla (ni lock, ni Telegram, ni jobs). `espias`: nombre de main.py → reemplazo, ANTES de
    main(): así los usan también los satélites, que reciben esos handlers en su registrar()."""
    import agenda_reunion_bot
    import entradas_v2
    import jefe_directivas_bot
    import menu_v2
    monkeypatch.setattr(entradas_v2, "_DEP", {})               # lo que guardan los registrar(): vuelve a como estaba al final
    monkeypatch.setattr(menu_v2, "_DEP", {})
    monkeypatch.setattr(jefe_directivas_bot, "_LINK", {"f": None})
    monkeypatch.setattr(agenda_reunion_bot, "abierta", lambda: False)
    monkeypatch.setattr(m, "_soltar_pendientes", lambda *a, **k: True)
    monkeypatch.setattr(m, "_wait_for_lock_release", lambda *a, **k: None)
    monkeypatch.setattr(m, "_restore_scheduled_jobs", lambda app: None)
    monkeypatch.setattr(m._f1, "instalar_medicion_respuestas", lambda **k: None)
    for nombre, f in espias.items():
        monkeypatch.setattr(m, nombre, f)
    apps = []
    monkeypatch.setattr(Application, "run_polling", lambda self, **k: apps.append(self))
    m.main()
    return apps[0]


def atiende(app, upd, grupo=0):
    for h in app.handlers.get(grupo, []):
        r = h.check_update(upd)
        if r is not None and r is not False:
            return h
    return None


def quien(h):
    f = h.callback
    return "%s.%s" % (getattr(f, "__module__", "?"), getattr(f, "__qualname__", repr(f)).replace(".<locals>", ""))


def firma(h):
    if isinstance(h, CommandHandler):
        det = " ".join("/" + c for c in sorted(h.commands))
    elif isinstance(h, CallbackQueryHandler):
        det = h.pattern.pattern if h.pattern is not None else "(cualquier botón)"
    elif isinstance(h, MessageHandler):
        det = str(h.filters)
    else:
        det = ""
    return "%s %s → %s" % (type(h).__name__, det, quien(h))


# ── el modelo de handle_button: la primera rama de arriba cuya condición sobre query.data coincide ─────────────────────────

def _condiciones(test):
    out = []
    for n in ast.walk(test):
        if isinstance(n, ast.Compare) and _es_data(n.left):
            for op, c in zip(n.ops, n.comparators):
                if isinstance(op, ast.Eq) and isinstance(c, ast.Constant) and isinstance(c.value, str):
                    out.append(("==", c.value))
                elif isinstance(op, ast.In) and isinstance(c, (ast.Tuple, ast.List, ast.Set)):
                    out += [("==", e.value) for e in c.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "startswith" and _es_data(n.func.value) and n.args:
            a = n.args[0]
            vals = a.elts if isinstance(a, ast.Tuple) else [a]
            out += [("*", e.value) for e in vals if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return out


def _es_data(n):
    return (isinstance(n, ast.Attribute) and n.attr == "data") or (isinstance(n, ast.Name) and n.id in ("data", "d", "cb", "cbd"))


def _coincide(conds, valor):
    return any(valor == v if k == "==" else valor.startswith(v) for k, v in conds)


def ramas_handle_button(fuente):
    fn = next(n for n in ast.walk(ast.parse(fuente)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_button")
    ramas = []

    def recorrer(cuerpo):
        for st in cuerpo:
            if isinstance(st, ast.Try):
                recorrer(st.body)
            while isinstance(st, ast.If):
                conds = _condiciones(st.test)
                if conds:
                    ramas.append(conds)
                st = st.orelse[0] if len(st.orelse) == 1 and isinstance(st.orelse[0], ast.If) else None
    recorrer(fn.body)
    return ramas


def dueno_boton(app, ramas, valor):
    q = CallbackQuery("1", User(USUARIO, "Operador", False), "1", data=valor)
    h = atiende(app, Update(1, callback_query=q))
    if h is None:
        return "nadie"
    if quien(h) != "main.handle_button":
        return quien(h)
    for conds in ramas:
        for k, v in conds:
            if _coincide([(k, v)], valor):
                return "main.handle_button [%s%s]" % (v, "…" if k == "*" else "")
    return FINAL


# Los que se arman en tiempo de ejecución y el AST no ve (leídos a mano): entradas_v2.ofrecer(antes=[(…, "gv2_n")]).
EXTRA_BOT = ("gv2_n:{}",)


def tabla_botones(app, fuente):
    ramas = ramas_handle_button(fuente)
    bot = set(RB.plantillas(RAIZ_BOT)) | set(EXTRA_BOT)
    filas = []
    for p in sorted(bot | set(RB.HARNESS)):
        origen = "bot+harness" if (p in bot and p in RB.HARNESS) else ("bot" if p in bot else "harness")
        filas.append("%-11s %-36s %s" % (origen, p, dueno_boton(app, ramas, p.replace("{}", "20261207"))))
    return filas


def _fuente_main():
    with open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8") as f:
        return f.read()


def _secciones():
    out, actual = {}, None
    with open(ESPERADO, encoding="utf-8") as f:
        for linea in f.read().splitlines():
            if linea.startswith("[") and linea.endswith("]"):
                actual = out.setdefault(linea[1:-1], [])
            elif actual is not None and linea.strip():
                actual.append(linea)
    return out


def _comparar(seccion, hoy):
    if os.environ.get("RUTEO_B1_REGENERAR") == "1":
        secs = _secciones() if os.path.exists(ESPERADO) else {}
        secs[seccion] = hoy
        with open(ESPERADO, "w", encoding="utf-8", newline="\n") as f:
            f.write("# B1.0: quién atiende hoy cada cosa. Lo controla tests/test_ruteo_b1.py; RUTEO_B1_REGENERAR=1 lo reescribe.\n"
                    "# [registro]: grupo, handler, filtro o patrón → función, en el orden de main() (en un grupo gana el primero).\n"
                    "# [botones]: quién arma el botón, su callback_data ({} = un valor) → quién lo atiende. En handle_button: la\n"
                    "# primera rama de arriba cuya condición sobre query.data coincide (FINAL = ninguna).\n")
            for k in ("registro", "botones"):
                if k in secs:
                    f.write("\n[%s]\n%s\n" % (k, "\n".join(secs[k])))
        return
    antes = _secciones().get(seccion, [])
    if antes != hoy:
        diff = "\n".join(difflib.unified_diff(antes, hoy, "esperado", "hoy", lineterm="", n=0))
        pytest.fail("El ruteo cambió (%s). Si es a propósito, RUTEO_B1_REGENERAR=1 y revisá el diff:\n%s" % (seccion, diff))


# ══ 1 y 2: registro y botones ═════════════════════════════════════════════════════════════════════════════════════════

def test_registro_de_handlers(main, monkeypatch):
    app = armar(main, monkeypatch)
    hoy = ["%d %s" % (g, firma(h)) for g in sorted(app.handlers) for h in app.handlers[g]]
    _comparar("registro", hoy)


def test_quien_atiende_cada_boton(main, monkeypatch):
    app = armar(main, monkeypatch)
    _comparar("botones", tabla_botones(app, _fuente_main()))


def test_ningun_boton_del_bot_cae_al_final_salvo_los_conocidos(main, monkeypatch):
    """Los h_wp_ de /programadas son el caso 6 (xfail abajo); los demás que caen al final son del harness."""
    app = armar(main, monkeypatch)
    caen = sorted(f.split()[1] for f in tabla_botones(app, _fuente_main()) if f.startswith("bot") and f.endswith(FINAL))
    assert caen == ["h_wp_publish_now:{}", "h_wp_reschedule:{}", "h_wp_to_draft:{}"]


def test_lista_del_harness_al_dia():
    """La lista fija contra una copia local del harness (HARNESS_DIR_PRUEBA o ../me-harness). En el CI del bot no la hay."""
    from conftest import copia_del_harness
    d = copia_del_harness()
    if not d:
        pytest.skip("no está la copia del harness (HARNESS_DIR_PRUEBA)")
    faltan, sobran, _ = RB.comparar(d)
    assert (faltan, sobran) == ([], []), "la lista del harness cambió: corré python tests/ruteo_b1_botones.py %s" % d


# ══ 3: la matriz de entradas × estados ════════════════════════════════════════════════════════════════════════════════

def claves_de_handle_link(fuente):
    """(clave, se mira con «is not None») de cada rama de arriba de handle_link que mira user_data, en su orden: la primera
    abierta se come el texto. Las de f-string (f"awaiting_vv_{c}" for c in ("titulo", …)) se abren en sus cuatro claves."""
    fn = next(n for n in ast.walk(ast.parse(fuente)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_link")
    out = []
    for st in fn.body:
        if not isinstance(st, (ast.If, ast.Assign)):
            continue
        nodo = st.test if isinstance(st, ast.If) else st.value
        no_none = isinstance(st, ast.If) and isinstance(st.test, ast.Compare) and isinstance(st.test.ops[0], ast.IsNot)
        for n in ast.walk(nodo):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", None) in ("get", "pop") \
                    and getattr(n.func.value, "attr", None) == "user_data" and n.args:
                a = n.args[0]
                if isinstance(a, ast.Constant):
                    out.append((a.value, no_none))
                elif isinstance(a, ast.JoinedStr):
                    comp = next(c for c in ast.walk(nodo) if isinstance(c, ast.comprehension))
                    pre = "".join(str(x.value) for x in a.values if isinstance(x, ast.Constant))
                    out += [(pre + e.value, no_none) for e in comp.iter.elts]
    return out


def espera_que_toma(ud, claves):
    for k, no_none in claves:
        v = ud.get(k)
        if (v is not None) if no_none else v:
            return k
    return None


ENTRADAS = {
    "texto":      {"text": "Mañana miramos el dólar"},
    "link":       {"text": "https://diario.ejemplo.com.ar/economia/nota-123"},
    "jefe":       {"text": "Jefe, hoy nada de Milei"},
    "reply_jefe": {"text": "dale, hacelo", "reply_jefe": True},
    "voz_jefe":   {"voice": True, "dice": "Jefe, hoy nada de Milei"},
    "voz":        {"voice": True, "dice": "una idea para el finde"},
    "audio":      {"audio": True, "dice": "una entrevista grabada"},
    "foto":       {"photo": True},
    "foto_jefe":  {"photo": True, "caption": "Jefe, poné esta foto en la nota"},
    "pdf":        {"document": True},
    "video":      {"video": True},
}
ESTADOS = {
    "nada": {},
    "espera": {"awaiting_brief_title_for": 101},                        # ✏️ Título de una tarjeta, sin contestar
    "sueltas": {"awaiting_kw_panel_msg_id": 501, "awaiting_kw_panel_chat_id": CHAT, "awaiting_kw_prompt_msg_id": 502},  # caso 2
    "solo_foto": {"awaiting_enc_foto": True},
    "evento": {"evento": {"titulo": "Una cobertura"}},
    "reunion": {},                                                      # la reunión de agenda abierta
}

# Hoy. «link:<clave>» = handle_link y esa espera se lo come; «📌» = entradas v2 ofrece guardarlo; «—» = ningún handler.
MATRIZ = {
    "texto":      ("📌", "link:awaiting_brief_title_for", "link", "link", "link:evento", "reunión"),
    "link":       ("link", "link:awaiting_brief_title_for", "link", "link", "link:evento", "reunión"),
    "jefe":       ("jefe", "link:awaiting_brief_title_for", "link", "link", "link:evento", "reunión"),
    "reply_jefe": ("jefe", "link:awaiting_brief_title_for", "link", "link", "link:evento", "reunión"),
    "voz_jefe":   ("jefe", "media", "media", "media", "media", "reunión"),
    "voz":        ("jefe", "media", "media", "media", "media", "reunión"),
    "audio":      ("📌", "media", "media", "media", "media", "reunión"),
    "foto":       ("📌", "foto", "foto", "foto", "foto", "📌"),
    "foto_jefe":  ("jefe", "foto", "foto", "foto", "foto", "foto"),
    "pdf":        ("doc", "doc", "doc", "doc", "doc", "doc"),
    "video":      ("📌", "media", "media", "media", "media", "📌"),
}


class _Media:
    file_id = file_unique_id = "x1"
    file_name = mime_type = None

    def __init__(self, **kw):
        self.__dict__.update(kw)

    async def get_file(self, **kw):
        return NS(download_to_drive=self._bajar)

    async def _bajar(self, *a, **k):
        return None


class _Msg:
    """El mensaje de Leo que ven los handlers (duck typing): registra lo que el bot le contesta."""

    def __init__(self, e, enviados):
        self.message_id, self.chat_id, self.enviados = 4242, CHAT, enviados
        self.chat = NS(id=CHAT, type="private")
        self.from_user = NS(id=USUARIO, is_bot=False)
        self.text, self.caption, self.forward_origin = e.get("text"), e.get("caption"), None
        self.voice = _Media() if e.get("voice") else None
        self.audio = _Media(file_name="entrevista.mp3", mime_type="audio/mpeg") if e.get("audio") else None
        self.video = _Media() if e.get("video") else None
        self.photo = [_Media()] if e.get("photo") else []
        self.document = _Media(file_name="columna.pdf", mime_type="application/pdf") if e.get("document") else None
        self.reply_to_message = NS(message_id=ID_JEFE, from_user=NS(is_bot=True), text="¿Lo hago?", caption=None) \
            if e.get("reply_jefe") else None

    async def reply_text(self, texto, **kw):
        self.enviados.append(texto)
        return _Msg({}, self.enviados)

    async def edit_text(self, texto, **kw):
        self.enviados.append(texto)

    async def delete(self):
        return None


def update_real(e, editado=False):
    """El Update de Telegram de verdad: con él PTB decide qué handler coincide (los filtros miran estos objetos)."""
    chat = Chat(CHAT, "private")
    kw = {}
    if "text" in e:
        kw["text"] = e["text"]
        if e["text"].startswith("/"):
            kw["entities"] = (MessageEntity(MessageEntity.BOT_COMMAND, 0, len(e["text"].split()[0])),)
    if e.get("caption"):
        kw["caption"] = e["caption"]
    if e.get("voice"):
        kw["voice"] = Voice("v1", "uv1", 3)
    if e.get("audio"):
        kw["audio"] = Audio("a1", "ua1", 60, file_name="entrevista.mp3", mime_type="audio/mpeg")
    if e.get("photo"):
        kw["photo"] = (PhotoSize("p1", "up1", 90, 90),)
    if e.get("document"):
        kw["document"] = Document("d1", "ud1", file_name="columna.pdf", mime_type="application/pdf")
    if e.get("video"):
        kw["video"] = Video("w1", "uw1", 640, 360, 5)
    ahora = datetime.datetime.now(datetime.timezone.utc)
    if e.get("reply_jefe"):
        kw["reply_to_message"] = Message(ID_JEFE, ahora, chat, from_user=User(2000002, "bot", True), text="¿Lo hago?")
    msg = Message(4242, ahora, chat, from_user=User(USUARIO, "Operador", False), **kw)
    msg.set_bot(NS(username="bot_de_prueba", defaults=None))      # CommandHandler mira el @usuario del bot en «/cmd@bot»
    return Update(1, edited_message=msg) if editado else Update(1, message=msg)


@pytest.fixture
def mesa(main, monkeypatch):
    """La app con espías en las puntas. `mesa.pasar(entrada, estado)` → (quién terminó atendiendo, lo que se le contestó a Leo,
    cuántas veces se transcribió). `reales`: handlers de main.py que NO se reemplazan (para ver qué hacen de verdad)."""
    import agenda_reunion_bot
    import entradas_v2
    import jefe_directivas_bot
    m = main
    t = NS(app=None, dice="")
    rastro, trans = [], []
    claves = claves_de_handle_link(_fuente_main())

    def esp(nombre):
        async def f(update, context, *a, **k):
            if nombre == "link":
                clave = espera_que_toma(context.user_data, claves)
                rastro.append("link:" + clave if clave else "link")
            else:
                rastro.append(nombre)
        return f

    async def jefe(*a, **k):
        rastro.append("jefe")
        return True

    async def reunion(*a, **k):
        rastro.append("reunión")
        return True

    async def ofrecer(*a, **k):
        rastro.append("📌")
        return 1

    def transcribir(path, contexto=""):
        trans.append(path)
        return t.dice
    monkeypatch.setattr(jefe_directivas_bot, "_procesar_y_responder", jefe)
    monkeypatch.setattr(jefe_directivas_bot, "_H", NS(dir=NS(es_mensaje_del_jefe=lambda mid, texto: mid == ID_JEFE)))
    monkeypatch.setattr(agenda_reunion_bot, "_deliberar_y_responder", reunion)
    monkeypatch.setattr(entradas_v2, "ofrecer", ofrecer)
    monkeypatch.setattr(entradas_v2, "ocr_imagen", lambda path: "")
    espias = {"handle_link": esp("link"), "handle_photo_message": esp("foto"), "handle_evento_media": esp("media"),
              "handle_document": esp("doc"), "cmd_set_frases_base": esp("set_frases_base"), "_whisper_from_file": transcribir}

    def preparar(reales=()):
        t.app = armar(m, monkeypatch, **{k: v for k, v in espias.items() if k not in reales})

    def pasar(entrada, estado, user_data=None):
        e = ENTRADAS[entrada] if isinstance(entrada, str) else entrada
        t.dice = e.get("dice", "")
        rastro.clear()
        trans.clear()
        enviados = []
        monkeypatch.setattr(agenda_reunion_bot, "abierta", lambda: estado == "reunion")
        h = atiende(t.app, update_real(e))
        if h is None:
            return "—", enviados, 0
        msg = _Msg(e, enviados)
        upd = NS(message=msg, effective_message=msg, effective_chat=msg.chat, effective_user=msg.from_user, callback_query=None)
        ud = dict(ESTADOS[estado]) if user_data is None else user_data
        ctx = NS(user_data=ud, chat_data={}, bot=NS(), args=[], application=NS())
        run(h.callback(upd, ctx))
        return (rastro[-1] if rastro else "sin espía: " + quien(h)), enviados, len(trans)

    t.preparar, t.pasar = preparar, pasar
    return t


def test_matriz_de_entradas_por_estados(mesa):
    mesa.preparar()
    hoy = {ent: tuple(mesa.pasar(ent, est)[0] for est in ESTADOS) for ent in ENTRADAS}
    assert hoy == MATRIZ


# ══ 4: la línea de medición de handle_link ════════════════════════════════════════════════════════════════════════════

def test_la_medicion_mira_las_esperas_en_el_orden_de_handle_link():
    """esperas_bot.TEXTO (lo que mira la medición y, con B1_ESPERAS, en_otro_flujo) es lo que mira handle_link, en su orden.
    OJO: claves_de_handle_link solo ve las sentencias de PRIMER nivel de handle_link (los `if` y las asignaciones de su cuerpo):
    una rama nueva metida dentro de un `try` o de un `if` anidado no la ve, y esta prueba no avisa. Los 53 fijos hacen que se
    note una rama que se agrega o se saca arriba; una clave nueva en cualquier lado la ataja la prueba de la sección 6 (toda
    espera del código, declarada)."""
    claves = claves_de_handle_link(_fuente_main())
    assert len(claves) == 53
    assert [k for k, _ in claves] == list(esperas_bot.TEXTO)
    assert {k for k, no_none in claves if no_none} == set(esperas_bot.NO_ES_NONE)


@pytest.mark.parametrize("texto,tipo", [("12:3x", "texto"), ("https://diario.ejemplo.com.ar/a", "link"), ("Jefe, mañana", "jefe")])
def test_linea_de_medicion_sin_contenido_ni_ids(main, caplog, texto, tipo):
    msg = _Msg({"text": texto}, [])
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        run(main.handle_link(NS(message=msg, effective_message=msg), NS(user_data={"awaiting_enc_hora": True}, chat_data={})))
    lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith("B1:")]
    assert lineas == ["B1: la espera awaiting_enc_hora tomó un mensaje (%s)" % tipo]
    assert texto not in lineas[0] and str(CHAT) not in lineas[0]
    assert msg.enviados == ["Formato inválido. DD/MM HH:MM (o HH:MM para hoy):"]       # la espera hizo lo de siempre


@pytest.mark.parametrize("ud,clave", [
    ({"awaiting_ajuste": 7, "awaiting_brief_title_for": 101}, "awaiting_ajuste"),       # la más vieja de handle_link (caso 4)
    ({"evento": {}}, "evento"), ({"awaiting_ln_feedback": 0}, "awaiting_ln_feedback"),  # «is not None»: {} y 0 cuentan
    ({"waiting_for_new_source": False}, None),                                          # apagada con False
    ({"awaiting_kw_panel_msg_id": 501}, None), ({"awaiting_enc_foto": True}, None), ({}, None)])   # handle_link no las mira
def test_la_medicion_elige_la_misma_espera_que_handle_link(main, caplog, ud, clave):
    assert espera_que_toma(ud, claves_de_handle_link(_fuente_main())) == clave
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        main._b1_medir(ud, "algo")
    lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith("B1:")]
    assert lineas == (["B1: la espera %s tomó un mensaje (texto)" % clave] if clave else [])


def test_sin_espera_no_hay_linea(main, caplog):
    msg = _Msg({"text": "hola"}, [])
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        run(main.handle_link(NS(message=msg, effective_message=msg), NS(user_data={"awaiting_kw_panel_msg_id": 1}, chat_data={})))
    assert not [r for r in caplog.records if r.getMessage().startswith("B1:")]
    assert msg.enviados == ["No encontré un link en el mensaje. Mandame una URL (http/https)."]


# ══ 5: los casos del relevamiento, del lado de lo que debería pasar ════════════════════════════════════════════════════

def _xf(caso, motivo):
    """Falla HOY por una aserción (no por un error de la prueba). El día que pase, strict la vuelve roja: se saca la marca."""
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="caso %s: %s" % (caso, motivo))


@_xf(1, "con una espera abierta, los audios y las fotos no tienen respuesta")
@pytest.mark.parametrize("entrada", ["voz", "foto"])
def test_caso1_audio_y_foto_con_espera_abierta_tienen_respuesta(mesa, entrada):
    mesa.preparar(reales=("handle_evento_media", "handle_photo_message"))
    _, enviados, _ = mesa.pasar(entrada, "espera")
    assert enviados, "nadie le contestó a Leo"


@_xf("1 (nuevo, B1.0)", "con la reunión de agenda abierta, una foto con epígrafe «Jefe, …» no tiene respuesta: el Jefe se "
     "corre por la reunión, entradas v2 la deja por el «Jefe» y handle_photo_message no tiene nada que hacer")
def test_caso1_foto_al_jefe_con_la_reunion_abierta_tiene_respuesta(mesa):
    mesa.preparar(reales=("handle_photo_message",))
    _, enviados, _ = mesa.pasar("foto_jefe", "reunion")
    assert enviados, "nadie le contestó a Leo"


@_xf(2, "tres claves auxiliares sueltas apagan al Jefe hasta el próximo reinicio")
def test_caso2_claves_sueltas_no_apagan_al_jefe(mesa):
    mesa.preparar()
    assert mesa.pasar("jefe", "sueltas")[0] == "jefe"


@_xf(3, "una pregunta olvidada se come el link que sigue (P3 a: es una nota nueva)")
@pytest.mark.parametrize("espera", ["awaiting_tweet_directiva", "awaiting_brief_title_for", "waiting_for_edit_title",
                                    "awaiting_ajuste"])
def test_caso3_un_link_con_una_pregunta_abierta_es_nota_nueva(mesa, espera):
    mesa.preparar()
    assert mesa.pasar("link", "nada", user_data={espera: 101})[0] == "link"


@_xf("3b", "un «Jefe, …» con el ✏️ Título abierto queda como título de la nota")
def test_caso3b_jefe_con_titulo_abierto_va_al_jefe(mesa):
    mesa.preparar()
    assert mesa.pasar("jefe", "espera")[0] == "jefe"


@_xf(4, "gana la pregunta más vieja, no la última")
def test_caso4_gana_la_ultima_pregunta(mesa):
    mesa.preparar()
    ud = {"awaiting_ajuste": 7, "awaiting_brief_title_for": 101}    # primero ✏️ Ajustar, después ✏️ Título
    assert mesa.pasar("texto", "nada", user_data=ud)[0] == "link:awaiting_brief_title_for"


@_xf("5 y 3e", "una espera no se puede cerrar: no hay /cancelar")
def test_caso5_hay_cancelar(main, monkeypatch):
    app = armar(main, monkeypatch)
    assert atiende(app, update_real({"text": "/cancelar"})) is not None


@_xf(6, "los tres botones de /programadas caen al final de handle_button y borran el panel")
@pytest.mark.parametrize("valor", ["h_wp_reschedule:1", "h_wp_publish_now:1", "h_wp_to_draft:1"])
def test_caso6_botones_de_programadas_tienen_dueno(main, monkeypatch, valor):
    app = armar(main, monkeypatch)
    assert dueno_boton(app, ramas_handle_button(_fuente_main()), valor) != FINAL


def _query(data):
    q = NS(data=data, editado=[], message=NS(chat_id=CHAT, message_id=77))

    async def answer(*a, **k):
        return None

    async def edit_message_text(texto, **k):
        q.editado.append(texto)
    q.answer, q.edit_message_text = answer, edit_message_text
    return q


def test_hoy_el_final_de_handle_button_pisa_el_mensaje(main):
    q = _query("zz_b1_sin_dueno:1")
    run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO)), NS(user_data={}, chat_data={}, bot=NS())))
    assert q.editado == ["Error: no hay nota pendiente."]


@_xf(7, "un botón sin dueño reemplaza el mensaje por «Error: no hay nota pendiente.»")
def test_caso7_boton_sin_dueno_no_pisa_el_mensaje(main):
    q = _query("zz_b1_sin_dueno:1")
    run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO)), NS(user_data={}, chat_data={}, bot=NS())))
    assert q.editado == []


@_xf(8, "una espera de solo foto manda el «Jefe, …» a handle_link")
def test_caso8_espera_de_foto_no_frena_al_jefe(mesa):
    mesa.preparar()
    assert mesa.pasar("jefe", "solo_foto")[0] == "jefe"


@_xf(9, "el Jefe transcribe entero cualquier archivo de audio antes de ver si es para él")
def test_caso9_archivo_de_audio_que_no_es_para_el_jefe_no_se_transcribe(mesa):
    mesa.preparar()
    dueno, _, transcripciones = mesa.pasar("audio", "nada")
    assert dueno == "📌" and transcripciones == 0


def test_ptb_no_deja_cambiar_query_data():
    q = CallbackQuery("1", User(USUARIO, "Operador", False), "1", data="h_cola_set:1:auto")
    with pytest.raises(AttributeError):
        q.data = "h_cola_back:1"


@_xf(10, "h_cola_set hace `await query.data.__class__` y `query.data = …`: con PTB termina en «Error interno» (B4)")
def test_caso10_handle_button_no_toca_query_data():
    fn = next(n for n in ast.walk(ast.parse(_fuente_main())) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_button")
    malos = [n.lineno for n in ast.walk(fn)
             if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "data" for t in n.targets))
             or (isinstance(n, ast.Await) and isinstance(n.value, ast.Attribute) and n.value.attr == "__class__")]
    assert malos == []


@_xf(11, "un mensaje EDITADO vuelve a disparar el comando (T4: ningún handler toma editados)")
def test_caso11_comando_editado_no_se_ejecuta(main, monkeypatch):
    app = armar(main, monkeypatch)
    assert atiende(app, update_real({"text": "/briefing"}, editado=True)) is None


@_xf(12, "un comando que no existe no tiene respuesta (T5)")
def test_caso12_comando_desconocido_tiene_respuesta(main, monkeypatch):
    app = armar(main, monkeypatch)
    assert atiende(app, update_real({"text": "/comando_que_no_existe"})) is not None


# ══ 6: B1.1, las esperas declaradas en un solo lugar (esperas_bot.py) ═════════════════════════════════════════════════════

_ESPERA = re.compile(r"^(?:awaiting|waiting)\w*$")
_PREFIJOS_VIEJOS = {"awaiting", "waiting"}          # la regla de agenda_reunion_bot (B1_ESPERAS apagada): no son claves


def _arboles_del_bot():
    """(archivo, AST) de los .py del bot, sin esperas_bot.py (lo que se declara) ni las pruebas."""
    for p in sorted(glob.glob(os.path.join(RAIZ_BOT, "*.py"))):
        if os.path.basename(p) != "esperas_bot.py":
            with open(p, encoding="utf-8") as f:
                yield os.path.basename(p), ast.parse(f.read())


def literales_del_bot():
    """{texto: archivos} de cada literal de texto del código del bot (sin los pedazos de un f-string) y los comienzos de los
    f-string de esperas (f"awaiting_vv_{c}" → "awaiting_vv_")."""
    lits, prefijos = {}, set()
    for nombre, arbol in _arboles_del_bot():
        en_f = {id(v) for n in ast.walk(arbol) if isinstance(n, ast.JoinedStr) for v in n.values}
        for n in ast.walk(arbol):
            if isinstance(n, ast.JoinedStr) and n.values and isinstance(n.values[0], ast.Constant) \
                    and _ESPERA.match(str(n.values[0].value)):
                prefijos.add(n.values[0].value)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in en_f:
                lits.setdefault(n.value, set()).add(nombre)
    return lits, prefijos


def _auxiliares():
    return [k for v in esperas_bot.AUXILIARES.values() for k in v]


def _declaradas():
    return list(esperas_bot.TEXTO) + list(esperas_bot.FOTO) + _auxiliares()


def test_toda_espera_del_codigo_esta_declarada():
    lits, prefijos = literales_del_bot()
    decl = set(_declaradas())
    sin_declarar = sorted(k for k in lits if _ESPERA.match(k) and k not in decl | _PREFIJOS_VIEJOS)
    assert sin_declarar == [], "declarala en esperas_bot.py (TEXTO, FOTO o AUXILIARES): %s" % sin_declarar
    assert prefijos == {"awaiting_vv_", "awaiting_efem_"}
    assert all(any(k.startswith(p) for k in esperas_bot.TEXTO) for p in prefijos)


def test_lo_declarado_esta_en_el_codigo_y_una_sola_vez():
    lits, _ = literales_del_bot()
    decl = _declaradas()
    assert len(decl) == len(set(decl)) == 65                     # 53 de texto, 2 de foto, 10 auxiliares
    assert sorted(k for k in decl if k not in lits) == []        # una declarada que el bot ya no usa: sacala
    assert set(esperas_bot.NO_ES_NONE) <= set(esperas_bot.TEXTO)
    assert set(esperas_bot.AUXILIARES) <= set(esperas_bot.TEXTO)  # cada auxiliar acompaña a una espera de texto


def _funcion(nombre):
    return next(n for n in ast.walk(ast.parse(_fuente_main())) if isinstance(n, ast.AsyncFunctionDef) and n.name == nombre)


def _literales(nodo):
    return {n.value for n in ast.walk(nodo) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def test_las_de_solo_foto_las_mira_handle_photo_message_y_no_handle_link():
    assert set(esperas_bot.FOTO) <= _literales(_funcion("handle_photo_message"))
    assert not set(esperas_bot.FOTO) & _literales(_funcion("handle_link"))
    assert not set(esperas_bot.FOTO) & _literales(_funcion("handle_evento_media"))
    assert not set(esperas_bot.FOTO) & _literales(_funcion("handle_document"))


def test_las_auxiliares_no_son_ramas_de_handle_link():
    """handle_link las lee DENTRO de la rama de su espera (para rehacer el panel), nunca como condición de una rama."""
    ramas = {k for k, _ in claves_de_handle_link(_fuente_main())}
    assert not set(_auxiliares()) & ramas
    assert set(_auxiliares()) <= _literales(_funcion("handle_link"))


@pytest.mark.parametrize("ud,clave", [
    ({"awaiting_ajuste": 7, "awaiting_brief_title_for": 101}, "awaiting_ajuste"),
    ({"evento": {}}, "evento"), ({"awaiting_ln_feedback": 0}, "awaiting_ln_feedback"), ({"input_evento": {}}, "input_evento"),
    ({"waiting_for_new_source": False}, None), ({"awaiting_kw_panel_msg_id": 501}, None), ({"awaiting_enc_foto": True}, None),
    ({}, None), (None, None)])
def test_que_toma_es_la_misma_espera_que_handle_link(ud, clave):
    assert esperas_bot.que_toma(ud) == clave == espera_que_toma(ud or {}, claves_de_handle_link(_fuente_main()))
