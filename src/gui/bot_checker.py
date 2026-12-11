"""Finds every problem in a bot script, for the bot creator. Pure Python (no Qt) so it can be tested headless.

Deimos runs two languages (see Deimos.py ExecuteBot):
  * expert mode: text starts with EXPERT_MARKER -> deimoslang compiler (src/deimoslang)
  * classic: anything else -> line-by-line src/command_parser.parse_command
check_bot() returns (mode, [(line, column, message), ...]) with 1-based line/column.
"""

import re

from src.deimoslang.tokenizer import Tokenizer, TokenizerError, TokenKind

EXPERT_MARKER = '###deimos_expertmode'

_TOKEN_WORDS = {
    'curly_open': "'{'", 'curly_close': "'}'", 'paren_open': "'('", 'paren_close': "')'",
    'square_open': "'['", 'square_close': "']'", 'colon': "':'", 'comma': "','", 'equals': "'='",
    'END_LINE': 'end of line', 'END_FILE': 'end of file', 'identifier': 'name',
}


def friendly(msg: str) -> str:
    """First line of a compiler error with TokenKind reprs turned into readable words."""
    msg = msg.splitlines()[0] if msg else 'Unknown error'
    msg = re.sub(r'<TokenKind\.(\w+): \d+>', r'\1', msg)
    msg = re.sub(r'TokenKind\.(\w+)', r'\1', msg)
    msg = re.sub(r'\b(' + '|'.join(_TOKEN_WORDS) + r')\b', lambda m: _TOKEN_WORDS[m.group(1)], msg)
    msg = re.sub(r'\[([^\[\]]*)\]', r'\1', msg)
    return (msg.replace('Expected token kinds', 'Expected')
               .replace('Unhandled command token', 'Unknown command'))


def check_bot(code: str):
    if code.startswith(EXPERT_MARKER):
        return 'expert', _check_expert(code)
    return 'classic', _check_classic(code)


def _marker_misplaced(lines, errors):
    for n, line in enumerate(lines, 1):
        if line.strip().startswith(EXPERT_MARKER) and not (n == 1 and line.startswith(EXPERT_MARKER)):  # Deimos.py checks startswith
            errors[n] = (1, f'{EXPERT_MARKER} only works as the very first line of the bot (no spaces before it)')


# ---------------------------------------------------------------- expert mode (deimoslang)

