#!/usr/bin/env bash
# Lanzador para la build portable de macOS. Se invoca como:
#
#   bash run_macos.sh
#
# (NO con doble clic -- así nunca depende de su propio permiso de
# ejecución, que es justo lo que un USB en exFAT no preserva al copiar
# archivos. Al invocarse con "bash", el intérprete que lo corre es el de
# macOS, que siempre tiene permiso de ejecución -- el mismo truco que usa
# portable/run.sh en Linux.)
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -d "$DIR/Tyrannus.app" ]; then
    chmod +x "$DIR/Tyrannus.app/Contents/MacOS/Tyrannus" 2>/dev/null || true
    open "$DIR/Tyrannus.app"
else
    # Por si alguna vez se distribuye sin el .app, solo la carpeta suelta.
    chmod +x "$DIR/Tyrannus" 2>/dev/null || true
    exec "$DIR/Tyrannus" "$@"
fi
