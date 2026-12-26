import ast
import os

from PyQt5.QtWidgets import (
    QMainWindow, QTabWidget, QFileSystemModel, QTreeView, QDockWidget,
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QLabel,
    QFileDialog, QMessageBox, QAction, QAbstractItemView, QInputDialog,
    QTableWidget, QTableWidgetItem, QHeaderView, QToolButton, QApplication,
    QToolBar,
)
from PyQt5.QtCore import Qt, QTimer, QThread, QEventLoop, pyqtSignal
from PyQt5.QtGui import QIcon, QKeySequence, QTextCursor

from .editor_widget import CodeEditor
from .terminal_widget import TerminalWidget

from .command_palette import show_command_palette, show_quick_open
from .search_dialog import GlobalSearchDialog
from .semantic_search_dialog import SemanticSearchDialog
from .formatter import format_code
from .run_commands import build_run_command, RUN_LANGUAGE_NAMES
from .flowchart_generic import GENERIC_FLOWCHART_EXTS
from .copilot_panel import CopilotPanel
from . import ai_settings
from .flowchart_panel import FlowchartPanel
from .history_dialog import VersionHistoryDialog
from .timeline_panel import TimelinePanel
from .project_map_panel import ProjectMapPanel
from .comments_panel import CommentsPanel
from .git_panel import GitPanel
from . import git_utils
from .debug_panel import DebugPanel
from .outline_panel import OutlinePanel
from . import outline
from .test_panel import TestPanel
from .dependency_panel import DependencyPanel
from .new_project_dialog import NewProjectDialog
from .doc_generator import DocGenWorker
from . import nl2bash
from . import theme_manager
from . import history
from . import session_manager
from . import code_comments
from . import shortcuts
from . import collab


