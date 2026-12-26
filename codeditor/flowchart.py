"""
Generación de diagramas de flujo a partir del AST de una función Python,
renderizados con Graphviz (elegido por el usuario en vez de Mermaid.js /
React Flow, para no necesitar QWebEngineView).

Es una representación simplificada del flujo de control (no un CFG
perfecto): condicionales como rombos con ramas "Sí"/"No", bucles con un
rombo de cabecera y una arista de retorno, y sentencias normales como
cajas. `return`/`break`/`continue`/`raise` cortan el flujo de ese camino.
"""
import ast

# graphviz es pesado de importar y antes se cargaba SIEMPRE al abrir
# Tyrannus (este módulo se importa desde main_window a través de
# flowchart_generic/flowchart_panel), aunque el usuario nunca llegara a
# generar un diagrama de flujo — eso sumaba tiempo muerto a cada
# arranque. Ahora se importa perezosamente, recién la primera vez que de
# verdad se pide generar un diagrama (ver _get_graphviz).
_graphviz_module = None
_graphviz_import_failed = False


def _get_graphviz():
    global _graphviz_module, _graphviz_import_failed
    if _graphviz_module is not None or _graphviz_import_failed:
        return _graphviz_module
    try:
        import graphviz
        _graphviz_module = graphviz
    except Exception:
        _graphviz_import_failed = True
    return _graphviz_module


class FlowchartError(Exception):
    pass


