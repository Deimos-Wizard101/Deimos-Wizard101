"""Telling the message boxes that may be answered from all the others."""
import os
import struct
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer.message_box import CHOICE_DELEGATE, CHOICE_SIZE, CHOICES, DELEGATE_FUNCTION, MessageBox  # noqa: E402
from piratepacer.notices import CLOSING  # noqa: E402

MOVIE, BOX, BEGIN, DELEGATE, CONFIRM = 0x1000, 0x2000, 0x3000, 0x4000, 0x5000


class MessageBoxTests(unittest.TestCase):
    def find(self, *functions, closing=0, is_open=True):
        """(warning, exit) for a box whose choices call these functions, None for nothing."""
        words = {BOX + CHOICES: BEGIN, BOX + CHOICES + 4: BEGIN + CHOICE_SIZE * len(functions)}
        for i, function in enumerate(functions):
            words[BEGIN + i * CHOICE_SIZE + CHOICE_DELEGATE] = DELEGATE + i * 0x100 if function else 0
            words[DELEGATE + i * 0x100 + DELEGATE_FUNCTION] = function
        memory = SimpleNamespace(
            read_u8={MOVIE + CLOSING: closing}.__getitem__, read_u32=words.__getitem__,
            read_bytes=lambda a, n: b"".join(struct.pack("<I", words[a + i]) for i in range(0, n, 4)))
        movies = SimpleNamespace(find=lambda name: (MOVIE if is_open else 0, 0), interfaces=lambda movie: [BOX + 1, BOX])
        box = MessageBox(memory, movies, SimpleNamespace(
            of=lambda i: ("MessageBoxInterface",) if i == BOX else ("PopupInterface",)))
        box._layout = {"confirm": CONFIRM}
        return box.find_warning(), box.find_exit()

    def test_a_lone_button_that_does_nothing_is_a_warning(self):
        self.assertEqual(self.find(None), ((BOX, BEGIN), None))

    def test_recognises_leaving_a_dungeon(self):
        self.assertEqual(self.find(CONFIRM, 0x6000), (None, (BOX, BEGIN)))

    def test_leaves_everything_else_alone(self):
        for functions in ((0x6000,), (0x6000, 0x7000), (0x6000, CONFIRM), (None, None), ()):
            self.assertEqual(self.find(*functions), (None, None), functions)

    def test_ignores_a_box_that_is_closed_or_closing(self):
        self.assertEqual(self.find(None, closing=1), (None, None))
        self.assertEqual(self.find(None, is_open=False), (None, None))


if __name__ == "__main__":
    unittest.main()
