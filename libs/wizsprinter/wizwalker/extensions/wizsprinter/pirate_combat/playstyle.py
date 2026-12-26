"""Playstyles for Pirate101 auto combat: what each unit should do, as text.

A playstyle ranks and picks between the orders `tactics` finds. There is no
separate automatic mode: DEFAULT is a playstyle like any other, and every other one
starts from it. The syntax follows Wizard101 playstyles where the games allow it; see
the README for a description.
"""
import difflib
import operator
import re
from dataclasses import dataclass, field

from loguru import logger

from piratepacer import combat_data

from .tactics import Tactics, distance

DEFAULT = """
## style balanced
weigh kill 1.5          # turns of its damage a dead unit is assumed to have had left
weigh exposure 0.25     # damage we may take next turn, against damage we deal now
weigh impatience 0.15   # how much less exposure counts per turn without an attack
weigh reactions 1       # damage from the talents our orders set off
weigh chains 1          # bonus attacks from our own talents
weigh effects 1         # buffs and debuffs
weigh healing 1
weigh summons 1
weigh harm 1            # damage to our own side
weigh advance 0.3       # closing the whole distance, as a share of an attack
weigh objective 4       # units the fight's objective is about, compared to others

## style aggressive
weigh kill 2
weigh exposure 0.15
weigh reactions 0.6
weigh advance 0.6

## style careful
weigh exposure 1
weigh reactions 1.3
weigh healing 1.3
weigh advance 0.15

## default
style balanced
auto
"""

ATTRIBUTES = {
    "accuracy": "ACCURACY", "dodge": "DODGE", "armor": "ARMOR", "resist": "RESIST",
    "will": "WILL", "strength": "STRENGTH", "agility": "AGILITY", "damage": "DAMAGE",
    "spell power": "SPELL_POWER", "range": "ATTACKRANGE", "movement": "MOVERANGE",
    "crit": "CRIT_RATING", "penetration": "ARMOR_PENETRATE",
}
COMPUTED = ("health", "level", "adjacent", "distance", "count")
CLASSES = ("witchdoctor", "swashbuckler", "musketeer", "buccaneer", "privateer")
RANKS = ("mook", "regular", "elite", "boss", "companion", "mercenary", "player", "pet", "summon")
SIDES = ("enemy", "ally")
ACTIONS = ("damage", "aoe", "heal", "drain", "buff", "debuff", "shield", "hide", "summon",
           "melee", "ranged", "magic", "power", "attack")
ORDERS = ("best", "weakest", "strongest", "nearest", "furthest")
MIN_GAIN = 1.0  # how much better than passing an order has to be for auto
COMPARE = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
           "==": operator.eq, "=": operator.eq, "!=": operator.ne}


class PlaystyleError(ValueError):
    pass


def normal(name: str) -> str:
    """How names are compared: ignoring case and punctuation."""
    return " ".join(re.sub(r"[^\w\s]", "", name.lower().replace("-", " ")).split())


def _titles(kind) -> dict:
    return {normal(v["title"]): v["title"] for v in combat_data.table(kind).values() if "title" in v}


@dataclass
class Value:
    number: float = 0.0
    percent: bool = False
    subject: str = None    # "self", "me" or "target", for another unit's attribute
    attribute: str = None

    def resolve(self, view, target):
        if self.subject is None:
            return self.number
        unit = view.subject(self.subject, target)
        return None if unit is None else view.attribute(unit, self.attribute)


@dataclass
class Test:
    """One word or comparison inside any<...>."""

    word: str = None
    attribute: str = None
    compare: object = None
    value: Value = None
    negated: bool = False

    def matches(self, view, unit) -> bool:
        if self.word is not None:
            found = view.has(unit, self.word)
        else:
            found = view.compare(unit, self, unit)
        return found != self.negated


@dataclass
class Group:
    """Units a target, header or `avoid` refers to."""

    word: str = None       # "self", "me" or None
    name: str = None
    tests: list = field(default_factory=list)

    def matches(self, view, unit) -> bool:
        if self.word:
            return unit is view.subject(self.word, unit)
        if self.name is not None:
            return view.name(unit) == self.name
        return all(test.matches(view, unit) for test in self.tests)


