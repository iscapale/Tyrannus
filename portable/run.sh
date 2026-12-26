#!/usr/bin/env bash
# Lanzador portable de Tyrannus — pensado para correr desde un USB, o
# después de copiar esta carpeta a cualquier PC Linux.
#
# Por qué existe este script en vez de ejecutar "./Tyrannus" directo:
# si copiaste esta carpeta desde un USB formateado en FAT32/exFAT (lo
# más común, para que también lo pueda leer Windows), Linux NO guarda
# permisos de archivo en esos formatos — el binario "Tyrannus" llega
# SIN el bit de ejecución, y "./Tyrannus" falla con "Permission
# denied". Este script se invoca como "bash run.sh" (no necesita tener
# él mismo el bit +x) y se encarga de restaurarlo solo antes de
# arrancar, así que funciona sin importar de qué tipo de USB venga.
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "$DIR/Tyrannus" 2>/dev/null || true
exec "$DIR/Tyrannus" "$@"
