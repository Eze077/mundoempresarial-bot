# -*- coding: utf-8 -*-
"""Las escrituras del bot que mueven una nota del harness, con la guarda de frenado (B2.1, decisión de Leo del 3/12/2026).

Una nota «frenada por Leo» (⛔ Frenar del aviso del link directo: stage='rejected' + rejected_reason='frenado_por_leo') NO se
mueve con ningún botón del bot. Antes el bot escribía a mano sobre harness.db y salteaba la guarda del harness: los botones de
foto la devolvían a 'publicacion', «✅ Enviar a briefing» del /edito la pasaba a 'curado', el descarte del /edito le pisaba el
motivo, y al reescribir content_json desde una copia leída antes (con una subida de foto por red en el medio) se borraba la marca
si Leo frenaba justo entonces. Ahora esas escrituras pasan por `broker.cambiar_nota` del harness: una transacción que lee la nota
adentro y, si está frenada, no escribe nada.

Lo único que destraba una frenada es que Leo mande de nuevo el link (enqueue force=True). «✅ Publicar igual» no: exige 'revision'.

Bandera `NOTAS_HARNESS` (en /etc/mundoempresarial-bot.env + reinicio del bot), APAGADA por defecto y estricta: solo la prende un
sí explícito (1, true, on, si, sí, yes), como en core/flags del harness. Apagada, `cambiar` devuelve None y cada lugar de main.py
hace lo de siempre, byte a byte. Si el harness instalado todavía no tiene `cambiar_nota` (el bot se actualiza solo por webhook y
el harness se baja a mano), también devuelve None (el camino de siempre) y lo anota en el log.
B2.2 (3/12/2026): el título (fijarlo, restaurarlo, la corrección ortográfica), la instrucción, la capa y las altas de notas
desde un tweet o un evento también pasan por el broker (`cambiar_nota` con `columnas`/`decidir`, y `alta_nota`). Bandera aparte,
`NOTAS_HARNESS_2`, igual de estricta: una llamada con `columnas` o `decidir`, o un `alta`, solo va por el broker con ella
prendida (y un harness que ya tenga B2.2); si no, devuelve None y main.py hace lo de siempre.
B2.3 (3/12/2026): los temas del /edito (leerlos, nivel, estado, padre, nombre, unificar, alta) y los botones del resumen finde los
escribe el broker (`broker_3()`). Bandera aparte, `NOTAS_HARNESS_3`, igual de estricta; apagada (o un harness sin B2.3), None y
main.py hace lo de siempre. Reglas nuevas: unificar un tema ya cerrado no le vuelve a sumar las notas al destino, unificar un
tema consigo mismo o con uno que no existe no toca nada (antes duplicaba las notas y cerraba el tema, o mandaba los subtemas a un
id inexistente), y un botón del finde sobre un resumen que ya salió, o de un día sin resumen, no cambia ni inventa nada y lo dice.
B2.4 (4/12/2026): limpieza sin cambio de conducta, SIN bandera. Un solo lugar para la ruta de la base (`DB`, que main.py usa
como `_HDB`), para poner el harness en `sys.path` (`en_path`) y para leer una nota (`leer_job`, `leer_content`, `jobs_de`,
`filas_sin_imagen`, todas sobre `broker.get_job` / `broker.dequeue`). Lo que lee y después escribe en la misma conexión (las
ramas de siempre con la bandera apagada) y los contadores, listados y búsquedas que el broker todavía no tiene siguen con SQL.
Sin claves ni datos personales: el repo del bot es público.
"""
import json
import logging
import os
import sys

logger = logging.getLogger("notas_harness")

