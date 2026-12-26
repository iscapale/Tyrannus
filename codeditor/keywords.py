"""
Listas de palabras clave y snippets comunes por lenguaje, usadas para el
autocompletado genérico (no-Python) y como respaldo cuando Jedi no aplica.
"""

PYTHON = [
    "def", "class", "return", "import", "from", "as", "if", "elif", "else",
    "for", "while", "in", "try", "except", "finally", "raise", "with",
    "lambda", "yield", "global", "nonlocal", "assert", "pass", "break",
    "continue", "and", "or", "not", "is", "None", "True", "False", "self",
    "print", "len", "range", "open", "str", "int", "float", "list", "dict",
    "set", "tuple", "enumerate", "zip", "map", "filter", "super", "__init__",
]

JAVASCRIPT = [
    "function", "const", "let", "var", "return", "if", "else", "for", "while",
    "do", "switch", "case", "default", "break", "continue", "class",
    "extends", "constructor", "this", "new", "try", "catch", "finally",
    "throw", "typeof", "instanceof", "import", "export", "from", "default",
    "async", "await", "yield", "null", "undefined", "true", "false",
    "console.log", "document.querySelector", "addEventListener", "require",
    "module.exports", "Promise", "setTimeout", "setInterval", "map", "filter",
    "reduce", "forEach",
]

HTML = [
    "<!DOCTYPE html>", "<html>", "</html>", "<head>", "</head>", "<body>",
    "</body>", "<div>", "</div>", "<span>", "</span>", "<a href=\"\">",
    "</a>", "<p>", "</p>", "<script>", "</script>", "<style>", "</style>",
    "<link>", "<meta>", "<title>", "</title>", "<ul>", "<li>", "</li>",
    "</ul>", "<table>", "<tr>", "<td>", "class=", "id=",
]

CSS = [
    "display", "flex", "grid", "position", "absolute", "relative", "fixed",
    "color", "background", "background-color", "margin", "padding", "width",
    "height", "border", "border-radius", "font-size", "font-family",
    "text-align", "justify-content", "align-items", "hover", "transition",
    "transform", "overflow", "z-index", "opacity",
]

BASH = [
    "ls", "cd", "pwd", "mkdir", "rmdir", "rm", "cp", "mv", "touch", "cat",
    "grep", "find", "chmod", "chown", "sudo", "apt", "apt-get", "systemctl",
    "service", "ps", "kill", "top", "htop", "df", "du", "tar", "zip",
    "unzip", "curl", "wget", "ssh", "scp", "ping", "ifconfig", "ip", "echo",
    "export", "source", "alias", "history", "man", "which", "whoami",
    # Control de flujo (bucles y condicionales) ---------------------- #
    "if", "then", "elif", "else", "fi", "case", "esac", "in",
    "for", "while", "until", "select", "do", "done", "break", "continue",
    "function", "return", "exit",
    # Declaración de variables / entrada de datos --------------------- #
    "local", "declare", "readonly", "unset", "export", "read", "shift",
    "getopts", "printf", "set -euo pipefail", "set -e", "trap", "IFS",
    # Operadores de test / comparación, variables especiales ---------- #
    "[[", "]]", "-eq", "-ne", "-lt", "-gt", "-le", "-ge", "-z", "-n",
    "-f", "-d", "-e", "-r", "-w", "-x", "&&", "||", "$?", "$#", "$@",
    "$0", "$1", "true", "false",
    "sudo apt update", "sudo apt install -y", "sudo systemctl restart",
]

RUST = [
    "fn", "let", "mut", "struct", "enum", "impl", "trait", "pub", "use",
    "mod", "return", "if", "else", "match", "for", "while", "loop", "break",
    "continue", "println!", "format!", "vec!", "Some", "None", "Ok", "Err",
    "Result", "Option", "Box", "Rc", "RefCell", "self", "Self", "derive",
    "String", "str", "i32", "u32", "f64", "bool", "async", "await", "dyn",
]

TYPESCRIPT = JAVASCRIPT + [
    "interface", "type", "enum", "implements", "namespace", "readonly",
    "public", "private", "protected", "abstract", "declare", "as",
    "keyof", "satisfies", "unknown", "never", "void",
]

