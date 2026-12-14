# -*- coding: utf-8 -*-
"""B1.0 (7/12/2026): los `callback_data` que arman el bot y el harness, leídos del código (sin correr nada).

Lo usa tests/test_ruteo_b1.py para fijar quién atiende cada botón. El bot se lee en cada corrida. El harness no está en el CI del
bot (repo público), así que su lista va fija acá, en HARNESS. Para ver si quedó vieja:

    python tests/ruteo_b1_botones.py <carpeta de me-harness>

Sale con 0 si coincide y con 1 si no, y dice qué plantillas sumar o sacar de HARNESS. La prueba
`test_lista_del_harness_al_dia` hace lo mismo cuando hay una copia del harness al lado (HARNESS_DIR_PRUEBA o ../me-harness).

Vigilancia (pendiente, fuera de este repo): para que la mire la guarda de frenado, sumar `tests/test_ruteo_b1.py` a PRUEBAS del
hook pre-push del bot, a la lista del workflow guarda_frenadas_bot.yml de me-harness y a la copia del hook en la skill
verificar-antes-de-terminar. Los tres ya pasan HARNESS_DIR_PRUEBA; el archivo no tiene pruebas salteadas con el harness (sus
xfail no cuentan como «skipped»).

Una «plantilla» es el callback_data con `{}` donde va un valor (f"h_cur_kw_add:{job_id}" → "h_cur_kw_add:{}"); un `A if c else B`
da las de sus dos ramas (f"h_vent_skip:{t}" if t else f"h_evt_no:{e}" → las dos, desde el 8/12/2026). Quedan afuera los
que se arman enteros en tiempo de ejecución (una variable, o f"{a}:{b}"): no se pueden rutear sin correr el código. Jarvis tiene
su propio bot y no pasa por este ruteo: sus archivos no se leen."""
import ast
import os
import re
import sys

_DIRS_FUERA = {"__pycache__", ".git", "graphify-out", "_dataset_clean", "node_modules", "venv", ".venv", "tests"}

