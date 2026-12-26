"""Records how Auto Combat's fights go, to learn how to play them better. Not part of Deimos.

    python scripts/pirate_fight_log.py

starts Deimos with the recorder attached. Everything goes to pirate101_fights.jsonl in Deimos'
data folder, a JSON object per line: a "start" and an "end" for each fight, for each turn a
"turn" with the orders given and what they were expected to do, and a "blows" with what
everybody then really did. scripts/pirate_fight_report.py sums it up.
"""
import asyncio
import json
import os
import runpy
import struct
import sys
import time
import uuid
import zlib
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent
    sys.path[:0] = [str(ROOT), str(ROOT / "libs" / "piratepacer")]

from loguru import logger

from piratepacer.combat import PLAN_STAGE
from piratepacer.memory import PirateMemoryError
from wizwalker.extensions.wizsprinter import pirate_combat
from wizwalker.extensions.wizsprinter.pirate_combat import auto_combat, playstyle, tactics
from wizwalker.extensions.wizsprinter.pirate_combat.tactics import strike

from src import app_dirs, pirate_crew, pirate_powers

FIGHTING = range(1, 8)  # the stages of a fight still going on
LOOK_EVERY = 0.1        # seconds; blows leave the game's queue as they are played
FORGET = 2.0            # seconds after which a result at the same address is another one

# CombatStateBehaviorClient: the actions still to be played, and the one being played.
QUEUE_LIST, PLAYING = 0x1B8, 0x258
# The rest is in the reflection data, r816418.
ACTION_RESULTS = 0x34
INNER_RESULTS = PULSE_TARGETS = 0x30
# Results with nothing to learn from, by the class the client uses for them.
SHOWN_ONLY = {"ResultInfoPlayActionGraphicalClient", "ResultInfoDisplayClient", "ResultInfoToggleTalentClient",
              "ResultInfoUnitUpdate", "ResultInfoDeathClient", "ResultInfoPlaceUnitGraphicalClient",
              "ResultInfoVCUpdate", "ResultInfoMoveClient", "ResultInfoAddEffectGraphicalClient"}
MAX_RESULTS = 500


def strategy_version() -> str:
    """Changes with the code that decides, so that fights before and after can be compared."""
    try:
        code = b"".join(Path(module.__file__).read_bytes()
                        for module in (tactics, playstyle, pirate_crew, pirate_powers))
    except OSError:  # a frozen build has no sources
        return ""
    return f"{zlib.crc32(code):08x}"


def _list(memory, address: int) -> list:
    head = memory.read_ptr(address)
    values, node = [], memory.read_ptr(head) if head else 0
    while node and node != head and len(values) < MAX_RESULTS:
        node, _, value = struct.unpack("<III", memory.read_bytes(node, 12))
        if value:
            values.append(value)
    return values


def read_results(client, state: int) -> dict:
    """What the queued actions do: address -> ("ability", who, which) or ("hit", who, whom, with
    which ability, damage, armor's reduction, bonus, kind of hit, damage type, type, health left) or
    ("heal", who, whom, with which ability, health, health left) or, for poison and the like,
    ("pulse", whom, damage, health left) or ("other", 0, the class of a result not read yet)."""
    memory, found = client.memory, {}

    def results(addresses):
        for address in addresses:
            names = client.classes.of(address)
            if "ResultInfoMultiple" in names:
                results(_list(memory, address + INNER_RESULTS))
            elif "ResultInfoAbility" in names:
                found[address] = ("ability", *struct.unpack("<QI", memory.read_bytes(address + 0x30, 12)))
            elif "ResultInfoDamage" in names:
                who, whom, ability, result, damage, element, _, left, kind, bonus, reduction = struct.unpack(
                    "<QQIIiIIIIII", memory.read_bytes(address + 0x30, 0x34))
                found[address] = ("hit", who, whom, ability, damage, reduction, bonus, result, element, kind, left)
            elif "ResultInfoHeal" in names:
                who, whom, health, left, ability, _ = struct.unpack("<QQIIII", memory.read_bytes(address + 0x30, 0x20))
                found[address] = ("heal", who, whom, ability, health, left)
            elif "ResultInfoPulseDamage" in names:
                for target in _list(memory, address + PULSE_TARGETS):
                    found[target] = ("pulse", *struct.unpack("<QII", memory.read_bytes(target + 0x28, 16)))
            elif names and names[0] not in SHOWN_ONLY:
                found[address] = ("other", 0, names[0])

    for action in [memory.read_u32(state + PLAYING), *_list(memory, state + QUEUE_LIST)]:
        try:
            if action and "CombatAction" in client.classes.of(action):
                results(_list(memory, action + ACTION_RESULTS))
        except PirateMemoryError:
            pass  # it was just played
    return found


