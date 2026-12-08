# -*- coding: utf-8 -*-
"""B1.1 (7/12/2026): un solo lugar que declara las esperas del bot (las claves de `user_data` con las que el bot espera algo de
Leo en su próximo mensaje).

Antes las «adivinaba» una regla de prefijo (agenda_reunion_bot.en_otro_flujo: toda clave `awaiting*`/`waiting*` con valor).
La regla contaba como espera 10 claves que solo guardan ids de mensajes (un toque en «✏️ Ajustar etiquetas» → «↩ Volver»
dejaba tres sueltas y el Jefe, la reunión y las entradas v2 quedaban apagados hasta el próximo reinicio) y dos claves que
solo esperan una FOTO (con la portada de una encuesta pedida, un «Jefe, …» escrito iba a parar a handle_link).

Bandera B1_ESPERAS (comandos_menu.bandera, como MENU_V2; en /etc/mundoempresarial-bot.env + reinicio; sin variable = apagada):
  · apagada: en_otro_flujo sigue con la regla de prefijo, idéntica a antes;
  · prendida: en_otro_flujo pregunta acá. Cuentan las esperas de TEXTO y los modos (siempre) y las de solo FOTO (solo para una
    foto). Las auxiliares no cuentan nunca.
Lo que NO cambia acá (otro paso): una espera de texto abierta sigue frenando audios y fotos (B1.4, con B1_DIRIGIDO, ya no).

B1.3 (8/12/2026), «una pregunta a la vez»: toda espera se abre con poner() y se cierra con sacar() (y las familias, con
una_sola()); main.py ya no escribe ni saca esas claves por su cuenta (lo exige tests/test_ruteo_b1.py).
Bandera B1_ESPERAS_2 (como B1_ESPERAS; pensada para usarse con B1_ESPERAS prendida):
  · apagada: poner = asignar, sacar = pop, y nada más (como antes);
  · prendida (P1 sí, P2 a, T1-T3 del relevamiento):
    - P1: la última pregunta reemplaza a las anteriores. Las anteriores se DUERMEN: salen de user_data (con sus ids
      auxiliares, T1, y sus datos de compañía) y quedan en el registro solo para un reply (T2), hasta que vencen;
    - P2: una pregunta vence a los 30 minutos de hecha (PLAZO_S; las de texto largo, a las 2 horas: PLAZOS). Pasado el
      plazo, el próximo mensaje de Leo va por el camino normal y el bot avisa en UNA línea («⏱ Lo que te pedí (…)
      venció…»). /cancelar las cierra antes (cmd_cancelar);
    - T2: un reply de Telegram a un mensaje con el que el bot preguntó (el botón tocado y lo que el bot mandó o editó en ese
      mismo toque: sus ids son las «anclas» de la pregunta) despierta ESA pregunta, aunque haya otra más nueva. Un botón de
      ese mensaje también la alcanza: sacar() la encuentra dormida;
    - T1: un id auxiliar sin su pregunta abierta se borra con el próximo mensaje;
    - T3: los modos (/evento, /input_evento) no vencen, no se duermen y /cancelar no los cierra (se cierran con sus botones);
      una pregunta pedida después gana mientras esté abierta (handle_link y handle_photo_message preguntan cede()). /vivo no
      tiene un modo en user_data (su cobertura vive en vv_*, que esto no toca); sus preguntas son preguntas como las demás.
  El registro vive en user_data[REGISTRO], en memoria como todo user_data: un reinicio del bot cierra todas las preguntas
  (como siempre) y el plazo se cuenta desde que el bot preguntó (reloj de pared, ahora()). Vence al llegar el próximo
  mensaje: lo que hace al llegar cada interacción lo hace al_entrar(), que llama main._solo_admin (grupo -1, solo para el
  operador, antes que todo).

B1.4 (8/12/2026), «lo dirigido gana» (P3 a). Bandera B1_DIRIGIDO (como las otras; sin variable = apagada). NECESITA
B1_ESPERAS_2: sin ella, la pregunta que abre la nota nueva quedaría detrás de la vieja, que se comería el texto siguiente.
  · apagada, o prendida sin B1_ESPERAS_2: nada cambia (los satélites preguntan como antes: B1_ESPERAS o la regla de
    prefijo). Prendida sola, un warning al arrancar (aviso_al_arrancar) y ninguno por mensaje;
  · prendida con B1_ESPERAS_2: con una pregunta abierta, lo que va dirigido a otro lado llega a su destino (adonde iría sin
    la pregunta) y la pregunta SIGUE abierta: un «Jefe, …» o un reply a un mensaje del Jefe (el Jefe), un audio y una foto
    (su camino de siempre), y un link de noticia cuando la pregunta no pide un link (una nota nueva). Lo decide
    se_lo_queda(), que le preguntan la reunión, las entradas v2, el Jefe y /nota antes de mandar algo a su fallback, y
    desvio(), que mira handle_link al empezar. Qué es un link de noticia: es_link_de_noticia(), la regla, en un solo lugar
    (un mensaje que es SOLO links, con las preguntas declaradas en PIDEN_LINK y PIDEN_TEXTO). Un reply al mensaje con el
    que el bot hizo la pregunta (un ancla, T2) es siempre su respuesta (responde_a). Los modos (/evento, /input_evento) y
    las preguntas que piden justo eso (una foto: TOMAN_FOTO; un audio: TOMAN_AUDIO) se siguen quedando con lo suyo. Usa
    estas declaraciones aunque B1_ESPERAS esté apagada (lo de B1.1 viene incluido). Lo dirigido que nadie puede atender
    contesta una línea (handle_link, handle_photo_message, una por álbum, y handle_evento_media, regla del 30/11).

Una prueba (tests/test_ruteo_b1.py, sección 6) exige que toda clave `awaiting*`/`waiting*` del código del bot esté
declarada acá, que TEXTO sea exactamente lo que mira handle_link y en su orden, y que FOTO sea lo que mira solo
handle_photo_message."""
import contextvars
import functools
import logging
import re
import time