@dataclass
class Target:
    order: str = "best"
    group: Group = None    # None for anyone
    away: bool = False


@dataclass
class Action:
    kind: str              # "auto", "move", "pass", "name" or "any"
    name: str = None
    words: list = field(default_factory=list)  # (action word, negated)

    def matches(self, option) -> bool:
        if self.kind == "auto":
            return True
        if self.kind in ("move", "pass"):
            return option.kind == {"pass": "skip"}.get(self.kind, self.kind)
        if option.kind != "use":
            return False
        if self.kind == "name":
            return normal(option.name) == self.name
        kinds = kinds_of(option.ability)
        return all((word in kinds) != negated for word, negated in self.words)


@dataclass
class Condition:
    subject: str           # "self", "me", "target", "fight", "enemies", "allies" or "group"
    attribute: str
    compare: object
    value: Value
    group: Group = None
    combine: str = "any"   # "any", "all" or "avg"


@dataclass
class Line:
    number: int
    kind: str              # "rule", "avoid", "never", "weigh" or "style"
    body: object
    turn: int = None
    conditions: list = field(default_factory=list)


@dataclass
class Section:
    group: Group = None    # None for the default
    lines: list = field(default_factory=list)


def kinds_of(ability) -> set:
    """What a power does, as the words any<...> understands."""
    data = ability.data or {}
    kinds = {data.get("category"), "power" if ability.power else "attack"}
    kinds |= {"damage"} if data.get("damage") else set()
    kinds |= {"aoe"} if data.get("area") else set()
    kinds |= {"summon"} if data.get("summons") else set()
    for terms in data.get("heal", ()):
        kinds |= {"heal", "drain"} if terms["stat"] == "DEALT" else {"heal"}
    for effect in data.get("effects", ()):
        friendly = effect["self"] or "enemy" not in data["targets"]
        kinds.add("buff" if friendly else "debuff")
        if "HIDDEN" in effect.get("status", ()):
            kinds.add("hide")
        if friendly and ("sponge" in effect or effect.get("taken", 1) < 1):
            kinds.add("shield")
    return kinds


_ANY = re.compile(r"\bany\s*<", re.I)
_NUMBER = re.compile(r"-?\d+(\.\d+)?$")
_COMPARISON = re.compile(r"^(.*?)\s*(<=|>=|==|!=|<|>|=)\s*(.*)$")


