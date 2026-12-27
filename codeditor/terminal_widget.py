"""
Panel de terminal de Tyrannus.

Antes este panel simulaba su propia terminal (un cuadro de texto con un
prompt estilo Kali Linux y un QProcess por detrás). Esa terminal "de
mentira" solo podía ejecutar comandos normales (ls, git, un script) — los
programas INTERACTIVOS que necesitan una terminal real para dibujar su
interfaz (claude/Claude Code, vim, htop, un ssh con prompts...) no la
detectaban como tal y no arrancaban bien ahí.

Por eso este panel ya NO intenta simular una terminal: es un lanzador de
la terminal REAL de tu sistema.
  - El botón "Abrir terminal del sistema" abre, tal cual, tu propia
    terminal (la de tu escritorio: mate-terminal, gnome-terminal,
    xfce4-terminal, konsole...) ya parada en la carpeta del proyecto.
    Dónde aparece esa ventana (posición y tamaño) lo decide tu propio
    gestor de ventanas, igual que con cualquier otra terminal que abras
    normalmente en tu escritorio.
  - "Ejecutar archivo actual" (F5) y "Ejecutar en terminal" (desde el
    panel de Lenguaje natural → comando) también abren esa terminal real
    para correr ahí el comando, en vez de mostrar la salida dentro de
    Tyrannus — así tienen entrada de teclado de verdad, colores, y
    funcionan igual de bien con un `input()` o un programa interactivo
    que con un comando normal.
  - Esa terminal de ejecución se REUTILIZA entre corridas: la primera
    vez que ejecutás algo (F5, o "Ejecutar en terminal") se abre una
    única ventana de terminal con un pequeño bucle de lectura; cada
    ejecución siguiente le manda el comando nuevo a esa misma ventana
    por una tubería con nombre (named pipe / FIFO) en vez de abrir
    otra terminal — así no se te van acumulando ventanas con cada F5.
    Si cerrás esa terminal, la siguiente ejecución simplemente abre una
    nueva (se detecta solo, sin que tengas que avisar nada). Ver
    run_external_command más abajo para el detalle de cómo funciona.
"""
import errno
import getpass
import os
import shlex
import socket
import stat
import sys
import tempfile

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton, QSizePolicy,
)
from PyQt5.QtGui import QFont
from PyQt5.QtCore import Qt, QProcess, QProcessEnvironment

from .theme_manager import get_theme, DEFAULT_THEME

# Todo lo de acá abajo (lista de terminales, formato del script generado,
# mecanismo de reutilización de ventana) es específico de cada sistema
# operativo — Linux, macOS y Windows no comparten ni el modelo de "abrir
# una terminal con un comando" ni el lenguaje de scripting por defecto.
# NOTA: la parte de Linux es la única probada de verdad (es donde se
# desarrolló y se usa Tyrannus); macOS/Windows están escritas con el
# mismo cuidado pero no se pudieron probar en una Mac/PC con Windows real
# — si algo no anda igual de bien ahí, avisá para ajustarlo.
_IS_MACOS = sys.platform == "darwin"
_IS_WINDOWS = sys.platform == "win32"

# Emuladores de terminal a probar, en orden, hasta encontrar uno instalado.
_SYSTEM_TERMINALS_LINUX = [
    "x-terminal-emulator",  # alias estándar en Debian/Ubuntu/Mint/Kali:
                            # ya apunta a la que el usuario configuró
                            # como su terminal por defecto, así que si
                            # existe es casi siempre la mejor opción.
    "gnome-terminal",       # GNOME / Linux Mint (edición Cinnamon)
    "konsole",              # KDE Plasma
    "xfce4-terminal",       # Xfce / Linux Mint (edición Xfce)
    "mate-terminal",        # MATE / Linux Mint (edición MATE)
    "lxterminal",           # LXDE / LXQt
    "deepin-terminal",      # Deepin / UOS
    "terminator",
    "tilix",
    "terminology",          # Enlightenment
    "alacritty",
    "kitty",
    "sakura",
    "xterm",                # casi siempre presente si hay X11 instalado
    "uxterm",
    "urxvt",
    "rxvt",
]
# En Windows no hay un "binario -e script" genérico: Windows Terminal
# (wt.exe, el que trae Windows 11 y es instalable en 10) y el cmd.exe de
# toda la vida aceptan un comando a continuación en vez de una bandera.
_SYSTEM_TERMINALS_WINDOWS = ["wt.exe", "cmd.exe"]
# macOS no tiene ningún "emulador" para probar en una lista: su terminal
# del sistema SIEMPRE es Terminal.app, y se abre con `open -a Terminal`
# (ver _launch_blank_terminal / _launch_script_terminal más abajo) — no
# necesita esta lista para nada.