import comandos_menu

logger = logging.getLogger("esperas_bot")

BANDERA = "B1_ESPERAS"
BANDERA_2 = "B1_ESPERAS_2"                  # B1.3
BANDERA_3 = "B1_DIRIGIDO"                   # B1.4

# Lo que se come el próximo TEXTO de Leo: las ramas de main.handle_link, en SU orden (con varias abiertas gana la primera).
# Incluye los modos /evento e /input_evento, que se comen todo (texto, audio, foto) mientras están abiertos.
TEXTO = (
    "awaiting_evento_instr", "evento", "awaiting_vv_titulo", "awaiting_vv_placa", "awaiting_vv_enfoque", "awaiting_vv_links",
    "awaiting_vvb_adj", "awaiting_vv_mail_adj", "awaiting_vv_dif_txt", "input_evento", "awaiting_tweet_directiva",
    "awaiting_efem_nombre", "awaiting_efem_fecha", "awaiting_efem_angulo", "awaiting_efem_segmento", "awaiting_ajuste_aud",
    "awaiting_ajuste", "awaiting_finde_corr", "awaiting_finde_reprog", "awaiting_ciclaje_horarios", "awaiting_ciclaje_n",
    "awaiting_frase_header", "awaiting_evt_insumos", "awaiting_ln_feedback", "awaiting_enc_pregunta", "awaiting_enc_opciones",
    "awaiting_enc_notas", "awaiting_enc_hora", "awaiting_enc_nl_asunto", "awaiting_enc_nl_hora", "awaiting_nm_enfoque",
    "awaiting_nm_ajuste", "awaiting_nota_manual", "edito_rename_id", "edito_add_tema", "awaiting_brief_title_for",
    "awaiting_brief_prog_for", "awaiting_cola_prog_for", "awaiting_cola_kw_for", "awaiting_kw_for", "awaiting_tags_for",
    "awaiting_inst_for", "waiting_for_new_source", "waiting_for_edit_title", "waiting_for_edit_photo", "waiting_for_frase_ht",
    "waiting_for_frase_sched_ht", "waiting_for_frase_custom_hour", "awaiting_wm_foto_for",
    "awaiting_img_url_for", "awaiting_manual_harness_title", "awaiting_cola_title_for")

# Las que se miran con «is not None» (pueden valer {} o 0 y estar abiertas); las demás, por valor verdadero.
NO_ES_NONE = ("evento", "input_evento", "awaiting_ln_feedback")

# Solo esperan una FOTO (main.handle_photo_message): no frenan un texto, un audio ni un archivo.
FOTO = ("awaiting_vv_foto", "awaiting_enc_foto")

# Ids de mensajes que acompañan a una espera (para borrar o rehacer un panel). No esperan nada: nunca cuentan.
AUXILIARES = {
    "awaiting_kw_for": ("awaiting_kw_panel_msg_id", "awaiting_kw_panel_chat_id", "awaiting_kw_prompt_msg_id"),
    "awaiting_cola_kw_for": ("awaiting_cola_kw_panel_msg_id", "awaiting_cola_kw_panel_chat_id", "awaiting_cola_kw_prompt_msg_id"),
    "awaiting_cola_title_for": ("awaiting_cola_title_msg_id", "awaiting_cola_title_prompt_id"),
    "awaiting_img_url_for": ("awaiting_img_msg_id",),
}


def activo() -> bool:
    return comandos_menu.bandera(BANDERA)


def abierta(user_data, clave) -> bool:
    """¿Esa espera está abierta? Con la misma pregunta que le hace handle_link."""
    v = (user_data or {}).get(clave)
    return (v is not None) if clave in NO_ES_NONE else bool(v)


def que_toma(user_data):
    """La espera que se come el próximo texto (la primera abierta en el orden de handle_link, salvo un modo que le cede el
    paso a una pregunta más nueva, T3), o None."""
    return next((k for k in TEXTO if abierta(user_data, k) and not (k in MODOS and cede(user_data, k))), None)


def otro_flujo(user_data, tipo="texto") -> bool:
    """Leo está contestando otra cosa del bot. `tipo`: "foto" para una foto (cuentan también las de solo foto); cualquier
    otro valor, texto, audio, video o archivo."""
    try:
        if que_toma(user_data):
            return True
        return tipo == "foto" and any(abierta(user_data, k) for k in FOTO)
    except Exception:
        return False


