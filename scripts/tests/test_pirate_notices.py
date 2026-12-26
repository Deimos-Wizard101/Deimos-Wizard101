"""Dismissing the pages about something the player just got."""
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer.notices import CLOSING, Notices  # noqa: E402


class NoticeTests(unittest.TestCase):
    def current(self, *names, closing=0):
        movies = SimpleNamespace(find=lambda name: (0x1000, 0) if name in names else (0, 0))
        return Notices(SimpleNamespace(read_u8={0x1000 + CLOSING: closing}.__getitem__), movies).current()

    def test_finds_an_open_page(self):
        self.assertEqual(self.current("Dashboard", "RecruitUnit"), "RecruitUnit")

    def test_ignores_other_pages_and_one_that_is_closing(self):
        self.assertIsNone(self.current("Services", "TrainPlayer", "Dialog"))
        self.assertIsNone(self.current("RecruitUnit", closing=1))

    def test_refuses_to_close_anything_else(self):
        with self.assertRaises(ValueError):
            Notices(None, None).close("TrainPlayer", 0, 0)


if __name__ == "__main__":
    unittest.main()
