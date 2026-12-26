"""Búsqueda semántica dentro del proyecto: en vez de buscar texto exacto
(como "Buscar en el proyecto"), el usuario describe lo que busca en
lenguaje natural — "la función que valida el correo", "donde se ordena
la lista de usuarios" — y esto encuentra las funciones, métodos y clases
más relacionadas, aunque el nombre no coincida literalmente.

Funciona en dos niveles, de forma totalmente automática:

1. Indexado + puntaje léxico offline (siempre disponible, sin internet):
   se recorre el proyecto con `ast`, se extrae cada función/método/clase
   con su docstring y una porción de su cuerpo, y se puntúa contra la
   consulta usando superposición de palabras (con un pequeño diccionario
   de sinónimos en español/inglés para té rminos comunes de programación,
   como "correo"/"email" o "borrar"/"eliminar"/"delete").

2. Re-ranking con IA (solo si hay una clave gratuita configurada, vía el
   mismo `free_llm.py` que ya usa el traductor de bash y los comentarios
   de documentación): se le pasan al modelo los mejores candidatos léxicos
   y se le pide que los reordene por relevancia semántica real, entendiendo
   sinónimos y paráfrasis que el puntaje por palabras no captura.

Si no hay IA configurada, o si la llamada falla, el resultado del nivel 1
se usa tal cual — la función nunca depende de tener internet."""
import ast
import json
import os
import re

from . import free_llm

_IGNORED_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", ".idea", ".codeditor_history"}
_MAX_FILE_SIZE = 1_000_000
_MAX_SYMBOLS = 3000
_MAX_LLM_CANDIDATES = 40
_MAX_RESULTS = 15

_STOPWORDS = {
    # Español
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "que",
    "y", "o", "a", "en", "con", "para", "por", "se", "su", "sus", "donde",
    "cual", "cuales", "es", "al", "lo", "como", "busca", "buscar", "encuentra",
    "encontrar", "muestra", "mostrar", "quiero", "necesito", "funcion",
    "función", "metodo", "método", "clase",
    # Inglés
    "the", "a", "an", "of", "to", "in", "on", "for", "with", "that", "is",
    "find", "where", "which", "show", "me", "function", "method", "class",
}

# Sinónimos/relacionados comunes en código, para que la búsqueda no dependa
# de usar exactamente la misma palabra que el autor del código.
_SYNONYMS = {
    "correo": {"email", "mail", "mensaje"}, "email": {"correo", "mail"},
    "validar": {"validate", "check", "verificar", "verify"}, "validate": {"validar", "check"},
    "verificar": {"validar", "check", "verify"},
    "borrar": {"eliminar", "delete", "remove", "quitar"}, "eliminar": {"borrar", "delete", "remove"},
    "delete": {"borrar", "eliminar", "remove"},
    "guardar": {"save", "escribir", "write", "almacenar"}, "save": {"guardar", "write"},
    "leer": {"read", "cargar", "load"}, "read": {"leer", "load"},
    "cargar": {"load", "leer", "read"},
    "ordenar": {"sort", "order", "orden"}, "sort": {"ordenar", "order"},
    "archivo": {"file", "fichero"}, "file": {"archivo", "fichero"},
    "usuario": {"user", "usuaria"}, "user": {"usuario"},
    "contraseña": {"password", "clave", "pass"}, "password": {"contraseña", "clave"},
    "conectar": {"connect", "conexion", "connection"}, "connect": {"conectar"},
    "enviar": {"send", "mandar"}, "send": {"enviar"},
    "numero": {"number", "num"}, "number": {"numero", "num"},
    "calcular": {"calculate", "compute", "calcula"}, "calculate": {"calcular", "compute"},
    "convertir": {"convert", "transformar"}, "convert": {"convertir"},
    "imprimir": {"print", "mostrar"}, "print": {"imprimir", "mostrar"},
    "descargar": {"download"}, "download": {"descargar"},
    "subir": {"upload", "cargar"}, "upload": {"subir"},
    "fecha": {"date", "datetime", "tiempo"}, "date": {"fecha", "datetime"},
    "buscar": {"search", "find", "encontrar"}, "search": {"buscar", "find"},
    "crear": {"create", "new", "nuevo"}, "create": {"crear", "new"},
    "actualizar": {"update", "modificar"}, "update": {"actualizar", "modificar"},
    "codificar": {"encode", "encriptar", "encrypt"}, "encode": {"codificar"},
}