def _display_path(path):
    """Abrevia la carpeta de inicio del usuario como '~', igual que hace el
    prompt de cualquier terminal de verdad."""
    home = os.path.expanduser("~")
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def _run_args(binario, script_path):
    """Cómo decirle a cada emulador "ejecuta este script" — la sintaxis
    varía de programa a programa. gnome-terminal moderno marcó -e como
    obsoleto en favor de "--"; el resto acepta -e con normalidad. En
    Windows, tanto wt.exe como cmd.exe reciben el comando a continuación
    (/k lo deja abierto después de correrlo, en vez de cerrar la
    ventana solo)."""
    if _IS_WINDOWS:
        return ["cmd", "/k", script_path]
    if binario == "gnome-terminal":
        return ["--", script_path]
    if binario == "kitty":
        # kitty no usa ninguna bandera para esto: el comando va directo
        # como argumento.
        return [script_path]
    if binario == "deepin-terminal":
        return ["-x", script_path]
    return ["-e", script_path]


def _system_terminal_names():
    """La lista de binarios a probar, según el sistema operativo (en
    macOS no se usa: ver _launch_blank_terminal/_launch_script_terminal)."""
    return _SYSTEM_TERMINALS_WINDOWS if _IS_WINDOWS else _SYSTEM_TERMINALS_LINUX


def _subprocess_environment():
    """El entorno a usar para lanzar un programa EXTERNO del sistema
    (la terminal, o "open" en macOS) — nunca el entorno tal cual lo ve
    Tyrannus.

    Cuando Tyrannus corre como ejecutable portable (empaquetado con
    PyInstaller), el propio arrancador de PyInstaller agrega su carpeta
    de librerias empaquetadas ("_internal", expuesta en sys._MEIPASS) a
    LD_LIBRARY_PATH (en Linux) o DYLD_LIBRARY_PATH (en macOS), para que
    el ejecutable de Tyrannus encuentre ahi sus propias librerias. El
    problema es que esa variable de entorno la hereda CUALQUIER proceso
    que Tyrannus lance despues (como la terminal del sistema) — y si
    esas librerias empaquetadas son mas viejas que las que el programa
    externo necesita (por ejemplo libstdc++ o libicu de una terminal
    moderna basada en Qt6), ese programa externo falla al arrancar con
    errores de "version `GLIBCXX_...' not found", aunque el sistema sí
    tenga una version mas nueva instalada — el problema es que ni la
    ve, porque la de Tyrannus se antepuso.

    Probamos primero restaurar esas variables desde LD_LIBRARY_PATH_ORIG
    / DYLD_LIBRARY_PATH_ORIG, que es lo que la documentacion de
    PyInstaller promete para este caso — pero en la practica, en un
    build onedir como el de Tyrannus, esas variables _ORIG nunca llegan
    a definirse (se confirmo inspeccionando /proc/<pid>/environ de un
    Tyrannus corriendo: solo aparece LD_LIBRARY_PATH, apuntando
    directo a _internal). Por eso esta funcion no depende de ninguna
    variable _ORIG: en cambio, quita puntualmente de LD_LIBRARY_PATH /
    DYLD_LIBRARY_PATH la entrada que sea exactamente la carpeta de
    librerias empaquetadas de Tyrannus (sys._MEIPASS), dejando intacta
    cualquier otra entrada que el usuario pueda tener en esas variables.
    Corriendo desde el codigo fuente (sin empaquetar) sys._MEIPASS no
    existe y no se cambia nada."""
    env = QProcessEnvironment.systemEnvironment()
    meipass = getattr(sys, "_MEIPASS", None)
    meipass = os.path.normpath(meipass) if meipass else None

    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        if not env.contains(var) or not meipass:
            continue
        partes = [
            p for p in env.value(var).split(os.pathsep)
            if p and os.path.normpath(p) != meipass
        ]
        if partes:
            env.insert(var, os.pathsep.join(partes))
        else:
            env.remove(var)
    return env


