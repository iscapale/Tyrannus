"""Auto-formateador de código, para varios lenguajes:
- Python: Black (en memoria, sin depender de ningún binario externo).
- JSON: el módulo `json` de la librería estándar (sin dependencias).
- JavaScript/TypeScript/JSX/TSX/HTML/CSS/Markdown/YAML: Prettier (binario
  externo `prettier`, vía stdin/stdout).
- C/C++: clang-format (binario externo).
- Go: gofmt (binario externo).
- Rust: rustfmt (binario externo).

Para los que dependen de un binario externo: si no está instalado, se
devuelve un mensaje explicando qué instalar (no se lanza una excepción
críptica de "comando no encontrado")."""
import json
import os
import shutil
import subprocess

# Black es pesado de importar y antes se cargaba SIEMPRE al abrir
# Tyrannus (vía main_window -> ... -> este módulo), aunque el usuario
# nunca formateara nada ni abriera un archivo Python — eso sumaba tiempo
# muerto a cada arranque. Ahora se importa perezosamente, recién la
# primera vez que de verdad se pide formatear código Python.
_black_module = None
_black_import_failed = False


def _get_black():
    global _black_module, _black_import_failed
    if _black_module is not None or _black_import_failed:
        return _black_module
    try:
        import black
        _black_module = black
    except Exception:
        _black_import_failed = True
    return _black_module


# Para cada extensión: (nombre del binario externo, argumentos, nombre
# legible para el mensaje de "instala X"). `{filename}` se reemplaza por un
# nombre de archivo ficticio con la extensión correcta (algunos formateadores
# detectan el lenguaje por la extensión, no por el contenido).
_PRETTIER_PARSERS = {
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".ts": "ts", ".tsx": "ts",
    ".html": "html", ".htm": "html",
    ".css": "css",
    ".md": "md",
    ".yaml": "yaml", ".yml": "yaml",
}

_CLANG_FORMAT_EXTS = {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh"}


def _run_stdin_formatter(binary, args, code, install_hint):
    """Corre `binary args...` pasándole `code` por stdin y devolviendo su
    stdout como código formateado. `install_hint` es lo que se sugiere
    instalar si el binario no está en el PATH."""
    if shutil.which(binary) is None:
        return None, f"Instala '{binary}' ({install_hint}) para formatear este tipo de archivo."
    try:
        proc = subprocess.run(
            [binary, *args], input=code, capture_output=True, text=True, timeout=15,
        )
    except Exception as exc:
        return None, f"No se pudo ejecutar '{binary}': {exc}"
    if proc.returncode != 0:
        error = (proc.stderr or proc.stdout or "error desconocido").strip()
        return None, f"{binary} no pudo formatear el archivo: {error[:300]}"
    return proc.stdout, None


def format_code(code: str, filename: str):
    """Devuelve (codigo_formateado, None) si pudo formatear, o
    (None, mensaje_de_error_o_informativo) si no."""
    ext = os.path.splitext(filename or "")[1].lower()

    if ext in (".py", ".pyw"):
        black = _get_black()
        if black is None:
            return None, "Instala 'black' (pip install black) para formatear archivos Python."
        try:
            formatted = black.format_str(code, mode=black.Mode())
            return formatted, None
        except Exception as exc:
            return None, f"Black no pudo formatear el archivo: {exc}"

    if ext == ".json":
        try:
            parsed = json.loads(code)
        except Exception as exc:
            return None, f"El JSON no es válido: {exc}"
        return json.dumps(parsed, indent=2, ensure_ascii=False) + "\n", None

    if ext in _PRETTIER_PARSERS:
        fake_name = "archivo" + ext
        return _run_stdin_formatter(
            "prettier", [f"--stdin-filepath={fake_name}"], code,
            "https://prettier.io/docs/en/install.html",
        )

    if ext in _CLANG_FORMAT_EXTS:
        fake_name = "archivo" + ext
        return _run_stdin_formatter(
            "clang-format", [f"-assume-filename={fake_name}"], code,
            "apt install clang-format",
        )

    if ext == ".go":
        return _run_stdin_formatter("gofmt", [], code, "ya viene con Go: https://go.dev")

    if ext == ".rs":
        return _run_stdin_formatter("rustfmt", ["--emit", "stdout"], code, "rustup component add rustfmt")

    return None, f"El formateador automático aún no soporta archivos '{ext or 'sin extensión'}'."
