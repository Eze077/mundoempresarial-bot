# -*- coding: utf-8 -*-
"""B1.0 (7/12/2026): la red de pruebas del ruteo de entradas. No cambia nada de lo que hace el bot: lo fija.

Arma la Application con el main() REAL (todos los registrar(), en su orden) sin arrancarla, y fija:
  1. el registro de handlers, grupo por grupo (en PTB, dentro de un grupo atiende el PRIMERO que coincide);
  2. quién atiende cada callback_data que arman el bot (leído de su código en cada corrida) y el harness (lista fija en
     tests/ruteo_b1_botones.py): el handler de PTB y, si es handle_button, la rama;
  3. la matriz de 11 entradas × 6 estados: quién termina atendiendo cada mensaje, con la reunión, las entradas v2 y el Jefe
     corriendo de verdad, y los handlers de main.py, el Jefe, la reunión y la transcripción reemplazados por espías;
  4. la línea de medición de handle_link («B1: la espera X tomó un mensaje (link / texto / jefe)»), sin contenido ni ids;
  5. los casos del punto 4 del relevamiento B1, con su número: los que arreglaron B1.1-B1.4, del lado de lo que tiene que
     pasar; los que faltan (9 y 10, y 11 y 12 con B1_MENSAJES apagada), como xfail(strict=True);
  6. B1.1: toda espera de user_data está declarada en esperas_bot.py, y cada una en su lugar (texto, foto o auxiliar); los ids
     sueltos no son una espera (caso 2) y la espera de una foto frena solo fotos (caso 8);
  7. B1.2: ruteo_botones.py tiene las mismas ramas que handle_button; un botón que llega a handle_button sin rama contesta
     «Ese botón ya no hace nada» (P4) y el mensaje queda como está;
  8. B1.2 (la tabla): todos los botones se registran juntos, en el orden de ruteo_botones.TABLA y con handle_button al último;
     ningún prefijo pisa a otro, y un botón con el prefijo y otro formato sigue a handle_button como antes;
  9. B1.3: ninguna espera se escribe ni se saca a mano (todo pasa por esperas_bot.poner / sacar / una_sola);
 10. B1.3 (b): una pregunta a la vez (P1), vencimiento a los 30 minutos con aviso de una línea (P2), /cancelar, el reply a
     una pregunta va a esa pregunta (T2), los ids sueltos se borran (T1) y los modos ceden ante una pregunta más nueva (T3).
     Los dos casos de Leo del relevamiento, en seco, con los botones de verdad. El reloj de las esperas se mueve a mano.
 11. B1.4: con una pregunta abierta lo dirigido (un «Jefe, …», un reply al Jefe, un audio, una foto, un link de noticia) va
     adonde iría sin la pregunta, y la pregunta sigue abierta (MATRIZ); un reply a la pregunta es su respuesta. Las reglas
     (a) qué es un link de noticia y (b) qué es para el Jefe, (c) lo que se quedan los modos y las preguntas de foto o audio,
     (d) una línea para lo dirigido que nadie toma (una por álbum), y los dos casos de Leo, en seco, con los handlers de verdad.
 12. B1.5: las ramas de las esperas de texto salieron de handle_link a esperas_texto.py (una función por espera, en el orden de
     siempre); main.py las ata a sus globals sin importar main. Lo que leía handle_link con ast (3, 4, 6) lo lee abierto: el
     `for` de las ramas se abre en sus cuerpos. La comparación con el handle_link de antes es tests/b15_mudanza.py.
 13. B1.6, bandera B1_MENSAJES: apagada, el registro de siempre; prendida, la guarda de los editados (T4) y 5 despachadores
     (mensajes_bot.py) en lugar de los 15 handlers de mensajes, cada uno con su lista declarada, y un comando que no existe
     contesta una línea (T5). Toda prueba de la mesa corre con la bandera apagada y prendida; prendida hace lo mismo que
     apagada, salvo dos diferencias declaradas. Los siete casos de Leo de B1.6.
 14. B1.7, el cierre: las banderas B1_ESPERAS, B1_BOTONES, B1_ESPERAS_2 y B1_DIRIGIDO quedaron fijas. El código del bot ya no
     las lee y ponerlas en el entorno (en 0 o en 1) no cambia nada. Las pruebas de «apagada = como antes» de 5, 6, 7, 10 y 11
     se fueron con el camino viejo; las de «prendida» quedaron, sin poner ninguna bandera.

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
from telegram import (Audio, CallbackQuery, Chat, Document, Message, MessageEntity, MessageOriginHiddenUser, PhotoSize, Update,
                      User, Video, Voice)
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import esperas_bot  # noqa: E402
import esperas_texto  # noqa: E402
import mensajes_bot  # noqa: E402
import ruteo_b1_botones as RB  # noqa: E402
import ruteo_botones as RBT  # noqa: E402

ESPERADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ruteo_b1_esperado.txt")
CHAT = USUARIO = 1000001                      # inventados
ID_JEFE = 900                                 # un mensaje del Jefe (el doble del harness lo reconoce)
BANDERAS = {"AGENDA_REUNION": "1", "MENU_V2": "1", "ENTRADAS_V2": "1", "JEFE_DIRECTIVAS": "1"}   # producción, 30/11
P4 = "main.handle_button [P4 «Ese botón ya no hace nada»: alerta, el mensaje queda]"       # B1.2: el botón sin rama
B1_FIJAS = ("B1_ESPERAS", "B1_BOTONES", "B1_ESPERAS_2", "B1_DIRIGIDO")                      # B1.7: el bot ya no las lee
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
    for k in ("PAUSA_GENERAL", "HARNESS_DIR", mensajes_bot.BANDERA) + B1_FIJAS:     # B1_MENSAJES apagada: la prende la prueba
        monkeypatch.delenv(k, raising=False)              # que la quiere. Las fijas de B1.7, afuera (la sección 14 las pone)
    import main as m
    monkeypatch.setattr(m, "BOT_PAUSED", False)
    monkeypatch.setattr(m, "ADMIN_CHAT_ID", str(CHAT))     # handle_link no persiste nada
    return m


def poner(monkeypatch, nombre, valor):
    """Una variable del entorno, puesta o sacada (None). B1_MENSAJES se lee al registrar: va antes de armar la app."""
    if valor is None:
        monkeypatch.delenv(nombre, raising=False)
    else:
        monkeypatch.setenv(nombre, valor)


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
    # B1.3: main() envuelve los envíos de ExtBot (la clase, para todo el proceso): acá nunca.
    monkeypatch.setattr(esperas_bot, "instalar_anclas", espias.pop("instalar_anclas", lambda clase=None: False))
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
        if getattr(h.callback, "formato", None) is not None:      # B1.2: el formato estricto, validado en ruteo_botones
            det += " (formato %s; si no, handle_button)" % h.callback.formato.pattern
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
    """Quién atiende el botón. Lo que llega a handle_button y no tiene rama es P4 (lo contesta su entrada)."""
    q = CallbackQuery("1", User(USUARIO, "Operador", False), "1", data=valor)
    h = atiende(app, Update(1, callback_query=q))
    if h is None:
        return "nadie"
    fmt = getattr(h.callback, "formato", None)                    # B1.2: con el prefijo y otro formato, sigue a handle_button
    if fmt is not None and not fmt.match(valor):
        h = app.handlers[0][-1]
    if quien(h) != "main.handle_button":
        return quien(h)
    for conds in ramas:
        for k, v in conds:
            if _coincide([(k, v)], valor):
                return "main.handle_button [%s%s]" % (v, "…" if k == "*" else "")
    return P4


# Los que se arman en tiempo de ejecución y el AST no ve (leídos a mano): entradas_v2.ofrecer(antes=[(…, "gv2_n")]).
EXTRA_BOT = ("gv2_n:{}",)
# Los que el bot ya no arma pero pueden quedar en mensajes viejos del chat: los h_wp_ de /programadas (B1.2, P5) y los de lo
# retirado (la edición semanal vieja, el boletín viejo y las reglas de agentes), que tuvieron su rama en handle_button hasta B1.7.
VIEJOS = ("h_wp_reschedule:{}", "h_wp_publish_now:{}", "h_wp_to_draft:{}", "h_ed_{}", "h_bol_{}", "h_agtrule_add:{}",
          "h_agtrule_skip:{}")


def tabla_botones(app, fuente):
    ramas = ramas_handle_button(fuente)
    bot = set(RB.plantillas(RAIZ_BOT)) | set(EXTRA_BOT)
    filas = []
    for p in sorted(bot | set(RB.HARNESS) | set(VIEJOS)):
        origen = "bot+harness" if (p in bot and p in RB.HARNESS) else \
            ("bot" if p in bot else ("harness" if p in RB.HARNESS else "viejo"))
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
                    "# primera rama de arriba cuya condición sobre query.data coincide (P4 = ninguna: la alerta, y el mensaje\n"
                    "# queda). viejo = el bot ya no lo arma, pero puede quedar en un mensaje viejo del chat.\n")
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


def test_ningun_boton_del_bot_cae_al_final(main, monkeypatch):
    """Desde B1.2 (P5) ningún botón que arma el bot se queda sin rama: los que caen en P4 son del harness o de mensajes viejos
    (todos los viejos: los h_wp_ de /programadas y, desde B1.7, los de lo retirado)."""
    app = armar(main, monkeypatch)
    tabla = tabla_botones(app, _fuente_main())
    assert sorted(f.split()[1] for f in tabla if f.startswith("bot") and f.endswith(P4)) == []
    viejos = [f for f in tabla if f.startswith("viejo")]
    assert len(viejos) == len(VIEJOS) and all(f.endswith(P4) for f in viejos)


def test_lista_del_harness_al_dia():
    """La lista fija contra una copia local del harness (HARNESS_DIR_PRUEBA o ../me-harness). En el CI del bot no la hay."""
    from conftest import copia_del_harness
    d = copia_del_harness()
    if not d:
        pytest.skip("no está la copia del harness (HARNESS_DIR_PRUEBA)")
    faltan, sobran, _ = RB.comparar(d)
    assert (faltan, sobran) == ([], []), "la lista del harness cambió: corré python tests/ruteo_b1_botones.py %s" % d


def test_el_lector_da_las_dos_ramas_de_un_if_else(tmp_path):
    """Un callback_data `A if c else B` (también anidado) da las plantillas de las dos ramas (el «No esta vez» de las
    efemérides del harness, 8/12/2026)."""
    (tmp_path / "botones.py").write_text(
        'b = [{"text": "Sí", "callback_data": f"aa:{x}" if c else f"bb:{y}"},\n'
        '     {"text": "No", "callback_data": f"cc:{x}" if c else ("dd:fijo" if d else f"ee:{x}:{y}")}]\n', encoding="utf-8")
    assert sorted(RB.plantillas(str(tmp_path))) == ["aa:{}", "bb:{}", "cc:{}", "dd:fijo", "ee:{}:{}"]


# ══ 3: la matriz de entradas × estados ════════════════════════════════════════════════════════════════════════════════

def _fuente_esperas_texto():
    with open(os.path.join(RAIZ_BOT, "esperas_texto.py"), encoding="utf-8") as f:
        return f.read()


def cuerpo_de_handle_link(fuente):
    """Las sentencias de primer nivel que evalúa handle_link (de main.py, `fuente`), en su orden. Desde B1.5 sus ramas viven en
    esperas_texto.py: el `for _rama in _ESPERAS_TEXTO` se abre en los cuerpos de las funciones de esperas_texto.ORDEN, en ese
    orden y sin el `return NotImplemented` del final, como estaban antes adentro de handle_link."""
    fn = next(n for n in ast.walk(ast.parse(fuente)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_link")
    et = ast.parse(_fuente_esperas_texto())
    funcs = {n.name: n for n in et.body if isinstance(n, ast.AsyncFunctionDef)}
    orden = next(n.value for n in et.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "ORDEN")
    out = []
    for st in fn.body:
        if isinstance(st, ast.For) and ast.unparse(st.iter) == "_ESPERAS_TEXTO":
            for e in orden.elts:
                assert ast.unparse(funcs[e.id].body[-1]) == "return NotImplemented", e.id
                out += funcs[e.id].body[:-1]
        else:
            out.append(st)
    return out


def _handle_link_abierta():
    """handle_link con sus ramas adentro (cuerpo_de_handle_link), para mirarle los literales."""
    return ast.Module(body=cuerpo_de_handle_link(_fuente_main()), type_ignores=[])


def claves_de_handle_link(fuente):
    """(clave, se mira con «is not None») de cada rama de arriba de handle_link que mira user_data, en su orden: la primera
    abierta se come el texto. Las de f-string (f"awaiting_vv_{c}" for c in ("titulo", …)) se abren en sus cuatro claves."""
    return _claves_de(cuerpo_de_handle_link(fuente))


def _claves_de(sentencias):
    out = []
    for st in sentencias:
        if not isinstance(st, (ast.If, ast.Assign)):
            continue
        nodo = st.test if isinstance(st, ast.If) else st.value
        prueba = nodo.values[0] if isinstance(nodo, ast.BoolOp) else nodo      # B1.3: «… is not None and not _esp.cede(…)»
        no_none = isinstance(st, ast.If) and isinstance(prueba, ast.Compare) and isinstance(prueba.ops[0], ast.IsNot)
        for n in ast.walk(nodo):
            a = None
            if isinstance(n, ast.Call) and getattr(n.func, "attr", None) in ("get", "pop") \
                    and getattr(n.func.value, "attr", None) == "user_data" and n.args:
                a = n.args[0]
            elif isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "sacar" and len(n.args) >= 2 \
                    and getattr(n.args[0], "attr", None) == "user_data":           # B1.3: _esp.sacar(context.user_data, "k", …)
                a = n.args[1]
            if a is not None:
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

# «link:<clave>» = handle_link y esa espera se lo come; «📌» = entradas v2 ofrece guardarlo; «—» = ningún handler.
# B1.1: «sueltas» es igual a «nada» (caso 2: los ids sueltos no son una espera) y en «solo_foto» lo que no es una foto también
# (caso 8: la espera de una foto frena solo fotos). B1.4: con el ✏️ Título abierto («espera») todo lo dirigido va adonde iría
# sin la pregunta («nada»); el texto común sigue yendo a la pregunta (P3 a).
MATRIZ = {
    "texto":      ("📌", "link:awaiting_brief_title_for", "📌", "📌", "link:evento", "reunión"),
    "link":       ("link", "link", "link", "link", "link:evento", "reunión"),
    "jefe":       ("jefe", "jefe", "jefe", "jefe", "link:evento", "reunión"),
    "reply_jefe": ("jefe", "jefe", "jefe", "jefe", "link:evento", "reunión"),
    "voz_jefe":   ("jefe", "jefe", "jefe", "jefe", "media", "reunión"),
    "voz":        ("jefe", "jefe", "jefe", "jefe", "media", "reunión"),
    "audio":      ("📌", "📌", "📌", "📌", "media", "reunión"),
    "foto":       ("📌", "📌", "📌", "foto", "foto", "📌"),
    "foto_jefe":  ("jefe", "jefe", "jefe", "foto", "foto", "foto"),
    "pdf":        ("doc", "doc", "doc", "doc", "doc", "doc"),
    "video":      ("📌", "📌", "📌", "📌", "media", "📌"),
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
        self.text, self.caption = e.get("text"), e.get("caption")
        self.forward_origin = NS(chat=None, sender_chat=None) if e.get("reenviado") else None
        self.voice = _Media() if e.get("voice") else None
        self.audio = _Media(file_name="entrevista.mp3", mime_type="audio/mpeg") if e.get("audio") else None
        self.video = _Media() if e.get("video") else None
        self.photo = [_Media()] if e.get("photo") else []
        self.document = _Media(file_name="columna.pdf", mime_type="application/pdf") if e.get("document") else None
        self.reply_to_message = NS(message_id=ID_JEFE, from_user=NS(is_bot=True), text="¿Lo hago?", caption=None) \
            if e.get("reply_jefe") else None
        if e.get("responde_a"):                    # B1.3: un reply a un mensaje del bot que no es del Jefe (una pregunta)
            self.reply_to_message = NS(message_id=e["responde_a"], from_user=NS(is_bot=True), text="✏️", caption=None)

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
    if e.get("reenviado"):
        kw["forward_origin"] = MessageOriginHiddenUser(ahora, "Un contacto")
    if e.get("reply_jefe"):
        kw["reply_to_message"] = Message(ID_JEFE, ahora, chat, from_user=User(2000002, "bot", True), text="¿Lo hago?")
    if e.get("responde_a"):
        kw["reply_to_message"] = Message(e["responde_a"], ahora, chat, from_user=User(2000002, "bot", True), text="✏️")
    msg = Message(4242, ahora, chat, from_user=User(USUARIO, "Operador", False), **kw)
    msg.set_bot(NS(username="bot_de_prueba", defaults=None))      # CommandHandler mira el @usuario del bot en «/cmd@bot»
    return Update(1, edited_message=msg) if editado else Update(1, message=msg)


@pytest.fixture(params=[None, "1"], ids=["B1_MENSAJES_apagada", "B1_MENSAJES=1"])
def mensajes(request):
    """B1.6: la bandera B1_MENSAJES con la que la mesa arma la app. Toda prueba de la mesa corre con los 15 handlers de
    mensajes de antes y con el despachador; una que quiere una sola, la fija con parametrize("mensajes", …)."""
    return request.param


@pytest.fixture
def mesa(main, monkeypatch, mensajes):
    """La app con espías en las puntas. `mesa.pasar(entrada, estado)` → (quién terminó atendiendo, lo que se le contestó a Leo,
    cuántas veces se transcribió). `reales`: handlers de main.py que NO se reemplazan (para ver qué hacen de verdad).
    B1.6: la app se arma con B1_MENSAJES como diga `mensajes` (se lee al registrar)."""
    import agenda_reunion_bot
    import entradas_v2
    import jefe_directivas_bot
    m = main
    poner(monkeypatch, mensajes_bot.BANDERA, mensajes)
    t = NS(app=None, dice="")
    rastro, trans = [], []
    claves = claves_de_handle_link(_fuente_main())

    def esp(nombre):
        async def f(update, context, *a, **k):
            if nombre == "link":                    # B1.4: lo primero que hace handle_link (la prueba de 11 lo ata a main.py)
                d = esperas_bot.desvio(context.user_data, update.message.text.strip(), update.message)
                clave = None if d else espera_que_toma(context.user_data, claves)
                rastro.append(("link" if d[0] == "link" else "link [una línea: era para el Jefe]") if d
                              else "link:" + clave if clave else "link")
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
    monkeypatch.setattr(m, "_uso_anotar", lambda *a: None)     # _solo_admin (pasar(entrar=True)) no escribe uso_bot.db
    espias = {"handle_link": esp("link"), "handle_photo_message": esp("foto"), "handle_evento_media": esp("media"),
              "handle_document": esp("doc"), "cmd_set_frases_base": esp("set_frases_base"), "_whisper_from_file": transcribir}

    def preparar(reales=()):
        t.app = armar(m, monkeypatch, **{k: v for k, v in espias.items() if k not in reales})

    def pasar(entrada, estado, user_data=None, entrar=False):
        """`entrar`: antes, el grupo -1 de verdad (main._solo_admin, que llama esperas_bot.al_entrar), en el mismo toque (la
        misma tarea, como en PTB)."""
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

        async def toque():
            if entrar:
                await m._solo_admin(upd, ctx)
            await h.callback(upd, ctx)
        run(toque())
        return (rastro[-1] if rastro else "sin espía: " + quien(h)), enviados, len(trans)

    t.preparar, t.pasar = preparar, pasar
    return t


def test_matriz_de_entradas_por_estados(mesa):
    mesa.preparar()
    hoy = {ent: tuple(mesa.pasar(ent, est)[0] for est in ESTADOS) for ent in ENTRADAS}
    assert hoy == MATRIZ


def test_en_la_matriz_lo_suelto_no_frena_y_solo_el_texto_comun_va_a_la_pregunta():
    """Lo que dejaron B1.1 y B1.4, dicho sobre la matriz: «sueltas» es igual a «nada» (caso 2) y, salvo para una foto,
    «solo_foto» también (caso 8); con el ✏️ Título abierto, solo el texto común va a la pregunta (P3 a)."""
    cols = list(ESTADOS)
    for ent in ENTRADAS:
        fila = dict(zip(cols, MATRIZ[ent]))
        assert fila["sueltas"] == fila["nada"], ent
        assert ENTRADAS[ent].get("photo") or fila["solo_foto"] == fila["nada"], ent
        assert fila["espera"] == ("link:awaiting_brief_title_for" if ent == "texto" else fila["nada"]), ent


# ══ 4: la línea de medición de handle_link ════════════════════════════════════════════════════════════════════════════

def test_la_medicion_mira_las_esperas_en_el_orden_de_handle_link():
    """esperas_bot.TEXTO (lo que miran la medición y en_otro_flujo) es lo que mira handle_link, en su orden.
    OJO: claves_de_handle_link solo ve las sentencias de PRIMER nivel de handle_link (los `if` y las asignaciones de su cuerpo):
    una rama nueva metida dentro de un `try` o de un `if` anidado no la ve, y esta prueba no avisa. Los 51 fijos hacen que se
    note una rama que se agrega o se saca arriba; una clave nueva en cualquier lado la ataja la prueba de la sección 6 (toda
    espera del código, declarada). B1.2 sacó la de 🕐 Reprogramar (awaiting_reschedule_wp_id): eran 53."""
    claves = claves_de_handle_link(_fuente_main())
    assert len(claves) == 51
    assert [k for k, _ in claves] == list(esperas_bot.TEXTO)
    assert {k for k, no_none in claves if no_none} == set(esperas_bot.NO_ES_NONE)


@pytest.mark.parametrize("texto,linea,contesta,camino", [
    ("12:3x", "B1: la espera awaiting_enc_hora tomó un mensaje (texto)",
     ["Formato inválido. DD/MM HH:MM (o HH:MM para hoy):"], False),               # la espera hizo lo de siempre
    ("https://diario.ejemplo.com.ar/a", "B1: un mensaje dirigido (link) pasó de largo la espera awaiting_enc_hora", [], True),
    ("Jefe, mañana", "B1: un mensaje dirigido (jefe) pasó de largo la espera awaiting_enc_hora",
     ["🧑‍💼 Eso era para el Jefe y no lo pudo tomar: no lo usé como la hora de la encuesta, que sigue esperando."], False)])
def test_linea_de_medicion_sin_contenido_ni_ids(main, monkeypatch, caplog, texto, linea, contesta, camino):
    """UNA línea por mensaje, sin el contenido ni ids: la de lo que la pregunta tomó (el texto común) o la de lo dirigido que
    la pasó de largo (B1.4: un link de noticia, que sigue al camino del link, y un «Jefe, …» que llegó hasta handle_link)."""
    caminos = []

    async def link_camino(update, context, text_in):
        caminos.append(text_in)
    monkeypatch.setattr(main, "_link_camino", link_camino)
    msg = _Msg({"text": texto}, [])
    with caplog.at_level(logging.INFO):
        run(main.handle_link(NS(message=msg, effective_message=msg), NS(user_data={"awaiting_enc_hora": True}, chat_data={})))
    lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith("B1:")]
    assert lineas == [linea]
    assert texto not in lineas[0] and str(CHAT) not in lineas[0]
    assert msg.enviados == contesta and caminos == ([texto] if camino else [])


@pytest.mark.parametrize("texto,tipo", [("12:3x", "texto"), ("https://diario.ejemplo.com.ar/a", "link"), ("Jefe, mañana", "jefe")])
def test_la_medicion_dice_que_clase_de_mensaje_tomo_la_espera(main, caplog, texto, tipo):
    """Un modo (/evento) se queda con todo: también con un link y con un «Jefe, …», y la línea lo dice."""
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        main._b1_medir({"evento": {}}, texto)
    lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith("B1:")]
    assert lineas == ["B1: la espera evento tomó un mensaje (%s)" % tipo]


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


@pytest.mark.parametrize("entrada", ["voz", "foto"])
def test_caso1_audio_y_foto_con_espera_abierta_tienen_respuesta(mesa, entrada):
    """«📌» es entradas_v2.ofrecer (acá, un espía): siempre le contesta a Leo con su «¿Lo guardo?» (test_entradas_v2)."""
    mesa.preparar(reales=("handle_evento_media", "handle_photo_message"))
    dueno, enviados, _ = mesa.pasar(entrada, "espera")
    assert enviados or dueno == "📌", "nadie le contestó a Leo"


def test_caso1_foto_al_jefe_con_la_reunion_abierta_tiene_respuesta(mesa):
    """Caso 1 (nuevo, B1.0): con la reunión de agenda abierta, una foto con epígrafe «Jefe, …» no tenía respuesta (el Jefe se
    corre por la reunión, entradas v2 la deja por el «Jefe» y handle_photo_message no tenía nada que hacer). B1.4: la regla
    del 30/11, una línea."""
    mesa.preparar(reales=("handle_photo_message",))
    _, enviados, _ = mesa.pasar("foto_jefe", "reunion")
    assert enviados, "nadie le contestó a Leo"


def test_caso2_claves_sueltas_no_apagan_al_jefe(mesa):
    """Caso 2: tres claves auxiliares sueltas apagaban al Jefe hasta el próximo reinicio (B1.1)."""
    mesa.preparar()
    assert mesa.pasar("jefe", "sueltas")[0] == "jefe"


@pytest.mark.parametrize("espera", ["awaiting_tweet_directiva", "awaiting_brief_title_for", "waiting_for_edit_title",
                                    "awaiting_ajuste"])
def test_caso3_un_link_con_una_pregunta_abierta_es_nota_nueva(mesa, espera):
    """Caso 3: una pregunta olvidada se comía el link que seguía (B1.4, P3 a: es una nota nueva)."""
    mesa.preparar()
    assert mesa.pasar("link", "nada", user_data={espera: 101})[0] == "link"


def test_caso3b_jefe_con_titulo_abierto_va_al_jefe(mesa):
    """Caso 3b: un «Jefe, …» con el ✏️ Título abierto quedaba como título de la nota (B1.4)."""
    mesa.preparar()
    assert mesa.pasar("jefe", "espera")[0] == "jefe"


def test_caso4_gana_la_ultima_pregunta(mesa):
    """Caso 4: ganaba la pregunta más vieja, no la última (B1.3, P1)."""
    mesa.preparar()
    ud = {}
    esperas_bot.poner(ud, "awaiting_ajuste", 7)                     # primero ✏️ Ajustar,
    esperas_bot.poner(ud, "awaiting_brief_title_for", 101)          # después ✏️ Título
    assert mesa.pasar("texto", "nada", user_data=ud, entrar=True)[0] == "link:awaiting_brief_title_for"


def test_caso5_hay_cancelar(main, monkeypatch):
    """Casos 5 y 3e: una espera no se podía cerrar (B1.3, P2: /cancelar la cierra y lo dice)."""
    app = armar(main, monkeypatch)
    h = atiende(app, update_real({"text": "/cancelar"}))
    assert h is not None
    ud, enviados = {}, []
    esperas_bot.poner(ud, "awaiting_enc_hora", True)                # «📅 Programar» de la encuesta, sin contestar
    msg = _Msg({"text": "/cancelar"}, enviados)
    run(h.callback(NS(message=msg, effective_message=msg, effective_user=msg.from_user), NS(user_data=ud, args=[])))
    assert esperas_bot.que_toma(ud) is None, "la espera sigue abierta"
    assert enviados == ["✖️ Listo, cerré lo que te había pedido (la hora de la encuesta)."]


def _query(data):
    """Un toque de botón para handle_button: anota las respuestas (texto, alerta), lo que se editó y si se borró el mensaje."""
    q = NS(data=data, editado=[], respuestas=[], borrado=[], message=NS(chat_id=CHAT, message_id=77))

    async def answer(texto=None, show_alert=False, **k):
        q.respuestas.append((texto, show_alert))

    async def edit_message_text(texto, **k):
        q.editado.append(texto)

    async def borrar():
        q.borrado.append(True)
    q.answer, q.edit_message_text, q.message.delete = answer, edit_message_text, borrar
    return q


def _tocar(handler, data):
    q = _query(data)
    run(handler(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)),
                NS(user_data={}, chat_data={}, bot=NS())))
    return q


def _por_la_app(app, data):
    """El handler que PTB elige para ese callback_data."""
    return atiende(app, Update(1, callback_query=CallbackQuery("1", User(USUARIO, "Operador", False), "1", data=data)))


@pytest.mark.parametrize("valor", ["h_wp_reschedule:1", "h_wp_publish_now:1", "h_wp_to_draft:1"])
def test_caso6_botones_de_programadas_no_borran_el_panel(main, monkeypatch, valor):
    """Caso 6: los tres botones de /programadas caían al final de handle_button y borraban el panel. B1.2 (P5): el bot ya no
    los arma; uno que quedó en un mensaje viejo avisa (P4) y el panel queda."""
    app = armar(main, monkeypatch)
    assert quien(_por_la_app(app, valor)) == "main.handle_button"
    assert _tocar(main.handle_button, valor).editado == []


def test_caso7_boton_sin_dueno_no_pisa_el_mensaje(main):
    """Caso 7: un botón sin dueño reemplazaba el mensaje por «Error: no hay nota pendiente.» (B1.2, P4)."""
    assert _tocar(main.handle_button, "zz_b1_sin_dueno:1").editado == []


def test_caso8_espera_de_foto_no_frena_al_jefe(mesa):
    """Caso 8: una espera de solo foto mandaba el «Jefe, …» a handle_link (B1.1)."""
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


@pytest.mark.parametrize("valor", [
    pytest.param(None, id="sin_B1_MENSAJES", marks=_xf(11, "un mensaje EDITADO vuelve a disparar el comando (T4: ningún "
                                                           "handler toma editados)")),
    pytest.param("1", id="B1_MENSAJES=1")])                             # B1.6: dado vuelta con la bandera
def test_caso11_comando_editado_no_se_ejecuta(main, monkeypatch, valor):
    """Con B1_MENSAJES lo toma la guarda de los editados (mensajes_bot.ignorar_editado), que no hace nada."""
    poner(monkeypatch, mensajes_bot.BANDERA, valor)
    app = armar(main, monkeypatch)
    h = atiende(app, update_real({"text": "/briefing"}, editado=True))
    assert h is None or h.callback is mensajes_bot.ignorar_editado


@pytest.mark.parametrize("valor", [
    pytest.param(None, id="sin_B1_MENSAJES", marks=_xf(12, "un comando que no existe no tiene respuesta (T5)")),
    pytest.param("1", id="B1_MENSAJES=1")])                             # B1.6: dado vuelta con la bandera
def test_caso12_comando_desconocido_tiene_respuesta(main, monkeypatch, valor):
    poner(monkeypatch, mensajes_bot.BANDERA, valor)
    app = armar(main, monkeypatch)
    assert atiende(app, update_real({"text": "/comando_que_no_existe"})) is not None


# ══ 6: B1.1, las esperas declaradas en un solo lugar (esperas_bot.py) ═════════════════════════════════════════════════════

_ESPERA = re.compile(r"^(?:awaiting|waiting)\w*$")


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
    sin_declarar = sorted(k for k in lits if _ESPERA.match(k) and k not in decl)
    assert sin_declarar == [], "declarala en esperas_bot.py (TEXTO, FOTO o AUXILIARES): %s" % sin_declarar
    assert prefijos == {"awaiting_vv_", "awaiting_efem_"}
    assert all(any(k.startswith(p) for k in esperas_bot.TEXTO) for p in prefijos)


def test_lo_declarado_esta_en_el_codigo_y_una_sola_vez():
    lits, _ = literales_del_bot()
    decl = _declaradas()
    assert len(decl) == len(set(decl)) == 62                     # 51 de texto, 2 de foto, 9 auxiliares
    assert sorted(k for k in decl if k not in lits) == []        # una declarada que el bot ya no usa: sacala
    assert set(esperas_bot.NO_ES_NONE) <= set(esperas_bot.TEXTO)
    assert set(esperas_bot.AUXILIARES) <= set(esperas_bot.TEXTO)  # cada auxiliar acompaña a una espera de texto


def _funcion(nombre):
    return next(n for n in ast.walk(ast.parse(_fuente_main())) if isinstance(n, ast.AsyncFunctionDef) and n.name == nombre)


def _literales(nodo):
    return {n.value for n in ast.walk(nodo) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def test_las_de_solo_foto_las_mira_handle_photo_message_y_no_handle_link():
    assert set(esperas_bot.FOTO) <= _literales(_funcion("handle_photo_message"))
    assert not set(esperas_bot.FOTO) & _literales(_handle_link_abierta())
    assert not set(esperas_bot.FOTO) & _literales(_funcion("handle_evento_media"))
    assert not set(esperas_bot.FOTO) & _literales(_funcion("handle_document"))


def test_las_auxiliares_no_son_ramas_de_handle_link():
    """handle_link las lee DENTRO de la rama de su espera (para rehacer el panel), nunca como condición de una rama."""
    ramas = {k for k, _ in claves_de_handle_link(_fuente_main())}
    assert not set(_auxiliares()) & ramas
    assert set(_auxiliares()) <= _literales(_handle_link_abierta())


@pytest.mark.parametrize("ud,clave", [
    ({"awaiting_ajuste": 7, "awaiting_brief_title_for": 101}, "awaiting_ajuste"),
    ({"evento": {}}, "evento"), ({"awaiting_ln_feedback": 0}, "awaiting_ln_feedback"), ({"input_evento": {}}, "input_evento"),
    ({"waiting_for_new_source": False}, None), ({"awaiting_kw_panel_msg_id": 501}, None), ({"awaiting_enc_foto": True}, None),
    ({}, None), (None, None)])
def test_que_toma_es_la_misma_espera_que_handle_link(ud, clave):
    assert esperas_bot.que_toma(ud) == clave == espera_que_toma(ud or {}, claves_de_handle_link(_fuente_main()))


# ── B1.1: en_otro_flujo le pregunta a esperas_bot ──────────────────────────────────────────────────────────────────────────

def test_en_otro_flujo_pregunta_a_esperas_bot():
    import agenda_reunion_bot as AB
    E = esperas_bot
    for k in E.TEXTO:                                           # las de texto y los modos se quedan con un texto; con una foto
        v = 0 if k in E.NO_ES_NONE else True                    # o un audio, solo los modos y las que piden eso (B1.4)
        assert AB.en_otro_flujo({k: v}) is True, k
        assert AB.en_otro_flujo({k: v}, "foto") is (k in E.TOMAN_FOTO), k
        assert AB.en_otro_flujo({k: v}, "audio") is (k in E.TOMAN_AUDIO), k
    for k in E.FOTO:                                            # las de solo foto: solo a una foto
        assert AB.en_otro_flujo({k: True}) is False and AB.en_otro_flujo({k: True}, "foto") is True, k
        assert AB.en_otro_flujo({k: True}, "audio") is False, k
    for k in _auxiliares() + ["awaiting_x", "frase_pending"]:  # los ids sueltos (y lo no declarado, que la sección 6 no deja)
        assert AB.en_otro_flujo({k: 501}) is False and AB.en_otro_flujo({k: 501}, "foto") is False, k
    assert AB.en_otro_flujo({"waiting_for_new_source": False}) is False and AB.en_otro_flujo(None, "foto") is False


FOTO_REENVIADA = {"photo": True, "caption": "mirá https://diario.ejemplo.com.ar/economia/nota-123", "reenviado": True}


def test_la_espera_de_foto_sigue_tomando_las_fotos(mesa, mensajes):
    """Una foto (suelta, para el Jefe o reenviada con un link en el epígrafe) con la portada de una encuesta pedida va a
    handle_photo_message, que es la que la espera. (B1.6: con B1_MENSAJES la toma el despachador.)"""
    mesa.preparar()
    assert quien(atiende(mesa.app, update_real(FOTO_REENVIADA))) == \
        ("mensajes_bot.despachar_foto" if mensajes else "entradas_v2.h_reenviado_con_caption")
    assert [mesa.pasar(e, "solo_foto")[0] for e in ("foto", "foto_jefe", FOTO_REENVIADA)] == ["foto"] * 3


def test_la_voz_con_la_espera_de_foto_va_al_jefe(mesa):
    """Arreglo de B1.1 que no estaba en la lista del punto 4 (es el caso 8 con una nota de voz): antes se perdía en
    handle_evento_media, que no contestaba."""
    mesa.preparar(reales=("handle_evento_media",))
    assert mesa.pasar("voz", "solo_foto")[0] == "jefe"


class _Tg:
    """Lo que handle_button usa de Telegram en esos botones: registra lo que se manda y se edita."""

    def __init__(self):
        self.salida = []

    async def send_message(self, chat_id=None, text=None, **kw):
        self.salida.append(text)
        return NS(message_id=601, chat_id=chat_id)


def _boton_de_verdad(app, data, ctx, tg):
    """El botón por la app (tiene que ser main.handle_button) y su rama de verdad."""
    h = atiende(app, Update(1, callback_query=CallbackQuery("1", User(USUARIO, "Operador", False), "1", data=data)))
    assert quien(h) == "main.handle_button"
    q = NS(data=data, respuestas=[], message=NS(chat_id=CHAT, message_id=77))

    async def answer(texto=None, **k):
        q.respuestas.append(texto)

    async def edit_message_text(texto, **k):
        tg.salida.append(texto)

    async def borrar():
        tg.salida.append("(borró el mensaje)")
    q.answer, q.edit_message_text, q.message.delete = answer, edit_message_text, borrar
    run(h.callback(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    assert not [r for r in q.respuestas if r and "Error" in r], q.respuestas


def test_caso_de_leo_ajustar_etiquetas_volver_y_jefe(mesa, monkeypatch, harness_real):
    """El caso que Leo prueba en seco, con los botones de verdad (main.handle_button sobre el broker de la copia del harness):
    «✏️ Ajustar etiquetas», y sin escribir nada «↩ Volver» del panel. Quedan tres ids sueltos en user_data. Antes de B1.1, el
    «Jefe, hoy nada de Milei» que sigue caía en handle_link («No encontré un link»); ahora lo atiende el Jefe."""
    import notas_harness
    mesa.preparar(reales=("handle_link",))
    monkeypatch.setattr(notas_harness, "_BROKER", harness_real.broker)
    cur = types.ModuleType("agents.curador")                    # el curador de verdad es del harness: acá, la tarjeta
    cur.build_card_keyboard = lambda jid, st, *a, **k: {"inline_keyboard": []}
    ag = types.ModuleType("agents")
    ag.__path__, ag.curador = [], cur
    monkeypatch.setitem(sys.modules, "agents", ag)
    monkeypatch.setitem(sys.modules, "agents.curador", cur)
    jid = harness_real.nota("curado", {"title": "Una nota de prueba", "matched_kw": ["pymes"], "card_msg_id": 77})
    ud, tg = {}, _Tg()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _boton_de_verdad(mesa.app, "h_cur_kw_add:%d" % jid, ctx, tg)
    assert ud.get("awaiting_kw_for") == jid
    _boton_de_verdad(mesa.app, "h_cur_volver:%d" % jid, ctx, tg)
    sueltas = sorted(k for k in ud if k != esperas_bot.REGISTRO)
    assert sueltas == sorted(esperas_bot.AUXILIARES["awaiting_kw_for"])          # sin espera, con los tres ids
    assert tg.salida[-1].startswith("<b>Una nota de prueba</b>")                 # la tarjeta volvió
    dueno, enviados, _ = mesa.pasar("jefe", "nada", user_data=ud)
    assert (dueno, enviados) == ("jefe", [])


# ══ 7: B1.2, los botones: las ramas de handle_button declaradas (ruteo_botones.py) y el botón sin dueño ══════════════════

def _ramas_planas():
    ramas = ramas_handle_button(_fuente_main())
    return ramas, {v for c in ramas for k, v in c if k == "=="}, {v for c in ramas for k, v in c if k == "*"}


def test_ruteo_botones_tiene_las_ramas_de_handle_button():
    ramas, exactos, prefijos = _ramas_planas()
    assert len(ramas) == 60                                     # 63 hasta B1.7, que borró las tres de lo retirado
    assert set(RBT.EXACTOS) == exactos
    assert set(RBT.PREFIJOS) == prefijos and len(RBT.PREFIJOS) == len(prefijos)


def _sin_try(cuerpo):
    for st in cuerpo:
        if isinstance(st, ast.Try):
            yield from _sin_try(st.body)
        else:
            yield st


def test_handle_button_es_solo_ramas_sobre_query_data():
    """Lo que hace exacto al modelo (y a ruteo_botones.tiene_rama): el cuerpo de handle_button es la entrada, `if` sobre
    query.data (==, in, startswith, unidos con or) que terminan en return, y el final. Una rama con otra forma rompe esto."""
    fn = next(n for n in ast.walk(ast.parse(_fuente_main())) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_button")
    otras, sueltas = [], []
    for st in _sin_try(fn.body):
        if not isinstance(st, ast.If):
            sueltas.append(ast.unparse(st))
        while isinstance(st, ast.If):
            if _condiciones(st.test):
                assert not [x for x in ast.walk(st.test) if isinstance(x, (ast.And, ast.Not, ast.NotEq, ast.NotIn))], st.lineno
                assert isinstance(st.body[-1], ast.Return), st.lineno
            else:
                otras.append(ast.unparse(st.test))
            assert not st.orelse or (len(st.orelse) == 1 and isinstance(st.orelse[0], ast.If)), st.lineno   # sin else suelto
            st = st.orelse[0] if st.orelse else None
    assert otras == ["not _rb.tiene_rama(query.data)"]                                         # la entrada de B1.2 (P4)
    assert sueltas == ["query = update.callback_query", "await query.answer()", "await _rb.sin_dueno(query)"]


def test_tiene_rama_es_el_modelo(main, monkeypatch):
    """Para cada callback_data de la tabla (y unos raros): tiene rama ⇔ el modelo no lo manda a P4."""
    ramas, _, _ = _ramas_planas()
    valores = [f.split()[1].replace("{}", "20261207") for f in _secciones()["botones"]]
    valores += ["", "pip_", "pip_close ", "h_cola", "enc_tg:1", "frase_toggle_x", "h_ed_", "h_agtrule_add", "jv_x:1"]
    for v in valores:
        modelo = next((w for c in ramas for k, w in c if _coincide([(k, w)], v)), None)
        assert RBT.tiene_rama(v) is (modelo is not None), v
    assert RBT.tiene_rama(None) is False


SIN_DUENO = ["zz_b1_sin_dueno:1", "h_wp_reschedule:101", "h_wp_publish_now:101", "h_wp_to_draft:101", "h_ed_ok:5",
             "h_bol_enviar:3", "h_agtrule_add:7", "h_agtrule_skip:7", "h_coti301:aplicar", "h_tip_rule:5"]


@pytest.mark.parametrize("data", ["h_coti301:aplicar", "h_coti301:no", "h_tip_rule:5", "h_tip_rule:0:1"])
def test_botones_retirados_caen_en_ese_boton_ya_no_hace_nada(main, data):
    """Los avisos con estos botones se sacaron del harness (16/12/2026): uno viejo que siga en un chat no tiene rama ni lista."""
    assert RBT.tiene_rama(data) is False
    assert not any(p.startswith(("h_coti301:", "h_tip_rule:")) for p in RB.HARNESS)
    q = _tocar(main.handle_button, data)
    assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)])


@pytest.mark.parametrize("data", ["h_cur_like:5", "h_cur_dislike:5", "h_cur_portada:5", "h_cur_cats:5", "h_cur_setcat:5:94", "h_cur_tags:5",
                                  "h_cur_fmt:5:continua", "h_cola_prog:5", "h_cola_prog_set:5:ahora", "h_cola_prog_set:5:fecha",
                                  "h_cola_list", "h_cola_close_list", "h_cur_reject:5", "h_cur_auto_cfg_n:5", "h_cur_auto_cfg_noop"])
def test_botones_muertos_de_la_tarjeta_caen_en_ese_boton_ya_no_hace_nada(main, data):
    """B4.2 (17/12/2026): ninguno de estos lo arma el bot ni el harness (y el uso medido era cero): se borraron sus ramas. Uno
    viejo que siga en un chat del grupo h_cur_ / h_cola_ (cuyo prefijo sigue en la tabla) contesta la alerta, sin dejar el spinner."""
    assert RBT.tiene_rama(data) is False
    q = _tocar(main.handle_button, data)
    assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)])


def test_los_retirados_de_b4_ya_no_tienen_rama_ni_emisor():
    src = _fuente_main() + open(os.path.join(RAIZ_BOT, "esperas_texto.py"), encoding="utf-8").read()
    for nombre in RBT.MUERTOS_B4:
        assert '"%s"' % nombre not in src and '"%s:' % nombre not in src and "f\"%s:" % nombre not in src, nombre
    assert "awaiting_tags_for" not in src and "awaiting_tags_for" not in "".join(esperas_bot.PREGUNTAS)


@pytest.mark.parametrize("data", SIN_DUENO)
def test_el_boton_sin_dueno_avisa_una_vez_y_no_toca_el_mensaje(main, data):
    q = _tocar(main.handle_button, data)
    assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)])


def test_un_boton_con_rama_sigue_igual(main):
    q = _tocar(main.handle_button, "pip_close")                 # su rama: borra el panel y contesta
    assert q.borrado == [True] and q.respuestas[0] == (None, False) and (RBT.ALERTA, True) not in q.respuestas


def test_p5_el_bot_ya_no_arma_los_botones_h_wp():
    assert [p for p in RB.plantillas(RAIZ_BOT) if p.startswith("h_wp_")] == []
    assert "h_wp_" not in _fuente_main()


def test_p5_programadas_muestra_lo_de_la_web_sin_botones(main, monkeypatch):
    """/programadas: la nota del harness con ✏️ y ❌, la programada en la web solo para ver."""
    cfg = types.ModuleType("config")
    cfg.WP_URL, cfg.WP_USER, cfg.WP_PASS = "https://wp.ejemplo.invalid", "usuario", "clave-falsa"
    monkeypatch.setitem(sys.modules, "config", cfg)
    monkeypatch.setattr(main._nh, "listar_filas", lambda *a, **k: [(101, "Una nota del harness", "2026-12-08 10:00", "cola")])
    web = [{"id": 9001, "title": {"rendered": "Una frase programada"}, "date": "2026-12-08T09:00:00"}]
    monkeypatch.setattr(requests, "get", lambda url, **k: NS(ok=True, json=lambda: web))
    enviado = []

    async def reply_text(texto, **k):
        enviado.append((texto, k.get("reply_markup")))
    run(main.cmd_programadas(NS(message=NS(reply_text=reply_text)), NS(user_data={}, args=[])))
    (texto, teclado), = enviado
    assert "Una frase programada" in texto and "Una nota del harness" in texto
    datos = sorted(b["callback_data"] for fila in teclado["inline_keyboard"] for b in fila)
    assert datos == ["h_cola_back:101", "h_cola_cancel_job:101", "h_cola_ver_programadas", "pip_close"]


def test_caso_de_leo_botones_viejos_y_raros(main, monkeypatch):
    """En seco, por la app: 🕐 de un /programadas viejo, un botón viejo h_ed_ y un jcr_ con formato raro (desde la tabla lo
    toma el ^jcr_ de ruteo_botones, que no ve su formato y lo pasa a handle_button): la alerta y el mensaje intacto."""
    app = armar(main, monkeypatch)
    for data, dueno in (("h_wp_reschedule:101", "main.handle_button"), ("h_ed_ok:5", "main.handle_button"),
                        ("jcr_ok:abc", "jefe_criterio_bot.hacer_handler_boton.handle")):
        h = _por_la_app(app, data)
        assert quien(h) == dueno, data
        q = _tocar(h.callback, data)
        assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)]), data


# ══ 8: B1.2 (b), la tabla: los botones se registran juntos, en orden, y handle_button al último ════════════════════════

def test_los_botones_se_registran_en_el_orden_de_la_tabla_y_handle_button_al_ultimo(main, monkeypatch):
    app = armar(main, monkeypatch)
    g0 = app.handlers[0]
    cbs = [h for h in g0 if isinstance(h, CallbackQueryHandler)]
    assert [h.pattern.pattern if h.pattern is not None else None for h in cbs] == [RBT.patron(f) for f in RBT.TABLA] + [None]
    assert g0[-1] is cbs[-1] and quien(cbs[-1]) == "main.handle_button"        # dueno_boton() cuenta con esto
    assert g0[len(g0) - len(cbs):] == cbs                                       # juntos, al final del grupo 0
    assert not [h for g, hs in app.handlers.items() if g != 0 for h in hs if isinstance(h, CallbackQueryHandler)]


def test_ningun_prefijo_de_la_tabla_pisa_a_otro_ni_a_una_rama_de_handle_button():
    """En PTB atiende el primero que coincide: si un prefijo fuera el comienzo de otro (o de una rama de handle_button), el
    orden de la tabla decidiría. Así, no decide."""
    tabla = [(i, x) for i, fila in enumerate(RBT.TABLA) for x in fila]
    assert len({x for _, x in tabla}) == len(tabla)
    assert [(x, y) for i, x in tabla for j, y in tabla if i != j and y.startswith(x)] == []
    ramas = sorted(RBT.EXACTOS) + list(RBT.PREFIJOS)
    assert [(x, r) for _, x in tabla for r in ramas if r.startswith(x) or (r in RBT.PREFIJOS and x.startswith(r))] == []


# Con el prefijo de un dueño estricto y otro formato: antes no lo tomaba su patrón; ahora lo toma el prefijo y lo pasa.
FORMATO_RARO = ["gv2_g:x", "jen_borrar:1", "jcr_ok:abc", "ortit:abc", "fpd_si:", "pfc_ok:1", "h_coti_salto:BLUE:1", "h_rad_si:"]


@pytest.mark.parametrize("valor", FORMATO_RARO)
def test_con_el_prefijo_y_otro_formato_sigue_a_handle_button(main, monkeypatch, valor):
    app = armar(main, monkeypatch)
    h = _por_la_app(app, valor)
    assert h is not app.handlers[0][-1] and h.callback.formato is not None and not h.callback.formato.match(valor)
    assert dueno_boton(app, ramas_handle_button(_fuente_main()), valor) == P4
    q = _tocar(h.callback, valor)                                     # de verdad: el envoltorio y después handle_button
    assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)])


def test_con_formato_reparte_entre_el_dueno_y_el_final():
    llegan = []

    async def dueno(u, c):
        llegan.append(("dueño", u.callback_query.data))

    async def final(u, c):
        llegan.append(("final", u.callback_query.data))
    assert RBT.con_formato(dueno, None, final) is dueno                 # sin formato, el handler tal cual
    h = RBT.con_formato(dueno, r"^x_(a|b):\d+$", final)
    assert h.__name__ == "dueno" and h.__wrapped__ is dueno
    for d in ("x_a:1", "x_c:1", "x_b:", "x_b:22"):
        run(h(NS(callback_query=NS(data=d)), None))
    run(h(NS(callback_query=NS(data=None)), None))
    assert llegan == [("dueño", "x_a:1"), ("final", "x_c:1"), ("final", "x_b:"), ("dueño", "x_b:22"), ("final", None)]


def test_registrar_saltea_la_fila_sin_dueno_y_avisa_lo_que_no_esta_en_la_tabla(caplog):
    agregados = []
    app = NS(add_handler=lambda h, *a, **k: agregados.append((h, a, k)))

    async def f(u, c):
        pass
    with caplog.at_level(logging.WARNING, logger="ruteo_botones"):
        RBT.registrar(app, {"pz_": f, "nm_": (f, r"^nm_\d+$"), "zz_nuevo_": f}, f)
    assert [h.pattern.pattern if h.pattern is not None else None for h, _, _ in agregados] == ["^pz_", "^nm_", None]
    assert agregados[0][0].callback is f and agregados[1][0].callback.formato.pattern == r"^nm_\d+$"
    assert all(a == () and k == {} for _, a, k in agregados)                  # grupo 0, detrás del filtro de admin (grupo -1)
    assert "zz_nuevo_ sin fila en ruteo_botones.TABLA" in caplog.text


# ══ 9: B1.3 (a), toda espera se abre y se cierra por esperas_bot ═══════════════════════════════════════════════════════════

def _escrituras_a_mano():
    """(archivo, línea, código) de cada escritura, pop, del o setdefault de una espera en user_data fuera de esperas_bot.py."""
    decl = set(_declaradas())

    def es_espera(k):
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            return k.value in decl or bool(_ESPERA.match(k.value))
        if isinstance(k, ast.JoinedStr) and k.values and isinstance(k.values[0], ast.Constant):
            return bool(_ESPERA.match(str(k.values[0].value)))
        return isinstance(k, ast.Name)                  # una clave en una variable: no se sabe cuál es (los helpers de antes)

    def es_ud(n):
        return ast.unparse(n).endswith("user_data")
    out = []
    for nombre, arbol in _arboles_del_bot():
        for n in ast.walk(arbol):
            subs = []
            if isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete)):
                subs = n.targets if isinstance(n, (ast.Assign, ast.Delete)) else [n.target]
            hit = any(isinstance(t, ast.Subscript) and es_ud(t.value) and es_espera(t.slice) for t in subs)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("pop", "setdefault") \
                    and es_ud(n.func.value) and n.args and es_espera(n.args[0]):
                hit = True
            if hit:
                out.append((nombre, n.lineno, ast.unparse(n)[:90]))
    return out


def test_ninguna_espera_se_escribe_ni_se_saca_a_mano():
    """B1.3: la última pregunta reemplaza a las anteriores, vence y se cancela: para eso esperas_bot tiene que ver cada vez que
    se abre o se cierra una. Los `pop` de una clave en una variable que quedan son de otras cosas (pubx_, nota manual)."""
    sueltas = [x for x in _escrituras_a_mano() if not (x[0] == "main.py" and "pop(k, None)" in x[2] or "pop(_k, None)" in x[2])]
    assert sueltas == [], "abrila con esperas_bot.poner y cerrala con esperas_bot.sacar: %s" % sueltas


def test_las_tres_familias_usan_una_sola():
    for nombre, familia in (("_efem_espera", "_EFEM_ESPERAS"), ("_nm_espera", "_NM_ESPERAS"), ("_vv_espera", "_VV_ESPERAS")):
        fn = next(n for n in ast.walk(ast.parse(_fuente_main())) if isinstance(n, ast.FunctionDef) and n.name == nombre)
        assert [ast.unparse(st) for st in fn.body if not isinstance(st, ast.Expr) or not isinstance(st.value, ast.Constant)] \
            == ["_esp.una_sola(context.user_data, %s, flag)" % familia], nombre


@pytest.mark.parametrize("ud,args", [({}, ("awaiting_enc_hora", True)), ({"awaiting_kw_for": 1}, ("awaiting_kw_for", 2)),
                                     ({}, ("evento", {})), ({}, ("awaiting_ln_feedback", 0))])
def test_poner_deja_el_valor_en_user_data(ud, args):
    """Lo que ve el handler que la lee: la clave con su valor (lo demás es el registro, que es de esperas_bot)."""
    a, b = dict(ud), dict(ud)
    esperas_bot.poner(a, *args)
    b[args[0]] = args[1]
    assert a.pop(esperas_bot.REGISTRO)["entradas"] and a == b


@pytest.mark.parametrize("ud,args", [({"awaiting_enc_hora": True}, ("awaiting_enc_hora",)), ({}, ("awaiting_enc_hora", None)),
                                     ({"x": 1}, ("awaiting_ajuste", 7)), ({"awaiting_ajuste": 0}, ("awaiting_ajuste", None))])
def test_sacar_es_pop(ud, args):
    a, b = dict(ud), dict(ud)
    assert esperas_bot.sacar(a, *args) == b.pop(*args) and a == b


def test_sacar_sin_defecto_y_sin_la_clave_es_keyerror_como_pop():
    with pytest.raises(KeyError):
        esperas_bot.sacar({}, "awaiting_manual_harness_title")


def test_una_sola_cierra_la_familia_y_abre_una():
    """Lo que hacían _efem_espera, _nm_espera y _vv_espera: cerrar todas las de la familia y abrir una (o ninguna). La que se
    abre es una pregunta nueva: la que estaba abierta fuera de la familia (el ajuste) se duerme (P1)."""
    fam = ("awaiting_efem_nombre", "awaiting_efem_fecha", "awaiting_efem_angulo", "awaiting_efem_segmento")
    for clave in (None, "", "awaiting_efem_fecha"):
        ud = {"awaiting_efem_nombre": True, "awaiting_efem_segmento": True, "efem": {"x": 1}, "awaiting_ajuste": 7}
        esperas_bot.una_sola(ud, fam, clave)
        ud.pop(esperas_bot.REGISTRO, None)
        assert ud == ({"efem": {"x": 1}, clave: True} if clave else {"efem": {"x": 1}, "awaiting_ajuste": 7}), clave


# ══ 10: B1.3 (b), una pregunta a la vez ════════════════════════════════════════════════════════════════════════════════════

_INSTALAR_ANCLAS = esperas_bot.instalar_anclas


@pytest.fixture
def reloj(monkeypatch):
    """El reloj de las esperas, a mano (sin sleep): reloj.pasar(minutos)."""
    t = NS(ahora=1_800_000_000.0)
    monkeypatch.setattr(esperas_bot, "ahora", lambda: t.ahora)

    def pasar(minutos):
        t.ahora += minutos * 60
    t.pasar = pasar
    return t


def _matriz(mesa, **kw):
    return {ent: tuple(mesa.pasar(ent, est, **kw)[0] for est in ESTADOS) for ent in ENTRADAS}


def _un_toque(ud, hacer=None, boton=None, e=None):
    """Un toque de Leo (un botón del mensaje `boton`, o el mensaje `e`): esperas_bot.al_entrar y después `hacer()` (lo que haría
    el handler), en la misma tarea, como en PTB. Devuelve lo que el bot le contestó al entrar."""
    enviados = []
    if boton is not None:
        upd = NS(callback_query=NS(message=NS(message_id=boton)), message=None)
    else:
        upd = NS(callback_query=None, message=_Msg(e or {"text": "hola"}, enviados))

    async def toque():
        await esperas_bot.al_entrar(upd, NS(user_data=ud))
        r = hacer() if hacer else None
        if asyncio.iscoroutine(r):
            await r
    run(toque())
    return enviados


class _TgIds(_Tg):
    """Como _Tg, con un id distinto por cada mensaje que manda (600, 601, …)."""

    def __init__(self):
        super().__init__()
        self.n = 599

    async def send_message(self, chat_id=None, text=None, **kw):
        self.salida.append(text)
        self.n += 1
        return NS(message_id=self.n, chat_id=chat_id)


def _bot_con_anclas():
    """Un _TgIds con los envíos envueltos por esperas_bot.instalar_anclas (en una subclase: _Tg queda como estaba)."""
    class Bot(_TgIds):
        pass
    assert _INSTALAR_ANCLAS(Bot)                      # la de verdad (armar la reemplaza en esperas_bot para main())
    return Bot()


def _tocar_de_verdad(m, app, data, ctx, mensaje=77):
    """Un toque de botón como en PTB: el grupo -1 de verdad (_solo_admin → al_entrar) y el handler que la app elige para ese
    callback_data, en el mismo toque. `mensaje`: el id del mensaje del botón; contestarlo es mandar por ctx.bot."""
    h = atiende(app, Update(1, callback_query=CallbackQuery("1", User(USUARIO, "Operador", False), "1", data=data)))
    respuestas = []

    async def answer(texto=None, **k):
        respuestas.append(texto)

    async def edit_message_text(texto, **k):
        ctx.bot.salida.append(texto)
        return NS(message_id=mensaje)

    async def reply_text(texto, **k):
        return await ctx.bot.send_message(chat_id=CHAT, text=texto)
    q = NS(data=data, answer=answer, edit_message_text=edit_message_text,
           message=NS(chat_id=CHAT, message_id=mensaje, reply_text=reply_text))
    upd = NS(callback_query=q, message=None, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT))

    async def toque():
        await m._solo_admin(upd, ctx)
        await h.callback(upd, ctx)
    run(toque())
    assert not [r for r in respuestas if r and "Error" in r], respuestas


def _harness_de_mentira(monkeypatch, m):
    """Lo que la rama h_cur_ importa del harness (curador y broker; la del título no los usa) y lo que la espera del título le
    pide (fijar el título con la guarda de frenado): de mentira. Devuelve la lista de las notas a las que se les fijó título."""
    import notas_harness
    cur = types.ModuleType("agents.curador")
    ag = types.ModuleType("agents")
    ag.__path__, ag.curador = [], cur
    monkeypatch.setitem(sys.modules, "agents", ag)
    monkeypatch.setitem(sys.modules, "agents.curador", cur)
    monkeypatch.setitem(sys.modules, "broker", types.ModuleType("broker"))
    monkeypatch.setattr(notas_harness, "en_path", lambda agents=False: None)
    fijados = []

    def cambiar(job_id, **k):
        fijados.append(job_id)
        return {"ok": True}

    async def no_se_movio(*a, **k):
        return False

    async def nada(*a, **k):
        return None
    monkeypatch.setattr(notas_harness, "cambiar", cambiar)
    monkeypatch.setattr(notas_harness, "no_se_movio", no_se_movio)
    monkeypatch.setattr(m, "_titulo_orto_revisar", nada)
    return fijados


AVISO = "⏱ Lo que te pedí (%s) venció: tu mensaje sigue por el camino normal."


# ── el arranque ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_main_envuelve_los_envios_al_arrancar(main, monkeypatch):
    llamadas = []
    app = armar(main, monkeypatch, instalar_anclas=lambda clase=None: llamadas.append(clase))
    assert llamadas == [None]
    assert app.persistence is None          # user_data vive en memoria: un reinicio cierra todas las preguntas (como siempre)


def test_si_envolver_los_envios_falla_el_bot_arranca_igual(main, monkeypatch, caplog):
    """Si instalar_anclas lanza al arrancar, main() sigue (sin anclas: un reply a una pregunta vieja no la despierta) y queda
    un warning sin datos de nadie. El registro de handlers es el de siempre."""
    def rompe(clase=None):
        raise RuntimeError("PTB cambió")
    with caplog.at_level(logging.WARNING, logger=main.logger.name):
        app = armar(main, monkeypatch, instalar_anclas=rompe)
    assert ["esperas: sin anclas de reply (RuntimeError)"] == [r.getMessage() for r in caplog.records
                                                                if r.getMessage().startswith("esperas:")]
    assert ["%d %s" % (g, firma(h)) for g in sorted(app.handlers) for h in app.handlers[g]] == _secciones()["registro"]


def test_si_al_entrar_falla_el_mensaje_sigue(main, monkeypatch):
    async def rompe(*a, **k):
        raise RuntimeError("registro roto")
    monkeypatch.setattr(main, "_uso_anotar", lambda *a: None)
    monkeypatch.setattr(esperas_bot, "al_entrar", rompe)
    msg = _Msg({"text": "hola"}, [])
    assert run(main._solo_admin(NS(message=msg, effective_user=msg.from_user, callback_query=None), NS(user_data={}))) is None


# ── la declaración ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_cada_pregunta_tiene_nombre_y_lo_declarado_cierra():
    E = esperas_bot
    assert set(E.NOMBRES) == set(E.PREGUNTAS) and len(E.PREGUNTAS) == 51
    assert set(E.MODOS) <= set(E.NO_ES_NONE) and not set(E.MODOS) & set(E.PREGUNTAS)
    assert set(E._CON_NUMERO) <= set(E.PREGUNTAS) and set(E.COMPANERAS) <= set(E.PREGUNTAS)
    assert {k for v in E.COMPANERAS.values() for k in v} <= _literales(ast.parse(_fuente_main()))
    assert E.PLAZO_S == 30 * 60


@pytest.mark.parametrize("clave,valor,texto", [
    ("awaiting_brief_title_for", 101, "el título de la nota #101"), ("awaiting_ajuste", {"flow": "edit", "id": 7, "idx": 0},
                                                                     "el ajuste de la propuesta #7"),
    ("awaiting_ln_feedback", 0, "tu comentario de la living note"), ("awaiting_finde_corr", "2026-12-12",
                                                                     "la corrección del resumen del finde"),
    ("awaiting_enc_hora", True, "la hora de la encuesta")])
def test_describir(clave, valor, texto):
    assert esperas_bot.describir(clave, valor) == texto


def test_handle_photo_message_mira_despues_de_los_modos_lo_que_dice_esperas_bot():
    """T3 con fotos: los modos de handle_photo_message preguntan cede(…, "foto"), y lo que mira después de ellos es
    TOMAN_FOTO_DESPUES_DE_LOS_MODOS, en su orden."""
    fn = _funcion("handle_photo_message")
    gets = sorted((n.lineno, n.col_offset, n.args[0].value) for n in ast.walk(fn)
                  if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "get" and n.args
                  and getattr(n.func.value, "attr", None) == "user_data" and isinstance(n.args[0], ast.Constant))
    orden = []
    for _l, _c, k in gets:
        if k in esperas_bot.PREGUNTAS + esperas_bot.MODOS and k not in orden:
            orden.append(k)
    assert orden[orden.index("evento") + 1:] == list(esperas_bot.TOMAN_FOTO_DESPUES_DE_LOS_MODOS)
    cedes = sorted(ast.unparse(n) for n in ast.walk(fn) if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "cede")
    assert cedes == ["_esp.cede(context.user_data, 'evento', 'foto')", "_esp.cede(context.user_data, 'input_evento', 'foto')"]


# ── los dos casos de Leo, en seco ─────────────────────────────────────────────────────────────────────────────────────────

def test_caso_de_leo_ajustar_sin_contestar_y_despues_titulo(mesa, main, monkeypatch, reloj):
    """«✏️ Ajustar sin contestar → ✏️ Título → escribe el título: va a esa tarjeta.» Con los botones de verdad (handle_button)
    y la espera del título de verdad (handle_link): el título queda fijado en la nota #202 y el ajuste queda dormido."""
    fijados = _harness_de_mentira(monkeypatch, main)
    mesa.preparar(reales=("handle_link",))
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_edit_ajustar:7:0", ctx, mensaje=77)
    assert ud["awaiting_ajuste"] == {"flow": "edit", "id": 7, "idx": 0}
    reloj.pasar(3)
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)
    assert ud["awaiting_brief_title_for"] == 202 and "awaiting_ajuste" not in ud          # P1: el ajuste se durmió
    reloj.pasar(2)
    _, enviados, _ = mesa.pasar({"text": "Un título para la nota"}, "nada", user_data=ud, entrar=True)
    assert fijados == [202]
    assert enviados == ["✏️ Título fijado y <b>bloqueado</b> — nota #202:\n<b>Un título para la nota</b>\n"
                        "El redactor lo usa tal cual."]
    assert esperas_bot.que_toma(ud) is None