HARNESS_DIR = os.environ.get("HARNESS_DIR", "/opt/me-harness")
# La base del harness: la MISMA regla que me-harness/config.py (HARNESS_DB del entorno; si no, /opt/me-harness/harness.db), la que
# usa el broker. No sale de HARNESS_DIR (eso es solo el código): así el SQL del bot y el broker abren siempre el mismo archivo.
DB = os.environ.get("HARNESS_DB", "/opt/me-harness/harness.db")
BANDERA = "NOTAS_HARNESS"
BANDERA_2 = "NOTAS_HARNESS_2"
BANDERA_3 = "NOTAS_HARNESS_3"
FRENADA = "Está frenada (⛔). Si querés que salga, mandame de nuevo el link"
_SI = {"1", "true", "on", "si", "sí", "yes"}
# Para `excepto`: un botón viejo (una lista o una tarjeta de antes) no mueve una nota que ya salió o ya se descartó. Revisión 2
# de B2.1: «❌ Cancelar» se ofrece en «Notas programadas» sobre todo lo que no es 'done' ni 'rejected' (también 'rechazada' del
# gate PRE y 'publinota'); una lista de etapas vivas dejaba afuera las que no están en config.STAGES.
TERMINALES = ("done", "rejected")
EN_PROCESO = ("redaccion", "publicacion", "sin_imagen")     # las notas «en curso» de los paneles de la cola
# Los botones de foto (h_img_wpid, h_img_use y la foto que llega después de h_img_url) mandan la nota a 'publicacion': solo
# desde el aviso «Publicada con el logo de ME» ('done') o una nota esperando foto. Una que volvió al circuito (Leo reenvió el
# link) y está en 'curado' o 'cola' no salta a publicación sin pasar por el redactor ni por el Lector.
DESDE_FOTO = ("done", "sin_imagen", "publicacion")

_BROKER = None
_AVISADO_3 = set()      # id() de los brokers sin B2.3 que ya quedaron en el log (revisión B2.3, ⚪1: /edito lo pediría por tema)


def activo(bandera=BANDERA) -> bool:
    """La bandera prendida (solo con un sí explícito; sin variable, apagada). Se lee en el momento de usar. Nunca lanza."""
    try:
        return (os.environ.get(bandera) or "").strip().lower() in _SI
    except Exception:
        return False


def en_path(agents=False):
    """Pone el harness (y con agents=True también `agents/`) en sys.path, una sola vez cada uno: `import broker`, `from agents
    import ...`. Reemplaza los `sys.path.insert(0, "/opt/me-harness")` de main.py (B2.4)."""
    for d in ((HARNESS_DIR, HARNESS_DIR + "/agents") if agents else (HARNESS_DIR,)):
        if d not in sys.path:
            sys.path.insert(0, d)


def _broker():
    global _BROKER
    if _BROKER is None:
        en_path()
        import broker
        _BROKER = broker
    return _BROKER


def set_broker(b):
    """Para las pruebas: reemplaza el broker del harness (None = volver a cargarlo)."""
    global _BROKER
    _BROKER = b


def disponible(parte=1) -> bool:
    """¿Va la API nueva? Bandera prendida Y el harness cargado tiene `cambiar_nota`. Si la bandera está prendida y el harness
    no la tiene (o el bot no se reinició después de bajarlo), lo anota en el log y devuelve False: el camino de antes.
    parte=2 (B2.2): NOTAS_HARNESS_2 prendida y un harness con `alta_nota` y las columnas de `cambiar_nota`.
    parte=3 (B2.3): NOTAS_HARNESS_3 prendida y un harness con `unificar_temas` y `finde_approval_cambiar`."""
    if parte == 3:
        if not activo(BANDERA_3):
            return False
        b = _broker()
        if getattr(b, "unificar_temas", None) is None or getattr(b, "finde_approval_cambiar", None) is None:
            if id(b) in _AVISADO_3:      # una vez por harness cargado: el auditor lee los WARNING del journal
                return False
            _AVISADO_3.add(id(b))
            logger.warning("%s prendida pero el harness no tiene B2.3 (broker.unificar_temas / finde_approval_cambiar): los "
                           "temas y el finde van por el camino de antes. Hay que bajar el harness y reiniciar el bot.", BANDERA_3)
            return False
        return True
    if parte == 2:
        if not activo(BANDERA_2):
            return False
        b = _broker()
        if getattr(b, "alta_nota", None) is None or "title" not in getattr(b, "COLUMNAS_NOTA", ()):
            logger.warning("%s prendida pero el harness no tiene B2.2 (broker.alta_nota / COLUMNAS_NOTA): la escritura va "
                           "por el camino de antes. Hay que bajar el harness y reiniciar el bot.", BANDERA_2)
            return False
        return True
    if not activo():
        return False
    if getattr(_broker(), "cambiar_nota", None) is None:
        logger.warning("%s prendida pero el harness no tiene broker.cambiar_nota: la escritura va por el camino de antes "
                       "(sin la guarda de frenado). Hay que bajar el harness y reiniciar el bot.", BANDERA)
        return False
    return True


