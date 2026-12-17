# -*- coding: utf-8 -*-
"""B4.1 (17/12/2026): la red de pruebas de la tarjeta del briefing y de la cola, SIN cambiar conducta (como B1.0).

Dos partes:
  1. Las divergencias D1 a D12 entre las dos copias de la edición de una nota (briefing = h_cur_*, cola = h_cola_*). Cada una es
     una prueba que dice lo que DEBERÍA pasar y falla hoy por una aserción: `xfail(strict=True, raises=AssertionError)`. El día
     que una se arregle, strict la vuelve roja y se le saca la marca. Se prueban sin red: handle_button de verdad con un broker,
     un notas_harness.cambiar y un Telegram de mentira (nada de la copia del harness, así que corre también en el CI del bot).
  2. Que ningún handler h_cur_* / h_cola_* quede sin un botón que lo emita (ni siquiera de rebote, desde otro handler que
     tampoco se alcanza). Los emisores del harness van fijos en tests/ruteo_b1_botones.py (HARNESS).
"""
import ast
import asyncio
import inspect
import json
import os
import re
import sys
import types

import pytest

RAIZ_BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_BOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ruteo_b1_botones as RB  # noqa: E402

NS = types.SimpleNamespace
CHAT = USUARIO = 1000001      # inventados


def _run(coro):
    return asyncio.run(coro)


def _xf(n, motivo):
    """Falla HOY por una aserción (no por un error de la prueba). El día que pase, strict la vuelve roja: se saca la marca."""
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="D%d: %s" % (n, motivo))


@pytest.fixture
def main(monkeypatch):
    for k in ("TELEGRAM_TOKEN", "WP_USER", "WP_PASS"):
        monkeypatch.setenv(k, "falso")
    for k in ("PAUSA_GENERAL", "HARNESS_DIR", "NOTAS_HARNESS", "NOTAS_HARNESS_2"):
        monkeypatch.delenv(k, raising=False)
    import main as m
    monkeypatch.setattr(m, "BOT_PAUSED", False)
    monkeypatch.setattr(m, "ADMIN_CHAT_ID", str(CHAT))
    return m


# ── un broker, un notas_harness.cambiar y un Telegram de mentira ─────────────────────────────────────────────────────────

class _Broker:
    """Lo que handle_button le pide al broker del harness en las ramas de acá; anota cada escritura."""

    def __init__(self, job, pesos=None):
        self.job, self.pesos, self.llamadas = job, dict(pesos or {}), []

    def get_job(self, job_id):
        return self.job

    def set_cola_suggestion(self, job_id, **kw):
        self.llamadas.append(("sugerencia", kw))

    def update_stage(self, job_id, etapa, *a, **k):
        self.llamadas.append(("etapa", etapa))

    def update_keyword_weight(self, kw, delta):
        self.pesos[kw] = self.pesos.get(kw, 0.0) + delta
        self.llamadas.append(("peso", kw, delta))

    def get_keyword_weight(self, kw):
        return self.pesos.get(kw, 0.0)

    def blacklist_keyword(self, kw):
        self.llamadas.append(("lista_negra", kw))


def _job(contenido=None, etapa="cola", **columnas):
    j = {"id": 1, "title": "Una nota de prueba", "hilo": 2, "source_url": "https://ejemplo.test/nota", "stage": etapa,
         "content_json": json.dumps(contenido or {}), "agent_suggestion": None, "pub_dest": None, "wp_post_id": None}
    j.update(columnas)
    return j


class _Toque:
    """Un botón tocado: lo que se contestó, lo que se editó (texto y teclado) y los mensajes nuevos."""

    def __init__(self, data, congelado=False):
        self.respuestas, self.teclados, self.textos, self.avisos = [], [], [], []
        self.escrituras = []                       # los patch que `cambiar` aplicó sobre el content
        self._congelado = congelado
        self.message = NS(chat_id=CHAT, message_id=77, delete=self._borrar, reply_text=self._reply)
        self._data = data

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, v):
        if self._congelado:                        # PTB: CallbackQuery es inmutable (AttributeError al asignar)
            raise AttributeError("Attribute `data` of class `CallbackQuery` can't be set!")
        self._data = v

    async def answer(self, texto=None, show_alert=False, **k):
        self.respuestas.append(texto)

    async def edit_message_text(self, texto, reply_markup=None, **k):
        self.textos.append(texto)
        if reply_markup:
            self.teclados.append(reply_markup)

    async def edit_message_reply_markup(self, reply_markup=None, **k):
        self.teclados.append(reply_markup)

    async def _borrar(self):
        pass

    async def _reply(self, texto, **k):
        self.avisos.append(texto)


