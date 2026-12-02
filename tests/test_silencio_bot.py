# -*- coding: utf-8 -*-
"""Silencio real en el bot (Jefe v3, etapa 3a; Leo, 26/11/2026: «silenciá el bot»). registro_tg_bot.RequestConRegistro con
python-telegram-bot 21.6 de verdad y sin red (httpx.MockTransport). Qué se prueba:
  · con_cambios (la API interna de PTB, aislada): arma un RequestData nuevo con los cambios, con y sin archivos, sin tocar el original
  · INVERSIÓN: con JEFE_SILENCIO en 0 el pedido que sale es byte a byte el de siempre
  · la ventana de 60 s: lo que responde a Leo va sin sonido; pasada la ventana, como hoy; una edición, como hoy
  · lo que siempre suena (core/entrega.siempre_sonido) va con sonido y con «🔴 IMPORTANTE»
  · un harness viejo (sin core/silencio.puerta_bot) o sin harness: como hoy
  · si Telegram rechaza con un 400 lo cambiado, sale el original
Las que usan el harness corren contra la copia de la rama jefe-silencio si está al lado (si no, se saltean). Tokens e ids de
prueba: el repo es público."""
import asyncio
import json
import os
import sys
import time
import types

import httpx
import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAIZ_H = os.environ.get("HARNESS_DIR_PRUEBA_SILENCIO") or os.path.join(os.path.dirname(RAIZ_BOT), "jefe-silencio")
sys.path.insert(0, RAIZ_BOT)
import registro_tg_bot as R  # noqa: E402
from telegram import Bot, InputFile  # noqa: E402
from telegram.request import RequestData  # noqa: E402
from telegram.request._requestparameter import RequestParameter  # noqa: E402

TOKEN = "123456789:AAFakeTokenParaPruebas_abcdefghijklmnop"
ADMIN = 111
HAY_HARNESS = os.path.exists(os.path.join(RAIZ_H, "core", "silencio.py"))


# ── con_cambios: la API interna de PTB, aislada ───────────────────────────────────────────────────────────────────────

def _rd(**kw):
    return RequestData([RequestParameter.from_input(k, v) for k, v in kw.items()])


def test_con_cambios_arma_uno_nuevo_y_no_toca_el_original():
    rd = _rd(chat_id=ADMIN, text="hola", parse_mode="HTML", disable_notification=None)
    antes = (rd.parameters, rd.json_parameters)
    n = R.con_cambios(rd, {"disable_notification": True})
    assert n is not rd and (rd.parameters, rd.json_parameters) == antes
    assert n.parameters == dict(antes[0], disable_notification=True)
    assert n.json_parameters["disable_notification"] == "true" and json.loads(n.json_payload)["text"] == "hola"
    n = R.con_cambios(rd, {"text": "🔴 IMPORTANTE\n\nhola"})
    assert n.parameters["text"] == "🔴 IMPORTANTE\n\nhola" and n.parameters["chat_id"] == ADMIN
    assert R.con_cambios(rd, {}) is None and R.con_cambios(None, {"x": 1}) is None


def test_con_cambios_con_archivos_sigue_siendo_multipart():
    rd = _rd(chat_id=ADMIN, caption="foto", photo=InputFile(b"\x89PNG", filename="a.png"))
    assert rd.contains_files
    n = R.con_cambios(rd, {"caption": "🔴 IMPORTANTE\n\nfoto"})
    assert n.contains_files and n.parameters["caption"] == "🔴 IMPORTANTE\n\nfoto"
    assert set(n.multipart_data) == set(rd.multipart_data)


def test_con_cambios_si_la_api_interna_cambia_devuelve_none(monkeypatch):
    import telegram.request
    monkeypatch.setattr(telegram.request, "RequestData", lambda params: types.SimpleNamespace(parameters={}, contains_files=False))
    assert R.con_cambios(_rd(chat_id=ADMIN, text="x"), {"disable_notification": True}) is None


