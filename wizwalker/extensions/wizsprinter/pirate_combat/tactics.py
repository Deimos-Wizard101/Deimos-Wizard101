"""What each Pirate101 unit could do with its turn, and what that would be worth.

Every legal option of a unit (a basic attack, a power, a move or holding still) is
scored in points of health: what it takes off the enemy team, minus what it is
expected to cost us, counting the epic talents either side would trigger. How much
each part counts, and which option is taken, is up to the playstyle.
"""
from collections import Counter
from dataclasses import dataclass, field, replace

from piratepacer import combat_data
from piratepacer.combat_math import (
    CRIT_TIERS, HIT_TIERS, average, damage, hit_chance, ratio_bonus,
)

ATTACKS = ("melee", "ranged", "magic")
BASE_CRIT, MAX_RATIO_CRIT = 0.05, 0.25
DODGE_KEPT = 0.66        # the share of dodge that survives a full move
LATER = 0.6              # what an effect is worth per turn it is still to run
MAX_TURNS = 3            # fights rarely last long enough for more to matter
PROGRESS = 0.5           # what wearing a unit down counts for, as a share of defeating it


@dataclass
class Option:
    kind: str            # "use", "move" or "skip"
    score: float
    ability: object = None
    target: object = None
    tile: object = None
    spot: tuple = None   # where the unit ends up
    affected: list = field(default_factory=list)  # the units it is meant for
    sound: bool = True   # whether it achieves anything we know of
    pays: bool = True    # whether that outweighs the reactions it sets off

    @property
    def name(self) -> str:
        if self.ability is None:
            return "pass" if self.kind == "skip" else self.kind
        data = self.ability.data or {}
        return data.get("title") or data.get("name") or f"power {self.ability.power}"

    def __str__(self):
        where = f" at {self.tile.position}" if self.tile else ""
        whom = f" on {self.target.name}" if self.target is not None and self.target.name else ""
        return f"{self.name}{whom}{where} ({self.score:.0f})"


@dataclass
class Memory:
    """What has been decided so far: this turn's orders, and effects still running."""

    health: dict = field(default_factory=dict)      # gid -> health after our orders
    alive: dict = field(default_factory=dict)       # gid -> chance of surviving them
    positions: dict = field(default_factory=dict)   # gid -> tile position after our orders
    charmed: set = field(default_factory=set)       # gids of enemies about to fight for us
    revived: set = field(default_factory=set)       # gids whose Explosive Decoy is used up
    running: dict = field(default_factory=dict)     # (gid, power) -> last turn it lasts
    used: Counter = field(default_factory=Counter)  # gid of a prop to interact with -> times we did
    claimed: set = field(default_factory=set)       # gids of such props a unit is on its way to
    ordered: set = field(default_factory=set)       # gids of our units that have their order
    provoked: Counter = field(default_factory=Counter)  # (gid, talent's ability) -> answers it gave this turn
    quiet_turns: int = 0                            # turns in a row without an attack
    regrows: set = field(default_factory=set)       # templates of enemies that split when defeated
    blocked: set = field(default_factory=set)       # (tile, tile in range of it) with no shot between them

    def start_turn(self):
        for known in (self.health, self.alive, self.positions, self.charmed, self.claimed,
                      self.ordered, self.provoked):
            known.clear()


def distance(a, b) -> int:
    """Units next to each other diagonally are adjacent."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def in_reach(unit, position, spot) -> bool:
    """Whether a unit could walk from ``position`` and attack ``spot`` in the same turn.
    A step takes 2 of its movement, a diagonal one 3."""
    within = max(1, stat(unit, "ATTACKRANGE"))
    near, far = sorted(max(0, abs(a - b) - within) for a, b in zip(position, spot))
    return 2 * far + near <= stat(unit, "MOVERANGE")


def in_the_way(a, b, tile) -> bool:
    """Whether the straight line between two tiles runs through another; grazing a corner does not count."""
    enter, leave = 0.0, 1.0
    for start, end, middle in zip(a, b, tile):
        if start == end:
            if start != middle:
                return False
            continue
        near, far = sorted(((middle - 0.5 - start) / (end - start), (middle + 0.5 - start) / (end - start)))
        enter, leave = max(enter, near), min(leave, far)
    return leave - enter > 1e-9


def stat(unit, name) -> float:
    return unit.stats.get(name, 0.0)


def _hit(attacker, target, data, moved=False) -> float:
    rule = data.get("hit")
    if rule is None or stat(target, "MOVERANGE") <= 0:
        return 1.0 if rule is None else 0.95
    dodge = stat(target, "DODGE") * (DODGE_KEPT if moved else 1.0)
    if rule == "ratio":
        return min(1.0, 0.75 + ratio_bonus(stat(attacker, "ACCURACY"), dodge))
    return hit_chance(stat(attacker, "ACCURACY"), dodge)


def _crit(attacker, target, data) -> float:
    if not data.get("crit"):
        return 0.0
    edge = min(MAX_RATIO_CRIT, ratio_bonus(stat(attacker, "ACCURACY"), stat(target, "DODGE")))
    return min(1.0, max(0.0, BASE_CRIT + edge + stat(attacker, "CRIT_RATING")))


def _primary(attacker, terms) -> float:
    own = max(stat(attacker, s) for s in ("WILL", "STRENGTH", "AGILITY"))
    return sum(share * (own if name == "OWN" else stat(attacker, name))
               for name, share in terms.get("primary", {}).items())


def amount(attacker, terms, target=None, tier=1.0, extra=0.0) -> float:
    """A damage or healing term before the target's armor."""
    base = 1.0 if terms["stat"] == "CONST" else stat(attacker, terms["stat"])
    bonus = terms.get("add", 0.0) + _primary(attacker, terms) + extra
    if terms.get("ratio") and target is not None:
        bonus += ratio_bonus(stat(attacker, "ACCURACY"), stat(target, "DODGE"))
    return damage(base, 0, scale=terms["mult"], tier=tier, bonus=bonus)


