"""What each combat ability and epic talent does, condensed from the game's data files."""
import json
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).with_name("combat_data_r816418.json")

# What a unit's plain attack does, by category; the client builds it from the weapon.
BASIC_ATTACKS = {
    category: {
        "name": f"basic {category}", "title": f"{category.title()} Attack", "category": category, "targets": ["enemy"],
        "hit": "dodge", "crit": True,
        "damage": [{"stat": "DAMAGE", "mult": 1.0, "primary": {"OWN": 0.002}, "tiers": True,
                    "magical": category == "magic", "armor": True}],
    }
    for category in ("melee", "ranged", "magic")
}


@lru_cache(maxsize=1)
def _data() -> dict:
    data = json.loads(DATA_FILE.read_text())
    return {kind: {int(k): v for k, v in entries.items()} for kind, entries in data.items()}


def table(kind: str) -> dict:
    """Everything known about "abilities", "talents", "units" (name, class id) or
    "classes" (class, rank), by template id. "title" is the name shown in the game."""
    return _data()[kind]


def ability(template_id: int):
    return _data()["abilities"].get(template_id)


def talent_triggers(template_id: int, rank: int) -> list:
    """The effects of an epic talent at ``rank``; empty for anything else."""
    ranks = _data()["talents"].get(template_id, {}).get("ranks", [])
    return ranks[min(rank, len(ranks)) - 1] if ranks and rank else []
