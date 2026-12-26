"""
Construye el comando de shell para "Ejecutar archivo actual" (F5), según la
extensión del archivo: para lenguajes interpretados es solo
`interprete "archivo"`; para lenguajes compilados (C, C++, Rust, Java) es
"compila y luego ejecuta" en un solo comando, igual que harías a mano en una
terminal. Si el compilador/intérprete no está instalado, el error de bash
("comando no encontrado") se ve igual en la terminal integrada — no hace
falta detectarlo aquí por adelantado.
"""
import os
import shlex

# Nombre amigable del lenguaje para mensajes (p. ej. "No sé ejecutar '.xyz'").
RUN_LANGUAGE_NAMES = {
    ".py": "Python", ".pyw": "Python",
    ".sh": "Bash", ".bash": "Bash",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".rb": "Ruby",
    ".php": "PHP",
    ".pl": "Perl",
    ".lua": "Lua",
    ".r": "R",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++",
    ".java": "Java",
}


def _tmp_binary_path(file_path, suffix):
    """Ruta en /tmp para el binario compilado, derivada del nombre del
    archivo fuente (no se deja el binario junto al código fuente, para no
    ensuciar la carpeta del proyecto)."""
    stem = os.path.splitext(os.path.basename(file_path))[0]
    safe_stem = "".join(c if (c.isalnum() or c == "_") else "_" for c in stem)
    safe_stem = safe_stem or "programa"
    return f"/tmp/tyrannus_run_{safe_stem}{suffix}"


def build_run_command(ext: str, file_path: str):
    """Devuelve el comando de shell a ejecutar para este archivo, o None si
    la extensión no está soportada."""
    ext = (ext or "").lower()
    quoted_file = shlex.quote(file_path)

    if ext in (".py", ".pyw"):
        return f"python3 {quoted_file}"
    if ext in (".sh", ".bash"):
        return f"bash {quoted_file}"
    if ext in (".js", ".mjs", ".cjs"):
        return f"node {quoted_file}"
    if ext == ".ts":
        # "tsc + node" en vez de ts-node: más confiable entre distintas
        # versiones de Node/TypeScript (ts-node a veces falla en silencio
        # según la combinación de versiones instaladas, y no todas traen
        # soporte para --outFile). Compila a una carpeta temporal propia
        # de este archivo y ejecuta el .js resultante con el mismo nombre.
        out_dir = _tmp_binary_path(file_path, "_tsout")
        stem = os.path.splitext(os.path.basename(file_path))[0]
        out_js = shlex.quote(os.path.join(out_dir, f"{stem}.js"))
        return (
            f"tsc {quoted_file} --outDir {shlex.quote(out_dir)} "
            f"--module commonjs --target es2020 2>&1 && node {out_js}"
        )
    if ext == ".rb":
        return f"ruby {quoted_file}"
    if ext == ".php":
        return f"php {quoted_file}"
    if ext == ".pl":
        return f"perl {quoted_file}"
    if ext == ".lua":
        return f"lua {quoted_file}"
    if ext == ".r":
        return f"Rscript {quoted_file}"
    if ext == ".go":
        return f"go run {quoted_file}"

    if ext == ".rs":
        out = shlex.quote(_tmp_binary_path(file_path, "_rs"))
        return f"rustc {quoted_file} -o {out} && {out}"
    if ext == ".c":
        out = shlex.quote(_tmp_binary_path(file_path, "_c"))
        return f"gcc {quoted_file} -o {out} && {out}"
    if ext in (".cpp", ".cc", ".cxx"):
        out = shlex.quote(_tmp_binary_path(file_path, "_cpp"))
        return f"g++ {quoted_file} -o {out} && {out}"
    if ext == ".java":
        # Java exige que el nombre de la clase pública coincida con el
        # nombre del archivo — es la convención estándar que asumimos aquí.
        class_name = os.path.splitext(os.path.basename(file_path))[0]
        return f"javac -d /tmp {quoted_file} && java -cp /tmp {shlex.quote(class_name)}"

    return None