# ── B1.3: el único camino para abrir y cerrar una espera ──────────────────────────────────────────────────────────────────

def poner(user_data, clave, valor=True):
    """Abre la espera `clave` con `valor` (o guarda un id auxiliar). Apagada: user_data[clave] = valor. Prendida, si es una
    pregunta o un modo: además la anota (hora, anclas) y las otras preguntas se duermen (P1)."""
    if activo_2() and (clave in PREGUNTAS or clave in MODOS):
        try:
            _abrir(user_data, clave, valor)
        except Exception as e:                       # el registro nunca le impide al bot preguntar
            logger.warning("esperas: no pude anotar %s: %s", clave, e)
    user_data[clave] = valor


def sacar(user_data, clave, *defecto):
    """Cierra la espera `clave` y devuelve su valor. Apagada: user_data.pop(clave, *defecto) (sin defecto y sin la clave,
    KeyError). Prendida: si no está en user_data pero está dormida y la durmió este mismo toque, o es del mensaje del botón
    tocado (T2), la saca desde el registro y devuelve su valor."""
    if activo_2() and clave not in user_data:
        try:
            e = _dormida_a_mano(user_data, clave)
            if e is not None:
                return e["dormida"].pop(clave)
        except Exception as e:
            logger.warning("esperas: no pude sacar %s del registro: %s", clave, e)
    v = user_data.pop(clave, *defecto)
    if activo_2():
        try:
            r = _reg(user_data, crear=False)
            if r is not None:
                r["entradas"][:] = [e for e in r["entradas"] if not (e["dormida"] is None and e["clave"] == clave)]
        except Exception as e:
            logger.warning("esperas: no pude sacar %s del registro: %s", clave, e)
    return v


def una_sola(user_data, familia, clave=None):
    """Cierra todas las esperas de `familia` y, si hay `clave`, abre esa (con True): lo que hacían _efem_espera, _nm_espera y
    _vv_espera de main.py, «el bot espera UNA sola cosa a la vez» dentro de una familia."""
    for f in familia:
        sacar(user_data, f, None)
    if clave:
        poner(user_data, clave, True)


# ── B1.3 con B1_ESPERAS_2: una pregunta a la vez, vencimiento, /cancelar y reply ──────────────────────────────────────────────

PLAZO_S = 30 * 60                           # P2 a: 30 minutos
# Las de texto largo vencen a las 2 horas (Leo, 8/12/2026); el resto, a PLAZO_S. Una prueba exige que sean preguntas declaradas.
PLAZOS = {"awaiting_evt_insumos": 2 * 3600, "awaiting_nota_manual": 2 * 3600, "awaiting_ajuste": 2 * 3600}
MODOS = ("evento", "input_evento")          # T3: no vencen, no se duermen, se cierran con sus botones
PREGUNTAS = tuple(k for k in TEXTO if k not in MODOS) + FOTO
# Las preguntas de foto que handle_photo_message mira DESPUÉS de los modos: ante una foto, un modo solo les cede a estas.
TOMAN_FOTO_DESPUES_DE_LOS_MODOS = ("awaiting_wm_foto_for", "awaiting_img_url_for", "waiting_for_edit_photo")
# Datos que van 1 a 1 con una pregunta (se escriben ANTES de abrirla y se leen al contestarla): se duermen y vencen con ella.
COMPANERAS = {
    "awaiting_tweet_directiva": ("tweet_nota",),
    "awaiting_manual_harness_title": ("pending_manual_url", "pending_manual_excerpt", "pending_manual_hilo"),
}
REGISTRO = "_b1_esperas"                    # en user_data: {"entradas": [...], "turno": n}
_MAX_ENTRADAS = 30
_MAX_ANCLAS = 12
_VENTANA_ANCLAS_S = 60                      # lo que el bot manda en el mismo toque, hasta un minuto después, es «la pregunta»