class _Parser:
    """Parses one line. any<...> and "quoted names" are set aside first, so that
    nothing inside them is mistaken for punctuation of the line itself."""

    def __init__(self, text: str, weights=None):
        self.weights = weights  # the names weigh accepts; None for any
        self.held = []
        self.text = self._hold(text)
        self.warnings = []

    def _keep(self, value) -> str:
        self.held.append(value)
        return f"\x00{len(self.held) - 1}\x00"

    def _hold(self, text: str) -> str:
        text = re.sub(r'"([^"]*)"', lambda m: self._keep(("quote", m[1])), text)
        while match := _ANY.search(text):
            start = end = match.end()
            while True:
                end = text.find(">", end)
                if end < 0:
                    raise PlaystyleError("any<...> is missing its closing >")
                # A > with something to compare against after it is not the closing one.
                if not re.match(r">=?\s*(-?\d|(self|me|target)\s*\.)", text[end:], re.I):
                    break
                end += 1
            text = text[:match.start()] + self._keep(("any", text[start:end])) + text[end + 1:]
        return text

    def _held(self, text: str):
        match = re.fullmatch(r"\x00(\d+)\x00", text.strip())
        return self.held[int(match[1])] if match else (None, text.strip())

    def _show(self, text: str) -> str:
        def original(match):
            kind, value = self.held[int(match[1])]
            return f'"{value}"' if kind == "quote" else f"any<{value}>"
        return re.sub(r"\x00(\d+)\x00", original, text).strip()

    def _attribute(self, text: str) -> str:
        name = " ".join(text.lower().split())
        if name in ATTRIBUTES or name in COMPUTED:
            return name
        if normal(name) in _titles("talents"):
            return normal(name)
        raise PlaystyleError(f"unknown stat or talent '{self._show(text)}'"
                             + _suggest(name, [*ATTRIBUTES, *COMPUTED, *_titles("talents")]))

    def _value(self, text: str, attribute: str) -> Value:
        text = text.strip()
        percent = text.endswith("%")
        number = text[:-1].strip() if percent else text
        if _NUMBER.match(number):
            if percent and attribute != "health":
                raise PlaystyleError(f"only health can be compared with a percentage, not {attribute}")
            return Value(float(number), percent)
        match = re.fullmatch(r"(self|me|target)\s*\.\s*(.+)", text, re.I)
        if match and not percent:
            return Value(subject=match[1].lower(), attribute=self._attribute(match[2]))
        raise PlaystyleError(f"'{self._show(text)}' is not a number or another unit's stat")

    def _tests(self, text: str) -> list:
        tests = []
        for part in text.split("&"):
            part = part.strip()
            negated = bool(re.match(r"(not\s|!)", part, re.I))
            part = re.sub(r"^(not\s+|!\s*)", "", part, flags=re.I)
            if match := _COMPARISON.match(part):
                attribute = self._attribute(match[1])
                if attribute == "count":
                    raise PlaystyleError("count belongs after any<...>, as in any<boss>.count")
                tests.append(Test(attribute=attribute, compare=COMPARE[match[2]],
                                  value=self._value(match[3], attribute), negated=negated))
                continue
            word = normal(part)
            known = [*SIDES, *RANKS, *CLASSES, *_titles("talents")]
            if word not in known:
                raise PlaystyleError(f"unknown word '{part}' in any<...>" + _suggest(word, known))
            tests.append(Test(word=word, negated=negated))
        return tests

    def group(self, text: str) -> Group:
        kind, value = self._held(text)
        if kind == "any":
            return Group(tests=self._tests(value))
        word = value.lower()
        if kind is None and word in ("self", "me"):
            return Group(word=word)
        if kind is None and word in (*SIDES, *RANKS):
            return Group(tests=[Test(word=word)])
        if not normal(value):
            raise PlaystyleError("a unit is missing")
        names = {normal(n) for n, _ in combat_data.table("units").values()}
        if normal(value) not in names:
            self.warnings.append(f"no unit is called '{value}'" + _suggest(normal(value), names))
        return Group(name=normal(value))

    def _targets(self, text: str) -> list:
        targets = []
        for part in text.split(","):
            words = part.strip().split(None, 1)
            if not words:
                raise PlaystyleError("a target is missing after @")
            first = words[0].lower()
            if first == "away" and len(words) == 1:
                targets.append(Target(away=True))
            elif first in ORDERS:
                targets.append(Target(first, self.group(words[1]) if len(words) > 1 else None))
            else:
                targets.append(Target(group=self.group(part)))
        return targets

    def action(self, text: str) -> Action:
        kind, value = self._held(text)
        if kind == "any":
            words = []
            for part in value.split("&"):
                negated = bool(re.match(r"\s*(not\s|!)", part, re.I))
                word = re.sub(r"^\s*(not\s+|!\s*)", "", part, flags=re.I).strip().lower()
                if word not in ACTIONS:
                    raise PlaystyleError(f"unknown kind of action '{word}'" + _suggest(word, ACTIONS))
                words.append((word, negated))
            return Action("any", words=words)
        word = value.lower()
        if kind is None and word in ("auto", "any"):
            return Action("auto")
        if kind is None and word in ("move", "pass"):
            return Action(word)
        if kind is None and word == "attack":
            return Action("any", words=[("attack", False)])
        if not normal(value):
            raise PlaystyleError("an action is missing")
        titles = _titles("abilities")
        if normal(value) not in titles:
            self.warnings.append(f"no power is called '{value}'" + _suggest(normal(value), titles, titles))
        return Action("name", normal(value))

    def _condition(self, text: str) -> Condition:
        match = _COMPARISON.match(text.strip())
        if not match:
            raise PlaystyleError(f"'{self._show(text)}' does not compare anything")
        subject, dot, attribute = match[1].rpartition(".")
        if not dot:
            raise PlaystyleError(f"'{self._show(match[1])}' needs a unit, as in self.health")
        subject, combine = subject.strip(), "any"
        if wrapped := re.fullmatch(r"(any|all|avg)\s*\((.*)\)", subject, re.I):
            combine, subject = wrapped[1].lower(), wrapped[2].strip()
        if subject.lower() == "fight":
            name = attribute.strip().lower()
            if name not in ("turn", "quiet"):
                raise PlaystyleError("fight has only turn and quiet")
            return Condition("fight", name, COMPARE[match[2]], self._value(match[3], name))
        attribute = self._attribute(attribute)
        value = self._value(match[3], attribute)
        group, word = None, subject.lower()
        if word in ("enemies", "allies"):
            subject = word
        elif word in ("self", "me", "target"):
            subject = word
            if attribute == "count":
                raise PlaystyleError(f"{word} cannot be counted")
        else:
            subject, group = "group", self.group(subject)
        return Condition(subject, attribute, COMPARE[match[2]], value, group, combine)

    def line(self, number: int) -> Line:
        text, turn, conditions = self.text, None, []
        if match := re.match(r"\s*\{\s*(\d+)\s*\}", text):
            turn, text = int(match[1]), text[match.end():]
        if match := re.match(r"\s*\?\s*\(", text):
            depth, end = 1, match.end()
            while depth:
                if end >= len(text):
                    raise PlaystyleError("?( is missing its closing )")
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                end += 1
            conditions = [self._condition(c) for c in text[match.end():end - 1].split("&&")]
            text = text[end:]
        text = text.strip()
        word, _, rest = text.partition(" ")
        kind, rest = word.lower(), rest.strip()
        if kind == "avoid":
            body = [self.group(p) for p in rest.split(",")]
        elif kind == "never":
            body = [self.action(p) for p in rest.split(",")]
        elif kind == "style":
            body = normal(rest)
        elif kind == "weigh":
            parts = rest.split()
            if len(parts) != 2 or not _NUMBER.match(parts[1]):
                raise PlaystyleError("weigh needs a name and a number, as in: weigh kill 2")
            if self.weights is not None and parts[0].lower() not in self.weights:
                raise PlaystyleError(f"unknown weight '{parts[0]}'" + _suggest(parts[0].lower(), self.weights))
            body = (parts[0].lower(), float(parts[1]))
        else:
            kind, body = "rule", []
            for choice in text.split("|"):
                action, at, targets = choice.partition("@")
                body.append((self.action(action), self._targets(targets) if at else [Target()]))
        if kind != "rule" and any(c.subject == "target" or c.value.subject == "target" for c in conditions):
            raise PlaystyleError(f"{kind} applies to the whole turn, so it cannot depend on a target")
        return Line(number, kind, body, turn, conditions)