# Las plantillas del harness (me-harness main = 20c5175, 7/12/2026), sin Jarvis. 14/12/2026: entran las tres de
# `/higiene deshacer` (h_bhg_des:, h_bhg_desult:, h_bhg_desno; agents/boletin_higiene v1.2).
HARNESS = (
    'agd_ajuste:{}', 'agd_cerrar:{}', 'agd_irr:{}:d', 'agd_irr:{}:e', 'agd_irr:{}:w', 'agd_ok:{}', 'agd_op:{}:{}',
    'agd_reac:{}:{}', 'agd_veto:{}:{}', 'agf_el:{}', 'agf_no:{}', 'fap_aprobar:{}', 'fap_cancel:{}', 'fap_corregir:{}',
    'fap_nopub:{}', 'fap_reprog:{}', 'fpd_no:{}:{}', 'fpd_si:{}:{}', 'h_arca_prom:{}', 'h_aud_ajustar:{}', 'h_aud_fix:{}',
    'h_aud_ok:{}', 'h_bhg_des:{}', 'h_bhg_desno', 'h_bhg_desult:{}', 'h_bhg_no:{}', 'h_bhg_ok:{}', 'h_bhg_sup:{}',
    'h_bv2_frenar:{}', 'h_c1_undo:{}:{}', 'h_canalwa_ok:{}',
    'h_coti301:aplicar', 'h_coti301:no', 'h_coti_salto:{}:{}', 'h_cur_approve:{}', 'h_cur_auto_cancel:{}', 'h_cur_auto_cfg',
    'h_cur_auto_cfg_cancel', 'h_cur_auto_cfg_hor', 'h_cur_auto_cfg_n_ask', 'h_cur_auto_cfg_pause', 'h_cur_auto_cfg_run',
    'h_cur_auto_okm:{}:{}', 'h_cur_auto_renew:{}:{}', 'h_cur_auto_tog:{}:{}:{}', 'h_cur_cancel', 'h_cur_capa:{}:1',
    'h_cur_capa:{}:2', 'h_cur_capa:{}:3', 'h_cur_capa:{}:4', 'h_cur_consolidar:{}', 'h_cur_formato:{}', 'h_cur_foto:{}',
    'h_cur_frenar:{}', 'h_cur_instruct:{}', 'h_cur_liberar', 'h_cur_living:{}', 'h_cur_more:{}', 'h_cur_nopub:{}',
    'h_cur_nutrir:{}', 'h_cur_program:{}', 'h_cur_rebrief:{}', 'h_cur_title:{}', 'h_cur_wm:{}', 'h_ea_etapa:{}:{}',
    'h_ea_lib:{}', 'h_ea_rev:{}', 'h_ea_vivo:{}', 'h_edit_ajustar:{}:{}', 'h_edit_apply:{}:{}', 'h_edit_skip:{}:{}',
    'h_esq_ajustar:{}', 'h_esq_no:{}', 'h_esq_ok:{}', 'h_evt_build:{}:maxima', 'h_evt_build:{}:media', 'h_evt_build:{}:minima',
    'h_evt_no:{}', 'h_evt_redes:{}', 'h_gd_ap:{}', 'h_gd_mute:{}', 'h_gd_no:{}', 'h_gd_ok:{}', 'h_gd_pa:{}', 'h_gd_run:{}',
    'h_gsc_ajustar:{}', 'h_gsc_ln_ajustar:{}', 'h_gsc_ln_esqueleto:{}', 'h_gsc_ln_no:{}', 'h_gsc_ln_ok:{}', 'h_gsc_lnref:{}:{}',
    'h_gsc_no:{}', 'h_gsc_ok:{}', 'h_img_search:{}', 'h_img_url:{}', 'h_imp_ajustar:{}:{}', 'h_imp_save:{}:{}',
    'h_imp_skip:{}:{}', 'h_ln_comp:{}', 'h_ln_fb:{}', 'h_ln_no:{}', 'h_ln_ok:{}', 'h_nut_rebrief:{}', 'h_pesos:a_min:+',
    'h_pesos:a_min:-', 'h_pesos:a_min:0', 'h_pesos:fabrica', 'h_pesos:{}:+', 'h_pesos:{}:-', 'h_pesos:{}:0', 'h_prerelease:{}',
    'h_preview:{}', 'h_rad_no:{}', 'h_rad_si:{}', 'h_recic_301:{}:{}', 'h_recic_banner:{}:{}', 'h_recic_no:{}',
    'h_reco_ajustar:{}', 'h_reco_exp:{}', 'h_reco_fix:{}', 'h_reco_no:{}', 'h_reco_ok:{}', 'h_rw_apply:{}', 'h_rw_skip:{}',
    'h_sa_disk_clean', 'h_sa_skip', 'h_sa_skip:{}', 'h_sa_upd_plugins', 'h_sa_waf_check',
    'h_sa_warp_manual', 'h_social_brief:{}', 'h_social_brief_pending', 'h_social_drop:{}', 'h_social_drop_pending',
    'h_sup_ajustar:{}:{}', 'h_sup_apply:{}:{}', 'h_sup_patch:{}:{}', 'h_sup_patchok:{}:{}', 'h_sup_skip:{}:{}', 'h_tip_fix:{}',
    'h_tip_qaok:{}', 'h_tip_rule:{}', 'h_tip_skip:{}', 'h_vent_go:{}', 'h_vent_later:{}', 'h_vent_never:{}', 'h_vent_skip:{}',
    'h_vent_snz:{}:2', 'h_vent_snz:{}:24', 'h_vent_snz:{}:6', 'jcr_no:{}', 'jcr_ok:{}', 'jcr_ret:{}', 'jcr_rtl:{}', 'jen_fr:{}',
    'jen_re:{}', 'jen_ver:{}', 'jfd_ca:{}:{}', 'jfd_cw:{}:{}', 'jfd_mp:{}:{}', 'jfd_no:{}:{}', 'jfd_nt:{}:{}:{}',
    'jfd_op:{}:{}:{}', 'jfd_otra:{}:{}', 'jfd_pa:{}:{}:0:{}', 'jfd_pa:{}:{}:1:{}', 'jfd_pc:{}:{}:{}', 'jfd_pf:{}:{}:{}',
    'jfd_pn:{}:{}:{}', 'jfd_po:{}:{}:0:{}', 'jfd_pr:{}:{}:0:{}', 'jfd_pr:{}:{}:1:{}', 'jfd_re:{}:{}', 'jfd_re:{}:{}:1',
    'jfd_si:{}:{}', 'jfd_si:{}:{}:0', 'jfd_si:{}:{}:1', 'jfd_si:{}:{}:{}', 'jfd_un:{}:{}', 'pfc_no:{}', 'pfc_si:{}', 'xc_fix',
    'xc_visto',
)


def _constantes(arbol):
    """Los textos fijos del módulo (CALLBACK_OK = "h_bhg_ok:"), para los callback_data que se arman con ellos."""
    out = {}
    for n in arbol.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value.value
    return out


def _pieza(x, cts):
    if isinstance(x, ast.Constant):
        return str(x.value)
    if isinstance(x, ast.FormattedValue):
        x = x.value
    return cts.get(x.id, "{}") if isinstance(x, ast.Name) else "{}"


