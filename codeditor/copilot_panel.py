"""Panel dock del Copiloto de IA: un chat conversacional (estilo Claude
Code) que puede explicar código, responder preguntas o editarlo si se le
pide, en un hilo aparte (la llamada de red puede tardar varios segundos)
para no congelar la interfaz.

"Explicar código (IA)" y "Corregir código (IA)" (menú `Código →` o
`Ctrl+Alt+E`/`Ctrl+Alt+C`) siguen existiendo como atajos que disparan el
mismo flujo (ver `trigger()`), pero ya no tienen un botón propio en el
panel — todo pasa ahora por el chat de abajo.

Las respuestas (texto libre, explicaciones y el código que la IA
proponga) se muestran con un formato de "código resaltado" (fondo
oscuro, fuente monoespaciada) igual al que usan ChatGPT, DeepSeek, etc.
en su chat, en vez de texto plano sin diferenciar — ver
`_markdown_to_html()` más abajo.

Cuando la IA propone una edición (`corrected_code`), en vez de mostrar
solo el código nuevo se muestra un "diff" línea a línea contra el
código original: lo que se quita resaltado en rojo (tachado) y lo que
se agrega resaltado en verde — ver `_diff_block_html()`. Al presionar
"Aplicar cambios" ese diff se reemplaza por el código final limpio (sin
las líneas rojas), igual que hace un editor de control de versiones
cuando se acepta un cambio."""
import difflib
import html
import re

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QTextEdit,
    QProgressBar, QLineEdit,
)
from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtGui import QTextCursor

from .ai_copilot import explain_code, fix_code, ask_question

# --- Formato "estilo ChatGPT/DeepSeek" para la salida del chat ----------
#
# Las respuestas del modelo suelen venir en Markdown simple (bloques
# ```código```, `código en línea`, **negrita**). QTextEdit no entiende
# Markdown, pero sí un subconjunto de HTML — así que estas funciones
# convierten lo primero en lo segundo, para que el código se vea como un
# bloque resaltado (fondo oscuro, fuente monoespaciada) en vez de texto
# plano mezclado con el resto de la respuesta.
_FENCE_BLOCK_RE = re.compile(r"```[ \t]*([A-Za-z0-9_+#-]*)[ \t]*\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")

_CODE_FONT = "'Consolas','Courier New',monospace"


def _code_block_html(code, lang=""):
    """Dibuja `code` como una tarjeta de fondo oscuro con fuente
    monoespaciada, igual al bloque de código que muestran ChatGPT o
    DeepSeek en su chat. QTextEdit (a diferencia de un navegador) no
    conserva el fondo de un <div> con CSS al reinterpretarlo — pero sí el
    de una celda de tabla con el atributo HTML clásico `bgcolor`, así que
    se usa una tabla de una sola celda en vez de un <div> con estilo."""
    code = code.rstrip("\n")
    escaped = html.escape(code).replace("\n", "<br>")
    etiqueta = (
        f'<span style="color:#9aa0a6; font-size:11px;">{html.escape(lang)}</span><br>'
        if lang else ""
    )
    return (
        '<table border="0" cellspacing="0" cellpadding="8" width="100%" '
        'style="margin:6px 0;"><tr><td bgcolor="#1e1e1e">'
        f'{etiqueta}'
        f'<span style="font-family:{_CODE_FONT}; font-size:13px; color:#d4d4d4;">'
        f'{escaped}</span></td></tr></table>'
    )


def _inline_markdown_html(text):
    """Para texto que NO es un bloque ```: resalta `código en línea` y
    **negrita**, y convierte saltos de línea a <br>."""
    escaped = html.escape(text)
    escaped = _INLINE_CODE_RE.sub(
        lambda m: (
            '<code style="background-color:#3c3c3c; color:#e8c585; '
            f'font-family:{_CODE_FONT}; padding:1px 4px; border-radius:3px;">'
            + m.group(1) + '</code>'
        ),
        escaped,
    )
    escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
    return escaped.replace("\n", "<br>")


def _markdown_to_html(text):
    """Convierte el Markdown simple que suelen usar los modelos de IA
    (bloques ```código```, `código en línea`, **negrita**) al HTML que
    entiende QTextEdit, separando el código (en tarjetas oscuras con
    fuente monoespaciada) del resto del texto."""
    pieces = []
    last_end = 0
    for match in _FENCE_BLOCK_RE.finditer(text):
        before = text[last_end:match.start()]
        if before.strip():
            pieces.append(_inline_markdown_html(before))
        pieces.append(_code_block_html(match.group(2), match.group(1).strip()))
        last_end = match.end()
    remainder = text[last_end:]
    if remainder.strip() or not pieces:
        pieces.append(_inline_markdown_html(remainder))
    return "".join(pieces)


