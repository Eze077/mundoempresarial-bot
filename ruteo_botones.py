# -*- coding: utf-8 -*-
"""B1.2 (7/12/2026): de quién es cada botón y qué pasa con el que no es de nadie.

TABLA: cada prefijo de callback_data → su dueño, registrados acá, juntos y en orden (registrar()), y main.handle_button al
último. Un dueño puede traer su formato estricto: el patrón de PTB es solo el prefijo y el formato se valida acá adentro;
con el prefijo y otro formato, el botón sigue a handle_button (lo mismo que cuando el patrón estricto no coincidía).

Las ramas de main.handle_button están declaradas acá (EXACTOS y PREFIJOS). tests/test_ruteo_b1.py exige que sean exactamente
las del código: una rama nueva en handle_button sin anotar acá rompe la prueba.

P4 de Leo (7/12): un botón que llega a handle_button sin rama (uno viejo, o de algo retirado) se contesta UNA vez, al entrar,
con la alerta «Ese botón ya no hace nada», y el mensaje queda como está. Antes caía al final de handle_button, que
reemplazaba el mensaje por «Error: no hay nota pendiente.».

B1.7 (14/12/2026), cierre: la bandera B1_BOTONES, con la que entró P4, queda fija, prendida. El bot ya no la lee: ponerla en
el entorno, en 0 o en 1, no cambia nada. Con ella se fueron las ramas que handle_button guardaba para lo retirado (h_ed_, la
edición semanal vieja; h_bol_, el boletín viejo; h_agtrule_, las reglas de agentes): esos botones, si quedan en un mensaje
viejo del chat, son botones sin rama.

Este archivo no tiene claves ni datos personales: el repo del bot es público."""
import functools
import logging
import re

logger = logging.getLogger("ruteo_botones")

ALERTA = "Ese botón ya no hace nada"

# Los botones con dueño propio, en el orden en que se registran (en PTB, dentro de un grupo atiende el primero que coincide;
# ningún prefijo de acá es el comienzo de otro de la tabla ni de una rama de handle_button). El dueño se busca por el primer
# prefijo de cada fila: main.py y cada módulo lo dan con su botones() (handler, o (handler, formato estricto)).
TABLA = (
    ("pz_",), ("h_pesos",),                                                 # panel_bot: ⏸ /pausa y /pesos
    ("edito_",), ("pubx_",),                                                # main: editor de temas y publicar en X
    ("agd_", "agf_"),                                                       # agenda_reunion_bot: la reunión y sus frases
    ("gv2_",),                                                              # entradas_v2: 📌 guardados (estricto)
    ("jfd_",), ("jen_",),                                                   # jefe_directivas_bot (jen_: tablero, estricto)
    ("jcr_",),                                                              # jefe_criterio_bot (estricto)
    ("thread_",), ("src_", "srcdel_"), ("edit_", "setcat_", "pubtoggle_", "pub_execute"), ("fap_",), ("nm_",), ("ev_",),
    ("iev_",), ("vv",), ("efem_",), ("desbloq_",), ("ortit:",),             # main (ortit: estricto)
    ("fpd_",), ("pfc_",), ("h_coti_salto:",), ("h_rad_",),                  # botones_harness_bot (estrictos)
)

# Las ramas de main.handle_button: query.data == valor (o `in` una tupla) …
EXACTOS = frozenset((
    "pip_close", "pip_refresh", "pip_cmd_briefing", "pip_cmd_ingesta", "pip_cmd_redaccion", "pip_cola_pub",
    "rutina_check", "rutina_fuentes",
    "xc_visto", "xc_fix",
    "enc_tg", "enc_x", "enc_li", "enc_fb", "enc_ig", "enc_wa", "enc_tognl", "enc_nl_asunto", "enc_nl_cancel", "enc_nl_send",
    "enc_nl_conf", "enc_nl_sched", "enc_cancel", "enc_foto_auto", "enc_foto_manual", "enc_sched", "enc_pub",
    "frase_cancel", "frase_pub", "frase_schedule", "fs_back_to_preview", "fs_to_ht", "fs_confirm_ht", "fs_change_ht_pre",
    "fs_morning", "fs_noon", "fs_evening", "fs_custom", "fs_hour_write", "fs_confirm_custom", "frase_tweet", "frase_no_tweet",
    "frase_change_ht", "frase_set_kicker", "frase_set_tag", "frase_set_texto",
))
# … y query.data.startswith(prefijo), una línea por rama, en el orden de handle_button.
PREFIJOS = (
    "pip_stage_",
    "h_imp_save:", "h_imp_skip:",
    "h_edit_apply:", "h_edit_skip:",
    "h_vent_",
    "h_sup_patch:", "h_sup_patchok:", "h_sup_revert:",
    "h_sup_apply:", "h_sup_skip:",
    "h_gsc_ok:", "h_gsc_no:",
    "h_c1_undo:",
    "h_c1_causa:",
    "h_aud_ok:", "h_aud_fix:", "h_aud_ajustar:",
    "h_recic_301:", "h_recic_banner:", "h_recic_no:",
    "h_gsc_ln_ok:", "h_gsc_ln_esqueleto:", "h_gsc_ln_no:", "h_gsc_lnref:",
    "h_gsc_ln_ajustar:",
    "h_arca_prom:",
    "h_edit_ajustar:", "h_sup_ajustar:", "h_reco_ajustar:", "h_imp_ajustar:", "h_esq_ajustar:", "h_gsc_ajustar:",
    "h_reco_ok:", "h_reco_no:", "h_reco_fix:",
    "h_reco_exp:",
    "h_esq_ok:", "h_esq_no:", "h_esq_rev:",
    "h_canalwa_ok:",
    "h_evt_build:", "h_evt_no:",
    "h_evt_redes:",
    "h_evt_insumos:",
    "h_preview:",
    "h_prerelease:",
    "h_evt_finalizar:", "h_evt_cancel:",
    "h_lnm:",
    "h_ln_ok:", "h_ln_no:", "h_ln_comp:", "h_ln_fb:",
    "h_reel:",
    "h_reelp:",
    "h_lnb:",
    "h_bv2_", "h_bhg_", "h_ea_",
    "h_gd_",
    "enc_nl_base:",
    "h_tip_accept:", "h_tip_skip:", "h_tip_fix:", "h_tip_qaok:",
    "h_rw_apply:", "h_rw_skip:",
    "h_nut_rebrief:",
    "h_sa_",
    "h_cola_", "h_social_",
    "h_img_",
    "h_cur_",
    "redaccion_2fa_",
    "frase_toggle_", "fs_day_", "fs_h_",
)