# Cómo se nombra cada pregunta en el aviso de vencida y en /cancelar («Lo que te pedí (el título de la nota #101) venció»).
NOMBRES = {
    "awaiting_evento_instr": "la instrucción del /evento",
    "awaiting_vv_titulo": "el título del /vivo", "awaiting_vv_placa": "la placa del /vivo",
    "awaiting_vv_enfoque": "el enfoque del /vivo", "awaiting_vv_links": "los links del /vivo",
    "awaiting_vvb_adj": "el ajuste del bloque del /vivo", "awaiting_vv_mail_adj": "el ajuste del mail del /vivo",
    "awaiting_vv_dif_txt": "el texto de la re-difusión del /vivo", "awaiting_tweet_directiva": "el ángulo del tweet",
    "awaiting_efem_nombre": "el nombre de la efeméride", "awaiting_efem_fecha": "la fecha de la efeméride",
    "awaiting_efem_angulo": "el ángulo de la efeméride", "awaiting_efem_segmento": "el segmento de la efeméride",
    "awaiting_ajuste_aud": "el ajuste del aviso", "awaiting_ajuste": "el ajuste de la propuesta",
    "awaiting_finde_corr": "la corrección del resumen del finde", "awaiting_finde_reprog": "la hora nueva del resumen del finde",
    "awaiting_ciclaje_horarios": "los horarios del briefing automático",
    "awaiting_ciclaje_n": "la cantidad de notas del briefing automático", "awaiting_frase_header": "el encabezado de la frase",
    "awaiting_evt_insumos": "los insumos de la campaña del evento", "awaiting_ln_feedback": "tu comentario de la living note",
    "awaiting_enc_pregunta": "la pregunta de la encuesta", "awaiting_enc_opciones": "las opciones de la encuesta",
    "awaiting_enc_notas": "las notas de la encuesta", "awaiting_enc_hora": "la hora de la encuesta",
    "awaiting_enc_nl_asunto": "el asunto del mail de la encuesta", "awaiting_enc_nl_hora": "la hora del mail de la encuesta",
    "awaiting_nm_enfoque": "el enfoque de la columna", "awaiting_nm_ajuste": "el ajuste de la columna",
    "awaiting_nota_manual": "la columna", "edito_rename_id": "el nombre nuevo del tema", "edito_add_tema": "el tema nuevo",
    "awaiting_brief_title_for": "el título de la nota", "awaiting_brief_prog_for": "la fecha de la nota",
    "awaiting_cola_prog_for": "la fecha de la nota", "awaiting_cola_kw_for": "las etiquetas de la nota",
    "awaiting_kw_for": "las etiquetas de la nota", "awaiting_tags_for": "las etiquetas de la nota",
    "awaiting_inst_for": "las instrucciones de la nota", "waiting_for_new_source": "la fuente nueva",
    "waiting_for_edit_title": "el título nuevo de la nota publicada", "waiting_for_edit_photo": "la foto nueva de la nota publicada",
    "waiting_for_frase_ht": "los hashtags de la frase", "waiting_for_frase_sched_ht": "los hashtags de la frase programada",
    "waiting_for_frase_custom_hour": "la hora de la frase", "awaiting_wm_foto_for": "la foto de la nota",
    "awaiting_img_url_for": "la imagen de la nota", "awaiting_manual_harness_title": "el título del link",
    "awaiting_cola_title_for": "el título de la nota", "awaiting_vv_foto": "la foto del /vivo",
    "awaiting_enc_foto": "la foto de la encuesta",
}
# Las que guardan el número de la nota (o de la propuesta): el aviso lo nombra («el título de la nota #101»).
_CON_NUMERO = ("awaiting_brief_title_for", "awaiting_brief_prog_for", "awaiting_cola_prog_for", "awaiting_cola_kw_for",
               "awaiting_kw_for", "awaiting_tags_for", "awaiting_inst_for", "awaiting_wm_foto_for", "awaiting_img_url_for",
               "awaiting_cola_title_for", "awaiting_ajuste")
_NOMBRE_MODO = {"evento": "/evento", "input_evento": "/input_evento"}

# El toque que se está atendiendo (lo arma al_entrar): el mensaje tocado, lo que el bot manda o edita, las preguntas que abre y
# las que duerme. PTB atiende de a un update por vez (sin concurrent_updates), en la misma tarea: no se mezclan.
_TOQUE = contextvars.ContextVar("b1_esperas_toque", default=None)


def activo_2() -> bool:
    return comandos_menu.bandera(BANDERA_2)


def ahora() -> float:
    """El reloj de las esperas (las pruebas lo mueven)."""
    return time.time()


def describir(clave, valor=None) -> str:
    n = NOMBRES.get(clave, _NOMBRE_MODO.get(clave, clave))
    if clave in _CON_NUMERO:
        v = valor.get("id") if isinstance(valor, dict) else valor
        if (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, str) and v.isdigit()):
            return "%s #%s" % (n, v)
    return n


def _reg(user_data, crear=True):
    r = user_data.get(REGISTRO)
    if isinstance(r, dict) and isinstance(r.get("entradas"), list):
        return r
    if not crear:
        return None
    r = user_data[REGISTRO] = {"entradas": [], "turno": 0}
    return r


def _equipaje(clave, sin=()):
    """Lo que se va con la pregunta cuando se duerme, vence o se cancela: ella, sus ids auxiliares (T1) y sus compañeras."""
    return tuple(k for k in (clave,) + AUXILIARES.get(clave, ()) + COMPANERAS.get(clave, ()) if k not in sin)


def _despiertas(r):
    return [e for e in r["entradas"] if e["dormida"] is None and not e["modo"]]


def _viva(e):
    """Despierta, o dormida con su pregunta adentro (si un botón ya la sacó, quedan solo sus ids hasta el próximo toque)."""
    return e["dormida"] is None or e["clave"] in e["dormida"]


def _valor(user_data, e):
    return user_data.get(e["clave"]) if e["dormida"] is None else e["dormida"].get(e["clave"])


def _nueva(r, clave, turno=None):
    if turno is None:
        r["turno"] += 1
        turno = r["turno"]
    return {"clave": clave, "desde": ahora(), "turno": turno, "anclas": [], "modo": clave in MODOS, "dormida": None}


