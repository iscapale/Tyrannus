"""
Motor de autocompletado:
- Para archivos .py: usa Jedi (analiza el código real: variables, funciones,
  clases, imports) para sugerencias inteligentes y precisas.
- Para cualquier otro lenguaje: combina palabras clave del lenguaje
  (codeditor.keywords) con las palabras ya escritas en el propio documento,
  así siempre sugiere identificadores que el usuario ya usó.
"""
import os
import re

from .keywords import keywords_for_extension

_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Jedi es pesado de importar (bastante más de 100ms) y antes se cargaba
# SIEMPRE al abrir el editor, aunque el archivo no fuera Python ni el
# usuario llegara a pedir autocompletado — eso sumaba tiempo muerto a
# cada arranque de Tyrannus. Ahora se importa perezosamente, la primera
# vez que de verdad se necesita (ver _get_jedi), así el costo solo lo paga
# quien realmente usa autocompletado/ayuda de firma de Python.
_jedi_module = None
_jedi_import_failed = False


def _get_jedi():
    global _jedi_module, _jedi_import_failed
    if _jedi_module is not None or _jedi_import_failed:
        return _jedi_module
    try:
        import jedi
        _jedi_module = jedi
    except Exception:
        _jedi_import_failed = True
    return _jedi_module


def _has_jedi():
    return _get_jedi() is not None


def word_completions(full_text: str, filename: str, prefix: str, limit=50):
    """Autocompletado genérico por palabras: keywords del lenguaje + palabras
    usadas en el documento, filtradas por el prefijo que el usuario escribió."""
    ext = os.path.splitext(filename)[1]
    candidates = set(keywords_for_extension(ext))
    candidates.update(_WORD_RE.findall(full_text))
    if not prefix:
        return []
    prefix_lower = prefix.lower()
    matches = sorted(
        {c for c in candidates if c.lower().startswith(prefix_lower) and c.lower() != prefix_lower}
    )
    return matches[:limit]


def jedi_completions(full_text: str, line: int, column: int, limit=50):
    """Autocompletado inteligente para Python usando Jedi.
    line es 1-indexado (como lo pide Jedi), column es 0-indexado."""
    jedi = _get_jedi()
    if jedi is None:
        return []
    try:
        script = jedi.Script(code=full_text)
        completions = script.complete(line, column)
        results = []
        for c in completions[:limit]:
            results.append({
                "name": c.name,
                "type": c.type,
                "description": (c.description or "")[:80],
            })
        return results
    except Exception:
        return []


def get_completions(full_text: str, filename: str, line: int, column: int, prefix: str):
    """Punto de entrada único: decide qué motor usar según la extensión."""
    ext = os.path.splitext(filename)[1].lower()
    if ext in (".py", ".pyw") and _has_jedi():
        results = jedi_completions(full_text, line, column)
        names = [r["name"] for r in results if r["name"].lower().startswith(prefix.lower())]
        if names:
            return names
        # Si Jedi no devolvió nada útil (p. ej. línea vacía), cae al genérico.
    return word_completions(full_text, filename, prefix)


def signature_help(full_text: str, filename: str, line: int, column: int):
    """Ayuda de firma (signature help) para Python con Jedi: mientras el
    cursor está dentro de los paréntesis de una llamada, devuelve un texto
    de una línea tipo 'nombre(a, [b], c)' con el parámetro activo resaltado
    entre corchetes, o None si no hay una llamada activa en esa posición."""
    ext = os.path.splitext(filename)[1].lower()
    jedi = _get_jedi()
    if ext not in (".py", ".pyw") or jedi is None:
        return None
    try:
        script = jedi.Script(code=full_text)
        signatures = script.get_signatures(line, column)
        if not signatures:
            return None
        sig = signatures[0]
        params = []
        active_index = sig.index
        for i, param in enumerate(sig.params):
            text = param.to_string() if hasattr(param, "to_string") else param.name
            if i == active_index:
                params.append(f"[{text}]")
            else:
                params.append(text)
        return f"{sig.name}({', '.join(params)})"
    except Exception:
        return None
