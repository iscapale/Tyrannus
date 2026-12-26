"""
Resaltado de sintaxis multi-lenguaje usando Pygments.
Funciona para Python, JavaScript, HTML, CSS, Bash, Rust y muchos otros,
detectando el lenguaje automáticamente por la extensión del archivo.
Los colores vienen del tema activo (codeditor.theme_manager), así que
cambiar de tema recolorea el código sin reiniciar la app.
"""
from PyQt5.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor, QFont

from pygments import lex
from pygments.lexers import get_lexer_for_filename, TextLexer
from pygments.token import Token

from .theme_manager import get_theme, DEFAULT_THEME

# Pygments distingue muchos subtipos de token; los agrupamos en categorías
# simples que cada tema sabe colorear (ver THEMES[...]["syntax"] en theme_manager).
_TOKEN_CATEGORY = {
    Token.Keyword: "keyword",
    Token.Keyword.Constant: "keyword_constant",
    Token.Keyword.Declaration: "keyword",
    Token.Keyword.Namespace: "keyword",
    Token.Name.Builtin: "builtin",
    Token.Name.Function: "function",
    Token.Name.Class: "class",
    Token.Name.Decorator: "function",
    Token.Name.Tag: "keyword",
    Token.Name.Attribute: "function",
    Token.String: "string",
    Token.Number: "number",
    Token.Operator: "operator",
    Token.Comment: "comment",
    Token.Punctuation: "punctuation",
    Token.Error: "text",
    Token.Text: "text",
}


def _category_for(token_type):
    t = token_type
    while t is not None:
        if t in _TOKEN_CATEGORY:
            return _TOKEN_CATEGORY[t]
        t = t.parent
    return "text"


class PygmentsHighlighter(QSyntaxHighlighter):
    def __init__(self, document, filename="untitled.txt", theme=None, plain_mode=False):
        super().__init__(document)
        self._theme = theme or get_theme(DEFAULT_THEME)
        # plain_mode (archivos "grandes", ver main_window.py: open_path /
        # editor_widget.py: CodeEditor(large_file=...)): no tokeniza NADA
        # con Pygments — ni siquiera con TextLexer, que igual tendría que
        # recorrer cada línea. rehighlight() (que corre sobre TODO el
        # documento al abrirlo) se vuelve así O(n) de puro Qt, sin ningún
        # costo de Pygments, que es lo que realmente se sentía como que
        # la app se colgaba al abrir un archivo de muchos miles de líneas.
        self._plain_mode = plain_mode
        self.set_filename(filename)

    def set_filename(self, filename):
        if not self._plain_mode:
            try:
                self._lexer = get_lexer_for_filename(filename, stripnl=False)
            except Exception:
                self._lexer = TextLexer(stripnl=False)
        self.rehighlight()

    def set_theme(self, theme: dict):
        self._theme = theme
        self.rehighlight()

    def _format_for(self, token_type):
        category = _category_for(token_type)
        color, bold = self._theme["syntax"].get(category, self._theme["syntax"]["text"])
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Bold)
        return fmt

    def highlightBlock(self, text):
        if self._plain_mode:
            return
        # Pygments tokeniza mejor el documento completo, pero para edición en
        # vivo tokenizamos línea por línea: es suficientemente preciso y
        # mucho más rápido para archivos grandes.
        col = 0
        try:
            for token_type, value in lex(text, self._lexer):
                length = len(value)
                if length:
                    self.setFormat(col, length, self._format_for(token_type))
                col += length
        except Exception:
            pass
