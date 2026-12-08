# -*- coding: utf-8 -*-
"""B1.5 (8/12/2026): las ramas de las esperas de texto, fuera de main.handle_link. Es una mudanza: la conducta no cambia.

Cada función es una rama de las de handle_link con el mismo código de siempre (comentarios incluidos). Si su espera está
abierta, la rama hace lo suyo y termina en un `return` (None), como antes; si no, la función devuelve NotImplemented y
handle_link prueba con la siguiente (como los operadores de Python: «esto no es mío, probá con el otro»). handle_link las
llama en ORDEN, el de siempre: el de esperas_bot.TEXTO, con el guardado del chat del operador en su lugar (entre el ajuste
y el resumen del finde).

Los cuerpos usan los nombres de main.py (sus funciones, _esp, _nh, logger, …) y NO importan main: en producción main.py
corre como __main__ y un `import main` cargaría una segunda copia, con otros globals. main.py ata estas funciones a SUS
globals al cargar (atar(globals())), como les pasa sus handlers a los satélites al registrar: así cada nombre es el mismo
de siempre, también lo que una prueba le cambia a main. Por eso este archivo no tiene imports para los cuerpos.

RAMAS: cada espera de texto declarada en esperas_bot.TEXTO → la función que la atiende (las cuatro del panel de /vivo y las
cuatro de las efemérides comparten una, como antes). tests/test_ruteo_b1.py exige que sean exactamente las de
esperas_bot.TEXTO, en el orden de ORDEN; tests/b15_mudanza.py compara cada cuerpo con su rama de handle_link de antes de
la mudanza (4e5d384)."""
import types


async def awaiting_evento_instr(update, context, text_in):
    # ── /evento: capturar instrucción / texto / link de una cobertura activa ────
    if context.user_data.get("awaiting_evento_instr"):
        _esp.sacar(context.user_data, "awaiting_evento_instr", None)
        _ev = context.user_data.get("evento")
        if _ev is not None:
            _ev["instr"] = text_in
            await update.message.reply_text(
                "📝 Instrucción guardada para el evento.",
                parse_mode="HTML", reply_markup=_evento_kb())
        return
    return NotImplemented


async def evento(update, context, text_in):
    if context.user_data.get("evento") is not None and not _esp.cede(context.user_data, "evento"):   # T3 (B1_ESPERAS_2)
        await _evento_add_text(update, context, text_in)
        return
    return NotImplemented


async def awaiting_vv_panel(update, context, text_in):
    # ── /vivo: capturar campos del panel de preparación (título, placa, enfoque, links) ──
    _vvc = next((c for c in ("titulo", "placa", "enfoque", "links")
                 if context.user_data.get(f"awaiting_vv_{c}")), None)
    if _vvc:
        _esp.sacar(context.user_data, f"awaiting_vv_{_vvc}", None)
        await _vv_capturar_texto(update, context, _vvc, text_in)
        return
    return NotImplemented


async def awaiting_vvb_adj(update, context, text_in):
    # ── /vivo: ajuste puntual sobre un bloque redactado en /input_evento ─────────
    if context.user_data.get("awaiting_vvb_adj"):
        _esp.sacar(context.user_data, "awaiting_vvb_adj", None)
        await _vvb_ajustar(update, context, text_in)
        return
    return NotImplemented


async def awaiting_vv_mail_adj(update, context, text_in):
    # ── /vivo mail: ajuste puntual sobre la propuesta de newsletter ──────────────
    if context.user_data.get("awaiting_vv_mail_adj"):
        _esp.sacar(context.user_data, "awaiting_vv_mail_adj", None)
        await _vv_mail_ajustar(update, context, text_in)
        return
    return NotImplemented


async def awaiting_vv_dif_txt(update, context, text_in):
    # ── /vivo difundir: nuevo texto de la re-difusión ─────────────────────────────
    if context.user_data.get("awaiting_vv_dif_txt"):
        _esp.sacar(context.user_data, "awaiting_vv_dif_txt", None)
        await _vv_dif_texto_capturar(update, context, text_in)
        return
    return NotImplemented


async def input_evento(update, context, text_in):
    # ── /input_evento: texto de una tanda EN VIVO ────────────────────────────────
    if context.user_data.get("input_evento") is not None and not _esp.cede(context.user_data, "input_evento"):   # T3
        await _iev_add_text(update, context, text_in)
        return
    return NotImplemented


async def awaiting_tweet_directiva(update, context, text_in):
    # ── Nota desde tweet: capturar la directiva (el ángulo) ──────────────────────
    if context.user_data.get("awaiting_tweet_directiva"):
        _esp.sacar(context.user_data, "awaiting_tweet_directiva", None)
        _tw = context.user_data.pop("tweet_nota", None)
        if not _tw:
            await update.message.reply_text("⚠️ Se perdió el tweet. Reenviá el link.")
            return
        _directiva = "" if text_in.strip() == "-" else text_in.strip()
        await _crear_nota_tweet(update, context, _tw, _directiva)
        return
    return NotImplemented


async def awaiting_efem(update, context, text_in):
    # ── Panel de nueva efeméride: capturar nombre/fecha/ángulo/segmento por texto ──
    _efc = next((c for c in ("nombre", "fecha", "angulo", "segmento")
                 if context.user_data.get(f"awaiting_efem_{c}")), None)
    if _efc:
        _esp.sacar(context.user_data, f"awaiting_efem_{_efc}", None)
        _efd = context.user_data.get("efem")
        if _efd is not None:
            if _efc == "fecha":
                _nh.en_path(agents=True)
                import eventos as _eve
                _nf = _eve._norm_fecha(text_in)
                if not _nf:
                    await update.message.reply_text(
                        "Fecha inválida. Usá DD/MM (ej: 29/07). Tocá 📅 Fecha y probá de nuevo.")
                    return
                _efd["fecha"] = _nf
            else:
                _efd[_efc] = text_in.strip()
            await _efem_redraw(context, _efd)
        return
    return NotImplemented


async def awaiting_ajuste_aud(update, context, text_in):
    # ── ✏️ Ajustar sobre una ALERTA del auditor: Leo escribe qué quiere que se haga ──
    # No hay propuesta que reformular acá (una alerta es un hecho, no una sugerencia), así
    # que su texto se guarda como pedido con el detalle técnico adjunto. Directiva Leo 29/7.
    if context.user_data.get("awaiting_ajuste_aud"):
        _ajau = _esp.sacar(context.user_data, "awaiting_ajuste_aud")
        import json as _jsau2, datetime as _dtau2
        _Hau = "/opt/me-harness"
        try:
            try:
                _ctxau = _jsau2.load(open(f"{_Hau}/alertas_ctx.json", encoding="utf-8"))
            except Exception:
                _ctxau = {}
            try:
                _pedau = _jsau2.load(open(f"{_Hau}/alertas_pedidos.json", encoding="utf-8"))
            except Exception:
                _pedau = {}
            _cau = _ctxau.get(_ajau["fp"], {})
            _pedau[_ajau["fp"]] = {
                "ts": _dtau2.datetime.now(_dtau2.timezone.utc).isoformat(),
                "señales": _cau.get("señales", []),
                "resumen": _cau.get("resumen", ""),
                "detalle": _cau.get("detalle", {}),
                "pedido_de_leo": text_in,
                "estado": "pendiente",
            }
            _jsau2.dump(_pedau, open(f"{_Hau}/alertas_pedidos.json", "w", encoding="utf-8"),
                        ensure_ascii=False)
            await update.message.reply_text(
                "📝 Anotado. Queda en la cola de pedidos con el detalle técnico de la alerta.")
        except Exception as _e:
            await update.message.reply_text(f"No pude guardarlo: {str(_e)[:120]}")
        return
    return NotImplemented


async def awaiting_ajuste(update, context, text_in):
    # ── ✏️ Ajustar (opinar/complementar) una propuesta: editor/supervisor/reco/impacto ──
    # Leo tocó "✏️ Ajustar" en una propuesta y ahora escribe su criterio. El agente reformula
    # la propuesta incorporándolo, la persiste revisada y la RE-MANDA con los botones (por
    # tg_notify, desde el harness). Acá solo disparamos + avisamos (freeze-safe: to_thread).
    if context.user_data.get("awaiting_ajuste"):
        _aj   = _esp.sacar(context.user_data, "awaiting_ajuste")
        _flow = _aj.get("flow"); _aid = _aj.get("id"); _aidx = _aj.get("idx", 0)
        _nh.en_path(agents=True)
        await update.message.reply_text("🔄 Reformulando la propuesta con tu ajuste…")

        def _do_reformular():
            if _flow == "edit":
                import editor as _m; return _m.reformular(_aid, _aidx, text_in)
            if _flow == "sup":
                import supervisor as _m; return _m.reformular(_aid, _aidx, text_in)
            if _flow == "reco":
                import direccion as _m; return _m.reformular_reco(_aid, text_in)
            if _flow == "esq":
                import direccion as _m; return _m.reformular_esquema(_aid, text_in)
            if _flow == "imp":
                import impacto as _m; return _m.reformular(_aid, _aidx, text_in)
            if _flow == "gsc":
                import gsc as _m; return _m.reformular(_aid, text_in)
            if _flow == "gscln":
                import gsc as _m; return _m.reformular_ln(_aid, text_in)
            return None

        try:
            res = await asyncio.wait_for(asyncio.to_thread(_do_reformular), timeout=90)
            if not res:
                await update.message.reply_text("⚠️ No pude reformular (GPT o dato faltante). Probá de nuevo.")
        except Exception as _e:
            await update.message.reply_text(f"⚠️ Error reformulando: {str(_e)[:150]}")
        return
    return NotImplemented


