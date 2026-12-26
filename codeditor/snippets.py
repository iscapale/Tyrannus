"""
Snippets con tab-stops al estilo VSCode/Sublime: ``${1:texto}`` es un
tab-stop con un valor por defecto seleccionable, ``$1`` uno sin valor por
defecto, y ``$0`` es la posición final del cursor tras terminar de recorrer
el snippet.

Cada lenguaje tiene un diccionario {disparador: plantilla}. El disparador se
escribe en el editor y, al presionar Tab (sin que el popup de autocompletado
esté visible), se reemplaza por el snippet expandido.
"""
import re

SNIPPETS = {
    ".py": {
        "for": "for ${1:item} in ${2:iterable}:\n    ${0:pass}",
        "while": "while ${1:condicion}:\n    ${0:pass}",
        "def": "def ${1:nombre}(${2:args}):\n    ${0:pass}",
        "class": "class ${1:Nombre}:\n    def __init__(self${2:, args}):\n        ${0:pass}",
        "try": "try:\n    ${1:pass}\nexcept ${2:Exception} as e:\n    ${0:pass}",
        "ifmain": 'if __name__ == "__main__":\n    ${0:main()}',
        "main": 'if __name__ == "__main__":\n    ${0:main()}',
    },
    ".pyw": {},  # se completa abajo (mismo que .py)
    ".js": {
        "for": "for (let ${1:i} = 0; ${1:i} < ${2:array}.length; ${1:i}++) {\n    ${0}\n}",
        "func": "function ${1:nombre}(${2:args}) {\n    ${0}\n}",
        "if": "if (${1:condicion}) {\n    ${0}\n}",
        "arrow": "const ${1:nombre} = (${2:args}) => {\n    ${0}\n};",
    },
    ".html": {
        "html5": (
            '<!DOCTYPE html>\n<html lang="es">\n<head>\n    '
            '<meta charset="UTF-8">\n    <title>${1:Titulo}</title>\n</head>\n'
            "<body>\n    ${0}\n</body>\n</html>"
        ),
    },
    ".css": {
        "media": "@media (${1:max-width}: ${2:768px}) {\n    ${0}\n}",
    },
    ".sh": {
        # --- Bucles --------------------------------------------------- #
        # OJO: este motor de snippets trata CUALQUIER "$<dígitos>" (incluso
        # "$0", "$1"...) como un tab-stop a rellenar, igual que "${N:...}"
        # — así que una variable/parámetro posicional de bash real nunca
        # se escribe como "$0"/"$1" literal dentro de una plantilla; en
        # vez de eso se repite, como texto fijo, el NOMBRE por defecto que
        # ya se le dio al tab-stop correspondiente (mismo truco que ya
        # usaba el "for" original con "$i" para "${1:i}").
        "for": "for ${1:i} in ${2:1..10}; do\n    ${0:echo \"$i\"}\ndone",
        "forin": "for ${1:arg} in \"$@\"; do\n    ${0:echo \"$arg\"}\ndone",
        "forc": "for ((${1:i}=0; i<${2:10}; i++)); do\n    ${0:echo \"$i\"}\ndone",
        "while": "while [ ${1:condicion} ]; do\n    ${0:echo ok}\ndone",
        "until": "until [ ${1:condicion} ]; do\n    ${0:echo ok}\ndone",
        "select": (
            'select ${1:opcion} in ${2:"uno" "dos" "salir"}; do\n'
            "    case $opcion in\n"
            "        ${3:salir}) break ;;\n"
            '        *) ${0:echo "$opcion"} ;;\n'
            "    esac\ndone"
        ),
        # --- Condicionales --------------------------------------------- #
        "if": "if [ ${1:condicion} ]; then\n    ${0:echo ok}\nfi",
        "ifelse": "if [ ${1:condicion} ]; then\n    ${2:echo ok}\nelse\n    ${0:echo no}\nfi",
        "ifelif": (
            "if [ ${1:condicion1} ]; then\n    ${2:echo uno}\n"
            "elif [ ${3:condicion2} ]; then\n    ${4:echo dos}\n"
            "else\n    ${0:echo otro}\nfi"
        ),
        "case": (
            'case ${1:"$variable"} in\n'
            "    ${2:patron1})\n        ${3:echo uno}\n        ;;\n"
            "    ${4:patron2})\n        ${5:echo dos}\n        ;;\n"
            "    *)\n        ${0:echo default}\n        ;;\n"
            "esac"
        ),
        # --- Entrada de datos / funciones / arranque -------------------- #
        "read": 'read -r -p "${1:Ingresá un valor}: " ${0:variable}',
        "func": "${1:nombre}() {\n    ${0:echo hola}\n}",
        "function": "function ${1:nombre} {\n    ${0:echo hola}\n}",
        "args": (
            'while getopts "${1:a:b:h}" opt; do\n'
            "    case $opt in\n"
            '        ${2:a}) ${3:var}="$OPTARG" ;;\n'
            '        h) echo "ayuda: uso -a/-b"; exit 0 ;;\n'
            "        *) exit 1 ;;\n"
            "    esac\ndone\n${0}"
        ),
        "shebang": "#!/usr/bin/env bash\nset -euo pipefail\n\n${0}",
        "trap": 'trap \'${1:echo "saliendo..."}\' ${0:EXIT}',
        "arr": (
            '${1:arr}=(${2:"uno" "dos" "tres"})\n'
            'for ${3:item} in "${arr[@]}"; do\n'
            '    ${0:echo "$item"}\ndone'
        ),
    },
    ".rs": {
        "fn": "fn ${1:nombre}(${2:args}) {\n    ${0}\n}",
        "for": "for ${1:item} in ${2:iter} {\n    ${0}\n}",
    },
}
SNIPPETS[".pyw"] = SNIPPETS[".py"]
# .bash no tenía NINGÚN snippet propio (snippets_for_extension hace un
# lookup exacto por extensión, sin fallback) — los scripts con esa
# extensión se quedaban sin plantillas aunque sean el mismo lenguaje
# que .sh.
SNIPPETS[".bash"] = SNIPPETS[".sh"]