def _sincronizar(user_data, r=None):
    """Las preguntas y modos abiertos en user_data que el registro no conoce (de antes de prender la bandera, o puestos a mano
    en una prueba): entran como los más viejos (turno 0), con el reloj desde ahora."""
    conocidas = set()
    if r is not None:
        conocidas = {e["clave"] for e in r["entradas"] if e["dormida"] is None}
    nuevas = [k for k in PREGUNTAS + MODOS if k not in conocidas and abierta(user_data, k)]
    if nuevas and r is None:
        r = _reg(user_data)
    for k in nuevas:
        r["entradas"].append(_nueva(r, k, turno=0))
    return r


def _dormir(user_data, e, sin=()):
    e["dormida"] = {k: user_data.pop(k) for k in _equipaje(e["clave"], sin) if k in user_data}


def _despertar(user_data, r, e):
    """T2: e pasa a ser la que toma el próximo mensaje (las otras preguntas despiertas se duermen)."""
    if not e["modo"]:
        for o in _despiertas(r):
            if o is not e:
                _dormir(user_data, o)
        if e["dormida"] is not None:
            user_data.update(e["dormida"])
            e["dormida"] = None
    r["turno"] += 1
    e["turno"] = r["turno"]


def _anclar(e, ids):
    for i in ids:
        if isinstance(i, int) and not isinstance(i, bool) and i not in e["anclas"]:
            e["anclas"].append(i)
    del e["anclas"][:-_MAX_ANCLAS]


def _toque(user_data):
    t = _TOQUE.get()
    if t is not None and t.get("ud") is user_data and ahora() <= t["hasta"]:
        return t
    return None


def _abrir(user_data, clave, valor):
    r = _sincronizar(user_data, _reg(user_data))
    t = _toque(user_data)
    if not abierta({clave: valor}, clave):          # «= False» / None cierra: como sacar, sin tocar las demás
        r["entradas"][:] = [e for e in r["entradas"] if not (e["dormida"] is None and e["clave"] == clave)]
        return
    modo = clave in MODOS
    if modo and abierta(user_data, clave):          # el mismo modo, con datos nuevos (🔄 la tanda): sigue siendo el de antes
        return
    anclas = []
    for e in list(r["entradas"]):                    # la misma pregunta otra vez (o el mismo modo): reemplaza a la de antes
        if e["clave"] == clave and (modo or _valor(user_data, e) == valor):
            anclas += e["anclas"]
            r["entradas"].remove(e)
    for e in _despiertas(r):                         # P1: las otras preguntas se duermen (las compañeras de esta, ya
        _dormir(user_data, e, sin=COMPANERAS.get(clave, ()))   # escritas para ella, se quedan con ella)
        if t is not None:
            t["dormidas"].append(e)
    n = _nueva(r, clave)
    _anclar(n, anclas + ([t["tocado"]] if t and t["tocado"] is not None else []) + (t["enviados"] if t else []))
    r["entradas"].append(n)
    if t is not None:
        t["abiertas"].append(n)
    while len(r["entradas"]) > _MAX_ENTRADAS:        # lo más viejo y dormido primero
        r["entradas"].remove(min((e for e in r["entradas"] if e is not n), key=lambda e: (e["dormida"] is None, e["turno"])))


def _dormida_a_mano(user_data, clave):
    """La entrada dormida de la que sacar() puede tomar `clave`: una que durmió este mismo toque (el handler abrió otra y
    después cierra esta) o una del mensaje del botón tocado (un botón de esa pregunta). Si no, None: un mensaje nunca va a
    parar a una pregunta dormida por esta vía (para eso está el reply, T2)."""
    t = _toque(user_data)
    r = _reg(user_data, crear=False)
    if t is None or r is None:
        return None
    for e in reversed(t["dormidas"]):
        if e in r["entradas"] and e["dormida"] is not None and clave in e["dormida"]:
            return e
    if t["tocado"] is not None:
        cands = [e for e in r["entradas"] if e["dormida"] is not None and clave in e["dormida"] and t["tocado"] in e["anclas"]]
        if cands:
            return max(cands, key=lambda e: e["turno"])
    return None


def cede(user_data, modo, tipo="texto") -> bool:
    """T3: ¿el modo abierto (evento / input_evento) le deja este mensaje a una pregunta pedida DESPUÉS y todavía abierta?
    `tipo` "foto": solo cuentan las preguntas de foto que handle_photo_message mira después de los modos. Apagada: nunca."""
    if not activo_2():
        return False
    try:
        r = _reg(user_data, crear=False)
        if r is None:
            return False
        tm = max((e["turno"] for e in r["entradas"] if e["modo"] and e["clave"] == modo), default=0)
        toman = TOMAN_FOTO_DESPUES_DE_LOS_MODOS if tipo == "foto" else PREGUNTAS
        return any(e["turno"] > tm and e["clave"] in toman and e["clave"] in TEXTO and abierta(user_data, e["clave"])
                   for e in _despiertas(r))
    except Exception as e:
        logger.warning("esperas: cede: %s", e)
        return False


def _cerrar(user_data, r, e):
    """Saca la pregunta e (despierta o dormida) con su equipaje. Devuelve cómo se llamaba si estaba por tomar el próximo
    mensaje (despierta y abierta)."""
    nombre = None
    if e["dormida"] is None:
        if abierta(user_data, e["clave"]):
            nombre = describir(e["clave"], user_data.get(e["clave"]))
        for k in _equipaje(e["clave"]):
            user_data.pop(k, None)
    r["entradas"].remove(e)
    return nombre


