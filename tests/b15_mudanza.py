# -*- coding: utf-8 -*-
"""B1.5 (8/12/2026): la comparación mecánica de la mudanza de las ramas de handle_link a esperas_texto.py.

No es una prueba de la suite (pytest no la junta: no empieza con test_). Es la constancia de que la mudanza no cambió nada:
compara, con ast, lo de ahora contra main.py de ANTES de la mudanza (4e5d384, por `git show`) y lista toda diferencia que
no sea una de las mecánicas declaradas. Queda como script porque, como prueba, ataría para siempre el texto de cada rama al
de 4e5d384 (la primera rama que se toque después la rompería sin que nada esté mal).

    python tests/b15_mudanza.py [archivo]     → imprime el resultado (y lo escribe en `archivo`); sale con 1 si hay alguna
                                                 diferencia no declarada.

Las diferencias mecánicas declaradas (las únicas que se aceptan):
  M1. cada rama (o grupo: las asignaciones de antes del `if` van con su `if`) es el cuerpo de una `async def
      <nombre>(update, context, text_in)` de esperas_texto.py, sin decoradores ni valores por defecto;
  M2. cada una de esas funciones termina con un `return NotImplemented` agregado («no le tocaba: la siguiente»);
  M3. en handle_link, las ramas se cambian por el `for _rama in _ESPERAS_TEXTO: …` que las llama en ORDEN;
  M4. handle_link pierde el `global ADMIN_CHAT_ID` (solo lo LEÍA: el guardado del chat del operador lo lee y llama a
      _persist_admin_chat_id, que es quien lo asigna; un nombre que la función no asigna se lee igual del módulo);
  M5. main.py suma `import esperas_texto as _et` y `_ESPERAS_TEXTO = _et.atar(globals())`.
Todo lo demás de main.py tiene que quedar igual, y el texto de las ramas (comentarios incluidos) también."""
import ast
import difflib
import os
import subprocess
import sys

BASE = "4e5d384"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARAMS = ["update", "context", "text_in"]
BUCLE = """for _rama in _ESPERAS_TEXTO:
    if await _rama(update, context, text_in) is not NotImplemented:
        return
"""


def _dump(n):
    return ast.dump(n, include_attributes=False)


def _funcion(mod, nombre):
    fs = [n for n in mod.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == nombre]
    assert len(fs) == 1, nombre
    return fs[0]


def _cortes(fn):
    """Índices del `_b1_medir(…)` y del `await _link_camino(…)` final de handle_link."""
    b = fn.body
    i0 = [i for i, s in enumerate(b) if isinstance(s, ast.Expr) and ast.unparse(s).startswith("_b1_medir(")]
    i1 = [i for i, s in enumerate(b) if isinstance(s, ast.Expr) and ast.unparse(s) == "await _link_camino(update, context, text_in)"]
    assert len(i0) == 1 and len(i1) == 1 and i1[0] == len(b) - 1
    return i0[0], i1[0]


def _sin_blancas(ls):
    return [l.rstrip() for l in ls if l.strip()]


