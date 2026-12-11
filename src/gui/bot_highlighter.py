"""VS Code-style syntax highlighting for the bot creator, driven by the real deimoslang tokenizer."""

from PyQt6.QtCore import QTimer, QObject, QEvent
from PyQt6.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QTextEdit, QToolTip

from src.gui.bot_checker import check_bot

from src.deimoslang.tokenizer import Tokenizer, TokenizerError, TokenKind, LineInfo

# (dark, light) colors matching VS Code's Dark+ / Light+ themes
_PALETTE = {
    'control':    ('#C586C0', '#AF00DB'),  # if, loop, block, call, return...
    'keyword':    ('#569CD6', '#0000FF'),  # mass, xyz, from, to, con, booleans...
    'command':    ('#DCDCAA', '#795E26'),  # goto, sleep, sendkey...
    'expression': ('#4EC9B0', '#267F99'),  # inzone, healthbelow, windowvisible...
    'string':     ('#CE9178', '#A31515'),
    'number':     ('#B5CEA8', '#098658'),
    'player':     ('#4FC1FF', '#0070C1'),  # p1, p2...
    'path':       ('#D7BA7D', '#811F3F'),  # WorldData/Window/Path
    'identifier': ('#9CDCFE', '#001080'),
    'operator':   ('#D4D4D4', '#000000'),
    'comment':    ('#6A9955', '#008000'),
}

_CONTROL = {
    TokenKind.keyword_block, TokenKind.keyword_call, TokenKind.keyword_loop, TokenKind.keyword_while,
    TokenKind.keyword_until, TokenKind.keyword_times, TokenKind.keyword_if, TokenKind.keyword_elif,
    TokenKind.keyword_else, TokenKind.keyword_except, TokenKind.keyword_return, TokenKind.keyword_break,
    TokenKind.keyword_mixin, TokenKind.keyword_not, TokenKind.keyword_and, TokenKind.keyword_or,
    TokenKind.logical_and,
}


def category(kind: TokenKind) -> str | None:
    name = kind.name
    if kind in _CONTROL:
        return 'control'
    if name.startswith('command_expr_') or kind == TokenKind.contains:
        return 'expression'
    if name.startswith('command_'):
        return 'command'
    if name.startswith(('keyword_', 'logical_', 'boolean_')):
        return 'keyword'
    if kind == TokenKind.string:
        return 'string'
    if kind in (TokenKind.number, TokenKind.percent):
        return 'number'
    if kind in (TokenKind.player_num, TokenKind.player_wildcard):
        return 'player'
    if kind == TokenKind.path:
        return 'path'
    if kind == TokenKind.identifier:
        return 'identifier'
    if kind in (TokenKind.END_LINE, TokenKind.END_FILE):
        return None
    return 'operator'


class BotHighlighter(QSyntaxHighlighter):
    IN_BACKTICK = 1  # block state: line ends inside an open `multiline string`

    def __init__(self, document, ctx):
        super().__init__(document)
        self._ctx = ctx

    def _fmt(self, cat: str) -> QTextCharFormat:
        dark = getattr(self._ctx, 'theme', 'dark') in ('black', 'dark')
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(_PALETTE[cat][0 if dark else 1]))
        if cat == 'comment':
            fmt.setFontItalic(True)
        return fmt

    def _tokenize(self, text: str, continued: bool):
        tk = Tokenizer()
        if continued:
            tk._in_multiline_string = True
            tk._multiline_buffer = '`'
            tk._multiline_start_line_info = LineInfo(line=1, column=1, last_column=1)
        return tk, tk.tokenize_line(text, 1)

    def highlightBlock(self, text: str):
        continued = self.previousBlockState() == self.IN_BACKTICK
        bad_from = None
        try:
            tk, toks = self._tokenize(text, continued)
        except TokenizerError as e:
            # Half-typed line: highlight what parses, then flag the rest.
            bad_from = e.line_info.column - 1
            try:
                tk, toks = self._tokenize(text[:bad_from], continued)
            except TokenizerError:
                tk, toks = Tokenizer(), []

        last_end = 0
        for tok in toks:
            cat = category(tok.kind)
            if cat is None:
                continue
            start = tok.line_info.column - 1
            # multiline strings may begin on an earlier line; their end column is exclusive
            length = tok.line_info.last_column - start if tok.literal.startswith('`') else len(tok.literal)
            self.setFormat(start, length, self._fmt(cat))
            last_end = start + length

        if tk._in_multiline_string:
            start = tk._multiline_start_line_info.column - 1
            self.setFormat(start, len(text) - start, self._fmt('string'))
            self.setCurrentBlockState(self.IN_BACKTICK)
            return
        self.setCurrentBlockState(0)

        if bad_from is not None:
            if bad_from < len(text) and text[bad_from] in '"\'':
                self.setFormat(bad_from, len(text) - bad_from, self._fmt('string'))
            else:
                fmt = QTextCharFormat()
                fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
                fmt.setUnderlineColor(QColor('#F14C4C'))
                self.setFormat(bad_from, len(text) - bad_from, fmt)
            return

        hash_at = text.find('#', last_end)
        if hash_at != -1:
            self.setFormat(hash_at, len(text) - hash_at, self._fmt('comment'))