def _vencer(user_data, r):
    """P2: cierra las preguntas (despiertas o dormidas) hechas hace su plazo o más (PLAZOS, si no PLAZO_S). Devuelve cómo se
    llaman las que estaban por tomar este mensaje."""
    t = ahora()
    avisos = []
    for e in list(r["entradas"]):
        if not e["modo"] and e["desde"] <= t - PLAZOS.get(e["clave"], PLAZO_S):
            n = _cerrar(user_data, r, e)
            if n:
                avisos.append(n)
    return avisos


def _limpiar_sueltas(user_data):
    """T1: un id auxiliar sin su pregunta abierta no tiene a quién acompañar (el «↩ Volver» del panel deja tres)."""
    for duena, aux in AUXILIARES.items():
        if not abierta(user_data, duena):
            for k in aux:
                user_data.pop(k, None)


def _seguir_reply(user_data, r, msg):
    """T2: un reply a un mensaje con el que el bot preguntó despierta ESA pregunta (o le da el turno a ese modo)."""
    rep = getattr(msg, "reply_to_message", None)
    mid = getattr(rep, "message_id", None)
    if not isinstance(mid, int):
        return None
    cands = [e for e in r["entradas"] if mid in e["anclas"] and _viva(e)]
    if not cands:
        return None
    e = max(cands, key=lambda e: e["turno"])
    _despertar(user_data, r, e)
    return e["clave"]


async def al_entrar(update, context) -> None:
    """Lo llama main._solo_admin con cada interacción del operador, antes que todo. Apagada: nada. Prendida: si es un mensaje
    nuevo, vence (P2, con su aviso de una línea), sigue el reply (T2) y limpia los ids sueltos (T1); siempre, arma el registro
    de lo que el bot manda en este toque (las anclas de lo que pregunte)."""
    if not activo_2():
        return
    ud = getattr(context, "user_data", None)
    if ud is None:
        return
    _TOQUE.set(None)
    r = _reg(ud, crear=False)
    if r is not None:                                # lo que dejó el toque anterior: ids de una pregunta que un botón cerró
        r["entradas"][:] = [e for e in r["entradas"] if _viva(e)]
    q = getattr(update, "callback_query", None)
    msg = getattr(update, "message", None)
    tocado = None
    if q is not None:
        tocado = getattr(getattr(q, "message", None), "message_id", None)
    elif msg is not None:
        r = _sincronizar(ud, r)
        avisos = []
        if r is not None:
            avisos = _vencer(ud, r)
            clave = _seguir_reply(ud, r, msg)
            if clave:
                logger.info("B1: un reply despertó la espera %s", clave)
            if not r["entradas"]:
                ud.pop(REGISTRO, None)
        _limpiar_sueltas(ud)
        if avisos:
            logger.info("B1: venció la espera (%d)", len(avisos))
            await msg.reply_text("⏱ Lo que te pedí (%s) venció: tu mensaje sigue por el camino normal." % ", ".join(avisos))
    _TOQUE.set({"ud": ud, "tocado": tocado if isinstance(tocado, int) else None, "enviados": [], "abiertas": [],
                "dormidas": [], "hasta": ahora() + _VENTANA_ANCLAS_S})


def anotar_enviado(mensaje) -> None:
    """Un mensaje que el bot acaba de mandar o editar: si es del toque que abrió una pregunta, es un ancla de ella (T2)."""
    t = _TOQUE.get()
    mid = getattr(mensaje, "message_id", None)
    if t is None or not isinstance(mid, int) or isinstance(mid, bool) or ahora() > t["hasta"]:
        return
    t["enviados"].append(mid)
    del t["enviados"][:-_MAX_ANCLAS]
    for e in t["abiertas"]:
        _anclar(e, [mid])


_ENVIOS = ("send_message", "edit_message_text", "edit_message_caption", "send_photo")


def instalar_anclas(clase=None) -> bool:
    """Envuelve los envíos del bot (por defecto telegram.ext.ExtBot, el de la Application) para anotar los ids de lo que manda
    (anotar_enviado). El envío es el de siempre y devuelve lo mismo; anotar nunca lanza. Idempotente. main() la llama solo con
    la bandera prendida al arrancar."""
    if clase is None:
        from telegram.ext import ExtBot as clase
    hecho = False
    for nombre in _ENVIOS:
        orig = getattr(clase, nombre, None)
        if orig is None or getattr(orig, "_b1_anclas", False):
            continue

        def envolver(orig):
            @functools.wraps(orig)
            async def envio(self, *a, **k):
                r = await orig(self, *a, **k)
                try:
                    anotar_enviado(r)
                except Exception:
                    pass
                return r
            envio._b1_anclas = True
            return envio
        setattr(clase, nombre, envolver(orig))
        hecho = True
    return hecho