def _check_expert(code: str):
    from src.deimoslang.ir import Compiler
    lines = code.split('\n')
    errors: dict[int, tuple[int, str]] = {}
    _marker_misplaced(lines, errors)

    def add(line, col, msg):
        errors.setdefault(line, (col, msg))

    # 1. tokenize; a line that can't be tokenized is reported and blanked
    for _ in range(len(lines) + 1):
        try:
            toks = Tokenizer().tokenize('\n'.join(lines))
            break
        except TokenizerError as e:
            li = e.line_info
            add(li.line, li.column, friendly(str(e)))
            lines[li.line - 1] = ''
    else:
        toks = []

    # 2. braces: report every unmatched one, then balance the text so parsing can continue
    stack = []
    for t in toks:
        if t.kind == TokenKind.curly_open:
            stack.append(t)
        elif t.kind == TokenKind.curly_close:
            if stack:
                stack.pop()
            else:
                li = t.line_info
                add(li.line, li.column, "This '}' has no matching '{'")
                s = lines[li.line - 1]
                lines[li.line - 1] = s[:li.column - 1] + ' ' + s[li.column:]
    for t in stack:
        add(t.line_info.line, t.line_info.column, "This '{' is never closed with '}'")
    lines += ['}'] * len(stack)

    # 3. things the compiler accepts but that break or misbehave at runtime
    declared_vars = {b.literal for a, b in zip(toks, toks[1:]) if a.kind == TokenKind.keyword_con}
    blocks = {b.literal for a, b in zip(toks, toks[1:]) if a.kind == TokenKind.keyword_block}
    conds = (TokenKind.keyword_if, TokenKind.keyword_elif, TokenKind.keyword_while, TokenKind.keyword_until)
    for i, t in enumerate(toks):
        li = t.line_info
        if t.kind == TokenKind.identifier and t.literal.startswith('$') and t.literal[1:] not in declared_vars:
            add(li.line, li.column, f"Variable '{t.literal}' is never set (set it first with: con {t.literal[1:]} = ...)")
        elif t.kind in (TokenKind.keyword_call, TokenKind.keyword_mixin) and i + 1 < len(toks) \
                and toks[i + 1].kind == TokenKind.identifier and toks[i + 1].literal not in blocks:
            n = toks[i + 1]
            add(n.line_info.line, n.line_info.column, f"There is no block named '{n.literal}'")
        elif t.kind in conds:
            j = i + 1
            while j < len(toks) and toks[j].kind == TokenKind.keyword_not:
                j += 1
            if j + 1 < len(toks) and toks[j].kind in (TokenKind.identifier, TokenKind.number, TokenKind.string) \
                    and not toks[j].literal.startswith('$') and toks[j + 1].kind == TokenKind.curly_open:
                c = toks[j]
                add(c.line_info.line, c.line_info.column,
                    f"'{c.literal}' is not a condition (it is always true). Use a check like inzone, incombat, windowvisible...")

    # 4. parse; after each error, neutralise that line (keeping its braces) and parse again to find the next one
    tries: dict[int, int] = {}
    for _ in range(200):
        try:
            Compiler.from_text('\n'.join(lines)).compile()
            break
        except Exception as e:
            li = getattr(e, 'line_info', None)
            if li is None:  # semantic error: no position, point at the first line naming the culprit
                msg = friendly(str(e))
                m = re.search(r': (\w+)$', msg) or re.match(r'(Break|Return|Mixin)', msg)
                line = _find_word(code, m.group(1)) if m else None
                if line is None or line not in errors:
                    add(line or 0, 1, msg)
                break
            msg = friendly(str(e))
            word = (lines[li.line - 1][li.column - 1:].split() or [''])[0] if li.line <= len(lines) else ''
            if msg == 'Unknown command' and word.startswith('{'):
                msg = "A '{' must come after if / elif / else / while / until / loop / times / block, e.g. loop {"
            elif msg == 'Unknown command' and word:
                msg = f"Unknown command '{word}'"
            add(li.line, li.column, msg)
            tries[li.line] = tries.get(li.line, 0) + 1
            if tries[li.line] > 1:
                break  # can't recover past this line; anything further would be guesswork
            s = lines[li.line - 1].split('#')[0]
            lines[li.line - 1] = '} ' * s.count('}') + 'loop { ' * s.count('{')

    return sorted((line, col, msg) for line, (col, msg) in errors.items())


def _find_word(code, word):
    for n, line in enumerate(code.splitlines(), 1):
        if re.search(rf'\b{re.escape(word)}\b', line.split('#')[0], re.IGNORECASE):
            return n
    return None


# ---------------------------------------------------------------- classic mode (src/command_parser.py)

_CLASSIC_CMDS = {
    'teleport', 'tp', 'setpos', 'walkto', 'goto', 'sendkey', 'press', 'presskey', 'waitfordialog',
    'waitfordialogue', 'waitforbattle', 'waitforcombat', 'waitforzonechange', 'wait_for_zone_change',
    'waitforfree', 'usepotion', 'buypotions', 'refillpotions', 'buypots', 'refillpots', 'logoutandin',
    'relog', 'click', 'clickwindow', 'waitforwindow', 'waitforpath', 'friendtp', 'friendteleport',
    'entitytp', 'entityteleport', 'tozone', 'to_zone',
}
_EXPERT_HINT = ' This looks like expert-mode code: put ###deimos_expertmode as the very first line.'
_EXPERT_WORDS = {'if', 'elif', 'else', 'while', 'until', 'loop', 'block', 'call', 'times', 'con', 'mixin', '{', '}'}


def _is_xyz(tok):
    return isinstance(tok, str) and tok.lower().startswith('xyz(') and len(tok[4:].strip(')').split(',')) >= 3


def _is_num(tok):
    try:
        float(tok)
        return True
    except (TypeError, ValueError):
        return False


