"""A teleport stops the player's ship first, with a key that would also start it again."""
import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer import client as pirate  # noqa: E402

BEHAVIOR, CONTROLLER, HANDLER = 0x1000, 0x2000, 0xBCF0C0


class ShipStopTests(unittest.TestCase):
    def teleport(self, flags=1, on_boat=True, hooks=("root_window",), aboard=False, docks=(), **options):
        events = []
        ints = {BEHAVIOR + pirate.SHIP_FLAGS: flags, 0x500 + pirate.STOP_SHIP_OPERAND: HANDLER}
        client = pirate.PirateClient.__new__(pirate.PirateClient)
        client.hooks = {name: SimpleNamespace(site=0x10, replaced_len=6, remove=lambda m: None,
                                              install=lambda m: None) for name in hooks}
        client.title = "p1"
        client.entities_of = mock.AsyncMock(return_value=docks)
        client._hook_lock = asyncio.Lock()
        client._stop_handler = None
        client.classes = SimpleNamespace(of=lambda address: ("InertialMovementBehavior",))
        client.memory = SimpleNamespace(
            read_u32=ints.__getitem__, read_ptr={BEHAVIOR + pirate.SHIP_CONTROLLER: CONTROLLER}.get,
            one_shot_thiscall=lambda site, length, function, this: events.append((function, this)))
        client._player_object = lambda: SimpleNamespace(on_boat=lambda: on_boat, on_deck=lambda: on_boat or aboard)
        client._require_owner = lambda: SimpleNamespace(behaviors=lambda: [SimpleNamespace(address=BEHAVIOR)])
        client._teleport_sync = lambda xyz, nudge: events.append("moved")
        with mock.patch.object(pirate, "resolve_unique", lambda *args: 0x500):
            asyncio.run(client.teleport(None, **options))
        return events

    def test_stops_a_moving_ship_before_moving_it(self):
        self.assertEqual(self.teleport(), [(HANDLER, CONTROLLER), "moved"])

    def test_leaves_everything_else_alone(self):
        for case in ({"flags": 1 | pirate.SHIP_STOPPED}, {"on_boat": False}, {"hooks": ()}):
            self.assertEqual(self.teleport(**case), ["moved"], case)

    def test_nobody_leaves_the_deck_by_accident(self):
        self.assertEqual(self.teleport(on_boat=False, aboard=True), [])
        self.assertEqual(self.teleport(on_boat=False, aboard=True, on_deck=True), ["moved"])
        self.assertEqual(self.teleport(on_boat=False, aboard=True, docks=["dock"]), ["moved"])


if __name__ == "__main__":
    unittest.main()
