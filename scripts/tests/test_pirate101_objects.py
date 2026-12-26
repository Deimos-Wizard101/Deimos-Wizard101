"""Resolve Pirate101 memory-object members through the type dump (fallback
extract when no live dump exists) and check the offsets the hooks rely on."""
import os
import sys

# Run straight from a checkout, with or without piratepacer installed.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))

from piratepacer import objects  # noqa: E402


def main():
    dump = objects.get_pirate_type_dump()
    print("type dump:", dump.path)
    checks = [
        (objects.CoreObject, "m_location", 0x40), (objects.CoreObject, "m_orientation", 0x4C),
        (objects.CoreObject, "m_fScale", 0x74), (objects.CoreObject, "m_globalID.m_full", 0x28),
        (objects.CoreObject, "m_behaviors", 0xA8), (objects.ClientObject, "m_location", 0x40),
        (objects.Window, "m_sName", 0x28), (objects.Window, "m_Children", 0x44), (objects.Window, "m_Window", 0x64),
        (objects.ClientZone, "m_id", 0x78), (objects.BehaviorTemplate, "m_behaviorName", 0x24),
        (objects.CombatStateBehavior, "m_nCurrentStage", 0x148), (objects.CombatStateBehavior, "m_teams", 0xFC),
        (objects.CombatUnit, "m_nHealth", 0x118), (objects.CombatTeam, "m_nTeamID", 0x38),
        (objects.CombatGrid, "m_columns", 0x28),
    ]
    bad = []
    for cls, member, expected in checks:
        got = cls.member(member)
        flag = "" if got == expected else f"  (expected {expected:#x} in r772167)"
        print(f"  {cls.KI_TYPE}.{member} = {got:#x}{flag}")
        if got != expected and "r772167" in os.path.basename(dump.path):
            bad.append((cls.KI_TYPE, member))
    print("FAILED" if bad else "member resolution OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
