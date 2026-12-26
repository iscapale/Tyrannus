"""Panel 'Dependencias' — ver/editar requirements.txt (pip) o
package.json (npm) del proyecto e instalar paquetes con un clic, sin
tener que abrir una terminal aparte."""
import shutil

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QLineEdit, QLabel, QTextEdit, QMessageBox, QComboBox,
)
from PyQt5.QtCore import Qt, QProcess
from PyQt5.QtGui import QTextCursor

from . import dependency_utils as du
from .runtime_python import system_python_bin


class DependencyPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._project_root = None
        self._manifests = []       # lo que devuelve detect_manifests()
        self._current_manifest = None
        self._process = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        top_row = QHBoxLayout()
        self.manifest_combo = QComboBox(self)
        self.manifest_combo.currentIndexChanged.connect(self._on_manifest_changed)
        top_row.addWidget(self.manifest_combo, stretch=1)
        self.refresh_btn = QPushButton("⟳", self)
        self.refresh_btn.setToolTip("Volver a leer el archivo de dependencias")
        self.refresh_btn.setFixedWidth(28)
        self.refresh_btn.clicked.connect(self.refresh)
        top_row.addWidget(self.refresh_btn)
        layout.addLayout(top_row)

        self.list = QListWidget(self)
        layout.addWidget(self.list, stretch=1)

        remove_row = QHBoxLayout()
        self.remove_btn = QPushButton("Quitar seleccionado", self)
        self.remove_btn.clicked.connect(self._remove_selected)
        remove_row.addWidget(self.remove_btn)
        remove_row.addStretch(1)
        layout.addLayout(remove_row)

        add_row = QHBoxLayout()
        self.add_input = QLineEdit(self)
        self.add_input.setPlaceholderText("nombre_del_paquete[==versión] (ej: requests>=2.0 o axios@^1.6.0)")
        self.add_input.returnPressed.connect(self._add_package)
        add_row.addWidget(self.add_input, stretch=1)
        self.add_btn = QPushButton("+ Agregar", self)
        self.add_btn.clicked.connect(self._add_package)
        add_row.addWidget(self.add_btn)
        layout.addLayout(add_row)

        install_row = QHBoxLayout()
        self.install_all_btn = QPushButton("⬇ Instalar todas las dependencias", self)
        self.install_all_btn.clicked.connect(self._install_all)
        install_row.addWidget(self.install_all_btn)
        install_row.addStretch(1)
        layout.addLayout(install_row)

        self.console = QTextEdit(self)
        self.console.setReadOnly(True)
        self.console.setPlaceholderText("La salida de pip/npm aparece acá mientras instala...")
        self.console.setFixedHeight(120)
        layout.addWidget(self.console)

    # ------------------------------------------------------------------ #
    def set_project_root(self, project_root):
        self._project_root = project_root
        self.refresh()

    def refresh(self):
        self._manifests = du.detect_manifests(self._project_root) if self._project_root else []
        self.manifest_combo.blockSignals(True)
        self.manifest_combo.clear()
        for manifest in self._manifests:
            label = "requirements.txt (pip)" if manifest["kind"] == "pip" else "package.json (npm)"
            self.manifest_combo.addItem(label)
        self.manifest_combo.blockSignals(False)
        if self._manifests:
            self.manifest_combo.setCurrentIndex(0)
            self._on_manifest_changed(0)
        else:
            self._current_manifest = None
            self.list.clear()
            self.list.addItem("(No se encontró requirements.txt ni package.json en esta carpeta)")

    def _on_manifest_changed(self, index):
        if not (0 <= index < len(self._manifests)):
            return
        self._current_manifest = self._manifests[index]
        self._reload_list()

    def _reload_list(self):
        self.list.clear()
        if self._current_manifest is None:
            return
        if self._current_manifest["kind"] == "pip":
            entries = du.parse_requirements(self._current_manifest["path"])
        else:
            entries = du.parse_package_json(self._current_manifest["path"])
        if not entries:
            self.list.addItem("(sin dependencias declaradas)")
            return
        for entry in entries:
            item = QListWidgetItem(entry["spec"])
            item.setData(Qt.UserRole, entry)
            self.list.addItem(item)

    # ------------------------------------------------------------------ #
    def _remove_selected(self):
        item = self.list.currentItem()
        if item is None or self._current_manifest is None:
            return
        entry = item.data(Qt.UserRole)
        if entry is None:
            return
        if self._current_manifest["kind"] == "pip":
            du.remove_requirement(self._current_manifest["path"], entry["line_index"])
        else:
            du.remove_package_json_dependency(
                self._current_manifest["path"], entry["name"], entry["section"]
            )
        self._reload_list()

    def _add_package(self):
        text = self.add_input.text().strip()
        if not text or self._current_manifest is None:
            return
        self.add_input.clear()
        if self._current_manifest["kind"] == "pip":
            du.add_requirement(self._current_manifest["path"], text)
            self._reload_list()
            self._run_command(
                [system_python_bin(), "-m", "pip", "install", text],
                f"Instalando '{text}' con pip...",
            )
        else:
            if "@" in text and not text.startswith("@"):
                name, version = text.rsplit("@", 1)
            else:
                name, version = text, "latest"
            du.add_package_json_dependency(self._current_manifest["path"], name, version)
            self._reload_list()
            npm_bin = shutil.which("npm")
            if npm_bin:
                self._run_command([npm_bin, "install", f"{name}@{version}"], f"Instalando '{name}' con npm...")
            else:
                self.console.setPlainText(
                    "Se agregó al package.json, pero no se encontró 'npm' instalado "
                    "para instalarlo automáticamente."
                )

    def _install_all(self):
        if self._current_manifest is None:
            return
        if self._current_manifest["kind"] == "pip":
            self._run_command(
                [system_python_bin(), "-m", "pip", "install", "-r", self._current_manifest["path"]],
                "Instalando todo requirements.txt con pip...",
            )
        else:
            npm_bin = shutil.which("npm")
            if not npm_bin:
                QMessageBox.warning(self, "npm no encontrado", "No se encontró 'npm' instalado en el sistema.")
                return
            self._run_command([npm_bin, "install"], "Instalando todo package.json con npm...", cwd=self._project_root)

    def _run_command(self, args, status_text, cwd=None):
        if self._process is not None and self._process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "Ya hay una instalación en curso", "Esperá a que termine la instalación actual.")
            return
        self.console.setPlainText(status_text + "\n")
        self.install_all_btn.setEnabled(False)
        self.add_btn.setEnabled(False)
        self._process = QProcess(self)
        if cwd:
            self._process.setWorkingDirectory(cwd)
        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_process_finished)
        self._process.start(args[0], args[1:])

    def _on_stdout(self):
        text = bytes(self._process.readAllStandardOutput()).decode("utf-8", "ignore")
        self._append_console(text)

    def _on_stderr(self):
        text = bytes(self._process.readAllStandardError()).decode("utf-8", "ignore")
        self._append_console(text)

    def _append_console(self, text):
        cursor = self.console.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        self.console.setTextCursor(cursor)

    def _on_process_finished(self, exit_code, _exit_status):
        self._append_console(f"\n(proceso terminado, código de salida {exit_code})\n")
        self.install_all_btn.setEnabled(True)
        self.add_btn.setEnabled(True)

    def apply_theme(self, theme):
        bg = theme.get("panel_bg", theme.get("bg", "#1e1e1e"))
        fg = theme.get("panel_fg", theme.get("fg", "#dddddd"))
        self.setStyleSheet(
            f"QWidget {{ background-color: {bg}; color: {fg}; }}"
            f"QListWidget {{ background-color: {bg}; color: {fg}; }}"
            f"QTextEdit {{ background-color: {bg}; color: {fg}; }}"
        )