def _tocar(main, monkeypatch, data, job, pesos=None, congelado=False):
    br = _Broker(job, pesos)
    monkeypatch.setitem(sys.modules, "broker", br)
    q = _Toque(data, congelado)

    def cambiar(job_id, *, patch=None, decidir=None, **k):
        actual = json.loads(job["content_json"] or "{}")
        cambio = patch(actual) if callable(patch) else dict(patch or {})
        q.escrituras.append(cambio)
        return {"estado": "ok", "content": {**actual, **cambio}, "wp_post_id": None, "stage": job["stage"], "title": job["title"]}
    monkeypatch.setattr(main._nh, "cambiar", cambiar)
    ctx = NS(user_data={}, chat_data={}, bot=NS())
    _run(main.handle_button(NS(callback_query=q, effective_user=NS(id=USUARIO), effective_chat=NS(id=CHAT)), ctx))
    return q, br


def _callbacks(teclado):
    return [b["callback_data"] for fila in teclado["inline_keyboard"] for b in fila]


def _textos(teclado):
    return [b["text"] for fila in teclado["inline_keyboard"] for b in fila]


# ── las 12 divergencias ──────────────────────────────────────────────────────────────────────────────────────────────────

@_xf(1, "formato por defecto: el briefing y el publicador usan «desplegable» solo en capa 1 (si no, «continua»); la cola dice "
        "«desplegable» siempre")
def test_d1_la_cola_muestra_el_formato_que_de_verdad_se_publica(main, monkeypatch):
    q, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job({}, hilo=2))      # capa 2, sin formato elegido
    assert q.teclados and "☑️ Continua" in _textos(q.teclados[-1])


@_xf(2, "apagar 📌 en la cola deja pub_dest=hoy_portada (el redactor la sigue sacando de portada)")
def test_d2_apagar_la_portada_deshace_hoy_portada(main, monkeypatch):
    j = _job({"portada": True})
    q, br = _tocar(main, monkeypatch, "h_cola_portada:1", j)
    assert q.escrituras == [{"portada": False}]
    sugerencias = [kw for tipo, kw in (x for x in br.llamadas if x[0] == "sugerencia")]
    assert sugerencias and all(s.get("pub_dest") != "hoy_portada" for s in sugerencias)


@_xf(3, "el panel de palabras clave mezcla los botones h_cur_kw_* y h_cola_kw_*: dos paneles que se pisan")
def test_d3_cada_panel_de_palabras_clave_arma_solo_sus_botones():
    import esperas_texto
    briefing = inspect.getsource(esperas_texto.awaiting_kw_for)
    cola_back = _rama(_fuente_main(), "h_cola_kw_back")
    assert "h_cola_kw_" not in briefing and "h_cur_kw_" not in cola_back


@_xf(4, "👍/👎 en la cola contestan «+0.3» fijo; el briefing dice el peso real de la palabra")
def test_d4_la_cola_dice_el_peso_real(main, monkeypatch):
    j = _job({"matched_kw": ["pymes"]})
    q, _ = _tocar(main, monkeypatch, "h_cola_kw_up:1:pymes", j, pesos={"pymes": 1.5})
    assert [r for r in q.respuestas if r and "+1.8" in r]


@_xf(5, "una palabra con «:» se corta en la cola (parts[2]); el briefing une el resto (':'.join(parts[2:]))")
def test_d5_una_palabra_con_dos_puntos_se_quita_entera(main, monkeypatch):
    kw = "ley 27.430: ganancias"
    j = _job({"matched_kw": [kw, "iva"]})
    q, _ = _tocar(main, monkeypatch, "h_cola_kw_rm:1:" + kw, j)
    assert q.escrituras == [{"matched_kw": ["iva"]}]


@_xf(6, "«Programar»: el briefing solo guarda el override y espera al ✅; la cola mueve la nota a redacción de una vez (dos modelos)")
def test_d6_programar_es_lo_mismo_en_las_dos_pantallas():
    import esperas_texto
    cola = inspect.getsource(esperas_texto.awaiting_cola_prog_for)
    briefing = inspect.getsource(esperas_texto.awaiting_brief_prog_for)
    assert ("_confirmar_cola_leo" in cola) == ("_confirmar_cola_leo" in briefing)


@_xf(7, "título: la cola actualiza el post vivo de WordPress si la nota ya salió; el briefing no, y hay una tercera entrada "
        "(«Con instrucción» que empieza con «título») con su propia copia")