@pytest.mark.parametrize("minutos,aviso,sigue", [pytest.param(29, [], True, id="29min"),
                                                 pytest.param(31, [AVISO % "la hora de la encuesta"], False, id="31min")])
def test_caso_de_leo_programar_la_encuesta_y_un_link_despues(mesa, main, monkeypatch, reloj, minutos, aviso, sigue):
    """«📅 Programar» de la encuesta (el botón de verdad) y, `minutos` después, Leo pega un link: es nota nueva (handle_link sin
    espera: «link»). A los 31 minutos la pregunta venció y el bot avisa en una línea. A los 29 sigue abierta y no hay aviso (el
    link pasó de largo, B1.4): lo que Leo escriba después todavía es la hora."""
    mesa.preparar()
    ud, tg = {"enc": {"pregunta": "¿Sube el dólar?", "opciones": ["Sí", "No"]}}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "enc_sched", ctx, mensaje=77)
    assert ud["awaiting_enc_hora"] is True and tg.salida[-1].startswith("📅 Escribí cuándo publicarla")
    reloj.pasar(minutos)
    assert mesa.pasar("link", "nada", user_data=ud, entrar=True)[:2] == ("link", aviso)
    assert esperas_bot.abierta(ud, "awaiting_enc_hora") is sigue
    assert mesa.pasar("texto", "nada", user_data=ud, entrar=True)[0] == ("link:awaiting_enc_hora" if sigue else "📌")


