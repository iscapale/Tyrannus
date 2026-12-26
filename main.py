#!/usr/bin/env python3
"""
Tyrannus — un editor de código simple estilo Sublime Text, con:
  - Resaltado de sintaxis multi-lenguaje (Python, JS, HTML, CSS, Bash, Rust, etc.)
  - Autocompletado inteligente (Jedi para Python, palabras clave + buffer para el resto)
  - Terminal Linux integrada con autocompletado de comandos (Tab)
  - Traductor de lenguaje natural a comandos de terminal

Uso:
    python3 main.py [archivo_o_carpeta_opcional]
"""
import sys
import os

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QIcon

from codeditor.main_window import MainWindow

_ICON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codeditor", "assets", "icon.png")

# Sin esto, en una pantalla con escalado del sistema operativo (lo normal
# hoy en una laptop: 125%/150%/etc.) Qt5 dibuja la ventana a resolución
# de píxeles "cruda", sin enterarse de ese escalado — todo (letras,
# botones, íconos) sale diminuto comparado con el resto del escritorio,
# que el sistema operativo sí escala. Estos atributos tienen que fijarse
# ANTES de crear el QApplication para que tengan efecto, y no cambian
# nada en una pantalla sin escalado (quedan como no-op ahí).
if hasattr(Qt, "AA_EnableHighDpiScaling"):
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
if hasattr(Qt, "AA_UseHighDpiPixmaps"):
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Tyrannus Code Editor")
    if os.path.isfile(_ICON_PATH):
        app.setWindowIcon(QIcon(_ICON_PATH))

    # None = "no se pidió una carpeta explícita por línea de comandos":
    # MainWindow entonces recuerda sola la última carpeta de proyecto que
    # tenías abierta (o usa el directorio actual si es la primera vez).
    # Un argumento explícito aquí siempre tiene prioridad sobre eso.
    explicit_start_dir = None
    open_file = None

    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if os.path.isdir(arg):
            explicit_start_dir = arg
        elif os.path.isfile(arg):
            explicit_start_dir = os.path.dirname(os.path.abspath(arg)) or os.getcwd()
            open_file = arg

    window = MainWindow(start_dir=explicit_start_dir)
    if open_file:
        window.open_path(open_file)

    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