def test_d7_el_titulo_se_fija_con_un_solo_camino():
    import esperas_texto
    ct = inspect.getsource(esperas_texto.awaiting_cola_title_for)
    bt = inspect.getsource(esperas_texto.awaiting_brief_title_for)
    ins = inspect.getsource(esperas_texto.awaiting_inst_for)
    assert ("update_post" in ct) == ("update_post" in bt)
    assert ins.count("fijar_titulo") == 0 or ins.count("fijar_titulo(") == bt.count("fijar_titulo(") == ct.count("fijar_titulo(")
    assert "restaurar_titulo" in bt


@_xf(8, "categorías: el briefing migra el category_id viejo y refresca la tarjeta; la cola lo pierde al tocar")
def test_d8_una_categoria_vieja_se_conserva_al_tocar_otra(main, monkeypatch):
    j = _job({"category_id": 94})
    q, _ = _tocar(main, monkeypatch, "h_cola_setcat:1:87", j)
    assert q.escrituras and sorted(q.escrituras[-1]["category_ids"]) == [87, 94]


@_xf(9, "el teclado de la tarjeta de cola está armado en 5 lugares; tocar 📌 lo repinta distinto de h_cola_back (sin «Restaurar "
        "original» con un título cambiado, sin «↩ Menú»)")
def test_d9_tocar_portada_repinta_el_mismo_teclado_que_volver(main, monkeypatch):
    cont = {"original_title": "El título de antes"}                               # título cambiado: hay «Restaurar original»
    q1, _ = _tocar(main, monkeypatch, "h_cola_back:1", _job(cont, title="El título nuevo"))
    q2, _ = _tocar(main, monkeypatch, "h_cola_portada:1", _job(cont, title="El título nuevo"))
    assert q1.teclados and q2.teclados
    assert sorted(_callbacks(q2.teclados[-1])) == sorted(_callbacks(q1.teclados[-1]))


@_xf(10, "la foto de una nota «sin imagen» (h_img_use) se sube sin mirar sin_watermark, sin guardar el original y sin hilo; la espera "
         "de foto del briefing sí")
def test_d10_la_foto_rescatada_respeta_la_marca_de_agua():
    rama = _rama_img(_fuente_main(), "h_img_use")
    assert "sin_watermark" in rama


@_xf(11, "«🚫 Descartar» de una tarjeta vieja pasa a rejected una nota que ya salió (rechaza en cualquier etapa)")
def test_d11_descartar_no_toca_una_nota_publicada(main, monkeypatch):
    q, br = _tocar(main, monkeypatch, "h_cola_discard:1", _job({}, etapa="done", wp_post_id=123))
    assert not [x for x in br.llamadas if x[0] == "etapa"]


@_xf(12, "h_cola_set:auto hace `await query.data.__class__` y `query.data = …`: con PTB (CallbackQuery inmutable) termina en "
         "«Error interno»")
def test_d12_cambiar_el_destino_a_auto_no_termina_en_error_interno(main, monkeypatch):
    q, _ = _tocar(main, monkeypatch, "h_cola_set:1:auto", _job({}), congelado=True)
    assert "Error interno" not in q.respuestas


# ── lo que leen las pruebas de arriba del código ──────────────────────────────────────────────────────────────────────────

def _fuente_main():
    with open(os.path.join(RAIZ_BOT, "main.py"), encoding="utf-8") as f:
        return f.read()


def _rama(src, accion):
    """El texto de la rama `action == "<accion>"` de handle_button, hasta la siguiente."""
    lineas = src.split("\n")
    ini = next(i for i, l in enumerate(lineas) if re.match(r'\s+(?:el)?if action == "%s"' % re.escape(accion), l))
    sangria = len(lineas[ini]) - len(lineas[ini].lstrip())
    fin = next((j for j in range(ini + 1, len(lineas))
                if lineas[j].strip() and len(lineas[j]) - len(lineas[j].lstrip()) <= sangria
                and not lineas[j].lstrip().startswith("#")), len(lineas))
    return "\n".join(lineas[ini:fin])


def _rama_img(src, accion):
    """El texto de la rama `action_img == "<accion>"` (la foto de las notas sin imagen), hasta donde baja la sangría."""
    lineas = src.split("\n")
    ini = next(i for i, l in enumerate(lineas) if re.match(r'\s+elif action_img == "%s"' % re.escape(accion), l))
    sangria = len(lineas[ini]) - len(lineas[ini].lstrip())
    fin = next((j for j in range(ini + 1, len(lineas))
                if lineas[j].strip() and len(lineas[j]) - len(lineas[j].lstrip()) <= sangria
                and not lineas[j].lstrip().startswith("#")), len(lineas))
    return "\n".join(lineas[ini:fin])