def _suggest(name, known, shown=None) -> str:
    close = difflib.get_close_matches(name, list(known), 1, 0.6)
    return f"; did you mean '{shown[close[0]] if shown else close[0]}'?" if close else ""


class Playstyle:
    def __init__(self, text: str, base: "Playstyle" = None):
        self.base = base
        self.everyone = []     # directives above the first section
        self.sections = []
        self.default = Section()
        self.styles = {}
        self.warnings = []
        weights = [line.body[0] for line in base.styles["balanced"]] if base else None
        lines = self.everyone
        for number, raw in enumerate(text.splitlines(), 1):
            try:
                header = re.match(r"\s*##(?!#)\s*(.*)", raw)
                body = re.sub(r"(^|\s)#.*", "", header[1] if header else raw).strip()
                if header:
                    lines = self._header(body)
                elif body:
                    parser = _Parser(body, weights)
                    line = parser.line(number)
                    self.warnings += [f"line {number}: {w}" for w in parser.warnings]
                    if any(lines is s for s in self.styles.values()) and line.kind != "weigh":
                        raise PlaystyleError("a style can only contain weigh lines")
                    top = lines is self.everyone and line.kind == "rule"
                    (self.default.lines if top else lines).append(line)
            except PlaystyleError as e:
                raise PlaystyleError(f"line {number}: {e}") from None
        if base:
            self.styles = {**base.styles, **self.styles}
        for line in self._all_lines():
            if line.kind == "style" and line.body not in self.styles:
                raise PlaystyleError(f"line {line.number}: there is no style called '{line.body}'")

    def _all_lines(self):
        for section in (Section(lines=self.everyone), self.default, *self.sections):
            yield from section.lines

    def _header(self, text: str) -> list:
        word, _, rest = text.partition(" ")
        if word.lower() == "style" and rest.strip():
            return self.styles.setdefault(normal(rest), [])
        if text.lower() == "default":
            return self.default.lines
        parser = _Parser(text)
        section = Section(parser.group(parser.text))
        self.warnings += parser.warnings
        self.sections.append(section)
        return section.lines

    def section(self, view, unit) -> Section:
        """A unit's own section: by name first, then the first filter it fits."""
        named = [s for s in self.sections if not s.group.tests]
        filters = [s for s in self.sections if s.group.tests]
        return next((s for s in named + filters if s.group.matches(view, unit)), self.default)

    def plan(self, view, unit) -> "Orders":
        orders = Orders()
        section = self.section(view, unit)
        for line in (*self.styles["balanced"], *self.everyone, *section.lines):
            if not view.applies(line):
                continue
            if line.kind == "rule":
                orders.rules.append(line)
            elif line.kind == "style":
                orders.weights.update(weight.body for weight in self.styles[line.body])
            elif line.kind == "weigh":
                orders.weights.update([line.body])
            elif line.kind == "avoid":
                orders.avoided += line.body
            else:
                orders.banned += line.body
        if self.base:
            orders.rules += [line for line in self.base.default.lines if line.kind == "rule"]
        return orders