def _dealt(attacker, target, data, tier, extra=0.0) -> float:
    total = 0.0
    for terms in data.get("damage", ()):
        if terms["stat"] == "DEALT":
            continue
        dealt = amount(attacker, terms, target, tier if terms.get("tiers") else 1.0, extra)
        if terms.get("armor"):
            pierced = 1 - min(1.0, max(0.0, stat(attacker, "ARMOR_PENETRATE")))
            dealt -= stat(target, "RESIST" if terms.get("magical") else "ARMOR") * pierced
        total += max(0.0, dealt)
    return total


@dataclass
class Strike:
    hit: float
    crit: float      # chance of landing a critical
    expected: float  # damage, never counting more than the target has left
    kill: float
    down: float = 0.0  # chance of a fatal hit, which Explosive Decoy lets a unit survive


def strike(attacker, target, data, health=None, moved=False) -> Strike:
    health = target.health if health is None else health
    if not data or not data.get("damage") or health <= 0:
        return Strike(0.0, 0.0, 0.0, 0.0)
    hit, crit = _hit(attacker, target, data, moved), _crit(attacker, target, data)
    expected = kill = 0.0
    for tiers, chance, extra in ((HIT_TIERS, 1 - crit, 0.0),
                                 (CRIT_TIERS, crit, stat(attacker, "CRIT_DAMAGE") / 100)):
        for tier, share in tiers:
            dealt = _dealt(attacker, target, data, tier, extra)
            expected += hit * chance * share * min(dealt, health)
            kill += hit * chance * share * (dealt >= health)
    return Strike(hit, hit * crit, expected, 0.0 if revival(target) else kill, kill)


def revival(unit) -> float:
    """The health a unit with Explosive Decoy gets back after a fatal hit, 0 for others."""
    for talent, _ in unit.talents:
        share = combat_data.table("talents").get(talent, {}).get("survives")
        if share:
            return share * stat(unit, "MAXHP")
    return 0.0


def spend_revivals(units, revived: set):
    """Take Explosive Decoy off units that have used it: it saves them once a fight.
    One that just did has exactly the health it comes back with."""
    for unit in units:
        back = revival(unit)
        if back and abs(unit.health - back) <= 0.01 * stat(unit, "MAXHP"):
            revived.add(unit.gid)
        if back and unit.gid in revived:
            unit.talents = [(talent, rank) for talent, rank in unit.talents
                            if not combat_data.table("talents").get(talent, {}).get("survives")]


def triggers(unit, *events):
    for talent, rank in unit.talents:
        for trigger in combat_data.talent_triggers(talent, rank):
            if trigger.get("ability") and set(events) & set(trigger.get("on", ())):
                yield trigger, combat_data.ability(trigger["ability"])


def _fits(trigger, category) -> bool:
    return category in ATTACKS and category in trigger.get("when", ATTACKS)


def basic_attack(unit) -> dict:
    """What a unit most likely attacks with; exact for ours, inferred for the rest."""
    if stat(unit, "ATTACKRANGE") <= 1:
        return combat_data.BASIC_ATTACKS["melee"]
    magical = stat(unit, "WILL") > max(stat(unit, "STRENGTH"), stat(unit, "AGILITY"))
    return combat_data.BASIC_ATTACKS["magic" if magical else "ranged"]


