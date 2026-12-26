"""
Minimapa del archivo (como en Sublime Text / VS Code): una vista en
miniatura de TODO el documento a la derecha del editor, para ubicarse de
un vistazo en archivos largos y saltar con un clic.

El truco que lo hace simple y sin tener que reimplementar el resaltado
de sintaxis a mano: el minimapa usa un CLON del QTextDocument del editor
real (`editor.document().clone(...)`), reclonado solo, con un pequeño
debounce (ver CodeEditor._minimap_sync_timer en editor_widget.py), cada
vez que el texto cambia — el clon ya trae encima todo el resaltado de
Pygments tal cual estaba en el documento original, sin tener que volver
a correr el resaltador a mano.

OJO, esto NO comparte literalmente la MISMA instancia de QTextDocument
que el editor real (`setDocument(editor.document())`, como se hacía
antes) — eso se probó y se sacó a propósito: Qt guarda varias
propiedades "del documento" (no por widget) que CUALQUIER vista que
comparta ese documento puede pisarle a las demás, entre ellas el
cursorWidth (ver el comentario más abajo, el bug real detrás de "no se
ve la rallita que sale cuando uno escribe") y, la que importa acá, la
FUENTE POR DEFECTO del documento (`document().defaultFont()`): esa es
la que de verdad usa Qt para pintar el tamaño del texto en pantalla,
no el `QFont` que cada widget tiene seteado con `setFont()` (eso solo
afecta métricas propias del widget — ancho de tabulación, área de
números de línea — pero NO lo que se ve). Como acá el minimapa necesita
un tamaño de letra minúsculo y el editor real necesita el tamaño normal,
y ambos no pueden tener valores distintos de una propiedad que vive UNA
sola vez por documento, la única forma de que el editor real conserve
SU tamaño de letra sin que el minimapa se lo pise es que cada uno tenga
su PROPIO QTextDocument — de ahí el clon.

Un detalle de Qt al clonar: QTextDocument.clone() devuelve el documento
con el layout "genérico" (el que usa QTextEdit), no el
QPlainTextDocumentLayout especializado que espera un QPlainTextEdit —
hay que asignárselo a mano (ver _cloned_document_for_minimap) o Qt se
queja y el minimapa queda vacío/roto."""
from PyQt5.QtWidgets import QPlainTextEdit, QPlainTextDocumentLayout
from PyQt5.QtGui import QFont
from PyQt5.QtCore import Qt, pyqtSignal

MINIMAP_WIDTH = 90
MINIMAP_FONT_POINT_SIZE = 2


