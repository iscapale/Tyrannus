"""
Utilidades de integración con Git para Tyrannus.

Todo corre el binario `git` real del sistema por subprocess — sin
paquetes externos como GitPython — así funciona con cualquier Git que ya
tengas instalado y no agrega una dependencia más al proyecto. Cada
función hace una sola cosa y devuelve datos simples (dicts/listas) para
que el panel de Git (git_panel.py) y el editor (gutter de diff en
editor_widget.py) los puedan usar sin saber nada de cómo se llama a git
por debajo.
"""
import os
import subprocess


class GitError(Exception):
    """Un comando de git falló (o no hay git instalado) — el mensaje ya
    viene listo para mostrárselo al usuario tal cual."""
    pass


def _run_git(repo_root, args, timeout=15):
    try:
        proc = subprocess.run(
            ["git"] + args,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise GitError(
            "No se encontró el comando 'git' instalado en el sistema. "
            "Instalalo (por ejemplo: sudo apt install git) para usar esta función."
        )
    except subprocess.TimeoutExpired:
        raise GitError(f"'git {' '.join(args)}' tardó demasiado y se canceló.")
    return proc.stdout, proc.stderr, proc.returncode


def find_repo_root(start_path):
    """Busca hacia arriba desde start_path la carpeta con un '.git' —
    devuelve esa carpeta, o None si no hay repositorio Git ahí ni en
    ningún padre."""
    if not start_path:
        return None
    path = os.path.abspath(start_path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    while True:
        if os.path.isdir(os.path.join(path, ".git")):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def is_git_repo(path):
    return find_repo_root(path) is not None


def init_repo(path):
    out, err, code = _run_git(path, ["init"])
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudo inicializar el repositorio.")


def current_branch(repo_root):
    out, err, code = _run_git(repo_root, ["branch", "--show-current"])
    if code != 0:
        return None
    name = out.strip()
    return name or None  # vacío => HEAD separado (detached)


def list_branches(repo_root):
    """Devuelve (lista_de_ramas_locales, rama_actual_o_None)."""
    out, err, code = _run_git(repo_root, ["branch", "--list"])
    branches = []
    current = None
    if code == 0:
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("*"):
                name = line[1:].strip()
                if "HEAD detached" in name:
                    continue
                current = name
                branches.append(name)
            else:
                branches.append(line)
    return branches, current


def checkout_branch(repo_root, branch_name):
    out, err, code = _run_git(repo_root, ["checkout", branch_name])
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudo cambiar de rama.")


def create_branch(repo_root, branch_name):
    out, err, code = _run_git(repo_root, ["checkout", "-b", branch_name])
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudo crear la rama.")


STATUS_CODE_LABELS = {
    "M": "Modificado",
    "A": "Agregado",
    "D": "Borrado",
    "R": "Renombrado",
    "C": "Copiado",
    "U": "Conflicto",
    "?": "Sin seguimiento",
    "!": "Ignorado",
}


def status(repo_root):
    """Lista de dicts {"path", "staged_code", "unstaged_code"} a partir
    de 'git status --porcelain=v1' (formato estable entre versiones)."""
    out, err, code = _run_git(repo_root, ["status", "--porcelain=v1", "-uall"])
    if code != 0:
        raise GitError(err.strip() or "No se pudo leer el estado de git.")
    entries = []
    for line in out.splitlines():
        if not line or len(line) < 3:
            continue
        staged_code = line[0]
        unstaged_code = line[1]
        rest = line[3:]
        if " -> " in rest:  # renombrado: "viejo -> nuevo"
            rest = rest.split(" -> ", 1)[1]
        entries.append({
            "path": rest,
            "staged_code": staged_code if staged_code != " " else "",
            "unstaged_code": unstaged_code if unstaged_code != " " else "",
        })
    return entries


def diff_file(repo_root, relpath, staged=False):
    """Diff unificado de un archivo, contra el índice (staged=True) o
    contra HEAD/árbol de trabajo (staged=False)."""
    args = ["diff", "--no-color"]
    if staged:
        args.append("--cached")
    args += ["--", relpath]
    out, _err, _code = _run_git(repo_root, args)
    return out


def diff_hunks_for_gutter(repo_root, relpath):
    """Parsea 'git diff -U0' del archivo y devuelve
    {num_de_línea_actual: 'added'|'modified'|'removed_before'} — para
    pintar la franja de diff en el margen del editor (ver
    editor_widget.py), al estilo de VS Code."""
    out, _err, code = _run_git(repo_root, ["diff", "--no-color", "-U0", "--", relpath])
    if code != 0 or not out:
        return {}
    markers = {}
    for line in out.splitlines():
        if not line.startswith("@@"):
            continue
        try:
            body = line.split("@@")[1].strip()
            old_part, new_part = body.split(" ")[0], body.split(" ")[1]
            old_count = int(old_part.split(",")[1]) if "," in old_part else 1
            new_bits = new_part[1:].split(",")
            new_start = int(new_bits[0])
            new_count = int(new_bits[1]) if len(new_bits) > 1 else 1
        except (IndexError, ValueError):
            continue
        if new_count == 0:
            markers[max(new_start, 1)] = "removed_before"
        elif old_count == 0:
            for ln in range(new_start, new_start + new_count):
                markers[ln] = "added"
        else:
            for ln in range(new_start, new_start + new_count):
                markers[ln] = "modified"
    return markers


def stage_files(repo_root, relpaths):
    out, err, code = _run_git(repo_root, ["add", "--"] + list(relpaths))
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudo agregar al índice (stage).")


def unstage_files(repo_root, relpaths):
    out, err, code = _run_git(repo_root, ["restore", "--staged", "--"] + list(relpaths))
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudo sacar del índice (unstage).")


def discard_changes(repo_root, relpaths):
    """Descarta cambios sin preparar de un archivo (vuelve a como está en
    HEAD) — operación destructiva, el panel confirma antes de llamarla."""
    out, err, code = _run_git(repo_root, ["checkout", "--"] + list(relpaths))
    if code != 0:
        raise GitError(err.strip() or out.strip() or "No se pudieron descartar los cambios.")


def commit(repo_root, message):
    if not message or not message.strip():
        raise GitError("El mensaje de commit no puede estar vacío.")
    out, err, code = _run_git(repo_root, ["commit", "-m", message])
    if code != 0:
        raise GitError(err.strip() or out.strip() or "El commit falló.")
    return out.strip()


def push(repo_root):
    out, err, code = _run_git(repo_root, ["push"], timeout=60)
    if code != 0:
        raise GitError(err.strip() or out.strip() or "El push falló.")
    return (out + err).strip()


def pull(repo_root):
    out, err, code = _run_git(repo_root, ["pull"], timeout=60)
    if code != 0:
        raise GitError(err.strip() or out.strip() or "El pull falló.")
    return (out + err).strip()


def last_commits(repo_root, count=20):
    """Historial corto para el panel: lista de dicts {hash, autor, fecha,
    mensaje}."""
    sep = "\x1f"
    out, _err, code = _run_git(
        repo_root,
        ["log", f"-{count}", f"--pretty=format:%h{sep}%an{sep}%ar{sep}%s"],
    )
    if code != 0:
        return []
    commits = []
    for line in out.splitlines():
        parts = line.split(sep)
        if len(parts) == 4:
            commits.append({
                "hash": parts[0], "author": parts[1],
                "when": parts[2], "message": parts[3],
            })
    return commits
