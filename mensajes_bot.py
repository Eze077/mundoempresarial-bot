# -*- coding: utf-8 -*-
"""B1.6 (8/12/2026): los mensajes de Leo (texto, voz o audio, foto, documento, video) los reparte un despachador por tipo que
recorre una lista declarada, en lugar de 15 handlers de PTB en el grupo 0 que se pasan el mensaje por adentro (`fallback`).

Bandera B1_MENSAJES (comandos_menu.bandera, como las otras B1; en /etc/mundoempresarial-bot.env; sin variable = apagada). Se
lee UNA vez, al arrancar (main), porque cambia el registro de handlers: cambiarla pide reiniciar el bot.
  · apagada: los registros y los `fallback` de siempre, exactamente como antes (main.py y los satélites no cambian de camino);
  · prendida:
    - 5 handlers de mensajes (uno por tipo) en lugar de 15: la reunión, entradas v2 y el Jefe no registran handlers de
      mensajes; le dan a este módulo sus pasos (registrar(..., pasos=lista)), cada uno con su quiere() y su atender();
    - T4: ningún handler toma un mensaje editado (guarda_editados(), lo primero del grupo 0);
    - T5: un comando que no existe contesta «No conozco /x — /comandos» (no le roba a ninguno: todos los comandos se
      registran antes, y en PTB atiende el primero que coincide).

LA LISTA (ORDEN), la misma para todos los tipos; cada tipo usa los pasos que tiene:
  pausa     el bot está en pausa → el camino de siempre (que avisa la pausa).
  reply     (texto) un reply al mensaje con el que el bot hizo la pregunta abierta (T2) → el camino de siempre: es su respuesta.
  dirigido  lo que es para el Jefe sin tener que escucharlo: un texto «Jefe, …» o un reply a un mensaje suyo, una foto con
            epígrafe «Jefe, …» (con su filtro de siempre: ni con la reunión abierta ni con su bandera apagada).
  pregunta  lo que se queda lo que el bot tiene abierto (agenda_reunion_bot.en_otro_flujo, la regla de siempre con sus
            banderas B1_ESPERAS y B1_DIRIGIDO) → el camino de siempre, donde lo toma esa pregunta.
  reunion   la reunión de agenda abierta: texto y voz.
  entradas  entradas v2: lo suelto (texto, nota de voz, foto, documento) y lo reenviado con links en el epígrafe.
  escucha   (voz) el Jefe escucha las notas de voz y los audios que nadie tomó, para ver si empiezan con «Jefe». Una voz no se
            sabe si es para el Jefe sin transcribirla: va después de entradas v2, que ya le pasa las sueltas (si fuera
            antes, una nota suelta se transcribiría dos veces).
  siempre   el camino de siempre de cada tipo (main.py): handle_link, la foto de /set_frases_base o handle_photo_message,
            _media_suelta (voz, audio y video) y handle_document.
Gana el primer paso cuyo quiere() da verdadero; su atender() hace lo de siempre (lo que no termina de poder hacer lo sigue
mandando a su camino de siempre, como antes). El quiere() de un paso de satélite es su filtro de antes y no lo que su handler
le pasaba a su fallback antes de mirar nada (la pausa o una pregunta abierta: cede): lo que antes «pasaba de largo», ahora
no lo quiere y sigue la lista. pausa, reply y pregunta son esas mismas preguntas, dichas una vez para todos.

Lo que esto no toca: el grupo -2 (registro_tg_bot), el grupo -1 (main._solo_admin), los comandos, los botones (ruteo_botones)
ni handle_button."""
import logging

from telegram.ext import MessageHandler, filters

import agenda_reunion_bot as _AB
import comandos_menu
import esperas_bot

logger = logging.getLogger("mensajes_bot")

BANDERA = "B1_MENSAJES"

ORDEN = ("pausa", "reply", "dirigido", "pregunta", "reunion", "entradas", "escucha", "siempre")

# Cada tipo, con el filtro de su handler (sin los editados: T4). Lo mismo que miraban los 15 de antes, sin superponerse.
TIPOS = {
    "texto": filters.TEXT,
    "voz": filters.VOICE | filters.AUDIO,
    "foto": filters.PHOTO,
    "documento": filters.Document.ALL,
    "video": filters.VIDEO,
}

# Cómo pregunta cada tipo si lo abierto se lo queda: lo que preguntaban sus handlers (la reunión, para el texto; todos
# «audio» para voz, audio y video; «foto» para la foto; entradas v2, sin texto, para un documento).
_TIPO_ESPERA = {"texto": "texto", "voz": "audio", "video": "audio", "foto": "foto", "documento": "texto"}

NO_CONOZCO = "No conozco %s — /comandos"


def activo() -> bool:
    return comandos_menu.bandera(BANDERA)


class Paso:
    """Un paso de la lista: `quiere(update, context) -> bool` (None: siempre) y `atender(update, context)` (None: el camino de
    siempre del tipo)."""
    __slots__ = ("paso", "tipos", "quiere", "atender", "nombre")

    def __init__(self, paso, tipos, quiere, atender, nombre):
        if paso not in ORDEN or not tipos or set(tipos) - set(TIPOS):
            raise ValueError("paso %r para %r: no está en ORDEN/TIPOS" % (paso, tipos))
        self.paso, self.tipos, self.quiere, self.atender, self.nombre = paso, tuple(tipos), quiere, atender, nombre

    def __repr__(self):
        return "Paso(%s: %s)" % (self.paso, self.nombre)