_WORD_RE = re.compile(r"[a-záéíóúñ0-9]+", re.IGNORECASE)
_CAMEL_RE = re.compile(r"(?<!^)(?=[A-Z])")


def _tokenize(text):
    if not text:
        return set()
    return {w.lower() for w in _WORD_RE.findall(text) if w.lower() not in _STOPWORDS and len(w) > 1}


def _name_tokens(name):
    """Separa snake_case y camelCase en palabras sueltas, p. ej.
    'validar_correo_usuario' o 'validateUserEmail' -> {'validar', 'correo',
    'usuario'} / {'validate', 'user', 'email'}."""
    spaced = _CAMEL_RE.sub(" ", name).replace("_", " ")
    return _tokenize(spaced)


def _expand(tokens):
    expanded = set(tokens)
    for t in tokens:
        expanded |= _SYNONYMS.get(t, set())
    return expanded


def _stem(word):
    """Recorte muy simple (no es un stemmer lingüístico real) para que
    plurales y conjugaciones cercanas ("precio"/"precios", "suma"/"suman",
    "valida"/"validar") se reconozcan como la misma palabra, sin depender
    de una librería externa de NLP."""
    return word[:4] if len(word) >= 5 else word


def _stems(tokens):
    return {_stem(t) for t in tokens}


def _signature_of(node):
    try:
        args = node.args
        parts = [a.arg for a in args.args]
        if args.vararg:
            parts.append("*" + args.vararg.arg)
        if args.kwarg:
            parts.append("**" + args.kwarg.arg)
        return f"{node.name}({', '.join(parts)})"
    except Exception:
        return node.name


def _collect_symbols(source, rel_path, abs_path):
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return []

    symbols = []

    def walk(node, class_name):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                docstring = ast.get_docstring(child) or ""
                snippet = ast.get_source_segment(source, child) or ""
                kind = "método" if class_name else "función"
                symbols.append({
                    "name": child.name,
                    "kind": kind,
                    "class_name": class_name,
                    "file": abs_path,
                    "rel_path": rel_path,
                    "line": child.lineno,
                    "signature": _signature_of(child),
                    "docstring": docstring,
                    "snippet": snippet[:800],
                })
                walk(child, class_name)
            elif isinstance(child, ast.ClassDef):
                docstring = ast.get_docstring(child) or ""
                snippet = ast.get_source_segment(source, child) or ""
                symbols.append({
                    "name": child.name,
                    "kind": "clase",
                    "class_name": None,
                    "file": abs_path,
                    "rel_path": rel_path,
                    "line": child.lineno,
                    "signature": f"class {child.name}",
                    "docstring": docstring,
                    "snippet": snippet[:400],
                })
                walk(child, child.name)

    walk(tree, None)
    return symbols


def index_project(root_dir):
    """Recorre root_dir y devuelve la lista de símbolos (funciones,
    métodos y clases) de todos los archivos .py encontrados."""
    symbols = []
    if not root_dir or not os.path.isdir(root_dir):
        return symbols

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            full_path = os.path.join(dirpath, name)
            try:
                if os.path.getsize(full_path) > _MAX_FILE_SIZE:
                    continue
                with open(full_path, "r", encoding="utf-8", errors="ignore") as fh:
                    source = fh.read()
            except Exception:
                continue
            rel_path = os.path.relpath(full_path, root_dir)
            symbols.extend(_collect_symbols(source, rel_path, full_path))
            if len(symbols) >= _MAX_SYMBOLS:
                return symbols
    return symbols


