"""
Widget principal del editor de código: un QPlainTextEdit con:
- Números de línea
- Resaltado de sintaxis (Pygments)
- Autocompletado en vivo (Jedi para Python, palabras clave + buffer para el resto)
- Indentación automática y soporte de Tab como 4 espacios
"""
import os
import time
from collections import deque

from PyQt5.QtWidgets import (
    QPlainTextEdit, QWidget, QCompleter, QTextEdit, QToolTip,
    QInputDialog, QMessageBox,
)
from PyQt5.QtGui import (
    QColor, QPainter, QFont, QFontMetrics, QTextCursor, QTextFormat, QTextCharFormat,
    QPolygon,
)
from PyQt5.QtCore import (
    Qt, QRect, QSize, QPoint, QStringListModel, QTimer, QThread, pyqtSignal,
)

from .highlighter import PygmentsHighlighter
from .completer import get_completions, signature_help
from .theme_manager import (
    get_theme, DEFAULT_THEME, DEFAULT_FONT_FAMILY, DEFAULT_FONT_SIZE, auto_cursor_width,
)
from .snippets import snippets_for_extension, parse_snippet, apply_indent
from .linter import LintWorker, is_lintable
from . import lang_detect
from . import code_comments
from . import git_utils
from .minimap_widget import MinimapWidget


class _GitGutterWorker(QThread):
    """Corre `git diff` (subprocess de verdad, ver git_utils.py) en un
    hilo aparte para la franja de diff del margen — igual que
    _GitStatusWorker en git_panel.py, esto se llama solo en CADA
    guardado (ver MainWindow._write_file), así que no puede bloquear la
    interfaz mientras corre el binario git."""

    # object (no dict): un dict VACÍO ({}) como único argumento de una
    # señal tipada dict se vio fallar al pasar por el puente de señales
    # en la prueba del sandbox ("Cannot copy-convert ... (dict) to
    # C++") — con object no hay ninguna conversión de tipo de por medio.
    resultsReady = pyqtSignal(object)

    def __init__(self, file_path, parent=None):
        super().__init__(parent)
        self._file_path = file_path

    def run(self):
        markers = {}
        repo_root = git_utils.find_repo_root(self._file_path)
        if repo_root:
            relpath = os.path.relpath(self._file_path, repo_root)
            try:
                markers = git_utils.diff_hunks_for_gutter(repo_root, relpath)
            except git_utils.GitError:
                markers = {}
        self.resultsReady.emit(markers)


class _CompletionWorker(QThread):
    """Llama a get_completions() (Jedi para Python, o palabras clave +
    buffer para el resto, ver completer.py) en un hilo aparte.

    Jedi analiza TODO el archivo en cada llamada (jedi.Script(code=...).
    complete(...)) — en un archivo grande esto puede tardar bastante y,
    como antes corría directo en keyPressEvent, cada tecla podía
    trabarse un instante esperando a Jedi. request_id viaja con el
    resultado para poder descartarlo si ya quedó obsoleto (el usuario
    siguió escribiendo, o cambió de lugar, antes de que Jedi terminara)
    — el mismo criterio que ya usa LintWorker con su comparación de
    snapshot de código."""

    resultsReady = pyqtSignal(list, str, int)  # sugerencias, prefijo, request_id

    def __init__(self, full_text, filename, line, column, prefix, request_id, parent=None):
        super().__init__(parent)
        self._full_text = full_text
        self._filename = filename
        self._line = line
        self._column = column
        self._prefix = prefix
        self._request_id = request_id

    def run(self):
        try:
            suggestions = get_completions(
                self._full_text, self._filename, self._line, self._column, self._prefix
            )
        except Exception:
            suggestions = []
        self.resultsReady.emit(suggestions, self._prefix, self._request_id)


class _SignatureHelpWorker(QThread):
    """Igual que _CompletionWorker pero para signature_help() — se
    dispara al escribir '(', ',' o ')' dentro de una llamada."""

    resultsReady = pyqtSignal(object, int)  # firma (str o None), request_id

    def __init__(self, full_text, filename, line, column, request_id, parent=None):
        super().__init__(parent)
        self._full_text = full_text
        self._filename = filename
        self._line = line
        self._column = column
        self._request_id = request_id

    def run(self):
        try:
            sig = signature_help(self._full_text, self._filename, self._line, self._column)
        except Exception:
            sig = None
        self.resultsReady.emit(sig, self._request_id)


# Color del "resaltador" (highlighter) con el que se marca, en el editor,
# el texto que tiene un comentario pegado — translúcido, para no estorbar
# la lectura del código ni el resaltado de sintaxis por debajo.
_COMMENT_HIGHLIGHT_COLOR = QColor(230, 184, 0, 60)

# Icono ("viñeta") que se dibuja en el margen de números de línea, en la
# PRIMERA línea de cada bloque comentado — mismo tono dorado que el
# resaltado, pero opaco, para que se note a simple vista. Clic ahí abre
# el panel "Comentarios" (ver MainWindow._reveal_comment).
_COMMENT_ICON_COLOR = QColor(230, 184, 0)
_COMMENT_ICON_WIDTH = 14

# Resaltado temporal de las líneas que el Copiloto IA acaba de aplicar
# ("Aplicar cambios"): mismo verde que usa el diff del chat para "se
# agrega", pero translúcido (alpha bajo) para no tapar el resaltado de
# sintaxis — y se desvanece solo, así que nunca queda marcado para
# siempre ni estorba seguir editando ahí mismo.
_CHANGED_LINE_COLOR = QColor(80, 220, 120)
_CHANGED_FADE_START_ALPHA = 130
_CHANGED_FADE_TICK_MS = 50
_CHANGED_FADE_STEP = 6
_CHANGED_FADE_HOLD_MS = 900  # tiempo que se queda a tope antes de empezar a desvanecer

# Cuántas instantáneas de la "línea de tiempo" se guardan como máximo por
# editor (a un ritmo de una cada TIMELINE_TICK_MS, esto son ~1 hora de
# edición continua). Al llegarse al tope, se descarta la más antigua — un
# límite honesto de memoria, no un "nunca se olvida nada" sin condiciones.
MAX_TIMELINE_SNAPSHOTS = 1200
TIMELINE_TICK_MS = 3000

# Colores de la franja de diff de Git en el margen de números de línea
# (ver refresh_git_gutter / _paint_git_gutter) — mismo código de color
# que usa el panel "Git" para el diff: verde = línea agregada, azul =
# línea modificada, rojo = acá se borró algo justo antes de esta línea.
_GIT_GUTTER_ADDED = QColor(80, 220, 120)
_GIT_GUTTER_MODIFIED = QColor(90, 160, 240)
_GIT_GUTTER_REMOVED = QColor(240, 90, 90)
_GIT_GUTTER_WIDTH = 3

# Columna de breakpoints en el margen (ver debugger.py): un círculo rojo
# donde el usuario hizo clic para pausar ahí la ejecución, y una flecha
# amarilla superpuesta en la línea donde está pausado ahora mismo.
_BREAKPOINT_COLUMN_WIDTH = 14
_BREAKPOINT_COLOR = QColor(224, 70, 70)
_DEBUG_CURRENT_LINE_COLOR = QColor(255, 210, 60)
_DEBUG_CURRENT_LINE_BG = QColor(255, 210, 60, 60)

# Columna de plegado de código (code folding) en el margen — un
# triangulito que apunta a la derecha (▶, plegado) o hacia abajo (▼,
# desplegado) en cada línea que "abre un bloque" más indentado.
_FOLD_COLUMN_WIDTH = 13
_FOLD_ARROW_COLOR = QColor(160, 160, 160)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)

    def mousePressEvent(self, event):
        self.editor.line_number_area_mouse_press_event(event)