# B4.2 (17/12/2026): botones de la tarjeta del briefing y de la cola que ya no arma nadie (ni el bot ni el harness; sin un solo
# toque en la medición de uso) y cuyas ramas se borraron. Los prefijos h_cur_ y h_cola_ siguen en PREFIJOS (los demás botones
# de esos grupos andan), así que un botón viejo con uno de estos nombres se contesta acá, como cualquiera sin rama.
MUERTOS_B4 = frozenset((
    "h_cur_like", "h_cur_dislike", "h_cur_portada", "h_cur_cats", "h_cur_setcat", "h_cur_tags", "h_cur_fmt",
    "h_cola_prog", "h_cola_prog_set", "h_cola_list", "h_cola_close_list",
    "h_cur_reject", "h_cur_auto_cfg_n", "h_cur_auto_cfg_noop",
))


def tiene_rama(data) -> bool:
    """¿handle_button tiene una rama para este botón?"""
    d = data if isinstance(data, str) else ""
    if d.split(":", 1)[0] in MUERTOS_B4:
        return False
    return d in EXACTOS or d.startswith(PREFIJOS)


async def sin_dueno(query) -> None:
    """P4: la alerta, y el mensaje como está. Nunca lanza (un toque tardío tras un reinicio ya no se puede contestar)."""
    logger.info("botón sin handler: %s", (getattr(query, "data", None) or "")[:30])
    try:
        await query.answer(ALERTA, show_alert=True)
    except Exception as e:
        logger.debug("botón sin dueño: answer: %s", e)


def patron(prefijos) -> str:
    """El patrón de PTB de una fila de TABLA: solo el prefijo."""
    alt = [re.escape(x) for x in prefijos]
    return "^" + alt[0] if len(alt) == 1 else "^(?:%s)" % "|".join(alt)


def con_formato(handler, formato, final):
    """`handler` con su formato estricto validado adentro: un botón con el prefijo y otro formato no es suyo y sigue a `final`
    (handle_button, que lo contesta con P4). Conserva el nombre del handler (los registros lo muestran)."""
    if not formato:
        return handler
    regex = re.compile(formato)

    @functools.wraps(handler)
    async def handle(update, context):
        if regex.match(getattr(update.callback_query, "data", None) or ""):
            return await handler(update, context)
        return await final(update, context)
    handle.formato = regex   # para las pruebas (tests/test_ruteo_b1.py modela quién atiende cada botón)
    return handle


def registrar(app, duenos, final):
    """Registra los botones de TABLA en su orden y `final` (main.handle_button) al último, para todo lo demás. `duenos`: primer
    prefijo de la fila → handler o (handler, formato estricto). Una fila sin dueño (un módulo que no se pudo importar) no se
    registra: sus botones siguen a `final`, como antes."""
    from telegram.ext import CallbackQueryHandler
    primeros = {fila[0] for fila in TABLA}
    for k in sorted(set(duenos) - primeros):
        logger.warning("botón %s sin fila en ruteo_botones.TABLA: no se registra", k)
    for fila in TABLA:
        d = duenos.get(fila[0])
        if d is None:
            continue
        handler, formato = d if isinstance(d, tuple) else (d, None)
        app.add_handler(CallbackQueryHandler(con_formato(handler, formato, final), pattern=patron(fila)))
    app.add_handler(CallbackQueryHandler(final))
