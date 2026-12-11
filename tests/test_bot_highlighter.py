"""Run: python tests/test_bot_highlighter.py  (needs PyQt6)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace
from PyQt6.QtWidgets import QApplication, QTextEdit
from PyQt6.QtGui import QColor
from src.gui.bot_highlighter import BotHighlighter, _PALETTE

app = QApplication([])
editor = QTextEdit()
hl = BotHighlighter(editor.document(), SimpleNamespace(theme="dark"))
editor.setPlainText(
    'block foo  # comment\n'
    '    goto p1 xyz(1, 2, 3)\n'
    'if inzone WizardCity/Commons:\n'
    '    log `multi\n'
    'line` "s"\n'
    'x & y\n'
    'log "unclosed\n'
)

def color_at(line, col):
    block = editor.document().findBlockByNumber(line)
    for r in block.layout().formats():
        if r.start <= col < r.start + r.length:
            return r.format.foreground().color().name().upper()
    return None

dark = lambda c: QColor(_PALETTE[c][0]).name().upper()
assert color_at(0, 0) == dark('control')
assert color_at(0, 6) == dark('identifier')
assert color_at(0, 12) == dark('comment')
assert color_at(1, 4) == dark('command')
assert color_at(1, 9) == dark('player')
assert color_at(1, 12) == dark('keyword')
assert color_at(1, 16) == dark('number')
assert color_at(2, 3) == dark('expression')
assert color_at(2, 10) == dark('path')
assert color_at(3, 9) == dark('string')
assert color_at(4, 0) == dark('string') and color_at(4, 7) == dark('string')
assert color_at(5, 0) == dark('identifier')   # lone & no longer hangs
assert color_at(6, 4) == dark('string')       # half-typed string still colored
print("ok")

# --- live error checking ---
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs', 'wizwalker'))
from src.gui.bot_highlighter import attach_error_checker
from src.gui.bot_checker import check_bot
from PyQt6.QtWidgets import QLabel

X = '###deimos_expertmode\n'
def lines_of(code):
    return {line for line, _, _ in check_bot(code)[1]}

# valid bots in both modes
assert check_bot(X + 'block foo {\n log "hi"\n}\ncall foo\ncon x = 5\nlog $x\n'
                 'if inzone A/B {\n p1 goto xyz(1,2,3)\n} else {\n sleep 1\n}\n') == ('expert', [])
assert check_bot("p1 goto XYZ(1, 2, 3)\nsleep 1\nmass sendkey W 0.2\np1:p2 clickwindow ['a', 'b']\n# note\n") == ('classic', [])

# the user's example: every bad line is reported, in either mode
user = 'test\n{ if \n}\n###deimos_expertmode\nif player { \n}\n{\n{\n'
assert lines_of(user) == {1, 2, 3, 4, 5, 6, 7, 8}
assert lines_of(X + user) == {2, 3, 5, 6, 8, 9}

# expert mode: several independent errors in one bot are all found
errs = check_bot(X + 'sleep\nfoo 1\ncall nope\nlog $y\nif inzone A/B\n log 1\nloop {\n')[1]
assert [(l, m.split()[0]) for l, _, m in errs] == [
    (2, 'Expected'), (3, 'Unknown'), (4, 'There'), (5, 'Variable'), (6, 'Expected'), (8, 'This')], errs
assert "'}' has no matching" in check_bot(X + 'log "x"\n}\n')[1][0][2]
assert "'&&'" in check_bot(X + 'if inzone A/B & inzone C/D {\n}\n')[1][0][2]

# classic mode
errs = dict((l, m) for l, _, m in check_bot('p1 goto\np3 dance\nsleep x\nmass sendkey Banana\np1 click 1\n'
                                             'while x {\n  ###deimos_expertmode\n')[1])
assert set(errs) == {1, 2, 3, 4, 5, 6, 7} and 'expert-mode' in errs[6] and 'very first line' in errs[7], errs

# editor wiring: marks every error line, clears when fixed
label = QLabel()
check = attach_error_checker(editor, label)
editor.setPlainText(X + 'sleep\nfoo\n'); check()
assert label.text().startswith('\u2716 2 problems') and len(editor.extraSelections()) == 4, label.text()
editor.setPlainText(X + 'log "ok"\n'); check()
assert label.text().startswith('\u2714') and editor.extraSelections() == []
print("checker ok")