async def chat_del_operador(update, context, text_in):
    # Guardar chat_id del operador para reportes
    if not ADMIN_CHAT_ID:
        _persist_admin_chat_id(str(update.message.chat_id))
    return NotImplemented


async def awaiting_finde_corr(update, context, text_in):
    # ── Resumen finde (flujo 8AM): correcciones / reprogramar hora ──────────────
    if context.user_data.get("awaiting_finde_corr"):
        _fdate = _esp.sacar(context.user_data, "awaiting_finde_corr")
        import sqlite3 as _sqf
        from datetime import datetime as _dtf
        _b3 = _nh.broker_3()   # B2.3: con NOTAS_HARNESS_3 lo hace el broker (mismo SQL); apagada, lo de siempre
        if _b3 is not None:
            _r_f = _b3.finde_approval_cambiar(_fdate, status="corregir", feedback=text_in)
            if _r_f != "ok":   # ya salió (o no hay resumen de ese día): no cambió nada
                await update.message.reply_text(_nh.texto_finde(_r_f))
                return
        else:
            with _sqf.connect(_HDB) as _c:
                _c.execute("UPDATE finde_approval SET status='corregir', feedback=?, updated_at=? WHERE date=?",
                           (text_in, _dtf.utcnow().isoformat(), _fdate))
        await update.message.reply_text("✏️ Listo, rehago el texto con tus indicaciones y te lo reenvío para revisar.")
        return
    return NotImplemented


async def awaiting_finde_reprog(update, context, text_in):
    if context.user_data.get("awaiting_finde_reprog"):
        _fdate = _esp.sacar(context.user_data, "awaiting_finde_reprog")
        import re as _ref, sqlite3 as _sqf
        from datetime import datetime as _dtf
        m = _ref.match(r'^(\d{1,2}):(\d{2})$', text_in.strip())
        if not m:
            _esp.poner(context.user_data, "awaiting_finde_reprog", _fdate)
            await update.message.reply_text("Hora inválida. Escribila como HH:MM (ej: 10:30):")
            return
        hh, mm = int(m.group(1)), int(m.group(2))
        _b3 = _nh.broker_3()   # B2.3: con NOTAS_HARNESS_3 lo hace el broker (mismo SQL); apagada, lo de siempre
        if _b3 is not None:
            _r_f = _b3.finde_approval_cambiar(_fdate, publish_at=f"{_fdate}T{hh:02d}:{mm:02d}:00")
            if _r_f != "ok":   # ya salió (o no hay resumen de ese día): no cambió nada
                await update.message.reply_text(_nh.texto_finde(_r_f))
                return
        else:
            with _sqf.connect(_HDB) as _c:
                _c.execute("UPDATE finde_approval SET publish_at=?, updated_at=? WHERE date=?",
                           (f"{_fdate}T{hh:02d}:{mm:02d}:00", _dtf.utcnow().isoformat(), _fdate))
        await update.message.reply_text(f"🕘 Reprogramado: el resumen sale a las {hh:02d}:{mm:02d}.")
        return
    return NotImplemented


async def awaiting_ciclaje_horarios(update, context, text_in):
    # ── Ciclaje del briefing: recibir los horarios nuevos y guardar la config ──
    if context.user_data.get("awaiting_ciclaje_horarios"):
        _esp.sacar(context.user_data, "awaiting_ciclaje_horarios")
        import re as _rec
        slots = [s.strip() for s in text_in.replace(";", ",").split(",") if s.strip()]
        ok = [s for s in slots if _rec.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", s)]
        ok = [f"{int(s.split(':')[0]):02d}:{s.split(':')[1]}" for s in ok]
        if not ok or len(ok) != len(slots):
            # NO re-armar el flag: si el texto no es una lista de horarios, se cancela
            # (si se re-armara, este bloque se tragaría URLs/títulos que Leo mande después).
            await update.message.reply_text(
                "Eso no parece una lista de horarios — ciclaje SIN cambios. "
                "Para reintentar, tocá 🕘 Cambiar horarios de nuevo (ej: 08:00, 13:00, 19:00).")
            return
        _nh.en_path()
        from agents import curador as _curc
        _curc.save_briefing_config({"horarios": sorted(set(ok))})
        await update.message.reply_text(
            _curc.ciclaje_texto() + "\n\n✅ Horarios actualizados — el tick ya corre con esto.",
            parse_mode="HTML", reply_markup=None)
        return
    return NotImplemented


async def awaiting_ciclaje_n(update, context, text_in):
    # -- Ciclaje: recibir la CANTIDAD de notas por corrida (numero manual) --
    if context.user_data.get("awaiting_ciclaje_n"):
        _esp.sacar(context.user_data, "awaiting_ciclaje_n")
        _num = "".join(ch for ch in text_in if ch.isdigit())
        if not _num or not (1 <= int(_num) <= 20):
            await update.message.reply_text(
                "Ese no parece un numero valido (1 a 20). Toca Notas de nuevo para reintentar.")
            return
        _nh.en_path()
        from agents import curador as _curn
        _curn.save_briefing_config({"n": int(_num)})
        await update.message.reply_text(
            _curn.ciclaje_texto(), parse_mode="HTML", reply_markup=_curn.ciclaje_kb())
        return
    return NotImplemented


async def awaiting_frase_header(update, context, text_in):
    # ── Frases: reemplazar los textos del header (kicker / etiqueta) y regenerar ──
    if context.user_data.get("awaiting_frase_header"):
        campo = _esp.sacar(context.user_data, "awaiting_frase_header")
        fp = context.user_data.get("frase_pending")
        if not fp:
            await update.message.reply_text("Error: no hay frase pendiente (arrancá con /frases).")
            return
        # Leo está CORRIGIENDO: su texto sale tal cual. El corrector solo avisa (regla «lo de Leo no se corrige: flag»);
        # si corrigiera solo, podía volver a meter el mismo error que Leo estaba sacando (frase #57490, 17/11/2026).
        nuevo = await _ortografia_avisar(update, text_in.strip())
        if not nuevo:
            _esp.poner(context.user_data, "awaiting_frase_header", campo)
            await update.message.reply_text("Eso quedó vacío. Mandame el texto de nuevo.")
            return
        await update.message.reply_text("🎨 Regenerando placa…")
        # La placa se genera con el valor CANDIDATO y recién si sale bien se guardan texto y placa JUNTOS: nunca queda
        # un texto nuevo con la placa vieja (la que publicaría el error original en IG, X, Telegram y WP).
        _viejo = fp.get(campo)
        try:
            await _frase_aplicar(fp, {campo: nuevo})
        except Exception as e:
            logger.warning(f"Frase: no pude regenerar la placa al cambiar {campo}: {type(e).__name__}; no cambió nada")
            _esp.poner(context.user_data, "awaiting_frase_header", campo)      # para que pueda reenviarlo
            await update.message.reply_text(
                f"❌ No pude generar la placa ({str(e)[:120]}). NO cambié nada: sigue el texto anterior. "
                "Mandame el texto de nuevo o tocá ❌ Cancelar.")
            return
        context.user_data["frase_pending"] = fp
        # El journal dice qué había y qué quedó (las frases son públicas): la próxima vez que algo salga distinto de lo
        # corregido, esta línea muestra dónde se perdió.
        logger.info(f"Frase: {campo} cambiado (versión {fp['rev']}): «{str(_viejo)[:160]}» → «{str(nuevo)[:160]}»; placa regenerada")
        await _frase_mostrar_preview(context.bot, update.message, fp)
        return
    return NotImplemented


async def awaiting_evt_insumos(update, context, text_in):
    # ── Eventos: insumos del Editor para la nota principal → finalizar la campaña ──
    if context.user_data.get("awaiting_evt_insumos"):
        evid = _esp.sacar(context.user_data, "awaiting_evt_insumos")
        await update.message.reply_text(
            "⏳ Componiendo la nota principal + armando el newsletter y el copy de redes…")
        _nh.en_path(agents=True)
        try:
            import eventos as _ev
            res = await asyncio.to_thread(_ev.finalizar_campania, evid, text_in)
            if res.get("ok"):
                nl = res.get("newsletter", {}); np = res.get("nota_principal") or {}
                msg = f"✅ Campaña {evid} armada — newsletter DRAFT #{nl.get('campaign_id')}."
                if np.get("url"):
                    msg += f"\n📝 Nota principal: {np['url']}"
                await update.message.reply_text(msg, disable_web_page_preview=True)
            else:
                await update.message.reply_text(
                    f"❌ No se pudo armar: {res.get('error') or res.get('newsletter')}")
        except Exception as e:
            await update.message.reply_text(f"❌ Error: {str(e)[:150]}")
        return
    return NotImplemented


async def awaiting_ln_feedback(update, context, text_in):
    # ── Devolución de Leo al comité de living notes: vuelven a dictaminar con eso ──
    if context.user_data.get("awaiting_ln_feedback") is not None:
        _idx_ln = _esp.sacar(context.user_data, "awaiting_ln_feedback")
        _fb_ln = (update.message.text or "").strip()
        if not _fb_ln:
            await update.message.reply_text("Mandame la devolución en texto.")
            return
        await _ln_dictamen(update, context, int(_idx_ln), feedback=_fb_ln)
        return
    return NotImplemented


async def awaiting_enc_pregunta(update, context, text_in):
    # ── /encuesta: pregunta → opciones (2-6) → notas (1-4) → redes/acción ───────
    if context.user_data.get("awaiting_enc_pregunta"):
        _esp.sacar(context.user_data, "awaiting_enc_pregunta")
        context.user_data.setdefault("enc", {"canales": {"tg": True, "x": True, "li": True, "fb": True, "ig": True, "wa": True}})
        context.user_data["enc"]["pregunta"] = text_in.strip()
        _esp.poner(context.user_data, "awaiting_enc_opciones", True)
        await update.message.reply_text(
            "📊 Ahora las <b>OPCIONES</b>, una por línea (2 a 6).\n\n"
            "Ej:\nSí, ya frené\nAjusto precios\nTodavía aguanto", parse_mode="HTML")
        return
    return NotImplemented


async def awaiting_enc_opciones(update, context, text_in):
    if context.user_data.get("awaiting_enc_opciones"):
        ops = [l.strip(" -•\t") for l in text_in.split("\n") if l.strip(" -•\t")]
        if not (2 <= len(ops) <= 6):
            await update.message.reply_text("Necesito entre 2 y 6 opciones (una por línea). Reenviá:")
            return
        _esp.sacar(context.user_data, "awaiting_enc_opciones")
        context.user_data["enc"]["opciones"] = ops
        _esp.poner(context.user_data, "awaiting_enc_notas", True)
        await update.message.reply_text(
            f"✅ {len(ops)} opciones.\n📰 Ahora 1 a 4 <b>NOTAS</b> relacionadas (links o slugs, "
            "separados por coma).\nMandá «-» si no querés notas.", parse_mode="HTML")
        return
    return NotImplemented


async def awaiting_enc_notas(update, context, text_in):
    if context.user_data.get("awaiting_enc_notas"):
        _esp.sacar(context.user_data, "awaiting_enc_notas")
        raw = text_in.strip()
        notas = [] if raw.lower() in ("-", "no", "none", "") else [x.strip() for x in raw.split(",") if x.strip()][:4]
        fp = context.user_data.get("enc", {})
        fp["notas"] = notas
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🖼️ Mando una foto", callback_data="enc_foto_manual")],
            [InlineKeyboardButton("🤖 Que la elija el agente", callback_data="enc_foto_auto")]])
        await update.message.reply_text(
            f"🗳️ {len(fp.get('opciones',[]))} opciones · {len(notas)} nota(s).\n📷 ¿Foto de la nota?",
            reply_markup=kb)
        return
    return NotImplemented


