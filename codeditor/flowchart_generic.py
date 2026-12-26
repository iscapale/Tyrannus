"""
Diagrama de flujo "genérico" (best-effort) para lenguajes con llaves tipo C
(JavaScript/TypeScript, C, C++, Java, Go, PHP): no hay un parser de verdad
para cada uno de estos lenguajes (como sí lo hay para Python vía el módulo
`ast`), así que esto es un analizador simplificado basado en texto —
reconoce `if`/`else`/`else if`, `for`, `while`, `return`/`break`/`continue`,
y trata cualquier otra sentencia como una caja genérica.

Limitaciones conocidas (documentadas, no son bugs):
- Necesita llaves `{ }` alrededor de los cuerpos de if/for/while (un
  `if (x) hacer_algo();` sin llaves en una sola línea funciona, pero no
  está tan probado como con llaves).
- No diagrama el contenido de un `switch`/`do-while` (se muestra como una
  sola caja con su encabezado).
- No distingue los paréntesis de una llamada a función dentro de la firma
  de una función (`int foo(int (*callback)())`) — casos así pueden no
  detectarse como función.
"""
import re

from .flowchart import FlowchartError, _Counter, _link, _short  # reutiliza lo que no es específico de Python


_CONTROL_KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "else", "do"}

# Extensiones para las que ofrecemos este modo "genérico" (lenguajes con
# llaves tipo C). TypeScript/JSX/TSX se incluyen porque su sintaxis de
# control de flujo es la misma de JavaScript.
GENERIC_FLOWCHART_EXTS = {
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh",
    ".java", ".go", ".php",
}

# Encabezado de función: cero o más "palabras modificadoras" (tipos,
# public/static/func/void/etc.) seguidas de un identificador y una lista de
# parámetros SIN paréntesis anidados, terminando en "{" en la misma línea.
_FUNC_RE = re.compile(
    r"(?m)^[ \t]*(?:[\w<>\[\]\*&:,\.]+[ \t]+)*?(\w+)\s*\(([^()]*)\)\s*\{"
)