_TABSTOP_RE = re.compile(r"\$\{(\d+)(?::([^}]*))?\}|\$(\d+)")


def parse_snippet(template):
    """Convierte una plantilla con ${N:...} / $N en (texto_plano, tabstops).

    tabstops: lista de dicts {index, start, length} ordenados en el orden en
    que se deben visitar (ascendente por índice, con $0 siempre al final)."""
    out = []
    tabstops = []
    pos = 0
    out_len = 0
    for m in _TABSTOP_RE.finditer(template):
        out.append(template[pos:m.start()])
        out_len += m.start() - pos
        if m.group(1) is not None:
            index = int(m.group(1))
            placeholder = m.group(2) or ""
        else:
            index = int(m.group(3))
            placeholder = ""
        out.append(placeholder)
        tabstops.append({"index": index, "start": out_len, "length": len(placeholder)})
        out_len += len(placeholder)
        pos = m.end()
    out.append(template[pos:])
    plain_text = "".join(out)
    tabstops.sort(key=lambda t: (t["index"] == 0, t["index"]))
    return plain_text, tabstops


def apply_indent(plain_text, tabstops, indent):
    """Reindenta las líneas 2+ del snippet con `indent`, y ajusta los
    offsets de los tabstops para que sigan apuntando al lugar correcto."""
    if not indent:
        return plain_text, tabstops

    newline_positions = [i for i, ch in enumerate(plain_text) if ch == "\n"]

    def shift(offset):
        count = sum(1 for p in newline_positions if p < offset)
        return offset + count * len(indent)

    new_tabstops = [
        {"index": t["index"], "start": shift(t["start"]), "length": t["length"]}
        for t in tabstops
    ]
    new_text = plain_text.replace("\n", "\n" + indent)
    return new_text, new_tabstops


def snippets_for_extension(ext):
    return SNIPPETS.get(ext, {})