def _lexical_score(query_tokens, symbol):
    name_toks = _name_tokens(symbol["name"])
    doc_toks = _tokenize(symbol["docstring"])
    body_toks = _tokenize(symbol["snippet"])
    name_stems = _stems(name_toks)
    doc_stems = _stems(doc_toks)
    body_stems = _stems(body_toks)

    score = 0
    for qt in query_tokens:
        qs = _stem(qt)
        # Una coincidencia exacta de la palabra completa vale más que una
        # coincidencia solo del "recorte" (stem) — así "leer" == "leer" pesa
        # más que "archivo" ~ "archivos" por compartir las primeras letras.
        if qt in name_toks:
            score += 4
        elif qs in name_stems:
            score += 3
        if qt in doc_toks:
            score += 3
        elif qs in doc_stems:
            score += 2
        if qt in body_toks:
            score += 2
        elif qs in body_stems:
            score += 1

    docstring_lower = symbol["docstring"].lower()
    if docstring_lower and any(len(qt) > 3 and qt in docstring_lower for qt in query_tokens):
        score += 1
    return score


def _rank_lexical(query, symbols):
    base_tokens = _tokenize(query)
    if not base_tokens:
        return []
    query_tokens = _expand(base_tokens)
    scored = [(s, _lexical_score(query_tokens, s)) for s in symbols]
    # Umbral > 3: una o dos coincidencias débiles (solo por "stem", y solo
    # en el docstring/cuerpo, nunca en el nombre) no bastan para considerarlo
    # un resultado — evita falsos positivos como "compresión" pareciéndose a
    # "completo" por compartir las mismas primeras letras.
    scored = [(s, sc) for s, sc in scored if sc > 3]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored


def _ask_llm_to_rerank(query, candidates):
    """candidates: lista de (symbol, score_lexico). Le pide al modelo que
    reordene por relevancia semántica real; devuelve una lista de símbolos
    en el nuevo orden, o None si la IA no está disponible o falla."""
    if not free_llm.has_any_provider_configured():
        return None

    lines = []
    for i, (sym, _score) in enumerate(candidates):
        doc_first_line = (sym["docstring"].strip().splitlines() or [""])[0][:100]
        lines.append(
            f"{i}. {sym['kind']} `{sym['signature']}` en {sym['rel_path']}:{sym['line']}"
            + (f" — \"{doc_first_line}\"" if doc_first_line else "")
        )
    candidates_text = "\n".join(lines)

    system_prompt = (
        "Eres un asistente que ayuda a un desarrollador a encontrar código "
        "relevante dentro de su propio proyecto. Te doy una consulta en "
        "lenguaje natural y una lista numerada de funciones/métodos/clases "
        "candidatas. Responde ÚNICAMENTE con un arreglo JSON de los números "
        "de las candidatas más relevantes para la consulta, ordenados del "
        "más al menos relevante, sin texto adicional. Ejemplo de respuesta "
        "válida: [3, 0, 7]. Si ninguna es relevante, responde []."
    )
    user_content = f'Consulta: "{query}"\n\nCandidatas:\n{candidates_text}'

    reply, _provider = free_llm.ask(system_prompt, user_content, max_tokens=300, timeout=15)
    if not reply:
        return None

    try:
        match = re.search(r"\[[^\]]*\]", reply, re.DOTALL)
        indices = json.loads(match.group(0)) if match else json.loads(reply)
    except Exception:
        return None

    reranked = []
    seen = set()
    for idx in indices:
        if isinstance(idx, int) and 0 <= idx < len(candidates) and idx not in seen:
            reranked.append(candidates[idx][0])
            seen.add(idx)
    return reranked or None


def search(root_dir, query, limit=_MAX_RESULTS):
    """Punto de entrada principal. Devuelve una tupla
    (resultados, usó_ia: bool) donde `resultados` es una lista de símbolos
    (dicts, ver _collect_symbols) ordenados por relevancia."""
    query = (query or "").strip()
    if not query:
        return [], False

    symbols = index_project(root_dir)
    ranked = _rank_lexical(query, symbols)
    if not ranked:
        return [], False

    candidates = ranked[:_MAX_LLM_CANDIDATES]
    reranked = _ask_llm_to_rerank(query, candidates)
    if reranked:
        return reranked[:limit], True

    return [s for s, _score in ranked[:limit]], False