def _strip_comments_and_strings(code):
    """Reemplaza comentarios y literales de texto/caracter por espacios (del
    mismo largo, conservando los saltos de línea), para que contar llaves y
    paréntesis no se confunda con algo que está dentro de un string o un
    comentario. El resultado tiene exactamente el mismo largo que `code`,
    así que un índice vale para los dos (se usa este para la estructura, y
    el original para lo que se muestra en el diagrama)."""
    out = []
    i = 0
    n = len(code)
    while i < n:
        two = code[i:i + 2]
        if two == "//":
            j = code.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif two == "/*":
            j = code.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(" " if ch != "\n" else "\n" for ch in code[i:j]))
            i = j
        elif code[i] in "\"'`":
            quote = code[i]
            j = i + 1
            while j < n:
                if code[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if code[j] == quote:
                    j += 1
                    break
                j += 1
            out.append("".join(" " if ch != "\n" else "\n" for ch in code[i:j]))
            i = j
        else:
            out.append(code[i])
            i += 1
    return "".join(out)


def _match_paren_block(text, start):
    """`text[start]` es '('. Devuelve el índice justo después del ')' que
    cierra ese paréntesis (contando el anidamiento)."""
    depth, i, n = 0, start, len(text)
    while i < n:
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _match_brace_block(text, start):
    """`text[start]` es '{'. Devuelve (inicio_del_cuerpo, fin_del_cuerpo),
    donde fin_del_cuerpo es el índice del '}' de cierre (sin incluirlo)."""
    depth, i, n = 0, start, len(text)
    while i < n:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return start + 1, i
        i += 1
    return start + 1, n


def _skip_ws(text, pos, end):
    while pos < end and text[pos] in " \t\r\n":
        pos += 1
    return pos


def _find_body(stripped, pos, end):
    """A partir de `pos` (justo tras la condición de un if/for/while),
    encuentra su cuerpo: con llaves `{ ... }`, o sin ellas hasta el
    próximo ';'. Devuelve (inicio, fin, siguiente_posición)."""
    p = _skip_ws(stripped, pos, end)
    if p < end and stripped[p] == "{":
        body_start, body_end = _match_brace_block(stripped, p)
        return body_start, body_end, body_end + 1
    semi = stripped.find(";", p)
    semi = end if semi == -1 else semi + 1
    return p, semi, semi


def list_functions_generic(code: str):
    """Nombres de función detectados en `code` (best-effort), en el orden
    en que aparecen."""
    stripped = _strip_comments_and_strings(code)
    names = []
    for m in _FUNC_RE.finditer(stripped):
        name = m.group(1)
        if name not in _CONTROL_KEYWORDS and name not in names:
            names.append(name)
    return names


def _process_one_stmt(dot, counter, stripped, original, pos, end, current, edge_label):
    rest = stripped[pos:end]

    if re.match(r"if\s*\(", rest):
        cond_start = pos + rest.index("(")
        cond_end = _match_paren_block(stripped, cond_start)
        cond_text = original[cond_start + 1:cond_end - 1].strip()

        body_start, body_end, next_pos = _find_body(stripped, cond_end, end)
        cond_id = counter.next()
        dot.node(cond_id, _short(cond_text), shape="diamond", style="filled", fillcolor="#FFE9A8")
        _link(dot, current, cond_id, edge_label)
        true_exits = _process_block(dot, counter, stripped, original, body_start, body_end, [cond_id], "Sí")

        p = _skip_ws(stripped, next_pos, end)
        if stripped[p:p + 4] == "else" and (p + 4 >= end or not stripped[p + 4].isalnum()):
            p = _skip_ws(stripped, p + 4, end)
            if re.match(r"if\s*\(", stripped[p:end]):
                # "else if": se procesa como un if anidado dentro de la
                # rama "No", y lo que quede abierto de ese if anidado es
                # lo que sigue abierto de esta rama.
                next_pos, false_exits = _process_one_stmt(
                    dot, counter, stripped, original, p, end, [cond_id], "No"
                )
                return next_pos, true_exits + false_exits
            else:
                # "else" simple (sin "if"): su cuerpo empieza en `p`.
                else_body_start, else_body_end, next_pos = _find_body(stripped, p, end)
                false_exits = _process_block(
                    dot, counter, stripped, original, else_body_start, else_body_end, [cond_id], "No"
                )
                return next_pos, true_exits + false_exits

        return next_pos, true_exits + [cond_id]

    if re.match(r"for\s*\(", rest) or re.match(r"while\s*\(", rest):
        is_for = rest.startswith("for")
        cond_start = pos + rest.index("(")
        cond_end = _match_paren_block(stripped, cond_start)
        cond_text = original[cond_start + 1:cond_end - 1].strip()
        body_start, body_end, next_pos = _find_body(stripped, cond_end, end)

        header_id = counter.next()
        label = ("para " if is_for else "mientras ") + _short(cond_text, 34)
        dot.node(header_id, _short(label), shape="diamond", style="filled", fillcolor="#C9E4FF")
        _link(dot, current, header_id, edge_label)
        body_exits = _process_block(dot, counter, stripped, original, body_start, body_end, [header_id], "Sí")
        _link(dot, body_exits, header_id, "repite", style="dashed")
        return next_pos, [header_id]

    m = re.match(r"(return|break|continue)\b", rest)
    if m:
        semi = stripped.find(";", pos)
        semi = end if semi == -1 else semi + 1
        text = original[pos:semi].strip().rstrip(";").strip()
        node_id = counter.next()
        dot.node(node_id, _short(text or m.group(1)), shape="box", style="filled", fillcolor="#FFD0D0")
        _link(dot, current, node_id, edge_label)
        return semi, []

    if re.match(r"switch\s*\(", rest) or re.match(r"do\b", rest) or re.match(r"catch\s*\(", rest):
        # No se diagraman por dentro (serían casos especiales de verdad);
        # se muestran como una sola caja con el encabezado, y se salta
        # todo su cuerpo entre llaves.
        brace = stripped.find("{", pos)
        if brace == -1 or brace >= end:
            semi = stripped.find(";", pos)
            semi = end if semi == -1 else semi + 1
            node_id = counter.next()
            dot.node(node_id, _short(original[pos:semi].strip()), shape="box")
            _link(dot, current, node_id, edge_label)
            return semi, [node_id]
        header_text = original[pos:brace].strip()
        _, body_end = _match_brace_block(stripped, brace)
        node_id = counter.next()
        dot.node(node_id, _short(header_text + " { ... }"), shape="box", style="dashed")
        _link(dot, current, node_id, edge_label)
        return body_end + 1, [node_id]

    # Sentencia genérica: hasta el próximo ';' al mismo nivel (o, si no hay
    # ninguno, hasta un bloque '{ ... }' suelto, o hasta el final).
    semi = stripped.find(";", pos)
    brace = stripped.find("{", pos)
    if brace != -1 and (semi == -1 or brace < semi) and brace < end:
        _, body_end = _match_brace_block(stripped, brace)
        text = original[pos:brace].strip()
        node_id = counter.next()
        dot.node(node_id, _short(text or "{ ... }"))
        _link(dot, current, node_id, edge_label)
        return body_end + 1, [node_id]
    semi = end if semi == -1 or semi >= end else semi + 1
    text = original[pos:semi].strip()
    node_id = counter.next()
    dot.node(node_id, _short(text))
    _link(dot, current, node_id, edge_label)
    return semi, [node_id]


def _process_block(dot, counter, stripped, original, pos, end, current, first_edge_label=None):
    first = True
    while True:
        pos = _skip_ws(stripped, pos, end)
        while pos < end and stripped[pos] == ";":
            pos += 1
            pos = _skip_ws(stripped, pos, end)
        if pos >= end:
            break
        label = first_edge_label if first else None
        first = False
        pos, current = _process_one_stmt(dot, counter, stripped, original, pos, end, current, label)
        if not current:
            break  # el resto del bloque es código muerto (tras return/break/continue)
    return current


def build_flowchart_generic(code: str, function_name=None):
    """Igual que `flowchart.build_flowchart`, pero con el analizador de
    texto "genérico" (ver el docstring del módulo) en vez del AST de
    Python. Lanza FlowchartError con un mensaje legible si algo falla."""
    try:
        import graphviz
    except Exception:
        raise FlowchartError("Instala el paquete 'graphviz' (pip install graphviz) y el binario 'dot'.")

    stripped = _strip_comments_and_strings(code)

    if function_name:
        m = None
        for match in _FUNC_RE.finditer(stripped):
            if match.group(1) == function_name:
                m = match
                break
        if m is None:
            raise FlowchartError(f"No se encontró la función '{function_name}'.")
        brace_pos = m.end() - 1
        body_start, body_end = _match_brace_block(stripped, brace_pos)
        title = f"función {function_name}()"
    else:
        body_start, body_end = 0, len(stripped)
        title = "módulo"

    if not stripped[body_start:body_end].strip():
        raise FlowchartError("No hay nada que graficar (el cuerpo está vacío).")

    dot = graphviz.Digraph(format="png")
    dot.attr(rankdir="TB", label=title, fontsize="12")
    dot.attr("node", fontname="Helvetica", fontsize="10")
    dot.attr("edge", fontname="Helvetica", fontsize="9")

    counter = _Counter()
    start_id = "inicio"
    dot.node(start_id, "Inicio", shape="oval", style="filled", fillcolor="#B6F2B6")
    exits = _process_block(dot, counter, stripped, code, body_start, body_end, [start_id])

    if exits:
        end_id = "fin"
        dot.node(end_id, "Fin", shape="oval", style="filled", fillcolor="#F2B6B6")
        _link(dot, exits, end_id)

    return dot
