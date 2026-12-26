"""
Panel 'Git' de Tyrannus: estado de archivos modificados, stage/unstage,
diff coloreado, commit, push/pull y cambio de rama — todo sobre el
repositorio Git de la carpeta de proyecto abierta (ver git_utils.py, que
hace el trabajo real corriendo el binario `git`).

Si la carpeta abierta no es un repositorio Git, el panel ofrece
inicializar uno ahí con un clic, en vez de mostrarse vacío sin explicar
nada.
"""
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
    QListWidgetItem, QTextEdit, QComboBox, QMessageBox, QInputDialog,
    QSplitter, QCheckBox,
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QColor, QTextCharFormat, QTextCursor

from . import git_utils as git


class _GitStatusWorker(QThread):
    """Corre `git branch`/`git status` (subprocess de verdad, ver
    git_utils.py) en un hilo aparte — antes refresh() los corría directo
    en el hilo principal, y como se llama SOLA cada vez que guardás un
    archivo o lo corrés con F5 (ver MainWindow._write_file), cada fork+
    exec del binario git (unos 40-100ms cada uno en un repo chico; más en
    uno grande o en un disco lento) se sentía como que la app se
    congelaba un instante en CADA guardado."""

    resultsReady = pyqtSignal(object, list, object, list, object)
    # repo_root (str o None), branches, current (str o None), entries, error (str o None)

    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self._project_root = project_root

    def run(self):
        repo_root = git.find_repo_root(self._project_root)
        if not repo_root:
            self.resultsReady.emit(None, [], None, [], None)
            return
        branches, current = git.list_branches(repo_root)
        try:
            entries = git.status(repo_root)
        except git.GitError as exc:
            self.resultsReady.emit(repo_root, branches, current, [], str(exc))
            return
        self.resultsReady.emit(repo_root, branches, current, entries, None)


def _colorize_diff(text_edit: QTextEdit, diff_text: str, theme: dict):
    """Pinta un diff unificado línea por línea: verde lo agregado ('+'),
    rojo lo quitado ('-'), gris las líneas de contexto/cabecera — igual
    de legible sin tocar el tema general del editor."""
    text_edit.clear()
    added = QColor(80, 220, 120)
    removed = QColor(240, 90, 90)
    header = QColor(theme.get("line_number_fg", "#75715E"))
    normal = QColor(theme.get("editor_fg", "#F8F8F2"))

    cursor = text_edit.textCursor()
    for line in diff_text.splitlines():
        fmt = QTextCharFormat()
        if line.startswith("+++") or line.startswith("---") or line.startswith("diff ") \
                or line.startswith("index ") or line.startswith("@@"):
            fmt.setForeground(header)
        elif line.startswith("+"):
            fmt.setForeground(added)
        elif line.startswith("-"):
            fmt.setForeground(removed)
        else:
            fmt.setForeground(normal)
        cursor.insertText(line + "\n", fmt)