def _plantilla(v, cts=None):
    """La plantilla de un callback_data, o None si se arma entero en tiempo de ejecución."""
    cts = cts or {}
    if isinstance(v, ast.Constant) and isinstance(v.value, str):
        s = v.value
    elif isinstance(v, ast.Name) and v.id in cts:
        s = cts[v.id]
    elif isinstance(v, ast.JoinedStr):
        s = "".join(_pieza(x, cts) for x in v.values)
    elif isinstance(v, ast.BinOp) and isinstance(v.op, ast.Mod) and isinstance(v.left, ast.Constant):
        s = str(v.left.value)
        args = v.right.elts if isinstance(v.right, ast.Tuple) else [v.right]
        for a in args:                                   # "%s%s" % (CALLBACK_FRENAR, id) → "h_bv2_frenar:{}"
            s = re.sub(r"%[-0-9.]*[sdif]", lambda _m, a=a: _pieza(a, cts).replace("\\", "\\\\"), s, count=1)
    elif isinstance(v, ast.BinOp) and isinstance(v.op, ast.Add):
        izq = _plantilla(v.left, cts)
        s = izq + "{}" if izq is not None else None
    elif isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "format" \
            and isinstance(v.func.value, ast.Constant):
        s = re.sub(r"\{[^{}]*\}", "{}", str(v.func.value.value))
    else:
        return None
    if s is None:
        return None
    s = re.sub(r"%[-0-9.]*[sdif]", "{}", s)
    return None if (not s or s.startswith("{}")) else s


def _ramas(v):
    """Un `A if c else B` (también anidado) da sus dos ramas, cada una con su plantilla; lo demás, él mismo."""
    if isinstance(v, ast.IfExp):
        return _ramas(v.body) + _ramas(v.orelse)
    return [v]


_FORMA = re.compile(r"^[a-z][a-z0-9]*_[a-z0-9_]*(?::|$)")    # «jfd_si:{}:{}»: para los `_boton(texto, data)` del harness


def _valores(arbol):
    """(nodo, hace_falta_la_forma) de cada callback_data: el argumento `callback_data=`, la clave "callback_data" de un dict, el
    segundo argumento de InlineKeyboardButton y el de `_boton(texto, data)` (jefe_directivas y jefe_encargos del harness)."""
    for n in ast.walk(arbol):
        if isinstance(n, ast.keyword) and n.arg == "callback_data":
            yield n.value, False
        elif isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "callback_data":
                    yield v, False
        elif isinstance(n, ast.Call) and len(n.args) >= 2:
            nombre = getattr(n.func, "id", getattr(n.func, "attr", None))
            if nombre in ("InlineKeyboardButton", "_boton"):
                yield n.args[1], nombre == "_boton"


def _archivos(raiz, recursivo):
    if not recursivo:
        return sorted(os.path.join(raiz, f) for f in os.listdir(raiz) if f.endswith(".py"))
    out = []
    for base, dirs, files in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in _DIRS_FUERA]
        out += [os.path.join(base, f) for f in files if f.endswith(".py") and not f.startswith("test_")]
    return sorted(out)


def plantillas(raiz, recursivo=False):
    """{plantilla: [archivo relativo, …]} de los .py de `raiz` (el bot: solo la carpeta; el harness: recursivo, sin Jarvis)."""
    out = {}
    for p in _archivos(raiz, recursivo):
        rel = os.path.relpath(p, raiz).replace("\\", "/")
        if "jarvis" in rel.lower():
            continue
        try:
            with open(p, encoding="utf-8") as f:
                arbol = ast.parse(f.read())
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        cts = _constantes(arbol)
        for v, forma in _valores(arbol):
            for s in (_plantilla(r, cts) for r in _ramas(v)):
                if s is not None and (not forma or _FORMA.match(s)):
                    out.setdefault(s, []).append(rel)
    return out


def comparar(dir_harness):
    """(faltan, sobran): plantillas del harness que no están en HARNESS y las de HARNESS que el harness ya no arma."""
    hoy = plantillas(dir_harness, recursivo=True)
    return sorted(set(hoy) - set(HARNESS)), sorted(set(HARNESS) - set(hoy)), hoy


def main(argv):
    if len(argv) != 2 or not os.path.isfile(os.path.join(argv[1], "broker.py")):
        print("uso: python tests/ruteo_b1_botones.py <carpeta de me-harness>")
        return 2
    faltan, sobran, hoy = comparar(argv[1])
    for s in faltan:
        print("SUMAR a HARNESS: %r  (%s)" % (s, ", ".join(sorted(set(hoy[s])))))
    for s in sobran:
        print("SACAR de HARNESS: %r" % s)
    if faltan or sobran:
        print("La lista cambió: actualizá HARNESS y corré tests/test_ruteo_b1.py (te dice quién atiende cada botón nuevo).")
        return 1
    print("OK: las %d plantillas del harness coinciden." % len(HARNESS))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