class CodeEditor(QPlainTextEdit):
    # Emitida tras cada análisis del linter: lista de problemas (ver linter.py).
    lintResultsReady = pyqtSignal(list)
    # Emitida cuando un borrador vivo (sin archivo real todavía) detecta un
    # lenguaje nuevo por su contenido; lleva la extensión detectada ('.py').
    languageDetected = pyqtSignal(str)
    # Emitida cada vez que se graba una nueva instantánea en la "línea de
    # tiempo" (ver TimelinePanel), para que el panel se refresque solo.
    timelineUpdated = pyqtSignal()
    # Emitida cada vez que se agrega, edita o resuelve un comentario sobre
    # el código (ver CommentsPanel), para que el panel se refresque solo.
    commentsChanged = pyqtSignal()
    # Emitida con el id del comentario al hacer clic en su icono (viñeta)
    # en el margen de números de línea — MainWindow la usa para abrir el
    # panel "Comentarios" y resaltar esa tarjeta (ver _reveal_comment).
    commentIconClicked = pyqtSignal(str)
    # Emitida cuando el usuario agrega/quita un breakpoint haciendo clic
    # en el margen — lleva (línea 1-indexada, True si quedó puesto / False
    # si se quitó). MainWindow la usa para avisarle a la sesión de
    # depuración en marcha, si hay una (ver debugger.py).
    breakpointToggled = pyqtSignal(int, bool)

    def __init__(self, filename="untitled.txt", parent=None, theme=None,
                 font_family=None, font_size=None, large_file=False):
        super().__init__(parent)
        self.filename = filename
        self.file_path = None  # ruta completa en disco, None si no se ha guardado
        self._theme = theme or get_theme(DEFAULT_THEME)
        # Archivo "grande" (ver main_window.py: _LARGE_FILE_THRESHOLD_BYTES
        # / open_path): se abre sin resaltado de sintaxis (ver
        # PygmentsHighlighter(plain_mode=...) más abajo) para que abrirlo
        # no se sienta como que la app se cuelga.
        self._large_file = large_file

        self._apply_font(font_family or DEFAULT_FONT_FAMILY, font_size or DEFAULT_FONT_SIZE)
        self._apply_editor_stylesheet()
        # En una pantalla de alta densidad sin escalado de sistema
        # operativo, el cursor parpadeante de 1px (el valor por defecto
        # de Qt) es prácticamente invisible — ver auto_cursor_width. En
        # una pantalla normal esto no cambia nada (sigue en 1px).
        self.setCursorWidth(auto_cursor_width())

        self._highlighter = PygmentsHighlighter(
            self.document(), filename, self._theme, plain_mode=large_file
        )

        self.line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)

        # --- Minimapa (ver minimap_widget.py) --------------------------- #
        self.minimap = MinimapWidget(self, parent=self)
        self.minimap.apply_theme(self._theme)
        self.minimap.clickedLine.connect(self._on_minimap_clicked)
        # El minimapa usa su PROPIO documento (un clon, ver
        # minimap_widget.py) en vez de compartir literalmente el del
        # editor — por eso hay que reclonarlo cada vez que el texto
        # cambia para que no se quede mostrando una versión vieja.
        # Reclonar es ~14ms en un archivo de 2100 líneas: aceptable con
        # una breve pausa de tipeo (debounce), no en cada tecla — mismo
        # patrón que el linter (_lint_timer) más abajo.
        self._minimap_sync_timer = QTimer(self)
        self._minimap_sync_timer.setSingleShot(True)
        self._minimap_sync_timer.setInterval(400)
        self._minimap_sync_timer.timeout.connect(self.minimap.sync_content)
        self.textChanged.connect(self._minimap_sync_timer.start)

        self.update_line_number_area_width(0)

        self._completer = QCompleter(self)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.activated.connect(self._insert_completion)

        # --- Snippets (tab-stops) -------------------------------------- #
        self._snippet_cursors = None
        self._snippet_index = 0

        # --- Comentarios sobre bloques de código (ver code_comments.py) - #
        # Cada uno: {"id", "cursor" (QTextCursor "vivo", se ajusta solo con
        # cada edición), "text"}. Se cargan de disco en load_comments(),
        # llamado por MainWindow en cuanto el archivo tiene una ruta real.
        self._comments = []

        # --- Franja de diff de Git en el margen (ver refresh_git_gutter) #
        # dict: número de línea (1-indexado) -> "added"/"modified"/"removed_before".
        self._git_diff_markers = {}
        self._gutter_worker = None
        self._gutter_refresh_pending = False

        # --- Depurador: breakpoints (set de números de línea, 1-indexado)
        # y la línea donde está pausada la ejecución ahora mismo (None si
        # no hay ninguna sesión de depuración corriendo o no está
        # pausada) — ver debugger.py y MainWindow._build_debug_dock.
        self._breakpoints = set()
        self._debug_current_line = None

        # --- Multi-cursor (Alt+clic) — ver mousePressEvent/keyPressEvent
        self._extra_cursors = []
        self._multi_cursor_selections = []

        # --- Plegado de código (code folding) ---------------------------
        # dict: línea de inicio (1-indexada, la que queda visible con el
        # triangulito) -> línea final (inclusive) del bloque plegado.
        self._folded_lines = {}
        # Caché por línea de "¿dónde termina el pliegue que abre esta
        # línea?" (ver _compute_fold_end_cached) — sin esto, el margen
        # recalculaba la indentación de TODO el bloque hacia adelante
        # para CADA línea visible en CADA repintado (cursor parpadeando,
        # scroll...), no solo cuando el texto realmente cambiaba, lo que
        # hacía notablemente lento al editor con archivos largos.
        #
        # Se invalida (se vacía el dict) solo cuando el cambio pudo
        # realmente afectar algún pliegue: se cambió el número de líneas,
        # se borró algo, o la edición cayó dentro de la indentación
        # inicial de la línea. Escribir caracteres normales en medio de
        # una línea (el caso común al tipear) NO toca ningún pliegue, así
        # que ahí la caché se reutiliza intacta entre una tecla y la
        # siguiente — ver _on_fold_contents_change.
        self._fold_candidate_cache = {}
        self._fold_last_block_count = self.document().blockCount()
        self.document().contentsChange.connect(self._on_fold_contents_change)

        # --- Resaltado temporal de líneas recién cambiadas (Copiloto IA
        # "Aplicar cambios") — ver flash_changed_lines() más abajo: un
        # color semitransparente que se desvanece solo en un par de
        # segundos, para marcar qué se tocó sin dejar nada permanente que
        # estorbe el flujo de trabajo. --------------------------------- #
        self._changed_line_selections = []
        self._changed_fade_start_block = None
        self._changed_fade_end_block = None
        self._changed_fade_alpha = 0
        self._changed_fade_hold_ticks_left = 0
        self._changed_fade_timer = QTimer(self)
        self._changed_fade_timer.setInterval(_CHANGED_FADE_TICK_MS)
        self._changed_fade_timer.timeout.connect(self._changed_fade_tick)

        # --- Linter asíncrono (pyflakes) con debounce ------------------- #
        self._problem_selections = []
        self._lint_worker = None
        self._lint_timer = QTimer(self)
        self._lint_timer.setSingleShot(True)
        self._lint_timer.setInterval(600)
        self._lint_timer.timeout.connect(self._run_linter)
        self.textChanged.connect(self._lint_timer.start)

        # --- Borrador vivo: detectar el lenguaje mientras se escribe ---- #
        # Solo aplica a pestañas nuevas sin archivo real en disco (ver
        # _maybe_detect_language). En cuanto el archivo se guarda con una
        # ruta real, file_path deja de ser None y esto se desactiva solo.
        self._lang_detect_timer = QTimer(self)
        self._lang_detect_timer.setSingleShot(True)
        self._lang_detect_timer.setInterval(700)
        self._lang_detect_timer.timeout.connect(self._maybe_detect_language)
        self.textChanged.connect(self._lang_detect_timer.start)

        # --- Autocompletado (Jedi) y signature help en hilo aparte ------ #
        # Ver _CompletionWorker / _SignatureHelpWorker más arriba: antes
        # get_completions()/signature_help() se llamaban directo desde
        # keyPressEvent, así que cada tecla podía quedar esperando a
        # Jedi. request_id descarta un resultado si ya quedó obsoleto.
        self._completion_worker = None
        self._completion_request_id = 0
        self._completion_pending_prefix = None
        self._signature_worker = None
        self._signature_request_id = 0
        self._signature_pending = False

        # --- Línea de tiempo: instantáneas periódicas, solo en memoria --- #
        self._timeline = deque(maxlen=MAX_TIMELINE_SNAPSHOTS)
        self._timeline.append((time.time(), self.toPlainText()))
        self._timeline_view_index = None  # None = "en vivo" (sigue el presente)
        self._applying_timeline_restore = False
        self._timeline_tick_timer = QTimer(self)
        self._timeline_tick_timer.setInterval(TIMELINE_TICK_MS)
        self._timeline_tick_timer.timeout.connect(self._timeline_tick)
        self._timeline_tick_timer.start()
        self.textChanged.connect(self._on_text_changed_for_timeline)

        # Mantiene el resaltado de los comentarios en sincronía apenas
        # editas (sus QTextCursor ya se ajustan solos; esto solo repinta).
        self.textChanged.connect(self._update_extra_selections)

        self.highlight_current_line()
        self._lint_timer.start()  # primer análisis al abrir el archivo

    # ------------------------------------------------------------------ #
    # Tema y fuente
    # ------------------------------------------------------------------ #
    def _apply_font(self, family, size):
        font = QFont(family)
        font.setStyleHint(QFont.Monospace)
        font.setPointSize(size)
        self.setFont(font)
        metrics = QFontMetrics(font)
        self.setTabStopDistance(4 * metrics.horizontalAdvance(" "))

    def _apply_editor_stylesheet(self):
        t = self._theme
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {t['editor_bg']}; color: {t['editor_fg']}; "
            f"border: none; selection-background-color: {t['selection_bg']}; }}"
        )

    def apply_theme(self, theme: dict):
        """Cambia el tema de este editor en caliente (colores de UI y de
        sintaxis), sin perder el contenido ni la posición del cursor."""
        self._theme = theme
        self._apply_editor_stylesheet()
        self._highlighter.set_theme(theme)
        self.highlight_current_line()
        self.line_number_area.update()
        self.minimap.apply_theme(theme)

    def apply_font(self, family, size):
        self._apply_font(family, size)

    # ------------------------------------------------------------------ #
    # Números de línea
    # ------------------------------------------------------------------ #
    def line_number_area_width(self):
        digits = max(1, len(str(self.blockCount())))
        space = 10 + self.fontMetrics().horizontalAdvance("9") * digits
        # + columnas angostas a la izquierda para plegado, el icono de
        # comentario, los breakpoints, y la franja de diff de Git.
        return (space + _FOLD_COLUMN_WIDTH + _COMMENT_ICON_WIDTH
                + _BREAKPOINT_COLUMN_WIDTH + _GIT_GUTTER_WIDTH)

    def refresh_git_gutter(self):
        """Vuelve a calcular qué líneas cambiaron respecto al último
        commit (si este archivo está dentro de un repositorio Git) y
        repinta el margen. Se llama al abrir un archivo y al guardarlo
        (ver main_window.py: open_path y _write_file) — no en cada tecla,
        para no correr `git diff` todo el tiempo.

        El `git diff` de verdad (subprocess, ver _GitGutterWorker arriba)
        corre en un hilo aparte: esto se dispara en CADA guardado, y
        bloquear el hilo principal ahí (como se hacía antes) era, junto
        con el refresh del panel de Git, una de las causas de que la app
        se sintiera congelada al guardar o correr (F5 guarda primero si
        hay cambios sin guardar)."""
        if not self.file_path:
            self._git_diff_markers = {}
            self.line_number_area.update()
            return
        if self._gutter_worker is not None and self._gutter_worker.isRunning():
            self._gutter_refresh_pending = True
            return
        self._gutter_worker = _GitGutterWorker(self.file_path, self)
        self._gutter_worker.resultsReady.connect(self._apply_git_gutter_markers)
        self._gutter_worker.finished.connect(self._on_gutter_worker_finished)
        self._gutter_worker.start()

    def _apply_git_gutter_markers(self, markers):
        self._git_diff_markers = markers
        self.line_number_area.update()

    def _on_gutter_worker_finished(self):
        worker = self._gutter_worker
        self._gutter_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._gutter_refresh_pending:
            self._gutter_refresh_pending = False
            self.refresh_git_gutter()

    def update_line_number_area_width(self, _):
        # self.minimap todavía puede no existir: este método se conecta a
        # blockCountChanged/updateRequest ANTES de crear el minimapa, y
        # alguna señal puede dispararse en el medio durante __init__.
        minimap = getattr(self, "minimap", None)
        right_margin = minimap.width() if minimap is not None and minimap.isVisible() else 0
        self.setViewportMargins(self.line_number_area_width(), 0, right_margin, 0)

    def update_line_number_area(self, rect, dy):
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )
        minimap = getattr(self, "minimap", None)
        if minimap is not None and minimap.isVisible():
            minimap.setGeometry(
                QRect(cr.right() - minimap.width(), cr.top(),
                      minimap.width(), cr.height())
            )

    def _on_minimap_clicked(self, line_no):
        cursor = self.textCursor()
        block = self.document().findBlockByNumber(max(0, line_no - 1))
        cursor.setPosition(block.position())
        self.setTextCursor(cursor)
        self.centerCursor()

    def set_minimap_visible(self, visible):
        self.minimap.setVisible(visible)
        self.update_line_number_area_width(0)
        cr = self.contentsRect()
        if visible:
            self.minimap.setGeometry(
                QRect(cr.right() - self.minimap.width(), cr.top(),
                      self.minimap.width(), cr.height())
            )

    def line_number_area_paint_event(self, event):
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor(self._theme["line_number_bg"]))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()

        comment_start_lines = self._comment_start_lines()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                if (block_number + 1) == self._debug_current_line:
                    painter.fillRect(
                        0, int(top), self.line_number_area.width(),
                        int(bottom - top), _DEBUG_CURRENT_LINE_BG,
                    )
                painter.setPen(QColor(self._theme["line_number_fg"]))
                painter.drawText(
                    _FOLD_COLUMN_WIDTH + _COMMENT_ICON_WIDTH + _BREAKPOINT_COLUMN_WIDTH, int(top),
                    self.line_number_area.width() - _FOLD_COLUMN_WIDTH - _COMMENT_ICON_WIDTH
                    - _BREAKPOINT_COLUMN_WIDTH - 6 - _GIT_GUTTER_WIDTH,
                    self.fontMetrics().height(), Qt.AlignRight, number,
                )
                if block_number in comment_start_lines:
                    self._paint_comment_icon(painter, top)
                if (block_number + 1) in self._breakpoints:
                    self._paint_breakpoint_dot(painter, top)
                if (block_number + 1) == self._debug_current_line:
                    self._paint_debug_arrow(painter, top)
                self._paint_fold_arrow(painter, block_number, top)
                self._paint_git_gutter_marker(painter, block_number, top, bottom)
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1

    def _comment_start_lines(self):
        """dict: número de bloque (0-indexado) de la PRIMERA línea de cada
        comentario activo -> su id — para dibujar el icono de comentario
        en el margen una sola vez por comentario, aunque abarque varias
        líneas. Si dos comentarios empiezan en la misma línea, se queda
        el primero encontrado (un clic ahí igual abre el panel, donde se
        ven todos)."""
        result = {}
        document = self.document()
        for comment in self._comments:
            cursor = comment["cursor"]
            if cursor.selectionStart() == cursor.selectionEnd():
                continue  # el texto comentado desapareció por completo
            start_line = document.findBlock(cursor.selectionStart()).blockNumber()
            result.setdefault(start_line, comment["id"])
        return result

    def _paint_comment_icon(self, painter, top):
        """Dibuja una pequeña 'viñeta' (globo de comentario) en el margen,
        a la altura `top` del bloque — el símbolo de que esa línea tiene
        un comentario pegado; clic ahí abre el panel (ver
        line_number_area_mouse_press_event)."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(_COMMENT_ICON_COLOR)
        painter.setPen(Qt.NoPen)
        size = 9
        x = _FOLD_COLUMN_WIDTH + 2
        y = int(top) + max(0, (self.fontMetrics().height() - size) // 2)
        painter.drawRoundedRect(x, y, size, size - 2, 2, 2)
        tail = QPolygon([
            QPoint(x + 2, y + size - 2),
            QPoint(x + 2, y + size + 2),
            QPoint(x + 5, y + size - 2),
        ])
        painter.drawPolygon(tail)
        painter.restore()

    def _paint_git_gutter_marker(self, painter, block_number, top, bottom):
        """Dibuja la franja de diff de Git (ver refresh_git_gutter) a la
        derecha del todo en el margen de números de línea — una barrita
        angosta verde/azul/roja, igual de rápido de ver de reojo que en
        cualquier editor con integración de Git."""
        if not self._git_diff_markers:
            return
        kind = self._git_diff_markers.get(block_number + 1)
        if not kind:
            return
        x = self.line_number_area.width() - _GIT_GUTTER_WIDTH
        if kind == "added":
            painter.fillRect(x, int(top), _GIT_GUTTER_WIDTH, int(bottom - top), _GIT_GUTTER_ADDED)
        elif kind == "modified":
            painter.fillRect(x, int(top), _GIT_GUTTER_WIDTH, int(bottom - top), _GIT_GUTTER_MODIFIED)
        elif kind == "removed_before":
            # Solo se borraron líneas acá (no quedó ninguna línea nueva
            # que marcar de punta a punta) — un triangulito rojo en el
            # borde, apenas en la parte de arriba de la línea.
            painter.fillRect(x, int(top), _GIT_GUTTER_WIDTH, 4, _GIT_GUTTER_REMOVED)

    def _paint_breakpoint_dot(self, painter, top):
        """Círculo rojo relleno en la columna de breakpoints — se dibuja
        en TODA línea marcada como breakpoint, esté o no pausada ahí la
        ejecución (si está pausada ahí, además se ve la flechita amarilla
        superpuesta, ver _paint_debug_arrow)."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(_BREAKPOINT_COLOR)
        painter.setPen(Qt.NoPen)
        size = 10
        x = _FOLD_COLUMN_WIDTH + _COMMENT_ICON_WIDTH + (_BREAKPOINT_COLUMN_WIDTH - size) // 2
        y = int(top) + max(0, (self.fontMetrics().height() - size) // 2)
        painter.drawEllipse(x, y, size, size)
        painter.restore()

    def _paint_debug_arrow(self, painter, top):
        """Flecha/triángulo amarillo que marca la línea donde está
        pausada la ejecución ahora mismo (se dibuja encima del punto
        rojo si esa línea también es un breakpoint)."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(_DEBUG_CURRENT_LINE_COLOR)
        painter.setPen(Qt.NoPen)
        h = self.fontMetrics().height()
        y0 = int(top) + 1
        x0 = _FOLD_COLUMN_WIDTH + _COMMENT_ICON_WIDTH
        triangle = QPolygon([
            QPoint(x0, y0), QPoint(x0, y0 + h - 2),
            QPoint(x0 + _BREAKPOINT_COLUMN_WIDTH - 3, y0 + (h - 2) // 2),
        ])
        painter.drawPolygon(triangle)
        painter.restore()

    def _paint_fold_arrow(self, painter, block_number, top):
        """Triangulito de plegado — apunta a la derecha (▶) si la línea
        está plegada, hacia abajo (▼) si se puede plegar pero está
        desplegada, y no se dibuja nada si la línea no "abre un bloque"
        más indentado (ver _compute_fold_end)."""
        line_no = block_number + 1
        folded = line_no in self._folded_lines
        if not folded and self._compute_fold_end_cached(line_no) is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(_FOLD_ARROW_COLOR)
        painter.setPen(Qt.NoPen)
        h = self.fontMetrics().height()
        cy = int(top) + h // 2
        cx = _FOLD_COLUMN_WIDTH // 2
        size = 4
        if folded:
            triangle = QPolygon([
                QPoint(cx - size + 1, cy - size), QPoint(cx - size + 1, cy + size),
                QPoint(cx + size - 1, cy),
            ])
        else:
            triangle = QPolygon([
                QPoint(cx - size, cy - size + 2), QPoint(cx + size, cy - size + 2),
                QPoint(cx, cy + size - 2),
            ])
        painter.drawPolygon(triangle)
        painter.restore()

    @staticmethod
    def _leading_whitespace_width(text):
        return len(text) - len(text.lstrip(" \t"))

    def _compute_fold_end_cached(self, start_line):
        """Igual que _compute_fold_end, pero cacheado por línea — lo usa
        el pintado del margen, que consulta esto para CADA línea visible
        en CADA repintado (cursor parpadeando, scroll...), no solo
        cuando el texto cambió. La caché se invalida (ver
        _on_fold_contents_change) únicamente cuando una edición pudo
        realmente mover algún pliegue, así que para una tecla normal
        tipeada en medio de una línea de código (el caso común) esto es
        una simple consulta a un dict, sin recalcular nada."""
        if start_line in self._fold_candidate_cache:
            return self._fold_candidate_cache[start_line]
        result = self._compute_fold_end(start_line)
        self._fold_candidate_cache[start_line] = result
        return result

    def _on_fold_contents_change(self, position, chars_removed, chars_added):
        """Conectado a document().contentsChange: decide si la edición
        pudo cambiar algún pliegue y, solo entonces, vacía la caché de
        _compute_fold_end_cached (se reconstruye sola, perezosamente,
        línea por línea, la próxima vez que se consulte cada una).

        Un pliegue depende solo de qué líneas son no vacías y de su
        indentación — así que una edición NO puede mover ningún pliegue
        si: no cambió el número de líneas, no borró nada, y cayó
        después del primer caracter no-blanco de su línea (osea, no tocó
        la indentación inicial ni puede haber vaciado la línea). Eso
        cubre el caso típico de tipear texto normal en medio del código,
        que es justamente el que antes volvía lento al editor."""
        doc = self.document()
        block_count = doc.blockCount()
        structural = block_count != self._fold_last_block_count
        self._fold_last_block_count = block_count
        if structural or chars_removed > 0:
            self._fold_candidate_cache = {}
            return
        block = doc.findBlock(position)
        if not block.isValid():
            self._fold_candidate_cache = {}
            return
        text = block.text()
        leading = self._leading_whitespace_width(text)
        col_in_block = position - block.position()
        if col_in_block <= leading or text.strip() == "":
            self._fold_candidate_cache = {}

    def _compute_fold_end(self, start_line):
        """Si la línea `start_line` (1-indexada) "abre un bloque" (la
        siguiente línea no vacía está más indentada), devuelve la última
        línea (1-indexada, inclusive) de ese bloque más indentado — o
        None si esta línea no es plegable. Funciona para cualquier
        lenguaje (se basa solo en indentación, no en sintaxis puntual de
        cada uno) — igual que el "foldmethod=indent" de Vim."""
        doc = self.document()
        start_block = doc.findBlockByNumber(start_line - 1)
        if not start_block.isValid():
            return None
        start_indent = self._leading_whitespace_width(start_block.text())
        block = start_block.next()
        end_line = None
        found_content = False
        while block.isValid():
            text = block.text()
            if text.strip() == "":
                block = block.next()
                continue
            indent = self._leading_whitespace_width(text)
            if indent <= start_indent:
                break
            found_content = True
            end_line = block.blockNumber() + 1
            block = block.next()
        return end_line if found_content else None

    def toggle_fold(self, start_line):
        """Pliega/despliega el bloque que empieza en `start_line`
        (1-indexada) — no hace nada si esa línea no es plegable."""
        if start_line in self._folded_lines:
            self._unfold(start_line)
        else:
            end_line = self._compute_fold_end(start_line)
            if end_line is None:
                return
            self._fold(start_line, end_line)

    def _mark_region_dirty(self, start_line, end_line):
        doc = self.document()
        start_block = doc.findBlockByNumber(start_line - 1)
        end_block = doc.findBlockByNumber(end_line - 1)
        if start_block.isValid() and end_block.isValid():
            doc.markContentsDirty(
                start_block.position(),
                (end_block.position() + end_block.length()) - start_block.position(),
            )

    def _fold(self, start_line, end_line):
        doc = self.document()
        for ln in range(start_line + 1, end_line + 1):
            block = doc.findBlockByNumber(ln - 1)
            if block.isValid():
                block.setVisible(False)
        self._mark_region_dirty(start_line, end_line)
        self._folded_lines[start_line] = end_line
        self.viewport().update()
        self.line_number_area.update()

    def _unfold(self, start_line):
        end_line = self._folded_lines.pop(start_line)
        doc = self.document()
        # Si alguna línea de este rango sigue tapada por OTRO pliegue
        # anidado que no se tocó, se deja oculta — solo se muestran de
        # nuevo las que no están cubiertas por ningún otro pliegue activo.
        still_folded = list(self._folded_lines.items())
        for ln in range(start_line + 1, end_line + 1):
            if any(s < ln <= e for s, e in still_folded):
                continue
            block = doc.findBlockByNumber(ln - 1)
            if block.isValid():
                block.setVisible(True)
        self._mark_region_dirty(start_line, end_line)
        self.viewport().update()
        self.line_number_area.update()

    def toggle_breakpoint(self, line_no):
        """Agrega o quita un breakpoint en `line_no` (1-indexado) y avisa
        por breakpointToggled — MainWindow lo reenvía a la sesión de
        depuración en marcha, si hay una."""
        if line_no in self._breakpoints:
            self._breakpoints.discard(line_no)
            added = False
        else:
            self._breakpoints.add(line_no)
            added = True
        self.line_number_area.update()
        self.breakpointToggled.emit(line_no, added)

    def set_debug_current_line(self, line_no):
        """`line_no` (1-indexado) donde está pausada la ejecución, o None
        para quitar la marca (el programa siguió corriendo o terminó)."""
        self._debug_current_line = line_no
        self.line_number_area.update()
        if line_no is not None:
            cursor = QTextCursor(self.document().findBlockByNumber(line_no - 1))
            self.setTextCursor(cursor)
            self.centerCursor()

    def line_number_area_mouse_press_event(self, event):
        """Clic en el margen de números de línea:
        - sobre el triangulito de plegado: pliega/despliega ese bloque.
        - sobre el icono de comentario: emite commentIconClicked.
        - sobre la columna de breakpoints (o sobre los números, para que
          sea más fácil de acertar con el mouse): pone/quita un
          breakpoint en esa línea.
        - sobre la franja de diff de Git (la más angosta, a la derecha
          del todo): no hace nada, es solo informativa."""
        x = event.pos().x()
        if x <= _FOLD_COLUMN_WIDTH:
            self._handle_fold_click(event)
            return
        if x <= _FOLD_COLUMN_WIDTH + _COMMENT_ICON_WIDTH:
            self._handle_comment_icon_click(event)
            return
        if x >= self.line_number_area.width() - _GIT_GUTTER_WIDTH:
            return  # franja de diff de Git: sin acción de clic
        self._handle_breakpoint_click(event)

    def _handle_fold_click(self, event):
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        click_y = event.pos().y()
        while block.isValid() and top <= click_y:
            if block.isVisible() and bottom >= click_y:
                self.toggle_fold(block_number + 1)
                return
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1

    def _handle_comment_icon_click(self, event):
        comment_start_lines = self._comment_start_lines()
        if not comment_start_lines:
            return
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        click_y = event.pos().y()
        while block.isValid() and top <= click_y:
            if block.isVisible() and bottom >= click_y:
                comment_id = comment_start_lines.get(block_number)
                if comment_id is not None:
                    self.commentIconClicked.emit(comment_id)
                return
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1

    def _handle_breakpoint_click(self, event):
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        click_y = event.pos().y()
        while block.isValid() and top <= click_y:
            if block.isVisible() and bottom >= click_y:
                self.toggle_breakpoint(block_number + 1)
                return
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1

    def highlight_current_line(self):
        self._update_extra_selections()

    def _update_extra_selections(self):
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            line_color = QColor(self._theme["current_line_bg"])
            selection.format.setBackground(line_color)
            selection.format.setProperty(QTextFormat.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)

        for comment in self._comments:
            cursor = comment["cursor"]
            if cursor.selectionStart() == cursor.selectionEnd():
                continue  # el texto comentado desapareció por completo
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(_COMMENT_HIGHLIGHT_COLOR)
            # Copia de la posición ACTUAL del cursor vivo (no el mismo
            # objeto), para que quede fija hasta el próximo repintado.
            fixed_cursor = QTextCursor(self.document())
            fixed_cursor.setPosition(cursor.selectionStart())
            fixed_cursor.setPosition(cursor.selectionEnd(), QTextCursor.KeepAnchor)
            sel.cursor = fixed_cursor
            extra_selections.append(sel)

        extra_selections.extend(self._problem_selections)
        # Al final de todo (se pinta encima, con transparencia) para que
        # se note aunque la línea también tenga la línea actual o un
        # subrayado de error debajo.
        extra_selections.extend(self._changed_line_selections)
        extra_selections.extend(self._multi_cursor_selections)
        self.setExtraSelections(extra_selections)
        self.line_number_area.update()  # el icono de comentario puede haber cambiado

    # ------------------------------------------------------------------ #
    # Resaltado temporal de líneas recién cambiadas por el Copiloto IA
    # ------------------------------------------------------------------ #
    def flash_changed_lines(self, start_line, end_line):
        """Resalta un momento, con un fondo verde semitransparente que se
        desvanece solo (ver _CHANGED_FADE_*), las líneas [start_line,
        end_line] (1-indexadas, inclusive) que el Copiloto IA acaba de
        aplicar en el editor con 'Aplicar cambios' — así se ve a simple
        vista qué se tocó, sin dejar nada permanente ni bloquear seguir
        escribiendo ahí mismo."""
        block_count = self.document().blockCount()
        start_line = max(1, min(start_line, block_count))
        end_line = max(start_line, min(end_line, block_count))
        self._changed_fade_start_block = start_line - 1
        self._changed_fade_end_block = end_line - 1
        self._changed_fade_alpha = _CHANGED_FADE_START_ALPHA
        self._changed_fade_hold_ticks_left = max(
            1, _CHANGED_FADE_HOLD_MS // _CHANGED_FADE_TICK_MS
        )
        self._rebuild_changed_line_selections()
        self._update_extra_selections()
        if not self._changed_fade_timer.isActive():
            self._changed_fade_timer.start()

    def _rebuild_changed_line_selections(self):
        self._changed_line_selections = []
        if self._changed_fade_start_block is None or self._changed_fade_alpha <= 0:
            return
        color = QColor(_CHANGED_LINE_COLOR)
        color.setAlpha(self._changed_fade_alpha)
        doc = self.document()
        for block_number in range(
            self._changed_fade_start_block, self._changed_fade_end_block + 1
        ):
            block = doc.findBlockByNumber(block_number)
            if not block.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(color)
            sel.format.setProperty(QTextFormat.FullWidthSelection, True)
            sel.cursor = QTextCursor(block)
            self._changed_line_selections.append(sel)

    def _changed_fade_tick(self):
        if self._changed_fade_hold_ticks_left > 0:
            self._changed_fade_hold_ticks_left -= 1
        else:
            self._changed_fade_alpha -= _CHANGED_FADE_STEP
        if self._changed_fade_alpha <= 0:
            self._changed_fade_timer.stop()
            self._changed_line_selections = []
            self._changed_fade_start_block = None
            self._changed_fade_end_block = None
        else:
            self._rebuild_changed_line_selections()
        self._update_extra_selections()

    # ------------------------------------------------------------------ #
    # Linter asíncrono (pyflakes)
    # ------------------------------------------------------------------ #
    def _run_linter(self):
        if not is_lintable(self.filename):
            if self._problem_selections:
                self._problem_selections = []
                self._update_extra_selections()
                self.lintResultsReady.emit([])
            return
        code = self.toPlainText()
        worker = LintWorker(code, self.filename, self)
        worker.resultsReady.connect(self._on_lint_results)
        self._lint_worker = worker
        worker.start()

    def _on_lint_results(self, problems, code_snapshot):
        if code_snapshot != self.toPlainText():
            return  # el texto cambió mientras analizábamos: resultado obsoleto
        self._problem_selections = []
        for p in problems:
            block = self.document().findBlockByNumber(max(p["line"] - 1, 0))
            if not block.isValid():
                continue
            fmt = QTextCharFormat()
            fmt.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            fmt.setUnderlineColor(QColor(self._theme.get("error_color", "#FF5555")))
            sel = QTextEdit.ExtraSelection()
            sel.format = fmt
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            sel.cursor = cursor
            self._problem_selections.append(sel)
        self._update_extra_selections()
        self.lintResultsReady.emit(problems)

    # ------------------------------------------------------------------ #
    # Lenguaje / resaltado
    # ------------------------------------------------------------------ #
    def setPlainText(self, text):
        # Reemplazar TODO el contenido invalida los pliegues que hubiera
        # (los bloques viejos ya no existen) — se limpia el estado para
        # no quedar con marcas de plegado "fantasma" apuntando a líneas
        # que ya no tienen que ver con lo nuevo.
        if hasattr(self, "_folded_lines"):
            self._folded_lines = {}
        if hasattr(self, "_fold_candidate_cache"):
            self._fold_candidate_cache = {}
        super().setPlainText(text)
        if hasattr(self, "_fold_last_block_count"):
            self._fold_last_block_count = self.document().blockCount()

    def set_filename(self, filename):
        self.filename = filename
        self._highlighter.set_filename(filename)
        self._lint_timer.start()

    def _maybe_detect_language(self):
        """Para un borrador vivo (una pestaña nueva, sin ruta real en disco
        todavía): adivina el lenguaje por lo que llevas escrito y, si
        cambia respecto al que ya tenía, reconfigura el resaltado, el
        autocompletado (Jedi si es Python) y el linter para ese lenguaje —
        todo eso ya reacciona solo a `self.filename` vía set_filename()."""
        if self.file_path is not None:
            return  # ya es un archivo real guardado; su lenguaje no se toca
        ext = lang_detect.detect_extension(self.toPlainText())
        if not ext:
            return
        current_ext = os.path.splitext(self.filename)[1].lower()
        if ext == current_ext:
            return
        self.set_filename("borrador" + ext)
        self.languageDetected.emit(ext)

    # ------------------------------------------------------------------ #
    # Comentarios sobre bloques de código (al estilo de un PDF)
    # ------------------------------------------------------------------ #
    def load_comments(self):
        """Carga los comentarios guardados para self.file_path (si ya
        tiene una ruta real) y arma un QTextCursor "vivo" para cada uno,
        que desde ahora sigue la posición del bloque comentado aunque
        edites el archivo por encima o por debajo. Se llama una vez al
        abrir el archivo (MainWindow.open_path) — sin ruta real todavía
        ("sin título"), simplemente no hay nada que cargar."""
        self._comments = []
        if self.file_path:
            for stored in code_comments.get_comments(self.file_path):
                self._comments.append({
                    "id": stored["id"],
                    "cursor": self._cursor_for_stored_comment(stored),
                    "text": stored.get("text", ""),
                })
        self._update_extra_selections()
        self.commentsChanged.emit()

    def _cursor_for_stored_comment(self, stored):
        """Reconstruye un QTextCursor a partir de lo guardado en disco
        (línea de inicio/fin + un fragmento del texto original). Si el
        fragmento ya no coincide ahí (el archivo cambió entre sesiones),
        intenta reubicarlo buscándolo literalmente en el documento actual
        — mejor esfuerzo, no garantizado; si tampoco aparece, se deja
        anclado a la línea guardada en vez de perder el comentario."""
        document = self.document()
        last_block_number = max(document.blockCount() - 1, 0)
        start_line = min(max(0, stored.get("start_line", 0)), last_block_number)
        end_line = min(max(start_line, stored.get("end_line", start_line)), last_block_number)

        start_block = document.findBlockByNumber(start_line)
        end_block = document.findBlockByNumber(end_line)
        cursor = QTextCursor(document)
        cursor.setPosition(start_block.position())
        cursor.setPosition(end_block.position() + len(end_block.text()), QTextCursor.KeepAnchor)

        snippet = stored.get("snippet") or ""
        if snippet and cursor.selectedText().replace("\u2029", "\n") != snippet:
            # QTextDocument.find() solo busca DENTRO de un mismo párrafo (un
            # salto de línea interno corta la búsqueda), así que un
            # fragmento de varias líneas no se puede buscar tal cual. En
            # vez de eso, se ancla por su primera línea (de una sola pieza,
            # sí se puede buscar) y se extiende por el largo total del
            # fragmento original — el separador de párrafo interno de Qt
            # ("\u2029") ocupa, igual que un "\n", un solo carácter, así
            # que el largo coincide.
            first_line = snippet.split("\n", 1)[0]
            found = document.find(first_line) if first_line else document.find(snippet)
            if not found.isNull():
                relocated = QTextCursor(document)
                relocated.setPosition(found.selectionStart())
                relocated.setPosition(
                    min(found.selectionStart() + len(snippet), document.characterCount() - 1),
                    QTextCursor.KeepAnchor,
                )
                cursor = relocated
        return cursor

    def prompt_add_comment(self):
        """Pide el texto de la nota (si hay selección y el archivo ya está
        guardado) y crea el comentario — usado tanto por el menú clic
        derecho como por el atajo Ctrl+Alt+M del menú Código."""
        if not self.file_path:
            QMessageBox.information(
                self, "Agregar comentario",
                "Primero guarda el archivo: los comentarios se guardan "
                "ligados a la ruta del archivo en disco.",
            )
            return
        if not self.textCursor().hasSelection():
            QMessageBox.information(
                self, "Agregar comentario",
                "Selecciona primero el bloque de código sobre el que quieres "
                "dejar el comentario.",
            )
            return
        text, ok = QInputDialog.getMultiLineText(
            self, "Agregar comentario", "Tu nota sobre el código seleccionado:"
        )
        text = text.strip()
        if ok and text:
            self.add_comment(text)

    def add_comment(self, text):
        """Crea un comentario sobre el texto actualmente seleccionado.
        Requiere que el archivo ya tenga una ruta real (self.file_path);
        devuelve el dict guardado, o None si no se pudo crear."""
        if not self.file_path:
            return None
        selection = self.textCursor()
        if not selection.hasSelection():
            return None

        document = self.document()
        start_line = document.findBlock(selection.selectionStart()).blockNumber()
        end_line = document.findBlock(selection.selectionEnd()).blockNumber()
        snippet = selection.selectedText().replace("\u2029", "\n")

        stored = code_comments.add_comment(self.file_path, start_line, end_line, snippet, text)

        live_cursor = QTextCursor(document)
        live_cursor.setPosition(selection.selectionStart())
        live_cursor.setPosition(selection.selectionEnd(), QTextCursor.KeepAnchor)
        self._comments.append({"id": stored["id"], "cursor": live_cursor, "text": text})
        self._update_extra_selections()
        self.commentsChanged.emit()
        return stored

    def prompt_edit_comment(self, comment_id):
        """Pide el nuevo texto de una nota ya existente (precargando la
        actual) y la actualiza — usado por el botón "Editar" del panel
        Comentarios."""
        current = next((c for c in self._comments if c["id"] == comment_id), None)
        if current is None:
            return
        text, ok = QInputDialog.getMultiLineText(
            self, "Editar comentario", "Tu nota sobre el código seleccionado:",
            current["text"],
        )
        text = text.strip()
        if ok and text:
            self.edit_comment(comment_id, text)

    def edit_comment(self, comment_id, text):
        """Cambia el texto de un comentario ya existente, sin mover su
        posición en el código. Devuelve True si el comentario existía."""
        for comment in self._comments:
            if comment["id"] == comment_id:
                comment["text"] = text
                if self.file_path:
                    code_comments.update_comment_text(self.file_path, comment_id, text)
                self.commentsChanged.emit()
                return True
        return False

    def resolve_comment(self, comment_id):
        """Quita un comentario (del editor y de lo guardado en disco) —
        "resolverlo", al estilo de resolver un comentario en un PDF."""
        if self.file_path:
            code_comments.resolve_comment(self.file_path, comment_id)
        before = len(self._comments)
        self._comments = [c for c in self._comments if c["id"] != comment_id]
        if len(self._comments) != before:
            self._update_extra_selections()
            self.commentsChanged.emit()

    def goto_comment(self, comment_id):
        """Selecciona y centra en pantalla el bloque de código del
        comentario `comment_id`. Devuelve True si lo encontró."""
        for comment in self._comments:
            if comment["id"] == comment_id:
                self.setTextCursor(comment["cursor"])
                self.centerCursor()
                return True
        return False

    def comments(self):
        """Copia de la lista de comentarios activos de este editor:
        [{"id", "cursor", "text"}, ...] — usada por CommentsPanel."""
        return list(self._comments)

    def persist_comment_positions(self):
        """Antes de guardar o cerrar el archivo: vuelca a disco la línea
        ACTUAL de cada comentario (el QTextCursor vivo ya seguía los
        cambios en memoria; esto solo los refleja en lo persistido)."""
        if not self.file_path or not self._comments:
            return
        document = self.document()
        for comment in self._comments:
            cursor = comment["cursor"]
            start_line = document.findBlock(cursor.selectionStart()).blockNumber()
            end_line = document.findBlock(cursor.selectionEnd()).blockNumber()
            snippet = cursor.selectedText().replace("\u2029", "\n")
            code_comments.update_comment_position(
                self.file_path, comment["id"], start_line, end_line, snippet
            )

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        if self.textCursor().hasSelection():
            menu.addSeparator()
            comment_action = menu.addAction("Agregar comentario...")
            comment_action.triggered.connect(self.prompt_add_comment)
        menu.exec_(event.globalPos())

    # ------------------------------------------------------------------ #
    # Línea de tiempo (instantáneas periódicas, solo en memoria)
    # ------------------------------------------------------------------ #
    def _on_text_changed_for_timeline(self):
        if self._applying_timeline_restore:
            return  # este cambio lo disparamos nosotros (preview/restauración)
        if self._timeline_view_index is not None:
            # El usuario siguió editando desde un punto anterior: a partir
            # de ahora vuelve a ser "el presente" — las instantáneas que
            # había superado NO se borran, solo quedan atrás en la misma
            # línea de tiempo (siguen alcanzables deslizando hasta ahí).
            self._timeline_view_index = None

    def _timeline_tick(self):
        if self._timeline_view_index is not None:
            return  # viendo un punto pasado: no grabar nada mientras tanto
        text = self.toPlainText()
        if not self._timeline or text != self._timeline[-1][1]:
            self._timeline.append((time.time(), text))
            self.timelineUpdated.emit()

    def timeline_count(self):
        return len(self._timeline)

    def timeline_view_index(self):
        """None si está "en vivo" (siguiendo el presente); si no, el índice
        de la instantánea que se está viendo actualmente."""
        return self._timeline_view_index

    def timeline_label(self, index):
        if not (0 <= index < len(self._timeline)):
            return ""
        ts, _ = self._timeline[index]
        elapsed = max(0, time.time() - ts)
        if elapsed < 60:
            return f"hace {int(elapsed)}s"
        if elapsed < 3600:
            return f"hace {int(elapsed // 60)}min"
        return f"hace {int(elapsed // 3600)}h"

    def timeline_preview(self, index):
        """Muestra el contenido que tenía el archivo en la instantánea
        `index`, sin perder las instantáneas posteriores (quedan ahí para
        poder volver a verlas)."""
        if not (0 <= index < len(self._timeline)):
            return
        _, text = self._timeline[index]
        self._timeline_view_index = index
        self._apply_timeline_text(text)

    def timeline_go_live(self):
        """Vuelve a la instantánea más reciente ("el presente")."""
        if not self._timeline:
            return
        self._timeline_view_index = None
        _, text = self._timeline[-1]
        self._apply_timeline_text(text)

    def _apply_timeline_text(self, text):
        if self.toPlainText() == text:
            return
        self._applying_timeline_restore = True
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self._applying_timeline_restore = False

    # ------------------------------------------------------------------ #
    # Autocompletado
    # ------------------------------------------------------------------ #
    def _text_under_cursor(self):
        tc = self.textCursor()
        tc.select(QTextCursor.WordUnderCursor)
        return tc.selectedText()

    def _insert_completion(self, completion):
        tc = self.textCursor()
        extra = len(completion) - len(self._completer.completionPrefix())
        tc.movePosition(QTextCursor.Left)
        tc.movePosition(QTextCursor.EndOfWord)
        tc.insertText(completion[-extra:])
        self.setTextCursor(tc)

    # ------------------------------------------------------------------ #
    # Seleccionar siguiente ocurrencia (Ctrl+D, al estilo Sublime/VSCode)
    # ------------------------------------------------------------------ #
    def select_next_occurrence(self):
        """Si hay selección, busca y selecciona la siguiente aparición del
        mismo texto a partir del cursor (con vuelta al inicio si es
        necesario). Si no hay selección, selecciona primero la palabra bajo
        el cursor."""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.WordUnderCursor)
            if not cursor.hasSelection():
                return
            self.setTextCursor(cursor)
            return

        needle = cursor.selectedText()
        if not needle:
            return

        search_from = cursor.selectionEnd()
        found = self.document().find(needle, search_from)
        if found.isNull():
            # Vuelve a buscar desde el principio del documento (wrap-around).
            found = self.document().find(needle, 0)
        if not found.isNull():
            self.setTextCursor(found)

    # ------------------------------------------------------------------ #
    # Snippets con tab-stops
    # ------------------------------------------------------------------ #
    def _current_line_indent(self):
        block_text = self.textCursor().block().text()
        return block_text[: len(block_text) - len(block_text.lstrip(" \t"))]

    def insert_snippet(self, template):
        """Inserta `template` (con sintaxis ${N:...}/$N/$0) en la posición
        del cursor, reindentando sus líneas y dejando el cursor listo para
        recorrer sus tab-stops con Tab / Shift+Tab."""
        indent = self._current_line_indent()
        plain_text, tabstops = parse_snippet(template)
        plain_text, tabstops = apply_indent(plain_text, tabstops, indent)

        cursor = self.textCursor()
        insertion_start = cursor.position()
        cursor.insertText(plain_text)

        self._snippet_cursors = []
        for t in tabstops:
            tc = QTextCursor(self.document())
            tc.setPosition(insertion_start + t["start"])
            tc.setPosition(insertion_start + t["start"] + t["length"], QTextCursor.KeepAnchor)
            self._snippet_cursors.append(tc)
        self._snippet_index = 0
        if self._snippet_cursors:
            self.setTextCursor(self._snippet_cursors[0])

    def _advance_snippet(self, direction):
        self._snippet_index += direction
        if self._snippet_cursors and 0 <= self._snippet_index < len(self._snippet_cursors):
            self.setTextCursor(self._snippet_cursors[self._snippet_index])
        else:
            self._snippet_cursors = None
            self._snippet_index = 0

    def _try_expand_snippet(self):
        """Si la palabra justo antes del cursor es un disparador de snippet
        para el lenguaje actual, la reemplaza por el snippet expandido y
        devuelve True. Si no, no hace nada y devuelve False."""
        ext = os.path.splitext(self.filename)[1].lower()
        trigger_map = snippets_for_extension(ext)
        if not trigger_map:
            return False
        word = self._text_under_cursor()
        if not word or word not in trigger_map:
            return False
        tc = self.textCursor()
        tc.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(word))
        tc.removeSelectedText()
        self.setTextCursor(tc)
        self.insert_snippet(trigger_map[word])
        return True

    # ------------------------------------------------------------------ #
    # Ayuda de firma (signature help) para Python
    # ------------------------------------------------------------------ #
    def _maybe_show_signature_help(self):
        """Dispara _SignatureHelpWorker (Jedi corre en un hilo aparte, ver
        la clase arriba) en vez de llamar a signature_help() directo acá
        — si ya hay uno corriendo, se marca "pendiente" y se vuelve a
        pedir apenas termine (coalescido, mismo patrón que refresh_git_gutter
        y _refresh_outline en MainWindow), en vez de apilar varios hilos
        superpuestos mientras el usuario sigue escribiendo rápido."""
        self._signature_request_id += 1
        request_id = self._signature_request_id
        if self._signature_worker is not None and self._signature_worker.isRunning():
            self._signature_pending = True
            return
        cursor = self.textCursor()
        line = cursor.blockNumber() + 1
        column = cursor.positionInBlock()
        worker = _SignatureHelpWorker(
            self.toPlainText(), self.filename, line, column, request_id, self
        )
        worker.resultsReady.connect(self._on_signature_help_ready)
        worker.finished.connect(self._on_signature_worker_finished)
        self._signature_worker = worker
        worker.start()

    def _on_signature_worker_finished(self):
        worker = self._signature_worker
        self._signature_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._signature_pending:
            self._signature_pending = False
            self._maybe_show_signature_help()

    def _on_signature_help_ready(self, sig, request_id):
        if request_id != self._signature_request_id:
            return  # resultado obsoleto: ya se pidió otra cosa mientras tanto
        if sig:
            QToolTip.showText(self.mapToGlobal(self.cursorRect().bottomRight()), sig, self)
        else:
            QToolTip.hideText()

    # ------------------------------------------------------------------ #
    # Multi-cursor (Alt+clic) — ver mousePressEvent más abajo para cómo se
    # agregan/quitan los cursores extra, y _replicate_to_extra_cursors
    # para qué tan lejos llega la réplica (a propósito, no TODO lo que
    # hace keyPressEvent para el cursor principal: ver su docstring).
    # ------------------------------------------------------------------ #
    def clear_multi_cursor(self):
        if self._extra_cursors:
            self._extra_cursors = []
            self._update_multi_cursor_selections()

    def _update_multi_cursor_selections(self):
        """Dibuja un cursor "sintético" (una selección de 1 carácter con
        fondo de color) en la posición de cada cursor extra — QPlainTextEdit
        solo sabe dibujar UN cursor de verdad (el nativo), así que los
        demás se simulan así, igual que cualquier editor con multi-cursor
        tiene que hacer sobre un widget de texto normal."""
        self._multi_cursor_selections = []
        doc = self.document()
        accent = QColor(self._theme.get("terminal_input_fg", "#A6E22E"))
        for c in self._extra_cursors:
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(accent)
            fixed = QTextCursor(doc)
            pos = c.position()
            fixed.setPosition(pos)
            end = min(pos + 1, doc.characterCount() - 1)
            if end > pos:
                fixed.setPosition(end, QTextCursor.KeepAnchor)
            sel.cursor = fixed
            self._multi_cursor_selections.append(sel)
        self._update_extra_selections()

    def _is_replicable_key(self, event):
        """Qué teclas se replican en los cursores extra: escribir texto
        normal, Backspace, Delete y Enter (con un salto de línea simple,
        SIN la sangría automática inteligente que sí tiene el cursor
        principal — ver _replicate_to_extra_cursors). Todo lo demás (Tab,
        autocompletado, atajos con Ctrl, etc.) solo afecta al cursor
        principal mientras hay cursores extra — una limitación a
        propósito, para no arrastrar TODA la lógica especial del editor
        (autocierre de paréntesis, snippets...) a cada cursor extra de
        golpe y terminar con comportamientos raros difíciles de prever."""
        if event.key() in (Qt.Key_Backspace, Qt.Key_Delete, Qt.Key_Return, Qt.Key_Enter):
            return True
        if event.text() and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            return True
        return False

    def _replicate_to_extra_cursors(self, event):
        key = event.key()
        text = event.text()
        for c in self._extra_cursors:
            if key == Qt.Key_Backspace:
                if c.hasSelection():
                    c.removeSelectedText()
                else:
                    c.deletePreviousChar()
            elif key == Qt.Key_Delete:
                if c.hasSelection():
                    c.removeSelectedText()
                else:
                    c.deleteChar()
            elif key in (Qt.Key_Return, Qt.Key_Enter):
                if c.hasSelection():
                    c.removeSelectedText()
                c.insertText("\n")
            elif text:
                if c.hasSelection():
                    c.removeSelectedText()
                c.insertText(text)
        self._update_multi_cursor_selections()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and (event.modifiers() & Qt.AltModifier):
            cursor = self.cursorForPosition(event.pos())
            pos = cursor.position()
            same = [c for c in self._extra_cursors if c.position() == pos]
            if same:
                self._extra_cursors.remove(same[0])
            else:
                self._extra_cursors.append(QTextCursor(cursor))
            self._update_multi_cursor_selections()
            return
        if self._extra_cursors:
            self.clear_multi_cursor()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self._extra_cursors and event.key() == Qt.Key_Escape:
            self.clear_multi_cursor()
            return
        if self._extra_cursors and self._is_replicable_key(event):
            self._keyPressEvent_single(event)
            self._replicate_to_extra_cursors(event)
            return
        self._keyPressEvent_single(event)

    def _keyPressEvent_single(self, event):
        if event.modifiers() & Qt.ControlModifier and event.key() == Qt.Key_D:
            self.select_next_occurrence()
            return

        if self._completer.popup().isVisible():
            # Caso especial: si lo que hay justo antes del cursor es
            # exactamente un disparador de snippet (p. ej. "def", "for",
            # "class"...), Tab debe expandir la plantilla del snippet en
            # vez de aceptar una sugerencia de autocompletado — si no, el
            # popup se queda con la tecla Tab primero y la plantilla nunca
            # llega a mostrarse (bug reportado: "def" + Tab no hacía nada
            # porque el popup de autocompletado ya estaba visible).
            if event.key() == Qt.Key_Tab and not (event.modifiers() & Qt.ControlModifier):
                ext = os.path.splitext(self.filename)[1].lower()
                trigger_map = snippets_for_extension(ext)
                word = self._text_under_cursor()
                if word and trigger_map and word in trigger_map:
                    self._completer.popup().hide()
                    self._try_expand_snippet()
                    return
            # Deja que el popup maneje teclas de navegación.
            if event.key() in (
                Qt.Key_Enter, Qt.Key_Return, Qt.Key_Escape,
                Qt.Key_Tab, Qt.Key_Backtab,
            ):
                event.ignore()
                return

        if event.key() == Qt.Key_Escape and self._snippet_cursors:
            self._snippet_cursors = None
            self._snippet_index = 0
            return

        if event.key() == Qt.Key_Tab and not (event.modifiers() & Qt.ControlModifier):
            if self._snippet_cursors:
                self._advance_snippet(1)
                return
            if self._try_expand_snippet():
                return

        if event.key() == Qt.Key_Backtab and self._snippet_cursors:
            self._advance_snippet(-1)
            return

        # "Saltar" el cierre ya autocompletado en vez de duplicarlo: si el
        # cursor tiene justo delante el mismo carácter de cierre que se
        # acaba de escribir (p. ej. escribiste "(" --que autocompletó
        # "()"-- y ahora escribís el ")" real de "def f():"), simplemente
        # se mueve el cursor un lugar a la derecha en vez de insertar un
        # ")" de más. Sin esto, cada paréntesis/corchete/llave que el
        # usuario cierra "a mano" después de uno autocompletado deja un
        # cierre duplicado — y eso, en cascada, también rompía la
        # indentación automática de la línea siguiente (el Enter ya no
        # veía el "if ...:" o el "def ...():" tal cual, sino con un ')'
        # de sobra al final).
        closers = {")", "]", "}", '"', "'"}
        if event.text() in closers:
            cursor = self.textCursor()
            if not cursor.hasSelection():
                doc = self.document()
                pos = cursor.position()
                if doc.characterAt(pos) == event.text():
                    cursor.movePosition(QTextCursor.Right)
                    self.setTextCursor(cursor)
                    return

        # Autocierre simple de pares (paréntesis, llaves, comillas).
        # Nota: no filtramos por Shift aquí, porque en la mayoría de teclados
        # '"', '{' y '}' se escriben precisamente con Shift.
        pairs = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
        if event.text() in pairs:
            super().keyPressEvent(event)
            self.insertPlainText(pairs[event.text()])
            cursor = self.textCursor()
            cursor.movePosition(QTextCursor.Left)
            self.setTextCursor(cursor)
            return

        # Indentación automática: mantiene la sangría de la línea anterior,
        # y la aumenta si la línea "abre un bloque" (termina en ":" o "{").
        # Importante: para decidir si "abre un bloque" hay que mirar solo
        # lo que ya está escrito ANTES del cursor, no toda la línea — si
        # escribiste "def f(" el autocierre ya puso un ")" después del
        # cursor ("def f(|)"), y si se mirara la línea completa ("def
        # f()") nunca parecería terminar en "(" ni en ninguna de los
        # disparadores, aunque el usuario todavía esté llenando los
        # paréntesis (y, peor, una vez cerrado con ":" — "def f():|)" con
        # el ")" todavía después — la línea completa terminaría en ")" y
        # no en ":", así que nunca se detectaba el inicio de bloque).
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            cursor = self.textCursor()
            block_text = cursor.block().text()
            text_before_cursor = block_text[: cursor.positionInBlock()]
            indent = block_text[: len(block_text) - len(block_text.lstrip(" \t"))]
            extra = ""
            if text_before_cursor.rstrip().endswith((":", "{")):
                extra = "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent + extra)
            return

        is_shortcut = (event.modifiers() & Qt.ControlModifier) and event.key() == Qt.Key_Space
        if not is_shortcut:
            super().keyPressEvent(event)

        prefix = self._text_under_cursor()
        if is_shortcut or (len(prefix) >= 2 and event.text().isalnum()):
            self._trigger_completion(prefix)
        else:
            self._completer.popup().hide()

        if event.text() in ("(", ",", ")") or is_shortcut:
            self._maybe_show_signature_help()
        elif event.text() and event.text() not in (" ", "\t"):
            QToolTip.hideText()

    def _trigger_completion(self, prefix):
        """Dispara _CompletionWorker (get_completions corre en un hilo
        aparte) en vez de llamar a Jedi directo acá — mismo patrón
        coalescido que _maybe_show_signature_help: si ya hay un pedido
        corriendo, este se guarda como "pendiente" (con el prefijo más
        reciente) y se vuelve a disparar apenas el anterior termine."""
        self._completion_request_id += 1
        request_id = self._completion_request_id
        if self._completion_worker is not None and self._completion_worker.isRunning():
            self._completion_pending_prefix = prefix
            return
        cursor = self.textCursor()
        line = cursor.blockNumber() + 1  # Jedi usa líneas 1-indexadas
        column = cursor.positionInBlock()
        worker = _CompletionWorker(
            self.toPlainText(), self.filename, line, column, prefix, request_id, self
        )
        worker.resultsReady.connect(self._on_completion_ready)
        worker.finished.connect(self._on_completion_worker_finished)
        self._completion_worker = worker
        worker.start()

    def _on_completion_worker_finished(self):
        worker = self._completion_worker
        self._completion_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._completion_pending_prefix is not None:
            prefix = self._completion_pending_prefix
            self._completion_pending_prefix = None
            self._trigger_completion(prefix)

    def _on_completion_ready(self, suggestions, prefix, request_id):
        if request_id != self._completion_request_id:
            return  # resultado obsoleto: ya se pidió otra cosa mientras tanto
        if not suggestions:
            self._completer.popup().hide()
            return

        model = QStringListModel(suggestions, self._completer)
        self._completer.setModel(model)
        self._completer.setCompletionPrefix(prefix)
        self._completer.popup().setCurrentIndex(self._completer.completionModel().index(0, 0))

        cr = self.cursorRect()
        cr.setWidth(
            self._completer.popup().sizeHintForColumn(0)
            + self._completer.popup().verticalScrollBar().sizeHint().width()
        )
        self._completer.complete(cr)