async def awaiting_enc_hora(update, context, text_in):
    if context.user_data.get("awaiting_enc_hora"):
        import re as _reh
        from datetime import datetime as _dte, timezone as _tze, timedelta as _tde
        _AR = _tze(_tde(hours=-3))
        s = text_in.strip()
        now = _dte.now(_AR)
        m2 = _reh.match(r'^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\s+(\d{1,2}):(\d{2})$', s)
        m1 = _reh.match(r'^(\d{1,2}):(\d{2})$', s)
        if m2:
            d, mo = int(m2.group(1)), int(m2.group(2))
            y = int(m2.group(3) or now.year); y = y + 2000 if y < 100 else y
            hh, mm = int(m2.group(4)), int(m2.group(5))
            try:
                target = _dte(y, mo, d, hh, mm, tzinfo=_AR)
            except ValueError:
                await update.message.reply_text("Fecha inválida. Reenviá DD/MM HH:MM:"); return
        elif m1:
            hh, mm = int(m1.group(1)), int(m1.group(2))
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        else:
            await update.message.reply_text("Formato inválido. DD/MM HH:MM (o HH:MM para hoy):"); return
        if target <= now + _tde(minutes=2):
            await update.message.reply_text("⚠️ Esa hora ya pasó. Mandá una futura, o volvé y tocá «🚀 Publicar ahora».")
            return
        _esp.sacar(context.user_data, "awaiting_enc_hora")
        fp = context.user_data.get("enc")
        if not fp:
            await update.message.reply_text("⚠️ Se perdió la encuesta. Reiniciá con /encuesta."); return
        await update.message.reply_text(f"⏳ Programando para {target.strftime('%d/%m %H:%M')}…")
        txt, r = await _do_encuesta_publish(context, fp, target, chat_id=update.message.chat_id)
        nl_on = fp.get("canales", {}).get("nl")
        if nl_on and r and r.get("ok"):
            context.user_data["enc_nl"] = {"enc": r["enc"], "pregunta": fp["pregunta"],
                                           "opciones": fp["opciones"], "notas": fp.get("notas"),
                                           "nota_url": r.get("wp_url")}   # → botones del mail a la nota-landing
            context.user_data.pop("enc", None)
            await update.message.reply_text(txt + "\n\n📧 Newsletter — ¿a qué base?",
                                            reply_markup=_enc_nl_base_kb())
            return
        context.user_data.pop("enc", None)
        await update.message.reply_text(txt, disable_web_page_preview=True)
        return
    return NotImplemented


async def awaiting_enc_nl_asunto(update, context, text_in):
    # ── /encuesta → Newsletter: asunto custom + hora ────────────────────────────
    if context.user_data.get("awaiting_enc_nl_asunto"):
        _esp.sacar(context.user_data, "awaiting_enc_nl_asunto")
        nl = context.user_data.get("enc_nl")
        if not nl:
            await update.message.reply_text("⚠️ Se perdió el newsletter."); return
        nl["subject"] = text_in.strip()[:120]
        await update.message.reply_text(
            f"✅ Asunto: «{nl['subject']}». ¿Cuándo lo mando?",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Enviar ahora", callback_data="enc_nl_send")],
                [InlineKeyboardButton("📅 Programar hora", callback_data="enc_nl_sched")],
                [InlineKeyboardButton("❌ Cancelar", callback_data="enc_nl_cancel")]]))
        return
    return NotImplemented


async def awaiting_enc_nl_hora(update, context, text_in):
    if context.user_data.get("awaiting_enc_nl_hora"):
        import re as _rehn
        from datetime import datetime as _dtn, timezone as _tzn, timedelta as _tdn
        _ARn = _tzn(_tdn(hours=-3)); s = text_in.strip(); now = _dtn.now(_ARn)
        m2 = _rehn.match(r'^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\s+(\d{1,2}):(\d{2})$', s)
        m1 = _rehn.match(r'^(\d{1,2}):(\d{2})$', s)
        if m2:
            d, mo = int(m2.group(1)), int(m2.group(2)); y = int(m2.group(3) or now.year); y = y + 2000 if y < 100 else y
            try:
                target = _dtn(y, mo, d, int(m2.group(4)), int(m2.group(5)), tzinfo=_ARn)
            except ValueError:
                await update.message.reply_text("Fecha inválida. DD/MM HH:MM:"); return
        elif m1:
            target = now.replace(hour=int(m1.group(1)), minute=int(m1.group(2)), second=0, microsecond=0)
        else:
            await update.message.reply_text("Formato inválido. DD/MM HH:MM (o HH:MM):"); return
        if target <= now + _tdn(minutes=2):
            await update.message.reply_text("⚠️ Esa hora ya pasó. Mandá una futura."); return
        _esp.sacar(context.user_data, "awaiting_enc_nl_hora")
        nl = context.user_data.get("enc_nl")
        if not nl:
            await update.message.reply_text("⚠️ Se perdió el newsletter."); return
        # Escribir la hora ya NO programa (14/9/2026): hace falta tocar Confirmar, igual que en
        # la edición semanal. Antes el texto disparaba el envío directo.
        nl["cuando"] = target.strftime("%Y-%m-%d %H:%M:%S")
        await update.message.reply_text(
            f"📅 Newsletter de la encuesta a <b>{nl.get('base')}</b> para el {target.strftime('%d/%m %H:%M')}.\n"
            "No se programa hasta que toques <b>Confirmar</b>.", parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Confirmar programación", callback_data="enc_nl_conf")],
                [InlineKeyboardButton("❌ Cancelar", callback_data="enc_nl_cancel")]]))
        return
    return NotImplemented


