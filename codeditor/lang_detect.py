"""Detección de lenguaje por CONTENIDO (no por extensión), para los
"borradores vivos": una pestaña nueva sin nombre (Ctrl+N) donde, mientras
escribes, el editor adivina si estás escribiendo Python, JavaScript, HTML,
CSS, Bash, Rust, JSON o Markdown, y activa el resaltado/autocompletado/
linter correspondientes — sin que tengas que guardar el archivo primero
con una extensión para que el editor "sepa" qué es.

Se probó usar `pygments.lexers.guess_lexer()` para esto, pero en textos
cortos y a medio escribir (justo el caso de un borrador recién empezado)
da resultados poco confiables (confunde funciones Python/JS con lenguajes
exóticos). Por eso esto usa un conjunto simple de reglas/patrones propios
por lenguaje, con un puntaje por coincidencias — el mismo enfoque "reglas
offline" que ya usa nl2bash.py cuando no hay IA configurada."""
import json
import re

# (patrón, peso): entre más específico/inequívoco el patrón, mayor el peso.
_PATTERNS = {
    ".py": [
        (r"^\s*def\s+\w+\s*\([^)]*\)\s*:", 3),
        (r"^\s*class\s+\w+", 3),
        (r"^\s*from\s+\S+\s+import\s+", 3),
        (r"^\s*import\s+\w+", 3),
        (r"^\s*(elif|else)\s*:", 2),
        (r"^\s*if\s+.+:\s*$", 2),
        (r"\bself\.\w+", 2),
        (r"^\s*return\b", 1),
        (r"\bprint\(", 1),
        (r":\s*$", 1),
    ],
    ".js": [
        (r"\bfunction\s*\w*\s*\(", 3),
        (r"\bconsole\.log\(", 3),
        (r"=>\s*\{", 2),
        (r"\b(const|let|var)\s+\w+\s*=", 2),
        (r"\bdocument\.\w+", 2),
        (r"\brequire\(", 2),
        (r";\s*$", 1),
    ],
    ".html": [
        (r"<!DOCTYPE\s+html>", 4),
        (r"<html[\s>]", 3),
        (r"</\w+>", 2),
        (r"<(div|span|body|head|p|a|ul|li)\b", 2),
    ],
    ".css": [
        (r"[.#]?[\w-]+\s*\{[^}]*:[^}]*\}", 3),
        (r"^\s*[\w-]+\s*:\s*[^;{}]+;\s*$", 2),
        (r"@media\b", 3),
    ],
    ".sh": [
        (r"^#!\s*/bin/(ba|z)?sh", 4),
        (r"^\s*echo\s+", 2),
        (r"^\s*export\s+\w+=", 2),
        (r"^\s*if\s+\[", 2),
        (r"^\s*fi\s*$", 2),
        # Función al estilo bash ("nombre() {", sin la palabra "function"):
        # a diferencia de JS, esto NO es válido como sentencia suelta de
        # nivel superior en ningún otro lenguaje soportado acá, así que es
        # una señal bastante inequívoca de que es bash.
        (r"^\s*\w[\w_-]*\s*\(\)\s*\{", 3),
        (r"^\s*function\s+\w+", 3),
        # Bucles (for/while/until ... do ... done) y case/esac — antes
        # faltaban del todo, así que un script sin shebang que solo usara
        # esto (muy común) no se detectaba como bash.
        (r"^\s*(for|while|until)\b.*;?\s*\bdo\b", 2),
        (r"^\s*done\s*$", 2),
        (r"^\s*case\s+.+\s+in\s*$", 3),
        (r"^\s*esac\s*$", 3),
        (r";;\s*$", 1),
        (r"\$\{?\w+\}?", 1),
    ],
    ".rs": [
        (r"\bfn\s+\w+\s*\(", 3),
        (r"\blet\s+mut\s+\w+", 3),
        (r"println!\(", 3),
        (r"\buse\s+std::", 2),
        (r"->\s*\w+\s*\{", 2),
    ],
    ".md": [
        (r"^#{1,6}\s+\S+", 2),
        (r"^\s*[-*]\s+\S+", 1),
        (r"\[[^\]]+\]\([^)]+\)", 2),
        (r"^```", 2),
    ],
}

# Mínimo de texto (sin contar espacios) antes de intentar adivinar nada —
# un par de caracteres sueltos no deberían disparar un cambio de lenguaje.
MIN_CHARS_FOR_DETECTION = 8

# Puntaje mínimo para aceptar una detección (evita falsos positivos con
# una sola coincidencia débil y ambigua).
_MIN_SCORE = 3


def _score(text, patterns):
    score = 0
    for pattern, weight in patterns:
        if re.search(pattern, text, re.MULTILINE):
            score += weight
    return score


def detect_extension(text):
    """Devuelve una extensión (ej. '.py') si el texto parece claramente ese
    lenguaje, o None si no hay suficiente texto todavía o si parece texto
    libre / notas (ninguna regla puntúa lo suficiente)."""
    if len(text.strip()) < MIN_CHARS_FOR_DETECTION:
        return None

    stripped = text.strip()
    if stripped and stripped[0] in "{[":
        try:
            json.loads(stripped)
            return ".json"
        except Exception:
            pass

    best_ext, best_score = None, 0
    for ext, patterns in _PATTERNS.items():
        score = _score(text, patterns)
        if score > best_score:
            best_ext, best_score = ext, score

    if best_score >= _MIN_SCORE:
        return best_ext
    return None