def look(client):
    """The fight in progress, cheaply enough to do often, or None."""
    state = client.combat.state()
    if state is None:
        return None
    conditions = state.conditions()
    stage = state.current_stage()
    return SimpleNamespace(
        state=state.address, stage=stage, turn=state.current_turn(), planning=stage == PLAN_STAGE,
        health={unit.object_id(): unit.health() for unit in state.units()},
        reached=bool(conditions) and all(c.read_bool("m_bIsComplete") for c in conditions),
        results=read_results(client, state.address))


class FightLog:
    """Follows one client's fights. Trouble with it must never disturb the fight."""

    def __init__(self, client, path):
        self.client = client
        self.path = Path(path)
        self._lock = asyncio.Lock()
        self._version = strategy_version()
        self._failed = False
        self._reset()

    def _reset(self):
        self._fight = None  # (its state's address, last turn seen)
        self._id = ""
        self._commanded = set()  # gids of the units the player gives orders
        self._units = {}    # gid -> (number in the file, whether it is on our side)
        self._health = {}
        self._goals = []    # the objectives, and the units each still needs defeated
        self._new = []      # units not in the file yet
        self._orders = []
        self._at = {}       # where each unit stood this turn
        self._blows = []
        self._seen = {}     # address -> (result, when last in the queue)
        self._reached = False
        self._hand, self._deck = [], []  # powers dealt to the player this turn, and all in their order

    def _write(self, event: str, **fields):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fight": self._id, "event": event, "at": round(time.time(), 1), **fields},
                               separators=(",", ":")) + "\n")

    async def _guard(self, step, *args):
        try:
            async with self._lock:
                await step(*args)
        except Exception as e:
            if not self._failed:
                self._failed = True
                logger.warning(f"Client {self.client.title} - Could not record a fight: {e}")

    async def follow(self, battle):
        """Call this often, with what ``look`` returned."""
        await self._guard(self._follow, battle)

    async def watch(self):
        while self.client.is_running():
            try:
                battle = await self.client._run(look, self.client) if self.client.hooked else None
            except PirateMemoryError:
                pass  # the fight is being set up or taken down
            else:
                await self.follow(battle)
            await asyncio.sleep(LOOK_EVERY if self._fight is not None else 0.5)

    async def _follow(self, battle):
        if self._fight is None:
            return
        state, turn = self._fight
        if battle is None or battle.stage not in FIGHTING or battle.state != state or battle.turn < turn:
            await self._end()
            return
        self._note(battle.results)
        if not battle.planning:
            self._health.update(battle.health)
            self._reached = battle.reached

    def _note(self, results: dict):
        now = time.monotonic()
        self._seen = {address: seen for address, seen in self._seen.items() if now - seen[1] < FORGET}
        for address, result in results.items():
            if self._seen.get(address, (None,))[0] != result:
                self._blows.append(result)
            self._seen[address] = (result, now)

    def _write_blows(self):
        if not self._blows:
            return
        number = lambda gid: self._units[gid][0] if gid in self._units else None
        self._write("blows", turn=self._fight[1], blows=[
            [kind, number(who), number(rest[0]), *rest[1:]] if kind in ("hit", "heal") else [kind, number(who), *rest]
            for kind, who, *rest in self._blows])
        self._blows = []

    async def _end(self):
        for kind, who, *rest in self._blows:
            if kind in ("hit", "pulse") and rest[-1] == 0:
                self._health[rest[0] if kind == "hit" else who] = 0  # the fight can be gone before the last ones fall
        ours = [self._health.get(gid, 0) for gid in self._commanded]
        theirs = [self._health.get(gid, 0) for gid, (_, own) in self._units.items() if not own]
        if not any(health > 0 for health in theirs):
            result = "won"
        elif not any(health > 0 for health in ours):
            result = "lost"
        elif self._reached or self._goals and all(
                kind == "Survive" or kind == "KillUnit" and gids and not any(self._health.get(g, 0) > 0 for g in gids)
                for kind, gids in self._goals):
            result = "won"  # the rest of the enemies need not fall, and the player may have
        elif (await self.client.vitals()).health <= 0:
            result = "lost"
        else:
            result = "unknown"  # fled, or the last blow landed between two looks
        fight, turns, health = self._id, self._fight[1], self._numbered_health()
        try:
            self._write_blows()
            self._write("end", result=result, turns=turns, health=health)
        finally:
            self._reset()
        logger.debug(f"Client {self.client.title} - Recorded fight {fight}: {result} after {turns} turns.")

    def _numbered_health(self) -> dict:
        return {self._units[gid][0]: health for gid, health in self._health.items() if gid in self._units}

    async def turn(self, battle):
        """A turn is about to be ordered."""
        await self._guard(self._turn, battle)

    async def _turn(self, battle):
        if self._fight is not None and (battle.state != self._fight[0] or battle.turn < self._fight[1]):
            await self._end()
        side = battle.units[battle.player].alliance
        self._goals = [(o.kind, [u.gid for u in battle.units.values() if u.template in o.units])
                       for o in battle.objectives]
        for gid, unit in battle.units.items():
            if gid in self._units or unit.is_prop:
                continue
            number = len(self._units)
            self._units[gid] = (number, unit.alliance == side)
            if unit.owner == battle.player:
                self._commanded.add(gid)
            self._new.append({"unit": number, "ours": unit.alliance == side, "commanded": unit.owner == battle.player,
                              "name": "you" if gid == battle.player else unit.name, "template": unit.template,
                              "class": unit.class_name, "rank": unit.rank, "level": unit.level,
                              "stats": {name: round(value, 3) for name, value in unit.stats.items() if value},
                              "talents": unit.talents})
        if self._fight is not None and battle.turn != self._fight[1]:
            self._write_blows()
        if self._fight is None:
            self._id = uuid.uuid4().hex[:12]
            goal = await self.client.quest_goal()
            self._write("start", strategy=self._version, zone=await self.client.zone_name(),
                        enemy=goal.enemy if goal is not None else "",
                        custom_playstyle=self.client.playstyle is not None, partial=battle.turn > 1,
                        board=sorted(tile.position for tile in battle.tiles),
                        places={self._units[gid][0]: battle.units[gid].position for gid in self._units})
            self._deck = [power.template_id for power in await self.client.powers()]
        self._hand = [ability.power for plan in battle.plans if plan.gid == battle.player for ability in plan.powers]
        self._fight, self._orders = (battle.state, battle.turn), []
        self._at = {self._units[gid][0]: unit.position for gid, unit in battle.units.items()
                    if gid in self._units and unit.health > 0}
        # Those gone from the board have fallen.
        self._health = {gid: battle.units[gid].health if gid in battle.units else 0 for gid in self._units}

    def order(self, battle, gid: int, choice, considered: list):
        """An order was given."""
        try:
            unit, ability = battle.units[gid], choice.ability
            expected = {}
            for target in choice.affected if ability is not None else ():
                if target.gid in self._units and target.alliance != unit.alliance:
                    blow = strike(unit, target, ability.data, health=float("inf"))
                    expected[self._units[target.gid][0]] = [round(blow.hit, 3), round(blow.expected, 1)]
            self._orders.append({
                "unit": self._units[gid][0], "do": choice.name, "power": ability.power if ability is not None else None,
                "score": round(choice.score, 1), "from": unit.position, "to": choice.spot,
                "tile": choice.tile.position if choice.tile is not None else None, "expected": expected,
                "over": [str(option) for option in considered if option is not choice][:2]})
        except Exception as e:
            if not self._failed:
                self._failed = True
                logger.warning(f"Client {self.client.title} - Could not record an order: {e}")

    async def ordered(self, battle):
        """All orders of the turn were given."""
        async def write():
            if self._fight is not None:
                self._write("turn", turn=battle.turn, new=self._new, hand=self._hand, deck=self._deck,
                            objectives=[[o.kind, o.name, o.units] for o in battle.objectives], health=self._numbered_health(),
                            at=self._at, orders=self._orders)
                self._new = []
        await self._guard(write)