def comparar():
    """(no declaradas, declaradas) — dos listas de líneas."""
    malas, mecanicas = [], []
    viejo_src = subprocess.run(["git", "-C", RAIZ, "show", BASE + ":main.py"], capture_output=True, check=True,
                               timeout=60).stdout.decode("utf-8")
    nuevo_src = open(os.path.join(RAIZ, "main.py"), encoding="utf-8").read()
    et_src = open(os.path.join(RAIZ, "esperas_texto.py"), encoding="utf-8").read()
    viejo, nuevo, et = ast.parse(viejo_src), ast.parse(nuevo_src), ast.parse(et_src)
    vlin, elin = viejo_src.split("\n"), et_src.split("\n")

    hv = _funcion(viejo, "handle_link")
    i0, i1 = _cortes(hv)
    ramas_viejas = hv.body[i0 + 1:i1]

    # ── esperas_texto.py: solo docstring, `import types`, las ramas, ORDEN, RAMAS y atar (ningún import de main) ──
    funcs, orden = {}, None
    for n in et.body:
        if isinstance(n, ast.AsyncFunctionDef):
            funcs[n.name] = n
        elif isinstance(n, ast.Assign) and [ast.unparse(t) for t in n.targets] == ["ORDEN"]:
            orden = [e.id for e in n.value.elts]
        elif isinstance(n, ast.Assign) and [ast.unparse(t) for t in n.targets] == ["RAMAS"]:
            pass
        elif isinstance(n, ast.FunctionDef) and n.name == "atar":
            pass
        elif isinstance(n, ast.Import) and [a.name for a in n.names] == ["types"]:
            pass
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            pass
        else:
            malas.append("esperas_texto.py: algo de más en el módulo: %s" % ast.unparse(n)[:100])
    if orden is None:
        malas.append("esperas_texto.py: no hay ORDEN")
        return malas, mecanicas
    if sorted(orden) != sorted(funcs) or len(set(orden)) != len(orden):
        malas.append("esperas_texto.py: ORDEN no es exactamente sus funciones (%s / %s)" % (orden, sorted(funcs)))

    # ── M1 + M2: cada función = una rama tal cual + `return NotImplemented` ──
    cuerpo, texto_nuevo = [], []
    for nombre in orden:
        f = funcs.get(nombre)
        if f is None:
            continue
        a = f.args
        if [x.arg for x in a.args] != PARAMS or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults \
                or f.decorator_list or f.returns:
            malas.append("%s: la firma no es (update, context, text_in) a secas" % nombre)
        ult = f.body[-1]
        propias = f.body[:-1]
        if _dump(ult) != _dump(ast.parse("return NotImplemented").body[0]):
            malas.append("%s: no termina en `return NotImplemented`" % nombre)
            propias = f.body
        k = len(cuerpo)
        cuerpo.extend(propias)
        if propias and k + len(propias) <= len(ramas_viejas):
            mecanicas.append("M1+M2 %s: %d sentencia(s) de handle_link (%s:main.py:%d-%d) + `return NotImplemented`" % (
                nombre, len(propias), BASE, ramas_viejas[k].lineno, ramas_viejas[k + len(propias) - 1].end_lineno))
        # texto: lo que hay entre el `def` y el `return NotImplemented` del final
        texto_nuevo += elin[f.lineno:ult.lineno - 1]
    if len(cuerpo) != len(ramas_viejas):
        malas.append("las ramas eran %d sentencias y ahora son %d" % (len(ramas_viejas), len(cuerpo)))
    dv, dn = [_dump(s) for s in ramas_viejas], [_dump(s) for s in cuerpo]
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, dv, dn, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        for s in ramas_viejas[a1:a2]:
            malas.append("ast: antes (línea %d) y ya no: %s" % (s.lineno, ast.unparse(s).split("\n")[0][:100]))
        for s in cuerpo[b1:b2]:
            malas.append("ast: ahora (esperas_texto.py:%d) y antes no: %s" % (s.lineno, ast.unparse(s).split("\n")[0][:100]))

    # ── el texto, comentarios incluidos ──
    texto_viejo = vlin[hv.body[i0].end_lineno:hv.body[i1].lineno - 1]
    for l in difflib.unified_diff(_sin_blancas(texto_viejo), _sin_blancas(texto_nuevo), "antes", "ahora", n=0, lineterm=""):
        if not l.startswith(("---", "+++", "@@")):
            malas.append("texto: " + l[:120])

    # ── M3 + M4: handle_link nueva = la vieja sin `global ADMIN_CHAT_ID` y con el for en lugar de las ramas ──
    hn = _funcion(nuevo, "handle_link")
    cabeza = hv.body[:i0 + 1]
    if not isinstance(cabeza[0], ast.Global) or cabeza[0].names != ["ADMIN_CHAT_ID"]:
        malas.append("la handle_link de %s no empezaba con `global ADMIN_CHAT_ID`" % BASE)
    elif any(isinstance(x, ast.Name) and x.id == "ADMIN_CHAT_ID" and not isinstance(x.ctx, ast.Load) for x in ast.walk(hv)):
        malas.append("la handle_link de %s ASIGNABA ADMIN_CHAT_ID: el `global` no se puede sacar" % BASE)
    else:
        cabeza = cabeza[1:]
        mecanicas.append("M4 handle_link: sin `global ADMIN_CHAT_ID` (solo lo leía)")
    esperado = cabeza + ast.parse(BUCLE).body + [hv.body[i1]]
    if [_dump(s) for s in esperado] != [_dump(s) for s in hn.body]:
        for l in difflib.unified_diff([ast.unparse(s) for s in esperado], [ast.unparse(s) for s in hn.body], "esperada",
                                      "handle_link", n=0, lineterm=""):
            if not l.startswith(("---", "+++", "@@")):
                malas.append("handle_link: " + l[:120])
    else:
        mecanicas.append("M3 handle_link: el for de _ESPERAS_TEXTO en lugar de las %d sentencias de las ramas" % len(ramas_viejas))
    if _dump(hn.args) != _dump(hv.args) or [_dump(d) for d in hn.decorator_list] != [_dump(d) for d in hv.decorator_list]:
        malas.append("handle_link: cambió la firma o los decoradores")

    # ── M5 + el resto de main.py igual ──
    def _nivel(mod):
        return [("handle_link" if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle_link" else _dump(n), n)
                for n in mod.body]
    nv, nn = _nivel(viejo), _nivel(nuevo)
    agregadas_ok = {_dump(ast.parse("import esperas_texto as _et").body[0]),
                    _dump(ast.parse("_ESPERAS_TEXTO = _et.atar(globals())").body[0])}
    vistas = set()
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [x for x, _ in nv], [x for x, _ in nn], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        for x, n in nv[a1:a2]:
            malas.append("main.py: antes (línea %d) y ya no: %s" % (n.lineno, ast.unparse(n).split("\n")[0][:100]))
        for x, n in nn[b1:b2]:
            if op == "insert" and x in agregadas_ok and x not in vistas:
                vistas.add(x)
                mecanicas.append("M5 main.py:%d: %s" % (n.lineno, ast.unparse(n)))
            else:
                malas.append("main.py: ahora (línea %d) y antes no: %s" % (n.lineno, ast.unparse(n).split("\n")[0][:100]))
    if vistas != agregadas_ok:
        malas.append("main.py: falta `import esperas_texto as _et` o `_ESPERAS_TEXTO = _et.atar(globals())`")
    return malas, mecanicas


def main(argv):
    malas, mecanicas = comparar()
    out = ["B1.5 — comparación con ast de esperas_texto.py + main.py contra %s:main.py" % BASE, "",
           "Diferencias NO declaradas: %d" % len(malas)]
    out += ["  " + l for l in malas]
    out += ["", "Diferencias mecánicas declaradas (M1-M5): %d" % len(mecanicas)]
    out += ["  " + l for l in mecanicas]
    txt = "\n".join(out) + "\n"
    sys.stdout.buffer.write(txt.encode("utf-8"))
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as f:
            f.write(txt)
    return 1 if malas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