# ── P1, P2 y /cancelar ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_p2_vence_a_los_30_minutos_de_preguntada_con_su_equipaje(monkeypatch, reloj):
    ud = {}
    _un_toque(ud, lambda: [esperas_bot.poner(ud, "awaiting_kw_for", 5), esperas_bot.poner(ud, "awaiting_kw_panel_msg_id", 70),
                           esperas_bot.poner(ud, "awaiting_kw_panel_chat_id", CHAT)], boton=70)
    reloj.pasar(29)
    assert _un_toque(ud) == [] and ud["awaiting_kw_for"] == 5
    reloj.pasar(1)
    assert _un_toque(ud) == [AVISO % "las etiquetas de la nota #5"]
    assert ud == {}                                                     # con sus ids (T1) y sin el registro


def test_p2_toda_clave_de_plazos_es_una_pregunta_declarada():
    assert esperas_bot.PLAZOS and set(esperas_bot.PLAZOS) <= set(esperas_bot.PREGUNTAS)


@pytest.mark.parametrize("clave,valor,larga", [("awaiting_evt_insumos", True, True), ("awaiting_nota_manual", True, True),
                                               ("awaiting_ajuste", 7, True), ("awaiting_brief_title_for", 101, False)])
def test_p2_las_de_texto_largo_vencen_a_las_2_horas_y_las_demas_a_los_30_minutos(monkeypatch, reloj, clave, valor, larga):
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, clave, valor), boton=70)
    aviso = [AVISO % esperas_bot.describir(clave, valor)]
    reloj.pasar(31)
    assert _un_toque(ud) == ([] if larga else aviso) and (clave in ud) is larga
    if larga:
        reloj.pasar(119 - 31)
        assert _un_toque(ud) == [] and ud[clave] == valor
        reloj.pasar(2)                                                  # 2 horas y 1 minuto
        assert _un_toque(ud) == aviso and clave not in ud


