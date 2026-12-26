"""Panel 'Comentarios': la lista de anotaciones pendientes sobre el
archivo activo, al estilo del panel de comentarios de un lector de PDF.

Selecciona un bloque de código en el editor y usa clic derecho →
"Agregar comentario..." (o Ctrl+Alt+M) para dejar una nota; aparece aquí
como una tarjeta con la línea, un fragmento del código y tu nota. Haz
clic en la tarjeta para saltar directo a ese bloque en el editor, y en
"Resolver" para quitarla — de la lista y del código, igual que resolver
un comentario en un PDF."""
import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QFrame,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal

_CARD_STYLE_NORMAL = (
    "_CommentCard { background-color: #3E3D32; border: 1px solid #75715E; "
    "border-radius: 4px; }"
    "_CommentCard:hover { border: 1px solid #66D9EF; }"
)
_CARD_STYLE_FLASH = (
    "_CommentCard { background-color: #3E3D32; border: 2px solid #66D9EF; "
    "border-radius: 4px; }"
)


class _CommentCard(QFrame):
    # Se emiten con el id del comentario (ver code_comments.py).
    jumpRequested = pyqtSignal(str)
    resolveRequested = pyqtSignal(str)
    editRequested = pyqtSignal(str)

    def __init__(self, comment_id, line_label, snippet, text, parent=None):
        super().__init__(parent)
        self._id = comment_id
        self.setFrameShape(QFrame.StyledPanel)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(_CARD_STYLE_NORMAL)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        line_lbl = QLabel(line_label)
        line_lbl.setStyleSheet("color: #66D9EF; font-weight: bold; border: none;")
        header.addWidget(line_lbl, stretch=1)
        edit_btn = QPushButton("Editar")
        edit_btn.setToolTip("Cambia el texto de esta nota, sin tocar el código al que está ligada.")
        edit_btn.clicked.connect(lambda: self.editRequested.emit(self._id))
        header.addWidget(edit_btn)
        resolve_btn = QPushButton("Resolver")
        resolve_btn.setToolTip("Marca este comentario como resuelto y lo quita (del panel y del código).")
        resolve_btn.clicked.connect(lambda: self.resolveRequested.emit(self._id))
        header.addWidget(resolve_btn)
        layout.addLayout(header)

        if snippet:
            preview = snippet if len(snippet) < 160 else snippet[:157] + "..."
            snippet_lbl = QLabel(preview)
            snippet_lbl.setWordWrap(True)
            snippet_lbl.setStyleSheet(
                "color: #A6A6A6; font-family: monospace; font-size: 10px; border: none; "
                "background-color: #2E2D26; padding: 4px; border-radius: 3px;"
            )
            layout.addWidget(snippet_lbl)

        text_lbl = QLabel(text)
        text_lbl.setWordWrap(True)
        text_lbl.setStyleSheet("color: #F8F8F2; border: none;")
        layout.addWidget(text_lbl)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.jumpRequested.emit(self._id)
        super().mousePressEvent(event)


class CommentsPanel(QWidget):
    # Se emiten con el id del comentario, para que MainWindow actúe sobre
    # el editor activo (saltar a él / editarlo / resolverlo).
    jumpRequested = pyqtSignal(str)
    resolveRequested = pyqtSignal(str)
    editRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._editor = None
        self._cards = {}  # id del comentario -> _CommentCard, para scroll_to()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        self.info_label = QLabel(
            "Abre un archivo, selecciona un bloque de código y usa clic "
            "derecho → 'Agregar comentario...' para dejar una nota aquí."
        )
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._container = QWidget()
        self._container_layout = QVBoxLayout(self._container)
        self._container_layout.setAlignment(Qt.AlignTop)
        self._container_layout.setSpacing(6)
        self._container_layout.addStretch()
        self._scroll.setWidget(self._container)
        layout.addWidget(self._scroll, stretch=1)

    def set_editor(self, editor):
        """Cambia de qué CodeEditor (la pestaña activa) se muestran los
        comentarios — se reconecta a su señal commentsChanged para
        refrescarse solo cuando se agregue/resuelva uno."""
        if self._editor is not None:
            try:
                self._editor.commentsChanged.disconnect(self._refresh)
            except TypeError:
                pass
        self._editor = editor
        if editor is not None:
            editor.commentsChanged.connect(self._refresh)
        self._refresh()

    def _clear_cards(self):
        # El layout siempre termina en un addStretch(); solo se quitan las
        # tarjetas (todo lo que haya ANTES de ese último stretch).
        while self._container_layout.count() > 1:
            item = self._container_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def scroll_to(self, comment_id):
        """Hace visible la tarjeta de `comment_id` (desplazando el panel
        si hace falta) y la resalta un momento — usada cuando se hace
        clic en el icono de comentario en el margen del editor (ver
        MainWindow._reveal_comment)."""
        card = self._cards.get(comment_id)
        if card is None:
            return
        self._scroll.ensureWidgetVisible(card)
        card.setStyleSheet(_CARD_STYLE_FLASH)
        QTimer.singleShot(900, lambda c=card: self._unflash(c))

    def _unflash(self, card):
        try:
            card.setStyleSheet(_CARD_STYLE_NORMAL)
        except RuntimeError:
            pass  # la tarjeta ya no existe (se resolvió o se refrescó el panel)

    def _refresh(self):
        self._clear_cards()
        self._cards = {}
        if self._editor is None:
            self.info_label.setText(
                "Abre un archivo, selecciona un bloque de código y usa clic "
                "derecho → 'Agregar comentario...' para dejar una nota aquí."
            )
            return

        name = os.path.basename(self._editor.filename)
        comments = self._editor.comments()
        if not comments:
            self.info_label.setText(
                f"'{name}' no tiene comentarios pendientes.\n"
                "Selecciona un bloque de código y usa clic derecho → "
                "'Agregar comentario...' (o Ctrl+Alt+M) para dejar una nota."
            )
            return

        plural = "s" if len(comments) != 1 else ""
        self.info_label.setText(f"{len(comments)} comentario{plural} en '{name}':")

        ordered = sorted(comments, key=lambda c: c["cursor"].selectionStart())
        for c in ordered:
            cursor = c["cursor"]
            document = cursor.document()
            start_line = document.findBlock(cursor.selectionStart()).blockNumber() + 1
            end_line = document.findBlock(cursor.selectionEnd()).blockNumber() + 1
            line_label = (
                f"Líneas {start_line}–{end_line}" if end_line > start_line
                else f"Línea {start_line}"
            )
            snippet = cursor.selectedText().replace("\u2029", "\n")

            card = _CommentCard(c["id"], line_label, snippet, c["text"], self._container)
            card.jumpRequested.connect(self.jumpRequested.emit)
            card.resolveRequested.connect(self.resolveRequested.emit)
            card.editRequested.connect(self.editRequested.emit)
            self._container_layout.insertWidget(self._container_layout.count() - 1, card)
            self._cards[c["id"]] = card