def cancelar(user_data):
    """/cancelar: cierra las preguntas (la que toma el próximo mensaje y las dormidas) y los ids sueltos. Los modos no (T3).
    Devuelve (cómo se llaman las que estaban por tomar el próximo mensaje, los modos que siguen abiertos)."""
    r = _sincronizar(user_data, _reg(user_data, crear=False))
    cerradas = []
    if r is not None:
        for e in [e for e in r["entradas"] if not e["modo"]]:
            n = _cerrar(user_data, r, e)
            if n:
                cerradas.append(n)
        if not r["entradas"]:
            user_data.pop(REGISTRO, None)
    _limpiar_sueltas(user_data)
    return cerradas, [m for m in MODOS if abierta(user_data, m)]


async def cmd_cancelar(update, context) -> None:
    """/cancelar (P2). Apagada: no hace nada, como antes de B1.3 (el comando no existía y no tenía respuesta)."""
    if not activo_2():
        return
    cerradas, modos = cancelar(context.user_data)
    txt = ("✖️ Listo, cerré lo que te había pedido (%s)." % ", ".join(cerradas)) if cerradas \
        else "No tenía ninguna pregunta abierta."
    if modos:
        txt += " %s sigue abierto: se cierra con su botón." % " y ".join(_NOMBRE_MODO[m] for m in modos)
    await update.message.reply_text(txt)


# ── B1.4 (B1_DIRIGIDO): lo dirigido gana ────────────────────────────────────────────────────────────────────────────────────

# Cada pregunta de texto, por lo que pide (una prueba exige que cada una esté en una y solo una):
PIDEN_LINK = (                              # un link ES su respuesta (la URL de una foto, las fuentes, el video de una columna)
    "awaiting_vv_links", "awaiting_evt_insumos", "awaiting_enc_notas", "awaiting_nota_manual", "waiting_for_new_source",
    "waiting_for_edit_photo", "awaiting_wm_foto_for", "awaiting_img_url_for", "awaiting_manual_harness_title")
PIDEN_TEXTO = (                             # su respuesta es un texto (un título, una fecha, un ajuste, un ángulo), que puede
    "awaiting_evento_instr", "awaiting_vv_titulo", "awaiting_vv_placa", "awaiting_vv_enfoque",    # traer links adentro
    "awaiting_vvb_adj", "awaiting_vv_mail_adj", "awaiting_vv_dif_txt", "awaiting_tweet_directiva", "awaiting_efem_nombre",
    "awaiting_efem_fecha", "awaiting_efem_angulo", "awaiting_efem_segmento", "awaiting_ajuste_aud", "awaiting_ajuste",
    "awaiting_finde_corr", "awaiting_finde_reprog", "awaiting_ciclaje_horarios", "awaiting_ciclaje_n", "awaiting_frase_header",
    "awaiting_ln_feedback", "awaiting_enc_pregunta", "awaiting_enc_opciones", "awaiting_enc_hora", "awaiting_enc_nl_asunto",
    "awaiting_enc_nl_hora", "awaiting_nm_enfoque", "awaiting_nm_ajuste", "edito_rename_id", "edito_add_tema",
    "awaiting_brief_title_for", "awaiting_brief_prog_for", "awaiting_cola_prog_for", "awaiting_cola_kw_for", "awaiting_kw_for",
    "awaiting_tags_for", "awaiting_inst_for", "waiting_for_edit_title", "waiting_for_frase_ht", "waiting_for_frase_sched_ht",
    "waiting_for_frase_custom_hour", "awaiting_cola_title_for")
# Lo que se queda con una foto (lo que mira handle_photo_message) y con un audio, voz o video (handle_evento_media).
TOMAN_FOTO = FOTO + MODOS + TOMAN_FOTO_DESPUES_DE_LOS_MODOS
TOMAN_AUDIO = ("awaiting_nota_manual",) + MODOS

_URL = re.compile(r"https?://\S+", re.I)


def dirigido() -> bool:
    """B1_DIRIGIDO, solo con B1_ESPERAS_2 (P1: la pregunta que abre la nota nueva gana). Sola, no hace nada."""
    return comandos_menu.bandera(BANDERA_3) and activo_2()


def aviso_al_arrancar() -> None:
    """main() la llama una vez al arrancar: B1_DIRIGIDO sin B1_ESPERAS_2 no tiene efecto, y se dice una sola vez."""
    if comandos_menu.bandera(BANDERA_3) and not activo_2():
        logger.warning("B1_DIRIGIDO necesita B1_ESPERAS_2: sin efecto")


def _palabras_fuera_de_los_links(texto) -> int:
    return len(re.findall(r"\w+", _URL.sub("", texto or "")))


def es_solo_links(texto) -> bool:
    """«Un link pegado solo»: una URL con menos de 4 palabras alrededor. Es lo que el Jefe no toma (agenda_reunion_bot.es_solo_links,
    que desde B1.4 vive acá, igual que antes). No es la regla del link de noticia (es_link_de_noticia)."""
    return bool(_URL.search(texto or "")) and _palabras_fuera_de_los_links(texto) < 4


