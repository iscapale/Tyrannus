"""Generador de comentarios de documentación para TODO el código, no solo
para las funciones.

Analiza el archivo Python actual con `ast` y agrega un comentario explicando
en español qué hace, encima de:

  - Cada función/método (parámetros, si devuelve algo, si lanza excepciones).
  - Cada clase (de qué hereda, qué métodos define).
  - Cada sentencia "normal" del código, tanto a nivel de módulo como dentro
    de funciones, métodos, condicionales, bucles, etc.: if/elif, for, while,
    try/except, with, return, raise, assert, import, asignaciones, llamadas
    a función sueltas, break/continue...

Una sentencia que ya tiene un comentario justo encima no se vuelve a
comentar (para no duplicar). Las líneas en blanco, los `pass` y los
docstrings (la cadena de texto al inicio de un módulo, clase o función) se
dejan tal cual, porque ya cumplen ese papel de documentación.

Si el usuario configuró la clave de alguno de los proveedores de IA
GRATUITOS de `free_llm.py` (OpenRouter, Groq, Google Gemini o Hugging Face),
los comentarios de funciones/métodos los redacta un modelo real de IA; si no
hay ninguna clave configurada, o la llamada falla, se usa un generador
basado en reglas a partir del propio código. Los comentarios de clases y de
sentencias sueltas siempre se generan por reglas (son muchos y pequeños, así
que no vale la pena consultar la IA para cada uno) — nunca se usa un
servicio de pago.
"""

import ast

from PyQt5.QtCore import QThread, pyqtSignal

from . import free_llm

# Tipos de nodo que ya tienen su propio comentario, más rico, generado por
# generate_comment()/_rule_based_class_comment(). El recorrido genérico de
# sentencias no les crea un comentario aparte, pero sí sigue recorriendo su
# interior (su cuerpo) para comentar lo que hay dentro.
_HANDLED_SEPARATELY = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

# Sentencias que no necesitan comentario: ya son autoexplicativas.
_SKIP_TYPES = (ast.Pass,)


def _unparse(node):
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


def _short(text, limit=60):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def already_commented_above(lines, lineno):
    """True si la línea no vacía justo antes de `lineno` (1-indexada) ya es
    un comentario '#', para no duplicar comentarios."""
    idx = lineno - 2  # línea anterior, 0-indexada
    while idx >= 0 and lines[idx].strip() == "":
        idx -= 1
    return idx >= 0 and lines[idx].strip().startswith("#")


