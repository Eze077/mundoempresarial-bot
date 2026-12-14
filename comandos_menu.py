"""Comandos del bot: UNA lista para el menú de Telegram (set_my_commands), el texto de /help y el
informe de uso (informe_uso.py). Antes el /help era un texto escrito a mano que quedó viejo (nombraba
/horarios, /feedback_ver y /cola, que ya no existían, y no nombraba 20 de los 22 del menú).

3/11/2026 (Leo): fuera del menú /stats (solo redirigía a /coladepublicacion), /ciclaje (= /briefing auto),
/vivo e /input_evento (sin uso), /editor (sin uso desde junio) y /fuentes (pasa a un botón de /rutina).
Entra /encuesta (se usaba y no estaba). Los que salen del menú siguen funcionando si se escriben.
19/11/2026 (Leo): entra /pesos (los pesos del 🎯 de las tarjetas del briefing y el piso del editor automático).
30/11/2026 (plan v2.0, Anexo O): MENU_V2, el menú de 7 entradas. Con la bandera MENU_V2 prendida (en el .env del bot +
reinicio: el menú se le manda a Telegram al arrancar) el menú pasa a ser MENU_V2 y todo lo demás queda «fuera del menú»,
andando si se escribe. Apagada (sin variable), el menú es MENU, como siempre. /nota y /propio (menu_v2.py) y /guardados
(entradas_v2.py) solo aparecen en /help con su bandera prendida.
14/12/2026: /higiene deshacer (panel_bot.py), fuera del menú: la vuelta atrás de la higiene de inactivos del boletín."""
import os

_PRENDIDA = {"1", "on", "si", "sí", "true", "vivo"}


def bandera(nombre: str) -> bool:
    """MENU_V2 / ENTRADAS_V2: prendida con 1, on, si, true o vivo; sin variable, apagada. Nunca lanza."""
    try:
        return (os.environ.get(nombre) or "").strip().lower() in _PRENDIDA
    except Exception:
        return False


# Menú v2 (Anexo O): 7 entradas, cada una sobre un handler que ya existía (el mapa está en menu_v2.py).
MENU_V2 = [
    ("briefing", "Briefing: las notas para decidir · /briefing auto = horarios y cantidad"),
    ("nota", "Una nota: link externo → nota nueva · link o número de una nuestra → links, republicar, borrar"),
    ("estado", "Tablero: pausa, pipeline, editor automático, colas de X y Meta, gasto e incidentes"),
    ("propio", "Contenido propio: columna (texto, PDF, audio o video) · /propio evento <nombre> · /propio encuesta"),
    ("frases", "Placa con una frase: /frases <texto>"),
    ("agenda", "Plan del día de la reunión de agenda con el Jefe"),
    ("pausa", "Freno general: bot, publicación, boletín y capa automática · /pausa off la saca"),
]

# (grupo, comando, descripción). El orden es el del menú.
MENU = [
    ("Pipeline editorial", "rutina", "Tu rutina diaria + chequeo de salud y fuentes RSS"),
    ("Pipeline editorial", "pipeline", "Estado del pipeline editorial — todas las etapas · 🗂 cola de publicación"),
    ("Pipeline editorial", "programadas", "Notas programadas — reprogramar o publicar ahora"),
    ("Pipeline editorial", "eventos", "Agenda — boletín semanal + efemérides que vienen"),
    ("Pipeline editorial", "briefing", "Briefing manual — /briefing (notas) · /briefing auto (config)"),
    ("Pipeline editorial", "pesos", "Pesos del 🎯 «calza con ME» de las tarjetas y piso del editor automático"),
    ("Pipeline editorial", "ingesta", "Disparar ingesta manual de fuentes RSS"),
    ("Pipeline editorial", "nutricion", "Briefing de nutrición — alimentar living notes"),
    ("Contenido", "evento", "Cobertura de evento propio — audios, fotos y texto → nota"),
    ("Contenido", "campania", "Campaña de evento en curso — revivir, armar o cancelar"),
    ("Contenido", "frases", "Crear nota con frase inspiradora + imagen"),
    ("Contenido", "encuesta", "Nueva encuesta — pregunta + opciones a las redes"),
    ("Contenido", "notamanual", "Cargar columna de autor (PDF o texto) y publicarla"),
    ("Contenido", "livingnotes", "Catálogo de notas vivas por categoría"),
    ("Contenido", "reel", "Armar el reel de una ficha viva"),
    ("Contenido", "publicador", "Gestionar nota publicada — links, republicar, borrar"),
    ("Contenido", "editar", "Editar una nota ya publicada"),
]