def paso(paso, tipos, quiere, atender, nombre) -> Paso:
    return Paso(paso, tipos, quiere, atender, nombre)


def si(*filtros, cede=None):
    """El quiere() de un paso de satélite: sus filtros de PTB (MessageFilter, mirados sobre el mensaje) y no lo que su handler
    le cede a su fallback antes de mirar nada (`cede(update, context)`)."""
    def quiere(update, context) -> bool:
        m = update.message
        return all(f.filter(m) for f in filtros) and not (cede is not None and cede(update, context))
    return quiere


# ── los pasos propios (pausa, reply, pregunta) ─────────────────────────────────────────────────────────────────────────────

def _pausa(pausado):
    def quiere(update, context) -> bool:
        return bool(pausado and pausado())
    return quiere


def _reply(update, context) -> bool:
    """T2: un reply al mensaje con el que el bot hizo la pregunta que se come el próximo texto (al_entrar ya la despertó)."""
    ud = getattr(context, "user_data", None)
    k = esperas_bot.que_toma(ud) if ud is not None else None
    return k is not None and esperas_bot.responde_a(ud, k, update.message)


def _pregunta(tipo):
    como = _TIPO_ESPERA[tipo]

    def quiere(update, context) -> bool:
        ud = getattr(context, "user_data", None)
        if tipo == "texto":
            return bool(_AB.en_otro_flujo(ud, como, mensaje=update.message))
        return bool(_AB.en_otro_flujo(ud, como))
    return quiere


# ── T5: el comando que no existe ───────────────────────────────────────────────────────────────────────────────────────────

def comando(message):
    """El «/x» del mensaje si empieza con un comando (como lo ve PTB, filters.COMMAND: una entidad bot_command en la posición
    0), o None."""
    ents = getattr(message, "entities", None) or ()
    if not ents or getattr(ents[0], "type", None) != "bot_command" or getattr(ents[0], "offset", None) != 0:
        return None
    return (getattr(message, "text", None) or "")[:ents[0].length] or None


# ── el despachador ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def lista(pasos, tipo, pausado=None):
    """Los pasos de `tipo`, en el ORDEN declarado (dentro de un mismo paso, en el orden en que se registraron)."""
    propios = [Paso("pausa", TIPOS, _pausa(pausado), None, "pausa"),
               Paso("reply", ("texto",), _reply, None, "reply a la pregunta abierta"),
               Paso("pregunta", TIPOS, _pregunta(tipo), None, "pregunta abierta")]
    todos = [p for p in propios + list(pasos) if tipo in p.tipos]
    return sorted(todos, key=lambda p: ORDEN.index(p.paso))          # sorted es estable


def quien(pasos_de_tipo, update, context):
    """El paso que atiende este mensaje (el primero que lo quiere), sin atenderlo. Para el ensayo en seco."""
    for p in pasos_de_tipo:
        if p.quiere is None or p.quiere(update, context):
            return p
    return None


def despachador(tipo, pasos_de_tipo):
    siempre = [p for p in pasos_de_tipo if p.paso == "siempre"]
    if not siempre or siempre[-1].quiere is not None:
        raise ValueError("%s: el último paso tiene que ser un camino de siempre que tome todo" % tipo)

    async def camino_de_siempre(update, context):
        return await quien(siempre, update, context).atender(update, context)

    async def despachar(update, context):
        m = update.message
        if tipo == "texto":
            c = comando(m)
            if c:                                       # T5: si llegó hasta acá, ningún CommandHandler lo tomó
                logger.info("B1.6: comando desconocido")
                await m.reply_text(NO_CONOZCO % c)
                return
        p = quien(pasos_de_tipo, update, context)
        return await (p.atender or camino_de_siempre)(update, context)

    despachar.__name__ = despachar.__qualname__ = "despachar_" + tipo
    despachar.pasos = tuple(pasos_de_tipo)
    return despachar


def registrar(app, pasos, *, pausado=None):
    """Los 5 handlers de mensajes, uno por tipo, en este punto del grupo 0 (después de todos los comandos: así el de texto
    solo ve los comandos que no existen). `pasos`: los de los satélites y los caminos de siempre de main.py."""
    pasos = list(pasos)
    for tipo, filtro in TIPOS.items():
        app.add_handler(MessageHandler(filtro & ~filters.UpdateType.EDITED, despachador(tipo, lista(pasos, tipo, pausado))))
    logger.info("B1.6: los mensajes, por el despachador (B1_MENSAJES): %d pasos", len(pasos))


async def ignorar_editado(update, context):
    """T4: un mensaje editado no lo atiende nadie. Este handler se lo queda (en PTB atiende uno solo por grupo) y no hace nada."""
    logger.debug("B1.6: mensaje editado, ignorado")


def guarda_editados(app):
    """T4. Lo PRIMERO del grupo 0 (antes de los comandos, que en PTB también toman un comando editado): un mensaje editado no
    llega a ningún otro handler del grupo 0. Los grupos -2 (registro) y -1 (_solo_admin) lo siguen viendo como antes."""
    app.add_handler(MessageHandler(filters.UpdateType.EDITED, ignorar_editado))