def _check_classic(code: str):
    from src.tokenizer import tokenize, TokenizerError as ClassicTokenizerError
    try:
        from wizwalker import Keycode
        keys = {k.lower() for k in Keycode.__members__}
    except Exception:  # wizwalker unavailable: skip key-name checks
        keys = None

    lines = code.split('\n')
    errors: dict[int, tuple[int, str]] = {}
    _marker_misplaced(lines, errors)

    for n, raw in enumerate(lines, 1):
        if n in errors:
            continue

        def err(msg, at=None):
            col = raw.lower().find(at.lower()) + 1 if isinstance(at, str) and at else 0
            first = raw.split()[0].lower() if raw.split() else ''
            if first in _EXPERT_WORDS or '{' in raw or '}' in raw:
                msg += _EXPERT_HINT
            errors[n] = (col or len(raw) - len(raw.lstrip()) + 1, msg)

        line = raw.replace(', ', ',')  # parse_command does this too
        try:
            toks = tokenize(line)
        except ClassicTokenizerError as e:
            err(str(e).splitlines()[0])
            continue
        if not toks:
            continue
        head = toks[0].lower() if isinstance(toks[0], str) else ''

        if head in ('webpage', 'pull', 'embed'):
            if len(toks) < 2:
                err(f"'{toks[0]}' needs a URL after it")
            continue
        if head in ('kill', 'killbot', 'stop', 'stopbot', 'end', 'exit', 'log', 'debug', 'print'):
            continue
        if head in ('sleep', 'wait', 'delay'):
            if len(toks) < 2 or not _is_num(toks[-1]):
                err(f"'{toks[0]}' needs a number of seconds, e.g. sleep 1.5", toks[-1] if len(toks) > 1 else None)
            continue

        # everything else must start with players: p1 / p1:p3 / mass / except p2
        if 'except' in head:
            toks = toks[1:]
            if not toks:
                err("'except' needs players after it, e.g. except p2")
                continue
        who = toks[0] if isinstance(toks[0], str) else ''
        if 'mass' not in who.lower() and not re.fullmatch(r'p\d+(:p\d+)*', who.lower()):
            err(f"'{who or toks[0]}' is not a command or player. Lines start with p1, p1:p2, mass, except p2, "
                f"sleep, log or kill.", who or None)
            continue
        if len(toks) < 2:
            err(f"Missing a command after '{who}', e.g. {who} goto XYZ(0,0,0)")
            continue
        cmd = toks[1].lower() if isinstance(toks[1], str) else ''
        args = toks[2:]
        if cmd not in _CLASSIC_CMDS:
            err(f"Unknown command '{toks[1]}' (classic bots silently skip it)", toks[1] if isinstance(toks[1], str) else None)
            continue

        if cmd in ('teleport', 'tp', 'setpos'):
            ok = args and (str(args[0]).lower() in ('closestmob', 'mob', 'quest', 'questpos', 'questposition')
                           or re.fullmatch(r'p\d+', str(args[0]).lower()) or any(_is_xyz(a) for a in args))
            if not ok:
                err(f"'{toks[1]}' needs a target: XYZ(x,y,z), mob, quest or a player like p2", toks[1])
        elif cmd in ('walkto', 'goto') and not any(_is_xyz(a) for a in args):
            err(f"'{toks[1]}' needs a position: XYZ(x,y,z)", toks[1])
        elif cmd in ('sendkey', 'press', 'presskey'):
            if not args:
                err(f"'{toks[1]}' needs a key, e.g. {toks[1]} W 0.1", toks[1])
            elif keys is not None and str(args[0]).lower() not in keys:
                err(f"'{args[0]}' is not a key name", str(args[0]))
            elif len(args) > 1 and not _is_num(args[1]):
                err(f"Key hold time must be a number of seconds", str(args[1]))
        elif cmd == 'usepotion' and len(args) >= 2 and not (str(args[0]).isdigit() and str(args[1]).isdigit()):
            err("usepotion thresholds must be whole numbers: usepotion <health%> <mana%>", toks[1])
        elif cmd in ('buypotions', 'refillpotions', 'buypots', 'refillpots') and args and str(args[0]) != 'ifneeded':
            err(f"Only 'ifneeded' may follow '{toks[1]}' (anything else does nothing)", str(args[0]))
        elif cmd == 'click' and not (len(args) >= 2 and str(args[0]).isdigit() and str(args[1]).isdigit()):
            err("click needs screen x and y as whole numbers: click 100 200", toks[1])
        elif cmd in ('clickwindow', 'waitforwindow', 'waitforpath') and not (args and isinstance(args[0], list)):
            err(f"'{toks[1]}' needs a window path in brackets, e.g. ['WorldView', 'Button']", toks[1])
        elif cmd in ('friendtp', 'friendteleport', 'entitytp', 'entityteleport', 'tozone', 'to_zone') and not args:
            err(f"'{toks[1]}' needs a name after it", toks[1])

    return sorted((line, col, msg) for line, (col, msg) in errors.items())
