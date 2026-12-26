"""
Extrae la estructura de símbolos (clases, funciones, métodos) de un
archivo de código — usado por el panel "Outline" (outline_panel.py) y
por la barra de breadcrumbs de MainWindow (archivo > Clase > método()).

Para Python se usa el módulo `ast` de la librería estándar: da una
estructura real (anidada, con métodos DENTRO de su clase) y números de
línea exactos, sin depender de que el código esté "bonito" ni de
heurísticas de texto.

Para el resto de los lenguajes (JS/TS/C/C++/Java/Go/PHP...) se reutiliza
la misma detección de funciones por regex que ya usa el diagrama de
flujo genérico (flowchart_generic.py) — best-effort y sin anidar (lista
plana), pero sirve igual para saltar rápido a una función.
"""
import ast

from . import flowchart_generic

_PYTHON_EXTENSIONS = {".py", ".pyw"}


def extract_outline(code: str, extension: str):
    """Devuelve una lista de nodos {"name", "kind", "line", "children"}
    en el orden en que aparecen en el archivo. "kind" es "class",
    "function" o "method". Para Python, "children" puede tener
    sub-nodos (métodos de una clase, funciones anidadas); para los
    demás lenguajes siempre viene vacío (lista plana)."""
    if extension in _PYTHON_EXTENSIONS:
        return _extract_python_outline(code)
    return _extract_generic_outline(code)


def _extract_python_outline(code: str):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    def visit_body(body, inside_class):
        nodes = []
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if inside_class else "function"
                nodes.append({
                    "name": stmt.name,
                    "kind": kind,
                    "line": stmt.lineno,
                    "end_line": getattr(stmt, "end_lineno", stmt.lineno),
                    "children": visit_body(stmt.body, inside_class=False),
                })
            elif isinstance(stmt, ast.ClassDef):
                nodes.append({
                    "name": stmt.name,
                    "kind": "class",
                    "line": stmt.lineno,
                    "end_line": getattr(stmt, "end_lineno", stmt.lineno),
                    "children": visit_body(stmt.body, inside_class=True),
                })
        return nodes

    return visit_body(tree.body, inside_class=False)


def _extract_generic_outline(code: str):
    stripped = flowchart_generic._strip_comments_and_strings(code)
    nodes = []
    seen_lines = set()
    for m in flowchart_generic._FUNC_RE.finditer(stripped):
        name = m.group(1)
        if name in flowchart_generic._CONTROL_KEYWORDS:
            continue
        line = stripped[:m.start()].count("\n") + 1
        if line in seen_lines:
            continue
        seen_lines.add(line)
        nodes.append({
            "name": name, "kind": "function", "line": line,
            "end_line": line, "children": [],
        })
    # Clases/estructuras — best-effort con una regex simple aparte (no
    # forma parte del diagrama de flujo genérico, así que se busca acá
    # directamente): "class Nombre" en C++/Java/TS, o "struct Nombre".
    import re
    class_re = re.compile(r"(?m)^[ \t]*(?:export\s+)?(?:class|struct|interface)\s+(\w+)")
    for m in class_re.finditer(stripped):
        line = stripped[:m.start()].count("\n") + 1
        if line in seen_lines:
            continue
        seen_lines.add(line)
        nodes.append({
            "name": m.group(1), "kind": "class", "line": line,
            "end_line": line, "children": [],
        })
    nodes.sort(key=lambda n: n["line"])
    return nodes


def flatten_outline(nodes):
    """Aplana el árbol a una lista simple (nombre, kind, line), en orden
    de línea — útil para el breadcrumb (buscar la cadena de scopes que
    contiene una línea dada)."""
    flat = []
    for node in nodes:
        flat.append(node)
        flat.extend(flatten_outline(node.get("children", [])))
    return sorted(flat, key=lambda n: n["line"])


def breadcrumb_path_for_line(nodes, line):
    """Devuelve la lista de nodos (de más externo a más interno) cuyo
    rango de líneas contiene `line` — por ejemplo [ClaseX, metodo_y]
    para mostrar como "ClaseX > metodo_y()" en la barra de breadcrumbs."""
    path = []

    def search(candidates):
        for node in candidates:
            if node["line"] <= line <= node.get("end_line", node["line"]):
                path.append(node)
                search(node.get("children", []))
                return

    search(nodes)
    return path