# Registrados pero fuera del menú: siguen andando si se escriben. Van al /help para no olvidarlos.
OCULTOS = [
    ("fuentes", "Fuentes RSS del EDITOR (también: botón 📡 en /rutina) · /fuentes &lt;dominio&gt; = detalle"),
    ("ciclaje", "= /briefing auto: notas por corrida + horarios del briefing automático"),
    ("jefe", "/jefe &lt;texto&gt; — decirle algo al Jefe de redacción (también: «Jefe, …» o contestar a un mensaje suyo, por texto o audio)"),
    ("criterios", "Criterios del Jefe vigentes (los que aprobaste de la propuesta de los lunes) · 🗑 para retirar uno"),
    ("editor", "Agenda temática, descubrimientos, living notes"),
    ("vivo", "Cobertura EN VIVO — nota + redes desde el bot (nunca probado con un evento real)"),
    ("input_evento", "Tandas EN VIVO — texto, audios y fotos para la crónica"),
    ("hilo", "/hilo &lt;URL o ID&gt; — hilo de X de una nota publicada"),
    ("borrar", "/borrar &lt;URL o ID&gt; — borra la nota de la web y de todas las redes (verifica red por red)"),
    ("inst", "/inst &lt;job_id&gt; &lt;texto&gt; — aprobar una nota con instrucciones"),
    ("lector", "Evaluar una nota con el Lector QA"),
    ("kwtemp", "/kwtemp &lt;keyword&gt; [capa:N] [dias:N] — keyword temporal a la agenda"),
    ("reglas", "Reglas editoriales activas y desactivadas"),
    ("publinotas", "Notas comerciales/publicitarias"),
    ("set_frases_base", "Foto con ese texto = nueva plantilla base de /frases"),
    ("creditos", "Estado de los servicios pagos (OpenAI, X, EnvíaloSimple…)"),
    ("testtwitter", "Diagnóstico de la conexión con X"),
    ("desbloquear", "Desbloquear IPs de redaccion.mundoempresarial.ar"),
    ("coladepublicacion", "Cola de publicación, para ver (también /pipeline cola o el botón 🗂 en /pipeline)"),
    ("stats", "(viejo) redirige a /coladepublicacion"),
    ("estado", "Tablero: pausa, pipeline, editor automático, boletín, colas de X y Meta, gasto, incidentes y banderas"),
    ("pausa", "Freno general: frena bot, publicación, boletín y capa automática (persiste) · /pausa off la saca"),
    ("higiene", "/higiene deshacer — devuelve al boletín a los que sacó la higiene de inactivos: muestra cuántos y desde "
                "cuándo, y no cambia nada hasta que tocás el botón"),
    ("STOP", "Pausar el bot (no procesa links ni programados)"),
    ("RESUME", "Reactivar el bot después de /STOP"),
    ("help", "Este listado (también /comandos y /start)"),
    ("nota", "/nota &lt;link&gt; — link externo → nota nueva; link o número de una nota nuestra → links, republicar, borrar"),
    ("propio", "Contenido propio: columna (= /notamanual) · /propio evento &lt;nombre&gt; (= /evento) · /propio encuesta (= /encuesta)"),
    ("guardados", "Lo que guardaste con 📌 para después (mensajes que el bot no supo encaminar)"),
    ("cancelar", "Cierra lo que el bot te preguntó y no contestaste (si no, se cierra solo a los 30 minutos; /evento e "
                 "/input_evento se cierran con sus botones)"),
]

# Comandos que solo existen con su bandera prendida: con la bandera apagada no contestan y no se nombran en /help.
SOLO_CON_BANDERA = {"nota": "MENU_V2", "propio": "MENU_V2", "guardados": "ENTRADAS_V2"}


def _existe(cmd: str) -> bool:
    b = SOLO_CON_BANDERA.get(cmd)
    return b is None or bandera(b)


def menu_telegram() -> list:
    """[(comando, descripción)] para set_my_commands: MENU_V2 con la bandera prendida; MENU, como siempre, si no."""
    if bandera("MENU_V2"):
        return list(MENU_V2)
    return [(c, d) for _g, c, d in MENU]


def texto_ayuda() -> str:
    """/help en HTML, armado de MENU (o MENU_V2) y OCULTOS (no se desactualiza)."""
    out = ["🤖 <b>Bot MundoEmpresarial — comandos</b>", "",
           "📥 <b>Publicar</b>: pegá un link (nota, YouTube, Google News) → scrape + preview + publicación."]
    if bandera("MENU_V2"):
        en_menu = {c for c, _d in MENU_V2}
        out += ["", "<b>Menú</b>"]
        out += [f"/{cmd} — {desc.replace('<', '&lt;').replace('>', '&gt;')}" for cmd, desc in MENU_V2]
        fuera = [(c, d) for _g, c, d in MENU if c not in en_menu] + [(c, d) for c, d in OCULTOS if c not in en_menu]
    else:
        grupo = None
        for g, cmd, desc in MENU:
            if g != grupo:
                out += ["", f"<b>{g}</b>"]
                grupo = g
            out.append(f"/{cmd} — {desc}")
        fuera = list(OCULTOS)
    out += ["", "<b>Fuera del menú</b> (se escriben a mano)"]
    out += [f"/{cmd} — {desc}" for cmd, desc in fuera if _existe(cmd)]
    return "\n".join(out)