# ── ningún handler sin un botón que lo emita ─────────────────────────────────────────────────────────────────────────────

_PREFIJO = re.compile(r"^h_(?:cur|cola)_[a-z_]*[a-z]$")


def _acciones(test):
    """Los h_cur_x / h_cola_x de un `action == "…"` o `action in ("…", …)` (también dentro de un `and`)."""
    out = set()
    for n in ast.walk(test):
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == "action":
            for c in n.comparators:
                for k in (c.elts if isinstance(c, (ast.Tuple, ast.List)) else [c]):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and _PREFIJO.match(k.value):
                        out.add(k.value)
    return out


def _nombres_de_rama(arbol):
    """Los Constant que son la rama misma (`action == "h_cur_x"`): nombrar el handler no es armar el botón."""
    return {id(k) for n in ast.walk(arbol) if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == "action"
            for c in n.comparators for k in (c.elts if isinstance(c, (ast.Tuple, ast.List)) else [c])}


def _emitidos(arbol):
    """[(línea, nombre)] de cada texto que es un callback_data h_cur_* / h_cola_*: una cadena o un f-string entero (también el que
    se guarda en una variable antes de llegar al botón: `titulo_cb = f"h_cola_restore_title:{job_id}"`), menos los nombres de rama."""
    cts = RB._constantes(arbol)
    ramas = _nombres_de_rama(arbol)
    out = []
    for n in ast.walk(arbol):
        if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in ramas:
            p = RB._plantilla(n, cts)
            if p and _PREFIJO.match(p.split(":")[0]):
                out.append((n.lineno, p.split(":")[0]))
    return out


def handlers_sin_emisor():
    """Los h_cur_* / h_cola_* con rama en handle_button a los que no llega ningún botón: ni de un archivo del bot fuera de esa
    rama, ni del harness (HARNESS fijo), ni de otra rama a la que sí se llega (alcanzabilidad, no solo «alguien lo nombra»)."""
    fuentes = {}
    for nombre in sorted(os.listdir(RAIZ_BOT)):
        if nombre.endswith(".py"):
            with open(os.path.join(RAIZ_BOT, nombre), encoding="utf-8") as f:
                fuentes[nombre] = ast.parse(f.read())
    fn = next(n for n in ast.walk(fuentes["main.py"]) if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_button")
    ramas = []                                                  # (acciones, desde, hasta)
    for n in ast.walk(fn):
        if isinstance(n, ast.If):
            acc = _acciones(n.test)
            if acc:
                ramas.append((acc, n.body[0].lineno, n.body[-1].end_lineno))
    emite = {i: set() for i in range(len(ramas))}
    raices = {p.split(":")[0] for p in RB.HARNESS if p.startswith(("h_cur_", "h_cola_"))}
    for nombre, arbol in fuentes.items():
        for linea, e in _emitidos(arbol):
            dentro = [i for i, (_, a, b) in enumerate(ramas) if nombre == "main.py" and a <= linea <= b]
            if dentro:                                          # la rama más externa que la contiene
                emite[max(dentro, key=lambda i: ramas[i][2] - ramas[i][1])].add(e)
            else:
                raices.add(e)
    vistos, pendientes = set(), list(raices)
    while pendientes:
        e = pendientes.pop()
        if e in vistos:
            continue
        vistos.add(e)
        for i, (acc, _, _) in enumerate(ramas):
            if e in acc:
                pendientes.extend(emite[i])
    todos = set().union(*(acc for acc, _, _ in ramas))
    return sorted(todos - vistos)


# Sin ningún botón que los arme y fuera del código muerto que B4.2 borró (el uso real de estos no se midió: no estaban en el informe).
# Cuando se decida, se borran y se sacan de acá: la prueba exige que la lista sea EXACTA.
SIN_EMISOR_POR_DECIDIR = ("h_cur_auto_cfg_n", "h_cur_auto_cfg_noop", "h_cur_reject")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="código muerto de B4.2: se saca la marca al borrarlo")
def test_ningun_handler_h_cur_o_h_cola_queda_sin_un_boton_que_lo_emita():
    assert handlers_sin_emisor() == sorted(SIN_EMISOR_POR_DECIDIR)