class Tactics:
    def __init__(self, battle, plan, memory: Memory, weights: dict):
        self.battle, self.plan, self.memory = battle, plan, memory
        spend_revivals(battle.units.values(), memory.revived)
        self.unit = battle.units[plan.gid]
        self.tiles = {tile.index: tile for tile in battle.tiles}
        self.plans = {p.gid: p for p in battle.plans}
        self.enemies = [e for e in battle.enemies_of(self.unit) if self.health(e) > 0]
        self.enemies = [e for e in self.enemies if e.gid not in memory.charmed] or self.enemies
        self.allies = battle.allies_of(self.unit)
        self.turns_left = self._turns_left()
        # Units the fight is decided by: enemies to defeat, or allies to keep alive.
        self.decisive = {i for objective in battle.objectives for i in objective.units}
        # Defeating these only makes more of them, so it has to be worth it.
        self.spared = (memory.regrows - self.decisive
                       if any(e.template in self.decisive for e in self.enemies) else set())
        wanted = {i for o in battle.objectives if o.kind == "Interact" for i in o.units}
        props = [u for u in battle.units.values() if u.is_prop and u.template in wanted]
        least = min((memory.used[u.gid] for u in props), default=0)
        broken = {i for o in battle.objectives if o.kind == "KillUnit" for i in o.units}
        self.breakables = [u for u in battle.units.values()
                           if u.is_prop and u.template in broken and self.health(u) > 0]
        self.levers = [u for u in props if memory.used[u.gid] == least] + self.breakables
        self.obstacles = [u.position for u in battle.units.values() if u.is_prop and u.health > 0]
        self.weights = weights
        self.avoided = set()
        self._drawn = {}  # gid of an enemy -> see _others
        self.moves = [self.tiles[i] for i in plan.moves
                      if i in self.tiles and not self._taken(self.tiles[i].position)]
        self._learn_blocked()

    def _learn_blocked(self):
        """Walls are not in what is read of the board, but the game offers no shot through them."""
        within = stat(self.unit, "ATTACKRANGE")
        if within <= 1 or self.plan.basic is None:
            return
        here = self.position(self.unit)
        offered = {self.tiles[i].position for i in self.plan.basic.targets if i in self.tiles}
        self.memory.blocked.update((here, self.position(e)) for e in self.enemies
                                   if distance(here, self.position(e)) <= within
                                   and self.position(e) not in offered)

    @property
    def caution(self) -> float:
        return max(0.0, self.weights["exposure"]
                   - self.weights["impatience"] * self.memory.quiet_turns)

    def _turns_left(self) -> float:
        """How long the fight should still last after this turn, for effects that need time."""
        self.turns_left = 1.0
        dealt = sum(self.earning(a) for a in self.allies)
        goals = {i for objective in self.battle.objectives for i in objective.units}
        prey = [e for e in self.enemies if e.template in goals] or self.enemies
        health = sum(self.health(e) for e in prey)
        return min(MAX_TURNS, max(0.0, health / dealt - 0.5)) if dealt else MAX_TURNS

    def health(self, unit) -> float:
        return self.memory.health.get(unit.gid, unit.health)

    def position(self, unit) -> tuple:
        return self.memory.positions.get(unit.gid, unit.position)

    def _taken(self, position) -> bool:
        return any(self.position(u) == position for u in self.battle.units.values()
                   if u.health > 0 and u.gid != self.unit.gid)

    def threat(self, unit, against=None) -> float:
        """The damage a unit's basic attack does per turn to the average opponent."""
        foes = against or self.battle.enemies_of(unit)
        attack = basic_attack(unit)
        return sum(strike(unit, f, attack, max(f.health, 1)).expected for f in foes) / len(foes) if foes else 0.0

    def earning(self, unit) -> float:
        """The damage a unit does per turn with its best power and its talents, on the attack and in reply."""
        foes = self.battle.enemies_of(unit)
        if not foes:
            return 0.0
        attack = basic_attack(unit)
        mean = lambda data: sum(strike(unit, f, data, max(f.health, 1)).expected for f in foes) / len(foes)
        blows = [strike(unit, f, attack, max(f.health, 1)) for f in foes]
        hit, crit = sum(b.hit for b in blows) / len(blows), sum(b.crit for b in blows) / len(blows)
        total = mean(attack)
        if unit.gid in self.plans:  # its powers grow with the same stats
            total = max(total, self._best_blow(unit))
        place, within = self.position(unit), max(1, stat(unit, "ATTACKRANGE"))
        coming = sum(distance(self.position(f), place) > within for f in foes)
        mates = max(1, len(self.battle.allies_of(unit)))
        for talent, rank in unit.talents:
            for trigger in combat_data.talent_triggers(talent, rank):
                answer = combat_data.ability(trigger["ability"]) if trigger.get("ability") else None
                if not answer or not answer.get("damage"):
                    continue
                on, times = trigger.get("on", ()), trigger.get("times", 1)
                if "AT_ENTER" in on:
                    close = answer["category"] in ("melee", "aura")
                    often = min(times, len(foes) / mates if close else coming / max(1.0, self.turns_left))
                elif {"ABILITY_TargetStart", "ABILITY_TargetEnd", "ABILITY_TargetFailed"} & set(on):
                    fits = [f for f in foes if _fits(trigger, basic_attack(f)["category"])]
                    share = 0.4 if "ABILITY_TargetFailed" in on else 0.6 if "ABILITY_TargetStart" not in on else 1.0
                    often = min(times, share * len(fits) / mates)
                elif not _fits(trigger, attack["category"]):
                    continue
                elif "ABILITY_ActivateEnd" in on:
                    often = trigger.get("chance", 1.0)
                elif "ABILITY_ActivateFailed" in on:
                    often = 1 - hit
                elif "COMBAT_DamageDealEnd" in on or "COMBAT_OnKill" in on:
                    often = crit
                else:
                    continue
                total += often * mean(answer)
        return total

    def _best_blow(self, unit) -> float:
        best = 0.0
        for ability in self.plans[unit.gid].powers:
            data = ability.data or {}
            if data.get("damage") and "enemy" in data["targets"]:
                for i in ability.targets:
                    if i in self.tiles:
                        caught = self._in_area(data, self.battle.enemies_of(unit), None, self.tiles[i], unit)
                        best = max(best, sum(strike(unit, e, data).expected for e in caught))
        return best

    def stake(self, unit) -> float:
        """How much more than others a unit matters."""
        return self.weights["objective"] if unit.template in self.decisive else 1.0

    def worth(self, attacker, target, result: Strike) -> float:
        if target.template in self.spared and target.alliance != self.unit.alliance:
            # Wearing it down counts too: bonus attacks and pets soon finish what is weak.
            return (-min(1.0, result.expected / max(1.0, self.health(target)))
                    * self.weights["kill"] * self.threat(target))
        # Finishing one enemy before the next leaves fewer of them to hit back.
        worn = min(1.0, result.expected / max(1.0, self.health(target)))
        finished = result.kill + (1 - result.kill) * PROGRESS * worn
        value = result.expected + finished * self.weights["kill"] * self.threat(target)
        if result.down > result.kill:
            value = max(0.0, value - result.down * revival(target))
        return value * self.memory.alive.get(target.gid, 1.0) * self.stake(target)

    def _answers(self, target, data, result: Strike, spot):
        """The target's talents that answer an attack: trigger, ability and chance."""
        for trigger, answer in triggers(target, "ABILITY_TargetStart", "ABILITY_TargetFailed",
                                        "ABILITY_TargetEnd"):
            if not _fits(trigger, data["category"]):
                continue
            if trigger.get("adjacent") and distance(spot, self.position(target)) > 1:
                continue
            if answer.get("charm"):
                chance = trigger["chance"]
            elif "ABILITY_TargetStart" in trigger["on"]:
                chance = 1.0
            elif "ABILITY_TargetFailed" in trigger["on"]:
                chance = 1 - result.hit
            else:
                chance = 1 - result.kill
            yield trigger, answer, chance

    def _attackers(self, target) -> int:
        """How many of our units that still need an order could attack ``target``, this one included."""
        there = self.position(target)
        return 1 + sum(1 for plan in self.battle.plans
                       if plan.gid != self.unit.gid and plan.gid not in self.memory.ordered
                       and any(i in self.tiles and self.tiles[i].position == there for i in plan.basic.targets))

    def _reactions(self, target, data, result: Strike, spot) -> float:
        """What the target's talents are expected to do back to us. They only answer so often
        a turn, so units attacking the same target share that, and once spent it is free."""
        cost = 0.0
        moved = spot != self.position(self.unit)
        for trigger, answer, chance in self._answers(target, data, result, spot):
            left = max(0.0, trigger.get("times", 1) - self.memory.provoked[target.gid, trigger["ability"]])
            chance *= min(1.0, left / self._attackers(target))
            if answer.get("charm"):
                cost += chance * self._charm(self.unit, answer["charm"], self.allies)
            else:
                back = strike(target, self.unit, answer, self.health(self.unit), moved)
                cost += chance * self.worth(target, self.unit, back)
        return (cost * self._patience() + self._decoy(target, result, self.position(target), self.allies, spot))

    def _patience(self) -> float:
        """Waiting for a safer moment is only worth it for so long."""
        return max(0.0, 1 - self.weights["impatience"] * self.memory.quiet_turns)

    def _decoy(self, unit, result: Strike, center, foes, spot) -> float:
        """What a unit's Explosive Decoy does to its foes if a hit is fatal to it. ``spot``
        is where our own unit will be."""
        if result.down <= result.kill:
            return 0.0
        total = 0.0
        for _, blast in triggers(unit, "COMBAT_DamageReceiveStart"):
            for foe in foes:
                place = spot if foe is self.unit else self.position(foe)
                if blast and distance(place, center) <= blast.get("size", 1):
                    total += self.worth(unit, foe, strike(unit, foe, blast, self.health(foe)))
            break  # the second entry is the same talent in PvP
        return result.down * total

    def _chains(self, target, data, result: Strike, spot) -> float:
        """What our own talents are expected to add to an attack."""
        gain = 0.0
        left = max(1.0, self.health(target) - result.expected)
        others = [e for e in self.enemies if e.gid != target.gid
                  and distance(self.position(e), spot) <= max(1, stat(self.unit, "ATTACKRANGE"))]
        for trigger, extra in triggers(self.unit, "ABILITY_ActivateEnd", "ABILITY_ActivateFailed",
                                       "COMBAT_OnKill", "COMBAT_DamageDealEnd"):
            if not _fits(trigger, data["category"]) or not extra:
                continue
            again = self.worth(self.unit, target, strike(self.unit, target, extra, left))
            if "ABILITY_ActivateEnd" in trigger["on"]:
                gain += trigger.get("chance", 1.0) * (1 - result.kill) * again
            elif "ABILITY_ActivateFailed" in trigger["on"]:
                gain += (1 - result.hit) * again
            else:
                # The bonus attack goes to anyone within reach, the target included.
                fresh = [self.worth(self.unit, e, strike(self.unit, e, extra, self.health(e)))
                         for e in others]
                gain += result.kill * (sum(fresh) / len(fresh) if fresh else 0.0)
                if trigger.get("crit"):
                    pool = fresh + [again]
                    gain += max(0.0, result.crit - result.kill) * sum(pool) / len(pool)
        return gain

    def _spot(self, target_position) -> tuple:
        """Where we end up attacking from; the client picks the tile, so this is a guess."""
        here = self.position(self.unit)
        if distance(here, target_position) <= max(1, stat(self.unit, "ATTACKRANGE")):
            return here
        return min((t.position for t in self.moves),
                   key=lambda p: (distance(p, target_position), distance(p, here)), default=here)

    def _set_off(self, spot):
        """The enemy talents that answer walking to ``spot``: enemy, trigger, ability and how likely
        it still answers this turn."""
        here = self.position(self.unit)
        if spot == here:
            return
        for enemy in self.enemies:
            was, now = distance(self.position(enemy), here), distance(self.position(enemy), spot)
            for trigger, answer in triggers(enemy, "AT_ENTER", "AT_EXIT"):
                reach = 1 if answer["category"] in ("melee", "aura") else max(1, stat(enemy, "ATTACKRANGE"))
                if (was > reach >= now) if "AT_ENTER" in trigger["on"] else (was <= reach < now):
                    left = trigger.get("times", 1) - self.memory.provoked[enemy.gid, trigger["ability"]]
                    yield enemy, trigger, answer, min(1.0, max(0.0, left))

    def _walking(self, spot) -> float:
        """What enemies do to a unit that walks up to, or away from, them."""
        cost = 0.0
        for enemy, _, answer, chance in self._set_off(spot):
            back = strike(enemy, self.unit, answer, self.health(self.unit), moved=True)
            cost += chance * self.worth(enemy, self.unit, back)
            # Such as Hold the Line, which stops a unit in its tracks.
            cost -= chance * sum(self._effect(self.unit, effect)
                                 for effect in answer.get("effects", ()) if not effect["self"])
        return cost

    def _harm(self, enemy, unit, spot) -> float:
        """What an attack by ``enemy`` on ``unit`` at ``spot`` costs us, less what its reactions give back."""
        attack = basic_attack(enemy)
        taken = strike(enemy, unit, attack, self.health(unit), moved=spot != self.position(unit))
        cost = self.worth(enemy, unit, taken)
        for trigger, answer in triggers(unit, "ABILITY_TargetStart", "ABILITY_TargetFailed", "ABILITY_TargetEnd"):
            if _fits(trigger, attack["category"]):
                chance = 1 - taken.hit if "ABILITY_TargetFailed" in trigger["on"] else 1 - taken.kill
                cost -= chance * strike(unit, enemy, answer, self.health(enemy)).expected
        return cost - self._decoy(unit, taken, spot, self.enemies, spot)

    def _others(self, enemy) -> tuple:
        """How strongly the rest of us in its reach draw an enemy, and what its attack on one of them costs."""
        if enemy.gid not in self._drawn:
            there, pull, harm = self.position(enemy), 0.0, 0.0
            for ally in self.allies:
                spot = self.position(ally)
                if ally.gid != self.unit.gid and in_reach(enemy, there, spot):
                    closeness = 1 / max(1, distance(there, spot))
                    pull += closeness
                    harm += closeness * self._harm(enemy, ally, spot)
            self._drawn[enemy.gid] = pull, harm / pull if pull else 0.0
        return self._drawn[enemy.gid]

    def _exposure(self, spot) -> float:
        """What it costs us in the enemy's next turn that the unit is there. It spares the others
        the attacks that it draws."""
        total = 0.0
        for enemy in self.enemies:
            there = self.position(enemy)
            if in_reach(enemy, there, spot):
                # In recorded fights, how often enemies went for somebody was close to this.
                closeness = 1 / max(1, distance(there, spot))
                pull, spared = self._others(enemy)
                total += closeness / (closeness + pull) * (self._harm(enemy, self.unit, spot) - spared)
        return total * self.caution

    def _changed(self, unit, mods):
        stats = dict(unit.stats)
        for name, how, value in mods:
            if isinstance(value, dict):  # shares of the caster's own stats
                value = sum(share * stat(self.unit, own) for own, share in value.items())
                stats.setdefault(name, 0.0)
            if name in stats:
                stats[name] = (stats[name] * (1 + value) if how == "multadd" else
                               stats[name] * value if how == "multiply" else stats[name] + value)
        return replace(unit, stats=stats)

    def _incoming(self, unit) -> float:
        """The damage one opponent's basic attack does to a unit, on average."""
        foes = self.battle.enemies_of(unit)
        return sum(strike(f, unit, basic_attack(f), max(unit.health, 1)).expected
                   for f in foes) / len(foes) if foes else 0.0

    def _effect(self, unit, effect) -> float:
        """How much better (or, below zero, worse) off an effect leaves ``unit``."""
        turns = min(effect.get("turns") or 1, self.turns_left) * LATER
        value = 0.0
        if effect.get("mods"):
            changed = self._changed(unit, effect["mods"])
            once = min(1, turns) if "HIDDEN" in effect.get("status", ()) else turns
            value += once * (self.earning(changed) - self.earning(unit))
            value += turns * (self._incoming(unit) - self._incoming(changed))
        if "grants" in effect:
            talented = replace(unit, talents=[*unit.talents, (effect["grants"], 1)])
            value += turns * (self.earning(talented) - self.earning(unit))
        if "taken" in effect:
            value += turns * (1 - effect["taken"]) * self._incoming(unit)
        if "sponge" in effect:
            value += LATER * amount(self.unit, effect["sponge"])
        for status in effect.get("status", ()):
            value += {"HIDDEN": self.caution * self._incoming(unit),
                      "NO_ATTACK": -turns * self.threat(unit),
                      "NO_MOVE": -0.2 * self.threat(unit)}.get(status, 0.0)
        return value

    def _affected(self, data, target, tile) -> list:
        hostile = "enemy" in data["targets"] or (target is None and bool(data.get("damage")))
        return self._in_area(data, self.enemies if hostile else self.allies, target, tile)

    def _in_area(self, data, side, target, tile, unit=None) -> list:
        """Who a power catches on ``tile``, used by our own unit or another."""
        unit = unit or self.unit
        area = data.get("area")
        if area == "team":
            return side
        if area in ("radial", "cardinal", "ordinal"):
            size = data.get("size", 1)
            radius = stat(unit, size) if isinstance(size, str) else size

            def fits(u):
                down, right = (abs(a - b) for a, b in zip(self.position(u), tile.position))
                return (max(down, right) <= radius
                        and (area == "radial" or (down == right if area == "ordinal" else not (down and right))))
            return [u for u in side if fits(u)]
        if area in ("line", "cone") and tile is not None:
            size = data.get("size") or 1
            length = stat(unit, size) if isinstance(size, str) else size
            here = self.position(unit)
            aim = tuple(a - b for a, b in zip(tile.position, here))

            def swept(u):
                way = tuple(a - b for a, b in zip(self.position(u), here))
                ahead, aside = sum(a * w for a, w in zip(aim, way)), abs(aim[0] * way[1] - aim[1] * way[0])
                return way == aim or (ahead > 0 and max(map(abs, way)) <= length
                                      and aside <= (max(map(abs, aim)) if area == "line" else ahead) / 2)
            return [u for u in side if swept(u)]
        if target is None and unit is not self.unit:
            return [u for u in side if self.position(u) == tile.position]
        return [target] if target is not None and target in side else []

    def _power(self, ability, target, tile) -> float:
        data = ability.data
        affected = self._affected(data, target, tile)
        value = sum(map(self._prize, self._broken(data, target, tile)))
        if data.get("damage") and {"enemy", "ally"} <= set(data["targets"]):
            # It hits everyone in the area, our own side included.
            for ally in self._in_area(data, self.allies, target, tile):
                harm = strike(self.unit, ally, data, self.health(ally))
                value -= self.weights["harm"] * self.worth(self.unit, ally, harm)
        for unit in affected:
            result = strike(self.unit, unit, data, self.health(unit))
            value += self.worth(self.unit, unit, result)
            if self.memory.running.get((unit.gid, ability.power), 0) >= self.battle.turn:
                continue
            hostile = unit.alliance != self.unit.alliance
            if data.get("charm") and hostile:
                value += self.weights["effects"] * self._charm(unit, data["charm"], self.enemies)
            if data.get("turns_on_friends") and hostile:
                value += self._discord(unit, data["turns_on_friends"])
            for effect in data.get("effects", ()):
                on = self.unit if effect["self"] else unit
                gain = self._effect(on, effect)
                if "pulse" in effect:
                    pulse = amount(self.unit, effect["pulse"], unit) * min(effect["turns"] or 1, self.turns_left) * LATER
                    room = self.health(unit) - result.expected if hostile else self._missing(unit)
                    value += (self.weights["effects" if hostile else "healing"]
                              * max(0.0, min(pulse, room)))
                gain *= self.weights["effects"] * self.stake(on)
                value += gain if on.alliance == self.unit.alliance else -gain
        for terms in data.get("heal", ()):
            healed = [self.unit] if terms["self"] else affected
            for unit in healed:
                if unit.alliance != self.unit.alliance:
                    continue
                dealt = sum(strike(self.unit, u, data, self.health(u)).expected for u in affected)
                heal = dealt * terms["mult"] if terms["stat"] == "DEALT" else amount(self.unit, terms, unit)
                value += self.weights["healing"] * self.stake(unit) * min(heal, self._missing(unit))
        if data.get("summons") and self.enemies:
            value += self.weights["summons"] * self.turns_left * LATER * self.threat(self.unit)
        return value

    def _discord(self, unit, base) -> float:
        """A hurt enemy may hit one of its friends."""
        reach = max(1, stat(unit, "ATTACKRANGE"))
        friends = [e for e in self.enemies if e.gid != unit.gid
                   and distance(self.position(e), self.position(unit)) <= reach]
        if not friends or self._missing(unit) <= 0:
            return 0.0
        chance = base + ratio_bonus(stat(self.unit, "WILL"), stat(unit, "WILL"))
        return min(1.0, max(0.0, chance)) * self.threat(unit, friends)

    def _charm(self, unit, turns, side) -> float:
        """A unit that changes sides stops hitting its foes and hits its friends instead."""
        friends = [e for e in side if e.gid != unit.gid]
        swing = self.threat(unit) + (self.threat(unit, friends) if friends else 0.0)
        return (min(turns, self.turns_left) * LATER * swing
                * self.memory.alive.get(unit.gid, 1.0))

    def _missing(self, unit) -> float:
        return max(0.0, stat(unit, "MAXHP") - unit.health)

    def _use(self, ability) -> list:
        data = ability.data
        if not data:
            return []
        at = {self.position(u): u for u in self.battle.units.values() if u.health > 0 and not u.is_prop}
        props = {u.position for u in self.battle.units.values() if u.is_prop and u.health > 0}
        if ability.power:
            goals = {u.position: u for u in self.breakables}
            at, props = at | goals, props - goals.keys()
        here = self.position(self.unit)
        options = []
        for index in ability.targets:
            tile = self.tiles.get(index)
            if tile is None or tile.position in props:
                continue
            target = at.get(tile.position)
            if target is None:
                if "tile" not in data["targets"]:
                    continue
            elif self.health(target) <= 0 or target.gid in self.memory.charmed:
                continue
            else:
                friendly = target.alliance == self.unit.alliance
                if ("ally" if friendly else "enemy") not in data["targets"]:
                    continue
            if target is not None and target.is_prop:
                spot = self._spot(tile.position) if data["category"] == "melee" else here
                score = self._power(ability, target, tile)
                sound = score > 0
                score -= self.weights["reactions"] * self._walking(spot)
            elif data["category"] in ATTACKS and target is not None:
                spot = self._spot(tile.position) if data["category"] == "melee" else here
                result = strike(self.unit, target, data, self.health(target))
                score = (self._power(ability, target, tile) if ability.power
                         else self.worth(self.unit, target, result))
                score += self.weights["chains"] * self._chains(target, data, result, spot)
                sound = score > 0
                score -= self.weights["reactions"] * (
                    self._reactions(target, data, result, spot) + self._walking(spot))
            else:
                # Teleporting sets off nothing on the way, unlike walking.
                spot = tile.position if data.get("teleports") and target is None else here
                score = self._power(ability, target, tile)
                if spot != here and not data.get("damage"):
                    score += self._advance(spot)
                sound = score > 0
            options.append(Option("use", score - self._exposure(spot), ability, target, tile, spot,
                                  self._affected(data, target, tile), sound, pays=score > 0))
        return options

    def _broken(self, data, target, tile) -> list:
        """The props the objective wants destroyed that an attack or power hits. They fall to any blow."""
        if not data.get("damage") or data.get("no_props") or data.get("area") == "team":
            return []
        return self._in_area(data, self.breakables, target, tile)

    def _prize(self, prop) -> float:
        """What using or destroying a prop the objective is about is worth."""
        # One that is still there after we hit it may not fall to that at all.
        tries = self.memory.used[prop.gid] if prop in self.breakables else 0
        return self.weights["objective"] * stat(self.unit, "DAMAGE") / 2 ** tries

    def _lever_reach(self, prop) -> float:
        return max(1, stat(self.unit, "ATTACKRANGE")) if prop in self.breakables else 1

    def _interact(self) -> list:
        """Using the props the objective is about, which the game offers like enemies to attack."""
        at = {u.position: u for u in self.levers}
        options = []
        for index in self.plan.basic.targets:
            tile = self.tiles.get(index)
            if tile is None or tile.position not in at:
                continue
            here = self.position(self.unit)
            prop = at[tile.position]
            spot = here if distance(here, tile.position) <= self._lever_reach(prop) else min(
                (t.position for t in self.moves),
                key=lambda p: (distance(p, tile.position), distance(p, here)), default=here)
            score = (self._prize(prop) - self.weights["reactions"] * self._walking(spot)
                     - self._exposure(spot))
            options.append(Option("use", score, self.plan.basic, prop, tile, spot))
        return options

    def _approach(self, spot) -> tuple:
        """What being at ``spot`` is worth for getting closer to a prop to interact with, and which."""
        here, best = self.position(self.unit), (0.0, None)
        for lever in [u for u in self.levers if u.gid not in self.memory.claimed] or self.levers:
            start = distance(here, lever.position)
            if start > self._lever_reach(lever):
                share = (start - distance(spot, lever.position)) / start
                best = max(best, (self.weights["advance"] * self._prize(lever) * share, lever.gid),
                           key=lambda found: found[0])
        return best

    def _advance(self, spot) -> float:
        """What being at ``spot`` is worth for getting closer to the enemy."""
        if not self.enemies:
            return 0.0
        prey = [e for e in self.enemies if e.gid not in self.avoided] or self.enemies
        prey = [e for e in prey if e.template in self.decisive] or prey

        within = max(1, stat(self.unit, "ATTACKRANGE"))

        def steps(position, target):
            """1 when it could be attacked from there."""
            blocked = within > 1 and ((position, target) in self.memory.blocked
                                      or any(in_the_way(position, target, o) for o in self.obstacles))
            return max(2 if blocked else 1, distance(position, target) - within + 1)

        def gap(position):
            return min(steps(position, self.position(e)) for e in prey)

        start = gap(self.position(self.unit))
        if start <= 1:
            return 0.0
        return self.weights["advance"] * self.stake(prey[0]) * self.threat(self.unit) * (start - gap(spot)) / start

    def _move(self) -> list:
        found = []
        for tile in self.moves:
            spot = tile.position
            closer = max(self._advance(spot), self._approach(spot)[0])
            score = (closer - self.weights["reactions"] * self._walking(spot)
                     - self._exposure(spot))
            found.append(Option("move", score, tile=tile, spot=spot, sound=closer > 0))
        return found

    def options(self) -> list:
        """Every legal order for the unit, best first."""
        here = self.position(self.unit)
        found = [Option("skip", -self._exposure(here), spot=here)]
        if self.enemies or self.levers:
            found += self._interact()  # first, to save a power that is worth no more
            for ability in [self.plan.basic, *self.plan.powers]:
                found += self._use(ability)
            found += self._move()
        return sorted(found, key=lambda o: o.score, reverse=True)

    def approaches(self, option: Option, unit) -> bool:
        """Whether an order brings the unit next to another it was not next to."""
        there = self.position(unit)
        return distance(option.spot, there) <= 1 < distance(self.position(self.unit), there)

    def commit(self, option: Option):
        """Remember an order, so the units after this one plan around it."""
        memory = self.memory
        memory.ordered.add(self.unit.gid)
        if option.kind == "move" or option.kind == "use" and not option.ability.data.get("teleports"):
            for enemy, trigger, _, chance in list(self._set_off(option.spot)):
                memory.provoked[enemy.gid, trigger["ability"]] += chance
        if option.kind == "move":
            memory.claimed.add(self._approach(option.tile.position)[1])
            memory.positions[self.unit.gid] = option.tile.position
        if option.kind != "use":
            return
        data = option.ability.data
        props = self._broken(data, option.target, option.tile)
        for prop in props:
            memory.health[prop.gid] = 0
        if option.target is not None and option.target.is_prop:
            memory.positions[self.unit.gid] = option.spot
            props = props or [option.target]
        memory.used.update(prop.gid for prop in props)
        for unit in self._affected(data, option.target, option.tile) or [option.target]:
            if unit is None or unit.is_prop:
                continue
            if unit.alliance != self.unit.alliance:
                result = strike(self.unit, unit, data, self.health(unit))
                if unit is option.target:
                    for trigger, _, chance in self._answers(unit, data, result, option.spot):
                        memory.provoked[unit.gid, trigger["ability"]] += chance
                memory.health[unit.gid] = self.health(unit) - result.expected
                memory.alive[unit.gid] = memory.alive.get(unit.gid, 1.0) * (1 - result.down)
                if unit is option.target and data["category"] in ATTACKS:
                    # Bonus attacks mostly land on the same target and often finish it.
                    left = max(1.0, memory.health[unit.gid])
                    more = min(left, max(0.0, self._chains(unit, data, result, self._spot(unit.position)))
                               / self.stake(unit))
                    memory.health[unit.gid] = left - 0.8 * more
                    memory.alive[unit.gid] *= 1 - 0.8 * (more / left) ** 3
                if data.get("charm"):
                    memory.charmed.add(unit.gid)
            turns = max((e.get("turns") or 0 for e in data.get("effects", ())), default=0)
            if option.ability.power and turns:
                memory.running[unit.gid, option.ability.power] = self.battle.turn + turns - 1
        if data["category"] == "melee" and option.target is not None:
            memory.positions[self.unit.gid] = self._spot(option.tile.position)
        elif data.get("teleports") and option.target is None:
            memory.positions[self.unit.gid] = option.spot
