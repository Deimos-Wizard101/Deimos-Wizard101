"""The quest helper's view of the active goal, and what the player can interact with."""
from dataclasses import dataclass
from enum import IntEnum

from .memory import PirateMemoryError, resolve_unique
from .scaleform import STRING_TEXT, callee, list_nodes, operand

# QuestHelperThread's update: the active quest and goal, then the map of quests.
HELPER_PATTERN = (
    "8B 8E ?? ?? 00 00 3B 0D ?? ?? ?? ?? 8D 86 ?? ?? 00 00 75 ?? 8B 48 04 3B 0D ?? ?? ?? ?? 75 ?? "
    "0F B7 0D ?? ?? ?? ?? 39 8E ?? ?? 00 00 0F 87"
)
QUESTS_LOAD = 0x8F  # lea edi,[esi+quests], further into the same function
GOAL_LOOKUP_CALL = 0xF1  # quest->goal(id), which starts by loading the map of goals
# A handler that reads the global InteractionManager.
INTERACTIONS_PATTERN = "8B B4 24 E0 00 00 00 8B F9 8B 0D ?? ?? ?? ?? E8"
INTERACTION_LIST = 4
INTERACTION_COUNT = 8
INTERACTION_OWNER = 0x30  # the id of the object a prompt belongs to
# InteractionManager subscribing its handler to the interact key's event.
INTERACT_PATTERN = "68 ?? ?? ?? ?? 56 8D 44 24 24 50 8B CF C6 44 24 4C 0E E8"

QUEST_TITLE = 0x4C  # QuestData.m_title
GOAL_NAME = 0x44    # PirateGoalDataClient.m_name
GOAL_DONE = 0x64
GOAL_TYPE = 0x84
GOAL_ZONE = 0xB8
GOAL_OBJECT = 0xD8  # the one object the goal is about, when there is one

GOAL_MADLIBS = 0x8C  # MadlibBlock: what fills the blanks in the goal's text
MADLIB_LIST = 0x28
MADLIB_TOKEN = 0x28
MADLIB_VALUE = 0x44
ENEMY_TOKEN = "TALLYTEXT2"

NODE_PARENT = 4
NODE_RIGHT = 8
MAX_DEPTH = 64


class GoalType(IntEnum):
    """GoalTemplate::GOAL_TYPE"""

    UNKNOWN = 0
    BOUNTY = 1
    BOUNTY_COLLECT = 2
    SCAVENGE = 3
    PERSONA = 4
    WAYPOINT = 5
    SCAVENGE_FAKE = 6
    ACHIEVE_RANK = 7
    USAGE = 8
    COMPLETE_QUEST = 9
    QUEST_FINDER = 10

    @classmethod
    def _missing_(cls, value):
        return cls.UNKNOWN


@dataclass(frozen=True)
class QuestGoal:
    """The goal the quest arrow leads to."""

    quest_id: int
    goal_id: int
    quest: str  # title key
    name: str
    type: GoalType
    zone: str
    done: bool
    object_id: int
    enemy: str = ""  # name key of who to defeat

    @property
    def is_defeat(self) -> bool:
        return self.type in (GoalType.BOUNTY, GoalType.BOUNTY_COLLECT)

    @property
    def is_anywhere(self) -> bool:
        """To talk to a companion, who waits in every tavern cellar."""
        return self.type == GoalType.PERSONA and not self.zone and self.object_id != 0