def test_p2_una_larga_dormida_tambien_dura_2_horas(monkeypatch, reloj):
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_ajuste", 7), boton=77)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 101), boton=88)    # el ajuste se duerme
    reloj.pasar(31)                                    # vence el título; el reply despierta al ajuste, que sigue vivo
    assert _un_toque(ud, e={"text": "x", "responde_a": 77}) == [AVISO % "el título de la nota #101"] and ud["awaiting_ajuste"] == 7


def test_p2_las_dormidas_vencen_sin_aviso_y_preguntar_de_nuevo_reinicia_el_plazo(monkeypatch, reloj):
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_cola_prog_for", 7), boton=77)
    reloj.pasar(10)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 101), boton=88)
    reloj.pasar(21)                                                     # la fecha tiene 31 minutos y estaba dormida
    assert _un_toque(ud) == [] and [e["clave"] for e in ud[esperas_bot.REGISTRO]["entradas"]] == ["awaiting_brief_title_for"]
    _un_toque(ud, lambda: [esperas_bot.sacar(ud, "awaiting_brief_title_for"),          # «Eso es un link…»: vuelve a preguntar
                           esperas_bot.poner(ud, "awaiting_brief_title_for", 101)])
    reloj.pasar(25)
    assert _un_toque(ud) == [] and ud["awaiting_brief_title_for"] == 101


def test_p2_una_espera_que_el_registro_no_conoce_cuenta_desde_el_primer_mensaje(reloj):
    """Una espera abierta sin anotar (poner() no pudo, o puesta a mano) cuenta desde el primer mensaje que la ve."""
    ud = {"awaiting_enc_hora": True}
    assert _un_toque(ud) == [] and ud["awaiting_enc_hora"] is True
    reloj.pasar(30)
    assert _un_toque(ud) == [AVISO % "la hora de la encuesta"] and ud == {}


def test_p1_la_ultima_pregunta_gana_y_la_misma_otra_vez_no_se_duplica(monkeypatch, reloj):
    ud = {"enc": {"x": 1}}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_ajuste", 7), boton=77)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 101), boton=88)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 101), boton=88)    # el mismo botón dos veces
    assert esperas_bot.que_toma(ud) == "awaiting_brief_title_for" and "awaiting_ajuste" not in ud and ud["enc"] == {"x": 1}
    assert [(e["clave"], e["dormida"] is None) for e in ud[esperas_bot.REGISTRO]["entradas"]] == [
        ("awaiting_ajuste", False), ("awaiting_brief_title_for", True)]
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 102), boton=99)    # otra tarjeta: duerme la 101
    assert ud["awaiting_brief_title_for"] == 102
    _un_toque(ud, e={"text": "Título", "responde_a": 88})
    assert ud["awaiting_brief_title_for"] == 101                       # el reply a la tarjeta 101 la despierta


def test_p1_las_companeras_se_duermen_con_su_pregunta(monkeypatch, reloj):
    ud = {}

    def tweet():
        ud["tweet_nota"] = {"url": "https://x.example/1"}
        esperas_bot.poner(ud, "awaiting_tweet_directiva", True)
    _un_toque(ud, tweet, e={"text": "https://x.example/1"})
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_enc_hora", True), boton=77)
    assert "tweet_nota" not in ud and "awaiting_tweet_directiva" not in ud
    reloj.pasar(31)
    assert _un_toque(ud) == [AVISO % "la hora de la encuesta"] and ud == {}


def test_cancelar_cierra_las_preguntas_y_no_los_modos(monkeypatch, reloj):
    ud = {}
    enviados = []

    def cancelar():
        return esperas_bot.cmd_cancelar(NS(message=_Msg({"text": "/cancelar"}, enviados)), NS(user_data=ud))
    _un_toque(ud, cancelar, e={"text": "/cancelar"})
    assert enviados == ["No tenía ninguna pregunta abierta."]
    _un_toque(ud, lambda: esperas_bot.poner(ud, "evento", {"nombre": "Una cobertura"}), e={"text": "/evento"})
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_ajuste", 7), boton=77)
    _un_toque(ud, lambda: [esperas_bot.poner(ud, "awaiting_kw_for", 5), esperas_bot.poner(ud, "awaiting_kw_panel_msg_id", 70)],
              boton=70)
    _un_toque(ud, cancelar, e={"text": "/cancelar"})
    assert enviados[-1] == ("✖️ Listo, cerré lo que te había pedido (las etiquetas de la nota #5). /evento sigue abierto: se "
                            "cierra con su botón.")
    assert ud == {"evento": {"nombre": "Una cobertura"}, esperas_bot.REGISTRO: ud[esperas_bot.REGISTRO]}
    assert [e["clave"] for e in ud[esperas_bot.REGISTRO]["entradas"]] == ["evento"]       # el ajuste dormido también se fue
    assert "/cancelar" in __import__("comandos_menu").texto_ayuda()


# ── T1, T2 y T3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_t1_los_ids_sueltos_se_borran_al_entrar_y_contesta_el_jefe(mesa, monkeypatch):
    mesa.preparar()
    ud = dict(ESTADOS["sueltas"])
    assert mesa.pasar("jefe", "nada", user_data=ud, entrar=True)[0] == "jefe" and ud == {}