class _TabRenameLineEdit(QLineEdit):
    """QLineEdit pequeño que se superpone encima de una pestaña para
    renombrarla en línea. Escape cancela sin aplicar el cambio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancelled = False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.cancelled = True
            self.clearFocus()
            return
        super().keyPressEvent(event)

AUTOSAVE_INTERVAL_MS = 60_000

# Por encima de este tamaño, un archivo se considera "grande": se lee en
# un hilo aparte (ver _FileReadWorker/_read_file_responsively) y se abre
# SIN resaltado de sintaxis de Pygments (ver CodeEditor(large_file=...)
# en editor_widget.py) — tokenizar línea por línea con Pygments un
# archivo de, digamos, decenas de miles de líneas, de una sola vez
# (QSyntaxHighlighter.rehighlight corre TODO el documento al abrirlo),
# es lo que de verdad se siente como que la app "se cuelga" al abrir un
# archivo pesado — no tanto la lectura del disco en sí.
_LARGE_FILE_THRESHOLD_BYTES = 2 * 1024 * 1024  # 2 MB


class _FileReadWorker(QThread):
    """Lee un archivo de texto en un hilo aparte — usado por
    _read_file_responsively para no bloquear la interfaz leyendo un
    archivo grande del disco (sobre todo si está en un disco lento o de
    red)."""

    resultsReady = pyqtSignal(object, object)  # contenido (str o None), error (str o None)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self._path = path

    def run(self):
        try:
            with open(self._path, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
        except Exception as exc:
            self.resultsReady.emit(None, str(exc))
            return
        self.resultsReady.emit(content, None)


class _OutlineWorker(QThread):
    """Arma el árbol de símbolos (ast.parse + recorrido, ver outline.py)
    en un hilo aparte — _refresh_outline() se llama en CADA cambio de
    pestaña (y con debounce mientras escribís), y antes lo hacía directo
    en el hilo principal: en un archivo de varias decenas de miles de
    líneas eso solo (sin contar el de refresh_function_list, ver más
    abajo) tardaba más de 2 segundos, sentido como que la app se
    trababa al simplemente cambiar de pestaña."""

    resultsReady = pyqtSignal(list, object, str)  # árbol, editor, código analizado

    def __init__(self, code, ext, editor, parent=None):
        super().__init__(parent)
        self._code = code
        self._ext = ext
        self.editor = editor

    def run(self):
        tree = outline.extract_outline(self._code, self._ext)
        self.resultsReady.emit(tree, self.editor, self._code)


class NL2BashPanel(QWidget):
    """Panel para traducir instrucciones en lenguaje natural a comandos Linux."""

    def __init__(self, terminal: TerminalWidget, parent=None):
        super().__init__(parent)
        self.terminal = terminal
        self._last_command = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        layout.addWidget(QLabel("Describe lo que quieres hacer (en español):"))

        self.input = QLineEdit(self)
        self.input.setPlaceholderText(
            "Ej: busca el archivo llamado notas.txt"
        )
        self.input.returnPressed.connect(self._translate)
        layout.addWidget(self.input)

        buttons_row = QHBoxLayout()
        translate_btn = QPushButton("Traducir")
        translate_btn.clicked.connect(self._translate)
        buttons_row.addWidget(translate_btn)

        # Tyrannus ya no tiene una terminal propia donde "simplemente
        # ejecutar" sería seguro de forma automática: un comando traducido
        # por reglas/IA puede equivocarse, así que en vez de auto-
        # ejecutarlo, este botón lo copia al portapapeles para que lo
        # revises y lo pegues vos mismo en una terminal real.
        self.run_btn = QPushButton("Copiar comando")
        self.run_btn.setEnabled(False)
        self.run_btn.clicked.connect(self._copy_command)
        buttons_row.addWidget(self.run_btn)

        self.open_terminal_btn = QPushButton("Abrir terminal del sistema")
        self.open_terminal_btn.clicked.connect(
            lambda: self.terminal._open_system_terminal()
        )
        buttons_row.addWidget(self.open_terminal_btn)
        layout.addLayout(buttons_row)

        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet("color: #A6E22E; font-family: monospace; padding-top: 6px;")
        layout.addWidget(self.result_label)

        note = QLabel(
            "Nota: sin configurar ANTHROPIC_API_KEY se usan reglas offline que "
            "cubren los comandos más comunes. Siempre revisa el comando antes "
            "de ejecutarlo."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #75715E; font-size: 10px; padding-top: 10px;")
        layout.addWidget(note)
        layout.addStretch()

    def _translate(self):
        instruction = self.input.text().strip()
        if not instruction:
            return
        command, source = nl2bash.translate(instruction)
        if command is None:
            self.result_label.setText(
                "No reconocí esa instrucción con las reglas offline.\n"
                "Prueba reformularla, o configura una API de IA para traducción "
                "más flexible."
            )
            self.run_btn.setEnabled(False)
            self._last_command = None
            return
        fuente = "IA" if source == "ia" else "reglas offline"
        self.result_label.setText(f"$ {command}\n(traducido con {fuente})")
        self._last_command = command
        self.run_btn.setEnabled(True)

    def _copy_command(self):
        if not self._last_command:
            return
        QApplication.clipboard().setText(self._last_command)
        self.result_label.setText(
            f"$ {self._last_command}\n"
            "(copiado al portapapeles — pégalo con Ctrl+Shift+V en una "
            "terminal del sistema para revisarlo y ejecutarlo)"
        )


class MainWindow(QMainWindow):
    def __init__(self, start_dir=None):
        super().__init__()
        self.setWindowTitle("Tyrannus Code Editor")
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "codeditor", "assets", "icon.png")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1300, 850)

        # Si no te pasaron una carpeta explícita (por línea de comandos, o
        # porque quien crea esta ventana ya decidió una), se recuerda la
        # última carpeta de proyecto que tenías abierta al cerrar
        # Tyrannus — así el explorador de archivos se queda donde lo
        # dejaste, y solo cambia cuando TÚ eliges otra con "Abrir
        # carpeta..." (ver open_folder_dialog, que también actualiza lo
        # que se recuerda aquí).
        self._start_dir = start_dir or session_manager.load_start_dir() or os.getcwd()

        self._theme_name = theme_manager.load_theme_name()
        self._theme = theme_manager.get_theme(self._theme_name)
        ai_settings.apply_provider_keys_to_environment()
        self._font_family = theme_manager.load_font_family()
        self._font_size = theme_manager.load_font_size()

        self._problems_by_editor = {}  # id(editor) -> (editor, [problemas])

        # --- Outline en segundo plano (ver _OutlineWorker arriba) ------- #
        self._outline_worker = None
        self._outline_pending = False

        # --- Modo colaborativo simple (sin servidor, ver collab.py) ---
        self._collab_user, self._collab_host, self._collab_pid = collab.current_identity()
        self._collab_active_rel_path = None  # archivo con presencia escrita ahora mismo

        self._build_sidebar()
        self._build_tabs()
        # El widget de la Terminal se crea ya acá (el panel de Lenguaje
        # natural lo necesita), pero su QDockWidget se arma y se ubica
        # recién en _build_terminal_dock, DESPUÉS de _build_nl2bash_dock
        # — tiene que existir primero el dock bajo el que se va a
        # encajar (ver _build_terminal_dock).
        self.terminal = TerminalWidget(theme=self._theme)
        # Que la terminal abra desde el principio en la carpeta del
        # proyecto (no en la carpeta desde la que se haya lanzado Tyrannus,
        # que puede ser otra distinta) — luego se va actualizando sola al
        # abrir un archivo o cambiar de pestaña (ver open_path,
        # _on_current_tab_changed) y al abrir otra carpeta de proyecto
        # (ver open_folder_dialog).
        self.terminal._cwd = self._start_dir
        self._build_nl2bash_dock()
        self._build_terminal_dock()
        self._build_problems_dock()
        self._build_flowchart_dock()
        self._build_timeline_dock()
        self._build_project_map_dock()
        self._build_comments_dock()
        self._build_git_dock()
        self._build_debug_dock()
        self._build_outline_dock()
        self._build_test_dock()
        self._build_dependency_dock()
        self._build_copilot_dock()
        self._set_default_active_docks()
        self.project_map_panel.set_project_root(self._start_dir)
        # El Mapa del proyecto analiza con AST los imports de TODO el
        # proyecto para armar el grafo — en proyectos grandes eso no es
        # instantáneo, y antes se hacía SIEMPRE al arrancar Tyrannus
        # aunque el panel ni se llegara a mirar (no es uno de los que
        # quedan al frente por defecto, ver _set_default_active_docks).
        # Ahora se difiere: se arma recién la primera vez que esa pestaña
        # realmente se trae al frente (ver _ensure_project_map_built),
        # así ese costo no demora el arranque de quien nunca la usa.
        self._project_map_built = False
        self.project_map_dock.visibilityChanged.connect(self._ensure_project_map_built)
        self.git_panel.set_project_root(self._start_dir)
        self.test_panel.set_project_root(self._start_dir)
        self.dependency_panel.set_project_root(self._start_dir)
        self._build_menu()
        self._build_toolbar()
        self._build_statusbar()

        self._apply_theme_everywhere()

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave_tick)
        self._autosave_timer.start()

        self._collab_timer = QTimer(self)
        self._collab_timer.setInterval(8000)
        self._collab_timer.timeout.connect(self._collab_tick)
        self._collab_timer.start()

        if not self._restore_session():
            self.new_file()

    def closeEvent(self, event):
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            if isinstance(editor, CodeEditor):
                editor.persist_comment_positions()
        self._collab_clear_presence()
        self._save_session()
        super().closeEvent(event)

    # ------------------------------------------------------------------ #
    # Sesión con memoria exacta: recordar archivos abiertos, posición del
    # cursor y del scroll de cada uno, y la pestaña activa.
    # ------------------------------------------------------------------ #
    def _save_session(self):
        files = []
        active_path = None
        current_index = self.tabs.currentIndex()
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            if not isinstance(editor, CodeEditor) or not editor.file_path:
                continue
            files.append({
                "path": editor.file_path,
                "cursor": editor.textCursor().position(),
                "h_scroll": editor.horizontalScrollBar().value(),
                "v_scroll": editor.verticalScrollBar().value(),
                "active": i == current_index,
            })
            if i == current_index:
                active_path = editor.file_path
        # Si ninguna pestaña con archivo era la activa (p. ej. la activa
        # era un "sin título"), no forzamos ninguna como activa.
        if active_path is None and files:
            files[-1]["active"] = True
        session_manager.save_session(self._start_dir, files)

    def _restore_session(self):
        """Reabre los archivos de la última sesión, exactamente en la
        posición de cursor y de scroll donde quedaron, y reactiva la
        pestaña que estaba activa. Devuelve True si se restauró algo."""
        state = session_manager.load_session()
        if not state or not state["files"]:
            return False

        active_index = None
        for entry in state["files"]:
            path = entry["path"]
            try:
                self.open_path(path)
            except Exception:
                continue
            editor = self.current_editor()
            if editor is None or editor.file_path != path:
                continue

            cursor = editor.textCursor()
            position = max(0, min(int(entry.get("cursor", 0)), len(editor.toPlainText())))
            cursor.setPosition(position)
            editor.setTextCursor(cursor)

            h_scroll = int(entry.get("h_scroll", 0))
            v_scroll = int(entry.get("v_scroll", 0))
            # Restauramos el scroll en el siguiente ciclo de eventos: justo
            # después de abrir el archivo, el layout todavía no terminó de
            # acomodarse y setTextCursor puede centrar la vista, pisando
            # estos valores si los aplicamos de inmediato.
            QTimer.singleShot(0, lambda ed=editor, h=h_scroll, v=v_scroll: (
                ed.horizontalScrollBar().setValue(h),
                ed.verticalScrollBar().setValue(v),
            ))

            if entry.get("active"):
                active_index = self.tabs.indexOf(editor)

        if self.tabs.count() == 0:
            return False
        if active_index is not None:
            self.tabs.setCurrentIndex(active_index)
        else:
            self.tabs.setCurrentIndex(self.tabs.count() - 1)
        return True

    # ------------------------------------------------------------------ #
    # Construcción de la UI
    # ------------------------------------------------------------------ #
    def _build_sidebar(self):
        self.fs_model = QFileSystemModel()
        self.fs_model.setRootPath(self._start_dir)

        self.tree = QTreeView()
        self.tree.setModel(self.fs_model)
        self.tree.setRootIndex(self.fs_model.index(self._start_dir))
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.doubleClicked.connect(self._open_from_tree)
        # Renombrado en línea: doble clic en F2, o clic derecho (menú nativo
        # de edición del QTreeView ya soporta F2); habilitamos EditKeyPressed.
        self.tree.setEditTriggers(
            QAbstractItemView.EditKeyPressed | QAbstractItemView.SelectedClicked
        )
        self.fs_model.dataChanged.connect(self._on_tree_data_changed)
        self._pending_renames = {}  # índice persistente -> ruta vieja

        dock = QDockWidget("Explorador", self)
        dock.setWidget(self.tree)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self.sidebar_dock = dock

    def _build_tabs(self):
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)
        self.tabs.tabBarDoubleClicked.connect(self._start_tab_rename)

        # Botón "+" pegado a la derecha de las pestañas abiertas: crea un
        # archivo nuevo ("sin título") sin tener que ir al menú Archivo ni
        # usar un atajo de teclado — igual que el "+" de Chrome/VS Code.
        new_tab_button = QToolButton()
        new_tab_button.setText("+")
        new_tab_button.setToolTip("Nuevo archivo (Ctrl+N)")
        new_tab_button.setAutoRaise(True)
        new_tab_button.clicked.connect(self.new_file)
        self.tabs.setCornerWidget(new_tab_button, Qt.TopRightCorner)

        # Breadcrumbs ("archivo.py > ClaseX > metodo_y()") arriba del
        # editor — se actualiza solo al mover el cursor (ver
        # _update_breadcrumbs, conectado desde _new_editor) usando el
        # mismo árbol de símbolos que alimenta el panel "Outline" (ver
        # outline.py / outline_panel.py).
        central = QWidget(self)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.breadcrumb_label = QLabel("", central)
        self.breadcrumb_label.setContentsMargins(8, 3, 8, 3)
        central_layout.addWidget(self.breadcrumb_label)

        # Barra de aviso del "modo colaborativo simple" (ver collab.py):
        # avisa si otra persona tiene este mismo archivo abierto, o si
        # cambió en disco desde que se abrió acá — oculta la mayor parte
        # del tiempo (collab_tick la muestra/oculta sola).
        collab_row = QWidget(central)
        collab_layout = QHBoxLayout(collab_row)
        collab_layout.setContentsMargins(8, 2, 8, 2)
        self.collab_label = QLabel("", collab_row)
        self.collab_label.setWordWrap(True)
        collab_layout.addWidget(self.collab_label, stretch=1)
        self.collab_reload_btn = QPushButton("Recargar", collab_row)
        self.collab_reload_btn.clicked.connect(self.reload_current_file)
        self.collab_reload_btn.setVisible(False)
        collab_layout.addWidget(self.collab_reload_btn)
        collab_row.setVisible(False)
        self.collab_row = collab_row
        central_layout.addWidget(collab_row)

        central_layout.addWidget(self.tabs, stretch=1)
        self.setCentralWidget(central)

    def _build_terminal_dock(self):
        """La Terminal se ubica en la columna derecha, debajo del grupo de
        pestañas de Lenguaje natural/Diagrama/Mapa/Comentarios/Copiloto
        (self.nl2bash_dock, que ya debe existir — ver el orden de
        construcción en __init__) — ya no comparte con el editor de
        código una franja inferior de ancho completo, así que el editor
        recupera toda la altura de la ventana."""
        dock = QDockWidget("Terminal", self)
        dock.setWidget(self.terminal)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.splitDockWidget(self.nl2bash_dock, dock, Qt.Vertical)
        self.terminal_dock = dock
        # Altura inicial modesta para la Terminal dentro de esa columna —
        # el usuario puede arrastrar el separador para agrandarla si
        # quiere, pero por defecto no debe competir por espacio con el
        # Copiloto ni, sobre todo, con el editor de código. Pedirlo ahora
        # (antes de que la ventana se muestre) no lo respeta del todo —
        # Qt todavía no calculó el layout real —, así que se repite una
        # vez más, ya con la ventana mostrada.
        self.resizeDocks([dock], [170], Qt.Vertical)
        QTimer.singleShot(0, lambda: self.resizeDocks([dock], [170], Qt.Vertical))

    def _build_nl2bash_dock(self):
        self.nl2bash_panel = NL2BashPanel(self.terminal)
        dock = QDockWidget("Lenguaje natural → comando", self)
        dock.setWidget(self.nl2bash_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.nl2bash_dock = dock

    def _build_problems_dock(self):
        self.problems_table = QTableWidget(0, 3)
        self.problems_table.setHorizontalHeaderLabels(["Archivo", "Línea", "Mensaje"])
        self.problems_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.problems_table.verticalHeader().setVisible(False)
        self.problems_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.problems_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.problems_table.cellDoubleClicked.connect(self._jump_to_problem)

        dock = QDockWidget("Problemas", self)
        dock.setWidget(self.problems_table)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.tabifyDockWidget(self.terminal_dock, dock)
        self.problems_dock = dock

    def _build_flowchart_dock(self):
        self.flowchart_panel = FlowchartPanel()
        self.flowchart_panel.set_generate_callback(self._flowchart_source_code)
        dock = QDockWidget("Diagrama de flujo", self)
        dock.setWidget(self.flowchart_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.nl2bash_dock, dock)
        self.flowchart_dock = dock
        # El listado de funciones (combo del panel) se recalcula con
        # ast.parse + ast.walk sobre todo el archivo — carísimo en
        # archivos grandes. Si el dock está oculto (caso común, ver
        # _set_default_active_docks) no tiene sentido pagar ese costo en
        # cada cambio de pestaña; al mostrarlo por primera vez para esta
        # pestaña, se recalcula entonces.
        dock.visibilityChanged.connect(
            lambda visible: self._refresh_flowchart_functions() if visible else None
        )

    def _build_timeline_dock(self):
        self.timeline_panel = TimelinePanel()
        dock = QDockWidget("Línea de tiempo", self)
        dock.setWidget(self.timeline_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.tabifyDockWidget(self.terminal_dock, dock)
        self.timeline_dock = dock

    def _build_project_map_dock(self):
        self.project_map_panel = ProjectMapPanel()
        self.project_map_panel.fileActivated.connect(self._open_from_project_map)
        dock = QDockWidget("Mapa del proyecto", self)
        dock.setWidget(self.project_map_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.flowchart_dock, dock)
        self.project_map_dock = dock

    def _build_copilot_dock(self):
        self.copilot_panel = CopilotPanel()
        self.copilot_panel.set_source_callback(self._copilot_source_code)
        self.copilot_panel.set_apply_callback(self._copilot_apply_fix)
        dock = QDockWidget("Copiloto IA", self)
        dock.setWidget(self.copilot_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.nl2bash_dock, dock)
        self.copilot_dock = dock

    def _set_default_active_docks(self):
        """Al abrir Tyrannus, por defecto SOLO el Explorador queda visible.
        Todos los demás paneles (Lenguaje natural, Diagrama de flujo, Mapa
        del proyecto, Comentarios, Git, Depurador, Outline, Pruebas,
        Dependencias, Copiloto IA, Terminal, Problemas, Línea de tiempo)
        arrancan ocultos: eso le devuelve al editor de código toda la
        columna derecha y la franja inferior que antes ocupaban esos
        paneles (antes quedaban "al frente" el Copiloto y la Terminal,
        compitiendo por ancho/alto con el editor desde el primer
        segundo) — con la ventana recién abierta, el área de texto era
        angosta y el código se veía diminuto aunque el tamaño de letra
        fuera normal.

        Ningún panel se cierra ni se elimina de verdad: siguen existiendo
        como QDockWidget, solo ocultos (setVisible(False)). El usuario los
        vuelve a traer cuando los necesita, desde el menú Ver o la
        paleta de comandos (Ctrl+Shift+P → "Alternar ..."), y el código
        que los usa (ej. F5, Ctrl+Shift+T, el icono de comentario) ya los
        vuelve a mostrar solo con pedirlos (ver self.*_dock.show()/raise_()
        en run_current_file, _run_project_tests, _trigger_copilot,
        _reveal_comment, etc.) — esto no depende de que arranquen visibles.

        El Explorador (self.sidebar_dock) no está apilado con nada (vive
        solo en el panel izquierdo) y nunca se oculta acá."""
        for dock in (
            self.nl2bash_dock,
            self.flowchart_dock,
            self.project_map_dock,
            self.comments_dock,
            self.git_dock,
            self.debug_dock,
            self.outline_dock,
            self.test_dock,
            self.dependency_dock,
            self.copilot_dock,
            self.terminal_dock,
            self.problems_dock,
            self.timeline_dock,
        ):
            dock.setVisible(False)

    def _open_from_project_map(self, path):
        self.open_path(path)

    def _ensure_project_map_built(self, visible):
        """Conectado a project_map_dock.visibilityChanged: la primera
        vez que esa pestaña de verdad se trae al frente, construye el
        mapa (ver el comentario en __init__ sobre por qué se difiere)."""
        if visible and not self._project_map_built:
            self._project_map_built = True
            self.project_map_panel.regenerate()

    def _maybe_refresh_project_map(self, path):
        """Tras guardar un archivo .py (Guardar manual o autoguardado):
        regenera el Mapa del proyecto automáticamente si ese archivo está
        dentro de la carpeta de proyecto abierta, para que sus conexiones
        (imports) queden al día sin tener que presionar "⟳ Regenerar
        mapa" a mano. Se le pide que conserve el zoom/paneo actual
        (preserve_view=True) — a diferencia del botón manual, esta
        regeneración automática no debería sacarte del punto del mapa
        que estabas mirando."""
        if not path or not path.endswith(".py"):
            return
        if not self._start_dir or not os.path.isdir(self._start_dir):
            return
        try:
            project_root = os.path.abspath(self._start_dir)
            file_path = os.path.abspath(path)
            if os.path.commonpath([file_path, project_root]) != project_root:
                return  # el archivo guardado no pertenece al proyecto abierto
        except ValueError:
            return  # p. ej. rutas en distinta unidad en Windows: claramente fuera
        if not self._project_map_built:
            # Todavía nadie miró esa pestaña — se construirá sola, ya con
            # los datos al día, la primera vez que se la traiga al
            # frente (ver _ensure_project_map_built). Regenerar ahora
            # sería trabajo tirado si el usuario nunca llega a abrirla.
            return
        self.project_map_panel.regenerate(preserve_view=True)

    def _build_comments_dock(self):
        self.comments_panel = CommentsPanel()
        self.comments_panel.jumpRequested.connect(self._jump_to_comment)
        self.comments_panel.resolveRequested.connect(self._resolve_comment)
        self.comments_panel.editRequested.connect(self._edit_comment)
        dock = QDockWidget("Comentarios", self)
        dock.setWidget(self.comments_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.project_map_dock, dock)
        self.comments_dock = dock

    def _build_git_dock(self):
        self.git_panel = GitPanel(theme=self._theme)
        self.git_panel.fileChangedOnDisk.connect(self._reload_if_open)
        dock = QDockWidget("Git", self)
        dock.setWidget(self.git_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.comments_dock, dock)
        self.git_dock = dock

    def _reload_if_open(self, abs_path):
        """Si `abs_path` corresponde a una pestaña abierta (p. ej. tras un
        'Descartar cambios' o un pull de Git que lo cambió por fuera del
        editor), la recarga del disco para que no quede mostrando una
        versión vieja."""
        abs_path = os.path.normpath(abs_path)
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            if editor.file_path and os.path.normpath(editor.file_path) == abs_path:
                if self.tabs.currentWidget() is editor:
                    self.reload_current_file()
                else:
                    try:
                        with open(abs_path, "r", encoding="utf-8") as fh:
                            editor.setPlainText(fh.read())
                    except OSError:
                        pass

    def _build_debug_dock(self):
        self.debug_panel = DebugPanel(theme=self._theme)
        self.debug_panel.startRequested.connect(self._start_debugging)
        self.debug_panel.jumpToLineRequested.connect(self._debug_jump_to_line)
        dock = QDockWidget("Depurador", self)
        dock.setWidget(self.debug_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.git_dock, dock)
        self.debug_dock = dock

    def _toggle_minimap(self, checked):
        self._minimap_visible = checked
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_minimap_visible(checked)

    def _build_outline_dock(self):
        self.outline_panel = OutlinePanel(theme=self._theme)
        self.outline_panel.jumpRequested.connect(self._jump_to_outline_line)
        dock = QDockWidget("Outline", self)
        dock.setWidget(self.outline_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.debug_dock, dock)
        self.outline_dock = dock

    def _jump_to_outline_line(self, line_no):
        editor = self.current_editor()
        if editor is None:
            return
        cursor = editor.textCursor()
        block = editor.document().findBlockByNumber(max(0, line_no - 1))
        cursor.setPosition(block.position())
        editor.setTextCursor(cursor)
        editor.setFocus()
        editor.centerCursor()

    def _build_test_dock(self):
        self.test_panel = TestPanel()
        self.test_panel.jumpRequested.connect(self._jump_to_test_line)
        self.test_panel.set_current_file_getter(self._current_file_for_tests)
        dock = QDockWidget("Pruebas", self)
        dock.setWidget(self.test_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.outline_dock, dock)
        self.test_dock = dock

    def _current_file_for_tests(self):
        editor = self.current_editor()
        return editor.file_path if editor is not None else None

    def _jump_to_test_line(self, path, line_no):
        self.open_path(path)
        editor = self.current_editor()
        if editor is None:
            return
        cursor = editor.textCursor()
        block = editor.document().findBlockByNumber(max(0, line_no - 1))
        cursor.setPosition(block.position())
        editor.setTextCursor(cursor)
        editor.setFocus()
        editor.centerCursor()

    def _run_project_tests(self):
        if self.test_dock.isHidden():
            self.test_dock.show()
        self.test_dock.raise_()
        self.test_panel._run_all()

    def _run_current_file_tests(self):
        if self.test_dock.isHidden():
            self.test_dock.show()
        self.test_dock.raise_()
        self.test_panel._run_current_file()

    def _build_dependency_dock(self):
        self.dependency_panel = DependencyPanel()
        dock = QDockWidget("Dependencias", self)
        dock.setWidget(self.dependency_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.test_dock, dock)
        self.dependency_dock = dock

    def _start_debugging(self):
        """Arranca una sesión de depuración del archivo de la pestaña
        activa, juntando los breakpoints de TODAS las pestañas abiertas
        con archivo real en disco (no solo la actual) — así, si pusiste
        un breakpoint en un módulo que el script importa, también se
        respeta."""
        editor = self.current_editor()
        if editor is None or not editor.file_path:
            QMessageBox.information(
                self, "Depurador",
                "Primero guardá el archivo que querés depurar (necesita una "
                "ruta real en disco)."
            )
            return
        if not editor.file_path.endswith(".py"):
            QMessageBox.information(
                self, "Depurador",
                "Por ahora el depurador real solo está armado para Python "
                "(usa debugpy) — para otros lenguajes seguí usando F5."
            )
            return
        breakpoints_by_file = {}
        for i in range(self.tabs.count()):
            tab_editor = self.tabs.widget(i)
            if tab_editor.file_path and tab_editor._breakpoints:
                breakpoints_by_file[tab_editor.file_path] = sorted(tab_editor._breakpoints)
        cwd = os.path.dirname(editor.file_path) or self._start_dir
        self.debug_panel.start_debugging(editor.file_path, cwd, breakpoints_by_file)
        dock = self.debug_dock
        dock.setVisible(True)
        dock.raise_()

    def _debug_jump_to_line(self, path, line):
        """La sesión de depuración se pausó en `path:line` (o, si line es
        -1, dejó de estar pausada) — abre ese archivo si no está ya
        abierto, y marca/quita la flecha de línea actual en el margen."""
        if line == -1:
            for i in range(self.tabs.count()):
                self.tabs.widget(i).set_debug_current_line(None)
            return
        target_editor = None
        for i in range(self.tabs.count()):
            tab_editor = self.tabs.widget(i)
            if tab_editor.file_path and os.path.normpath(tab_editor.file_path) == os.path.normpath(path):
                target_editor = tab_editor
                self.tabs.setCurrentIndex(i)
                break
        if target_editor is None:
            self.open_path(path)
            target_editor = self.current_editor()
        for i in range(self.tabs.count()):
            ed = self.tabs.widget(i)
            if ed is not target_editor:
                ed.set_debug_current_line(None)
        if target_editor is not None:
            target_editor.set_debug_current_line(line)

    def _on_breakpoint_toggled(self, editor, line_no, added):
        """Un breakpoint se agregó/quitó en `editor` — si hay una sesión
        de depuración corriendo, se lo pasa de inmediato (no hace falta
        reiniciar la depuración para que un breakpoint nuevo cuente)."""
        if editor.file_path:
            self.debug_panel.notify_breakpoint_toggled(
                editor.file_path, sorted(editor._breakpoints)
            )

    def _run_or_continue(self):
        """F5 hace doble función, como en la mayoría de los editores con
        depurador: si hay una depuración pausada en un breakpoint, F5
        significa "continuar"; si no, significa "ejecutar" (sin
        depurador, F5 normal de toda la vida)."""
        if self.debug_panel.is_running():
            self.debug_panel._on_continue()
        else:
            self.run_current_file()

    def _toggle_breakpoint_at_cursor(self):
        editor = self.current_editor()
        if editor is None:
            return
        line_no = editor.textCursor().blockNumber() + 1
        editor.toggle_breakpoint(line_no)

    def _jump_to_comment(self, comment_id):
        editor = self.current_editor()
        if editor is not None and editor.goto_comment(comment_id):
            editor.setFocus()

    def _resolve_comment(self, comment_id):
        editor = self.current_editor()
        if editor is not None:
            editor.resolve_comment(comment_id)

    def _edit_comment(self, comment_id):
        editor = self.current_editor()
        if editor is not None:
            editor.prompt_edit_comment(comment_id)

    def _reveal_comment(self, comment_id):
        """Clic en el icono de comentario (viñeta) en el margen del
        editor: funciona como un interruptor para el panel 'Comentarios'
        (está tabificado con Mapa del proyecto, entre otros) — no mueve
        el cursor, porque ya estás viendo ese bloque de código.

        Si el panel NO se está viendo en este momento (está cerrado, o
        abierto pero tapado por otra pestaña tabificada), lo trae al
        frente y resalta ahí la tarjeta de este comentario. Si YA se
        está viendo, lo esconde — un segundo clic en el icono lo vuelve
        a traer."""
        dock = self.comments_dock
        # visibleRegion() vacío = o está cerrado, o está tabificado detrás
        # de otra pestaña (isVisible() por sí solo no distingue esto
        # último: Qt reporta True para TODAS las pestañas de un mismo
        # grupo tabificado, estén o no al frente).
        currently_shown = dock.isVisible() and not dock.visibleRegion().isEmpty()
        if currently_shown:
            dock.setVisible(False)
            return
        dock.setVisible(True)
        dock.raise_()
        self.comments_panel.scroll_to(comment_id)

    def _build_toolbar(self):
        """Barra de herramientas con los dos atajos de uso más frecuente
        a la vista — ejecutar y guardar —, sin tener que ir al menú ni
        acordarse de F5/Ctrl+S (que igual se pueden seguir usando, esto
        no los reemplaza)."""
        toolbar = QToolBar("Principal", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(toolbar)

        self.toolbar_run_action = QAction("▶  Ejecutar", self)
        self.toolbar_run_action.setToolTip(
            "Ejecuta el archivo actual en una terminal real del sistema (F5)."
        )
        self.toolbar_run_action.triggered.connect(self._run_or_continue)
        toolbar.addAction(self.toolbar_run_action)

        self.toolbar_save_action = QAction("💾  Guardar", self)
        self.toolbar_save_action.setToolTip("Guarda el archivo actual (Ctrl+S).")
        self.toolbar_save_action.triggered.connect(self.save_file)
        toolbar.addAction(self.toolbar_save_action)

    def _build_statusbar(self):
        bar = self.statusBar()
        self.status_language = QLabel("")
        self.status_position = QLabel("")
        bar.addPermanentWidget(self.status_language)
        bar.addPermanentWidget(self.status_position)
        bar.showMessage("Listo")

    def _build_menu(self):
        menu = self.menuBar()
        # Acciones con atajo reasignable desde Configuración → "Atajos de
        # teclado" — se guarda cada QAction acá por su id estable para
        # poder refrescarle el atajo en caliente (ver _apply_shortcuts).
        self._shortcut_actions = {}

        file_menu = menu.addMenu("&Archivo")

        new_action = QAction("Nuevo archivo", self)
        new_action.setShortcut(QKeySequence.New)
        new_action.triggered.connect(self.new_file)
        file_menu.addAction(new_action)

        new_in_project_action = QAction("Nuevo archivo en el proyecto...", self)
        new_in_project_action.setShortcut(QKeySequence(shortcuts.load_shortcut("new_in_project")))
        new_in_project_action.triggered.connect(self.create_file_in_project)
        file_menu.addAction(new_in_project_action)
        self._shortcut_actions["new_in_project"] = new_in_project_action

        open_action = QAction("Abrir archivo...", self)
        open_action.setShortcut(QKeySequence.Open)
        open_action.triggered.connect(self.open_file_dialog)
        file_menu.addAction(open_action)

        open_folder_action = QAction("Abrir carpeta/proyecto...", self)
        open_folder_action.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(open_folder_action)

        new_from_template_action = QAction("Nuevo proyecto desde plantilla...", self)
        new_from_template_action.setToolTip(
            "Genera la estructura inicial de un proyecto nuevo (Flask, Django, "
            "FastAPI, Node+Express, React, CLI de Python, ciencia de datos)."
        )
        new_from_template_action.triggered.connect(self.show_new_project_dialog)
        file_menu.addAction(new_from_template_action)

        file_menu.addSeparator()

        save_action = QAction("Guardar", self)
        save_action.setShortcut(QKeySequence.Save)
        save_action.triggered.connect(self.save_file)
        file_menu.addAction(save_action)

        save_as_action = QAction("Guardar como...", self)
        save_as_action.setShortcut(QKeySequence.SaveAs)
        save_as_action.triggered.connect(self.save_file_as)
        file_menu.addAction(save_as_action)

        file_menu.addSeparator()
        reload_action = QAction("Recargar", self)
        reload_action.setShortcut(QKeySequence(shortcuts.load_shortcut("reload_file")))
        reload_action.setToolTip(
            "Vuelve a leer el archivo actual desde el disco (por si lo modificó "
            "otro programa por fuera del editor)."
        )
        reload_action.triggered.connect(self.reload_current_file)
        file_menu.addAction(reload_action)
        self._shortcut_actions["reload_file"] = reload_action

        file_menu.addSeparator()
        exit_action = QAction("Salir", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menu.addMenu("&Editar")

        undo_action = QAction("Deshacer", self)
        undo_action.setShortcut(QKeySequence.Undo)
        undo_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().undo()
        )
        edit_menu.addAction(undo_action)

        redo_action = QAction("Rehacer", self)
        # Ctrl+Shift+Z (el de Qt/Linux) y Ctrl+Y (el más usado en Windows)
        # funcionan los dos, para que sea igual sin importar la costumbre.
        redo_action.setShortcuts([QKeySequence.Redo, QKeySequence("Ctrl+Y")])
        redo_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().redo()
        )
        edit_menu.addAction(redo_action)

        deselect_action = QAction("Deshacer selección", self)
        deselect_action.setShortcut(QKeySequence(shortcuts.load_shortcut("deselect")))
        deselect_action.setToolTip("Quita la selección de texto actual sin cambiar nada más.")
        deselect_action.triggered.connect(self._deselect_current)
        edit_menu.addAction(deselect_action)
        self._shortcut_actions["deselect"] = deselect_action

        edit_menu.addSeparator()

        copy_action = QAction("Copiar", self)
        copy_action.setShortcut(QKeySequence.Copy)
        copy_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().copy()
        )
        edit_menu.addAction(copy_action)

        cut_action = QAction("Cortar", self)
        cut_action.setShortcut(QKeySequence.Cut)
        cut_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().cut()
        )
        edit_menu.addAction(cut_action)

        paste_action = QAction("Pegar", self)
        paste_action.setShortcut(QKeySequence.Paste)
        paste_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().paste()
        )
        edit_menu.addAction(paste_action)

        paste_plain_action = QAction("Pegar y dar formato", self)
        paste_plain_action.setShortcut(QKeySequence(shortcuts.load_shortcut("paste_plain")))
        paste_plain_action.setToolTip(
            "Igual que 'Pegar': aquí todo el texto ya es texto plano (sin "
            "negritas, colores, etc.), así que no hay ningún formato que quitar."
        )
        paste_plain_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().paste()
        )
        edit_menu.addAction(paste_plain_action)
        self._shortcut_actions["paste_plain"] = paste_plain_action

        edit_menu.addSeparator()

        select_next_action = QAction("Seleccionar siguiente ocurrencia", self)
        select_next_action.setShortcut(QKeySequence(shortcuts.load_shortcut("select_next_occurrence")))
        select_next_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().select_next_occurrence()
        )
        edit_menu.addAction(select_next_action)
        self._shortcut_actions["select_next_occurrence"] = select_next_action

        code_menu = menu.addMenu("&Código")
        format_action = QAction("Formatear documento", self)
        format_action.setShortcut(QKeySequence(shortcuts.load_shortcut("format_document")))
        format_action.triggered.connect(self.format_current_file)
        code_menu.addAction(format_action)
        self._shortcut_actions["format_document"] = format_action

        run_action = QAction("Ejecutar archivo actual", self)
        run_action.setShortcut(QKeySequence(shortcuts.load_shortcut("run_file")))
        run_action.triggered.connect(self._run_or_continue)
        code_menu.addAction(run_action)
        self._shortcut_actions["run_file"] = run_action

        debug_menu = menu.addMenu("&Depurar")
        start_debug_action = QAction("Iniciar depuración", self)
        start_debug_action.setShortcut(QKeySequence(shortcuts.load_shortcut("start_debug")))
        start_debug_action.setToolTip(
            "Corre el archivo actual bajo el depurador real (debugpy), "
            "respetando los breakpoints puestos en el margen."
        )
        start_debug_action.triggered.connect(self._start_debugging)
        debug_menu.addAction(start_debug_action)
        self._shortcut_actions["start_debug"] = start_debug_action

        toggle_breakpoint_action = QAction("Poner/quitar breakpoint en esta línea", self)
        toggle_breakpoint_action.setShortcut(QKeySequence(shortcuts.load_shortcut("toggle_breakpoint")))
        toggle_breakpoint_action.triggered.connect(self._toggle_breakpoint_at_cursor)
        debug_menu.addAction(toggle_breakpoint_action)
        self._shortcut_actions["toggle_breakpoint"] = toggle_breakpoint_action

        debug_menu.addSeparator()
        step_over_action = QAction("Step over", self)
        step_over_action.setShortcut(QKeySequence(shortcuts.load_shortcut("step_over")))
        step_over_action.triggered.connect(lambda: self.debug_panel._on_step_over())
        debug_menu.addAction(step_over_action)
        self._shortcut_actions["step_over"] = step_over_action
        step_into_action = QAction("Step into", self)
        step_into_action.setShortcut(QKeySequence(shortcuts.load_shortcut("step_into")))
        step_into_action.triggered.connect(lambda: self.debug_panel._on_step_into())
        debug_menu.addAction(step_into_action)
        self._shortcut_actions["step_into"] = step_into_action
        step_out_action = QAction("Step out", self)
        step_out_action.setShortcut(QKeySequence(shortcuts.load_shortcut("step_out")))
        step_out_action.triggered.connect(lambda: self.debug_panel._on_step_out())
        debug_menu.addAction(step_out_action)
        self._shortcut_actions["step_out"] = step_out_action
        stop_debug_action = QAction("Detener depuración", self)
        stop_debug_action.setShortcut(QKeySequence(shortcuts.load_shortcut("stop_debug")))
        stop_debug_action.triggered.connect(lambda: self.debug_panel._on_stop())
        debug_menu.addAction(stop_debug_action)
        self._shortcut_actions["stop_debug"] = stop_debug_action

        test_menu = menu.addMenu("&Pruebas")
        run_all_tests_action = QAction("Correr todos los tests del proyecto", self)
        run_all_tests_action.setShortcut(QKeySequence(shortcuts.load_shortcut("run_all_tests")))
        run_all_tests_action.triggered.connect(self._run_project_tests)
        test_menu.addAction(run_all_tests_action)
        self._shortcut_actions["run_all_tests"] = run_all_tests_action
        run_file_tests_action = QAction("Correr tests de este archivo", self)
        run_file_tests_action.triggered.connect(self._run_current_file_tests)
        test_menu.addAction(run_file_tests_action)

        history_action = QAction("Historial de versiones...", self)
        history_action.setShortcut(QKeySequence(shortcuts.load_shortcut("version_history")))
        history_action.triggered.connect(self.show_version_history)
        code_menu.addAction(history_action)
        self._shortcut_actions["version_history"] = history_action

        doc_comments_action = QAction("Generar comentarios de código", self)
        doc_comments_action.setShortcut(QKeySequence(shortcuts.load_shortcut("generate_comments")))
        doc_comments_action.triggered.connect(self.generate_function_comments)
        code_menu.addAction(doc_comments_action)
        self._shortcut_actions["generate_comments"] = doc_comments_action

        add_comment_action = QAction("Agregar comentario sobre la selección...", self)
        add_comment_action.setShortcut(QKeySequence(shortcuts.load_shortcut("add_comment")))
        add_comment_action.setToolTip(
            "Selecciona un bloque de código y deja una nota ligada a él, al "
            "estilo de un comentario en un PDF — aparece en el panel "
            "'Comentarios'; clic ahí para saltar a ese bloque, 'Resolver' "
            "para quitarla."
        )
        add_comment_action.triggered.connect(
            lambda: self.current_editor() and self.current_editor().prompt_add_comment()
        )
        code_menu.addAction(add_comment_action)
        self._shortcut_actions["add_comment"] = add_comment_action

        explain_action = QAction("Explicar código (IA)", self)
        explain_action.setShortcut(QKeySequence(shortcuts.load_shortcut("copilot_explain")))
        explain_action.setToolTip(
            "Explica, con IA, el código seleccionado (o todo el archivo si "
            "no hay selección). Necesita una clave de IA gratuita "
            "configurada (ver README)."
        )
        explain_action.triggered.connect(lambda: self._trigger_copilot("explain"))
        code_menu.addAction(explain_action)
        self._shortcut_actions["copilot_explain"] = explain_action

        fix_action = QAction("Corregir código (IA)", self)
        fix_action.setShortcut(QKeySequence(shortcuts.load_shortcut("copilot_fix")))
        fix_action.setToolTip(
            "Busca errores con IA en el código seleccionado (o todo el "
            "archivo) y propone una corrección que puedes aplicar con un "
            "clic. Necesita una clave de IA gratuita configurada (ver "
            "README)."
        )
        fix_action.triggered.connect(lambda: self._trigger_copilot("fix"))
        code_menu.addAction(fix_action)
        self._shortcut_actions["copilot_fix"] = fix_action

        view_menu = menu.addMenu("&Ver")
        view_menu.addAction(self.sidebar_dock.toggleViewAction())
        view_menu.addAction(self.terminal_dock.toggleViewAction())
        view_menu.addAction(self.problems_dock.toggleViewAction())
        view_menu.addAction(self.nl2bash_dock.toggleViewAction())
        view_menu.addAction(self.flowchart_dock.toggleViewAction())
        view_menu.addAction(self.timeline_dock.toggleViewAction())
        view_menu.addAction(self.project_map_dock.toggleViewAction())
        view_menu.addAction(self.comments_dock.toggleViewAction())
        view_menu.addAction(self.copilot_dock.toggleViewAction())
        view_menu.addAction(self.git_dock.toggleViewAction())
        view_menu.addAction(self.debug_dock.toggleViewAction())
        view_menu.addAction(self.outline_dock.toggleViewAction())
        view_menu.addAction(self.test_dock.toggleViewAction())
        view_menu.addAction(self.dependency_dock.toggleViewAction())
        view_menu.addSeparator()
        self._minimap_visible = True
        minimap_action = QAction("Mostrar minimapa", self)
        minimap_action.setCheckable(True)
        minimap_action.setChecked(True)
        minimap_action.toggled.connect(self._toggle_minimap)
        view_menu.addAction(minimap_action)

        view_menu.addSeparator()
        zoom_in_action = QAction("Aumentar tamaño de letra", self)
        # QKeySequence.ZoomIn ya trae el atajo correcto según el sistema
        # (en Linux/Windows: Ctrl++); se agrega Ctrl+= a mano además,
        # porque en muchos teclados "+" exige Shift y Ctrl+= es la forma
        # más cómoda de pedirlo sin esa tecla extra (como en el navegador).
        zoom_in_action.setShortcuts([QKeySequence(QKeySequence.ZoomIn), QKeySequence("Ctrl+=")])
        zoom_in_action.triggered.connect(lambda: self._change_font_size(1))
        view_menu.addAction(zoom_in_action)

        zoom_out_action = QAction("Disminuir tamaño de letra", self)
        zoom_out_action.setShortcut(QKeySequence(QKeySequence.ZoomOut))  # Ctrl+-
        zoom_out_action.triggered.connect(lambda: self._change_font_size(-1))
        view_menu.addAction(zoom_out_action)

        goto_menu = menu.addMenu("&Ir")
        quick_open_action = QAction("Ir a archivo...", self)
        quick_open_action.setShortcut(QKeySequence(shortcuts.load_shortcut("quick_open")))
        quick_open_action.triggered.connect(self.show_quick_open)
        goto_menu.addAction(quick_open_action)
        self._shortcut_actions["quick_open"] = quick_open_action

        search_action = QAction("Buscar en el proyecto...", self)
        search_action.setShortcut(QKeySequence(shortcuts.load_shortcut("global_search")))
        search_action.triggered.connect(self.show_global_search)
        goto_menu.addAction(search_action)
        self._shortcut_actions["global_search"] = search_action

        semantic_search_action = QAction("Búsqueda semántica...", self)
        semantic_search_action.setShortcut(QKeySequence(shortcuts.load_shortcut("semantic_search")))
        semantic_search_action.setToolTip(
            "Busca por lo que el código HACE, no solo por el texto exacto: "
            "describe lo que buscas en lenguaje natural (p. ej. \"la función "
            "que valida el correo\")."
        )
        semantic_search_action.triggered.connect(self.show_semantic_search)
        goto_menu.addAction(semantic_search_action)
        self._shortcut_actions["semantic_search"] = semantic_search_action

        command_palette_action = QAction("Paleta de comandos...", self)
        command_palette_action.setShortcut(QKeySequence(shortcuts.load_shortcut("command_palette")))
        command_palette_action.triggered.connect(self.show_command_palette)
        goto_menu.addAction(command_palette_action)
        self._shortcut_actions["command_palette"] = command_palette_action

        prefs_menu = menu.addMenu("&Preferencias")
        settings_action = QAction("Configuración...", self)
        settings_action.triggered.connect(self.open_settings_dialog)
        prefs_menu.addAction(settings_action)

    # ------------------------------------------------------------------ #
    # Temas y fuente
    # ------------------------------------------------------------------ #
    # Mismos límites que el QSpinBox del diálogo "Configuración..." (ver
    # settings_dialog.py), para que Ctrl++/Ctrl+- nunca lo deje fuera de
    # lo que ese diálogo puede mostrar/editar después.
    _MIN_FONT_SIZE = 8
    _MAX_FONT_SIZE = 32

    def _change_font_size(self, delta):
        """Ctrl++ / Ctrl+- (o 'Ver' en la barra de menú): acerca/aleja la
        letra de TODOS los editores abiertos, igual que cambiarla desde
        'Configuración...', y la deja guardada para la próxima vez que
        abras Tyrannus."""
        new_size = max(self._MIN_FONT_SIZE, min(self._font_size + delta, self._MAX_FONT_SIZE))
        if new_size == self._font_size:
            limite = "máximo" if delta > 0 else "mínimo"
            self.statusBar().showMessage(f"El tamaño de letra ya está en su {limite} ({new_size}).", 3000)
            return
        self._font_size = new_size
        theme_manager.save_font_size(self._font_size)
        self._apply_theme_everywhere()
        self.statusBar().showMessage(f"Tamaño de letra: {self._font_size}", 2000)

    def _apply_theme_everywhere(self):
        self.setStyleSheet(theme_manager.build_app_stylesheet(self._theme))
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            editor.apply_theme(self._theme)
            editor.apply_font(self._font_family, self._font_size)
        self.terminal.apply_theme(self._theme)
        self.git_panel.apply_theme(self._theme)
        self.debug_panel.apply_theme(self._theme)
        self.outline_panel.apply_theme(self._theme)
        self.test_panel.apply_theme(self._theme)
        self.dependency_panel.apply_theme(self._theme)
        self.breadcrumb_label.setStyleSheet(
            f"color: {self._theme.get('editor_fg', '#F8F8F2')}; "
            f"background-color: {self._theme.get('line_number_bg', '#3E3D32')};"
        )

    def open_settings_dialog(self):
        # Import diferido: settings_dialog.py carga (entre otras cosas)
        # free_llm, que a su vez importa urllib.request/http.client —
        # nada de eso hace falta hasta que alguien de verdad abre esta
        # ventana de Configuración, así que no vale la pena pagarlo en
        # cada arranque de Tyrannus.
        from .settings_dialog import SettingsDialog
        dialog = SettingsDialog(self._theme_name, self._font_family, self._font_size, self)
        if dialog.exec_():
            self._theme_name = dialog.selected_theme_name()
            self._theme = theme_manager.get_theme(self._theme_name)
            self._font_family = dialog.selected_font_family()
            self._font_size = dialog.selected_font_size()

            theme_manager.save_theme_name(self._theme_name)
            theme_manager.save_font_family(self._font_family)
            theme_manager.save_font_size(self._font_size)

            ai_settings.save_custom_provider(*dialog.selected_custom_provider())
            ai_settings.apply_provider_keys_to_environment()

            self._apply_theme_everywhere()
            self._apply_shortcuts()

    def _apply_shortcuts(self):
        """Refresca el atajo de cada QAction reasignable con lo que haya
        guardado en `shortcuts` (el default, o lo que el usuario haya
        puesto en Configuración → Atajos de teclado)."""
        for action_id, action in self._shortcut_actions.items():
            action.setShortcut(QKeySequence(shortcuts.load_shortcut(action_id)))

    # ------------------------------------------------------------------ #
    # Paleta de comandos / ir a archivo
    # ------------------------------------------------------------------ #
    def show_command_palette(self):
        commands = [
            ("Nuevo archivo", self.new_file),
            ("Nuevo archivo en el proyecto...", self.create_file_in_project),
            ("Abrir archivo...", self.open_file_dialog),
            ("Abrir carpeta/proyecto...", self.open_folder_dialog),
            ("Nuevo proyecto desde plantilla...", self.show_new_project_dialog),
            ("Guardar", self.save_file),
            ("Guardar como...", self.save_file_as),
            ("Recargar", self.reload_current_file),
            ("Ir a archivo...", self.show_quick_open),
            ("Configuración...", self.open_settings_dialog),
            ("Seleccionar siguiente ocurrencia",
             lambda: self.current_editor() and self.current_editor().select_next_occurrence()),
            ("Formatear documento", self.format_current_file),
            ("Ejecutar archivo actual", self._run_or_continue),
            ("Iniciar depuración", self._start_debugging),
            ("Poner/quitar breakpoint en esta línea", self._toggle_breakpoint_at_cursor),
            ("Correr todos los tests del proyecto", self._run_project_tests),
            ("Correr tests de este archivo", self._run_current_file_tests),
            ("Alternar panel de dependencias", self.dependency_dock.toggleViewAction().trigger),
            ("Historial de versiones...", self.show_version_history),
            ("Generar comentarios de código", self.generate_function_comments),
            ("Agregar comentario sobre la selección...",
             lambda: self.current_editor() and self.current_editor().prompt_add_comment()),
            ("Buscar en el proyecto...", self.show_global_search),
            ("Búsqueda semántica...", self.show_semantic_search),
            ("Explicar código (IA)", lambda: self._trigger_copilot("explain")),
            ("Corregir código (IA)", lambda: self._trigger_copilot("fix")),
            ("Alternar explorador", self.sidebar_dock.toggleViewAction().trigger),
            ("Alternar terminal", self.terminal_dock.toggleViewAction().trigger),
            ("Alternar panel de problemas", self.problems_dock.toggleViewAction().trigger),
            ("Alternar panel de lenguaje natural", self.nl2bash_dock.toggleViewAction().trigger),
            ("Alternar diagrama de flujo", self.flowchart_dock.toggleViewAction().trigger),
            ("Alternar Copiloto IA", self.copilot_dock.toggleViewAction().trigger),
            ("Aumentar tamaño de letra", lambda: self._change_font_size(1)),
            ("Disminuir tamaño de letra", lambda: self._change_font_size(-1)),
        ]
        show_command_palette(self, commands)

    def show_quick_open(self):
        path = show_quick_open(self, self._start_dir)
        if path:
            self.open_path(path)

    def show_global_search(self):
        result = GlobalSearchDialog.run(
            self, self._start_dir,
            on_files_changed=lambda paths: [self._reload_if_open(p) for p in paths],
        )
        if not result:
            return
        path, line = result
        self.open_path(path)
        editor = self.current_editor()
        if editor is None:
            return
        block = editor.document().findBlockByNumber(max(line - 1, 0))
        if block.isValid():
            cursor = editor.textCursor()
            cursor.setPosition(block.position())
            editor.setTextCursor(cursor)
            editor.centerCursor()

    def show_semantic_search(self):
        result = SemanticSearchDialog.run(self, self._start_dir)
        if not result:
            return
        path, line = result
        self.open_path(path)
        editor = self.current_editor()
        if editor is None:
            return
        block = editor.document().findBlockByNumber(max(line - 1, 0))
        if block.isValid():
            cursor = editor.textCursor()
            cursor.setPosition(block.position())
            editor.setTextCursor(cursor)
            editor.centerCursor()

    # ------------------------------------------------------------------ #
    # Formateador automático (Black)
    # ------------------------------------------------------------------ #
    def format_current_file(self):
        editor = self.current_editor()
        if editor is None:
            return
        code = editor.toPlainText()
        formatted, error = format_code(code, editor.filename)
        if error:
            self.statusBar().showMessage(error, 6000)
            return
        if formatted == code:
            self.statusBar().showMessage("El documento ya estaba formateado.", 3000)
            return
        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText(formatted)
        cursor.endEditBlock()
        self.statusBar().showMessage("Documento formateado.", 3000)

    # ------------------------------------------------------------------ #
    # Panel de problemas (linter asíncrono)
    # ------------------------------------------------------------------ #
    def _on_lint_results(self, editor, problems):
        key = id(editor)
        if problems:
            self._problems_by_editor[key] = (editor, problems)
        else:
            self._problems_by_editor.pop(key, None)
        self._refresh_problems_table()

    def _refresh_problems_table(self):
        rows = []
        for editor, problems in self._problems_by_editor.values():
            name = editor.filename
            for p in problems:
                rows.append((editor, name, p["line"], p["message"]))
        rows.sort(key=lambda r: (r[1], r[2]))

        self.problems_table.setRowCount(len(rows))
        for row_index, (editor, name, line, message) in enumerate(rows):
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.UserRole, editor)
            line_item = QTableWidgetItem(str(line))
            line_item.setData(Qt.UserRole, line)
            message_item = QTableWidgetItem(message)
            self.problems_table.setItem(row_index, 0, name_item)
            self.problems_table.setItem(row_index, 1, line_item)
            self.problems_table.setItem(row_index, 2, message_item)

        self.problems_dock.setWindowTitle(
            f"Problemas ({len(rows)})" if rows else "Problemas"
        )

    def _jump_to_problem(self, row, _column):
        name_item = self.problems_table.item(row, 0)
        line_item = self.problems_table.item(row, 1)
        if name_item is None or line_item is None:
            return
        editor = name_item.data(Qt.UserRole)
        line = line_item.data(Qt.UserRole)
        index = self.tabs.indexOf(editor)
        if index == -1:
            return
        self.tabs.setCurrentIndex(index)
        block = editor.document().findBlockByNumber(max(line - 1, 0))
        if block.isValid():
            cursor = editor.textCursor()
            cursor.setPosition(block.position())
            editor.setTextCursor(cursor)
            editor.centerCursor()
        editor.setFocus()

    # ------------------------------------------------------------------ #
    # Gestión de pestañas / archivos
    # ------------------------------------------------------------------ #
    def current_editor(self) -> CodeEditor:
        return self.tabs.currentWidget()

    def _new_editor(self, filename, large_file=False):
        editor = CodeEditor(
            filename, theme=self._theme,
            font_family=self._font_family, font_size=self._font_size,
            large_file=large_file,
        )
        editor.document().modificationChanged.connect(
            lambda modified, ed=editor: self._on_modification_changed(ed, modified)
        )
        editor.cursorPositionChanged.connect(self._update_status_bar)
        editor.lintResultsReady.connect(
            lambda problems, ed=editor: self._on_lint_results(ed, problems)
        )
        editor.languageDetected.connect(
            lambda ext, ed=editor: self._on_language_detected(ed, ext)
        )
        editor.commentIconClicked.connect(self._reveal_comment)
        editor.breakpointToggled.connect(
            lambda line_no, added, ed=editor: self._on_breakpoint_toggled(ed, line_no, added)
        )
        # Reutiliza el mismo debounce (600ms sin escribir) que ya dispara
        # el linter — no hace falta otro QTimer aparte para el outline.
        editor._lint_timer.timeout.connect(
            lambda ed=editor: self._refresh_outline() if ed is self.current_editor() else None
        )
        editor.set_minimap_visible(getattr(self, "_minimap_visible", True))
        return editor

    # Nombres amigables para avisar, en la barra de estado, qué lenguaje
    # detectó automáticamente un "borrador vivo" (ver lang_detect.py).
    _LANGUAGE_DISPLAY_NAMES = {
        **RUN_LANGUAGE_NAMES,
        ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".json": "JSON",
        ".md": "Markdown", ".jsx": "JSX", ".tsx": "TSX", ".cxx": "C++",
        ".h": "C", ".hpp": "C++", ".hh": "C++", ".sql": "SQL",
    }

    def _on_language_detected(self, editor, ext):
        if editor is not self.current_editor():
            return  # avisar solo si sigues viendo esa pestaña
        name = self._LANGUAGE_DISPLAY_NAMES.get(ext, ext)
        self.statusBar().showMessage(
            f"Detecté {name}: resaltado y autocompletado activados.", 4000
        )

    def new_file(self):
        editor = self._new_editor("untitled.txt")
        index = self.tabs.addTab(editor, "sin título")
        self.tabs.setCurrentIndex(index)
        return editor

    def _deselect_current(self):
        """Menú 'Editar' → 'Deshacer selección': quita la selección de texto
        del editor actual (el cursor queda donde estaba, pero deja de verse
        resaltado nada) sin borrar ni cambiar el contenido."""
        editor = self.current_editor()
        if editor is None:
            return
        cursor = editor.textCursor()
        cursor.clearSelection()
        editor.setTextCursor(cursor)

    def create_file_in_project(self):
        """Crea un archivo nuevo directamente dentro de la carpeta del
        proyecto activo (en vez de uno 'sin título' flotante)."""
        name, ok = QInputDialog.getText(self, "Nuevo archivo en el proyecto", "Nombre del archivo:")
        if not ok or not name.strip():
            return
        name = name.strip()
        path = os.path.join(self._start_dir, name)
        if os.path.exists(path):
            QMessageBox.warning(self, "Error", "Ya existe un archivo con ese nombre.")
            return
        try:
            with open(path, "w", encoding="utf-8"):
                pass
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"No se pudo crear el archivo:\n{exc}")
            return
        self.open_path(path)

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir archivo", self._start_dir)
        if path:
            self.open_path(path)

    def open_folder_dialog(self):
        path = QFileDialog.getExistingDirectory(self, "Abrir carpeta", self._start_dir)
        if path:
            self._collab_clear_presence()
            self._start_dir = path
            self.tree.setRootIndex(self.fs_model.index(path))
            self.terminal._cwd = path
            self.project_map_panel.set_project_root(path)
            self.project_map_panel.regenerate()
            self._project_map_built = True
            self.git_panel.set_project_root(path)
            self.test_panel.set_project_root(path)
            self.dependency_panel.set_project_root(path)

    def show_new_project_dialog(self):
        dialog = NewProjectDialog(self._start_dir, self)
        if dialog.exec_() and dialog.result_path:
            self._collab_clear_presence()
            self._start_dir = dialog.result_path
            self.tree.setRootIndex(self.fs_model.index(dialog.result_path))
            self.terminal._cwd = dialog.result_path
            self.project_map_panel.set_project_root(dialog.result_path)
            self.project_map_panel.regenerate()
            self._project_map_built = True
            self.git_panel.set_project_root(dialog.result_path)
            self.test_panel.set_project_root(dialog.result_path)
            self.dependency_panel.set_project_root(dialog.result_path)
            self.statusBar().showMessage(
                f"Proyecto creado en {dialog.result_path}", 4000
            )

    def _open_from_tree(self, index):
        path = self.fs_model.filePath(index)
        if os.path.isfile(path):
            self.open_path(path)

    def _on_tree_data_changed(self, top_left, bottom_right, roles):
        """Detecta un renombrado hecho en el explorador (edición en línea del
        QTreeView) y sincroniza cualquier pestaña abierta que apuntara a la
        ruta vieja."""
        if Qt.EditRole not in roles and roles:
            return
        new_path = self.fs_model.filePath(top_left)
        new_name = os.path.basename(new_path)
        new_dir = os.path.dirname(new_path)

        # QFileSystemModel ya renombró el archivo en disco; buscamos pestañas
        # cuyo file_path ya no exista pero cuyo "directorio + nombre antiguo
        # recordado" coincida. Como no conocemos el nombre viejo directamente
        # aquí, usamos una heurística simple: cualquier pestaña cuyo
        # file_path no exista ya en disco, y cuyo directorio coincida, se
        # actualiza a la nueva ruta (cubre el caso común: un solo rename a
        # la vez, que es como se usa el explorador).
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            if editor.file_path and os.path.dirname(editor.file_path) == new_dir:
                if not os.path.exists(editor.file_path):
                    editor.file_path = new_path
                    editor.set_filename(new_name)
                    self.tabs.setTabText(i, new_name)

    def _read_file_responsively(self, path):
        """Lee `path` y devuelve su contenido. Para un archivo chico, lee
        directo (sería más lento armar un hilo que leerlo). Para uno
        GRANDE (ver _LARGE_FILE_THRESHOLD_BYTES), la lectura de verdad
        corre en un _FileReadWorker aparte, y acá se espera el resultado
        bombeando el loop de eventos de Qt (QEventLoop) en vez de
        bloquear — así la ventana sigue repintándose y respondiendo
        mientras tanto, sin tener que convertir open_path() y todos sus
        llamadores (restaurar sesión, abrir desde el Mapa del proyecto,
        saltar a una línea de un test, etc.) a un estilo asíncrono con
        callbacks."""
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        if size <= _LARGE_FILE_THRESHOLD_BYTES:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read(), size

        worker = _FileReadWorker(path, self)
        result = {}
        loop = QEventLoop()

        def _on_done(content, error):
            result["content"] = content
            result["error"] = error
            loop.quit()

        worker.resultsReady.connect(_on_done)
        worker.start()
        loop.exec_()
        worker.wait()

        if result.get("error") is not None:
            raise OSError(result["error"])
        return result["content"], size

    def open_path(self, path):
        try:
            content, size = self._read_file_responsively(path)
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"No se pudo abrir el archivo:\n{exc}")
            return

        large_file = size > _LARGE_FILE_THRESHOLD_BYTES
        editor = self._new_editor(os.path.basename(path), large_file=large_file)
        editor.setPlainText(content)
        if large_file:
            size_mb = size / (1024 * 1024)
            self.statusBar().showMessage(
                f"Archivo grande ({size_mb:.1f} MB): resaltado de sintaxis "
                "desactivado para abrirlo rápido.", 8000
            )
        editor.document().setModified(False)
        editor.file_path = path
        editor._loaded_mtime = self._collab_file_mtime(path)
        editor.load_comments()
        editor.refresh_git_gutter()
        index = self.tabs.addTab(editor, os.path.basename(path))
        self.tabs.setCurrentIndex(index)
        # La terminal sigue al archivo que estás editando: se abre en la
        # carpeta que lo contiene, no en la carpeta del proyecto completo
        # (ver también _on_current_tab_changed, que hace lo mismo al
        # cambiar de pestaña).
        self.terminal._cwd = os.path.dirname(path) or self._start_dir

    def save_file(self):
        editor = self.current_editor()
        if editor is None:
            return
        if editor.file_path:
            self._write_file(editor, editor.file_path)
        else:
            self.save_file_as()

    def save_file_as(self):
        editor = self.current_editor()
        if editor is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar como", self._start_dir)
        if path:
            editor.file_path = path
            editor.set_filename(os.path.basename(path))
            editor.load_comments()
            self._write_file(editor, path)
            self.tabs.setTabText(self.tabs.currentIndex(), os.path.basename(path))

    def reload_current_file(self):
        """Vuelve a leer el archivo actual desde el disco, descartando lo
        que haya en el editor — útil cuando algo lo modificó por fuera
        del editor (otro programa, git, una sincronización, etc.)."""
        editor = self.current_editor()
        if editor is None:
            return
        if not editor.file_path:
            self.statusBar().showMessage(
                "Este archivo todavía no se ha guardado; no hay nada que recargar.", 4000
            )
            return
        if editor.document().isModified():
            answer = QMessageBox.question(
                self, "Recargar",
                "Este archivo tiene cambios sin guardar en el editor.\n"
                "Si lo recargas, se perderán y se reemplazarán por el contenido "
                "que está guardado en disco.\n\n¿Recargar de todas formas?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        try:
            with open(editor.file_path, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"No se pudo recargar el archivo:\n{exc}")
            return

        cursor = editor.textCursor()
        old_position = cursor.position()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText(content)
        cursor.endEditBlock()
        cursor.setPosition(min(old_position, len(content)))
        editor.setTextCursor(cursor)
        editor.document().setModified(False)
        # El contenido se reemplazó de golpe: reconstruir los cursores de
        # los comentarios desde cero (con su reubicación por fragmento si
        # las líneas se corrieron) da resultados más confiables que dejar
        # que el QTextCursor "vivo" intente seguir un reemplazo total.
        editor.load_comments()
        editor._loaded_mtime = self._collab_file_mtime(editor.file_path)
        self._collab_hide_banner()
        self.statusBar().showMessage(f"Recargado desde disco: {editor.filename}", 4000)

    def _write_file(self, editor, path, silent=False):
        try:
            new_content = editor.toPlainText()
            old_content = None
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8", errors="replace") as fh:
                        old_content = fh.read()
                except Exception:
                    old_content = None
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new_content)
            if old_content is not None and old_content != new_content:
                history.save_snapshot(path, old_content)
            editor.document().setModified(False)
            editor.persist_comment_positions()
            self._maybe_refresh_project_map(path)
            editor.refresh_git_gutter()
            self.git_panel.refresh()
            editor._loaded_mtime = self._collab_file_mtime(path)
            if editor is self.current_editor():
                self._collab_hide_banner()
            if not silent:
                self.statusBar().showMessage(f"Guardado: {path}", 3000)
        except Exception as exc:
            if not silent:
                QMessageBox.warning(self, "Error", f"No se pudo guardar el archivo:\n{exc}")

    def _autosave_tick(self):
        saved_any = False
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            if editor.file_path and editor.document().isModified():
                self._write_file(editor, editor.file_path, silent=True)
                saved_any = True
        if saved_any:
            self.statusBar().showMessage("Autoguardado.", 2000)

    # ------------------------------------------------------------------ #
    # Modo colaborativo simple (sin servidor) — ver collab.py. Es solo un
    # AVISO ("fulano también tiene esto abierto" / "esto cambió en disco"),
    # no hay edición simultánea en tiempo real: cada quien sigue editando
    # su propia copia y decide cuándo recargar.
    # ------------------------------------------------------------------ #
    @staticmethod
    def _collab_file_mtime(path):
        try:
            return os.path.getmtime(path)
        except OSError:
            return None

    def _collab_mark_active_file(self, file_path):
        """Se llama al cambiar de pestaña (o al abrir un archivo): deja de
        anunciar presencia en el archivo anterior y empieza a anunciarla
        en el nuevo (si tiene ruta real, dentro del proyecto actual)."""
        self._collab_clear_presence()
        self._collab_hide_banner()
        if not file_path or not self._start_dir:
            return
        rel = collab.relative_path(self._start_dir, file_path)
        if rel is None:
            return
        self._collab_active_rel_path = rel
        collab.write_presence(self._start_dir, rel, self._collab_user, self._collab_host, self._collab_pid)

    def _collab_clear_presence(self):
        if self._collab_active_rel_path and self._start_dir:
            collab.remove_presence(
                self._start_dir, self._collab_active_rel_path, self._collab_host, self._collab_pid
            )
        self._collab_active_rel_path = None

    def _collab_hide_banner(self):
        self.collab_row.setVisible(False)
        self.collab_reload_btn.setVisible(False)

    def _collab_show_banner(self, text, show_reload_button):
        self.collab_label.setText(text)
        self.collab_reload_btn.setVisible(show_reload_button)
        self.collab_row.setVisible(True)

    def _collab_tick(self):
        """Refresca la propia señal de presencia (heartbeat) y revisa si
        hay que avisar algo sobre el archivo de la pestaña activa: que
        cambió en disco, o que otra persona también lo tiene abierto."""
        if not self._start_dir:
            return
        collab.cleanup_stale_presence(self._start_dir)

        editor = self.current_editor()
        file_path = getattr(editor, "file_path", None) if isinstance(editor, CodeEditor) else None
        if not file_path or self._collab_active_rel_path is None:
            self._collab_hide_banner()
            return

        # Heartbeat: re-escribir la señal con un timestamp fresco.
        collab.write_presence(
            self._start_dir, self._collab_active_rel_path,
            self._collab_user, self._collab_host, self._collab_pid,
        )

        # Prioridad 1: el archivo cambió en disco desde que lo cargamos
        # acá (alguien más lo modificó, o lo hizo otro programa/git).
        current_mtime = self._collab_file_mtime(file_path)
        loaded_mtime = getattr(editor, "_loaded_mtime", None)
        if current_mtime is not None and loaded_mtime is not None and current_mtime > loaded_mtime + 0.5:
            self._collab_show_banner(
                f"⚠ '{editor.filename}' cambió en disco desde que lo abriste acá "
                f"(puede que otra persona lo haya modificado). Tus cambios locales "
                f"no se van a perder hasta que recargues.",
                show_reload_button=True,
            )
            return

        # Prioridad 2: otra persona tiene este mismo archivo abierto ahora.
        others = collab.list_other_editors(
            self._start_dir, self._collab_active_rel_path, self._collab_host, self._collab_pid
        )
        if others:
            names = ", ".join(sorted({o.get("user", "?") for o in others}))
            self._collab_show_banner(
                f"👥 {names} también tiene este archivo abierto ahora mismo — "
                f"no hay edición simultánea en tiempo real, así que si los dos "
                f"guardan, gana el último (avisá antes de guardar cambios grandes).",
                show_reload_button=False,
            )
            return

        self._collab_hide_banner()

    # ------------------------------------------------------------------ #
    # Ejecutar archivo (F5)
    # ------------------------------------------------------------------ #
    def run_current_file(self):
        editor = self.current_editor()
        if editor is None:
            return
        if not editor.file_path:
            self.save_file_as()
            if not editor.file_path:
                return
        elif editor.document().isModified():
            self._write_file(editor, editor.file_path)

        ext = os.path.splitext(editor.filename)[1].lower()
        command = build_run_command(ext, editor.file_path)
        if not command:
            self.statusBar().showMessage(f"No sé cómo ejecutar archivos '{ext}'.", 4000)
            return

        self.terminal_dock.show()
        self.terminal_dock.raise_()
        self.terminal.run_external_command(command)

    # ------------------------------------------------------------------ #
    # Historial de versiones
    # ------------------------------------------------------------------ #
    def show_version_history(self):
        editor = self.current_editor()
        if editor is None:
            return
        if not editor.file_path:
            QMessageBox.information(
                self, "Historial de versiones",
                "Guarda el archivo al menos una vez para empezar a tener historial.",
            )
            return
        dialog = VersionHistoryDialog(editor.file_path, editor.toPlainText(), self)
        if dialog.exec_() and dialog.chosen_content is not None:
            cursor = editor.textCursor()
            cursor.beginEditBlock()
            cursor.select(QTextCursor.Document)
            cursor.insertText(dialog.chosen_content)
            cursor.endEditBlock()
            self.statusBar().showMessage("Versión restaurada (puedes deshacer con Ctrl+Z).", 4000)

    # ------------------------------------------------------------------ #
    # Generar comentarios de documentación para todo el código
    # ------------------------------------------------------------------ #
    def generate_function_comments(self):
        editor = self.current_editor()
        if editor is None:
            return
        ext = os.path.splitext(editor.filename)[1].lower()
        if ext not in (".py", ".pyw"):
            self.statusBar().showMessage(
                "Por ahora, generar comentarios solo funciona con archivos Python.", 4000
            )
            return

        code = editor.toPlainText()
        try:
            ast.parse(code)
        except SyntaxError as exc:
            self.statusBar().showMessage(
                f"No se pudo analizar el archivo (error de sintaxis): {exc}", 5000
            )
            return

        self.statusBar().showMessage("Generando comentarios para todo el código...", 0)
        self._doc_worker = DocGenWorker(code, self)
        self._doc_worker.done.connect(
            lambda results, ed=editor, snapshot=code: self._apply_function_comments(ed, snapshot, results)
        )
        self._doc_worker.failed.connect(
            lambda message: self.statusBar().showMessage(message, 5000)
        )
        self._doc_worker.start()

    def _apply_function_comments(self, editor, code_snapshot, results):
        if editor.toPlainText() != code_snapshot:
            self.statusBar().showMessage(
                "El archivo cambió mientras se generaban los comentarios; inténtalo de nuevo.", 5000
            )
            return
        if not results:
            self.statusBar().showMessage("No se generó ningún comentario nuevo.", 3000)
            return

        lines = code_snapshot.split("\n")
        # Insertar de abajo hacia arriba para no desordenar los números de
        # línea de las funciones que todavía faltan por procesar.
        for lineno, comment, indent in sorted(results, key=lambda r: r[0], reverse=True):
            lines.insert(lineno - 1, f"{indent}# {comment}")

        cursor = editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText("\n".join(lines))
        cursor.endEditBlock()
        self.statusBar().showMessage(f"Se generaron {len(results)} comentario(s).", 4000)

    # ------------------------------------------------------------------ #
    # Diagrama de flujo
    # ------------------------------------------------------------------ #
    def _flowchart_source_code(self):
        editor = self.current_editor()
        if editor is None:
            return None
        ext = os.path.splitext(editor.filename)[1].lower()
        if ext not in (".py", ".pyw") and ext not in GENERIC_FLOWCHART_EXTS:
            self.flowchart_panel.status_label.setText(
                "El diagrama de flujo no está disponible para archivos "
                f"'{ext}'. Soportados: Python (completo) y, en modo "
                "genérico, JS/TS, C/C++, Java, Go y PHP."
            )
            return None
        return editor.toPlainText(), ext

    # ------------------------------------------------------------------ #
    # Copiloto de IA (explicar / corregir código)
    # ------------------------------------------------------------------ #
    def _copilot_source_code(self):
        editor = self.current_editor()
        if editor is None:
            return None
        cursor = editor.textCursor()
        if cursor.hasSelection():
            # Qt usa '\u2029' (separador de párrafo) entre líneas de una
            # selección multilínea, en vez de '\n'.
            code = cursor.selectedText().replace("\u2029", "\n")
            self._copilot_used_selection = True
        else:
            code = editor.toPlainText()
            self._copilot_used_selection = False
        if not code.strip():
            self.copilot_panel.status_label.setText("No hay código para analizar.")
            return None
        return code, editor.filename

    def _trigger_copilot(self, mode):
        self.copilot_dock.show()
        self.copilot_dock.raise_()
        self.copilot_panel.trigger(mode)

    def _copilot_apply_fix(self, corrected_code):
        editor = self.current_editor()
        if editor is None:
            return
        cursor = editor.textCursor()
        used_selection = (
            getattr(self, "_copilot_used_selection", False) and cursor.hasSelection()
        )
        # Línea donde arranca lo que se va a reemplazar (la de la
        # selección, o la 1 si es todo el documento) — para después poder
        # resaltar justo lo que cambió, ni una línea más ni una menos.
        start_block = cursor.selectionStart() if used_selection else 0
        start_line = editor.document().findBlock(start_block).blockNumber() + 1
        cursor.beginEditBlock()
        if used_selection:
            cursor.insertText(corrected_code)
        else:
            cursor.select(QTextCursor.Document)
            cursor.insertText(corrected_code)
        end_line = cursor.blockNumber() + 1
        cursor.endEditBlock()
        # Resalta un momento (con un verde semitransparente que se
        # desvanece solo) las líneas que el Copiloto acaba de aplicar.
        editor.flash_changed_lines(start_line, end_line)

    def _refresh_flowchart_functions(self):
        if not self.flowchart_dock.isVisible():
            # Nadie está mirando el panel de diagrama de flujo: evitar el
            # ast.parse + ast.walk de todo el archivo (ver
            # visibilityChanged conectado en _build_flowchart_dock, que
            # dispara esto mismo apenas se vuelve a mostrar el dock).
            return
        editor = self.current_editor()
        if editor is None:
            return
        ext = os.path.splitext(editor.filename)[1].lower()
        if ext in (".py", ".pyw") or ext in GENERIC_FLOWCHART_EXTS:
            try:
                self.flowchart_panel.refresh_function_list(editor.toPlainText(), ext)
            except Exception:
                pass

    def _close_tab(self, index):
        editor = self.tabs.widget(index)
        if isinstance(editor, CodeEditor):
            editor.persist_comment_positions()
            if getattr(editor, "file_path", None) and self._collab_active_rel_path:
                rel = collab.relative_path(self._start_dir, editor.file_path)
                if rel == self._collab_active_rel_path:
                    self._collab_clear_presence()
        self.tabs.removeTab(index)
        if editor is not None:
            self._problems_by_editor.pop(id(editor), None)
            self._refresh_problems_table()
        if self.tabs.count() == 0:
            self.new_file()

    # ------------------------------------------------------------------ #
    # Renombrar pestaña haciendo doble clic sobre ella
    # ------------------------------------------------------------------ #
    def _start_tab_rename(self, index):
        if index < 0:
            return
        editor = self.tabs.widget(index)
        if editor is None:
            return

        tab_bar = self.tabs.tabBar()
        current_text = tab_bar.tabText(index).lstrip("• ").strip()

        edit = _TabRenameLineEdit(tab_bar)
        edit.setText(current_text)
        edit.selectAll()
        edit.setGeometry(tab_bar.tabRect(index))
        edit.show()
        edit.setFocus(Qt.MouseFocusReason)

        state = {"done": False}

        def finish():
            if state["done"]:
                return
            state["done"] = True
            new_name = edit.text().strip()
            cancelled = edit.cancelled
            edit.deleteLater()
            if cancelled or not new_name or new_name == current_text:
                return
            self._apply_tab_rename(editor, new_name)

        edit.editingFinished.connect(finish)

    def _apply_tab_rename(self, editor, new_name):
        index = self.tabs.indexOf(editor)
        if index < 0:
            return

        if editor.file_path:
            # Archivo ya guardado en disco: renombrarlo de verdad, igual que
            # con F2 en el explorador.
            old_path = editor.file_path
            new_path = os.path.join(os.path.dirname(old_path), new_name)
            if os.path.normpath(new_path) != os.path.normpath(old_path) and os.path.exists(new_path):
                QMessageBox.warning(self, "Error", "Ya existe un archivo con ese nombre.")
                return
            try:
                os.rename(old_path, new_path)
            except Exception as exc:
                QMessageBox.warning(self, "Error", f"No se pudo renombrar el archivo:\n{exc}")
                return
            code_comments.rename_file(old_path, new_path)
            editor.file_path = new_path
            editor.set_filename(new_name)
        else:
            # Archivo "sin título" todavía no guardado: solo cambia el
            # nombre en memoria (sirve para elegir el resaltado de sintaxis
            # según la extensión) y el texto de la pestaña; no se fuerza
            # ningún diálogo de guardado.
            editor.set_filename(new_name)

        self.tabs.setTabText(index, new_name)
        self._on_modification_changed(editor, editor.document().isModified())
        self._refresh_flowchart_functions()

    # ------------------------------------------------------------------ #
    # Indicador de cambios sin guardar + barra de estado
    # ------------------------------------------------------------------ #
    def _on_modification_changed(self, editor, modified):
        index = self.tabs.indexOf(editor)
        if index == -1:
            return
        base_title = self.tabs.tabText(index).lstrip("• ").strip()
        self.tabs.setTabText(index, f"• {base_title}" if modified else base_title)

    def _on_current_tab_changed(self, _index):
        self._update_status_bar()
        self._refresh_flowchart_functions()
        self._refresh_outline()
        editor = self.current_editor()
        self.timeline_panel.set_editor(editor if isinstance(editor, CodeEditor) else None)
        self.comments_panel.set_editor(editor if isinstance(editor, CodeEditor) else None)
        # La terminal abre en la carpeta del archivo de la pestaña activa
        # (si ya está guardado en disco); si es un archivo nuevo sin
        # guardar todavía, vuelve a la carpeta del proyecto.
        file_path = getattr(editor, "file_path", None) if isinstance(editor, CodeEditor) else None
        self.terminal._cwd = os.path.dirname(file_path) if file_path else self._start_dir
        self._collab_mark_active_file(file_path)

    def _update_status_bar(self):
        editor = self.current_editor()
        if editor is None:
            self.status_language.setText("")
            self.status_position.setText("")
            return
        ext = os.path.splitext(editor.filename)[1].lstrip(".") or "texto"
        self.status_language.setText(f"  {ext}  ")
        cursor = editor.textCursor()
        line = cursor.blockNumber() + 1
        col = cursor.positionInBlock() + 1
        self.status_position.setText(f"  Línea {line}, Columna {col}  ")
        self._update_breadcrumb(editor, line)

    def _refresh_outline(self):
        """Vuelve a calcular el árbol de símbolos (clases/funciones) del
        archivo actual y se lo pasa al panel 'Outline' — se llama al
        cambiar de pestaña y, con un pequeño debounce, al dejar de
        escribir (ver _new_editor, que engancha esto al mismo timer que
        ya usa el linter).

        El análisis (ast.parse + recorrido, ver outline.py) corre en un
        hilo aparte (_OutlineWorker) — en un archivo de varias decenas
        de miles de líneas, esto solo ya tardaba más de 2 segundos, y
        como se dispara en CADA cambio de pestaña, antes se sentía como
        que la app se trababa al simplemente mirar otro archivo."""
        editor = self.current_editor()
        if editor is None:
            self.outline_panel.set_outline([])
            self.breadcrumb_label.setText("")
            return
        if self._outline_worker is not None and self._outline_worker.isRunning():
            self._outline_pending = True
            return
        if not hasattr(editor, "_outline_tree"):
            # Primera vez que se mira esta pestaña: todavía no hay árbol
            # calculado — se limpia el breadcrumb en vez de dejar el de
            # la pestaña anterior puesto mientras se espera el resultado.
            self.breadcrumb_label.setText(f"  {editor.filename}")
        ext = os.path.splitext(editor.filename)[1]
        worker = _OutlineWorker(editor.toPlainText(), ext, editor, self)
        worker.resultsReady.connect(self._on_outline_ready)
        worker.finished.connect(self._on_outline_worker_finished)
        self._outline_worker = worker
        worker.start()

    def _on_outline_worker_finished(self):
        worker = self._outline_worker
        self._outline_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._outline_pending:
            self._outline_pending = False
            self._refresh_outline()

    def _on_outline_ready(self, tree, editor, code_snapshot):
        if editor is not self.current_editor():
            return  # ya no es la pestaña activa: no vale la pena mostrarlo
        if editor.toPlainText() != code_snapshot:
            return  # el texto cambió mientras se analizaba: resultado obsoleto
        editor._outline_tree = tree
        self.outline_panel.set_outline(tree)
        self._update_breadcrumb(editor, editor.textCursor().blockNumber() + 1)

    def _update_breadcrumb(self, editor, line):
        """Recalcula solo la barra de breadcrumbs (archivo > Clase >
        método) a partir del árbol YA calculado por _refresh_outline —
        esto se llama en cada movimiento de cursor, así que no vuelve a
        parsear el archivo entero cada vez, solo recorre el árbol."""
        if editor is not self.current_editor():
            return
        tree = getattr(editor, "_outline_tree", None)
        if tree is None:
            return
        path = outline.breadcrumb_path_for_line(tree, line)
        parts = [editor.filename] + [node["name"] for node in path]
        self.breadcrumb_label.setText("  " + "  >  ".join(parts))