def cambiar(job_id, *, stage=None, patch=None, quitar=(), desde=None, excepto=None, columnas=None, decidir=None):
    """Con la API nueva disponible: `broker.cambiar_nota` (ver ahí) y su resultado, {'estado': 'ok'|'frenada'|'no_existe'|
    'otra_etapa'|el texto de `decidir`, 'stage', 'content', 'title', 'wp_post_id'}. Con la bandera apagada, o un harness sin
    la API: None, y el que llama hace lo de siempre. Con `columnas` o `decidir` es una llamada de B2.2 (NOTAS_HARNESS_2); sin
    ellos, de B2.1 (NOTAS_HARNESS). Los errores de la base suben (no se cae al camino viejo: ese saltea la guarda)."""
    b22 = columnas is not None or decidir is not None
    if not disponible(2 if b22 else 1):
        return None
    kw = {"stage": stage, "patch": patch, "quitar": quitar, "desde": desde, "excepto": excepto}
    if b22:
        kw.update(columnas=columnas, decidir=decidir)
    return _broker().cambiar_nota(int(job_id), **kw)


def alta(stage, source_url, title, content, score, hilo, instructions):
    """B2.2: `broker.alta_nota` (una nota nueva, sin dedup, como el INSERT de antes) y su id. Con NOTAS_HARNESS_2 apagada, o un
    harness sin B2.2: None, y el que llama hace el INSERT de siempre."""
    if not disponible(2):
        return None
    return _broker().alta_nota(stage, source_url, title, content, score, hilo, instructions)


def broker_3():
    """B2.3: el broker del harness si NOTAS_HARNESS_3 está prendida y el harness tiene B2.3; si no, None y el que llama hace lo
    de siempre. Los errores de la base suben, como en `cambiar`."""
    return _broker() if disponible(3) else None


def texto_tema(estado) -> str:
    """Lo que se le dice a Leo cuando «Unificar» no tocó nada. Texto plano."""
    return {"ya_cerrado": "Ese tema ya estaba cerrado (unificado antes): no sumé nada.",
            "mismo": "Es el mismo tema: no toqué nada."}.get(estado, "No encontré uno de los dos temas: no toqué nada.")


def texto_finde(estado) -> str:
    """Lo que se le dice a Leo cuando un botón del resumen finde no cambió nada. Texto plano."""
    if estado == "ya_salio":
        return "Ese resumen ya salió al canal: no cambié nada."
    return "No encontré el resumen de ese día: no cambié nada."


def fijar_titulo(nuevo):
    """`decidir` para el título que escribe Leo: la columna y content.title, con candado (el redactor lo usa tal cual), y el
    título que había guardado como original la primera vez (para «↩ Restaurar original»). Lee la fila de ahora."""
    def _d(fila):
        p = {"title": nuevo, "title_locked": True}
        if "original_title" not in fila["content"]:
            p["original_title"] = fila["title"] or ""
        return {"patch": p, "columnas": {"title": nuevo}}
    return _d


def restaurar_titulo():
    """`decidir` para «↩ Restaurar original»: la columna vuelve al título guardado y se borra el guardado (content.title y el
    candado quedan, como hacía el bot). Sin original guardado: 'sin_original' y no toca nada."""
    def _d(fila):
        orig = fila["content"].get("original_title", "")
        if not orig:
            return "sin_original"
        return {"quitar": ("original_title",), "columnas": {"title": orig}}
    return _d


