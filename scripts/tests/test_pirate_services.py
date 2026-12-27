"""Picking "Enter Now" from the menu a dungeon's sigil opens."""
import os
import struct
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer.services import (ENTER_NOW, LOSES_PROGRESS, OPTION_ENABLED, WARNED_ABOUT,  # noqa: E402
                                  WARNING_TEXT, ServiceMenu)

MENU, LIST, FIND_TEAM, ENTER, WARNED = 0x1000, 0x2000, 0x3000, 0x4000, 0x5000
OPTIONS, CHOSEN = 0x44, 0x58


class ServiceMenuTests(unittest.TestCase):
    def find(self, options=(FIND_TEAM, ENTER), chosen=0, enabled=1, menu=MENU, behind=ENTER, warning="GUI_DungeonSigil90Minutes"):
        words = {LIST + 8 * i: option for i, option in enumerate(options)}
        words[WARNED + WARNED_ABOUT] = behind
        flags = {MENU + CHOSEN: chosen, ENTER + OPTION_ENABLED: enabled, FIND_TEAM + OPTION_ENABLED: 1,
                 WARNED + OPTION_ENABLED: 1}
        listed = struct.pack("<II", LIST, LIST + 8 * len(options)) if options else bytes(8)
        memory = SimpleNamespace(read_bytes=lambda address, size: listed,
                                 read_std_string={WARNED + WARNING_TEXT: warning}.__getitem__,
                                 read_ptr=words.__getitem__, read_u8=flags.__getitem__)
        names = {FIND_TEAM: ("DungeonQueueOption",), ENTER: (ENTER_NOW,),
                 WARNED: ("ClientConfirmOption", "ConfirmOption")}
        service = ServiceMenu(memory, SimpleNamespace(find=lambda name: (0, menu)),
                              SimpleNamespace(of=names.__getitem__))
        service._layout = {"click": 0, "options": OPTIONS, "chosen": CHOSEN}
        return service.find(ENTER_NOW)

    def test_finds_enter_now_wherever_it_is(self):
        self.assertEqual(self.find(), (MENU, LIST, 1, ENTER, False))
        self.assertEqual(self.find((ENTER, FIND_TEAM)), (MENU, LIST, 0, ENTER, False))

    def test_goes_past_a_warning_only_for_the_wanted_option(self):
        self.assertEqual(self.find((WARNED, FIND_TEAM)), (MENU, LIST, 0, WARNED, True))
        self.assertIsNone(self.find((WARNED, FIND_TEAM), behind=FIND_TEAM))
        self.assertIsNone(self.find((WARNED, FIND_TEAM), behind=0))

    def test_never_gives_up_another_dungeon(self):
        self.assertIsNone(self.find((WARNED, FIND_TEAM), warning=LOSES_PROGRESS))

    def test_never_falls_back_to_another_option(self):
        self.assertIsNone(self.find((FIND_TEAM,)))
        self.assertIsNone(self.find(enabled=0))

    def test_no_menu_to_pick_from(self):
        self.assertIsNone(self.find(menu=0))
        self.assertIsNone(self.find(options=()))
        self.assertIsNone(self.find(chosen=1))


if __name__ == "__main__":
    unittest.main()
