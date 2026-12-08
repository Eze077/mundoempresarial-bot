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
Lo que NO cambia acá (otros pasos, esperan respuestas de Leo): una espera de texto abierta sigue frenando audios y fotos (B1.4),
no hay vencimiento ni /cancelar (B1.3).

B1.3 (8/12/2026): toda espera se abre con poner() y se cierra con sacar() (y las familias, con una_sola()): main.py ya no
escribe ni saca esas claves por su cuenta (lo exige tests/test_ruteo_b1.py). Hoy hacen exactamente lo de un dict.

Una prueba (tests/test_ruteo_b1.py, sección 6) exige que toda clave `awaiting*`/`waiting*` del código del bot esté
declarada acá, que TEXTO sea exactamente lo que mira handle_link y en su orden, y que FOTO sea lo que mira solo
handle_photo_message."""
import comandos_menu

BANDERA = "B1_ESPERAS"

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
    """La espera que se come el próximo texto (la primera abierta en el orden de handle_link), o None."""
    return next((k for k in TEXTO if abierta(user_data, k)), None)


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
    """Abre la espera `clave` con `valor` (o guarda un id auxiliar). Hoy: user_data[clave] = valor."""
    user_data[clave] = valor


def sacar(user_data, clave, *defecto):
    """Cierra la espera `clave` y devuelve su valor. Hoy: user_data.pop(clave, *defecto) (sin defecto y sin la clave, KeyError)."""
    return user_data.pop(clave, *defecto)


def una_sola(user_data, familia, clave=None):
    """Cierra todas las esperas de `familia` y, si hay `clave`, abre esa (con True): lo que hacían _efem_espera, _nm_espera y
    _vv_espera de main.py, «el bot espera UNA sola cosa a la vez» dentro de una familia."""
    for f in familia:
        sacar(user_data, f, None)
    if clave:
        poner(user_data, clave, True)