def _start_detached_clean(binario, args, cwd):
    """Como QProcess.startDetached(binario, args, cwd), pero lanzando el
    proceso con el entorno "limpio" de _subprocess_environment() en vez
    del entorno (potencialmente contaminado por PyInstaller) de
    Tyrannus. Devuelve True/False igual que el metodo estatico."""
    proceso = QProcess()
    proceso.setProgram(binario)
    proceso.setArguments(args)
    proceso.setWorkingDirectory(cwd)
    proceso.setProcessEnvironment(_subprocess_environment())
    return proceso.startDetached()


def _launch_blank_terminal(cwd):
    """Abre una terminal del sistema vacía, parada en `cwd`. Devuelve el
    nombre del binario/app que se pudo abrir, o None si no se encontró
    ninguno."""
    if _IS_MACOS:
        # `open -a Terminal <carpeta>` abre una ventana nueva de
        # Terminal.app ya parada ahí — no hace falta ningún binario de
        # terminal "genérico" como en Linux/Windows.
        if _start_detached_clean("open", ["-a", "Terminal", cwd], cwd):
            return "Terminal"
        return None
    for binario in _system_terminal_names():
        if _start_detached_clean(binario, [], cwd):
            return binario
    return None


def _launch_script_terminal(script_path, cwd):
    """Abre una terminal del sistema que corre `script_path` (ya
    generado y con permiso de ejecución). Devuelve el nombre del
    binario/app que se pudo abrir, o None si no se encontró ninguno."""
    if _IS_MACOS:
        # macOS reconoce un archivo ".command" ejecutable como algo para
        # abrir directamente en una ventana nueva de Terminal.app — ni
        # siquiera hace falta pasarle argumentos de -e/--.
        if _start_detached_clean("open", ["-a", "Terminal", script_path], cwd):
            return "Terminal"
        return None
    for binario in _system_terminal_names():
        args = _run_args(binario, script_path)
        if _start_detached_clean(binario, args, cwd):
            return binario
    return None