def test_t1_t2_los_ids_duermen_y_despiertan_con_su_pregunta_y_un_boton_suyo_la_alcanza(monkeypatch, reloj):
    ud = {}

    def etiquetas():                                                 # h_cur_kw_add: la espera, sus ids y el aviso (600)
        esperas_bot.poner(ud, "awaiting_kw_for", 5)
        esperas_bot.poner(ud, "awaiting_kw_panel_msg_id", 70)
        esperas_bot.poner(ud, "awaiting_kw_panel_chat_id", CHAT)
        esperas_bot.anotar_enviado(NS(message_id=600))
        esperas_bot.poner(ud, "awaiting_kw_prompt_msg_id", 600)
    _un_toque(ud, etiquetas, boton=70)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 202), boton=88)
    assert sorted(ud) == [esperas_bot.REGISTRO, "awaiting_brief_title_for"]          # los tres ids duermen con su pregunta
    _un_toque(ud, e={"text": "pymes, arca", "responde_a": 600})                       # T2: reply al aviso de las etiquetas
    assert (ud["awaiting_kw_for"], ud["awaiting_kw_panel_msg_id"], ud["awaiting_kw_prompt_msg_id"]) == (5, 70, 600)
    assert "awaiting_brief_title_for" not in ud
    _un_toque(ud, e={"text": "Un título", "responde_a": 88})                          # y de vuelta al título
    assert ud["awaiting_brief_title_for"] == 202 and "awaiting_kw_for" not in ud
    sacados = []                                                                       # «↩ Volver» del aviso dormido (600)
    _un_toque(ud, lambda: sacados.extend(esperas_bot.sacar(ud, k, None) for k in (
        "awaiting_kw_panel_msg_id", "awaiting_kw_panel_chat_id", "awaiting_kw_for", "awaiting_kw_prompt_msg_id")), boton=600)
    assert sacados == [70, CHAT, 5, 600] and ud["awaiting_brief_title_for"] == 202
    _un_toque(ud, e={"text": "otra cosa", "responde_a": 600})
    assert "awaiting_kw_for" not in ud                                                 # cerrada: el reply ya no la despierta
    leidos = []                                                                        # un mensaje nunca saca una dormida
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_ajuste", 7), boton=77)
    _un_toque(ud, lambda: leidos.append(esperas_bot.sacar(ud, "awaiting_brief_title_for", None)), e={"text": "hola"})
    assert leidos == [None]


def test_t2_lo_que_el_handler_duerme_y_despues_cierra_se_cierra(monkeypatch, reloj):
    """cmd_evento abre el modo y después saca la instrucción (que el modo acaba de dormir): queda cerrada, sin reply posible."""
    ud = {}

    def instr():
        esperas_bot.poner(ud, "awaiting_evento_instr", True)
        esperas_bot.anotar_enviado(NS(message_id=610))
    _un_toque(ud, instr, boton=77)
    _un_toque(ud, lambda: [esperas_bot.poner(ud, "evento", {}), esperas_bot.sacar(ud, "awaiting_evento_instr", None)],
              e={"text": "/evento"})
    _un_toque(ud, e={"text": "otra", "responde_a": 610})
    assert "awaiting_evento_instr" not in ud and [e["clave"] for e in ud[esperas_bot.REGISTRO]["entradas"]] == ["evento"]


def test_t2_un_reply_a_una_pregunta_vencida_va_por_el_camino_normal(mesa, main, monkeypatch, reloj):
    _harness_de_mentira(monkeypatch, main)
    mesa.preparar()
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_edit_ajustar:7:0", ctx, mensaje=77)        # el bot pregunta con el 600
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)           # y con el 601
    assert tg.salida[0].startswith("✏️ Escribí tu ajuste") and tg.salida[1].startswith("✏️ <b>Título — nota #202")
    assert mesa.pasar({"text": "más corto", "responde_a": 600}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_ajuste"
    assert "awaiting_brief_title_for" not in ud
    assert mesa.pasar({"text": "Otro", "responde_a": 601}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_brief_title_for"
    assert mesa.pasar({"text": "más corto", "responde_a": 77}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_ajuste"
    assert mesa.pasar({"text": "sin reply"}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_ajuste"
    assert mesa.pasar({"text": "a otro", "responde_a": 999}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_ajuste"
    reloj.pasar(121)                                                    # el ajuste vence a las 2 horas (PLAZOS)
    normal = mesa.pasar({"text": "Tarde", "responde_a": 601}, "nada", user_data={})[0]    # el mismo reply, sin ninguna espera
    assert mesa.pasar({"text": "Tarde", "responde_a": 601}, "nada", user_data=ud, entrar=True)[:2] == (
        normal, [AVISO % "el ajuste de la propuesta #7"])
    assert esperas_bot.que_toma(ud) is None and esperas_bot.REGISTRO not in ud


def test_t3_una_pregunta_pedida_despues_le_gana_al_modo(mesa, main, monkeypatch, reloj):
    """Con /evento abierto, ✏️ Título de una tarjeta: el texto va al título (y el siguiente, al /evento otra vez)."""
    fijados = _harness_de_mentira(monkeypatch, main)
    textos = []

    async def al_evento(update, context, texto):
        textos.append(texto)
    monkeypatch.setattr(main, "_evento_add_text", al_evento)
    mesa.preparar(reales=("handle_link",))
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "evento", {"nombre": "Una cobertura"}), e={"text": "/evento"})
    reloj.pasar(45)                                                     # un modo no vence
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 202), boton=88)
    vio = []
    for texto in ("Un título", "lo que dijo el orador"):
        antes = (len(textos), len(fijados))
        mesa.pasar({"text": texto}, "nada", user_data=ud, entrar=True)
        vio.append("evento" if len(textos) > antes[0] else fijados[-1] if len(fijados) > antes[1] else None)
    assert vio == [202, "evento"]
    assert esperas_bot.abierta(ud, "evento")


def test_t3_la_tanda_nueva_no_le_gana_a_la_pregunta_y_la_foto_cede_solo_a_una_de_foto(monkeypatch, reloj):
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "input_evento", {"textos": [], "audios": [], "fotos": []}), e={"text": "/x"})
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 202), boton=88)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "input_evento", {"textos": [], "audios": [], "fotos": []}), boton=90)  # 🔄
    assert esperas_bot.cede(ud, "input_evento") and esperas_bot.que_toma(ud) == "awaiting_brief_title_for"
    assert not esperas_bot.cede(ud, "input_evento", "foto")             # una foto sigue yendo a la tanda
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_wm_foto_for", 202), boton=88)
    assert esperas_bot.cede(ud, "input_evento", "foto")
    reloj.pasar(31)
    _un_toque(ud)
    assert not esperas_bot.cede(ud, "input_evento") and esperas_bot.que_toma(ud) == "input_evento"


# ── los envíos del bot: las anclas (T2) ───────────────────────────────────────────────────────────────────────────────────

def test_instalar_anclas_no_cambia_lo_que_devuelve_ni_lo_que_lanza(monkeypatch, reloj):

    class Bot:
        async def send_message(self, chat_id=None, text=None, **k):
            return NS(message_id=610, text=text)

        async def edit_message_text(self, *a, **k):
            return True                                                 # un mensaje inline: True, sin id

        async def send_photo(self, *a, **k):
            raise RuntimeError("sin red")
    assert esperas_bot.instalar_anclas(Bot) is True and esperas_bot.instalar_anclas(Bot) is False
    b, ud = Bot(), {}

    async def handler():
        esperas_bot.poner(ud, "awaiting_enc_hora", True)
        r = await b.send_message(chat_id=CHAT, text="📅")
        assert (r.message_id, r.text) == (610, "📅")
        assert await b.edit_message_text("x") is True
        with pytest.raises(RuntimeError):
            await b.send_photo(chat_id=CHAT, photo=b"")
    _un_toque(ud, handler, boton=77)
    assert ud[esperas_bot.REGISTRO]["entradas"][0]["anclas"] == [77, 610]


def test_las_anclas_con_el_extbot_de_verdad(monkeypatch, reloj):
    """El ExtBot de PTB (en una subclase: la clase de verdad no se toca) con una conexión de mentira: lo que manda por
    Message.reply_text y por send_message queda como ancla de la pregunta que se abre en ese toque."""
    import json
    from telegram.ext import ExtBot
    from telegram.request import BaseRequest
    ids = iter(range(700, 800))

    class Conexion(BaseRequest):
        async def initialize(self):
            pass

        async def shutdown(self):
            pass

        async def do_request(self, url, method, request_data=None, **k):
            metodo = url.rsplit("/", 1)[-1]
            if metodo == "getMe":
                r = {"id": 2000002, "is_bot": True, "first_name": "bot", "username": "bot_de_prueba"}
            else:
                r = {"message_id": next(ids), "date": 0, "chat": {"id": CHAT, "type": "private"}, "text": "x"}
            return 200, json.dumps({"ok": True, "result": r}).encode()

    class Bot(ExtBot):
        pass
    assert all(callable(getattr(ExtBot, n, None)) for n in esperas_bot._ENVIOS)
    esperas_bot.instalar_anclas(Bot)
    bot = Bot("1:prueba", request=Conexion(), get_updates_request=Conexion())
    ud = {}

    async def handler():
        await bot.initialize()
        msg = Message(77, datetime.datetime.now(datetime.timezone.utc), Chat(CHAT, "private"))
        msg.set_bot(bot)
        esperas_bot.poner(ud, "awaiting_ajuste", 7)
        await msg.reply_text("✏️ Escribí tu ajuste")
        await bot.send_message(chat_id=CHAT, text="otra")
        await bot.shutdown()
    _un_toque(ud, handler, boton=77)
    assert ud[esperas_bot.REGISTRO]["entradas"][0]["anclas"] == [77, 700, 701]
    assert not getattr(ExtBot.send_message, "_b1_anclas", False)


# ══ 11: B1.4, lo dirigido gana ═════════════════════════════════════════════════════════════════════════════════════════════

import jefe_directivas_bot  # noqa: E402

_PROCESAR_Y_RESPONDER = jefe_directivas_bot._procesar_y_responder     # el de verdad (la mesa lo cambia por un espía)
URL = ENTRADAS["link"]["text"]
TWEET = "https://x.com/alguien/status/1234567890"
LARGO = ("Mi mirada: el evento mostró que las pymes exportadoras esperan señales del Central. Fuentes: " + URL
         + " y https://otro.ejemplo.com.ar/b")
JEFE = "Jefe, hoy nada de fútbol"
def _camino_del_link_de_mentira(monkeypatch, m, titulo="Una nota de economía"):
    """Lo que el camino del link (main._link_camino) y la espera del ángulo del tweet le piden al harness y a la red, de
    mentira. Devuelve (las notas que se cargaron: ("link", url) o ("tweet", ángulo); las notas a las que se les fijó título)."""
    fijados = _harness_de_mentira(monkeypatch, m)
    notas = []

    def enqueue(etapa, source_url=None, **k):
        notas.append(("link", source_url))
        return 900 + len(notas)

    def enqueue_tweet(tw, directiva, img_desc, media_id):
        notas.append(("tweet", directiva))
        return 950 + len(notas)

    async def resolver(update, job_id):
        return True
    ingesta = types.ModuleType("agents.ingesta")
    ingesta.score_article = lambda *a, **k: 0
    monkeypatch.setitem(sys.modules, "agents.ingesta", ingesta)
    monkeypatch.setattr(sys.modules["agents"], "ingesta", ingesta, raising=False)
    monkeypatch.setattr(sys.modules["broker"], "enqueue", enqueue, raising=False)
    monkeypatch.setattr(sys.modules["agents.curador"], "run_briefing_single", lambda jid: None, raising=False)
    monkeypatch.setattr(m, "requests", NS(get=lambda *a, **k: NS(status_code=404, json=lambda: [])))   # sin duplicado en WP
    monkeypatch.setattr(m, "scrape", lambda url: {"title": titulo, "excerpt": "", "text": "Texto de la nota. " * 40})
    monkeypatch.setattr(m, "_dup_manual_hl", lambda t: None)
    monkeypatch.setattr(m, "_link_leo_resolver", resolver)
    monkeypatch.setattr(m, "scrape_tweet", lambda url: {"author_name": "Alguien", "handle": "alguien", "text": "Un tweet",
                                                        "media_urls": []})
    monkeypatch.setattr(m, "_enqueue_tweet_nota", enqueue_tweet)
    return notas, fijados


# ── la matriz ────────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("espera", ["awaiting_cola_kw_for", "waiting_for_edit_title"])
def test_b14_revision_1_la_pregunta_que_abre_la_nota_nueva_le_gana_a_la_vieja(reloj, espera):
    """El caso de la revisión 1 (por el que «lo dirigido gana» necesita «una pregunta a la vez»): las etiquetas de la nota 101
    (o el título de una nota publicada) abiertas y llega un link de noticia del que no se puede sacar el título. Es una nota
    nueva que abre su pregunta («Escribí el título…») y esa gana (P1): el texto siguiente es su título, no el de la vieja."""
    ud = {}
    esperas_bot.poner(ud, espera, 101)
    d = esperas_bot.desvio(ud, "https://diario.ejemplo.com.ar/nota-x")          # handle_link
    assert d and d[0] == "link"
    ud["pending_manual_url"] = "https://diario.ejemplo.com.ar/nota-x"           # lo que hace _link_camino sin título
    esperas_bot.poner(ud, "awaiting_manual_harness_title", True)
    assert esperas_bot.que_toma(ud) == "awaiting_manual_harness_title"


def test_b14_la_matriz_pasando_por_solo_admin(mesa, reloj):
    """La misma matriz con cada mensaje pasando antes por el grupo -1 de verdad (_solo_admin → esperas_bot.al_entrar)."""
    mesa.preparar()
    assert _matriz(mesa, entrar=True) == MATRIZ


def test_b14_lo_primero_de_handle_link_es_lo_que_modela_la_mesa():
    """La mesa reemplaza handle_link por un espía que modela su comienzo (esperas_bot.desvio antes de las esperas): acá se ata
    ese modelo a main.py, y la de abajo corre el handle_link de verdad."""
    cuerpo = [ast.unparse(st) for st in _funcion("handle_link").body[:6]]     # B1.5: sin el `global ADMIN_CHAT_ID` de arriba
    assert cuerpo[0].startswith("if _pausado():")
    assert cuerpo[1] == "text_in = update.message.text.strip()" and cuerpo[5] == "_b1_medir(context.user_data, text_in)"
    assert cuerpo[2] == "_dsv = _esp.desvio(context.user_data, text_in, update.message)"
    assert cuerpo[3] == "if _dsv and _dsv[0] == 'link':\n    await _link_camino(update, context, text_in)\n    return"
    assert cuerpo[4].startswith("if _dsv:\n    await update.message.reply_text(") and cuerpo[4].endswith("\n    return")
    camino = _funcion("_link_camino")
    assert ast.unparse(camino.body[1]) == "url = extract_url_from_text(text_in)"      # el «Flujo normal» de siempre


@pytest.mark.parametrize("espera,camino", [("awaiting_tweet_directiva", True), ("awaiting_brief_title_for", True),
                                           ("waiting_for_edit_title", True), ("awaiting_ajuste", True),
                                           ("awaiting_img_url_for", False)])
def test_b14_handle_link_de_verdad_manda_el_link_de_noticia_al_camino_y_deja_la_pregunta(main, monkeypatch, espera, camino):
    caminos = []

    async def link_camino(update, context, text_in):
        caminos.append(text_in)
    monkeypatch.setattr(main, "_link_camino", link_camino)
    ud = {espera: 101}
    msg = _Msg({"text": URL}, [])
    run(main.handle_link(NS(message=msg, effective_message=msg), NS(user_data=ud, chat_data={})))
    if camino:
        assert caminos == [URL] and ud == {espera: 101} and msg.enviados == []
    else:                                     # pide un link: es su respuesta (la URL de la imagen), como siempre
        assert caminos == [] and espera not in ud and msg.enviados[0].startswith("🟢 <b>URL recibida</b>")


# ── la declaración y la regla (a): qué es un link de noticia ────────────────────────────────────────────────────────────

def test_b14_cada_pregunta_de_texto_dice_si_pide_un_link_y_lo_que_toma_una_foto_o_un_audio_es_lo_de_sus_handlers():
    E = esperas_bot
    decl = list(E.PIDEN_LINK) + list(E.PIDEN_TEXTO)
    assert sorted(decl) == sorted(k for k in E.TEXTO if k not in E.MODOS) and len(decl) == len(set(decl)) == 49

    def miradas(fn):
        return {n.args[0].value for n in ast.walk(_funcion(fn)) if isinstance(n, ast.Call)
                and getattr(n.func, "attr", None) == "get" and n.args and getattr(n.func.value, "attr", None) == "user_data"
                and isinstance(n.args[0], ast.Constant)} & set(E.PREGUNTAS + E.MODOS)
    assert miradas("handle_photo_message") == set(E.TOMAN_FOTO)
    assert miradas("handle_evento_media") == set(E.TOMAN_AUDIO)


@pytest.mark.parametrize("texto,es,solo", [
    (URL, True, True), ("  %s  " % URL, True, True), ("%s %s" % (URL, URL.replace("123", "456")), True, True),
    ("👉 " + URL, True, True),                               # un emoji no es una palabra
    ("Mi título corto " + URL, False, True),                 # trae un link: es la respuesta (para el Jefe, un link pegado solo)
    ("mirá esto " + URL, False, True),
    ("sumá también esta fuente " + URL, False, False),
    (LARGO, False, False), ("Un título sin links", False, False), ("", False, False), (None, False, False)])
def test_b14_regla_a_que_es_un_link_de_noticia(texto, es, solo):
    """Una sola regla para toda pregunta que no pide un link (revisión 1): un link de noticia es un mensaje que es SOLO links."""
    E = esperas_bot
    assert [E.es_link_de_noticia(texto, k) for k in ("awaiting_brief_title_for", "awaiting_ajuste", "awaiting_tweet_directiva",
                                                     "awaiting_evt_insumos", "evento")] == [es, es, es, False, False]
    assert E.es_link_de_noticia(texto) is es                  # sin pregunta, lo mismo
    import agenda_reunion_bot
    assert E.es_solo_links(texto) is solo and agenda_reunion_bot.es_solo_links(texto) is solo     # la del Jefe, la de siempre


@pytest.mark.parametrize("espera,solo", [
    ("awaiting_evt_insumos", "link:awaiting_evt_insumos"),         # pide links (las fuentes)
    ("awaiting_nota_manual", "link:awaiting_nota_manual"),         # pide un link (el video de la columna)
    ("awaiting_ajuste", "link"),                                   # pide un texto: el link solo es una nota nueva
    ("awaiting_brief_title_for", "link")])
def test_b14_regla_a_con_las_preguntas_de_texto_largo(mesa, espera, solo):
    mesa.preparar()
    assert mesa.pasar({"text": URL}, "nada", user_data={espera: 7})[0] == solo
    for texto in (LARGO, "mirá esto " + URL, "Mi título corto " + URL):         # traen un link: son la respuesta
        assert mesa.pasar({"text": texto}, "nada", user_data={espera: 7})[0] == "link:" + espera, texto