def es_link_de_noticia(texto, clave=None) -> bool:
    """LA REGLA de B1.4, en un solo lugar: ¿este texto es un link de noticia (una nota nueva) y no la respuesta a la pregunta
    `clave`? Un link de noticia es un mensaje que es SOLO links (ni una palabra fuera de ellos), con una pregunta que no pide
    un link (PIDEN_TEXTO) o sin pregunta. Con una que pide un link (PIDEN_LINK) o un modo, nunca: el link es lo que esperan.
    «Mi título corto https://…» trae un link: es la respuesta; «https://…» sola, una nota nueva."""
    if clave in PIDEN_LINK or clave in MODOS or not _URL.search(texto or ""):
        return False
    return _palabras_fuera_de_los_links(texto) == 0


def _nota_nueva(user_data, texto, clave) -> bool:
    """La regla aplicada a lo abierto: un link de noticia que la pregunta `clave` no pide. Salvo con un modo abierto debajo de
    ella (una pregunta pedida después de /evento o /input_evento, T3): sin la pregunta ese link sería material de la cobertura,
    no una nota nueva, y handle_link no lo puede llevar al modo; lo toma la pregunta, como en B1.3."""
    return es_link_de_noticia(texto, clave) and not any(abierta(user_data, m) for m in MODOS)


def para_el_jefe(texto, mensaje=None) -> bool:
    """El MISMO detector que usa el Jefe (jefe_directivas_bot.FiltroTexto): empieza con «Jefe» (no «Jefe de Gabinete…», sí
    «Jefe de redacción…») o es un reply a un mensaje suyo. Nunca lanza."""
    try:
        import jefe_directivas_bot as _jb
        return _jb.empieza_con_jefe(texto) or (mensaje is not None and _jb.es_respuesta_al_jefe(mensaje))
    except Exception:
        return False


def responde_a(user_data, clave, mensaje) -> bool:
    """¿`mensaje` es un reply a un mensaje con el que el bot hizo la pregunta `clave` (un ancla, T2: al_entrar ya la despertó)?
    Entonces es su respuesta, sea lo que sea: un link solo o un «Jefe, …» también. Nunca lanza."""
    try:
        mid = getattr(getattr(mensaje, "reply_to_message", None), "message_id", None)
        r = _reg(user_data, crear=False) if isinstance(mid, int) else None
        return r is not None and any(e["clave"] == clave and e["dormida"] is None and mid in e["anclas"] for e in r["entradas"])
    except Exception:
        return False


def se_lo_queda(user_data, tipo="texto", texto=None, mensaje=None) -> bool:
    """B1.4: ¿lo que el bot tiene abierto se queda con este mensaje? Lo preguntan la reunión, las entradas v2, el Jefe y /nota
    (agenda_reunion_bot.en_otro_flujo) antes de mandar algo a su fallback. No: el mensaje sigue a su destino y la pregunta queda
    abierta. `tipo`:
      · "foto": sí, si hay abierta una pregunta de foto o un modo (TOMAN_FOTO);
      · "audio" (voz, audio o video): sí, si hay abierta una nota manual o un modo (TOMAN_AUDIO);
      · "jefe" (un «Jefe, …» o un reply a un mensaje del Jefe): solo un modo, o la pregunta si `mensaje` le contesta a ella;
      · "texto" (lo demás): la pregunta o el modo que lo tomaría (que_toma), salvo un link de noticia (_nota_nueva).
        Con `mensaje`, si es para el Jefe (para_el_jefe) cuenta como "jefe". `texto`: el texto, si no viene en `mensaje`.
    Un reply a la pregunta (responde_a) se lo queda ella siempre. Nunca lanza (ante un error, lo de B1.1)."""
    try:
        if tipo == "foto":
            return any(abierta(user_data, k) for k in TOMAN_FOTO)
        if tipo == "audio":
            return any(abierta(user_data, k) for k in TOMAN_AUDIO)
        k = que_toma(user_data)
        if k is None or k in MODOS:
            return k is not None
        if mensaje is not None and responde_a(user_data, k, mensaje):
            return True
        if texto is None and mensaje is not None:
            texto = getattr(mensaje, "text", None)
        if tipo == "jefe" or _nota_nueva(user_data, texto, k):
            return False
        return not (mensaje is not None and para_el_jefe(texto, mensaje))
    except Exception as e:
        logger.warning("esperas: se_lo_queda: %s", type(e).__name__)
        return otro_flujo(user_data, tipo)


def desvio(user_data, texto, mensaje=None):
    """B1.4, al empezar handle_link: lo que no se tiene que comer la pregunta abierta. ("link", nombre): un link de noticia, va
    por el camino del link (una nota nueva); ("jefe", nombre): era para el Jefe y llegó hasta acá (apagado, o no lo tomó),
    se contesta una línea. `nombre`: cómo se llama la pregunta, que sigue abierta. None: lo de siempre (sin pregunta, con
    un modo, o un reply a la pregunta: es su respuesta). Nunca lanza."""
    try:
        k = que_toma(user_data)
        if k is None or k in MODOS or (mensaje is not None and responde_a(user_data, k, mensaje)):
            return None
        que = "link" if _nota_nueva(user_data, texto, k) else ("jefe" if para_el_jefe(texto, mensaje) else None)
        if que:
            logger.info("B1: un mensaje dirigido (%s) pasó de largo la espera %s", que, k)
            return que, describir(k, user_data.get(k))
    except Exception as e:
        logger.warning("esperas: desvio: %s", type(e).__name__)
    return None