# ── con PTB y el harness ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def harness(tmp_path, monkeypatch):
    if not HAY_HARNESS:
        pytest.skip("no está la copia del harness con core/silencio.py (rama jefe-silencio)")
    monkeypatch.setattr(R, "HARNESS_DIR", RAIZ_H)
    monkeypatch.syspath_prepend(RAIZ_H)
    for k in [k for k in sys.modules if k in ("core", "config", "agents", "tg_api", "tg_notify", "log_filtro")
              or k.startswith(("core.", "agents."))]:
        monkeypatch.delitem(sys.modules, k)          # otra prueba pudo cargar el core de otra copia del harness
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "h.db"))
    monkeypatch.setenv("GUARDIA", "1")
    monkeypatch.setenv("JEFE_SILENCIO", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-no-real")
    tr = R._registro()
    assert tr is not None
    import config
    monkeypatch.setattr(config, "TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setattr(config, "ADMIN_CHAT_ID", ADMIN)
    monkeypatch.setattr(tr, "HILO", False)
    tr._cola.clear()
    from core import silencio
    silencio.reiniciar()
    return tr, silencio


def _mandar(llamadas, respuestas=None):
    """Corre `llamadas` (async fn(bot)) con un Bot de PTB 21.6 sobre MockTransport; devuelve [(metodo, cuerpo JSON o form)]."""
    vistos, resp = [], list(respuestas or [])

    def tg(request):
        m = str(request.url.path).rsplit("/", 1)[-1]
        if m == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 123456789, "is_bot": True, "first_name": "ME",
                                                                    "username": "me_bot"}})
        cuerpo = request.content.decode("utf-8", "replace")
        vistos.append((m, cuerpo))
        r = resp.pop(0) if resp else 200
        if r == "caida":
            raise httpx.ConnectError("prueba: sin red")
        if r == 400:
            return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad Request: prueba"})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5, "date": 0, "chat": {"id": ADMIN, "type": "private"},
                                                                "text": "x"}})

    async def correr():
        req = R.request()
        req._client = httpx.AsyncClient(transport=httpx.MockTransport(tg))
        bot = Bot(TOKEN, request=req, get_updates_request=R.HTTPXRequest())
        await bot.initialize()
        try:
            await llamadas(bot)
        finally:
            await bot.shutdown()
    asyncio.run(correr())
    return vistos


def _json(cuerpo):
    """Los parámetros del pedido (PTB los manda como formulario urlencoded): {nombre: valor}, con «true» → True."""
    from urllib.parse import parse_qsl
    d = dict(parse_qsl(cuerpo, keep_blank_values=True))
    return {k: (True if v == "true" else v) for k, v in d.items()}


async def _dos(bot):
    await bot.send_message(chat_id=ADMIN, text="✅ <b>Listo</b>: la nota entró a la cola", parse_mode="HTML")
    await bot.send_message(chat_id=ADMIN, text="🔴 el token de LinkedIn está vencido")
    await bot.edit_message_text(chat_id=ADMIN, message_id=3, text="✅ editado")


def test_inversion_con_la_bandera_en_0_sale_byte_a_byte_igual(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 5)
    monkeypatch.setenv("JEFE_SILENCIO", "0")
    apagada = _mandar(_dos)
    monkeypatch.setattr(R, "_cambiado", lambda url, rd, *a: rd)           # el bot de hoy, sin la puerta
    hoy = _mandar(_dos)
    assert apagada == hoy and len(hoy) == 3
    assert not any("disable_notification" in c or "IMPORTANTE" in c for _m, c in hoy)


def test_dentro_de_60s_lo_que_responde_a_leo_va_sin_sonido_y_lo_urgente_con_rotulo(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 10)
    (m1, c1), (m2, c2), (m3, c3) = _mandar(_dos)
    j1, j2, j3 = _json(c1), _json(c2), _json(c3)
    assert j1["disable_notification"] is True and j1["text"] == "✅ <b>Listo</b>: la nota entró a la cola"
    assert "disable_notification" not in j2 and j2["text"] == "🔴 IMPORTANTE\n\n🔴 el token de LinkedIn está vencido"
    assert m3 == "editMessageText" and "disable_notification" not in j3 and j3["text"] == "✅ editado"