class MinimapWidget(QPlainTextEdit):
    clickedLine = pyqtSignal(int)  # línea 1-indexada

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self._editor = editor
        # Clon independiente del documento del editor — NO
        # setDocument(editor.document()) a secas (ver el docstring del
        # módulo): comparti la misma instancia hacía que, al ponerle acá
        # un tamaño de letra minúsculo, el editor REAL también se
        # quedara con el texto minúsculo (su propio código se veía
        # diminuto apenas se abría la app), porque defaultFont() es una
        # propiedad del documento, no del widget.
        self.setDocument(self._cloned_document_for_minimap())
        self.setReadOnly(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedWidth(MINIMAP_WIDTH)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        # setCursorWidth(0) acá es seguro: al tener su PROPIO documento
        # (clonado, no compartido), esta propiedad ya no se filtra hacia
        # el editor real. De todos modos no hace falta: con ReadOnly +
        # NoFocus + NoTextInteraction el minimapa nunca gana foco de
        # teclado, así que Qt nunca le dibuja un cursor propio.
        self._apply_minimap_font()
        self.setFrameStyle(0)

        editor.verticalScrollBar().valueChanged.connect(self._follow_editor_scroll)
        editor.verticalScrollBar().rangeChanged.connect(lambda *_: self._follow_editor_scroll())

    def _apply_minimap_font(self):
        font = QFont(self._editor.font())
        font.setPointSize(MINIMAP_FONT_POINT_SIZE)
        self.setFont(font)
        # self.setFont() por sí solo no alcanza: Qt lo trata como un
        # no-op si el QFont es IGUAL al que el widget ya tenía puesto
        # (pasa justo acá, siempre pedimos el mismo tamaño minúsculo),
        # aunque el documento por debajo haya cambiado (ver
        # sync_content) — entonces la fuente chica nunca llegaba a
        # aplicarse sobre el documento recién clonado y el minimapa se
        # quedaba mostrando el tamaño grande del editor real. Fijar acá
        # el defaultFont directamente sobre EL DOCUMENTO evita ese
        # atajo y funciona siempre, haya cambiado el QFont o no.
        self.document().setDefaultFont(font)

    def _cloned_document_for_minimap(self):
        """Clona el documento del editor real y le pone el
        QPlainTextDocumentLayout que un QPlainTextEdit necesita —
        QTextDocument.clone() por sí solo devuelve el layout "genérico"
        (el de QTextEdit), y sin este paso Qt avisa que no lo soporta y
        el minimapa queda vacío."""
        doc = self._editor.document().clone(self)
        doc.setDocumentLayout(QPlainTextDocumentLayout(doc))
        return doc

    def sync_content(self):
        """Reclona el documento del editor real (con su resaltado de
        Pygments ya aplicado) para reflejar el texto actual. Se llama
        con un pequeño debounce cada vez que el editor cambia (ver
        CodeEditor._minimap_sync_timer) — reclonar en CADA tecla sería
        caro en archivos largos (~14ms en uno de 2100 líneas), así que
        se espera una breve pausa de tipeo, igual que el linter.

        Clonar crea una instancia de documento NUEVA, así que hay que
        volver a aplicarle acá el tamaño de letra minúsculo (si no,
        hereda el tamaño grande del documento original) y volver a
        ubicar el scroll en la fracción donde estaba, porque un
        documento nuevo arranca con el scroll en cero. El clon ANTERIOR
        queda huérfano (nadie más lo referencia, el editor real tiene el
        suyo propio aparte) — en una sesión larga, con ediciones
        constantes, dejarlo vivo para siempre acumularía un documento
        completo por cada pausa de tipeo. Se lo borra con deleteLater()
        apenas el nuevo ya está puesto."""
        old_doc = self.document()
        self.setDocument(self._cloned_document_for_minimap())
        self._apply_minimap_font()
        self._follow_editor_scroll()
        old_doc.deleteLater()
        self._follow_editor_scroll()

    def apply_theme(self, theme: dict):
        bg = theme.get("line_number_bg", "#272822")
        fg = theme.get("line_number_fg", "#75715E")
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {bg}; color: {fg}; "
            f"border-left: 1px solid #555; }}"
        )

    def _follow_editor_scroll(self, *_):
        """El minimapa sigue la posición de scroll del editor real,
        expresada como fracción (0.0 a 1.0) de su propio rango — así,
        aunque el minimapa tenga su propio scrollbar interno (oculto),
        siempre muestra aproximadamente la misma franja del documento
        que se está viendo en el editor real."""
        ebar = self._editor.verticalScrollBar()
        frac = (ebar.value() / ebar.maximum()) if ebar.maximum() else 0.0
        mbar = self.verticalScrollBar()
        mbar.setValue(int(frac * mbar.maximum()))

    def mousePressEvent(self, event):
        cursor = self.cursorForPosition(event.pos())
        self.clickedLine.emit(cursor.blockNumber() + 1)

    def wheelEvent(self, event):
        """Scrollear sobre el minimapa scrollea el editor real (no tiene
        sentido que el minimapa se desplace de forma independiente)."""
        bar = self._editor.verticalScrollBar()
        delta = event.angleDelta().y()
        bar.setValue(bar.value() - delta // 2)
        event.accept()