class GitPanel(QWidget):
    # Pide a MainWindow que recargue del disco un archivo abierto (p. ej.
    # tras un pull que lo cambió) — lleva la ruta absoluta.
    fileChangedOnDisk = pyqtSignal(str)

    def __init__(self, parent=None, theme=None):
        super().__init__(parent)
        self._theme = theme or {}
        self._repo_root = None
        self._project_root = None
        self._selected_relpath = None

        # --- refresh() en segundo plano (ver _GitStatusWorker arriba) --- #
        self._refresh_worker = None
        # Si refresh() se vuelve a pedir mientras YA hay uno corriendo
        # (dos guardados seguidos, autoguardado justo encima de un Ctrl+S
        # manual, etc.), no se lanza un hilo encima del otro — alcanza
        # con recordar que hace falta un refresh más y lanzarlo apenas
        # termine el que está en curso (ver _on_refresh_worker_finished).
        self._refresh_pending = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # --- Encabezado: rama actual + selector + refrescar ------------ #
        header = QHBoxLayout()
        self._branch_label = QLabel("Sin repositorio Git")
        bold = QFont()
        bold.setBold(True)
        self._branch_label.setFont(bold)
        header.addWidget(self._branch_label, stretch=1)

        self._branch_combo = QComboBox(self)
        self._branch_combo.setToolTip("Cambiar de rama")
        self._branch_combo.activated.connect(self._on_branch_selected)
        header.addWidget(self._branch_combo)

        new_branch_btn = QPushButton("＋ Rama", self)
        new_branch_btn.setToolTip("Crear una rama nueva a partir de la actual")
        new_branch_btn.clicked.connect(self._create_branch)
        header.addWidget(new_branch_btn)

        refresh_btn = QPushButton("⟳", self)
        refresh_btn.setFixedWidth(32)
        refresh_btn.setToolTip("Refrescar estado de Git")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        # --- Mensaje "no es un repo Git" + botón de inicializar --------- #
        self._no_repo_label = QLabel(
            "Esta carpeta no es un repositorio Git todavía."
        )
        self._no_repo_label.setWordWrap(True)
        layout.addWidget(self._no_repo_label)
        self._init_repo_btn = QPushButton("Inicializar repositorio Git aquí", self)
        self._init_repo_btn.clicked.connect(self._init_repo)
        layout.addWidget(self._init_repo_btn)

        # --- Cuerpo principal (listas de archivos + diff) --------------- #
        self._body = QWidget(self)
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(6)

        body_layout.addWidget(QLabel("Preparados para commit (staged):"))
        self._staged_list = QListWidget(self)
        self._staged_list.setMaximumHeight(90)
        self._staged_list.itemClicked.connect(lambda it: self._show_diff(it, staged=True))
        body_layout.addWidget(self._staged_list)
        staged_btns = QHBoxLayout()
        unstage_btn = QPushButton("← Sacar del stage", self)
        unstage_btn.clicked.connect(self._unstage_selected)
        staged_btns.addWidget(unstage_btn)
        body_layout.addLayout(staged_btns)

        body_layout.addWidget(QLabel("Sin preparar (modificados / nuevos):"))
        self._unstaged_list = QListWidget(self)
        self._unstaged_list.setMaximumHeight(110)
        self._unstaged_list.itemClicked.connect(lambda it: self._show_diff(it, staged=False))
        body_layout.addWidget(self._unstaged_list)
        unstaged_btns = QHBoxLayout()
        stage_btn = QPushButton("Agregar al stage →", self)
        stage_btn.clicked.connect(self._stage_selected)
        unstaged_btns.addWidget(stage_btn)
        discard_btn = QPushButton("Descartar cambios", self)
        discard_btn.setToolTip("Vuelve el archivo a como está en el último commit — no se puede deshacer.")
        discard_btn.clicked.connect(self._discard_selected)
        unstaged_btns.addWidget(discard_btn)
        body_layout.addLayout(unstaged_btns)

        self._diff_view = QTextEdit(self)
        self._diff_view.setReadOnly(True)
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.TypeWriter)
        self._diff_view.setFont(mono)
        self._diff_view.setPlaceholderText("Elegí un archivo arriba para ver su diff...")
        body_layout.addWidget(self._diff_view, stretch=1)

        body_layout.addWidget(QLabel("Mensaje de commit:"))
        self._commit_msg = QTextEdit(self)
        self._commit_msg.setMaximumHeight(60)
        self._commit_msg.setPlaceholderText("Describe brevemente qué cambiaste...")
        body_layout.addWidget(self._commit_msg)

        action_btns = QHBoxLayout()
        self._commit_btn = QPushButton("✓ Commit", self)
        self._commit_btn.clicked.connect(self._do_commit)
        action_btns.addWidget(self._commit_btn)
        pull_btn = QPushButton("↓ Pull", self)
        pull_btn.clicked.connect(self._do_pull)
        action_btns.addWidget(pull_btn)
        push_btn = QPushButton("↑ Push", self)
        push_btn.clicked.connect(self._do_push)
        action_btns.addWidget(push_btn)
        body_layout.addLayout(action_btns)

        self._status_label = QLabel("", self)
        self._status_label.setWordWrap(True)
        body_layout.addWidget(self._status_label)

        layout.addWidget(self._body, stretch=1)

        self.apply_theme(self._theme)
        self._no_repo_label.setVisible(False)
        self._init_repo_btn.setVisible(False)
        self._body.setVisible(False)

    # ------------------------------------------------------------------ #
    def apply_theme(self, theme: dict):
        self._theme = theme
        fg = theme.get("editor_fg", "#F8F8F2")
        bg = theme.get("editor_bg", "#272822")
        accent = theme.get("terminal_input_fg", "#A6E22E")
        self.setStyleSheet(f"QLabel {{ color: {fg}; }}")
        self._diff_view.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid #555;"
        )
        self._branch_label.setStyleSheet(f"color: {accent};")

    def set_project_root(self, path):
        """Llamado por MainWindow cada vez que se abre un proyecto/carpeta
        distinta — vuelve a buscar si hay un repo Git ahí."""
        self._project_root = path
        self.refresh()

    # ------------------------------------------------------------------ #
    def refresh(self):
        """Dispara `git branch`/`git status` en segundo plano (ver
        _GitStatusWorker) y vuelve enseguida — se llama sola en cada
        guardado (MainWindow._write_file), así que NO puede bloquear la
        interfaz mientras corre el binario git de verdad."""
        if not self._project_root:
            return
        if self._refresh_worker is not None and self._refresh_worker.isRunning():
            self._refresh_pending = True
            return
        self._refresh_worker = _GitStatusWorker(self._project_root, self)
        self._refresh_worker.resultsReady.connect(self._apply_refresh_data)
        self._refresh_worker.finished.connect(self._on_refresh_worker_finished)
        self._refresh_worker.start()

    def _on_refresh_worker_finished(self):
        worker = self._refresh_worker
        self._refresh_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._refresh_pending:
            self._refresh_pending = False
            self.refresh()

    def _apply_refresh_data(self, repo_root, branches, current, entries, error):
        self._repo_root = repo_root
        if not repo_root:
            self._no_repo_label.setVisible(True)
            self._init_repo_btn.setVisible(True)
            self._body.setVisible(False)
            self._branch_label.setText("Sin repositorio Git")
            self._branch_combo.clear()
            return

        self._no_repo_label.setVisible(False)
        self._init_repo_btn.setVisible(False)
        self._body.setVisible(True)

        self._branch_label.setText(f"Rama: {current or '(desconocida)'}")
        self._branch_combo.blockSignals(True)
        self._branch_combo.clear()
        self._branch_combo.addItems(branches)
        if current in branches:
            self._branch_combo.setCurrentIndex(branches.index(current))
        self._branch_combo.blockSignals(False)

        if error is not None:
            self._status_label.setText(error)
            return

        self._staged_list.clear()
        self._unstaged_list.clear()
        for entry in entries:
            path = entry["path"]
            if entry["staged_code"]:
                label = f"[{git.STATUS_CODE_LABELS.get(entry['staged_code'], entry['staged_code'])}] {path}"
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, path)
                self._staged_list.addItem(item)
            if entry["unstaged_code"]:
                label = f"[{git.STATUS_CODE_LABELS.get(entry['unstaged_code'], entry['unstaged_code'])}] {path}"
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, path)
                self._unstaged_list.addItem(item)

        if not entries:
            self._status_label.setText("No hay cambios pendientes — todo está commiteado.")
        else:
            self._status_label.setText(
                f"{len(entries)} archivo(s) con cambios."
            )

    # ------------------------------------------------------------------ #
    def _init_repo(self):
        try:
            git.init_repo(self._project_root)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
            return
        self.refresh()

    def _on_branch_selected(self, index):
        branch_name = self._branch_combo.itemText(index)
        try:
            git.checkout_branch(self._repo_root, branch_name)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
        self.refresh()

    def _create_branch(self):
        name, ok = QInputDialog.getText(self, "Nueva rama", "Nombre de la rama:")
        if not ok or not name.strip():
            return
        try:
            git.create_branch(self._repo_root, name.strip())
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
        self.refresh()

    def _show_diff(self, item, staged):
        relpath = item.data(Qt.UserRole)
        self._selected_relpath = relpath
        try:
            diff_text = git.diff_file(self._repo_root, relpath, staged=staged)
        except git.GitError as exc:
            self._diff_view.setPlainText(str(exc))
            return
        if not diff_text.strip():
            self._diff_view.setPlainText(
                "(sin diff de texto — puede ser un archivo nuevo sin contenido "
                "previo, binario, o recién agregado)"
            )
            return
        _colorize_diff(self._diff_view, diff_text, self._theme)

    def _selected_paths(self, list_widget):
        items = list_widget.selectedItems() or [
            list_widget.item(i) for i in range(list_widget.count())
        ]
        return [it.data(Qt.UserRole) for it in items]

    def _stage_selected(self):
        paths = self._selected_paths(self._unstaged_list)
        if not paths:
            return
        try:
            git.stage_files(self._repo_root, paths)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
        self.refresh()

    def _unstage_selected(self):
        paths = self._selected_paths(self._staged_list)
        if not paths:
            return
        try:
            git.unstage_files(self._repo_root, paths)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
        self.refresh()

    def _discard_selected(self):
        paths = [it.data(Qt.UserRole) for it in self._unstaged_list.selectedItems()]
        if not paths:
            return
        resp = QMessageBox.question(
            self, "Descartar cambios",
            "Esto vuelve " + ", ".join(paths) + " a como está en el último "
            "commit. No se puede deshacer. ¿Continuar?",
        )
        if resp != QMessageBox.Yes:
            return
        try:
            git.discard_changes(self._repo_root, paths)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
        self.refresh()
        for relpath in paths:
            self.fileChangedOnDisk.emit(f"{self._repo_root}/{relpath}")

    def _do_commit(self):
        message = self._commit_msg.toPlainText().strip()
        try:
            result = git.commit(self._repo_root, message)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
            return
        self._commit_msg.clear()
        self._status_label.setText(result or "Commit realizado.")
        self.refresh()

    def _do_push(self):
        self._status_label.setText("Haciendo push...")
        try:
            result = git.push(self._repo_root)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
            return
        self._status_label.setText(result or "Push realizado.")

    def _do_pull(self):
        self._status_label.setText("Haciendo pull...")
        try:
            result = git.pull(self._repo_root)
        except git.GitError as exc:
            QMessageBox.warning(self, "Git", str(exc))
            return
        self._status_label.setText(result or "Pull realizado.")
        self.refresh()