C = [
    "int", "float", "double", "char", "void", "long", "short", "unsigned",
    "signed", "struct", "union", "enum", "typedef", "const", "static",
    "extern", "sizeof", "return", "if", "else", "for", "while", "do",
    "switch", "case", "default", "break", "continue", "goto", "NULL",
    "include", "define", "ifndef", "endif", "printf", "scanf", "malloc",
    "free", "sizeof(", "#include <stdio.h>", "#include <stdlib.h>",
]

CPP = C + [
    "class", "public", "private", "protected", "virtual", "override",
    "namespace", "using", "template", "typename", "new", "delete", "this",
    "try", "catch", "throw", "auto", "nullptr", "true", "false", "bool",
    "std::", "std::cout", "std::cin", "std::endl", "std::vector",
    "std::string", "#include <iostream>", "#include <vector>",
]

JAVA = [
    "public", "private", "protected", "static", "final", "abstract",
    "class", "interface", "extends", "implements", "void", "int", "long",
    "double", "float", "boolean", "char", "String", "return", "if", "else",
    "for", "while", "do", "switch", "case", "default", "break", "continue",
    "new", "this", "super", "try", "catch", "finally", "throw", "throws",
    "import", "package", "null", "true", "false", "System.out.println",
    "public static void main(String[] args)",
]

GO = [
    "func", "package", "import", "var", "const", "type", "struct",
    "interface", "map", "chan", "go", "defer", "return", "if", "else",
    "for", "range", "switch", "case", "default", "break", "continue",
    "nil", "true", "false", "fmt.Println", "fmt.Printf", "fmt.Sprintf",
    "make", "len", "append", "error", "func main() {",
]

PHP = [
    "<?php", "?>", "function", "class", "public", "private", "protected",
    "static", "const", "return", "if", "elseif", "else", "foreach", "for",
    "while", "do", "switch", "case", "default", "break", "continue",
    "echo", "print", "require", "require_once", "include", "include_once",
    "namespace", "use", "new", "this", "try", "catch", "finally", "throw",
    "null", "true", "false", "array", "$this",
]

RUBY = [
    "def", "end", "class", "module", "return", "if", "elsif", "else",
    "unless", "while", "until", "for", "in", "do", "case", "when", "then",
    "break", "next", "yield", "require", "require_relative", "attr_accessor",
    "attr_reader", "attr_writer", "self", "nil", "true", "false", "puts",
    "print", "p", "begin", "rescue", "ensure", "raise",
]

SQL = [
    "SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "INSERT INTO",
    "VALUES", "UPDATE", "SET", "DELETE FROM", "CREATE TABLE", "ALTER TABLE",
    "DROP TABLE", "JOIN", "INNER JOIN", "LEFT JOIN", "RIGHT JOIN", "ON",
    "GROUP BY", "ORDER BY", "HAVING", "LIMIT", "AS", "DISTINCT", "COUNT",
    "SUM", "AVG", "MIN", "MAX", "NULL", "IS NULL", "IS NOT NULL", "LIKE",
    "IN", "BETWEEN", "PRIMARY KEY", "FOREIGN KEY", "REFERENCES",
]

GENERIC = [
    "TODO", "FIXME", "NOTE", "function", "return", "if", "else", "for",
    "while", "true", "false", "null",
]

BY_EXTENSION = {
    ".py": PYTHON,
    ".pyw": PYTHON,
    ".js": JAVASCRIPT,
    ".jsx": JAVASCRIPT,
    ".mjs": JAVASCRIPT,
    ".cjs": JAVASCRIPT,
    ".ts": TYPESCRIPT,
    ".tsx": TYPESCRIPT,
    ".html": HTML,
    ".htm": HTML,
    ".css": CSS,
    ".sh": BASH,
    ".bash": BASH,
    ".rs": RUST,
    ".c": C,
    ".h": C,
    ".cpp": CPP,
    ".cc": CPP,
    ".cxx": CPP,
    ".hpp": CPP,
    ".hh": CPP,
    ".java": JAVA,
    ".go": GO,
    ".php": PHP,
    ".rb": RUBY,
    ".sql": SQL,
}

def keywords_for_extension(ext: str):
    return BY_EXTENSION.get(ext.lower(), GENERIC)