def test_fuera_de_la_ventana_como_hoy(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 120)
    vistos = _mandar(_dos)
    assert not any("disable_notification" in c or "IMPORTANTE" in c for _m, c in vistos)
    monkeypatch.setattr(tr, "ultimo_leo", None)
    vistos = _mandar(_dos)
    assert not any("disable_notification" in c or "IMPORTANTE" in c for _m, c in vistos)


def test_una_foto_que_responde_a_leo_va_sin_sonido(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 3)

    async def foto(bot):
        await bot.send_photo(chat_id=ADMIN, photo=InputFile(b"\x89PNG", filename="a.png"), caption="✅ placa lista")
    ((m, cuerpo),) = _mandar(foto)
    assert m == "sendPhoto" and 'name="disable_notification"' in cuerpo and "true" in cuerpo.split('name="disable_notification"')[1][:40]


def test_el_400_de_lo_cambiado_manda_el_original(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 3)

    async def uno(bot):
        await bot.send_message(chat_id=ADMIN, text="✅ listo")
    vistos = _mandar(uno, respuestas=[400])
    assert len(vistos) == 2
    assert _json(vistos[0][1])["disable_notification"] is True and "disable_notification" not in _json(vistos[1][1])


def test_un_harness_viejo_o_ninguno_sale_como_hoy(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", time.time() - 3)
    with monkeypatch.context() as m:
        m.setattr(R, "_cambiado", lambda url, rd, *a: rd)                                  # el bot de hoy
        hoy = _mandar(_dos)
    import core
    viejo = types.ModuleType("core.silencio")                                         # un harness viejo: sin puerta_bot
    with monkeypatch.context() as m:
        m.setitem(sys.modules, "core.silencio", viejo)
        m.setattr(core, "silencio", viejo, raising=False)
        assert R._silencio() is None
        assert _mandar(_dos) == hoy
    with monkeypatch.context() as m:                                                   # sin harness
        m.setattr(R, "_registro", lambda: None)
        assert R._silencio() is None
        assert _mandar(_dos) == hoy


def test_la_ventana_es_por_chat_solo_el_privado_de_leo(harness, monkeypatch):
    """Solo cuenta lo que Leo hizo en SU chat privado (ADMIN_CHAT_ID), y solo se calla lo que va a ese mismo chat."""
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", None)
    tr.anotar_entrante("callback", chat_id=999, prefijo="h_cur_ok")                  # un grupo u otro chat: no abre la ventana
    assert not any("disable_notification" in c for _m, c in _mandar(_dos))
    tr.anotar_entrante("callback", chat_id=ADMIN, prefijo="h_cur_ok")                # en su chat: sí
    vistos = _mandar(_dos)
    assert _json(vistos[0][1]).get("disable_notification") is True

    async def a_otro(bot):
        await bot.send_message(chat_id=999, text="✅ listo")
    assert not any("disable_notification" in c for _m, c in _mandar(a_otro))         # a otro chat: como hoy


# ── 2/12/2026 (Leo: «huecos»): alert_admin_sync pasa por la puerta (puerta_post) ─────────────────────────────────────────

URL_POST = "https://api.telegram.org/bot%s/sendMessage" % TOKEN


def _alert_admin_sync(respuestas=()):
    """La alert_admin_sync REAL de main.py (sacada del fuente con ast), con requests de mentira: devuelve (función, posts)."""
    import ast
    src = open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8").read()
    nodo = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "alert_admin_sync")
    posts, resp = [], list(respuestas)

    class _Resp:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {"ok": self.status_code == 200, "result": {"message_id": 9}}

    def post(url, json=None, timeout=None):
        posts.append(dict(json))
        return _Resp(resp.pop(0) if resp else 200)

    ns = {"ADMIN_CHAT_ID": str(ADMIN), "TELEGRAM_TOKEN": TOKEN, "requests": types.SimpleNamespace(post=post), "_rtg": R,
          "logger": types.SimpleNamespace(warning=lambda *a: None, error=lambda *a: None)}
    exec(compile(ast.Module(body=[nodo], type_ignores=[]), "main.py", "exec"), ns)
    return ns["alert_admin_sync"], posts


