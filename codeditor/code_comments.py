"""Comentarios ("anotaciones") sobre un bloque de código, al estilo de los
comentarios en un lector de PDF: seleccionas un rango de texto, le dejas
una nota, y queda ligada a ESE bloque — hacer clic en ella en el panel
"Comentarios" te lleva directo ahí, y "Resolver" la quita (del panel y
del código).

Se guardan con QSettings (la misma organización/aplicación que usa
theme_manager y session_manager), serializados como JSON en un único
valor, agrupados por la ruta absoluta de cada archivo — así persisten
entre sesiones: la próxima vez que abras ese archivo, tus comentarios
pendientes siguen ahí.

Este módulo solo guarda/lee la posición APROXIMADA (línea de inicio/fin +
un fragmento del texto original) y deja que editor_widget.py haga el
seguimiento EXACTO mientras el archivo está abierto, con un QTextCursor
"vivo" que se ajusta solo con cada edición. Si el archivo cambió entre
sesiones y la línea guardada ya no coincide con el fragmento original,
editor_widget.py intenta reubicarlo buscando ese fragmento en el texto
actual — mejor esfuerzo, no garantizado (igual que el resto de los
análisis "aproximados" del proyecto, como el Mapa del proyecto)."""
import json
import time
import uuid

from .theme_manager import _settings

_SETTINGS_KEY = "comments/state"

# Un fragmento más largo que esto no aporta nada para "reubicar" el
# comentario y solo hincha lo guardado en QSettings.
_MAX_SNIPPET_CHARS = 400


def _load_all():
    """dict: ruta_absoluta -> lista de comentarios. Nunca falla: ante
    cualquier dato corrupto o QSettings no disponible, devuelve {}."""
    try:
        raw = _settings().value(_SETTINGS_KEY, "")
    except Exception:
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _save_all(data):
    try:
        _settings().setValue(_SETTINGS_KEY, json.dumps(data))
    except Exception:
        pass  # perder un comentario nunca debe impedir seguir trabajando


def get_comments(file_path):
    """Los comentarios pendientes de `file_path`, ordenados por línea de
    inicio. Cada uno: {"id", "start_line", "end_line", "snippet", "text",
    "created_at"} — líneas 0-indexadas (como QTextBlock.blockNumber())."""
    if not file_path:
        return []
    comments = _load_all().get(file_path, [])
    if not isinstance(comments, list):
        return []
    return sorted(
        (c for c in comments if isinstance(c, dict)),
        key=lambda c: c.get("start_line", 0),
    )


def add_comment(file_path, start_line, end_line, snippet, text):
    data = _load_all()
    comment = {
        "id": uuid.uuid4().hex,
        "start_line": max(0, start_line),
        "end_line": max(start_line, end_line),
        "snippet": (snippet or "")[:_MAX_SNIPPET_CHARS],
        "text": text,
        "created_at": time.time(),
    }
    data.setdefault(file_path, []).append(comment)
    _save_all(data)
    return comment


def resolve_comment(file_path, comment_id):
    """Elimina el comentario `comment_id` de `file_path` ("marcarlo como
    resuelto" = quitarlo, al estilo de resolver un comentario en un PDF
    o en Google Docs). Devuelve True si de verdad existía ese comentario."""
    data = _load_all()
    comments = data.get(file_path, [])
    if not isinstance(comments, list):
        return False
    remaining = [c for c in comments if isinstance(c, dict) and c.get("id") != comment_id]
    if len(remaining) == len(comments):
        return False
    if remaining:
        data[file_path] = remaining
    else:
        data.pop(file_path, None)
    _save_all(data)
    return True


def update_comment_position(file_path, comment_id, start_line, end_line, snippet=None):
    """Actualiza en disco dónde quedó un comentario tras editar el
    archivo durante la sesión (ver CodeEditor._persist_comment_positions,
    que llama esto al guardar o cerrar). Si `comment_id` no existe ya
    (por ejemplo, se resolvió desde otra pestaña mientras tanto), no hace
    nada — no vuelve a crearlo."""
    data = _load_all()
    comments = data.get(file_path, [])
    if not isinstance(comments, list):
        return False
    changed = False
    for c in comments:
        if isinstance(c, dict) and c.get("id") == comment_id:
            c["start_line"] = max(0, start_line)
            c["end_line"] = max(start_line, end_line)
            if snippet is not None:
                c["snippet"] = snippet[:_MAX_SNIPPET_CHARS]
            changed = True
            break
    if changed:
        data[file_path] = comments
        _save_all(data)
    return changed


def update_comment_text(file_path, comment_id, text):
    """Cambia el texto de la nota de un comentario ya existente (editarlo),
    sin tocar su posición. Devuelve True si el comentario existía."""
    data = _load_all()
    comments = data.get(file_path, [])
    if not isinstance(comments, list):
        return False
    changed = False
    for c in comments:
        if isinstance(c, dict) and c.get("id") == comment_id:
            c["text"] = text
            changed = True
            break
    if changed:
        data[file_path] = comments
        _save_all(data)
    return changed


def rename_file(old_path, new_path):
    """Migra los comentarios guardados de `old_path` a `new_path` — se usa
    al renombrar un archivo desde el editor, para que sus comentarios no
    queden huérfanos bajo la ruta vieja."""
    if old_path == new_path:
        return
    data = _load_all()
    if old_path in data:
        data[new_path] = data.pop(old_path)
        _save_all(data)


def has_comments(file_path):
    return bool(get_comments(file_path))