@dataclass
class Orders:
    """What a playstyle says about one unit this turn."""

    rules: list = field(default_factory=list)
    weights: dict = field(default_factory=dict)
    avoided: list = field(default_factory=list)
    banned: list = field(default_factory=list)


STANDARD = Playstyle(DEFAULT)


def parse(text: str) -> Playstyle:
    """The playstyle ``text`` describes; anything it leaves open is as in DEFAULT."""
    return Playstyle(text, STANDARD)


def client_part(text: str, number: int) -> str:
    """The lines of a playstyle file meant for client p``number``: those after its
    ### pX, or all of them if there is none. The rest are blanked, to keep line numbers."""
    lines, current, found = [], None, False
    for line in text.splitlines():
        if match := re.search(r"###\s*p\s*(\d+)", line):
            current, found = int(match[1]), True
            line = ""
        lines.append(line if current == number else "")
    return "\n".join(lines) if found else text


def assign(text: str, clients):
    """Give each client its part of a playstyle file; without one it plays by DEFAULT."""
    for client in clients:
        number = int(client.title[1:]) if re.fullmatch(r"p\d+", client.title) else 0
        part = client_part(text, number)
        if not part.strip():
            client.playstyle = None
            continue
        try:
            client.playstyle = parse(part)
        except PlaystyleError as e:
            logger.error(f"Playstyle for {client.title} not changed: {e}")
            continue
        for warning in client.playstyle.warnings:
            logger.warning(f"Playstyle for {client.title}: {warning}")
        logger.info(f"Playstyle set for {client.title}.")


