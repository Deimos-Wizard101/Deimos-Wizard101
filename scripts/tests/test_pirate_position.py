"""What a teleport moves: the player on land, their ship at sea, and never the zone."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer.client import PirateClient  # noqa: E402
from piratepacer.objects import ClientObject, CoreObject  # noqa: E402

PLAYER, PARENT = 0x1000, 0x2000


class PositionTests(unittest.TestCase):
    def owner(self, parent_template, holds):
        words = {PLAYER + CoreObject.PARENT_PTR: PARENT,
                 PLAYER + CoreObject.MOVEMENT_HOLDS: holds,
                 PARENT + CoreObject.member("m_templateID"): parent_template}
        memory = mock.Mock(read_ptr=words.__getitem__, read_u32=words.__getitem__, read_i32=words.__getitem__)
        client = PirateClient.__new__(PirateClient)
        client._player_object = lambda: ClientObject(memory, PLAYER)
        return client._position_owner().address

    def test_land(self):
        for holds in (0, 1, 2):
            self.assertEqual(self.owner(0, holds), PLAYER)

    def test_sea(self):
        for holds in (1, 2):
            self.assertEqual(self.owner(500542, holds), PARENT)

    def test_walking_the_deck(self):
        self.assertEqual(self.owner(500542, 0), PLAYER)


if __name__ == "__main__":
    unittest.main()
