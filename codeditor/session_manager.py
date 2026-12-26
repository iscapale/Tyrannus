"""
Sesión con memoria exacta: recuerda qué archivos estaban abiertos, la
posición exacta del cursor y del scroll (horizontal y vertical) de cada
uno, cuál pestaña estaba activa y qué carpeta de proyecto estaba abierta
— para que al volver a abrir Tyrannus todo quede exactamente como se
dejó, en vez de solo recordar "qué pestañas había".

Se guarda con QSettings (la misma organización/aplicación que usa
theme_manager), serializado como JSON en un único valor, así no hace
falta ninguna carpeta ni archivo extra en el proyecto del usuario.
"""
import json
import os

from .theme_manager import _settings

_SESSION_KEY = "session/state"

# Límite razonable de archivos recordados, por si alguna vez se llega a
# tener decenas de pestañas abiertas a la vez.
MAX_FILES = 50


def save_session(start_dir, files):
    """`files` es una lista de dicts, uno por cada pestaña con un archivo
    real en disco (las pestañas "sin título" no se recuerdan, porque no
    hay nada que reabrir):
        {
            "path": ruta absoluta del archivo,
            "cursor": posición del cursor (entero, offset de caracteres),
            "h_scroll": valor de la barra de scroll horizontal,
            "v_scroll": valor de la barra de scroll vertical,
            "active": True si era la pestaña activa al cerrar,
        }
    Si algo falla al guardar (p. ej. QSettings no disponible en el
    entorno), se ignora en silencio: perder la sesión no debe impedir
    que el editor cierre normalmente.
    """
    state = {"start_dir": start_dir, "files": files[:MAX_FILES]}
    try:
        _settings().setValue(_SESSION_KEY, json.dumps(state))
    except Exception:
        pass


def load_session():
    """Devuelve el dict guardado por save_session(), o None si no hay
    sesión previa o quedó corrupta. Los archivos que ya no existen en
    disco se filtran aquí mismo, para que quien restaure la sesión no
    tenga que preocuparse por rutas inválidas."""
    raw = _settings().value(_SESSION_KEY, None)
    if not raw:
        return None
    try:
        state = json.loads(raw)
    except Exception:
        return None
    if not isinstance(state, dict) or not isinstance(state.get("files"), list):
        return None

    valid_files = []
    for entry in state["files"]:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if path and os.path.isfile(path):
            valid_files.append(entry)
    state["files"] = valid_files
    return state


def load_start_dir():
    """Solo la carpeta de proyecto que estaba abierta en la última sesión
    (o None si no hay sesión guardada, quedó corrupta, o esa carpeta ya
    no existe en disco) — MainWindow la usa para que el explorador de
    archivos recuerde en qué carpeta te habías quedado la próxima vez
    que abras Tyrannus, SIN abrir (ni perder) nada guardado en
    `start_dir`: funciona igual aunque no hubiera ninguna pestaña abierta
    al cerrar. Un `start_dir` explícito (pasado por línea de comandos, o
    elegido con "Abrir carpeta...") siempre tiene prioridad sobre esto —
    ver MainWindow.__init__."""
    raw = _settings().value(_SESSION_KEY, None)
    if not raw:
        return None
    try:
        state = json.loads(raw)
    except Exception:
        return None
    if not isinstance(state, dict):
        return None
    start_dir = state.get("start_dir")
    if isinstance(start_dir, str) and os.path.isdir(start_dir):
        return start_dir
    return None


def clear_session():
    _settings().remove(_SESSION_KEY)
