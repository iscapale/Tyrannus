"""
Panel 'Depurador' de Tyrannus: controles (continuar, step over/into/out,
detener), árbol de variables, lista del stack de llamadas, y la salida
en vivo del programa que se está depurando — todo sobre una
PythonDebugSession (ver debugger.py, que habla el protocolo real de
depuración DAP con debugpy).
"""
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QListWidget, QListWidgetItem, QTextEdit, QSplitter,
    QMessageBox,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont, QTextCursor

from .debugger import PythonDebugSession


class DebugPanel(QWidget):
    # Pide a MainWindow abrir (o enfocar) un archivo en una línea
    # concreta — al pausarse en un breakpoint, o al elegir un frame
    # distinto del stack.
    jumpToLineRequested = pyqtSignal(str, int)
    sessionStateChanged = pyqtSignal(bool)  # True = corriendo/pausada, False = detenida
    # El panel no sabe qué archivo depurar ni qué breakpoints tienen las
    # demás pestañas abiertas — eso lo arma MainWindow al recibir esta
    # señal y llama a start_debugging() con los datos completos.
    startRequested = pyqtSignal()

    def __init__(self, parent=None, theme=None):
        super().__init__(parent)
        self._theme = theme or {}
        self._session = None
        self._current_frames = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        self._start_btn = QPushButton("▶ Iniciar depuración (F6)", self)
        self._start_btn.setToolTip(
            "Corre el archivo actual bajo el depurador (debugpy), respetando "
            "los breakpoints que hayas puesto haciendo clic en el margen."
        )
        self._start_btn.clicked.connect(self._on_start_clicked)
        controls.addWidget(self._start_btn)

        self._continue_btn = QPushButton("▶▶ Continuar", self)
        self._continue_btn.clicked.connect(self._on_continue)
        controls.addWidget(self._continue_btn)

        self._step_over_btn = QPushButton("⤵ Step over", self)
        self._step_over_btn.setToolTip("Ejecuta esta línea entera y para en la siguiente, sin entrar a funciones.")
        self._step_over_btn.clicked.connect(self._on_step_over)
        controls.addWidget(self._step_over_btn)

        self._step_into_btn = QPushButton("⇲ Step into", self)
        self._step_into_btn.setToolTip("Si esta línea llama a una función, entra a depurarla paso a paso.")
        self._step_into_btn.clicked.connect(self._on_step_into)
        controls.addWidget(self._step_into_btn)

        self._step_out_btn = QPushButton("⇱ Step out", self)
        self._step_out_btn.setToolTip("Termina de correr la función actual y para al volver a quien la llamó.")
        self._step_out_btn.clicked.connect(self._on_step_out)
        controls.addWidget(self._step_out_btn)

        self._stop_btn = QPushButton("⏹ Detener", self)
        self._stop_btn.clicked.connect(self._on_stop)
        controls.addWidget(self._stop_btn)
        layout.addLayout(controls)

        self._status_label = QLabel("Sin depuración en curso.", self)
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        splitter = QSplitter(Qt.Vertical, self)

        stack_box = QWidget(self)
        stack_layout = QVBoxLayout(stack_box)
        stack_layout.setContentsMargins(0, 0, 0, 0)
        stack_layout.addWidget(QLabel("Pila de llamadas:"))
        self._stack_list = QListWidget(self)
        self._stack_list.itemClicked.connect(self._on_frame_selected)
        stack_layout.addWidget(self._stack_list)
        splitter.addWidget(stack_box)

        vars_box = QWidget(self)
        vars_layout = QVBoxLayout(vars_box)
        vars_layout.setContentsMargins(0, 0, 0, 0)
        vars_layout.addWidget(QLabel("Variables:"))
        self._vars_tree = QTreeWidget(self)
        self._vars_tree.setHeaderLabels(["Nombre", "Valor", "Tipo"])
        self._vars_tree.itemExpanded.connect(self._on_var_expanded)
        vars_layout.addWidget(self._vars_tree)
        splitter.addWidget(vars_box)

        console_box = QWidget(self)
        console_layout = QVBoxLayout(console_box)
        console_layout.setContentsMargins(0, 0, 0, 0)
        console_layout.addWidget(QLabel("Salida del programa:"))
        self._console = QTextEdit(self)
        self._console.setReadOnly(True)
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.TypeWriter)
        self._console.setFont(mono)
        console_layout.addWidget(self._console)
        splitter.addWidget(console_box)

        layout.addWidget(splitter, stretch=1)

        self.apply_theme(self._theme)
        self._set_running_controls_enabled(False)

    def apply_theme(self, theme):
        self._theme = theme
        fg = theme.get("editor_fg", "#F8F8F2")
        bg = theme.get("editor_bg", "#272822")
        self.setStyleSheet(f"QLabel {{ color: {fg}; }}")
        self._console.setStyleSheet(f"background-color: {bg}; color: {fg}; border: 1px solid #555;")

    # ------------------------------------------------------------------ #
    def _set_running_controls_enabled(self, enabled):
        for btn in (self._continue_btn, self._step_over_btn, self._step_into_btn,
                    self._step_out_btn, self._stop_btn):
            btn.setEnabled(enabled)
        self._start_btn.setEnabled(not enabled)

    def start_debugging(self, script_path, cwd, breakpoints_by_file):
        if self._session is not None:
            QMessageBox.information(
                self, "Depurador",
                "Ya hay una sesión de depuración en curso — detenela primero (⏹ Detener)."
            )
            return
        self._vars_tree.clear()
        self._stack_list.clear()
        self._console.clear()
        self._status_label.setText(f"Arrancando depuración de {script_path}...")

        session = PythonDebugSession()
        session.started.connect(self._on_started)
        session.stopped.connect(self._on_stopped)
        session.continued.connect(self._on_continued)
        session.output.connect(self._on_output)
        session.terminated.connect(self._on_terminated)
        session.exited.connect(self._on_exited)
        session.errorOccurred.connect(self._on_error)
        self._session = session
        ok = session.start(script_path, cwd=cwd, breakpoints=breakpoints_by_file)
        if not ok:
            self._session = None

    def notify_breakpoint_toggled(self, file_path, lines):
        """MainWindow llama esto cuando el usuario agrega/quita un
        breakpoint mientras ya hay una sesión corriendo."""
        if self._session is not None:
            self._session._breakpoints[file_path] = lines
            self._session.set_breakpoints_live(file_path, lines)

    # -- botones --------------------------------------------------------- #
    def _on_start_clicked(self):
        self.startRequested.emit()

    def _on_continue(self):
        if self._session:
            self._session.continue_()

    def _on_step_over(self):
        if self._session:
            self._session.step_over()

    def _on_step_into(self):
        if self._session:
            self._session.step_into()

    def _on_step_out(self):
        if self._session:
            self._session.step_out()

    def _on_stop(self):
        if self._session:
            self._session.stop()
            self._session = None
        self._status_label.setText("Depuración detenida.")
        self._set_running_controls_enabled(False)
        self.sessionStateChanged.emit(False)

    # -- eventos de la sesión --------------------------------------------- #
    def _on_started(self):
        self._status_label.setText("Depurando — corriendo...")
        self._set_running_controls_enabled(True)
        self.sessionStateChanged.emit(True)

    def _on_stopped(self, body):
        reason = body.get("reason", "")
        self._status_label.setText(f"Pausado ({reason}).")
        if self._session:
            self._session.stack_trace(self._on_stack_trace)

    def _on_stack_trace(self, frames):
        self._current_frames = frames
        self._stack_list.clear()
        for frame in frames:
            name = frame.get("name", "?")
            path = (frame.get("source") or {}).get("path", "")
            line = frame.get("line")
            item = QListWidgetItem(f"{name}  —  {path}:{line}")
            item.setData(Qt.UserRole, frame)
            self._stack_list.addItem(item)
        if frames:
            self._show_frame(frames[0])

    def _show_frame(self, frame):
        source = frame.get("source") or {}
        path = source.get("path")
        line = frame.get("line")
        if path and line:
            self.jumpToLineRequested.emit(path, line)
        self._vars_tree.clear()
        if self._session:
            self._session.scopes(frame["id"], self._on_scopes)

    def _on_frame_selected(self, item):
        frame = item.data(Qt.UserRole)
        if frame:
            self._show_frame(frame)

    def _on_scopes(self, scopes):
        self._vars_tree.clear()
        for scope in scopes:
            scope_item = QTreeWidgetItem([scope.get("name", "Scope"), "", ""])
            scope_item.setData(0, Qt.UserRole, scope.get("variablesReference"))
            self._vars_tree.addTopLevelItem(scope_item)
            if scope.get("variablesReference"):
                # Marcador "cargando..." hijo, para que aparezca la
                # flechita de expandir — se reemplaza al expandir
                # (ver _on_var_expanded) con las variables reales.
                placeholder = QTreeWidgetItem(["(cargando...)", "", ""])
                scope_item.addChild(placeholder)
            scope_item.setExpanded(True)
            if scope.get("variablesReference") and self._session:
                self._session.variables(
                    scope["variablesReference"],
                    lambda variables, item=scope_item: self._fill_variables(item, variables),
                )

    def _fill_variables(self, parent_item, variables):
        parent_item.takeChildren()
        for var in variables:
            child = QTreeWidgetItem([
                var.get("name", ""), var.get("value", ""), var.get("type", ""),
            ])
            var_ref = var.get("variablesReference") or 0
            child.setData(0, Qt.UserRole, var_ref)
            if var_ref:
                child.addChild(QTreeWidgetItem(["(cargando...)", "", ""]))
            parent_item.addChild(child)

    def _on_var_expanded(self, item):
        var_ref = item.data(0, Qt.UserRole)
        if not var_ref or not self._session:
            return
        # Si el único hijo es el placeholder "(cargando...)", pedir las
        # variables de verdad recién ahora (perezoso: no se piden árboles
        # enteros de golpe, solo lo que el usuario realmente despliega).
        if item.childCount() == 1 and item.child(0).text(0) == "(cargando...)":
            self._session.variables(
                var_ref, lambda variables, item=item: self._fill_variables(item, variables)
            )

    def _on_continued(self):
        self._status_label.setText("Depurando — corriendo...")
        self.jumpToLineRequested.emit("", -1)  # -1: "quitar la marca de línea actual"

    def _on_output(self, category, text):
        if category == "telemetry":
            return  # ruido interno de debugpy, no es salida real del programa
        cursor = self._console.textCursor()
        cursor.movePosition(QTextCursor.End)
        self._console.setTextCursor(cursor)
        self._console.insertPlainText(text)

    def _on_terminated(self):
        self._status_label.setText("El programa terminó — depuración finalizada.")
        self._set_running_controls_enabled(False)
        self._session = None
        self.sessionStateChanged.emit(False)
        self.jumpToLineRequested.emit("", -1)

    def _on_exited(self, code):
        self._console.append(f"\n(el programa terminó con código {code})")

    def _on_error(self, message):
        QMessageBox.warning(self, "Depurador", message)
        self._status_label.setText(message)
        self._set_running_controls_enabled(False)
        self._session = None
        self.sessionStateChanged.emit(False)

    def is_running(self):
        return self._session is not None