def list_functions(code: str):
    """Devuelve los nombres de las funciones (de primer nivel o anidadas)
    definidas en `code`, en el orden en que aparecen."""
    tree = ast.parse(code)
    return [
        node.name for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _short(text, limit=46):
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _unparse(node):
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


class _Counter:
    def __init__(self):
        self.n = 0

    def next(self):
        self.n += 1
        return f"n{self.n}"


def _link(dot, sources, target, label=None, **kwargs):
    for s in sources:
        if label:
            dot.edge(s, target, label=label, **kwargs)
        else:
            dot.edge(s, target, **kwargs)


def _process_body(dot, counter, body, current, first_edge_label=None):
    for i, stmt in enumerate(body):
        label = first_edge_label if i == 0 else None
        current = _process_stmt(dot, counter, stmt, current, label)
        if not current:
            break  # el resto del bloque es código muerto (tras return/raise/...)
    return current


def _process_stmt(dot, counter, stmt, current, edge_label):
    if isinstance(stmt, ast.If):
        cond_id = counter.next()
        dot.node(cond_id, _short(_unparse(stmt.test)), shape="diamond", style="filled", fillcolor="#FFE9A8")
        _link(dot, current, cond_id, edge_label)
        true_exits = _process_body(dot, counter, stmt.body, [cond_id], "Sí")
        false_exits = _process_body(dot, counter, stmt.orelse, [cond_id], "No") if stmt.orelse else [cond_id]
        return true_exits + false_exits

    if isinstance(stmt, (ast.For, ast.AsyncFor)):
        header_id = counter.next()
        label = f"para {_unparse(stmt.target)} en {_short(_unparse(stmt.iter), 30)}"
        dot.node(header_id, _short(label), shape="diamond", style="filled", fillcolor="#C9E4FF")
        _link(dot, current, header_id, edge_label)
        body_exits = _process_body(dot, counter, stmt.body, [header_id], "cada elemento")
        _link(dot, body_exits, header_id, "repite", style="dashed")
        return [header_id]

    if isinstance(stmt, ast.While):
        header_id = counter.next()
        dot.node(header_id, _short(_unparse(stmt.test)), shape="diamond", style="filled", fillcolor="#C9E4FF")
        _link(dot, current, header_id, edge_label)
        body_exits = _process_body(dot, counter, stmt.body, [header_id], "Sí")
        _link(dot, body_exits, header_id, "repite", style="dashed")
        return [header_id]

    if isinstance(stmt, ast.Try):
        try_id = counter.next()
        dot.node(try_id, "try:", shape="box", style="filled", fillcolor="#EDEDED")
        _link(dot, current, try_id, edge_label)
        exits = list(_process_body(dot, counter, stmt.body, [try_id]))
        for handler in stmt.handlers:
            htype = _unparse(handler.type) if handler.type else "Exception"
            h_id = counter.next()
            dot.node(h_id, _short(f"except {htype}:"), shape="box", style="dashed")
            dot.edge(try_id, h_id, label="excepción", style="dashed")
            exits.extend(_process_body(dot, counter, handler.body, [h_id]))
        if stmt.finalbody:
            fin_id = counter.next()
            dot.node(fin_id, "finally:", shape="box", style="filled", fillcolor="#EDEDED")
            _link(dot, exits, fin_id)
            exits = _process_body(dot, counter, stmt.finalbody, [fin_id])
        return exits

    if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
        node_id = counter.next()
        dot.node(node_id, _short(_unparse(stmt)), shape="box", style="filled", fillcolor="#FFD0D0")
        _link(dot, current, node_id, edge_label)
        return []  # corta el flujo de este camino

    # Sentencia genérica (asignación, llamada, import, etc.)
    node_id = counter.next()
    dot.node(node_id, _short(_unparse(stmt)), shape="box")
    _link(dot, current, node_id, edge_label)
    return [node_id]


def _find_function(tree, function_name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function_name:
            return node
    return None


def build_flowchart(code: str, function_name=None):
    """Construye un graphviz.Digraph con el diagrama de flujo de la función
    `function_name` (o la primera que encuentre si no se indica, o el
    cuerpo completo del módulo si no hay ninguna función). Lanza
    FlowchartError con un mensaje legible si algo falla."""
    graphviz = _get_graphviz()
    if graphviz is None:
        raise FlowchartError("Instala el paquete 'graphviz' (pip install graphviz) y el binario 'dot'.")

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise FlowchartError(f"El código tiene un error de sintaxis: {exc}")

    # `function_name` es None tanto cuando el usuario elige explícitamente
    # "(módulo completo)" en el panel como cuando no hay ninguna función
    # seleccionada — en ambos casos se grafica el cuerpo COMPLETO del
    # módulo (sus sentencias de primer nivel, funciones incluidas como
    # cajas), nunca "la primera función que aparezca": eso silenciaba por
    # completo la opción "(módulo completo)" en cuanto el archivo tenía
    # alguna función definida, que era justo el caso más común.
    if function_name:
        func = _find_function(tree, function_name)
        if func is None:
            raise FlowchartError(f"No se encontró la función '{function_name}'.")
        body, title = func.body, f"función {function_name}()"
    else:
        body, title = tree.body, "módulo"

    if not body:
        raise FlowchartError("No hay nada que graficar (el cuerpo está vacío).")

    dot = graphviz.Digraph(format="png")
    dot.attr(rankdir="TB", label=title, fontsize="12")
    dot.attr("node", fontname="Helvetica", fontsize="10")
    dot.attr("edge", fontname="Helvetica", fontsize="9")

    counter = _Counter()
    start_id = "inicio"
    dot.node(start_id, "Inicio", shape="oval", style="filled", fillcolor="#B6F2B6")
    exits = _process_body(dot, counter, body, [start_id])

    if exits:
        # Si quedan caminos abiertos (no todos terminan en return/raise/...),
        # los unimos a un nodo "Fin" explícito. Si todos los caminos ya
        # terminan explícitamente, omitimos "Fin" para no dejarlo flotando
        # sin conexión (sería confuso).
        end_id = "fin"
        dot.node(end_id, "Fin", shape="oval", style="filled", fillcolor="#F2B6B6")
        _link(dot, exits, end_id)

    return dot


def render_png_bytes(dot):
    """Renderiza el Digraph a bytes PNG (requiere el binario 'dot' del
    sistema, instalado junto con el paquete graphviz)."""
    try:
        return dot.pipe(format="png")
    except Exception as exc:
        raise FlowchartError(
            f"No se pudo invocar Graphviz (¿está instalado el binario 'dot'?): {exc}"
        )
