"""Lectura/escritura de los manifiestos de dependencias de un proyecto
(requirements.txt para Python/pip, package.json para Node/npm) — sin
ningún import de Qt, para poder probarlo de forma aislada y rápida."""
import json
import os
import re

_REQ_LINE_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(.*)$")


def detect_manifests(project_root):
    """Lista de dicts {"kind": "pip"/"npm", "path": ruta_absoluta} — uno
    por cada manifiesto de dependencias que exista en la raíz del
    proyecto (puede haber los dos a la vez, en un proyecto mixto)."""
    manifests = []
    req_path = os.path.join(project_root, "requirements.txt")
    if os.path.isfile(req_path):
        manifests.append({"kind": "pip", "path": req_path})
    pkg_path = os.path.join(project_root, "package.json")
    if os.path.isfile(pkg_path):
        manifests.append({"kind": "npm", "path": pkg_path})
    return manifests


# ---------------------------------------------------------------- pip --- #
def parse_requirements(path):
    """Lista de dicts {"line_index", "name", "spec"} — una por cada línea
    de requirements.txt que sea una dependencia real (se ignoran
    comentarios y líneas vacías, como los que ya trae este proyecto)."""
    entries = []
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _REQ_LINE_RE.match(stripped)
        if not match:
            continue
        entries.append({"line_index": i, "name": match.group(1), "spec": stripped})
    return entries


def add_requirement(path, spec):
    """Agrega `spec` (p. ej. 'requests>=2.0') justo después de la última
    dependencia real que ya hubiera — así no se mete en medio de los
    comentarios explicativos que pueda tener el archivo."""
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    entries = parse_requirements(path)
    insert_at = (entries[-1]["line_index"] + 1) if entries else len(lines)
    if insert_at > 0 and lines and not lines[insert_at - 1].endswith("\n"):
        lines[insert_at - 1] += "\n"
    lines.insert(insert_at, spec.strip() + "\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(lines)


def remove_requirement(path, line_index):
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    if 0 <= line_index < len(lines):
        del lines[line_index]
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(lines)


# ---------------------------------------------------------------- npm --- #
def parse_package_json(path):
    """Lista de dicts {"section", "name", "spec"} — junta 'dependencies'
    y 'devDependencies'."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    entries = []
    for section in ("dependencies", "devDependencies"):
        for name, version in (data.get(section) or {}).items():
            entries.append({"section": section, "name": name, "spec": f"{name}@{version}"})
    return entries


def add_package_json_dependency(path, name, version="latest", dev=False):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    section = "devDependencies" if dev else "dependencies"
    data.setdefault(section, {})[name] = version
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def remove_package_json_dependency(path, name, section="dependencies"):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if section in data and name in data[section]:
        del data[section][name]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
