"""Modo colaborativo SIMPLE, sin servidor: avisa si otra persona tiene
abierto el mismo archivo (usando la propia carpeta del proyecto como
medio compartido — funciona igual si esa carpeta está en una red
compartida, o si el proyecto es un repo de Git que varios clonan), y
avisa si el archivo cambió en disco desde que se abrió acá (lo cambió
otra persona, u otro programa). NO hay edición simultánea en tiempo
real — es solo un aviso, como un "este documento lo está editando
también fulano" de Google Docs pero offline y sin servidor central.

Mecanismo: cada editor que tiene un archivo abierto escribe, cada pocos
segundos, un pequeño archivo de "presencia" (JSON) en una carpeta oculta
.tyrannus_presence/ dentro del propio proyecto, con quién es (usuario +
máquina + PID) y cuándo fue la última señal. Cualquier otra instancia de
Tyrannus que mire esa misma carpeta (por estar en la misma red, o tras un
`git pull`) puede ver esas señales y avisar. Una señal vieja (nadie la
refrescó en un rato) se considera que esa persona ya cerró el archivo."""
import getpass
import hashlib
import json
import os
import socket
import time

_PRESENCE_DIRNAME = ".tyrannus_presence"
STALE_AFTER_SECONDS = 30       # sin heartbeat en este tiempo: se considera cerrado
CLEANUP_AFTER_SECONDS = 600    # más viejo que esto: se borra el archivo de presencia


def presence_dir(project_root):
    return os.path.join(project_root, _PRESENCE_DIRNAME)


def _presence_file_path(project_root, file_rel_path, host, pid):
    # El nombre no necesita ser legible, solo estable y sin colisiones —
    # se deriva de la ruta relativa + host + pid (cada proceso/máquina
    # que tiene abierto el mismo archivo escribe SU PROPIO archivito).
    digest = hashlib.sha1(f"{file_rel_path}|{host}|{pid}".encode("utf-8")).hexdigest()[:16]
    return os.path.join(presence_dir(project_root), f"{digest}.json")


def current_identity():
    """(usuario_del_sistema, nombre_de_máquina, pid_del_proceso) — no
    requiere ninguna configuración previa del usuario."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "?"
    return user, socket.gethostname(), os.getpid()


def _ensure_presence_dir_ignored(project_root):
    """Agrega '.tyrannus_presence/' al .gitignore de la raíz del proyecto
    (creándolo si no existe, sin tocar nada más si ya existe) para que
    estas señales efímeras nunca aparezcan como 'cambios sin confirmar'
    en el panel de Git de nadie que comparta el proyecto por un repo —
    un .gitignore propio DENTRO de la carpeta no alcanza, porque git ya
    muestra la carpeta entera como "sin seguimiento" sin ni mirar adentro."""
    gitignore_path = os.path.join(project_root, ".gitignore")
    entry = _PRESENCE_DIRNAME + "/"
    try:
        existing = ""
        if os.path.exists(gitignore_path):
            with open(gitignore_path, "r", encoding="utf-8") as fh:
                existing = fh.read()
        if entry in existing.splitlines():
            return
        with open(gitignore_path, "a", encoding="utf-8") as fh:
            if existing and not existing.endswith("\n"):
                fh.write("\n")
            fh.write(entry + "\n")
    except OSError:
        pass


def write_presence(project_root, file_rel_path, user, host, pid):
    """Escribe/actualiza la señal de 'estoy editando este archivo ahora'."""
    directory = presence_dir(project_root)
    try:
        os.makedirs(directory, exist_ok=True)
        _ensure_presence_dir_ignored(project_root)
        path = _presence_file_path(project_root, file_rel_path, host, pid)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(
                {"file": file_rel_path, "user": user, "host": host, "pid": pid,
                 "timestamp": time.time()},
                fh,
            )
    except OSError:
        pass  # la carpeta compartida puede no ser escribible (p. ej. solo lectura) — no es fatal


def remove_presence(project_root, file_rel_path, host, pid):
    try:
        path = _presence_file_path(project_root, file_rel_path, host, pid)
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def list_other_editors(project_root, file_rel_path, own_host, own_pid, now=None):
    """Lista de dicts {"user","host","pid","timestamp"} de OTRAS personas
    (distinto host+pid) que tienen este mismo archivo abierto ahora
    mismo (con heartbeat reciente, no viejo/abandonado)."""
    now = now if now is not None else time.time()
    directory = presence_dir(project_root)
    if not os.path.isdir(directory):
        return []
    others = []
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(directory, name), "r", encoding="utf-8") as fh:
                record = json.load(fh)
        except (OSError, ValueError):
            continue
        if record.get("file") != file_rel_path:
            continue
        if record.get("host") == own_host and record.get("pid") == own_pid:
            continue  # es nuestra propia señal
        if now - record.get("timestamp", 0) > STALE_AFTER_SECONDS:
            continue  # señal vieja: esa persona ya cerró el archivo (o se colgó)
        others.append(record)
    return others


def cleanup_stale_presence(project_root, now=None):
    """Borra archivos de presencia muy viejos (sesiones que se cerraron
    sin avisar, p. ej. por un cierre inesperado) para que la carpeta
    .tyrannus_presence/ no vaya acumulando basura indefinidamente."""
    now = now if now is not None else time.time()
    directory = presence_dir(project_root)
    if not os.path.isdir(directory):
        return
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        full_path = os.path.join(directory, name)
        try:
            with open(full_path, "r", encoding="utf-8") as fh:
                record = json.load(fh)
            if now - record.get("timestamp", 0) > CLEANUP_AFTER_SECONDS:
                os.remove(full_path)
        except (OSError, ValueError):
            continue


def relative_path(project_root, file_path):
    """Ruta relativa a la raíz del proyecto, con separadores '/' siempre
    (para que la señal de presencia sea la misma sin importar si alguien
    la generó en Windows o en Linux) — o None si el archivo está fuera
    del proyecto (en ese caso no tiene sentido avisar: nadie más en el
    equipo va a ver esa carpeta)."""
    try:
        rel = os.path.relpath(file_path, project_root)
    except ValueError:
        return None  # p. ej. distintas unidades en Windows
    if rel.startswith(".."):
        return None
    return rel.replace(os.sep, "/")
