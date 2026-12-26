#!/usr/bin/env bash
# Arma la versión portable de Tyrannus (carpeta "dist/Tyrannus/") lista
# para copiar a un USB y usar en cualquier PC Linux, sin tener que
# instalar Python ni ninguna dependencia ahí.
#
# Corré este script UNA sola vez, en TU máquina (la misma donde ya usás
# Tyrannus normalmente):
#
#   bash build_portable.sh
#
# Por qué se construye acá y no en otro lado: el resultado queda enlazado
# contra las bibliotecas del sistema (glibc, Qt) de la PC donde se corre
# este script — por eso conviene construirlo en la versión de Linux MÁS
# VIEJA entre todas las PCs donde pensás usar el USB (un binario armado en
# una distro nueva puede no arrancar en una más vieja; al revés, casi
# siempre sí funciona).
set -euo pipefail
cd "$(dirname "$0")"

echo "== 1/4: creando un entorno virtual aislado para la build (.venv_build) =="
python3 -m venv .venv_build
# shellcheck disable=SC1091
source .venv_build/bin/activate

echo "== 2/4: instalando las dependencias del proyecto + PyInstaller =="
pip install --upgrade pip -q
pip install -r requirements.txt -q
pip install pyinstaller -q

echo "== 3/4: empaquetando con PyInstaller (puede tardar varios minutos) =="
rm -rf build dist
pyinstaller --noconfirm Tyrannus.spec

echo "== 4/4: agregando el lanzador pensado para el USB =="
cp portable/run.sh dist/Tyrannus/run.sh
chmod +x dist/Tyrannus/run.sh dist/Tyrannus/Tyrannus

deactivate

echo
echo "Listo. La carpeta dist/Tyrannus/ ya es portable:"
echo "  1. Copiala entera (toda la carpeta, con su nombre) a tu USB."
echo "  2. En cualquier PC Linux, copiá esa carpeta del USB al disco"
echo "     (o corrételo directo desde el USB si lo montaste con permiso"
echo "     de ejecución)."
echo "  3. Adentro de la carpeta, abrí una terminal y corré:"
echo "         bash run.sh"
echo
echo "Herramientas opcionales del sistema (si faltan, Tyrannus avisa"
echo "igual qué instalar en vez de fallar feo — no son obligatorias):"
echo "  git            -> panel de control de versiones"
echo "  graphviz (dot) -> diagrama de flujo"
echo "  prettier / clang-format / gofmt / rustfmt -> autoformato de"
echo "  JS/TS/HTML/CSS, C/C++, Go y Rust (Python con Black ya viene"
echo "  incluido en el paquete, no hace falta instalar nada aparte)."