def _is_docstring_expr(node, body, index):
    """True si `node` es la cadena de documentación (docstring) al inicio de
    un módulo, clase o función — esas ya documentan por sí solas."""
    return (
        index == 0
        and isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


# ------------------------------------------------------------------------ #
# Comentarios de funciones (con posible IA)
# ------------------------------------------------------------------------ #
def _rule_based_comment(func_node):
    """Construye una frase corta en español a partir de la firma y el cuerpo
    de la función, sin necesidad de IA ni de ejecutar el código."""
    name_words = func_node.name.replace("_", " ").strip()
    args = [a.arg for a in func_node.args.args if a.arg not in ("self", "cls")]

    sentence = name_words[:1].upper() + name_words[1:] if name_words else "Función"
    if args:
        if len(args) == 1:
            sentence += f", usando {args[0]}"
        else:
            sentence += f", a partir de {', '.join(args[:-1])} y {args[-1]}"
    sentence += "."

    has_return_value = any(
        isinstance(n, ast.Return) and n.value is not None
        for n in ast.walk(func_node)
    )
    raised = sorted({
        _unparse(n.exc)
        for n in ast.walk(func_node)
        if isinstance(n, ast.Raise) and n.exc is not None
    })

    extra = []
    if has_return_value:
        extra.append("Devuelve un resultado.")
    if raised:
        extra.append(f"Puede lanzar: {', '.join(raised)}.")

    return " ".join([sentence] + extra)


def _ai_comment(func_source):
    """Prueba los proveedores de IA gratuitos definidos en free_llm.py.
    Devuelve None si no hay ninguna clave configurada o si fallan todas las
    llamadas, para que el llamador use el resultado offline (por reglas)
    como respaldo."""
    if not free_llm.has_any_provider_configured():
        return None
    text, _source = free_llm.ask(
        system_prompt=(
            "Escribes, en español, UNA sola línea breve (máximo 20 "
            "palabras) explicando qué hace la función de código que te "
            "paso. Responde únicamente con esa línea, sin comillas, sin "
            "markdown, sin repetir el código ni el nombre de la función "
            "entre comillas."
        ),
        user_content=func_source,
        max_tokens=120,
    )
    if not text:
        return None
    return text.splitlines()[0].strip() or None


def generate_comment(full_source, func_node):
    """Devuelve el texto del comentario (sin el '#' inicial) para
    `func_node`, probando primero con IA y usando reglas si no hay IA o
    falla."""
    try:
        func_source = ast.get_source_segment(full_source, func_node) or ""
    except Exception:
        func_source = ""

    ai_text = _ai_comment(func_source) if func_source else None
    return ai_text or _rule_based_comment(func_node)


# ------------------------------------------------------------------------ #
# Comentarios de clases (siempre por reglas)
# ------------------------------------------------------------------------ #
def generate_class_comment(class_node):
    bases = [_unparse(b) for b in class_node.bases]
    method_names = [
        n.name for n in class_node.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]

    sentence = f"Clase {class_node.name}"
    if bases:
        sentence += f", que hereda de {', '.join(bases)}"
    sentence += "."

    if method_names:
        shown = method_names[:4]
        extra = "..." if len(method_names) > 4 else ""
        sentence += f" Define: {', '.join(shown)}{extra}."

    return sentence


# ------------------------------------------------------------------------ #
# Comentarios del resto de sentencias (siempre por reglas; son muchas y
# cortas, consultar la IA para cada una sería lento e innecesario)
# ------------------------------------------------------------------------ #
def _describe_statement(node):
    if isinstance(node, ast.If):
        return f"Si se cumple que {_short(_unparse(node.test))}, hace lo siguiente."
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return f"Recorre {_short(_unparse(node.iter))} con la variable {_unparse(node.target)}."
    if isinstance(node, ast.While):
        return f"Mientras se cumpla que {_short(_unparse(node.test))}, repite el bloque."
    if isinstance(node, ast.Try):
        exc_types = [_unparse(h.type) for h in node.handlers if h.type is not None]
        if exc_types:
            return f"Intenta ejecutar el bloque; si falla, captura: {', '.join(exc_types)}."
        return "Intenta ejecutar el bloque y captura cualquier error."
    if isinstance(node, (ast.With, ast.AsyncWith)):
        items = ", ".join(_short(_unparse(it.context_expr)) for it in node.items)
        return f"Usa el contexto de {items} para este bloque."
    if isinstance(node, ast.Return):
        return "Devuelve un resultado." if node.value is not None else "Termina la función aquí."
    if isinstance(node, ast.Raise):
        if node.exc is not None:
            return f"Lanza la excepción {_short(_unparse(node.exc))}."
        return "Vuelve a lanzar la excepción actual."
    if isinstance(node, ast.Assert):
        return f"Verifica que se cumpla: {_short(_unparse(node.test))}."
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return "Importa el/los módulo(s) necesarios."
    if isinstance(node, ast.Global):
        return f"Usa la(s) variable(s) global(es): {', '.join(node.names)}."
    if isinstance(node, ast.Nonlocal):
        return f"Usa la(s) variable(s) del alcance exterior: {', '.join(node.names)}."
    if isinstance(node, ast.Delete):
        return "Elimina la(s) variable(s) indicada(s)."
    if isinstance(node, ast.Break):
        return "Sale del bucle."
    if isinstance(node, ast.Continue):
        return "Pasa a la siguiente vuelta del bucle."
    if isinstance(node, ast.AugAssign):
        return f"Actualiza {_unparse(node.target)} usando su valor actual."
    if isinstance(node, ast.AnnAssign):
        return f"Define {_unparse(node.target)}."
    if isinstance(node, ast.Assign):
        targets = ", ".join(_unparse(t) for t in node.targets)
        return f"Asigna un valor a {targets}."
    if isinstance(node, ast.Expr):
        if isinstance(node.value, ast.Call):
            return f"Llama a {_short(_unparse(node.value.func))}."
        return "Evalúa esta expresión."
    return "Ejecuta esta instrucción."


def _iter_statements(body):
    """Recorre recursivamente TODOS los bloques de sentencias del archivo
    (incluidos los que están dentro de funciones, clases, condicionales,
    bucles, try/except, with...) y entrega (nodo, lista_que_lo_contiene,
    índice_en_esa_lista) para cada sentencia encontrada."""
    for idx, node in enumerate(body):
        yield node, body, idx
        for attr in ("body", "orelse", "finalbody"):
            child_body = getattr(node, attr, None)
            if child_body:
                yield from _iter_statements(child_body)
        for handler in getattr(node, "handlers", []):
            yield from _iter_statements(handler.body)


class DocGenWorker(QThread):
    """Genera comentarios para todo el código indicado, en un hilo aparte,
    para no congelar la interfaz mientras se consulta la IA (si está
    disponible para las funciones) o se analiza un archivo grande."""

    done = pyqtSignal(list)   # [(lineno, texto_comentario, indentacion), ...]
    failed = pyqtSignal(str)

    def __init__(self, code, parent=None):
        super().__init__(parent)
        self.code = code

    def run(self):
        try:
            tree = ast.parse(self.code)
        except SyntaxError as exc:
            self.failed.emit(f"No se pudo analizar el archivo (error de sintaxis): {exc}")
            return

        lines = self.code.split("\n")

        def eligible(lineno):
            return not already_commented_above(lines, lineno)

        results = []

        # 1) Funciones y métodos (con posible IA)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and eligible(node.lineno):
                comment = generate_comment(self.code, node)
                results.append((node.lineno, comment, " " * node.col_offset))

        # 2) Clases
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and eligible(node.lineno):
                results.append((node.lineno, generate_class_comment(node), " " * node.col_offset))

        # 3) Todas las demás sentencias (a nivel de módulo y dentro de
        #    funciones/clases/condicionales/bucles/try-except/with...)
        for node, body, idx in _iter_statements(tree.body):
            if isinstance(node, _HANDLED_SEPARATELY) or isinstance(node, _SKIP_TYPES):
                continue
            if _is_docstring_expr(node, body, idx):
                continue
            if not eligible(node.lineno):
                continue
            results.append((node.lineno, _describe_statement(node), " " * node.col_offset))

        # Puede haber más de un nodo empezando en la misma línea física (por
        # ejemplo "if x: return y" todo en una línea) — nos quedamos con un
        # solo comentario por línea.
        seen_lines = set()
        deduped = []
        for lineno, comment, indent in sorted(results, key=lambda r: r[0]):
            if lineno in seen_lines:
                continue
            seen_lines.add(lineno)
            deduped.append((lineno, comment, indent))

        self.done.emit(deduped)