def _diff_line_html(line, kind):
    """Una línea del diff: `kind` es 'delete' (se quita, rojo tachado),
    'insert' (se agrega, verde) o None (sin cambios, color normal)."""
    escaped = html.escape(line) if line else "&nbsp;"
    if kind == "delete":
        return (
            '<span style="background-color:#4b1113; color:#ffb3b3; '
            'text-decoration:line-through;">- ' + escaped + '</span>'
        )
    if kind == "insert":
        return (
            '<span style="background-color:#113d1d; color:#9df2ad;">'
            '+ ' + escaped + '</span>'
        )
    return '<span style="color:#9a9a9a;">&nbsp;&nbsp;' + escaped + '</span>'


def _diff_block_html(old_code, new_code, lang=""):
    """Arma el 'diff' línea a línea entre el código original (`old_code`,
    lo que se le mandó a la IA) y el código que propone (`new_code`),
    resaltando en ROJO (tachado) lo que se quita y en VERDE lo que se
    agrega — como un diff de control de versiones — para que se vea de
    un vistazo qué cambió, en vez de tener que comparar dos bloques de
    código completos a mano."""
    old_lines = (old_code or "").rstrip("\n").split("\n")
    new_lines = (new_code or "").rstrip("\n").split("\n")
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)

    rendered = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            rendered.extend(_diff_line_html(line, None) for line in old_lines[i1:i2])
        else:
            if tag in ("delete", "replace"):
                rendered.extend(_diff_line_html(line, "delete") for line in old_lines[i1:i2])
            if tag in ("insert", "replace"):
                rendered.extend(_diff_line_html(line, "insert") for line in new_lines[j1:j2])

    etiqueta = (
        f'<span style="color:#9aa0a6; font-size:11px;">{html.escape(lang)}</span><br>'
        if lang else ""
    )
    return (
        '<table border="0" cellspacing="0" cellpadding="8" width="100%" '
        'style="margin:6px 0;"><tr><td bgcolor="#1e1e1e">'
        f'{etiqueta}'
        f'<span style="font-family:{_CODE_FONT}; font-size:13px;">'
        f'{"<br>".join(rendered)}</span></td></tr></table>'
    )


def _chat_turn_html(label, body_html, label_color):
    """Una línea del chat con la etiqueta ('Tú' / 'IA (proveedor)') en
    negrita y color, seguida del cuerpo ya convertido a HTML."""
    return (
        f'<div style="margin:4px 0;"><b style="color:{label_color};">'
        f'{html.escape(label)}:</b> {body_html}</div>'
    )


class _CopilotWorker(QThread):
    done = pyqtSignal(object)  # CopilotResult

    def __init__(self, mode, code, filename, parent=None, question=None):
        super().__init__(parent)
        self.mode = mode  # "explain", "fix" o "chat"
        self.code = code
        self.filename = filename
        self.question = question  # solo para mode == "chat"

    def run(self):
        if self.mode == "fix":
            result = fix_code(self.code, self.filename)
        elif self.mode == "chat":
            result = ask_question(self.code, self.filename, self.question)
        else:
            result = explain_code(self.code, self.filename)
        self.done.emit(result)


_STATUS_PLACEHOLDER = (
    "Selecciona código (o deja el cursor en el archivo) y escríbele al "
    "chat de abajo — puede explicar, responder preguntas o editar el "
    "código que le pidas."
)


class CopilotPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._last_result = None
        self._pending_code = ""  # el código que se mandó en la última petición (para el diff)
        # Turnos del chat como fragmentos de HTML (se re-renderizan juntos
        # con setHtml() cada vez, en vez de ir solo agregando texto, para
        # poder REEMPLAZAR un turno ya mostrado — p. ej. cuando se aplica
        # un cambio y el diff en rojo/verde debe convertirse en el código
        # final, sin las líneas rojas).
        self._turns = []
        self._diff_turn_index = None  # índice en self._turns del diff pendiente de aplicar

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        controls = QHBoxLayout()
        self.apply_btn = QPushButton("Aplicar cambios", self)
        self.apply_btn.setEnabled(False)
        self.apply_btn.setToolTip(
            "Reemplaza el código enviado (la selección, o todo el archivo) "
            "por la edición que propuso la IA en el chat."
        )
        controls.addWidget(self.apply_btn)
        controls.addStretch(1)
        self.clear_btn = QPushButton("Limpiar chat", self)
        self.clear_btn.setToolTip(
            "Borra toda la conversación con el Copiloto IA (no afecta el "
            "código del editor)."
        )
        self.clear_btn.clicked.connect(self._on_clear_clicked)
        controls.addWidget(self.clear_btn)
        layout.addLayout(controls)

        self.status_label = QLabel(_STATUS_PLACEHOLDER, self)
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #75715E;")
        layout.addWidget(self.status_label)

        # Modelo que respondió la última petición, y una barra de progreso
        # con el gasto de tokens de esa respuesta contra el límite
        # disponible para ella (ver free_llm.ask_with_usage).
        self.model_label = QLabel("", self)
        self.model_label.setStyleSheet("color: #75715E; font-style: italic;")
        self.model_label.setVisible(False)
        layout.addWidget(self.model_label)

        self.tokens_bar = QProgressBar(self)
        self.tokens_bar.setRange(0, 100)
        self.tokens_bar.setTextVisible(True)
        self.tokens_bar.setVisible(False)
        layout.addWidget(self.tokens_bar)

        self.output = QTextEdit(self)
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("La respuesta de la IA aparecerá aquí...")
        layout.addWidget(self.output, stretch=1)

        # Chat libre: el usuario puede escribir cualquier pregunta (sobre
        # el código abierto, o algo general) en vez de solo usar los
        # botones de arriba.
        chat_row = QHBoxLayout()
        self.chat_input = QLineEdit(self)
        self.chat_input.setPlaceholderText(
            "Pídele algo a la IA: explicar, responder una pregunta, o "
            "editar el código seleccionado..."
        )
        self.chat_input.returnPressed.connect(self._start_chat)
        chat_row.addWidget(self.chat_input, stretch=1)

        self.send_btn = QPushButton("Enviar", self)
        self.send_btn.clicked.connect(self._start_chat)
        chat_row.addWidget(self.send_btn)
        layout.addLayout(chat_row)

        self.apply_btn.clicked.connect(self._on_apply_clicked)

        self._on_get_source = None   # callback() -> (code, filename) o None
        self._on_apply_fix = None    # callback(corrected_code)

    def set_source_callback(self, callback):
        """`callback()` debe devolver (código, nombre_de_archivo) a partir
        del editor activo (la selección si hay una, si no todo el
        documento), o None si no hay nada que analizar."""
        self._on_get_source = callback

    def set_apply_callback(self, callback):
        """`callback(codigo_corregido)` reemplaza en el editor activo lo
        mismo que se envió a corregir (la selección o todo el documento)
        por el código corregido."""
        self._on_apply_fix = callback

    def trigger(self, mode):
        """Dispara 'explain' o 'fix' desde fuera del panel (atajo de
        teclado `Ctrl+Alt+E`/`Ctrl+Alt+C`, o un ítem de menú/paleta de
        comandos) — ya no hay un botón propio para esto en el panel, todo
        lo demás pasa por el chat."""
        self._start(mode)

    def _render_turns(self):
        """Vuelve a dibujar TODOS los turnos del chat de una vez (en vez
        de solo agregar el último), para poder reemplazar uno ya
        mostrado — necesario para que 'Aplicar cambios' pueda quitar el
        diff en rojo/verde y dejar solo el código final."""
        self.output.setHtml("".join(self._turns))
        self.output.moveCursor(QTextCursor.End)

    def _push_turn(self, html_fragment):
        """Agrega un turno más al final del chat (sin borrar lo
        anterior)."""
        self._turns.append(html_fragment)
        self._render_turns()

    def _reset_turns(self, html_fragment=None):
        """Empieza una conversación nueva: borra los turnos anteriores
        (usado por 'explain'/'fix', que no acumulan como el chat libre)."""
        self._turns = [html_fragment] if html_fragment is not None else []
        self._diff_turn_index = None
        self._render_turns()

    def _on_clear_clicked(self):
        """Botón 'Limpiar chat': borra toda la conversación mostrada y
        cualquier edición pendiente de aplicar — no toca el código del
        editor, solo el historial de este panel."""
        self._reset_turns()
        self._last_result = None
        self._pending_code = ""
        self.apply_btn.setEnabled(False)
        self.model_label.setVisible(False)
        self.model_label.setText("")
        self.tokens_bar.setVisible(False)
        self.status_label.setText(_STATUS_PLACEHOLDER)

    def _start(self, mode):
        if self._on_get_source is None:
            return
        source = self._on_get_source()
        if source is None:
            return
        code, filename = source
        self._pending_code = code

        self._reset_turns()
        verbo = "Corrigiendo" if mode == "fix" else "Explicando"
        self._begin_request(mode, code, filename, status=f"{verbo} con IA... (puede tardar unos segundos)")

    def _start_chat(self):
        question = self.chat_input.text().strip()
        if not question:
            return
        # El chat no exige código: si no hay editor abierto o está vacío,
        # se envía igual la pregunta sola (p. ej. una duda general).
        source = self._on_get_source() if self._on_get_source else None
        code, filename = source if source is not None else ("", "")
        self._pending_code = code

        self.chat_input.clear()
        self._push_turn(_chat_turn_html("Tú", _inline_markdown_html(question), "#569cd6"))
        self._begin_request(
            "chat", code, filename, status="Preguntando a la IA... (puede tardar unos segundos)",
            question=question,
        )

    def _begin_request(self, mode, code, filename, status, question=None):
        self.apply_btn.setEnabled(False)
        self.send_btn.setEnabled(False)
        self.chat_input.setEnabled(False)
        self.model_label.setVisible(False)
        self.tokens_bar.setVisible(False)
        self.status_label.setText(status)

        worker = _CopilotWorker(mode, code, filename, self, question=question)
        worker.done.connect(lambda result: self._on_done(mode, result))
        self._worker = worker
        worker.start()

    def _on_done(self, mode, result):
        self.send_btn.setEnabled(True)
        self.chat_input.setEnabled(True)
        self._last_result = result

        if not result.ok:
            self.status_label.setText(result.error)
            if mode == "chat":
                self._push_turn(
                    f'<div style="color:#f14c4c;">(Error: {html.escape(result.error)})</div>'
                )
            return

        self._update_usage_display(result)
        if mode == "chat":
            self._push_turn(
                _chat_turn_html(
                    f"IA ({result.provider})", _markdown_to_html(result.text), "#4ec9b0",
                )
            )
            if result.corrected_code is not None:
                self.apply_btn.setEnabled(True)
                self._diff_turn_index = len(self._turns)
                self._push_turn(_diff_block_html(self._pending_code, result.corrected_code))
                self._push_turn(
                    '<div style="color:#9aa0a6; font-style:italic; margin:0 0 10px 0;">'
                    "Cambio propuesto (en rojo lo que se quita, en verde lo que se agrega) "
                    "— presiona 'Aplicar cambios' para reemplazarlo en el editor.</div>"
                )
                self.status_label.setText(
                    f"Edición lista ({result.provider}). Revisa el cambio (rojo = se "
                    "quita, verde = se agrega) y presiona 'Aplicar cambios' para aplicarlo."
                )
            else:
                self.status_label.setText(f"Listo ({result.provider}).")
            return

        self._reset_turns(_markdown_to_html(result.text))
        if mode == "fix" and result.corrected_code is not None:
            self.apply_btn.setEnabled(True)
            self._diff_turn_index = len(self._turns)
            self._push_turn(_diff_block_html(self._pending_code, result.corrected_code))
            self.status_label.setText(
                f"Corrección lista ({result.provider}). Revisa el cambio (rojo = se "
                "quita, verde = se agrega) y presiona 'Aplicar cambios' para reemplazarlo."
            )
        elif mode == "fix":
            self.status_label.setText(
                f"La IA respondió ({result.provider}), pero no en el formato "
                "esperado para aplicar un cambio automático — revisa la "
                "explicación de todas formas."
            )
        else:
            self.status_label.setText(f"Listo ({result.provider}).")

    def _update_usage_display(self, result):
        """Muestra qué modelo respondió y, si el proveedor reportó uso de
        tokens, una barra de progreso con los tokens de respuesta gastados
        contra el límite disponible para esa llamada."""
        self.model_label.setText(f"Modelo: {result.provider or '—'}")
        self.model_label.setVisible(True)

        usage = result.usage or {}
        limit = usage.get("max_tokens")
        completion = usage.get("completion_tokens")
        total = usage.get("total_tokens")

        if not limit:
            self.tokens_bar.setVisible(False)
            return

        self.tokens_bar.setVisible(True)
        if completion is not None:
            pct = max(0, min(100, round(completion / limit * 100))) if limit else 0
            self.tokens_bar.setValue(pct)
            extra = f" · total: {total}" if total is not None else ""
            self.tokens_bar.setFormat(f"{completion}/{limit} tokens de respuesta (%p%){extra}")
        else:
            # El proveedor no reportó 'usage': se muestra el límite
            # disponible, pero no se puede saber cuánto se gastó.
            self.tokens_bar.setValue(0)
            self.tokens_bar.setFormat(f"Tokens disponibles: {limit} (el proveedor no reporta gasto)")

    def _on_apply_clicked(self):
        if self._on_apply_fix is None or self._last_result is None:
            return
        if self._last_result.corrected_code is None:
            return
        self._on_apply_fix(self._last_result.corrected_code)
        self.apply_btn.setEnabled(False)
        if self._diff_turn_index is not None:
            # Ya se aplicó: se reemplaza el diff (con las líneas en rojo
            # tachadas) por el código final limpio, para que el chat no
            # siga mostrando como "pendiente de quitar" algo que ya no
            # está en el archivo.
            self._turns[self._diff_turn_index] = _code_block_html(self._last_result.corrected_code)
            self._diff_turn_index = None
            self._render_turns()
        self.status_label.setText("Cambios aplicados.")