class View:
    """Answers a playstyle's questions about the fight, as one unit sees it."""

    def __init__(self, tactics: Tactics):
        self.tactics = tactics
        self.battle, self.unit = tactics.battle, tactics.unit

    def subject(self, word: str, target):
        return {"self": self.unit, "target": target,
                "me": self.battle.units.get(self.battle.player)}[word]

    def everyone(self) -> list:
        return self.tactics.allies + self.tactics.enemies

    def name(self, unit) -> str:
        return normal(unit.name)

    def has(self, unit, word: str) -> bool:
        if word in SIDES:
            return (unit.alliance == self.unit.alliance) == (word == "ally")
        if word in RANKS:
            return unit.rank == word
        if word in CLASSES:
            return unit.class_name == word
        return self._talent(unit, word) > 0

    def _talent(self, unit, title: str) -> int:
        """The rank a unit has of an epic talent, 0 if none."""
        known = combat_data.table("talents")
        return max((rank for talent, rank in unit.talents
                    if normal(known.get(talent, {}).get("title", "")) == title), default=0)

    def attribute(self, unit, name: str) -> float:
        tactics = self.tactics
        if name == "health":
            return tactics.health(unit)
        if name == "level":
            return unit.level
        if name == "distance":
            return distance(tactics.position(self.unit), tactics.position(unit))
        if name == "adjacent":
            foes = tactics.enemies if unit.alliance == self.unit.alliance else tactics.allies
            return sum(distance(tactics.position(unit), tactics.position(f)) <= 1 for f in foes)
        if name in ATTRIBUTES:
            return unit.stats.get(ATTRIBUTES[name], 0.0)
        return self._talent(unit, name)

    def _measured(self, unit, test) -> float:
        value = self.attribute(unit, test.attribute)
        if test.value.percent:
            return 100 * value / max(1.0, unit.stats.get("MAXHP", 0.0))
        return value

    def compare(self, unit, test, target) -> bool:
        wanted = test.value.resolve(self, target)
        return wanted is not None and test.compare(self._measured(unit, test), wanted)

    def holds(self, condition: Condition, target=None) -> bool:
        c = condition
        if c.subject == "fight":
            value = {"turn": self.battle.turn, "quiet": self.tactics.memory.quiet_turns}[c.attribute]
            return c.compare(value, c.value.number)
        if c.subject in ("self", "me", "target"):
            unit = self.subject(c.subject, target)
            return unit is not None and self.compare(unit, c, target)
        units = {"enemies": self.tactics.enemies, "allies": self.tactics.allies}.get(c.subject)
        if units is None:
            units = [u for u in self.everyone() if c.group.matches(self, u)]
        if c.attribute == "count":
            return c.compare(len(units), c.value.resolve(self, target))
        if not units:
            return False
        if c.combine == "avg":
            wanted = c.value.resolve(self, target)
            average = sum(self._measured(u, c) for u in units) / len(units)
            return wanted is not None and c.compare(average, wanted)
        return (all if c.combine == "all" else any)(self.compare(u, c, target) for u in units)

    def applies(self, line: Line) -> bool:
        """Whether a line counts this turn; what depends on the target is left for later."""
        return (line.turn in (None, self.battle.turn)
                and all(self.holds(c) for c in line.conditions if not _about_target(c)))


def _about_target(condition: Condition) -> bool:
    return "target" in (condition.subject, condition.value.subject)