class RecordedChooser(auto_combat.Chooser):
    considered = []  # by the last one to choose, whose order is given right after

    def choose(self):
        choice, considered = super().choose()
        RecordedChooser.considered = considered
        return choice, considered


class RecordedAutoCombat(pirate_combat.PirateAutoCombat):
    def __init__(self, client):
        super().__init__(client)
        self.log = FightLog(client, app_dirs.data_dir() / "pirate101_fights.jsonl")
        self._battle = None
        self._watching = asyncio.create_task(self.log.watch())

    async def _order(self, battle, plan, option):
        considered = RecordedChooser.considered
        if not self._ordered:
            await self.log.turn(battle)
        await super()._order(battle, plan, option)
        self.log.order(battle, plan.gid, option, considered)
        self._battle = battle

    async def tick(self) -> bool:
        played = await super().tick()
        if played and self._battle is not None:
            await self.log.ordered(self._battle)
        return played


def attach():
    """Call this before Deimos.py is run."""
    auto_combat.Chooser = RecordedChooser
    pirate_combat.PirateAutoCombat = RecordedAutoCombat


if __name__ == "__main__":
    os.chdir(ROOT)
    attach()
    sys.argv = [str(ROOT / "Deimos.py")]
    runpy.run_path(sys.argv[0], run_name="__main__")