def sumar_a_lista(clave, nuevas):
    """Patch (función) que suma `nuevas` a la lista `clave` del content ACTUAL, en orden y sin repetir."""
    nuevas = list(nuevas)

    def _patch(c):
        lista = list(c.get(clave) or [])
        for x in nuevas:
            if x not in lista:
                lista.append(x)
        return {clave: lista}
    return _patch


def sacar_de_lista(clave, valor):
    """Patch (función) que saca `valor` de la lista `clave` del content ACTUAL."""
    def _patch(c):
        return {clave: [x for x in (c.get(clave) or []) if x != valor]}
    return _patch


def no_cambio(r) -> bool:
    """True si la API nueva corrió y NO tocó la nota (frenada, no existe o ya estaba en otra etapa)."""
    return r is not None and r.get("estado") != "ok"


def texto(r, job_id=None) -> str:
    """Lo que se le dice a Leo cuando la nota no se movió. Texto plano (sin Markdown ni HTML)."""
    estado = (r or {}).get("estado")
    if estado == "frenada":
        return FRENADA
    if estado == "no_existe":
        return "No encontré la nota #%s." % job_id
    return "La nota #%s ya cambió de etapa: no toqué nada." % job_id


async def no_se_movio(mensaje, r, job_id=None, editar=False) -> bool:
    """Si la nota no se movió, se lo dice a Leo con un MENSAJE (`reply_text`, o `edit_text` con editar=True) y devuelve True.
    No va por query.answer: handle_button y handle_edito_button ya contestaron el callback al entrar y Telegram acepta una sola
    respuesta por botón. Si se movió, o la bandera está apagada (r None): False y no dice nada."""
    if not no_cambio(r):
        return False
    t = texto(r, job_id)
    try:
        if editar:
            await mensaje.edit_text(t)
        else:
            await mensaje.reply_text(t)
    except Exception as e:
        logger.warning("nota #%s: no pude avisar que no se movió (%s): %s", job_id, (r or {}).get("estado"), e)
    return True


# ── Lecturas de notas (B2.4): por el broker, no con SQL propio. Sin bandera: leer no cambia nada. ─────────────────────────

def leer_job(job_id):
    """La fila de la nota (dict con todas las columnas) o None si no existe: `broker.get_job`."""
    return _broker().get_job(job_id)      # el id tal cual al parámetro SQL, como el execute de antes (sin int())


def leer_content(job_id) -> dict:
    """El content_json de la nota como dict; {} si la nota no existe o no lo tiene. Igual que el `loads` de siempre del bot."""
    raw = (leer_job(job_id) or {}).get("content_json")
    return json.loads(raw) if raw else {}


def jobs_de(stage) -> list:
    """Todas las notas de una etapa (dicts, las más viejas primero): `broker.dequeue` sin tope práctico."""
    return _broker().dequeue(stage, 1000000)


def contar(**filtros) -> int:
    """`broker.contar_notas`: cuántas notas cumplen los filtros (ver `broker._donde_notas`)."""
    return _broker().contar_notas(**filtros)


def listar(columnas=None, orden=(), limite=None, **filtros) -> list:
    """`broker.listar_notas`: dicts de las notas que cumplen los filtros (columnas None = todas)."""
    return _broker().listar_notas(columnas, orden, limite, **filtros)


def listar_filas(columnas, orden=(), limite=None, **filtros) -> list:
    """Lo mismo que `listar`, como tuplas en el orden de `columnas` (las filas que devolvía el `fetchall()` de antes)."""
    return [tuple(f[c] for c in columnas) for f in listar(columnas, orden, limite, **filtros)]


def promedio(columna, **filtros):
    """`broker.promedio_notas`: AVG de la columna entre las notas que cumplen los filtros (None si no hay)."""
    return _broker().promedio_notas(columna, **filtros)


def filas_sin_imagen() -> list:
    """(id, title, source_url, content_json) de las notas en 'sin_imagen', las más viejas primero (el orden de siempre)."""
    return [(j["id"], j["title"], j["source_url"], j["content_json"]) for j in jobs_de("sin_imagen")]
