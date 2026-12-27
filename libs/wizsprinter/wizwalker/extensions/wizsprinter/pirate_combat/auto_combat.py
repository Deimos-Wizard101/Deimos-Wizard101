"""Auto combat for Pirate101: gives every unit we command its best order each turn."""
import asyncio
import time
from collections import defaultdict

from loguru import logger

from .playstyle import STANDARD, Chooser
from .tactics import Memory

KNOWN = ("KillUnit", "ProtectUnit", "DefeatAllEnemies", "DefeatAllHenchmen", "Interact")  # objectives it plays for
ORDER_DELAY = 0.4  # the client redraws the board and refreshes its plans after an order
SETUP_TIME = 3.0   # how long to wait for the client to plan for all our units
MAX_FAILURES = 3   # per turn, before giving up on ordering a unit


class PirateAutoCombat:
    """Plays the planning stage of each turn once, for one client."""

    def __init__(self, client):
        self.client = client
        self._fight = None
        self._played = None  # (fight, turn)
        self._turn = None
        self._memory = Memory()
        self._objectives = None
        self._foes = {}        # gid -> (template, most health) of the enemies last turn
        self._regrows = set()  # kept between fights, as those are often tried again
        self._start_orders()

    def _start_orders(self):
        self._ordered = set()
        self._failures = 0
        self._attacked = False

    def _start_turn(self, battle):
        self._turn = (battle.state, battle.turn)
        self._started = time.monotonic()
        self._start_orders()
        if battle.state != self._fight or battle.turn == 1:
            self._fight, self._memory, self._objectives = battle.state, Memory(regrows=self._regrows), None
            self._foes = {}
        self._learn_regrowth(battle)
        if battle.objectives != self._objectives:
            self._objectives = battle.objectives
            logger.debug("Pirate101 combat, objectives: "
                         + (", ".join(o.name or o.kind for o in battle.objectives) or "none"))
            for objective in battle.objectives:
                if objective.kind not in KNOWN:
                    logger.warning(f"Pirate101 combat: this fight has an objective Auto Combat does not know how to "
                                   f"play for, so it may need a hand: {objective.name or objective.kind}")
        self._memory.start_turn()

    def _learn_regrowth(self, battle):
        """Find the enemies that come back as two weaker ones for each that falls."""
        ours = battle.units.get(battle.player)
        if ours is None:
            return
        foes = {u.gid: (u.template, u.stats.get("MAXHP", 0.0)) for u in battle.enemies_of(ours)}
        fallen, fresh = defaultdict(list), defaultdict(list)
        for gid in self._foes.keys() - foes.keys():
            fallen[self._foes[gid][0]].append(self._foes[gid][1])
        for gid in foes.keys() - self._foes.keys():
            fresh[foes[gid][0]].append(foes[gid][1])
        for template, health in fallen.items():
            new = fresh[template]
            if template not in self._regrows and len(new) >= 2 * len(health) and max(new) < max(health):
                self._regrows.add(template)
                logger.debug(f"Pirate101 combat: {self._name_of(battle, template)} splits in two when defeated")
        self._foes = foes

    @staticmethod
    def _name_of(battle, template):
        return next((u.name for u in battle.units.values() if u.template == template and u.name), template)

    async def _order(self, battle, plan, option):
        if option.kind == "use":
            await self.client.order_use(battle, plan, option.ability, option.target, option.tile)
        elif option.kind == "move":
            await self.client.order_move(battle, plan, option.tile)
        else:
            await self.client.order_skip(battle, plan)

    async def tick(self) -> bool:
        """Play the current turn if it is waiting for orders. Returns whether it did."""
        battle = await self.client.battle()
        if battle is None or not battle.planning or not battle.plans:
            return False
        turn = (battle.state, battle.turn)
        if turn == self._played:
            return False
        if turn != self._turn:
            self._start_turn(battle)
        if battle.awaiting_plans() and time.monotonic() - self._started < SETUP_TIME:
            return False
        while True:
            battle = await self.client.battle()
            if battle is None or not battle.planning or (battle.state, battle.turn) != turn:
                return False
            plan = next((p for p in battle.plans if p.gid not in self._ordered), None)
            if plan is None:
                break
            gid = plan.gid
            chooser = Chooser(self.client.playstyle or STANDARD, battle, plan, self._memory)
            choice, considered = chooser.choose()
            name = "you" if gid == battle.player else battle.units[gid].name or f"unit {gid}"
            logger.debug(f"Pirate101 combat, turn {battle.turn}, {name} at "
                         f"{battle.units[gid].position}: " + ", ".join(map(str, considered[:3])))
            try:
                await self._order(battle, plan, choice)
            except Exception:
                self._failures += 1
                if self._failures < MAX_FAILURES:
                    raise
                logger.warning(f"Pirate101 combat: leaving {name} without an order")
            else:
                chooser.tactics.commit(choice)
                self._attacked |= choice.kind == "use" and bool(choice.ability.data.get("damage"))
            self._ordered.add(gid)
            await asyncio.sleep(ORDER_DELAY)
        await self.client.ready_turn(battle)
        self._memory.quiet_turns = 0 if self._attacked else self._memory.quiet_turns + 1
        self._played = turn
        return True
