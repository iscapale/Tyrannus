"""
Coincidencia difusa simple (subsequence matching), al estilo del buscador de
archivos y la paleta de comandos de Sublime Text / VSCode: "mw" encuentra
"main_window.py", sin que las letras sean necesariamente consecutivas.
"""


def fuzzy_score(query: str, text: str):
    """None si `query` no es subsecuencia de `text` (sin distinguir
    mayúsculas). Si coincide, un puntaje donde MENOR es mejor (coincidencias
    más compactas y más cercanas al inicio puntúan mejor)."""
    if not query:
        return 0
    q = query.lower()
    t = text.lower()

    ti = 0
    first_match = None
    last_match = None
    for qc in q:
        idx = t.find(qc, ti)
        if idx == -1:
            return None
        if first_match is None:
            first_match = idx
        last_match = idx
        ti = idx + 1

    span = last_match - first_match
    return span + first_match * 0.1


def fuzzy_filter(query: str, items, key=lambda x: x, limit=50):
    """Devuelve `items` que son coincidencia difusa de `query`, mejor primero.
    `key` extrae el texto a comparar de cada item."""
    scored = []
    for item in items:
        score = fuzzy_score(query, key(item))
        if score is not None:
            scored.append((score, item))
    scored.sort(key=lambda pair: pair[0])
    return [item for _, item in scored[:limit]]