async def awaiting_nm_enfoque(update, context, text_in):
    # ── /notamanual: enfoque manual / ajuste del enfoque (flujo estilo ME) ─────
    if _esp.sacar(context.user_data, "awaiting_nm_enfoque", None):
        context.user_data["nm_enfoque"] = text_in.strip()
        context.user_data.pop("nm_capa", None)
        await _nm_estilo_procesar(update, context)
        return
    return NotImplemented


async def awaiting_nm_ajuste(update, context, text_in):
    if _esp.sacar(context.user_data, "awaiting_nm_ajuste", None):
        _prev = context.user_data.get("nm_enfoque") or ""
        context.user_data["nm_enfoque"] = (_prev + "\nAJUSTE del editor (prioridad): "
                                           + text_in.strip()).strip()
        await _nm_estilo_procesar(update, context)
        return
    return NotImplemented


async def awaiting_nota_manual(update, context, text_in):
    # ── /notamanual: columna de autor pegada como texto (o LINK de video IG/YT) ─
    if context.user_data.get("awaiting_nota_manual"):
        _esp.sacar(context.user_data, "awaiting_nota_manual")
        _mv = _NM_VIDLINK_RE.match(text_in or "")
        if _mv:
            await _nm_from_video_link(update, context, _mv.group(1))
            return
        await _process_nota_manual(update, context, text_in)
        return
    return NotImplemented


async def edito_rename_id(update, context, text_in):
    # ── Editor: esperando nuevo nombre para renombrar tema ───────────────────
    rename_id = _esp.sacar(context.user_data, "edito_rename_id", None)
    if rename_id:
        await asyncio.to_thread(_edito_rename_tema, rename_id, text_in)
        t         = await asyncio.to_thread(_edito_get_tema, rename_id)
        nsub      = await asyncio.to_thread(_edito_count_subtemas, rename_id)
        parent_id = t.get("parent_id") if t else None
        pnombre   = ""
        if parent_id:
            p = await asyncio.to_thread(_edito_get_tema, parent_id)
            pnombre = p["nombre"] if p else ""
        await update.message.reply_text(
            _edito_tema_detail_text(t, nsub, pnombre),
            parse_mode="HTML",
            reply_markup=_edito_tema_detail_kb(rename_id, nsub, parent_id),
        )
        return
    return NotImplemented


async def edito_add_tema(update, context, text_in):
    # ── Editor: esperando nombre del nuevo tema ──────────────────────────────
    if _esp.sacar(context.user_data, "edito_add_tema", None):
        context.user_data["edito_add_nombre"] = text_in
        await update.message.reply_text(
            f"➕ <b>{text_in}</b>\n\nElegí el nivel temporal:",
            parse_mode="HTML",
            reply_markup=_edito_add_nivel_kb(),
        )
        return
    return NotImplemented