def test_huecos_puerta_post_con_rojo(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    urg = {"chat_id": ADMIN, "text": "🚨 *ALERTA*\n\n⚠️ *OpenAI sin crédito*\nRecargar", "parse_mode": "Markdown"}
    nota = {}
    q = R.puerta_post(URL_POST, urg, nota)
    R.confirmar_post(nota, True)                                                           # Telegram lo aceptó: cuenta
    assert q is not urg and q["text"] == "🔴 IMPORTANTE\n\n" + urg["text"] and "disable_notification" not in q
    assert urg["text"].startswith("🚨")                                                  # no toca el del llamador
    q = R.puerta_post(URL_POST, urg)                                                       # la misma, dentro de la hora
    assert q["disable_notification"] is True and q["text"].startswith("🔴 IMPORTANTE")
    nada = {"chat_id": ADMIN, "text": "🚨 *ALERTA*\n\n⚠️ *Twitter rate limit alcanzado*\nEsperá 15-30 min", "parse_mode": "Markdown"}
    q = R.puerta_post(URL_POST, nada)
    assert q["disable_notification"] is True and "IMPORTANTE" not in q["text"]          # no es para atender: muda
    assert R.puerta_post(URL_POST, dict(urg, chat_id=999)) == dict(urg, chat_id=999)    # otro chat: igual
    otro = "https://api.telegram.org/bot987654321:OtroTokenDeOtroBot_abcdefghijklmn/sendMessage"
    assert R.puerta_post(otro, urg) is urg                                                 # otro bot: el mismo
    assert R.puerta_post(URL_POST, "no es un dict") == "no es un dict"


def test_huecos_puerta_post_apagada_o_sin_harness_es_el_mismo(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setattr(tr, "ultimo_leo", None)
    p = {"chat_id": ADMIN, "text": "🚨 *ALERTA*\n\nalgo"}
    monkeypatch.delenv("SILENCIO_ROJO", raising=False)
    assert R.puerta_post(URL_POST, p) is p                                                 # sin rojo y fuera de la ventana
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setenv("JEFE_SILENCIO", "0")
    assert R.puerta_post(URL_POST, p) is p
    monkeypatch.setenv("JEFE_SILENCIO", "1")
    monkeypatch.setattr(R, "_silencio", lambda: None)                                      # harness viejo o ninguno
    assert R.puerta_post(URL_POST, p) is p


def test_huecos_alert_admin_sync_real_pasa_por_la_puerta_y_el_400_manda_el_original(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    anotados = []
    monkeypatch.setattr(R, "anotar_post", lambda url, payload, respuesta=None, error=None: anotados.append(payload))
    fn, posts = _alert_admin_sync()
    fn("⚠️ *OpenAI sin crédito*\nRecargar")
    assert len(posts) == 1 and posts[0]["text"] == "🔴 IMPORTANTE\n\n🚨 *ALERTA*\n\n⚠️ *OpenAI sin crédito*\nRecargar"
    assert anotados == posts                                                               # se anota lo que salió
    fn, posts = _alert_admin_sync(respuestas=[400])
    anotados.clear()
    fn("⚠️ *Twitter rate limit alcanzado*\nEsperá")
    assert posts[0]["disable_notification"] is True and "disable_notification" not in posts[1]
    assert posts[1]["text"] == "🚨 *ALERTA*\n\n⚠️ *Twitter rate limit alcanzado*\nEsperá" and anotados == [posts[1]]


def test_huecos_alert_admin_sync_sin_registro_sale_como_antes(monkeypatch):
    """Sin el registro (registro_tg_bot no cargó): el mismo payload de siempre, un solo post."""
    fn, posts = _alert_admin_sync()
    fn.__globals__["_rtg"] = None
    fn("hola")
    assert posts == [{"chat_id": ADMIN, "text": "🚨 *ALERTA*\n\nhola", "parse_mode": "Markdown"}]


# ── revisión 1 (2/12): todas las alertas reales de main.py con el rojo; el tope cuenta solo lo que salió ─────────────────

MUDAS_A_PROPOSITO = ("Twitter rate limit",)          # no hay nada que hacer: esperar (sale sin sonido)


def _textos_de_alertas():
    """Los textos de cada alert_admin_throttled(...) de main.py, como saldrían (las partes con variables quedan en «7»)."""
    import ast
    src = open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8").read()
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "alert_admin_throttled" and len(n.args) >= 2:
            a = n.args[1]
            if isinstance(a, ast.Constant):
                out.append(a.value)
            elif isinstance(a, ast.JoinedStr):
                out.append("".join(v.value if isinstance(v, ast.Constant) else "7" for v in a.values))
            else:
                raise AssertionError("una alerta con un texto que la prueba no sabe leer: línea %d" % n.lineno)
    return out


def test_rev1_todas_las_alertas_del_bot_suenan_con_rojo_salvo_las_mudas_a_proposito(harness, monkeypatch):
    """Revisión 1 (🔴): «OpenAI auth falló» salía mudo y sin rojo (la regla no conocía sus palabras). Cada alerta real de main.py
    pasa por alert_admin_sync y la puerta: las que piden algo de Leo suenan con el rojo; una alerta nueva que la regla no reconoce
    hace fallar esta prueba (o se suma a MUDAS_A_PROPOSITO, con su porqué)."""
    tr, s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    textos = _textos_de_alertas()
    assert len(textos) >= 6
    for texto in textos:
        s.reiniciar()
        fn, posts = _alert_admin_sync()
        fn(texto)
        pl = posts[0]
        muda = any(x in texto for x in MUDAS_A_PROPOSITO)
        if muda:
            assert pl.get("disable_notification") is True and "IMPORTANTE" not in pl["text"], texto
        else:
            assert "disable_notification" not in pl and pl["text"].startswith("🔴 IMPORTANTE\n\n🚨"), texto


def test_rev1_alert_admin_sync_si_no_salio_la_siguiente_vuelve_a_sonar(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    fn, posts = _alert_admin_sync(respuestas=[502, 200, 200])
    for _ in range(3):
        fn("⚠️ *OpenAI sin crédito*\nRecargar")
    assert "disable_notification" not in posts[0]                     # sonó, pero Telegram dio 502: no cuenta
    assert "disable_notification" not in posts[1]                     # vuelve a sonar
    assert posts[2]["disable_notification"] is True and posts[2]["text"].startswith("🔴 IMPORTANTE")   # ahora sí, el tope


async def _tres_solo_leo(bot):
    from telegram.error import NetworkError
    for _ in range(3):
        try:
            await bot.send_message(chat_id=ADMIN, text="🔴 el token de LinkedIn está vencido")
        except NetworkError:
            pass


def test_rev1_ptb_si_no_salio_la_siguiente_vuelve_a_sonar(harness, monkeypatch):
    tr, _s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    vistos = _mandar(_tres_solo_leo, respuestas=["caida", 200, 200])
    js = [_json(c) for _m, c in vistos]
    assert len(js) >= 3
    assert "disable_notification" not in js[0] and "disable_notification" not in js[1]   # la caída no cuenta: suena otra vez
    assert js[-1]["disable_notification"] is True and js[-1]["text"].startswith("🔴 IMPORTANTE")


def test_rev1_con_un_harness_sin_nota_la_puerta_sigue(harness, monkeypatch):
    """Un harness anterior (puerta_bot sin `nota`) no apaga la puerta del bot."""
    tr, s = harness
    monkeypatch.setenv("SILENCIO_ROJO", "1")
    monkeypatch.setattr(tr, "ultimo_leo", None)
    vieja = s.puerta_bot
    monkeypatch.setattr(s, "puerta_bot", lambda metodo, token, params, ahora=None: vieja(metodo, token, params, ahora))
    q = R.puerta_post(URL_POST, {"chat_id": ADMIN, "text": "📝 un dato"}, {})
    assert q["disable_notification"] is True

