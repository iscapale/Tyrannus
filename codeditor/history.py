"""
Historial de versiones por archivo: antes de sobrescribir un archivo (al
guardar manualmente o por autoguardado), se guarda una copia del contenido
anterior en una carpeta oculta junto al archivo, para poder recuperarla
después con "Historial de versiones...".
"""
import hashlib
import os
import time

HISTORY_DIRNAME = ".codeditor_history"
MAX_SNAPSHOTS_PER_FILE = 50


def _snapshot_dir(file_path):
    file_path = os.path.abspath(file_path)
    directory = os.path.dirname(file_path)
    name = os.path.basename(file_path)
    key = hashlib.md5(file_path.encode("utf-8")).hexdigest()[:8]
    return os.path.join(directory, HISTORY_DIRNAME, f"{name}__{key}")


def save_snapshot(file_path, content):
    """Guarda `content` (el contenido ANTES de sobrescribir) como un nuevo
    snapshot para `file_path`, y poda los más viejos si hay demasiados.
    El nombre usa nanosegundos para que dos snapshots seguidos (p. ej. un
    guardado manual justo antes de un autoguardado) nunca choquen."""
    folder = _snapshot_dir(file_path)
    os.makedirs(folder, exist_ok=True)
    snapshot_path = os.path.join(folder, f"{time.time_ns()}.txt")
    try:
        with open(snapshot_path, "w", encoding="utf-8") as fh:
            fh.write(content)
    except Exception:
        return None
    _prune(folder)
    return snapshot_path


def _snapshot_files_sorted(folder):
    """Nombres de archivo .txt (sin extensión) ordenados por su valor
    numérico de nanosegundos, del más reciente al más antiguo."""
    try:
        stems = [f[:-4] for f in os.listdir(folder) if f.endswith(".txt")]
    except FileNotFoundError:
        return []
    stems = [s for s in stems if s.isdigit()]
    stems.sort(key=int, reverse=True)
    return stems


def _prune(folder):
    stems = _snapshot_files_sorted(folder)
    for old in stems[MAX_SNAPSHOTS_PER_FILE:]:
        try:
            os.remove(os.path.join(folder, f"{old}.txt"))
        except OSError:
            pass


def list_snapshots(file_path):
    """Devuelve [(etiqueta_legible, ruta_completa, tamaño_en_bytes), ...],
    del más reciente al más antiguo."""
    folder = _snapshot_dir(file_path)
    results = []
    for stem in _snapshot_files_sorted(folder):
        full_path = os.path.join(folder, f"{stem}.txt")
        try:
            size = os.path.getsize(full_path)
        except OSError:
            continue
        label = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(int(stem) / 1e9))
        results.append((label, full_path, size))
    return results


def read_snapshot(snapshot_path):
    with open(snapshot_path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()