class TerminalWidget(QWidget):
    def __init__(self, parent=None, theme=None):
        super().__init__(parent)
        self._theme = theme or get_theme(DEFAULT_THEME)
        self._cwd = os.getcwd()
        # Ruta de la tubería con nombre (FIFO) que usa la terminal de
        # ejecución reutilizable — ver run_external_command. None mientras
        # no se haya abierto ninguna terminal de ejecución todavía.
        self._run_fifo_path = None

        try:
            self._user = getpass.getuser()
        except Exception:
            self._user = "usuario"
        try:
            self._host = socket.gethostname().split(".")[0] or "equipo"
        except Exception:
            self._host = "equipo"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addStretch(1)

        self._icon_label = QLabel("🖥", self)
        icon_font = QFont()
        icon_font.setPointSize(30)
        self._icon_label.setFont(icon_font)
        self._icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._icon_label)

        self.open_btn = QPushButton("Abrir terminal del sistema", self)
        self.open_btn.setMinimumHeight(46)
        self.open_btn.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        btn_font = QFont()
        btn_font.setPointSize(11)
        btn_font.setBold(True)
        self.open_btn.setFont(btn_font)
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.setToolTip(
            "Abre tu terminal real (la del sistema) en la carpeta actual del "
            "proyecto. Úsala para cualquier cosa, incluidos programas "
            "interactivos como claude, vim o htop."
        )
        self.open_btn.clicked.connect(self._open_system_terminal)
        layout.addWidget(self.open_btn)

        self._status_label = QLabel("", self)
        self._status_label.setAlignment(Qt.AlignCenter)
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self._hint_label = QLabel(
            "Tyrannus ya no simula su propia terminal: cada comando (incluido "
            "«Ejecutar archivo actual» con F5, y «Ejecutar en terminal» desde "
            "Lenguaje natural → comando) se abre en una terminal real de tu "
            "sistema — así programas interactivos como claude, vim o htop "
            "funcionan con normalidad.",
            self,
        )
        self._hint_label.setWordWrap(True)
        self._hint_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._hint_label)

        layout.addStretch(1)

        self.apply_theme(self._theme)

    def apply_theme(self, theme: dict):
        self._theme = theme
        fg = theme.get("editor_fg", "#F8F8F2")
        muted = theme.get("line_number_fg", "#75715E")
        accent = theme.get("terminal_input_fg", "#A6E22E")
        accent_hover = theme.get("button_hover_bg", "#5A594D")
        self._status_label.setStyleSheet(f"color: {fg}; font-weight: bold;")
        self._hint_label.setStyleSheet(f"color: {muted}; font-size: 11px;")
        self.open_btn.setStyleSheet(
            f"QPushButton {{ background-color: {accent}; color: #0b0b0b; "
            f"border: none; border-radius: 6px; padding: 8px 16px; }}"
            f"QPushButton:hover {{ background-color: {accent_hover}; color: {fg}; }}"
        )

    # ------------------------------------------------------------------ #
    # Abrir una terminal real del sistema
    # ------------------------------------------------------------------ #
    def _open_system_terminal(self):
        """Abre una terminal real del sistema (ninguna simulada dentro de
        Tyrannus) ya parada en la carpeta actual (self._cwd) — en Linux y
        Windows probando binarios conocidos en orden hasta que uno
        arranque, y en macOS abriendo Terminal.app directamente (ver
        _launch_blank_terminal)."""
        binario = _launch_blank_terminal(self._cwd)
        if binario:
            self._status_label.setText(
                f"Abriendo «{binario}» en {_display_path(self._cwd)}..."
            )
            return
        if _IS_MACOS:
            self._status_label.setText("No se pudo abrir Terminal.app.")
            return
        nombres = ", ".join(_system_terminal_names())
        hint = (
            "Instala Windows Terminal (desde la Microsoft Store) o usa cmd.exe."
            if _IS_WINDOWS else
            "Instala una (por ejemplo: sudo apt install mate-terminal)."
        )
        self._status_label.setText(
            f"No se encontró ninguna terminal del sistema instalada "
            f"(se probaron: {nombres}). {hint} para poder abrirla desde aquí."
        )

    # ------------------------------------------------------------------ #
    # Ejecutar un comando (F5 "Ejecutar archivo actual", o "Ejecutar en
    # terminal" desde el traductor de lenguaje natural) en una terminal
    # real del sistema — no en un proceso oculto dentro de Tyrannus.
    # ------------------------------------------------------------------ #
    def _try_send_to_open_terminal(self, command):
        """Si ya hay una terminal de ejecución abierta de una corrida
        anterior, le manda `command` por su FIFO en vez de abrir otra
        ventana. Devuelve True si se pudo mandar (la terminal seguía
        abierta y leyendo), o False si hay que abrir una terminal nueva
        (todavía no se abrió ninguna, o la de antes ya se cerró).

        El truco de abrir la tubería para escritura en modo NO bloqueante
        (os.O_NONBLOCK) es lo que permite notar, al instante y sin
        esperar nada, si "del otro lado" sigue habiendo alguien leyendo:
        si la terminal anterior ya se cerró (nadie tiene la FIFO abierta
        para lectura), el open falla en el acto con ENXIO en vez de
        quedarse colgado — así se sabe que hay que abrir una terminal
        nueva, sin depender para nada de las particularidades de cada
        emulador de terminal (a diferencia de intentar matar o localizar
        el proceso de la ventana, que en mate-terminal/gnome-terminal no
        funciona por su modelo de servidor único — ver notas previas)."""
        if _IS_WINDOWS:
            # Windows no tiene un equivalente directo y simple a una FIFO
            # POSIX (os.mkfifo no existe ahí) — en vez de meterse con
            # named pipes de Win32, cada ejecución simplemente abre su
            # propia ventana nueva. Un poco menos prolijo que en
            # Linux/macOS, pero correcto y mucho más simple.
            return False
        if not self._run_fifo_path or not os.path.exists(self._run_fifo_path):
            return False
        try:
            fd = os.open(self._run_fifo_path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            if exc.errno in (errno.ENXIO, errno.ENOENT):
                return False
            raise
        try:
            os.write(fd, (command + "\n").encode("utf-8", "replace"))
        finally:
            os.close(fd)
        return True

    def _write_posix_run_script(self, command):
        """Genera el script bash + su FIFO de reutilización (Linux y
        macOS, que comparten el mismo shell POSIX) — devuelve
        (script_path, fifo_path)."""
        fifo_dir = tempfile.mkdtemp(prefix="tyrannus_run_")
        fifo_path = os.path.join(fifo_dir, "cmds.fifo")
        os.mkfifo(fifo_path)

        suffix = ".command" if _IS_MACOS else ".sh"
        script_fd, script_path = tempfile.mkstemp(prefix="tyrannus_run_", suffix=suffix)
        with os.fdopen(script_fd, "w") as fh:
            fh.write("#!/bin/bash\n")
            fh.write(f"cd {shlex.quote(self._cwd)} || true\n")
            fh.write(f"FIFO={shlex.quote(fifo_path)}\n")
            fh.write("trap 'rm -f \"$FIFO\"' EXIT\n")
            fh.write(
                'run_one() {\n'
                '    echo\n'
                '    echo "$ $1"\n'
                '    bash -c "$1"\n'
                '    echo "(terminó, código $?)"\n'
                '}\n'
            )
            fh.write(
                'echo "=== Terminal de ejecución de Tyrannus ==="\n'
                'echo "Esta ventana se reutiliza en cada Ejecutar (F5) mientras '
                'quede abierta. Si la cerrás, la próxima ejecución abre una nueva."\n'
            )
            fh.write(f"run_one {shlex.quote(command)}\n")
            fh.write(
                'while true; do\n'
                '    if IFS= read -r linea < "$FIFO"; then\n'
                '        [ -n "$linea" ] && run_one "$linea"\n'
                '    fi\n'
                'done\n'
            )
        os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IEXEC)
        return script_path, fifo_path

    def _write_windows_run_script(self, command):
        """Genera el .bat para Windows — sin FIFO (ver
        _try_send_to_open_terminal): cada ejecución es un script nuevo,
        de usar y tirar, sin bucle de lectura ni reutilización de
        ventana."""
        script_fd, script_path = tempfile.mkstemp(prefix="tyrannus_run_", suffix=".bat")
        with os.fdopen(script_fd, "w") as fh:
            fh.write("@echo off\r\n")
            fh.write(f'cd /d "{self._cwd}"\r\n')
            fh.write(f"echo $ {command}\r\n")
            fh.write(f"{command}\r\n")
            fh.write('echo (terminó, codigo %errorlevel%)\r\n')
        return script_path, None

    def run_external_command(self, command):
        """Corre `command` en una terminal real del sistema.

        En Linux/macOS, la primera vez abre una terminal nueva con un
        pequeño bucle de lectura; las veces siguientes reutiliza esa
        misma ventana — le manda el comando por una tubería con nombre
        (FIFO) en vez de abrir otra terminal — así F5 repetido no te va
        acumulando ventanas. Si cerraste esa terminal, la siguiente
        ejecución abre una nueva sola, sin que haga falta avisar nada.

        En Windows (sin FIFO, ver _try_send_to_open_terminal) cada
        ejecución simplemente abre su propia ventana nueva."""
        if self._try_send_to_open_terminal(command):
            self._status_label.setText(f"Ejecutando (misma terminal): {command}")
            return

        if _IS_WINDOWS:
            script_path, fifo_path = self._write_windows_run_script(command)
        else:
            script_path, fifo_path = self._write_posix_run_script(command)

        binario = _launch_script_terminal(script_path, self._cwd)
        if binario:
            self._run_fifo_path = fifo_path  # None en Windows: no se reutiliza
            reuso = "" if fifo_path is None else ", se reutiliza de ahora en más"
            self._status_label.setText(
                f"Ejecutando en «{binario}» (terminal nueva{reuso}): {command}"
            )
            return
        nombres = "Terminal.app" if _IS_MACOS else ", ".join(_system_terminal_names())
        self._status_label.setText(
            "No se encontró ninguna terminal del sistema instalada para "
            f"ejecutar este comando (se probó: {nombres})."
        )
