# -*- coding: utf-8 -*-
"""menu_v2.py — el menú de 7 entradas del bot v2 (plan v2.0, fase 4, Anexo O). v1.0 · 30/11/2026

Bandera MENU_V2 (en /etc/mundoempresarial-bot.env + reinicio del bot; sin variable = apagada). Prendida, al arrancar el bot le
manda a Telegram este menú (comandos_menu.MENU_V2) en lugar del de siempre (comandos_menu.MENU). Ningún comando viejo se borra:
todos siguen andando si se escriben; solo dejan de aparecer en el menú. Apagada, el menú es el de siempre y /nota y /propio no
contestan (igual que hoy, que no existen).

Cada entrada delega en un handler que YA existía (nada de motores nuevos):

  /briefing  → main.cmd_briefing                 (sin cambios: ya estaba registrado)
  /nota      → este módulo, cmd_nota:
                 /nota <link o número de una nota de ME>  → main.cmd_publicador (links, republicar, borrar)
                 /nota <link externo> [instrucción]       → el camino del link pegado (main.handle_link; con ENTRADAS_V2,
                                                            entradas_v2.texto: instrucción y varios links para una nota)
                 /nota sola                               → una línea de ayuda
  /estado    → panel_bot.cmd_estado              (sin cambios)
  /propio    → este módulo, cmd_propio:
                 /propio                                  → main.cmd_notamanual (columna: texto, PDF, audio o video)
                 /propio evento <nombre>                  → main.cmd_evento
                 /propio encuesta                         → main.cmd_encuesta
  /frases    → main.cmd_frases                   (sin cambios)
  /agenda    → agenda_reunion_bot.cmd_agenda     (sin cambios; con AGENDA_REUNION=0 no contesta, como siempre)
  /pausa     → panel_bot.cmd_pausa               (sin cambios)

Sin claves ni datos personales: el repo del bot es público.
"""
import logging
import re

import comandos_menu

logger = logging.getLogger("menu_v2")

_DEP = {}                      # los handlers de main.py que pasa `registrar` (así este módulo no importa main)
_ID_O_PROPIA = re.compile(r"^\s*(\d+|https?://(?:[\w-]+\.)*mundoempresarial\.ar(?:[/?#]\S*)?)\s*$", re.I)
_AYUDA_NOTA = ("📰 <b>/nota</b> con un link externo lo hace nota nueva (si escribís algo más, va como instrucción). "
               "Con el link o el número de una nota nuestra te muestro qué hacer con ella: links, republicar o borrar.")


def activo() -> bool:
    return comandos_menu.bandera("MENU_V2")


class _MsgCon:
    """El mensaje de Leo con otro texto (los de Telegram no se pueden modificar): lo demás es el mensaje de verdad."""
    def __init__(self, base, texto):
        self._base, self.text = base, texto

    def __getattr__(self, k):
        return getattr(self._base, k)


class _UpdCon:
    def __init__(self, update, message):
        self._u, self.message, self.effective_message = update, message, message

    def __getattr__(self, k):
        return getattr(self._u, k)


def con_texto(update, texto):
    """Un update igual al de Leo pero con `texto` como texto del mensaje (para pasarle /nota <link> al camino del link pegado)."""
    return _UpdCon(update, _MsgCon(update.message, texto))


async def cmd_nota(update, context):
    if not activo():
        return
    texto = " ".join(getattr(context, "args", None) or []).strip()
    if not texto:
        await update.message.reply_text(_AYUDA_NOTA, parse_mode="HTML")
        return
    if _ID_O_PROPIA.match(texto):
        await _DEP["publicador"](update, context)
        return
    if _en_otro_flujo(context, texto):   # handle_link tomaría el link como la respuesta a lo que el bot está esperando
        await update.message.reply_text("⏸ Estás en medio de otro paso del bot (te estoy esperando una respuesta). Terminalo y "
                                        "mandame el link de nuevo: no cargué nada.")
        return
    try:
        import entradas_v2
        if entradas_v2.activo() and entradas_v2.registrado():     # con ENTRADAS_V2: instrucción y varios links para una nota
            await entradas_v2.h_texto(con_texto(update, texto), context)
            return
    except ImportError:
        pass
    await _DEP["link"](con_texto(update, texto), context)


def _en_otro_flujo(context, texto=None) -> bool:
    """B1.4 (B1_DIRIGIDO): con `texto`, un link de noticia no frena (la pregunta abierta no lo pide: va como nota nueva)."""
    try:
        import agenda_reunion_bot
        return agenda_reunion_bot.en_otro_flujo(getattr(context, "user_data", None), texto=texto)
    except Exception:
        return False


async def cmd_propio(update, context):
    if not activo():
        return
    args = list(getattr(context, "args", None) or [])
    que = args[0].strip().lower() if args else ""
    if que == "evento":
        context.args = args[1:]
        await _DEP["evento"](update, context)
    elif que == "encuesta":
        context.args = args[1:]
        await _DEP["encuesta"](update, context)
    else:
        await _DEP["notamanual"](update, context)


def registrar(app, *, publicador, link, notamanual, evento, encuesta):
    """Registra /nota y /propio (los otros cinco ya estaban registrados). `link(update, context)`: el camino del link pegado."""
    from telegram.ext import CommandHandler
    _DEP.update(publicador=publicador, link=link, notamanual=notamanual, evento=evento, encuesta=encuesta)
    app.add_handler(CommandHandler("nota", cmd_nota))
    app.add_handler(CommandHandler("propio", cmd_propio))
    logger.info("menú v2 registrado (MENU_V2=%s)", "prendida" if activo() else "apagada")