class Chooser:
    """Picks an order for one unit."""

    def __init__(self, playstyle: Playstyle, battle, plan, memory):
        self.tactics = Tactics(battle, plan, memory, STANDARD_WEIGHTS)
        self.view = View(self.tactics)
        self.orders = playstyle.plan(self.view, self.tactics.unit)
        self.tactics.weights = self.orders.weights
        self.tactics.avoided = {e.gid for e in self.tactics.enemies
                                if any(g.matches(self.view, e) for g in self.orders.avoided)}

    def choose(self) -> tuple:
        """The order to give, and what else the deciding rule considered, best first."""
        options = self.tactics.options()
        stay = next(o for o in options if o.kind == "skip")
        options = [o for o in options if o is stay
                   or not any(action.matches(o) for action in self.orders.banned)]
        shunning = [o for o in options if not self._shunned(o)]
        for allowed in (shunning, options) if len(shunning) < len(options) else (options,):
            for line in self.orders.rules:
                for action, targets in line.body:
                    pool = self._pool(line, action, allowed, stay)
                    for target in targets:
                        picked = self._pick(action, target, pool)
                        # An automatic choice to pass only means it found nothing to do.
                        if picked and not (action.kind == "auto" and picked[0] is stay):
                            return picked[0], picked
        return stay, [stay]

    def _shunned(self, option) -> bool:
        if option.target is not None and option.target.gid in self.tactics.avoided:
            return True
        return any(e.gid in self.tactics.avoided and self.tactics.approaches(option, e)
                   for e in self.tactics.enemies)

    def _pool(self, line, action, options, stay) -> list:
        pool = [o for o in options if action.matches(o)]
        if action.kind == "auto":
            pool = [o for o in pool if o is stay
                    or o.sound and o.pays and o.score > stay.score + MIN_GAIN]
        elif action.kind == "any":
            pool = [o for o in pool if o.sound]
        about = [c for c in line.conditions if _about_target(c)]
        if about:
            pool = [o for o in pool if o.target is not None
                    and all(self.view.holds(c, o.target) for c in about)]
        return pool

    def _pick(self, action, target: Target, pool: list) -> list:
        """The options that suit ``target``, the most suitable first."""
        if action.kind == "move" and (target.away or target.group or target.order != "best"):
            return self._pick_move(target, pool)
        jumps = [o for o in pool if o.target is None and o.ability is not None
                 and o.ability.data.get("teleports")]
        traps = [o for o in pool if o not in jumps and o.target is None and not o.affected
                 and o.ability is not None and o.ability.data.get("places")]
        if traps and not target.away:
            units = self._aimed_at(target)
            return sorted(traps, key=lambda o: self._gap(o.tile.position, units)) if units else []
        if jumps and (target.away or target.group or target.order != "best"):
            return self._pick_move(target, jumps)
        if target.away:
            return []
        if action.kind == "move":
            return [o for o in pool if o.sound]
        if target.group is not None:
            direct = [o for o in pool if o.target is not None
                      and target.group.matches(self.view, o.target)]
            pool = direct or [o for o in pool if o.target is None
                              and any(target.group.matches(self.view, u) for u in o.affected)]
        if target.order == "best":
            return pool
        return sorted(pool, key=lambda o: self._order(target.order, o))

    def _order(self, order: str, option) -> float:
        if order in ("nearest", "furthest"):
            place = option.tile.position if option.tile else option.spot
            away = distance(self.tactics.position(self.view.unit), place)
            return away if order == "nearest" else -away
        units = [option.target] if option.target is not None else option.affected
        if not units:
            return float("inf")
        return self._rank(order, units)

    def _rank(self, order: str, units) -> float:
        """Enemies go by the health they have left, allies by the share of it."""
        def left(unit):
            health = self.tactics.health(unit)
            if unit.alliance == self.view.unit.alliance:
                return health / max(1.0, unit.stats.get("MAXHP", 0.0))
            return health
        return min(map(left, units)) if order == "weakest" else -max(map(left, units))

    def _gap(self, position, units) -> int:
        return min(distance(position, self.tactics.position(u)) for u in units)

    def _aimed_at(self, target: Target) -> list:
        """The units a move or trap should be near."""
        tactics, me = self.tactics, self.view.unit
        units = [u for u in self.view.everyone() if u is not me
                 and (target.group.matches(self.view, u) if target.group else u in tactics.enemies)]
        if units and target.order in ("weakest", "strongest"):
            units = [min(units, key=lambda u: self._rank(target.order, [u]))]
        elif units and target.order != "best":
            sign = 1 if target.order == "nearest" else -1
            here = tactics.position(me)
            units = [min(units, key=lambda u: sign * distance(here, tactics.position(u)))]
        return units

    def _pick_move(self, target: Target, pool: list) -> list:
        tactics, gap = self.tactics, self._gap
        here = tactics.position(self.view.unit)

        if target.away:
            units = tactics.enemies
            pool = [o for o in pool if units and gap(o.spot, units) > gap(here, units)]
            return sorted(pool, key=lambda o: -gap(o.spot, units))
        units = self._aimed_at(target)
        if not units:
            return []
        pool = [o for o in pool if gap(o.spot, units) < gap(here, units)]
        return sorted(pool, key=lambda o: gap(o.spot, units))


STANDARD_WEIGHTS = dict(line.body for line in STANDARD.styles["balanced"])