# ── la regla (b): qué es para el Jefe ────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto,es", [
    (JEFE, True), ("jefe: mañana el dólar", True), ("  Jefe hoy nada de fútbol", True),
    ("Jefe de redacción: mañana el dólar", True),
    ("Jefe de Gabinete anunció un paquete para pymes", False), ("El Jefe de Gabinete anunció un paquete", False),
    ("Jefes de Estado reunidos en la cumbre", False), ("Le dije al jefe que no", False), ("Jefe", False),
    # sus falsos positivos (los mismos que tiene hoy el Jefe sin ninguna pregunta abierta): «Jefe» + una palabra que no es «de»
    ("Jefe del Estado: la visita oficial", True), ("Jefe comunal habló", True), ("Jefe policial de la ciudad renunció", True)])
def test_b14_regla_b_el_detector_del_jefe_y_sus_falsos_positivos(texto, es):
    assert esperas_bot.para_el_jefe(texto) is es
    assert jefe_directivas_bot.empieza_con_jefe(texto) is es                  # el mismo que usa el Jefe


@pytest.mark.parametrize("texto,a", [
    ("Jefe de Gabinete anunció hoy un paquete para pymes exportadoras", "link:awaiting_nota_manual"),
    ("El Jefe de Gabinete anunció hoy un paquete; el jefe de la cámara lo celebró", "link:awaiting_nota_manual"),
    (JEFE, "jefe")])
def test_b14_regla_b_no_le_roba_la_columna_a_la_nota_manual(mesa, texto, a):
    mesa.preparar()
    assert mesa.pasar({"text": texto}, "nada", user_data={"awaiting_nota_manual": True})[0] == a


# ── la regla (c): las preguntas de foto o de audio y los modos ganan lo suyo ─────────────────────────────────────────────

@pytest.mark.parametrize("espera,entrada,a", [
    ({"awaiting_wm_foto_for": 101}, "foto", "foto"), ({"awaiting_wm_foto_for": 101}, "foto_jefe", "foto"),
    ({"awaiting_img_url_for": 101}, "foto", "foto"), ({"waiting_for_edit_photo": True}, "foto_jefe", "foto"),
    ({"awaiting_enc_foto": True}, "foto_jefe", "foto"), ({"awaiting_wm_foto_for": 101}, FOTO_REENVIADA, "foto"),
    ({"evento": {}}, "foto_jefe", "foto"), ({"input_evento": {}}, "foto", "foto"),
    ({"evento": {}}, "voz", "media"), ({"input_evento": {}}, "voz_jefe", "media"), ({"evento": {}}, "audio", "media"),
    ({"awaiting_nota_manual": True}, "voz", "media"), ({"awaiting_nota_manual": True}, "audio", "media"),
    ({"evento": {}}, "jefe", "link:evento"), ({"input_evento": {}}, "link", "link:input_evento"),
    ({"awaiting_wm_foto_for": 101}, "voz", "jefe"),                      # una pregunta de foto no frena un audio,
    ({"awaiting_nota_manual": True}, "foto", "📌"),                       # ni una de audio una foto,
    ({"awaiting_brief_title_for": 101}, FOTO_REENVIADA, "link")])         # y una foto reenviada con un link es una nota nueva
def test_b14_regla_c_las_preguntas_de_foto_o_audio_y_los_modos_ganan_lo_suyo(mesa, espera, entrada, a):
    mesa.preparar()
    assert mesa.pasar(entrada, "nada", user_data=dict(espera))[0] == a


def test_b14_con_un_modo_debajo_de_la_pregunta_el_link_no_es_nota_nueva_y_el_jefe_va_al_jefe(reloj):
    """T3: con /evento abierto y una pregunta pedida después, la pregunta toma el texto. Un link de noticia, sin la pregunta,
    sería material de la cobertura (no una nota nueva) y handle_link no lo puede llevar al modo: lo sigue tomando la pregunta,
    como en B1.3. Un «Jefe, …» va al Jefe igual."""
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "evento", {"nombre": "Una cobertura"}), boton=70)
    reloj.pasar(1)
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 202), boton=71)
    assert esperas_bot.que_toma(ud) == "awaiting_brief_title_for"
    assert esperas_bot.se_lo_queda(ud, "texto", URL) is True and esperas_bot.desvio(ud, URL) is None
    assert esperas_bot.se_lo_queda(ud, "jefe") is False
    assert esperas_bot.desvio(ud, JEFE) == ("jefe", "el título de la nota #202")
    del ud["evento"]                                    # sin el modo, el mismo link es una nota nueva
    assert esperas_bot.se_lo_queda(ud, "texto", URL) is False and esperas_bot.desvio(ud, URL)[0] == "link"


@pytest.mark.parametrize("entrada,a", [("texto", "link:awaiting_brief_title_for"), ("jefe", "reunión"),
                                       ("reply_jefe", "reunión"), ("link", "reunión"), ("voz", "reunión")])
def test_b14_con_la_reunion_abierta_y_una_pregunta_lo_dirigido_va_a_la_reunion(mesa, entrada, a):
    """La reunión de agenda es adonde va todo sin la pregunta: ahí va lo dirigido; el texto común, a la pregunta (como hoy)."""
    mesa.preparar()
    assert mesa.pasar(entrada, "reunion", user_data={"awaiting_brief_title_for": 101})[0] == a


# ── la regla (d): lo dirigido que nadie toma contesta una línea ─────────────────────────────────────────────────────────

def test_b14_regla_d_un_jefe_que_el_jefe_no_toma_contesta_una_linea_y_la_pregunta_sigue(mesa, monkeypatch):
    monkeypatch.setenv("JEFE_DIRECTIVAS", "0")
    mesa.preparar(reales=("handle_link",))
    ud = {"awaiting_brief_title_for": 101}
    _, enviados, _ = mesa.pasar("jefe", "nada", user_data=ud)
    assert enviados == ["🧑‍💼 Eso era para el Jefe y no lo pudo tomar: no lo usé como el título de la nota #101, que sigue "
                        "esperando."]
    assert ud == {"awaiting_brief_title_for": 101}


@pytest.mark.parametrize("entrada,linea", [
    ("voz", "🎙️ Recibí el audio, pero fuera de una cobertura (/evento) o una nota manual no sé qué hacer con él: no lo usé."),
    ("foto", "📷 Recibí la foto, pero no te estaba pidiendo ninguna: no hice nada con ella.")])
def test_b14_regla_d_un_audio_o_una_foto_que_nadie_toma_contesta_una_linea(mesa, monkeypatch, entrada, linea):
    """Sin las entradas v2 ni el Jefe, con el ✏️ Título abierto (antes de B1.4, el silencio del caso 1)."""
    monkeypatch.setenv("JEFE_DIRECTIVAS", "0")
    monkeypatch.setenv("ENTRADAS_V2", "0")
    mesa.preparar(reales=("handle_evento_media", "handle_photo_message"))
    ud = {"awaiting_brief_title_for": 101}
    assert mesa.pasar(entrada, "nada", user_data=ud)[1] == [linea] and ud == {"awaiting_brief_title_for": 101}


def test_b14_regla_d_un_album_que_nadie_pidio_contesta_una_linea_por_album(main, monkeypatch):
    """Las N fotos de un álbum (el mismo media_group_id) llegan de a una: UNA línea por álbum, no N. Una suelta, la suya."""
    ud, enviados = {"awaiting_brief_title_for": 101}, []
    for album in ("a1", "a1", "a1", "a2", "a2", None, None):
        m = _Msg({"photo": True}, enviados)
        m.media_group_id = album
        run(main.handle_photo_message(NS(message=m, effective_message=m), NS(user_data=ud, chat_data={}, bot=NS())))
    assert enviados == ["📷 Recibí la foto, pero no te estaba pidiendo ninguna: no hice nada con ella."] * 4
    assert ud["awaiting_brief_title_for"] == 101


def test_b14_un_tweet_con_otro_esperando_su_angulo_no_lo_pisa(mesa, main, monkeypatch):
    _camino_del_link_de_mentira(monkeypatch, main)
    leidos = []
    monkeypatch.setattr(main, "scrape_tweet", lambda url: leidos.append(url))
    mesa.preparar(reales=("handle_link",))
    ud = {"tweet_nota": {"text": "el primero"}, "awaiting_tweet_directiva": True}
    _, enviados, _ = mesa.pasar({"text": TWEET.replace("1234567890", "222")}, "nada", user_data=ud)
    assert enviados == ["🐦 Todavía espero el ángulo del tweet anterior: contestámelo (o mandá «-») y después reenviame este "
                        "link. No cargué nada."]
    assert leidos == [] and ud == {"tweet_nota": {"text": "el primero"}, "awaiting_tweet_directiva": True}


def test_b14_nota_y_los_links_que_deriva_el_jefe(monkeypatch):
    """/nota <link> y los links que deriva el Jefe preguntan lo mismo: un link de noticia pasa (la pregunta no lo pide); con
    una pregunta que pide un link, o un /nota con instrucción, la línea de siempre («⏸ …»)."""
    import menu_v2
    monkeypatch.setenv("MENU_V2", "1")
    monkeypatch.delenv("ENTRADAS_V2", raising=False)
    corridos = []

    async def link(update, context):
        corridos.append(update.message.text)
    monkeypatch.setattr(menu_v2, "_DEP", {"link": link})
    ud = {"awaiting_brief_title_for": 101}
    for args, pasa in (([URL], True), ([URL, "con", "foco", "en", "pymes"], False)):
        m = _Msg({"text": "/nota " + " ".join(args)}, [])
        run(menu_v2.cmd_nota(NS(message=m), NS(args=args, user_data=ud)))
        assert (corridos[-1:] == [URL] and m.enviados == []) if pasa else ("otro paso" in m.enviados[0]), args
    corridos.clear()
    for espera, pasa in (({"awaiting_brief_title_for": 101}, True), ({"awaiting_img_url_for": 101}, False)):
        m = _Msg({"text": "x"}, [])
        run(jefe_directivas_bot.derivar_links(m, NS(message=m), NS(user_data=espera), [TWEET], link))
        assert (corridos == [TWEET]) if pasa else ("quedó pendiente" in m.enviados[0]), espera
    assert ud == {"awaiting_brief_title_for": 101}


# ── los dos casos de Leo, en seco, con los handlers de verdad ───────────────────────────────────────────────────────────

def test_b14_caso_de_leo_titulo_abierto_y_un_jefe(mesa, main, monkeypatch, reloj):
    """«✏️ Título abierto → "Jefe, hoy nada de fútbol" lo contesta el Jefe y el título sigue esperando; después escribe el título
    y va a esa tarjeta.» El botón de verdad (handle_button), el Jefe de verdad (su harness, de mentira, contesta) y la espera
    del título de verdad (handle_link)."""
    fijados = _harness_de_mentira(monkeypatch, main)
    mesa.preparar(reales=("handle_link",))
    pedidos = []

    def procesar(texto, tipo, canal, **k):
        pedidos.append((texto, tipo, canal))
        return {"ok": True, "texto": "Anotado: hoy nada de fútbol."}
    monkeypatch.setattr(jefe_directivas_bot, "_procesar_y_responder", _PROCESAR_Y_RESPONDER)
    monkeypatch.setattr(jefe_directivas_bot, "_H", NS(dir=NS(procesar=procesar, registrar_mensaje=lambda *a: None,
                                                             es_mensaje_del_jefe=lambda mid, texto: mid == ID_JEFE)))
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)
    assert ud["awaiting_brief_title_for"] == 202
    reloj.pasar(2)
    _, enviados, _ = mesa.pasar({"text": JEFE}, "nada", user_data=ud, entrar=True)
    assert pedidos == [(JEFE, "texto", "jefe")] and enviados == ["Anotado: hoy nada de fútbol."]
    assert ud["awaiting_brief_title_for"] == 202 and fijados == []                  # el título sigue esperando
    reloj.pasar(2)
    _, enviados, _ = mesa.pasar({"text": "Un título para la nota"}, "nada", user_data=ud, entrar=True)
    assert fijados == [202]
    assert enviados == ["✏️ Título fijado y <b>bloqueado</b> — nota #202:\n<b>Un título para la nota</b>\n"
                        "El redactor lo usa tal cual."]
    assert esperas_bot.que_toma(ud) is None


def test_b14_caso_de_leo_tweet_esperando_el_angulo_y_otro_link(mesa, main, monkeypatch, reloj):
    """«Link de tweet (el bot pide el ángulo) → otro link de noticia: dos notas, y el ángulo sigue esperando.» El camino del
    link y la espera del ángulo de verdad (handle_link), con el harness y la red de mentira."""
    notas, _ = _camino_del_link_de_mentira(monkeypatch, main)
    mesa.preparar(reales=("handle_link",))
    ud = {}
    _, enviados, _ = mesa.pasar({"text": TWEET}, "nada", user_data=ud, entrar=True)
    assert ud["awaiting_tweet_directiva"] is True and ud["tweet_nota"]["handle"] == "alguien"
    assert "¿Cuál es tu ángulo" in enviados[-1] and notas == []
    reloj.pasar(1)
    mesa.pasar("link", "nada", user_data=ud, entrar=True)
    assert notas == [("link", URL)]                                                   # una nota nueva,
    assert ud["awaiting_tweet_directiva"] is True and ud["tweet_nota"]["handle"] == "alguien"   # y el ángulo sigue esperando
    reloj.pasar(1)
    mesa.pasar({"text": "Que se vea el impacto en las pymes"}, "nada", user_data=ud, entrar=True)
    assert notas == [("link", URL), ("tweet", "Que se vea el impacto en las pymes")]   # la segunda: el tweet, con su ángulo
    assert esperas_bot.que_toma(ud) is None and "tweet_nota" not in ud


def test_b14_un_link_sin_titulo_con_el_titulo_abierto_abre_su_pregunta_y_esa_gana(mesa, main, monkeypatch, reloj):
    """Un link de noticia del que no se puede sacar el título, con el ✏️ Título abierto: una nota nueva que pide su título
    («Escribí el título…») y esa pregunta gana (P1)."""
    _, fijados = _camino_del_link_de_mentira(monkeypatch, main, titulo="")
    mesa.preparar(reales=("handle_link",))
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)
    reloj.pasar(1)
    _, enviados, _ = mesa.pasar("link", "nada", user_data=ud, entrar=True)
    assert enviados[-1] == "⚠️ No pude extraer el título. Escribí el título para esta nota:"
    assert esperas_bot.que_toma(ud) == "awaiting_manual_harness_title" and fijados == []


