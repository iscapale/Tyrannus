"""Búsqueda (y reemplazo) global de texto en todos los archivos del
proyecto abierto (tipo Ctrl+Shift+F de VSCode/Sublime), con resultados
en vivo, soporte de expresión regular, y reemplazo masivo."""
import os
import re

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QLabel, QCheckBox, QPushButton, QMessageBox,
)
from PyQt5.QtCore import Qt, pyqtSignal

_IGNORED_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", ".idea"}
_TEXT_EXTS = {
    ".py", ".pyw", ".js", ".ts", ".html", ".css", ".sh", ".rs", ".md", ".txt",
    ".json", ".yml", ".yaml", ".c", ".cpp", ".h", ".java", ".go", ".cfg", ".ini",
}
_MAX_FILE_SIZE = 2_000_000
_MAX_RESULTS = 500


class GlobalSearchDialog(QDialog):
    # Lleva la lista de rutas absolutas de archivos que un "Reemplazar
    # todo" acaba de modificar en disco — MainWindow la usa para
    # recargar cualquier pestaña abierta de esos archivos (ver
    # main_window.py: show_global_search / _reload_if_open).
    filesChanged = pyqtSignal(list)

    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.project_root = project_root
        self.chosen = None  # (ruta_completa, numero_de_linea)
        self._last_matches = []  # [(full_path, lineno, line_text)], de la última búsqueda

        self.setWindowTitle("Buscar y reemplazar en el proyecto")
        self.resize(760, 520)

        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        self.input = QLineEdit(self)
        self.input.setPlaceholderText("Texto (o expresión regular) a buscar en todo el proyecto...")
        self.input.returnPressed.connect(self._search)
        search_row.addWidget(self.input, stretch=1)
        search_btn = QPushButton("Buscar", self)
        search_btn.clicked.connect(self._search)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        options_row = QHBoxLayout()
        self.regex_checkbox = QCheckBox("Expresión regular (regex)", self)
        self.regex_checkbox.setToolTip(
            "Si lo activás, el texto de búsqueda se interpreta como una "
            "expresión regular de Python (re), no como texto literal."
        )
        options_row.addWidget(self.regex_checkbox)
        self.case_checkbox = QCheckBox("Distinguir mayúsculas/minúsculas", self)
        options_row.addWidget(self.case_checkbox)
        options_row.addStretch(1)
        layout.addLayout(options_row)

        replace_row = QHBoxLayout()
        self.replace_input = QLineEdit(self)
        self.replace_input.setPlaceholderText(
            "Reemplazar por... (con regex podés usar \\1, \\2 para grupos capturados)"
        )
        replace_row.addWidget(self.replace_input, stretch=1)
        self.replace_btn = QPushButton("Reemplazar todo", self)
        self.replace_btn.setToolTip(
            "Reemplaza TODAS las apariciones encontradas, en TODOS los archivos "
            "listados abajo, y guarda los cambios directamente en disco. "
            "No se puede deshacer — pedirá confirmación antes de aplicar."
        )
        self.replace_btn.clicked.connect(self._replace_all)
        replace_row.addWidget(self.replace_btn)
        layout.addLayout(replace_row)

        self.status = QLabel("Escribe y presiona Enter (o 'Buscar') para buscar.")
        self.status.setStyleSheet("color: #75715E;")
        layout.addWidget(self.status)

        self.results = QListWidget(self)
        self.results.itemActivated.connect(self._activate)
        layout.addWidget(self.results)

    # ------------------------------------------------------------------ #
    def _compile_matcher(self):
        """Devuelve un objeto con método .search(line) y, si es regex,
        también sirve para hacer el reemplazo (re.sub) — o None si el
        patrón regex no compila (se avisa al usuario en vez de reventar)."""
        query = self.input.text()
        if not query:
            return None
        flags = 0 if self.case_checkbox.isChecked() else re.IGNORECASE
        if self.regex_checkbox.isChecked():
            try:
                return re.compile(query, flags)
            except re.error as exc:
                QMessageBox.warning(self, "Expresión regular inválida", str(exc))
                return None
        return re.compile(re.escape(query), flags)

    def _search(self):
        pattern = self._compile_matcher()
        self.results.clear()
        self._last_matches = []
        if pattern is None:
            if self.input.text().strip():
                return  # ya se avisó el error de regex arriba
            self.status.setText("Escribe algo para buscar.")
            return
        if not self.project_root or not os.path.isdir(self.project_root):
            self.status.setText("No hay una carpeta de proyecto abierta.")
            return

        count = 0
        for dirpath, dirnames, filenames in os.walk(self.project_root):
            dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
            for name in filenames:
                if os.path.splitext(name)[1].lower() not in _TEXT_EXTS:
                    continue
                full_path = os.path.join(dirpath, name)
                try:
                    if os.path.getsize(full_path) > _MAX_FILE_SIZE:
                        continue
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as fh:
                        for lineno, line in enumerate(fh, start=1):
                            if pattern.search(line):
                                rel_path = os.path.relpath(full_path, self.project_root)
                                label = f"{rel_path}:{lineno}:  {line.strip()[:120]}"
                                item = QListWidgetItem(label)
                                item.setData(Qt.UserRole, (full_path, lineno))
                                self.results.addItem(item)
                                self._last_matches.append((full_path, lineno, line))
                                count += 1
                                if count >= _MAX_RESULTS:
                                    self.status.setText(
                                        f"{count}+ resultados (mostrando los primeros "
                                        f"{_MAX_RESULTS} — afiná la búsqueda para ver el resto)"
                                    )
                                    return
                except OSError:
                    continue
        self.status.setText(f"{count} resultado(s)" if count else "Sin resultados.")

    def _replace_all(self):
        if not self._last_matches:
            QMessageBox.information(
                self, "Reemplazar todo", "Primero buscá algo — no hay resultados para reemplazar."
            )
            return
        pattern = self._compile_matcher()
        if pattern is None:
            return
        replacement = self.replace_input.text()
        files_to_lines = {}
        for full_path, lineno, _line in self._last_matches:
            files_to_lines.setdefault(full_path, set()).add(lineno)
        total_files = len(files_to_lines)
        total_matches = len(self._last_matches)

        resp = QMessageBox.question(
            self, "Reemplazar todo",
            f"Esto va a reemplazar {total_matches} aparición(es) en {total_files} "
            f"archivo(s), y guarda los cambios directamente en disco (no se puede "
            f"deshacer desde acá — si alguno está abierto en una pestaña con cambios "
            f"sin guardar, esos cambios del editor se van a perder al recargarlo).\n\n"
            f"¿Continuar?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return

        changed_files = []
        errors = []
        for full_path, target_lines in files_to_lines.items():
            try:
                with open(full_path, "r", encoding="utf-8", errors="ignore") as fh:
                    lines = fh.readlines()
                changed = False
                for idx in target_lines:
                    if 1 <= idx <= len(lines) and pattern.search(lines[idx - 1]):
                        lines[idx - 1] = pattern.sub(replacement, lines[idx - 1])
                        changed = True
                if changed:
                    with open(full_path, "w", encoding="utf-8") as fh:
                        fh.writelines(lines)
                    changed_files.append(full_path)
            except OSError as exc:
                errors.append(f"{full_path}: {exc}")

        self.status.setText(
            f"Reemplazado en {len(changed_files)} archivo(s)."
            + (f" ({len(errors)} error(es), ver consola)" if errors else "")
        )
        for err in errors:
            print("search_dialog: error al reemplazar en", err)
        if changed_files:
            self.filesChanged.emit(changed_files)
        self._search()  # refresca resultados (deberían quedar en 0 si el reemplazo sacó el patrón)

    def _activate(self, item):
        self.chosen = item.data(Qt.UserRole)
        self.accept()

    @staticmethod
    def run(parent, project_root, on_files_changed=None):
        dialog = GlobalSearchDialog(project_root, parent)
        if on_files_changed is not None:
            dialog.filesChanged.connect(on_files_changed)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.chosen
        return None