class _ErrorTooltips(QObject):
    """Shows the error message when hovering a marked line, like VS Code."""
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.errors = {}  # line -> message
        editor.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ToolTip:
            line = self.editor.cursorForPosition(event.pos()).blockNumber() + 1
            if line in self.errors:
                QToolTip.showText(event.globalPos(), self.errors[line], self.editor)
            else:
                QToolTip.hideText()
            return True
        return False


def attach_error_checker(editor: QTextEdit, status_label):
    """Re-check the bot shortly after typing stops; mark every broken spot and list them in the status label."""
    timer = QTimer(editor)
    timer.setSingleShot(True)
    timer.setInterval(350)
    tips = _ErrorTooltips(editor)

    def run_check():
        code = editor.toPlainText()
        tips.errors = {}
        if not code.strip():
            editor.setExtraSelections([])
            status_label.setText('')
            return
        mode, errors = check_bot(code)
        mode_name = 'expert mode' if mode == 'expert' else 'classic mode'
        if not errors:
            editor.setExtraSelections([])
            status_label.setStyleSheet('color: #4EC9B0;')
            status_label.setText(f'\u2714 No problems found ({mode_name})')
            return

        sels = []
        lines_out = []
        for line, col, msg in errors:
            lines_out.append(f'Line {line}: {msg}' if line else msg)
            block = editor.document().findBlockByNumber(line - 1) if line else None
            if block is None or not block.isValid():
                continue
            tips.errors[line] = msg
            row = QTextEdit.ExtraSelection()
            row.format.setBackground(QColor(241, 76, 76, 45))
            row.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            row.cursor = QTextCursor(block)
            sels.append(row)
            # squiggle from the error column to the end of that word
            text = block.text()
            start = min(max(col - 1, 0), len(text))
            end = start
            while end < len(text) and not text[end].isspace():
                end += 1
            if end == start:  # error at end of line (e.g. missing '{'): squiggle the last character
                start, end = max(start - 1, 0), max(start, 1)
            spot = QTextEdit.ExtraSelection()
            spot.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            spot.format.setUnderlineColor(QColor('#F14C4C'))
            spot.cursor = QTextCursor(block)
            spot.cursor.setPosition(block.position() + start)
            spot.cursor.setPosition(block.position() + min(end, len(text)), QTextCursor.MoveMode.KeepAnchor)
            sels.append(spot)
        editor.setExtraSelections(sels)

        n = len(errors)
        shown = lines_out[:5] + ([f'...and {n - 5} more (hover the red lines)'] if n > 5 else [])
        status_label.setStyleSheet('color: #F14C4C;')
        status_label.setText(f'\u2716 {n} problem{"s" if n > 1 else ""} ({mode_name}) \u2014 this bot will not run correctly\n'
                             + '\n'.join(shown))

    editor.textChanged.connect(timer.start)
    timer.timeout.connect(run_check)
    return run_check