# ── un reply a la pregunta es su respuesta (revisión 1) ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto,sin_reply", [pytest.param(URL, "link", id="link_solo"), pytest.param(JEFE, "jefe", id="jefe")])
def test_b14_un_reply_a_la_pregunta_es_su_respuesta_aunque_sea_un_link_o_un_jefe(mesa, main, monkeypatch, reloj, texto,
                                                                                 sin_reply):
    """Un reply explícito al mensaje con el que el bot preguntó (un ancla, T2) es SIEMPRE la respuesta a esa pregunta, aunque
    sea un link solo o empiece con «Jefe» (y aunque esté dormida: el reply la despierta). Sin reply, o con un reply a otro
    mensaje, lo dirigido va a su destino."""
    _harness_de_mentira(monkeypatch, main)
    mesa.preparar()
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_edit_ajustar:7:0", ctx, mensaje=77)        # el bot pregunta con el 600
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)           # y con el 601 (el ajuste se duerme)
    assert mesa.pasar({"text": texto}, "nada", user_data=ud, entrar=True)[0] == sin_reply
    assert mesa.pasar({"text": texto, "responde_a": 999}, "nada", user_data=ud, entrar=True)[0] == sin_reply
    assert mesa.pasar({"text": texto, "responde_a": 601}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_brief_title_for"
    assert mesa.pasar({"text": texto, "responde_a": 600}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_ajuste"
    assert mesa.pasar({"text": texto, "responde_a": 88}, "nada", user_data=ud, entrar=True)[0] == "link:awaiting_brief_title_for"


def test_b14_responde_a_mira_solo_las_anclas_de_esa_pregunta_despierta(reloj):
    ud = {}
    _un_toque(ud, lambda: esperas_bot.poner(ud, "awaiting_brief_title_for", 202), boton=88)
    m = _Msg({"text": URL, "responde_a": 88}, [])
    assert esperas_bot.responde_a(ud, "awaiting_brief_title_for", m) and esperas_bot.desvio(ud, URL, m) is None
    assert esperas_bot.se_lo_queda(ud, "jefe", mensaje=m) and esperas_bot.se_lo_queda(ud, "texto", mensaje=m)
    assert not esperas_bot.responde_a(ud, "awaiting_ajuste", m)                        # otra pregunta
    otro = _Msg({"text": URL, "responde_a": 89}, [])
    assert not esperas_bot.responde_a(ud, "awaiting_brief_title_for", otro) and esperas_bot.desvio(ud, URL, otro)[0] == "link"
    assert not esperas_bot.responde_a(ud, "awaiting_brief_title_for", _Msg({"text": URL}, [])) and \
        not esperas_bot.responde_a({}, "awaiting_brief_title_for", m)


# ══ 12: B1.5, las ramas de las esperas de texto en esperas_texto.py ════════════════════════════════════════════════════

GRUPOS_B15 = {"awaiting_vv_panel": ["awaiting_vv_titulo", "awaiting_vv_placa", "awaiting_vv_enfoque", "awaiting_vv_links"],
              "awaiting_efem": ["awaiting_efem_nombre", "awaiting_efem_fecha", "awaiting_efem_angulo", "awaiting_efem_segmento"]}


def test_b15_cada_espera_de_texto_tiene_su_rama_y_en_el_orden_de_siempre():
    """esperas_texto.RAMAS: cada espera de esperas_bot.TEXTO → la función que la atiende (se llama como ella; las cuatro del
    panel de /vivo y las cuatro de las efemérides comparten la suya, como antes), ni una más ni una menos. En ORDEN salen en
    el orden de TEXTO, con el guardado del chat del operador en su lugar, y cada una mira exactamente sus esperas."""
    ET = esperas_texto
    assert list(ET.RAMAS) == list(esperas_bot.TEXTO)
    vistas = list(dict.fromkeys(ET.RAMAS.values()))
    assert [f for f in ET.ORDEN if f in vistas] == vistas
    assert [f.__name__ for f in ET.ORDEN if f not in vistas] == ["chat_del_operador"]
    arbol = {n.name: n for n in ast.parse(_fuente_esperas_texto()).body if isinstance(n, ast.AsyncFunctionDef)}
    for f in ET.ORDEN:
        suyas = [k for k, g in ET.RAMAS.items() if g is f]
        assert suyas == GRUPOS_B15.get(f.__name__, [f.__name__] if suyas else [])
        assert [k for k, _ in _claves_de(arbol[f.__name__].body)] == suyas, f.__name__


def test_b15_handle_link_es_pausa_espera_link():
    """handle_link quedó como pausa → (B1.4) lo dirigido → la medición → las esperas, en su orden → el camino del link."""
    cuerpo = [ast.unparse(st) for st in _funcion("handle_link").body]
    assert len(cuerpo) == 8
    assert cuerpo[0].startswith("if _pausado():") and cuerpo[2].startswith("_dsv = _esp.desvio(")
    assert cuerpo[6] == ("for _rama in _ESPERAS_TEXTO:\n    if await _rama(update, context, text_in) is not NotImplemented:\n"
                         "        return")
    assert cuerpo[7] == "await _link_camino(update, context, text_in)"


def test_b15_esperas_texto_no_importa_main():
    """En producción main.py corre como __main__: un `import main` desde esperas_texto cargaría otra copia del bot, con otros
    globals. Las ramas usan los nombres de main.py porque main.py se las ata (atar(globals()))."""
    arbol = ast.parse(_fuente_esperas_texto())
    mods = {a.name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names} | \
        {(n.module or "").split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom)}
    assert not mods & {"main", "__main__"}
    assert [ast.unparse(n) for n in arbol.body if isinstance(n, (ast.Import, ast.ImportFrom))] == ["import types"]


def test_b15_main_las_ata_a_sus_globals(main, monkeypatch):
    """main._ESPERAS_TEXTO: las mismas funciones (mismo código, en ORDEN) con los globals de main.py; lo que una prueba (o
    producción, como __main__) tiene en main es lo que ven las ramas."""
    assert [g.__name__ for g in main._ESPERAS_TEXTO] == [f.__name__ for f in esperas_texto.ORDEN]
    for g, f in zip(main._ESPERAS_TEXTO, esperas_texto.ORDEN):
        assert g.__code__ is f.__code__ and g.__globals__ is vars(main)
    guardados = []
    monkeypatch.setattr(main, "ADMIN_CHAT_ID", "")
    monkeypatch.setattr(main, "_persist_admin_chat_id", guardados.append)
    chat = next(g for g in main._ESPERAS_TEXTO if g.__name__ == "chat_del_operador")
    msg = _Msg({"text": "hola"}, [])
    assert run(chat(NS(message=msg, effective_message=msg), NS(user_data={}, chat_data={}), "hola")) is NotImplemented
    assert guardados == [str(CHAT)]


def test_b15_sin_espera_ninguna_rama_lo_toma_ni_toca_nada(main):
    """Sin ninguna espera abierta cada rama devuelve NotImplemented («no me toca»), no contesta nada y no toca user_data."""
    ud, msg = {}, _Msg({"text": "Mañana miramos el dólar"}, [])
    for g in main._ESPERAS_TEXTO:
        assert run(g(NS(message=msg, effective_message=msg), NS(user_data=ud, chat_data={}), msg.text)) is NotImplemented, g
    assert ud == {} and msg.enviados == []


# ══ 13: B1.6, un despachador de mensajes (bandera B1_MENSAJES) ════════════════════════════════════════════════════════════
# Las pruebas de la mesa de arriba corren todas con la bandera apagada y prendida (fixture `mensajes`): las matrices, los
# casos de Leo de B1.3 y B1.4 y los xfail que siguen siéndolo (el 9). Acá: el registro, la lista declarada, los siete casos
# de Leo de B1.6, prendida = apagada, las dos diferencias declaradas, T4 y T5.

SOLO_PRENDIDA = pytest.mark.parametrize("mensajes", [pytest.param("1", id="B1_MENSAJES=1")])
DESPACHADORES = [
    "0 MessageHandler <filters.TEXT and <inverted filters.UpdateType.EDITED>> → mensajes_bot.despachar_texto",
    "0 MessageHandler <<filters.VOICE or filters.AUDIO> and <inverted filters.UpdateType.EDITED>> → mensajes_bot.despachar_voz",
    "0 MessageHandler <filters.PHOTO and <inverted filters.UpdateType.EDITED>> → mensajes_bot.despachar_foto",
    "0 MessageHandler <filters.Document.ALL and <inverted filters.UpdateType.EDITED>> → mensajes_bot.despachar_documento",
    "0 MessageHandler <filters.VIDEO and <inverted filters.UpdateType.EDITED>> → mensajes_bot.despachar_video"]
GUARDA_EDITADOS = "0 MessageHandler filters.UpdateType.EDITED → mensajes_bot.ignorar_editado"

_PAUSA = ("pausa", "pausa", None)
_PREGUNTA = ("pregunta", "pregunta abierta", None)
_REENVIADO = ("entradas", "entradas v2 (reenviado con links)", "entradas_v2.h_reenviado_con_caption")
_MEDIA_SUELTA = ("siempre", "_media_suelta", "entradas_v2.media_o_guardar.handle")
# La lista de cada tipo: (paso, nombre, atender). atender None = el camino de siempre del tipo (los pasos `siempre`).
LISTA_B16 = {
    "texto": [_PAUSA, ("reply", "reply a la pregunta abierta", None),
              ("dirigido", "Jefe (texto)", "jefe_directivas_bot.hacer_handler_texto.handle"), _PREGUNTA,
              ("reunion", "reunión (texto)", "agenda_reunion_bot.hacer_handler_texto.handle"),
              ("entradas", "entradas v2 (texto)", "entradas_v2.h_texto"),
              ("siempre", "handle_link", "main.handle_link")],
    "voz": [_PAUSA, _PREGUNTA,
            ("reunion", "reunión (voz)", "agenda_reunion_bot.hacer_handler_voz.handle"),
            ("entradas", "entradas v2 (nota de voz)", "entradas_v2.h_voz"), _REENVIADO,
            ("escucha", "Jefe (voz)", "jefe_directivas_bot.hacer_handler_voz.handle"), _MEDIA_SUELTA],
    "foto": [_PAUSA, ("dirigido", "Jefe (foto)", "jefe_directivas_bot.hacer_handler_foto.handle"), _PREGUNTA, _REENVIADO,
             ("entradas", "entradas v2 (foto)", "entradas_v2.h_foto"),
             ("siempre", "/set_frases_base", "main.cmd_set_frases_base"),
             ("siempre", "handle_photo_message", "main.handle_photo_message")],
    "documento": [_PAUSA, _PREGUNTA, _REENVIADO, ("entradas", "entradas v2 (documento)", "entradas_v2.h_documento"),
                  ("siempre", "handle_document", "main.handle_document")],
    "video": [_PAUSA, _PREGUNTA, _REENVIADO, _MEDIA_SUELTA],
}


def _registro(app):
    return ["%d %s" % (g, firma(h)) for g in sorted(app.handlers) for h in app.handlers[g]]


def _nombre(f):
    return "%s.%s" % (getattr(f, "__module__", "?"), getattr(f, "__qualname__", repr(f)).replace(".<locals>", ""))


def _despachadores(app):
    return {h.callback.__name__[len("despachar_"):]: h.callback for h in app.handlers.get(0, [])
            if isinstance(h, MessageHandler) and h.callback.__name__.startswith("despachar_")}


def _libres(f):
    """Las variables libres de un handler armado por una fábrica (hacer_handler_*): su `fallback`, su `pausado`…"""
    return dict(zip(f.__code__.co_freevars, (c.cell_contents for c in (f.__closure__ or ()))))


def _enrutar_de_mentira(monkeypatch):
    """entradas_v2.enrutar_links de mentira (la de verdad puede bajar la página): un reenviado (con `origen`) lo toma; lo
    pegado, no (sigue a handle_link, como un link solo). Devuelve la lista de los textos que le llegaron."""
    import entradas_v2
    vistos = []

    async def enrutar(update, context, texto, origen=None, persona=False):
        vistos.append(texto)
        return origen is not None
    monkeypatch.setattr(entradas_v2, "enrutar_links", enrutar)
    return vistos


# ── apagada = como antes; prendida, 6 en lugar de 15 ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("valor", [pytest.param(None, id="sin_B1_MENSAJES"), pytest.param("0", id="B1_MENSAJES=0")])
def test_b16_apagada_el_registro_es_el_de_antes(main, monkeypatch, valor):
    """Apagada: el registro de siempre, handler por handler (tests/ruteo_b1_esperado.txt), con sus 15 de mensajes."""
    poner(monkeypatch, mensajes_bot.BANDERA, valor)
    hoy = _registro(armar(main, monkeypatch))
    assert hoy == _secciones()["registro"]
    assert sum(f.startswith("0 MessageHandler") for f in hoy) == 15


def test_b16_prendida_el_registro(main, monkeypatch):
    """Prendida: lo mismo, salvo los 15 handlers de mensajes, que pasan a ser la guarda de los editados (lo primero del grupo 0)
    y los 5 despachadores (donde estaba handle_link, después de todos los comandos). Los grupos -2 y -1 y los botones, igual."""
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    esperado = []
    for f in _secciones()["registro"]:
        if f.startswith("0 ") and not any(e.startswith("0 ") for e in esperado):
            esperado.append(GUARDA_EDITADOS)
        if f.endswith("→ main.handle_link"):
            esperado += DESPACHADORES
        elif not f.startswith("0 MessageHandler"):
            esperado.append(f)
    hoy = _registro(armar(main, monkeypatch))
    assert hoy == esperado
    assert sum(f.startswith("0 MessageHandler") for f in hoy) == 6


def test_b16_la_lista_declarada():
    assert mensajes_bot.ORDEN == ("pausa", "reply", "dirigido", "pregunta", "reunion", "entradas", "escucha", "siempre")
    assert list(LISTA_B16) == list(mensajes_bot.TIPOS)


def test_b16_cada_tipo_recorre_su_lista_en_el_orden_declarado(main, monkeypatch):
    """Cada despachador: los pasos de su tipo, en ORDEN; los de los satélites atienden con su handler de siempre."""
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    d = _despachadores(armar(main, monkeypatch))
    assert list(d) == list(mensajes_bot.TIPOS)
    for tipo, f in d.items():
        assert [(p.paso, p.nombre, p.atender and _nombre(p.atender)) for p in f.pasos] == LISTA_B16[tipo], tipo
        orden = [mensajes_bot.ORDEN.index(p.paso) for p in f.pasos]
        assert orden == sorted(orden), tipo


@pytest.mark.parametrize("valor", [pytest.param(None, id="sin_B1_MENSAJES"), pytest.param("1", id="B1_MENSAJES=1")])
def test_b16_los_handlers_de_los_satelites_y_sus_fallback_son_los_de_siempre(main, monkeypatch, valor):
    """Apagada, los 15 handlers registrados; prendida, el atender() de los pasos: las mismas 15 funciones, con el mismo
    `fallback` (lo que hacen cuando, ya adentro, no lo pueden terminar: la reunión cerrada, un audio que no era para el Jefe)."""
    import entradas_v2
    poner(monkeypatch, mensajes_bot.BANDERA, valor)
    app = armar(main, monkeypatch)
    if valor:
        funcs = [p.atender for f in _despachadores(app).values() for p in f.pasos if p.atender]
    else:
        funcs = [h.callback for h in app.handlers[0] if isinstance(h, MessageHandler)]
    por_nombre = {}
    for f in funcs:
        assert por_nombre.setdefault(_nombre(f), f) is f            # un nombre, una función (el reenviado sirve a 4 tipos)
    media = por_nombre["entradas_v2.media_o_guardar.handle"]
    assert {n: _libres(f).get("fallback") for n, f in por_nombre.items()} == {
        "agenda_reunion_bot.hacer_handler_texto.handle": main.handle_link,
        "agenda_reunion_bot.hacer_handler_voz.handle": main.handle_evento_media,
        "entradas_v2.h_voz": None, "entradas_v2.h_texto": None, "entradas_v2.h_reenviado_con_caption": None,
        "entradas_v2.h_foto": None, "entradas_v2.h_documento": None,
        "jefe_directivas_bot.hacer_handler_texto.handle": main.handle_link,
        "jefe_directivas_bot.hacer_handler_voz.handle": media,
        "jefe_directivas_bot.hacer_handler_foto.handle": main.handle_photo_message,
        "main.handle_link": None, "main.cmd_set_frases_base": None, "main.handle_photo_message": None,
        "entradas_v2.media_o_guardar.handle": main.handle_evento_media, "main.handle_document": None}
    assert {k: entradas_v2._DEP[k] for k in ("link", "media", "foto", "documento")} == {
        "link": main.handle_link, "media": main.handle_evento_media, "foto": main.handle_photo_message,
        "documento": main.handle_document}


# ── los siete casos de Leo (con la bandera prendida; la mesa los corre también apagada: lo mismo que hoy) ──────────────────

def test_b16_caso_de_leo_1_la_matriz_y_p1_a_p4(mesa, main, monkeypatch, reloj):
    """La matriz es la de B1.4 (P3 a: el texto común va a la pregunta abierta), los botones sin dueño o retirados contestan
    «Ese botón ya no hace nada» (P4), la última pregunta gana (P1) y a los 31 minutos la pregunta venció y avisa en una línea
    (P2)."""
    _harness_de_mentira(monkeypatch, main)
    mesa.preparar()
    assert _matriz(mesa, entrar=True) == MATRIZ
    assert tabla_botones(mesa.app, _fuente_main()) == _secciones()["botones"]
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_edit_ajustar:7:0", ctx, mensaje=77)
    reloj.pasar(3)
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)
    assert mesa.pasar({"text": "Un título para la nota"}, "nada", user_data=ud, entrar=True)[0] == \
        "link:awaiting_brief_title_for"                                                     # P1
    ud = {"enc": {"pregunta": "¿Sube el dólar?", "opciones": ["Sí", "No"]}}
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "enc_sched", ctx, mensaje=77)
    reloj.pasar(31)
    assert mesa.pasar("link", "nada", user_data=ud, entrar=True)[:2] == ("link", [AVISO % "la hora de la encuesta"])  # P2


@pytest.mark.parametrize("ud", [{}, {"awaiting_brief_title_for": 101}, {"awaiting_enc_foto": True}],
                         ids=["sin_pregunta", "titulo_abierto", "foto_pedida"])
@pytest.mark.parametrize("entrada", ["voz", "voz_jefe", "audio"])
def test_b16_caso_de_leo_2_el_audio_de_la_reunion_va_a_la_reunion(mesa, monkeypatch, reloj, entrada, ud):
    """La reunión de las 8:15 abierta: la nota de voz (o un audio) va a la reunión, transcripta una vez; ni al Jefe ni a
    entradas v2, aunque haya una pregunta abierta."""
    mesa.preparar()
    assert mesa.pasar(entrada, "reunion", user_data=dict(ud), entrar=True) == \
        ("reunión", ["🎙️ Escuchando…", "🎙️ Entendí: «%s»" % ENTRADAS[entrada]["dice"]], 1)


@pytest.mark.parametrize("ud,a", [({}, "reunión"), ({"awaiting_brief_title_for": 101}, "reunión"),
                                  ({"evento": {"titulo": "Una cobertura"}}, "link:evento")],
                         ids=["sin_pregunta", "titulo_abierto", "cobertura_abierta"])
def test_b16_caso_de_leo_3_jefe_escrito_con_la_reunion_abierta(mesa, monkeypatch, reloj, ud, a):
    """Lo de hoy en producción, leído en el código: con la reunión abierta el filtro de texto del Jefe no toma
    nada (jefe_directivas_bot.FiltroTexto: reunion_abierta()); el «Jefe, …» lo toma el handler de texto de la reunión, que lo
    manda a handle_link solo si lo abierto se lo queda (en_otro_flujo(user_data, mensaje=…) → esperas_bot.se_lo_queda): una
    pregunta de texto no se queda un «Jefe, …» (para_el_jefe) y un modo (/evento) sí. Con el despachador, el paso del Jefe no lo
    quiere por la reunión, la pregunta abierta es esa misma regla y la reunión lo toma."""
    mesa.preparar()
    assert mesa.pasar("jefe", "reunion", user_data=dict(ud), entrar=True)[0] == a


@pytest.mark.parametrize("entrada", ["voz", "voz_jefe", "audio", "video", "foto", "foto_jefe"])
@pytest.mark.parametrize("estado", ["espera", "solo_foto"])
def test_b16_caso_de_leo_4_audio_o_foto_con_una_pregunta_abierta(mesa, monkeypatch, reloj, entrada, estado):
    """Lo mismo que hoy (B1.4): con el ✏️ Título abierto lo dirigido va adonde iría sin la pregunta; con una foto pedida, la
    foto va a esa pregunta."""
    mesa.preparar()
    assert mesa.pasar(entrada, estado, entrar=True)[0] == MATRIZ[entrada][list(ESTADOS).index(estado)]


def test_b16_caso_de_leo_5_un_link_sin_pregunta_es_nota_nueva(mesa, main, monkeypatch, reloj):
    """El handle_link de verdad: sin pregunta abierta, el link va al camino del link (una nota nueva)."""
    caminos = []

    async def link_camino(update, context, text_in):
        caminos.append(text_in)
    monkeypatch.setattr(main, "_link_camino", link_camino)
    mesa.preparar(reales=("handle_link",))
    _, enviados, _ = mesa.pasar("link", "nada", entrar=True)
    assert caminos == [URL] and enviados == []


@pytest.mark.parametrize("estado", ["nada", "espera", "solo_foto", "reunion"])
def test_b16_caso_de_leo_6_una_foto_con_set_frases_base(mesa, monkeypatch, reloj, estado):
    mesa.preparar()
    assert mesa.pasar({"photo": True, "caption": "/set_frases_base"}, estado, entrar=True)[0] == "set_frases_base"


REENVIADOS = {"texto": {"text": "mirá " + URL, "reenviado": True}, "foto": FOTO_REENVIADA,
              "pdf": {"document": True, "caption": "mirá " + URL, "reenviado": True},
              "video": {"video": True, "caption": "mirá " + URL, "reenviado": True}}


@pytest.mark.parametrize("entrada", list(REENVIADOS))
def test_b16_caso_de_leo_7_un_reenviado_con_links_va_a_entradas_v2(mesa, monkeypatch, reloj, entrada):
    vistos = _enrutar_de_mentira(monkeypatch)
    mesa.preparar()
    _, enviados, _ = mesa.pasar(REENVIADOS[entrada], "nada", entrar=True)
    assert vistos == ["mirá " + URL] and enviados == []


# ── prendida = apagada ───────────────────────────────────────────────────────────────────────────────────────────────────

ENTRADAS_B16 = dict(ENTRADAS, **{"reenviado_" + k: v for k, v in REENVIADOS.items()},
                    voz_reenviada_jefe={"voice": True, "reenviado": True, "dice": JEFE},
                    audio_jefe={"audio": True, "dice": JEFE},
                    foto_set_frases_base={"photo": True, "caption": "/set_frases_base"},
                    foto_reply_jefe={"photo": True, "caption": "esta va en la nota", "reply_jefe": True},
                    link_reply_jefe={"text": URL, "reply_jefe": True},
                    texto_largo={"text": LARGO})
