#!/usr/bin/env bash
# Lanzador portable de Tyrannus — pensado para correr desde un USB, o
# después de copiar esta carpeta a cualquier PC Linux.
#
# Este script resuelve DOS problemas que aparecen al usar Tyrannus
# directo desde una memoria USB (sin copiar nada a mano primero):
#
# 1) Permisos de ejecución. Si la USB está formateada en FAT32/exFAT
#    (lo más común, para que también la lea Windows), Linux NO guarda
#    permisos de archivo reales en esos formatos: el binario llega SIN
#    bit de ejecución y ningún chmod lo arregla de verdad. Encima,
#    casi todas las distros Linux montan las memorias USB con la
#    opción "noexec" por seguridad, lo que bloquea CUALQUIER ejecución
#    desde ahí, tenga o no el bit +x. En ese caso, este script copia
#    la carpeta entera a una carpeta temporal en /tmp y arranca desde
#    ahí — solo vuelve a copiar si el contenido cambió (por ejemplo,
#    tras actualizar la USB a una versión nueva), no en cada arranque.
#    Se usa /tmp en vez de ~/.cache a propósito: en la mayoría de
#    distros /tmp se limpia solo en cada reinicio, así que la copia no
#    queda dando vueltas en el disco de forma permanente.
#
# 2) libxkbcommon empaquetada incompatible. En algunos entornos (se
#    vio dentro de una VM de VirtualBox) la libxkbcommon que trae
#    empaquetada Tyrannus choca con el X11/XCB del sistema anfitrión y
#    provoca un segmentation fault apenas se aprieta una tecla. Si el
#    sistema ya tiene su propia libxkbcommon instalada (lo normal en
#    cualquier Linux de escritorio), este script la deja de lado para
#    que Tyrannus use la del sistema en su lugar.
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "$DIR/Tyrannus" 2>/dev/null || true

# Prueba real de "¿se puede ejecutar algo desde esta carpeta?", sin
# depender de que Tyrannus acepte ningún argumento en particular: crea
# un script mínimo al lado, le da +x, y lo corre.
can_exec_here() {
    local probe
    probe="$(mktemp -p "$DIR" .exec_test.XXXXXX 2>/dev/null)" || return 1
    printf '#!/bin/sh\nexit 0\n' > "$probe" 2>/dev/null
    chmod +x "$probe" 2>/dev/null
    "$probe" >/dev/null 2>&1
    local rc=$?
    rm -f "$probe"
    return $rc
}

RUN_DIR="$DIR"

if ! can_exec_here; then
    CACHE_DIR="${TMPDIR:-/tmp}/tyrannus-portable-$(id -un 2>/dev/null || echo "$USER")"
    SRC_SIZE="$(du -sb "$DIR" 2>/dev/null | cut -f1)"
    MARKER="$CACHE_DIR/.source_size"

    if [ ! -x "$CACHE_DIR/Tyrannus" ] || [ "$(cat "$MARKER" 2>/dev/null)" != "$SRC_SIZE" ]; then
        echo "No se puede ejecutar directamente desde acá (probablemente" \
             "una memoria USB montada sin permiso de ejecución)." >&2
        echo "Copiando Tyrannus a $CACHE_DIR para poder arrancarlo" \
             "(solo hace falta una vez por versión; se borra solo en el" \
             "próximo reinicio)..." >&2
        rm -rf "$CACHE_DIR"
        mkdir -m 700 -p "$CACHE_DIR"
        cp -r "$DIR/." "$CACHE_DIR/"
        chmod +x "$CACHE_DIR/Tyrannus" "$CACHE_DIR/run.sh" 2>/dev/null || true
        echo "$SRC_SIZE" > "$MARKER"
    fi

    RUN_DIR="$CACHE_DIR"
fi

if ldconfig -p 2>/dev/null | grep -q 'libxkbcommon\.so\.0' \
   && ls "$RUN_DIR"/_internal/libxkbcommon*.so* >/dev/null 2>&1; then
    mkdir -p "$RUN_DIR/_internal/_disabled_libs"
    mv "$RUN_DIR"/_internal/libxkbcommon*.so* "$RUN_DIR/_internal/_disabled_libs/" 2>/dev/null || true
fi

exec "$RUN_DIR/Tyrannus" "$@"
