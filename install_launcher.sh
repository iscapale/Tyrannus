#!/bin/bash
# Instala un lanzador de Tyrannus:
#   - un comando "tyrannus" disponible en cualquier terminal
#   - un acceso directo en el menú de aplicaciones (y opcionalmente escritorio)
#
# Uso: ejecútalo UNA VEZ desde la carpeta del proyecto (donde está main.py):
#   bash install_launcher.sh

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAIN_PY="$PROJECT_DIR/main.py"

if [ ! -f "$MAIN_PY" ]; then
    echo "No encuentro main.py en $PROJECT_DIR. Corre este script desde la carpeta del proyecto."
    exit 1
fi

# --- 0. Limpieza de lanzadores con nombres anteriores ----------------------
# El programa se llamó antes "CodEditor" y luego "Kovalen" antes de
# llamarse Tyrannus — esto quita esos accesos viejos para que no queden
# varias entradas distintas en el menú.
rm -f "$HOME/.local/bin/codeditor" "$HOME/.local/bin/kovalen"
rm -f "$HOME/.local/share/applications/codeditor.desktop" "$HOME/.local/share/applications/kovalen.desktop"
rm -f "$HOME/Desktop/codeditor.desktop" "$HOME/Desktop/kovalen.desktop"

# --- 1. Script lanzador en ~/.local/bin/tyrannus ------------------------------
mkdir -p "$HOME/.local/bin"
LAUNCHER="$HOME/.local/bin/tyrannus"

cat > "$LAUNCHER" << EOF
#!/bin/bash
cd "$PROJECT_DIR"
exec python3 "$MAIN_PY" "\$@"
EOF

chmod +x "$LAUNCHER"
echo "Creado: $LAUNCHER"

# Asegura que ~/.local/bin esté en el PATH (para bash y zsh)
for RC in "$HOME/.bashrc" "$HOME/.zshrc"; do
    if [ -f "$RC" ] && ! grep -q '.local/bin' "$RC"; then
        echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$RC"
        echo "Añadido ~/.local/bin al PATH en $RC"
    fi
done

# --- 2. Acceso directo .desktop (menú de aplicaciones) ----------------------
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
DESKTOP_FILE="$APPS_DIR/tyrannus.desktop"

ICON_PATH="$PROJECT_DIR/codeditor/assets/icon.png"
ICON_LINE="accessories-text-editor"
if [ -f "$ICON_PATH" ]; then
    ICON_LINE="$ICON_PATH"
fi

cat > "$DESKTOP_FILE" << EOF
[Desktop Entry]
Type=Application
Name=Tyrannus Code Editor
Comment=Editor de código con autocompletado, terminal y traductor NL->bash
Exec=python3 $MAIN_PY %f
Icon=$ICON_LINE
Terminal=false
Categories=Development;TextEditor;IDE;
StartupNotify=true
EOF

chmod +x "$DESKTOP_FILE"
echo "Creado acceso directo de menú: $DESKTOP_FILE"

# Refresca la base de datos de aplicaciones si el comando existe
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

# --- 3. (Opcional) icono también en el escritorio ---------------------------
if [ -d "$HOME/Desktop" ]; then
    cp "$DESKTOP_FILE" "$HOME/Desktop/tyrannus.desktop"
    chmod +x "$HOME/Desktop/tyrannus.desktop"
    echo "Copiado también a $HOME/Desktop (puede que tengas que darle clic derecho -> 'Permitir lanzar' la primera vez)"
fi

echo ""
echo "Listo. Para que el comando 'tyrannus' funcione ya mismo en esta terminal:"
echo "    source ~/.bashrc"
echo ""
echo "A partir de ahora puedes abrir el editor con cualquiera de estas opciones:"
echo "  - Escribiendo:  tyrannus"
echo "  - Buscándolo en el menú de aplicaciones como 'Tyrannus Code Editor'"
if [ -d "$HOME/Desktop" ]; then
    echo "  - Con el ícono en el escritorio"
fi