class QuestReader:
    def __init__(self, memory):
        self.memory = memory
        self._layout = None
        self._interactions = None
        self._interact = None

    def locate(self) -> dict:
        if self._layout is None:
            m = self.memory
            update = resolve_unique(m, HELPER_PATTERN, "quest helper")
            lookup = callee(m, update + GOAL_LOOKUP_CALL)
            self._layout = {
                "quest": m.read_u32(update + 2),
                "goal": m.read_u32(update + 40),
                "quests": m.read_u32(operand(m, update + QUESTS_LOAD, "8D BE")),
                "goals": m.read_u32(operand(m, lookup, "83 EC 08 53 55 56 57 8D B1")),
            }
        return self._layout

    def interactions_global(self) -> int:
        if self._interactions is None:
            site = resolve_unique(self.memory, INTERACTIONS_PATTERN, "interactions")
            self._interactions = self.memory.read_u32(site + 11)
        return self._interactions

    def interact_handler(self) -> int:
        if self._interact is None:
            site = resolve_unique(self.memory, INTERACT_PATTERN, "interact key")
            self._interact = self.memory.read_u32(site + 1)
        return self._interact

    def interact(self, site: int, site_len: int):
        """Do what the interact key does, which needs neither the keyboard nor focus."""
        manager = self.memory.read_ptr(self.interactions_global())
        if not manager:
            raise PirateMemoryError("nothing to interact with")
        self.memory.one_shot_thiscall(site, site_len, self.interact_handler(), manager)

    def _find(self, tree: int, key: int, key_at: int, key_size: int, nil_at: int) -> int:
        """The node of a std::map holding ``key``, or 0."""
        m = self.memory
        head = m.read_ptr(tree + 4)
        node = m.read_ptr(head + NODE_PARENT)
        for _ in range(MAX_DEPTH):
            if not node or node == head or m.read_u8(node + nil_at):
                return 0
            found = int.from_bytes(m.read_bytes(node + key_at, key_size), "little")
            if found == key:
                return node
            node = m.read_ptr(node + NODE_RIGHT if found < key else node)
        raise PirateMemoryError("the quest list changed while it was read")

    def _enemy(self, goal: int) -> str:
        m = self.memory
        block = m.read_ptr(goal + GOAL_MADLIBS)
        for node in list_nodes(m, m.read_ptr(block + MADLIB_LIST)) if block else ():
            madlib = m.read_ptr(node + 8)
            if m.read_std_string(madlib + MADLIB_TOKEN + STRING_TEXT) == ENEMY_TOKEN:
                return m.read_std_string(madlib + MADLIB_VALUE + STRING_TEXT)
        return ""

    def goal(self, helper: int):
        """The active goal, or None without one. ``helper`` is the QuestHelperThread."""
        at, m = self.locate(), self.memory
        quest_id, goal_id = m.read_u64(helper + at["quest"]), m.read_u32(helper + at["goal"])
        if not quest_id:
            return None
        node = self._find(helper + at["quests"], quest_id, 0x10, 8, 0x21)
        quest = m.read_ptr(node + 0x18) if node else 0
        if not quest:
            return None
        node = self._find(quest + at["goals"], goal_id, 0x0C, 2, 0x19)
        goal = m.read_ptr(node + 0x10) if node else 0
        if not goal:
            return None
        return QuestGoal(
            quest_id=quest_id,
            goal_id=goal_id,
            quest=m.read_std_string(quest + QUEST_TITLE + STRING_TEXT),
            name=m.read_std_string(goal + GOAL_NAME + STRING_TEXT),
            type=GoalType(m.read_u32(goal + GOAL_TYPE)),
            zone=m.read_std_string(goal + GOAL_ZONE + STRING_TEXT),
            done=bool(m.read_u32(goal + GOAL_DONE)),
            object_id=m.read_u64(goal + GOAL_OBJECT),
            enemy=self._enemy(goal),
        )

    def interactions(self) -> int:
        """How many things in reach answer to the interact key."""
        manager = self.memory.read_ptr(self.interactions_global())
        return self.memory.read_u32(manager + INTERACTION_COUNT) if manager else 0

    def interaction_owners(self) -> set:
        """The ids of the objects in reach that answer to the interact key."""
        m = self.memory
        manager = m.read_ptr(self.interactions_global())
        return {m.read_u64(m.read_ptr(node + 8) + INTERACTION_OWNER)
                for node in list_nodes(m, m.read_ptr(manager + INTERACTION_LIST))} if manager else set()