async def awaiting_brief_title_for(update, context, text_in):
    # ── Harness: esperando título exacto para nota del BRIEFING (lo bloquea) ─
    if context.user_data.get("awaiting_brief_title_for"):
        new_title = text_in.strip()
        if _looks_like_url(new_title):
            await update.message.reply_text(
                "⚠️ Eso es un link, no un título. Escribí el <b>título</b> de la nota (texto). "
                "Si querés agregar un video, avisame aparte.", parse_mode="HTML")
            return  # sigue esperando el título (no lo pop-eamos)
        job_id = _esp.sacar(context.user_data, "awaiting_brief_title_for")
        import json as _js, sqlite3 as _sq
        try:
            _r_nh = _nh.cambiar(job_id, decidir=_nh.fijar_titulo(new_title))   # B2.2: con la guarda de frenado
            if await _nh.no_se_movio(update.message, _r_nh, job_id):
                return
            if _r_nh is None:   # NOTAS_HARNESS_2 apagada: como siempre
                with _sq.connect(_HDB) as _c:
                    row = _c.execute("SELECT title, content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                    if row:
                        cj = _js.loads(row[1] or "{}")
                        if "original_title" not in cj:
                            cj["original_title"] = row[0] or ""
                        cj["title"] = new_title
                        cj["title_locked"] = True
                        _c.execute(
                            "UPDATE jobs SET title=?, content_json=?, updated_at=datetime('now') WHERE id=?",
                            (new_title, _js.dumps(cj), job_id))
            await update.message.reply_text(
                f"✏️ Título fijado y <b>bloqueado</b> — nota #{job_id}:\n<b>{new_title}</b>\n"
                f"El redactor lo usa tal cual.", parse_mode="HTML")
            await _titulo_orto_revisar(update, job_id, new_title)
        except Exception as _e:
            await update.message.reply_text(f"❌ Error: {_e}")
        return
    return NotImplemented


async def awaiting_brief_prog_for(update, context, text_in):
    # ── Harness: esperando fecha para programar nota desde el BRIEFING ──────
    # Guarda el override en content_json (pub_dest_override='fecha' + fecha); el
    # agente cola lo prioriza cuando Leo aprueba la nota. No confirma todavía.
    if context.user_data.get("awaiting_brief_prog_for"):
        job_id = _esp.sacar(context.user_data, "awaiting_brief_prog_for")
        import re as _re, json as _js, sqlite3 as _sq
        from datetime import datetime as _dt, timedelta as _td
        try:
            txt = text_in.strip().lower()
            now = _dt.now(); pub_dt = None
            if "mañana" in txt or "manana" in txt:
                base = now + _td(days=1)
                m = _re.search(r'(\d{1,2}):(\d{2})', txt)
                if m:
                    pub_dt = base.replace(hour=int(m.group(1)), minute=int(m.group(2)),
                                          second=0, microsecond=0)
            if not pub_dt:
                m = _re.search(r'(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s+(\d{1,2}):(\d{2})', txt)
                if m:
                    d, mo, yr, hh, mm = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4)), int(m.group(5))
                    pub_dt = _dt(int(yr) if yr else now.year, mo, d, hh, mm)
            if not pub_dt:
                await update.message.reply_text(
                    "⚠️ No entendí la fecha. Usá: <code>30/05 18:30</code>", parse_mode="HTML")
                return
            pub_date_str = pub_dt.strftime("%Y-%m-%dT%H:%M:00")
            _r_nh = _nh.cambiar(job_id, patch={"pub_dest_override": "fecha", "pub_date_override": pub_date_str})
            if _r_nh is None:   # NOTAS_HARNESS apagada (o harness sin cambiar_nota): como siempre
                with _sq.connect(_HDB) as _c:
                    row = _c.execute("SELECT content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                    st = _js.loads(row[0]) if row and row[0] else {}
                    st["pub_dest_override"] = "fecha"
                    st["pub_date_override"] = pub_date_str
                    _c.execute("UPDATE jobs SET content_json=? WHERE id=?", (_js.dumps(st), job_id))
            elif await _nh.no_se_movio(update.message, _r_nh, job_id):
                return
            await update.message.reply_text(
                f"🗓 Programada para <b>{pub_dt.strftime('%d/%m %H:%M')}</b> — nota #{job_id}.\n"
                f"Aprobala con ✅ Publicar y sale en esa fecha.", parse_mode="HTML")
        except Exception as _e:
            await update.message.reply_text(f"❌ Error: {_e}")
        return
    return NotImplemented


async def awaiting_cola_prog_for(update, context, text_in):
    # ── Harness: esperando fecha de programación para nota en cola ──────────
    if context.user_data.get("awaiting_cola_prog_for"):
        job_id = _esp.sacar(context.user_data, "awaiting_cola_prog_for")
        import re as _re
        from datetime import datetime as _dt, timedelta as _td
        _nh.en_path()
        try:
            import broker as _br_prog
            txt = text_in.strip().lower()
            now = _dt.now()
            pub_dt = None

            # Parsear "mañana HH:MM"
            if "mañana" in txt or "manana" in txt:
                base = now + _td(days=1)
                m = _re.search(r'(\d{1,2}):(\d{2})', txt)
                if m:
                    pub_dt = base.replace(hour=int(m.group(1)), minute=int(m.group(2)),
                                          second=0, microsecond=0)
            # Parsear "DD/MM HH:MM" o "DD/MM/YYYY HH:MM"
            if not pub_dt:
                m = _re.search(r'(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s+(\d{1,2}):(\d{2})', txt)
                if m:
                    d, mo, yr, hh, mm = (int(m.group(i)) for i in range(1, 6))
                    yr = yr or now.year
                    pub_dt = _dt(yr, mo, d, hh, mm)

            if not pub_dt:
                await update.message.reply_text(
                    "⚠️ No entendí la fecha. Usá formato: <code>30/05 18:30</code>",
                    parse_mode="HTML"
                )
                return

            pub_date_str = pub_dt.strftime("%Y-%m-%dT%H:%M:00")
            _n_pg = _confirmar_cola_leo(_br_prog, job_id, "fecha", pub_date=pub_date_str)
            if _n_pg == 0:
                await update.message.reply_text(f"⚠️ No pude programarla: {_cola_no_cambio_txt(_br_prog, job_id)}.")
                return
            await update.message.reply_text(
                f"🗓 Programado para <b>{pub_dt.strftime('%d/%m %H:%M')}</b> — job #{job_id} → redacción.",
                parse_mode="HTML"
            )
        except Exception as _e:
            await update.message.reply_text(f"❌ Error: {_e}")
        return
    return NotImplemented


async def awaiting_cola_kw_for(update, context, text_in):
    # ── Harness: ajustar etiquetas desde panel de cola (Volver → cola) ─────
    if context.user_data.get("awaiting_cola_kw_for"):
        job_id        = _esp.sacar(context.user_data, "awaiting_cola_kw_for")
        panel_msg_id  = _esp.sacar(context.user_data, "awaiting_cola_kw_panel_msg_id", None)
        panel_chat_id = _esp.sacar(context.user_data, "awaiting_cola_kw_panel_chat_id", None)
        prompt_msg_id = _esp.sacar(context.user_data, "awaiting_cola_kw_prompt_msg_id", None)
        import sqlite3 as _sq, json as _js, re as _re
        _nh.en_path()
        try:
            import broker as _br_ckw
            kws = [k.strip().lower() for k in _re.split(r'[,.]| - ', text_in)
                   if k.strip() and len(k.strip()) > 1]
            if kws:
                _r_nh = _nh.cambiar(job_id, patch=_nh.sumar_a_lista("matched_kw", kws))
                if _r_nh is None:   # NOTAS_HARNESS apagada (o harness sin cambiar_nota): como siempre
                    with _sq.connect(_HDB) as _c:
                        row = _c.execute("SELECT content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                        state = _js.loads(row[0]) if row and row[0] else {}
                        current_kw = state.get("matched_kw", [])
                        for kw in kws:
                            if kw not in current_kw:
                                current_kw.append(kw)
                            _br_ckw.update_keyword_weight(kw, +0.5)
                        state["matched_kw"] = current_kw
                        _c.execute("UPDATE jobs SET content_json=? WHERE id=?",
                                   (_js.dumps(state), job_id))
                elif await _nh.no_se_movio(update.message, _r_nh, job_id):
                    return
                else:
                    current_kw = _r_nh["content"].get("matched_kw", [])
                    for kw in kws:
                        _br_ckw.update_keyword_weight(kw, +0.5)
                # Borrar el prompt
                if prompt_msg_id:
                    try:
                        await context.bot.delete_message(
                            chat_id=update.message.chat_id, message_id=prompt_msg_id
                        )
                    except Exception:
                        pass
                # Actualizar el panel de keywords
                if panel_msg_id and panel_chat_id:
                    rows = []
                    for k in current_kw:
                        ww = _br_ckw.get_keyword_weight(k)
                        em = "🟢" if ww > 0.5 else ("🔴" if ww < -0.5 else "🟡")
                        rows.append([
                            {"text": f"{em} {k}  {ww:+.1f}",
                             "callback_data": f"h_cola_tags:{job_id}"},
                            {"text": "👍",  "callback_data": f"h_cola_kw_up:{job_id}:{k}"},
                            {"text": "👎",  "callback_data": f"h_cola_kw_dn:{job_id}:{k}"},
                            {"text": "✖️",  "callback_data": f"h_cola_kw_rm:{job_id}:{k}"},
                        ])
                    rows.append([{"text": "✏️ Agregar etiquetas",
                                  "callback_data": f"h_cola_kw_add:{job_id}"}])
                    rows.append([{"text": "↩ Volver",
                                  "callback_data": f"h_cola_back:{job_id}"}])
                    try:
                        await context.bot.edit_message_reply_markup(
                            chat_id=panel_chat_id, message_id=panel_msg_id,
                            reply_markup={"inline_keyboard": rows}
                        )
                    except Exception:
                        pass
            else:
                await update.message.reply_text("⚠️ No se reconoció ninguna etiqueta.")
        except Exception as _e:
            await update.message.reply_text(f"❌ Error: {_e}")
        return
    return NotImplemented


async def awaiting_kw_for(update, context, text_in):
    # ── Harness: esperando keyword manual para agregar al panel de keywords ──
    if context.user_data.get("awaiting_kw_for"):
        job_id        = _esp.sacar(context.user_data, "awaiting_kw_for")
        panel_msg_id  = _esp.sacar(context.user_data, "awaiting_kw_panel_msg_id", None)
        panel_chat_id = _esp.sacar(context.user_data, "awaiting_kw_panel_chat_id", None)
        prompt_msg_id = _esp.sacar(context.user_data, "awaiting_kw_prompt_msg_id", None)
        import sqlite3 as _sq, json as _js, re as _re
        _nh.en_path()
        try:
            import broker as _br_kw
            kws = [k.strip().lower() for k in _re.split(r'[,.]| - ', text_in)
                   if k.strip() and len(k.strip()) > 1]
            if kws:
                _r_nh = _nh.cambiar(job_id, patch=_nh.sumar_a_lista("matched_kw", kws))
                if _r_nh is None:   # NOTAS_HARNESS apagada (o harness sin cambiar_nota): como siempre
                    with _sq.connect(_HDB) as _c:
                        row = _c.execute("SELECT content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                        state = _js.loads(row[0]) if row and row[0] else {}
                        current_kw = state.get("matched_kw", [])
                        for kw in kws:
                            if kw not in current_kw:
                                current_kw.append(kw)
                            _br_kw.update_keyword_weight(kw, +0.5)
                        state["matched_kw"] = current_kw
                        _c.execute("UPDATE jobs SET content_json=? WHERE id=?",
                                   (_js.dumps(state), job_id))
                elif await _nh.no_se_movio(update.message, _r_nh, job_id):
                    return
                else:
                    current_kw = _r_nh["content"].get("matched_kw", [])
                    for kw in kws:
                        _br_kw.update_keyword_weight(kw, +0.5)
                # Borrar el prompt
                if prompt_msg_id:
                    try:
                        await context.bot.delete_message(
                            chat_id=update.message.chat_id, message_id=prompt_msg_id
                        )
                    except Exception:
                        pass
                # Actualizar el panel de keywords con las nuevas etiquetas
                if panel_msg_id and panel_chat_id:
                    rows = []
                    for k in current_kw:
                        ww = _br_kw.get_keyword_weight(k)
                        em = "🟢" if ww > 0.5 else ("🔴" if ww < -0.5 else "🟡")
                        rows.append([
                            {"text": f"{em} {k}  {ww:+.1f}",
                             "callback_data": f"h_cur_kw:{job_id}"},
                            {"text": "👍",  "callback_data": f"h_cola_kw_up:{job_id}:{k}"},
                            {"text": "👎",  "callback_data": f"h_cola_kw_dn:{job_id}:{k}"},
                            {"text": "✖️",  "callback_data": f"h_cola_kw_rm:{job_id}:{k}"},
                        ])
                    rows.append([{"text": "✏️ Agregar etiquetas",
                                  "callback_data": f"h_cur_kw_add:{job_id}"}])
                    rows.append([{"text": "↩ Volver",
                                  "callback_data": f"h_cur_volver:{job_id}"}])
                    try:
                        await context.bot.edit_message_reply_markup(
                            chat_id=panel_chat_id, message_id=panel_msg_id,
                            reply_markup={"inline_keyboard": rows}
                        )
                    except Exception:
                        pass
            else:
                await update.message.reply_text("⚠️ No se reconoció ninguna etiqueta.")
        except Exception as _e:
            await update.message.reply_text(f"❌ Error: {_e}")
        return
    return NotImplemented


async def awaiting_tags_for(update, context, text_in):
    if context.user_data.get("awaiting_tags_for"):
        job_id = _esp.sacar(context.user_data, "awaiting_tags_for")
        import sqlite3 as _sq, json as _js
        _nh.en_path()
        try:
            from agents import curador as _cur
            import re as _re
            tags = [t.strip() for t in _re.split(r'[,.]| - ', text_in) if t.strip()]
            _r_nh = _nh.cambiar(job_id, patch={"tags": tags})
            if _r_nh is None:   # NOTAS_HARNESS apagada (o harness sin cambiar_nota): como siempre
                with _sq.connect(_HDB) as _c:
                    row = _c.execute("SELECT content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                    state = _js.loads(row[0]) if row and row[0] else {}
                    state["tags"] = tags
                    _c.execute("UPDATE jobs SET content_json=? WHERE id=?", (_js.dumps(state), job_id))
            elif await _nh.no_se_movio(update.message, _r_nh, job_id):
                return
            else:
                state = _r_nh["content"]
            # Actualizar tarjeta original
            card_msg_id = state.get("card_msg_id")
            if card_msg_id:
                try:
                    new_kb = _cur.build_card_keyboard(job_id, state)
                    await context.bot.edit_message_reply_markup(
                        chat_id=update.message.chat_id,
                        message_id=card_msg_id,
                        reply_markup=new_kb,
                    )
                except Exception:
                    pass
            tags_str = ", ".join(tags)
            await update.message.reply_text(f"🏷 Etiquetas guardadas: {tags_str}")
        except Exception as _e:
            await update.message.reply_text(f"❌ Error guardando etiquetas: {_e}")
        return
    return NotImplemented


async def awaiting_inst_for(update, context, text_in):
    # ── Harness: esperando instrucción editorial para nota del curador ──
    if context.user_data.get("awaiting_inst_for"):
        job_id = _esp.sacar(context.user_data, "awaiting_inst_for")
        import sqlite3 as _sq, json as _js
        _nh.en_path()
        try:
            import re as _re_inst
            from agents import curador as _cur
            _txt = text_in.strip()
            # Atajo: si arranca con "titulo/título/title", es un TÍTULO → fijar y
            # bloquear (no guardarlo como instrucción de enfoque). Cubre la costumbre de Leo.
            _is_title = bool(_re_inst.match(r'^(t[íi]tulo|title)\b', _txt, _re_inst.IGNORECASE))
            # B2.2: con la guarda de frenado. Un título que es un link no se escribe: lo dice el camino de siempre.
            _r_nh = None
            if _is_title:
                _new_title = _re_inst.sub(r'^(t[íi]tulo|title)\s*:?\s*', '', _txt, flags=_re_inst.IGNORECASE).strip()
                if not _looks_like_url(_new_title):
                    _r_nh = _nh.cambiar(job_id, decidir=_nh.fijar_titulo(_new_title))
            else:
                _r_nh = _nh.cambiar(job_id, patch={"instructions": text_in}, columnas={"instructions": text_in})
            if await _nh.no_se_movio(update.message, _r_nh, job_id):
                return
            if _r_nh is not None:
                state = _r_nh["content"]
            else:   # NOTAS_HARNESS_2 apagada: como siempre
                with _sq.connect(_HDB) as _c:
                    row = _c.execute("SELECT title, content_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                    state = _js.loads(row[1]) if row and row[1] else {}
                    if _is_title:
                        _new_title = _re_inst.sub(r'^(t[íi]tulo|title)\s*:?\s*', '', _txt,
                                                  flags=_re_inst.IGNORECASE).strip()
                        if _looks_like_url(_new_title):
                            await update.message.reply_text(
                                "⚠️ Eso es un link, no un título. Mandá el título como texto.")
                            return
                        if "original_title" not in state:
                            state["original_title"] = (row[0] or "") if row else ""
                        state["title"] = _new_title
                        state["title_locked"] = True
                        _c.execute("UPDATE jobs SET title=?, content_json=?, updated_at=datetime('now') WHERE id=?",
                                   (_new_title, _js.dumps(state), job_id))
                    else:
                        state["instructions"] = text_in
                        _c.execute("UPDATE jobs SET content_json=?, instructions=? WHERE id=?",
                                   (_js.dumps(state), text_in, job_id))
            # Actualizar tarjeta original
            card_msg_id = state.get("card_msg_id")
            if card_msg_id:
                try:
                    new_kb = _cur.build_card_keyboard(job_id, state)
                    await context.bot.edit_message_reply_markup(
                        chat_id=update.message.chat_id,
                        message_id=card_msg_id,
                        reply_markup=new_kb,
                    )
                except Exception:
                    pass
            if _is_title:
                await update.message.reply_text(
                    f"✏️ Detecté un título → fijado y <b>bloqueado</b>:\n<b>{_new_title}</b>\n"
                    f"Usá ✅ Publicar para aprobar.", parse_mode="HTML")
                await _titulo_orto_revisar(update, job_id, _new_title)
            else:
                await update.message.reply_text("📝 Instrucción guardada. Usá ✅ Publicar para aprobar.")
        except Exception as _e:
            await update.message.reply_text(f"❌ Error guardando instrucción: {_e}")
        return
    return NotImplemented


async def waiting_for_new_source(update, context, text_in):
    # ── Si el bot espera la descripción de una fuente nueva ──
    if context.user_data.get("waiting_for_new_source"):
        _esp.poner(context.user_data, "waiting_for_new_source", False)
        if not OPENAI_API_KEY:
            await update.message.reply_text(
                "❌ Necesito OPENAI_API_KEY configurada para parsear fuentes nuevas."
            )
            return
        msg = await update.message.reply_text("🤖 Parseando descripción con GPT…")
        try:
            source_data = await asyncio.to_thread(_parse_source_with_gpt, text_in)
        except Exception as e:
            await msg.edit_text(f"❌ Error: {e}")
            return
        if not source_data:
            await msg.edit_text(
                "❌ No pude parsear. Intentá de nuevo con más info "
                "(empezá por el dominio, ej. `lanueva.com.ar`).",
                parse_mode="Markdown",
            )
            return
        domain = source_data.pop("_domain", "")
        if not domain:
            await msg.edit_text("❌ No detecté el dominio. Empezá el mensaje con el dominio.")
            return
        ok = await asyncio.to_thread(_add_source, domain, source_data)
        if not ok:
            await msg.edit_text("❌ Error al guardar en el feedback store.")
            return
        # Mostrar resumen de lo guardado
        await msg.edit_text(
            f"✅ *Fuente agregada al repositorio*\n\n"
            f"*{md_escape(source_data.get('name', domain))}* `({md_escape(domain)})`\n\n"
            f"*Tipo:* {md_escape(source_data.get('tipo', '?'))}\n"
            f"*Distancia editorial:* {source_data.get('distancia_editorial', '?')}/10\n"
            f"*Confiabilidad:* {source_data.get('confiabilidad', '?')}/10\n\n"
            f"*Orientación:*\n_{md_escape(source_data.get('orientacion', '?'))}_\n\n"
            + ("" if (source_data.get('rss_url') or '').strip() else
               "⚠️ *Sin RSS:* la ingesta automática no la va a leer hasta que tenga un `rss_url`.\n\n")
            + f"_Para ajustar: borrala con /fuentes y agregala de nuevo, "
            f"o editá `sources.json` directo._",
            parse_mode="Markdown",
        )
        return
    return NotImplemented


async def waiting_for_edit_title(update, context, text_in):
    # ── Si el bot espera nuevo título para edición de nota existente ──
    if context.user_data.get("waiting_for_edit_title"):
        _esp.poner(context.user_data, "waiting_for_edit_title", False)
        post = context.user_data.get("edit_post")
        if not post:
            await update.message.reply_text("No hay nota en edición.")
            return
        new_title = await _ortografia_avisar(update, text_in.strip())     # título que reescribe Leo: sale tal cual (manual gana)
        ok = await asyncio.to_thread(
            update_post, post["id"],
            {"title": new_title, "slug": url_slug(new_title)}
        )
        if ok:
            post["title"] = new_title
            context.user_data["edit_post"] = post
            await update.message.reply_text(
                f"✅ Título actualizado.\n\n*{new_title}*\n\n{post['link']}",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text("❌ Error al actualizar el título.")
        return
    return NotImplemented


async def waiting_for_edit_photo(update, context, text_in):
    # ── Si el bot espera URL de foto para edición ──
    if context.user_data.get("waiting_for_edit_photo"):
        # Si es URL (http/https), usarla; si no, pedir imagen
        if text_in.startswith(("http://", "https://")):
            _esp.poner(context.user_data, "waiting_for_edit_photo", False)
            post = context.user_data.get("edit_post")
            if not post:
                await update.message.reply_text("No hay nota en edición.")
                return
            msg = await update.message.reply_text("Descargando y subiendo foto...")
            ok = await _handle_edit_photo_url(text_in, post)
            if ok:
                await msg.edit_text(f"✅ Foto actualizada.\n\n{post['link']}")
            else:
                await msg.edit_text("❌ Error al actualizar la foto.")
            return
        else:
            await update.message.reply_text(
                "Mandame la foto como imagen en Telegram, o una URL que empiece con http."
            )
            return
    return NotImplemented


async def waiting_for_frase_ht(update, context, text_in):
    # ── Frase: cambiar hashtags para tweet inmediato ──
    if context.user_data.get("waiting_for_frase_ht"):
        _esp.poner(context.user_data, "waiting_for_frase_ht", False)
        words = text_in.split()
        hashtags = " ".join(w if w.startswith("#") else f"#{w}" for w in words if w)
        context.user_data["frase_custom_ht"] = hashtags
        ft = context.user_data.get("frase_tweeting", {})
        frase    = ft.get("frase", "")
        post_url = ft.get("post_url", "")
        tweet_text = frase
        if post_url:
            tweet_text += f"\n\n{utm_url(post_url, 'twitter')}"
        tweet_text += f"\n\n{hashtags}"
        if len(tweet_text) > 280:
            tweet_text = frase[:200] + "…\n\n" + hashtags
        kb_tweet = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("Twittear", callback_data="frase_tweet"),
                InlineKeyboardButton("No twittear", callback_data="frase_no_tweet"),
            ],
            [InlineKeyboardButton("Cambiar HT", callback_data="frase_change_ht")],
        ])
        await update.message.reply_text(
            f"— Preview del tweet —\n`{md_escape(tweet_text)}`",
            parse_mode="Markdown",
            reply_markup=kb_tweet,
        )
        return
    return NotImplemented


async def waiting_for_frase_sched_ht(update, context, text_in):
    # ── Frase programada: cambiar hashtags pre-programación ──
    if context.user_data.get("waiting_for_frase_sched_ht"):
        _esp.poner(context.user_data, "waiting_for_frase_sched_ht", False)
        words = text_in.split()
        hashtags = " ".join(w if w.startswith("#") else f"#{w}" for w in words if w)
        context.user_data["frase_sched_ht"] = hashtags
        fp    = context.user_data.get("frase_pending")
        frase = fp["texto"] if fp else ""
        await update.message.reply_text(
            f"💬 *{md_escape(frase)}*\n\n*🐦 Twitter — Hashtags:*\n`{md_escape(hashtags)}`\n\nConfirmá los hashtags antes de elegir cuándo publicar:",
            parse_mode="Markdown",
            reply_markup=_build_frase_sched_pre_ht_kb(),
        )
        return
    return NotImplemented


async def waiting_for_frase_custom_hour(update, context, text_in):
    # ── Frase programada: hora personalizada ──
    if context.user_data.get("waiting_for_frase_custom_hour"):
        import re as _re
        m = _re.match(r"^(\d{1,2}):(\d{2})$", text_in.strip())
        if not m:
            await update.message.reply_text("No entendí la hora. Usá HH:MM (ej: 14:30).")
            return
        hour, minute = int(m.group(1)), int(m.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            await update.message.reply_text("Hora inválida. Usá HH:MM entre 00:00 y 23:59.")
            return
        _esp.poner(context.user_data, "waiting_for_frase_custom_hour", False)
        from datetime import datetime, timezone, timedelta
        tz_arg  = timezone(timedelta(hours=-3))
        now_arg = datetime.now(tz_arg)
        day_offset = context.user_data.get("frase_sched_day", 0)
        target = (now_arg + timedelta(days=day_offset)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if target <= now_arg + timedelta(minutes=5):
            target += timedelta(days=1)
        context.user_data["frase_sched_target"] = target.isoformat()
        day_label = target.strftime("%A %d/%m")
        kb_confirm = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    f"✅ Programar para el {day_label} {hour:02d}:{minute:02d}",
                    callback_data="fs_confirm_custom",
                ),
            ],
            [InlineKeyboardButton("↩️ Cancelar", callback_data="fs_custom")],
        ])
        await update.message.reply_text(
            f"📅 Confirmás programar para el *{day_label} a las {hour:02d}:{minute:02d}*?",
            parse_mode="Markdown",
            reply_markup=kb_confirm,
        )
        return
    return NotImplemented


async def awaiting_wm_foto_for(update, context, text_in):
    # ── URL de imagen para nota sin foto ────────────────────────────────────
    if context.user_data.get("awaiting_wm_foto_for"):
        _wmf_job = _esp.sacar(context.user_data, "awaiting_wm_foto_for")
        _u = text_in.strip()
        if not (_u.startswith("http://") or _u.startswith("https://")):
            _esp.poner(context.user_data, "awaiting_wm_foto_for", _wmf_job)
            await update.message.reply_text("Mandá una URL válida (https://) o enviá la foto directamente.")
            return
        msg = await update.message.reply_text("⏳ Subiendo la foto…")
        try:
            import json as _js_wu, sqlite3 as _sq_wu
            _nh.en_path()
            import broker as _br_wu
            _job = _br_wu.get_job(_wmf_job)
            _cj = {}
            try: _cj = _js_wu.loads(_job.get("content_json") or "{}")
            except Exception: pass
            _wmon = not _cj.get("sin_watermark", False)
            try:      # guardo el original para poder rehacerla si cambia el botón de marca
                _orig = await asyncio.to_thread(lambda: requests.get(_u, timeout=30).content)
                _foto_guardar_original(_wmf_job, _orig)
            except Exception:
                pass
            mid = await asyncio.to_thread(upload_image, _u, "", _wmon)
        except Exception as e:
            await msg.edit_text(f"❌ No pude subir la foto: {e}")
            return
        if not mid:
            await msg.edit_text("❌ No pude subir esa imagen. Probá otra URL o enviá la foto.")
            return
        # B2.1: con NOTAS_HARNESS el id va sobre el content de AHORA (si Leo frenó durante la subida, no se toca nada)
        _r_nh = _nh.cambiar(_wmf_job, patch={"image_id_override": mid})
        if _r_nh is None:   # NOTAS_HARNESS apagada (o harness sin cambiar_nota): como siempre
            _cj["image_id_override"] = mid
            with _sq_wu.connect(_HDB) as _c_wu:
                _c_wu.execute("UPDATE jobs SET content_json=? WHERE id=?", (_js_wu.dumps(_cj), _wmf_job))
        elif await _nh.no_se_movio(msg, _r_nh, _wmf_job, editar=True):
            return
        await msg.edit_text(f"✅ Foto cargada (#{mid}) para la nota #{_wmf_job}" + (" con watermark." if _wmon else " sin watermark."))
        return
    return NotImplemented


async def awaiting_img_url_for(update, context, text_in):
    if context.user_data.get("awaiting_img_url_for"):
        job_id_iv = _esp.sacar(context.user_data, "awaiting_img_url_for")
        _esp.sacar(context.user_data, "awaiting_img_msg_id", None)
        img_url_iv = text_in.strip()
        if img_url_iv.startswith("http://") or img_url_iv.startswith("https://"):
            # Guardar en user_data — la URL puede ser muy larga para callback_data (límite 64 bytes)
            context.user_data[f"pending_img_url_{job_id_iv}"] = img_url_iv
            await update.message.reply_text(
                f"🟢 <b>URL recibida</b> — <code>{img_url_iv[:80]}</code>",
                parse_mode="HTML",
                reply_markup={"inline_keyboard": [
                    [{"text": "✅ Usar esta imagen",  "callback_data": f"h_img_use:{job_id_iv}"}],
                    [{"text": "🔗 Probar otra URL",   "callback_data": f"h_img_url:{job_id_iv}"},
                     {"text": "🔍 Buscar en ME.ar",   "callback_data": f"h_img_search:{job_id_iv}"}],
                ]}
            )
        else:
            await update.message.reply_text(
                f"🔴 <b>URL inválida</b> — debe empezar con https://\n<code>{img_url_iv[:80]}</code>",
                parse_mode="HTML",
                reply_markup={"inline_keyboard": [
                    [{"text": "🔗 Probar otra URL",  "callback_data": f"h_img_url:{job_id_iv}"},
                     {"text": "🔍 Buscar en ME.ar",  "callback_data": f"h_img_search:{job_id_iv}"}],
                ]}
            )
        return
    return NotImplemented


async def awaiting_manual_harness_title(update, context, text_in):
    # ── Link manual sin título: Leo escribe el título ─────────────────────────
    if context.user_data.get("awaiting_manual_harness_title"):
        _esp.sacar(context.user_data, "awaiting_manual_harness_title")
        _url_mh    = context.user_data.pop("pending_manual_url", "")
        _exc_mh    = context.user_data.pop("pending_manual_excerpt", "")
        _hilo_mh   = context.user_data.pop("pending_manual_hilo", 2)
        _title_mh  = text_in.strip()
        _nh.en_path()
        # Si Leo pegó una URL como título, usarla como source_url y re-scrapear
        if _title_mh.startswith("http://") or _title_mh.startswith("https://"):
            _url_mh = _title_mh
            try:
                from agents.redactor import scrape as _scrape_mh2
                _scraped2 = await asyncio.to_thread(_scrape_mh2, _url_mh)
                _title_mh = (_scraped2.get("title") or "").strip()
                if not _title_mh:
                    # slug como fallback
                    _title_mh = _url_mh.rstrip("/").split("/")[-1].replace("-", " ").capitalize()
                if not _exc_mh:
                    _exc_mh = _scraped2.get("text", "")[:300]
            except Exception:
                _title_mh = _url_mh.rstrip("/").split("/")[-1].replace("-", " ").capitalize()
        try:
            import broker as _br_mh
            _content_mh = {"title": _title_mh, "excerpt": _exc_mh, "manual_submission": True,
                           "source_name": _url_mh.split("/")[2] if "/" in _url_mh else _url_mh}
            _jid_mh = _br_mh.enqueue("curado", source_url=_url_mh, title=_title_mh,
                                      content=_content_mh, score=8.0, hilo=_hilo_mh, force=True)
            if not await _link_leo_resolver(update, _jid_mh):
                from agents import curador as _cur_mh
                await asyncio.to_thread(_cur_mh.run_briefing_single, _jid_mh)
        except Exception as _e_mh:
            await update.message.reply_text(f"❌ Error: {_e_mh}")
        return
    return NotImplemented


async def awaiting_cola_title_for(update, context, text_in):
    # ── Cola: nuevo título ingresado por Leo ───────────────────────────────────
    if context.user_data.get("awaiting_cola_title_for"):
        new_title = text_in.strip()
        if _looks_like_url(new_title):
            await update.message.reply_text(
                "⚠️ Eso es un link, no un título. Escribí el título de la nota (texto).")
            return  # sigue esperando el título
        job_id    = _esp.sacar(context.user_data, "awaiting_cola_title_for")
        msg_id    = _esp.sacar(context.user_data, "awaiting_cola_title_msg_id", None)
        prompt_id = _esp.sacar(context.user_data, "awaiting_cola_title_prompt_id", None)
        import json as _js_ct
        _nh.en_path()
        try:
            import sqlite3 as _sq_ct
            _wp_pid_ct = None
            _stage_ct  = ""
            _r_nh = _nh.cambiar(job_id, decidir=_nh.fijar_titulo(new_title))   # B2.2: con la guarda de frenado
            if await _nh.no_se_movio(update.message, _r_nh, job_id):
                if prompt_id:   # el mensaje que pedía el título no queda en el chat (revisión B2.2, ⚪4)
                    try: await context.bot.delete_message(update.message.chat_id, prompt_id)
                    except Exception: pass
                return
            if _r_nh is not None:
                _wp_pid_ct, _stage_ct = _r_nh["wp_post_id"], _r_nh["stage"] or ""
            else:   # NOTAS_HARNESS_2 apagada: como siempre
                with _sq_ct.connect(_HDB) as _c_ct:
                    # Guardar título original antes de cambiar
                    row_ct = _c_ct.execute(
                        "SELECT title, content_json, wp_post_id, stage FROM jobs WHERE id=?", (job_id,)
                    ).fetchone()
                    if row_ct:
                        orig_title = row_ct[0] or ""
                        cj_ct = _js_ct.loads(row_ct[1] or "{}")
                        _wp_pid_ct = row_ct[2]
                        _stage_ct  = row_ct[3] or ""
                        if "original_title" not in cj_ct:  # guardar solo la primera vez
                            cj_ct["original_title"] = orig_title
                        # Título de Leo = máxima prioridad: candado para que el redactor NO lo pise,
                        # y lo dejamos en content_json.title para que viaje con la nota.
                        cj_ct["title"]        = new_title
                        cj_ct["title_locked"] = True
                        _c_ct.execute(
                            "UPDATE jobs SET title=?, content_json=?, updated_at=datetime('now') WHERE id=?",
                            (new_title, _js_ct.dumps(cj_ct), job_id)
                        )
            # Si la nota YA está publicada, actualizar el post vivo en WP (sin tocar el slug → URL estable)
            _wp_updated = False
            if _wp_pid_ct and _stage_ct == "done":
                try:
                    # Sin [:60]: el ≤60 es dogma FALSO y cortaba el <title> a mitad de palabra
                    # justo en el camino por el que Leo ARREGLA un título malo. _meta_safe ya
                    # limpia los emojis de 4 bytes que rompen wp_postmeta. Ver [[title_policy]].
                    _wp_updated = await asyncio.to_thread(
                        update_post, int(_wp_pid_ct),
                        {"title": new_title, "meta": {"rank_math_title": _meta_safe(new_title)}}
                    )
                except Exception as _ewp:
                    logger.warning(f"update_post título #{job_id}: {_ewp}")
            if prompt_id:
                try: await context.bot.delete_message(update.message.chat_id, prompt_id)
                except Exception: pass
            _extra_ct = "\n\n🌐 Actualizado también en la web." if _wp_updated else ""
            await update.message.reply_text(
                f"✅ Título actualizado:\n<b>{new_title}</b>{_extra_ct}\n\n"
                f"<i>Usá '↩ Restaurar original' en el menú para volver al título anterior.</i>",
                parse_mode="HTML"
            )
            await _titulo_orto_revisar(update, job_id, new_title)
        except Exception as _e_ct:
            await update.message.reply_text(f"❌ Error: {_e_ct}")
        return
    return NotImplemented


# El orden de handle_link (el de esperas_bot.TEXTO; el chat del operador se guarda entre el ajuste y el finde).
ORDEN = (
    awaiting_evento_instr,
    evento,
    awaiting_vv_panel,
    awaiting_vvb_adj,
    awaiting_vv_mail_adj,
    awaiting_vv_dif_txt,
    input_evento,
    awaiting_tweet_directiva,
    awaiting_efem,
    awaiting_ajuste_aud,
    awaiting_ajuste,
    chat_del_operador,
    awaiting_finde_corr,
    awaiting_finde_reprog,
    awaiting_ciclaje_horarios,
    awaiting_ciclaje_n,
    awaiting_frase_header,
    awaiting_evt_insumos,
    awaiting_ln_feedback,
    awaiting_enc_pregunta,
    awaiting_enc_opciones,
    awaiting_enc_notas,
    awaiting_enc_hora,
    awaiting_enc_nl_asunto,
    awaiting_enc_nl_hora,
    awaiting_nm_enfoque,
    awaiting_nm_ajuste,
    awaiting_nota_manual,
    edito_rename_id,
    edito_add_tema,
    awaiting_brief_title_for,
    awaiting_brief_prog_for,
    awaiting_cola_prog_for,
    awaiting_cola_kw_for,
    awaiting_kw_for,
    awaiting_tags_for,
    awaiting_inst_for,
    waiting_for_new_source,
    waiting_for_edit_title,
    waiting_for_edit_photo,
    waiting_for_frase_ht,
    waiting_for_frase_sched_ht,
    waiting_for_frase_custom_hour,
    awaiting_wm_foto_for,
    awaiting_img_url_for,
    awaiting_manual_harness_title,
    awaiting_cola_title_for,
)

# Cada espera de texto declarada en esperas_bot.TEXTO → su rama.
RAMAS = {
    "awaiting_evento_instr": awaiting_evento_instr,
    "evento": evento,
    "awaiting_vv_titulo": awaiting_vv_panel,
    "awaiting_vv_placa": awaiting_vv_panel,
    "awaiting_vv_enfoque": awaiting_vv_panel,
    "awaiting_vv_links": awaiting_vv_panel,
    "awaiting_vvb_adj": awaiting_vvb_adj,
    "awaiting_vv_mail_adj": awaiting_vv_mail_adj,
    "awaiting_vv_dif_txt": awaiting_vv_dif_txt,
    "input_evento": input_evento,
    "awaiting_tweet_directiva": awaiting_tweet_directiva,
    "awaiting_efem_nombre": awaiting_efem,
    "awaiting_efem_fecha": awaiting_efem,
    "awaiting_efem_angulo": awaiting_efem,
    "awaiting_efem_segmento": awaiting_efem,
    "awaiting_ajuste_aud": awaiting_ajuste_aud,
    "awaiting_ajuste": awaiting_ajuste,
    "awaiting_finde_corr": awaiting_finde_corr,
    "awaiting_finde_reprog": awaiting_finde_reprog,
    "awaiting_ciclaje_horarios": awaiting_ciclaje_horarios,
    "awaiting_ciclaje_n": awaiting_ciclaje_n,
    "awaiting_frase_header": awaiting_frase_header,
    "awaiting_evt_insumos": awaiting_evt_insumos,
    "awaiting_ln_feedback": awaiting_ln_feedback,
    "awaiting_enc_pregunta": awaiting_enc_pregunta,
    "awaiting_enc_opciones": awaiting_enc_opciones,
    "awaiting_enc_notas": awaiting_enc_notas,
    "awaiting_enc_hora": awaiting_enc_hora,
    "awaiting_enc_nl_asunto": awaiting_enc_nl_asunto,
    "awaiting_enc_nl_hora": awaiting_enc_nl_hora,
    "awaiting_nm_enfoque": awaiting_nm_enfoque,
    "awaiting_nm_ajuste": awaiting_nm_ajuste,
    "awaiting_nota_manual": awaiting_nota_manual,
    "edito_rename_id": edito_rename_id,
    "edito_add_tema": edito_add_tema,
    "awaiting_brief_title_for": awaiting_brief_title_for,
    "awaiting_brief_prog_for": awaiting_brief_prog_for,
    "awaiting_cola_prog_for": awaiting_cola_prog_for,
    "awaiting_cola_kw_for": awaiting_cola_kw_for,
    "awaiting_kw_for": awaiting_kw_for,
    "awaiting_tags_for": awaiting_tags_for,
    "awaiting_inst_for": awaiting_inst_for,
    "waiting_for_new_source": waiting_for_new_source,
    "waiting_for_edit_title": waiting_for_edit_title,
    "waiting_for_edit_photo": waiting_for_edit_photo,
    "waiting_for_frase_ht": waiting_for_frase_ht,
    "waiting_for_frase_sched_ht": waiting_for_frase_sched_ht,
    "waiting_for_frase_custom_hour": waiting_for_frase_custom_hour,
    "awaiting_wm_foto_for": awaiting_wm_foto_for,
    "awaiting_img_url_for": awaiting_img_url_for,
    "awaiting_manual_harness_title": awaiting_manual_harness_title,
    "awaiting_cola_title_for": awaiting_cola_title_for,
}


def atar(ns):
    """Las ramas de ORDEN, en su orden, con los globals `ns` (los de main.py, que las llama desde handle_link)."""
    out = []
    for f in ORDEN:
        g = types.FunctionType(f.__code__, ns, f.__name__, f.__defaults__, f.__closure__)
        g.__qualname__ = f.__qualname__
        out.append(g)
    return tuple(out)