# estado → (la reunión abierta o no, user_data)
ESTADOS_B16 = dict({k: ("reunion" if k == "reunion" else "nada", v) for k, v in ESTADOS.items()},
                   reunion_titulo=("reunion", {"awaiting_brief_title_for": 101}),
                   reunion_evento=("reunion", {"evento": {"titulo": "Una cobertura"}}),
                   nota_manual=("nada", {"awaiting_nota_manual": True}),
                   wm_foto=("nada", {"awaiting_wm_foto_for": 101}))
EN_PAUSA_B16 = ("nada", "espera", "reunion")


def _todo(mesa, main, monkeypatch, vistos):
    """Cada entrada en cada estado (y en pausa, en tres): (quién, lo que se le contestó, transcripciones, lo que le llegó a
    enrutar_links, cómo quedó user_data)."""
    import copy
    out = {}
    for pausa in (False, True):
        monkeypatch.setattr(main, "BOT_PAUSED", pausa)
        for est, (abierta, ud0) in ESTADOS_B16.items():
            if pausa and est not in EN_PAUSA_B16:
                continue
            for ent, e in ENTRADAS_B16.items():
                ud = copy.deepcopy(ud0)
                vistos.clear()
                dueno, enviados, trans = mesa.pasar(e, abierta, user_data=ud, entrar=True)
                out[(pausa, est, ent)] = ("sin espía" if dueno.startswith("sin espía") else dueno, enviados, trans,
                                          list(vistos), ud)
    monkeypatch.setattr(main, "BOT_PAUSED", False)
    return out


@pytest.mark.parametrize("mensajes", [pytest.param(None, id="apagada_y_prendida")])
def test_b16_prendida_hace_lo_mismo_que_apagada(mesa, main, monkeypatch, reloj):
    """La misma app, armada sin y con B1_MENSAJES: cada mensaje (los 11 de la matriz y los reenviados, los «Jefe» que no se
    ven, la foto de /set_frases_base, los replies al Jefe) en cada estado (los 6 de la matriz, la reunión con una pregunta o
    con una cobertura, una nota manual, una foto pedida; y en pausa) termina igual: el mismo dueño, la misma respuesta, las
    mismas transcripciones y el mismo user_data. Las dos diferencias declaradas tienen su prueba aparte."""
    vistos = _enrutar_de_mentira(monkeypatch)
    mesa.preparar()
    assert not _despachadores(mesa.app)
    antes = _todo(mesa, main, monkeypatch, vistos)
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    mesa.preparar()
    assert list(_despachadores(mesa.app)) == list(mensajes_bot.TIPOS)
    despues = _todo(mesa, main, monkeypatch, vistos)
    assert len(antes) == len(ENTRADAS_B16) * (len(ESTADOS_B16) + len(EN_PAUSA_B16))
    distintas = [k for k in antes if antes[k] != despues[k]]            # el mensaje, corto (el diff de pytest de todo tarda)
    assert not distintas, "%d distintas (pausa, estado, entrada): apagada → prendida (quién, contestó, transcripciones)\n%s" % (
        len(distintas), "\n".join("%r: %r → %r" % (k, antes[k][:3], despues[k][:3]) for k in distintas[:8]))


# ── la diferencia declarada (la 1, la foto reenviada, se invirtió en la revisión del 12/12) ───────────────────────────────────────────────────────────────────────────────────────

def test_b16_una_foto_reenviada_que_empieza_con_jefe_y_trae_un_link_sigue_a_entradas_v2(mesa, monkeypatch, reloj, mensajes):
    """Revisión 12/12 (Codex 🔴, invertida): era la «diferencia declarada 1». Una foto REENVIADA cuyo epígrafe (de otra persona)
    empieza con «Jefe» y trae un link NO es una orden de Leo: la toma entradas v2 como un reenviado con links, con la bandera
    apagada y prendida (antes de B1.6, su handler estaba registrado antes que el del Jefe). Un texto reenviado así (con algo
    más que el link) ya iba al Jefe antes de B1.6 (entradas v2 no toma los «Jefe, …») y sigue igual."""
    vistos = _enrutar_de_mentira(monkeypatch)
    mesa.preparar()
    dueno = mesa.pasar({"photo": True, "caption": "Jefe, mirá " + URL, "reenviado": True}, "nada", entrar=True)[0]
    # entradas v2 enrutó sus links (vistos = 1) y el Jefe no la tomó; prendida, el que la recibe es el despachador de fotos
    assert len(vistos) == 1 and dueno != "jefe"
    assert dueno == ("sin espía: mensajes_bot.despachar_foto" if mensajes else "sin espía: entradas_v2.h_reenviado_con_caption")
    # la misma foto, propia (no reenviada), sí es para el Jefe con la bandera prendida
    if mensajes:
        assert mesa.pasar({"photo": True, "caption": "Jefe, mirá " + URL}, "nada", entrar=True)[0] == "jefe"
    # vuelta 2: reenviada con «Jefe, …» SIN link, entradas v2 no la toma (pide links): va al Jefe, como antes de B1.6
    assert mesa.pasar({"photo": True, "caption": "Jefe, mirá esto", "reenviado": True}, "nada", entrar=True)[0] == "jefe"
    # el texto reenviado con «Jefe, …» y un link ya iba al Jefe antes de B1.6, y sigue igual
    assert mesa.pasar({"text": "Jefe, mirá lo que me pasaron recién " + URL, "reenviado": True}, "nada", entrar=True)[0] == "jefe"


def test_b16_foto_reenviada_con_jefe_y_link_con_entradas_v2_apagada_va_al_jefe_como_antes(mesa, monkeypatch, reloj, mensajes):
    """Vuelta 2 de la revisión 12/12: con ENTRADAS_V2 apagada nadie toma los reenvíos con links, así que una foto reenviada con
    «Jefe, mirá <link>» iba al Jefe antes de B1.6, y sigue yendo, con B1_MENSAJES apagada y prendida."""
    monkeypatch.setenv("ENTRADAS_V2", "0")
    mesa.preparar()
    assert mesa.pasar({"photo": True, "caption": "Jefe, mirá " + URL, "reenviado": True}, "nada", entrar=True)[0] == "jefe"


def test_b16_sin_mensajes_bot_main_registra_el_camino_de_antes_aunque_la_bandera_este_prendida(main, monkeypatch, reloj):
    """Vuelta 2 de la revisión 12/12: si mensajes_bot no cargó (_mb None), main() registra los handlers de antes (handle_link
    como MessageHandler) y ningún despachador, aunque B1_MENSAJES esté prendida."""
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    monkeypatch.setattr(main, "_mb", None)
    monkeypatch.setattr(main, "_mb_falla", "ImportError('prueba')")
    app = armar(main, monkeypatch)
    assert not _despachadores(app)
    assert any(isinstance(h, MessageHandler) and h.callback is main.handle_link for h in app.handlers.get(0, []))


def test_b16_diferencia_declarada_2_set_frases_base_en_una_foto_que_otro_handler_cedia(mesa, main, monkeypatch, reloj,
                                                                                      mensajes):
    """Una foto con epígrafe «/set_frases_base…» que además contesta a un mensaje del Jefe (o reenviada con un link), en pausa
    o con una foto pedida: antes la tomaba el handler del Jefe (o el del reenviado), que la cedía a SU fallback
    (handle_photo_message); ahora la pausa y la pregunta abierta van al camino de siempre de la foto, que mira primero
    /set_frases_base."""
    mesa.preparar()
    al_jefe = {"photo": True, "caption": "/set_frases_base", "reply_jefe": True}
    reenviada = {"photo": True, "caption": "/set_frases_base " + URL, "reenviado": True}
    ahora = "set_frases_base" if mensajes else "foto"
    assert [mesa.pasar(al_jefe, "solo_foto")[0], mesa.pasar(reenviada, "solo_foto")[0]] == [ahora, ahora]
    monkeypatch.setattr(main, "BOT_PAUSED", True)
    assert [mesa.pasar(al_jefe, "nada")[0], mesa.pasar(reenviada, "nada")[0]] == [ahora, ahora]


# ── T4 y T5 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

EDITADOS = {"comando": {"text": "/briefing"}, "texto": {"text": "Mañana miramos el dólar"}, "link": {"text": URL},
            "foto_jefe": ENTRADAS["foto_jefe"], "foto_set_frases_base": {"photo": True, "caption": "/set_frases_base"},
            "voz": {"voice": True}, "pdf": {"document": True}, "video": {"video": True}}


@pytest.mark.parametrize("e", list(EDITADOS.values()), ids=list(EDITADOS))
def test_b16_t4_ningun_handler_toma_un_mensaje_editado(main, monkeypatch, e):
    """Prendida, un mensaje editado lo toma la guarda (lo primero del grupo 0), que no hace nada. Los grupos -2 (registro) y
    -1 (_solo_admin) lo siguen viendo. Sin editar, la guarda no lo toma."""
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    app = armar(main, monkeypatch)
    h = atiende(app, update_real(e, editado=True))
    assert h is app.handlers[0][0] and h.callback is mensajes_bot.ignorar_editado
    assert run(h.callback(NS(), NS())) is None
    assert atiende(app, update_real(e, editado=True), grupo=-1) is not None
    assert atiende(app, update_real(e)).callback is not mensajes_bot.ignorar_editado


def test_b16_t4_apagada_un_editado_sigue_como_antes(main, monkeypatch):
    app = armar(main, monkeypatch)
    assert quien(atiende(app, update_real({"photo": True}, editado=True))) == "main.handle_photo_message"
    assert quien(atiende(app, update_real({"text": "/briefing"}, editado=True))) == "main.cmd_briefing"


@pytest.mark.parametrize("ud", [{}, {"awaiting_brief_title_for": 101}], ids=["sin_pregunta", "titulo_abierto"])
def test_b16_t5_un_comando_que_no_existe_contesta_una_linea(main, monkeypatch, ud):
    """Lo contesta el despachador de texto antes de mirar nada (tampoco se lo come una pregunta abierta)."""
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    app = armar(main, monkeypatch)
    h = atiende(app, update_real({"text": "/comando_que_no_existe algo"}))
    assert quien(h) == "mensajes_bot.despachar_texto"
    enviados = []
    msg = _Msg({"text": "/comando_que_no_existe algo"}, enviados)
    msg.entities = (MessageEntity(MessageEntity.BOT_COMMAND, 0, len("/comando_que_no_existe")),)
    run(h.callback(NS(message=msg, effective_message=msg), NS(user_data=dict(ud), chat_data={})))
    assert enviados == ["No conozco /comando_que_no_existe — /comandos"]


def test_b16_t5_no_le_roba_a_ningun_comando(main, monkeypatch):
    """Cada comando registrado (los de main.py, /nota y /propio de MENU_V2, /cancelar, los de los satélites: /agenda,
    /guardados, /jefe, /criterios) lo sigue tomando su CommandHandler: solo, con algo atrás y con «@bot»."""
    apagada = sorted({c for h in armar(main, monkeypatch).handlers[0] if isinstance(h, CommandHandler) for c in h.commands})
    poner(monkeypatch, mensajes_bot.BANDERA, "1")
    app = armar(main, monkeypatch)
    comandos = sorted({c for h in app.handlers[0] if isinstance(h, CommandHandler) for c in h.commands})
    assert comandos == apagada
    assert {"nota", "propio", "cancelar", "agenda", "guardados", "jefe", "criterios", "comandos", "set_frases_base"} <= \
        set(comandos)
    for c in comandos:
        for texto in ("/" + c, "/%s algo" % c, "/%s@bot_de_prueba" % c):
            h = atiende(app, update_real({"text": texto}))
            assert isinstance(h, CommandHandler) and c in h.commands, texto


def test_b16_t5_solo_un_comando_de_verdad_es_un_comando():
    """Como filters.COMMAND: una entidad bot_command en la posición 0. Un «/» suelto o un comando más adelante no lo son."""
    def m(texto, ents):
        return NS(text=texto, entities=ents)
    cmd = MessageEntity(MessageEntity.BOT_COMMAND, 0, 4)
    assert mensajes_bot.comando(m("/xyz algo", (cmd,))) == "/xyz"
    assert mensajes_bot.comando(m("/ algo", ())) is None
    assert mensajes_bot.comando(m("mirá /xyz", (MessageEntity(MessageEntity.BOT_COMMAND, 5, 4),))) is None
    assert mensajes_bot.comando(NS(text=None)) is None


def test_b16_si_mensajes_bot_no_carga_el_bot_importa_igual_sin_despachador():
    """Revisión 12/12 (Codex 🔴, invertida): mensajes_bot importa agenda_reunion_bot arriba de todo. Antes de B1.6 esa
    reunión se importaba dentro de un try en main(): si fallaba, el bot arrancaba igual. Ahora también: main.py carga sin
    despachador (_mb None, la falla anotada) y, con B1_MENSAJES prendida o apagada, los mensajes van por el camino de antes."""
    import subprocess
    import sys
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = ("import sys; sys.modules['agenda_reunion_bot'] = None\n"      # None en sys.modules: el import lanza ImportError
              "import main\n"
              "print('MB', main._mb is None, 'agenda_reunion_bot' in (main._mb_falla or ''))\n")
    env = dict(os.environ, TELEGRAM_TOKEN="falso", WP_USER="falso", WP_PASS="falso", B1_MENSAJES="1")
    env.pop("HARNESS_DIR", None)
    p = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, cwd=raiz, timeout=120)
    assert p.returncode == 0, p.stderr[-1500:]
    assert "MB True True" in p.stdout, p.stdout[-500:]


# ══ 14: B1.7, el cierre: las cuatro banderas, fijas ═════════════════════════════════════════════════════════════════════════
# B1_ESPERAS, B1_BOTONES, B1_ESPERAS_2 y B1_DIRIGIDO ya no se leen. Lo que hacían prendidas es lo que el bot hace siempre (las
# secciones de arriba, que corren sin ponerlas); acá, que ponerlas en el entorno (en 0 o en 1) no cambia nada.

def test_b17_el_codigo_del_bot_ya_no_nombra_las_banderas_fijas():
    """Ningún .py del bot tiene el nombre de una de las cuatro como texto (lo que se le pasaría a comandos_menu.bandera() o a
    os.environ): solo quedan en los comentarios que cuentan la historia. B1_MENSAJES sigue (su semana termina después)."""
    nombres = {}
    for ruta in sorted(glob.glob(os.path.join(RAIZ_BOT, "*.py"))):
        with open(ruta, encoding="utf-8") as f:
            for lit in _literales(ast.parse(f.read())):
                nombres.setdefault(lit, []).append(os.path.basename(ruta))
    assert {k: nombres[k] for k in B1_FIJAS if k in nombres} == {}
    assert nombres["B1_MENSAJES"] == ["mensajes_bot.py"] and mensajes_bot.BANDERA == "B1_MENSAJES"
    viejos = ("BANDERA", "BANDERA_2", "BANDERA_3", "activo", "activo_2", "dirigido", "aviso_al_arrancar", "RETIRADOS")
    assert [(m.__name__, n) for m in (esperas_bot, RBT) for n in viejos if hasattr(m, n)] == []
    assert "cancelar" not in __import__("comandos_menu").SOLO_CON_BANDERA         # /cancelar, en la ayuda siempre


ENTORNOS_B17 = [pytest.param({k: "0"}, id=k + "=0") for k in B1_FIJAS] + [
    pytest.param(dict.fromkeys(B1_FIJAS, "0"), id="las_cuatro=0"),
    pytest.param(dict.fromkeys(B1_FIJAS, "1"), id="las_cuatro=1")]


@pytest.mark.parametrize("entorno", ENTORNOS_B17)
def test_b17_con_una_bandera_fija_en_el_entorno_el_registro_es_el_mismo_y_el_bot_no_dice_nada(main, monkeypatch, caplog,
                                                                                             entorno):
    """El registro de handlers, el de siempre (tests/ruteo_b1_esperado.txt), y ninguna línea del arranque nombra una bandera
    (antes, B1_DIRIGIDO sin B1_ESPERAS_2 dejaba un aviso)."""
    for k, v in entorno.items():
        monkeypatch.setenv(k, v)
    with caplog.at_level(logging.INFO):
        app = armar(main, monkeypatch)
    assert _registro(app) == _secciones()["registro"]
    assert not [r.getMessage() for r in caplog.records if "B1_" in r.getMessage()]


@pytest.mark.parametrize("entorno", ENTORNOS_B17)
def test_b17_poner_una_bandera_fija_en_el_entorno_no_cambia_nada(mesa, main, monkeypatch, reloj, entorno):
    """Con B1_BOTONES=0 (o cualquiera de las cuatro, o las cuatro, en 0 o en 1) en el entorno: la misma tabla de botones y la
    misma matriz; el botón sin dueño contesta «Ese botón ya no hace nada» (P4), la última pregunta gana (P1), la pregunta
    vieja vence y avisa (P2), lo dirigido no se lo come la pregunta abierta (P3 a) y /cancelar contesta y está en la ayuda."""
    for k, v in entorno.items():
        monkeypatch.setenv(k, v)
    _harness_de_mentira(monkeypatch, main)
    mesa.preparar()
    assert tabla_botones(mesa.app, _fuente_main()) == _secciones()["botones"]
    assert _matriz(mesa, entrar=True) == MATRIZ
    q = _tocar(main.handle_button, "zz_b1_sin_dueno:1")                                           # P4
    assert (q.editado, q.borrado, q.respuestas) == ([], [], [(RBT.ALERTA, True)])
    ud, tg = {}, _bot_con_anclas()
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "h_edit_ajustar:7:0", ctx, mensaje=77)
    reloj.pasar(3)
    _tocar_de_verdad(main, mesa.app, "h_cur_title:202", ctx, mensaje=88)
    assert "awaiting_ajuste" not in ud and esperas_bot.que_toma(ud) == "awaiting_brief_title_for"      # P1
    assert mesa.pasar("jefe", "nada", user_data=ud, entrar=True)[0] == "jefe"                          # P3 a
    assert esperas_bot.que_toma(ud) == "awaiting_brief_title_for"
    enviados = []
    _un_toque(ud, lambda: esperas_bot.cmd_cancelar(NS(message=_Msg({"text": "/cancelar"}, enviados)), NS(user_data=ud)),
              e={"text": "/cancelar"})
    assert enviados == ["✖️ Listo, cerré lo que te había pedido (el título de la nota #202)."]
    assert esperas_bot.que_toma(ud) is None and "/cancelar" in __import__("comandos_menu").texto_ayuda()
    ud = {"enc": {"pregunta": "¿Sube el dólar?", "opciones": ["Sí", "No"]}}
    ctx = NS(user_data=ud, chat_data={}, bot=tg, args=[], application=NS())
    _tocar_de_verdad(main, mesa.app, "enc_sched", ctx, mensaje=77)
    reloj.pasar(31)
    assert mesa.pasar("link", "nada", user_data=ud, entrar=True)[:2] == ("link", [AVISO % "la hora de la encuesta"])  # P2
