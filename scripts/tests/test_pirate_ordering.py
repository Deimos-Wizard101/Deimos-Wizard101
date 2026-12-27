"""Reordering companions and powers: what is asked for, and the calls the game would see."""
import os
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer import ordering  # noqa: E402
from piratepacer.ordering import Companion, Ordering, Power, rearranged  # noqa: E402

NAMES = ("new", "companion_list", "companion", "share", "add_companion", "release", "send_companions",
         "power_list", "add_power", "send_powers")
FUNCTIONS = {name: 0x400000 + i * 0x100 for i, name in enumerate(NAMES)}
POPS = {"new": 0, "companion": 2, "share": 1, "add_companion": 1, "send_companions": 1, "add_power": 2, "send_powers": 1}
BEHAVIOR, SCRATCH = 0x5000, 0x9000


class Machine:
    """Runs the few instructions the generated code is made of."""

    def __init__(self, memory):
        self.memory, self.calls, self.stack = memory, [], []
        self.eax = self.ecx = self.ebx = self.esi = 0
        self.made = 0

    def u32(self, code, at):
        return struct.unpack_from("<I", code, at)[0]

    def run(self, code):
        at = 0
        while at < len(code):
            if code[at] == 0x68:
                self.stack.append(self.u32(code, at + 1)); at += 5
            elif code[at] == 0xB9:
                self.ecx = self.u32(code, at + 1); at += 5
            elif code[at] == 0xB8:
                self.eax = self.u32(code, at + 1); at += 5
            elif code[at] == 0x50:
                self.stack.append(self.eax); at += 1
            elif code[at:at + 2] == b"\x8b\xc8":
                self.ecx = self.eax; at += 2
            elif code[at:at + 2] == b"\x8b\x0d":
                self.ecx = self.memory[self.u32(code, at + 2)]; at += 6
            elif code[at:at + 3] == b"\x83\xc4\x08":
                del self.stack[-2:]; at += 3
            elif code[at] == 0xE8:  # past data in the code, whose address is an offset here
                self.stack.append(at + 5); at += 5 + self.u32(code, at + 1)
            elif code[at] == 0x5E:
                self.esi = self.stack.pop(); at += 1
            elif code[at:at + 2] == b"\x33\xdb":
                self.ebx = 0; at += 2
            elif code[at:at + 2] == b"\x8b\x06":
                self.eax = self.u32(code, self.esi); at += 2
            elif code[at:at + 3] == b"\x66\x89\x18":
                self.memory[self.eax] = self.ebx; at += 3
            elif code[at:at + 2] == b"\xff\x76":
                self.stack.append(self.u32(code, self.esi + code[at + 2])); at += 3
            elif code[at:at + 2] == b"\x83\xc6":
                self.esi += code[at + 2]; at += 3
            elif code[at] == 0x43:
                self.ebx += 1; at += 1
            elif code[at:at + 2] == b"\x81\xfb":
                assert code[at + 6:at + 8] == b"\x0f\x8c"
                again = self.ebx < self.u32(code, at + 2)
                at += 12 + (struct.unpack_from("<i", code, at + 8)[0] if again else 0)
            elif code[at:at + 2] == b"\x81\x3d":
                same = self.memory[self.u32(code, at + 2)] == self.u32(code, at + 6)
                assert code[at + 10:at + 12] == b"\x0f\x85"
                at += 16 + (0 if same else self.u32(code, at + 12))
            elif code[at:at + 2] == b"\xff\xd0":
                self.call(next(n for n, a in FUNCTIONS.items() if a == self.eax)); at += 2
            else:
                raise AssertionError(f"unexpected code: {code[at:at + 4].hex()}")

    def call(self, name):
        count = POPS.get(name, 0)
        args = [self.stack.pop() for _ in range(count)]
        if name == "new":
            args = self.stack[-1:-3:-1]
            self.made += 0x100
            self.eax = self.made
        elif name in ("companion", "companion_list", "power_list"):
            self.eax = self.ecx
        elif name == "share":
            self.memory[self.ecx] = args[0]
        self.calls.append((name, self.ecx, *args))


class OrderingTests(unittest.TestCase):
    def run_code(self, changed=False):
        memory = {BEHAVIOR: 0x2083030, BEHAVIOR + 0x3C: 3}
        machine = Machine(memory)

        def one_shot(site, length, code):
            if changed:
                memory[BEHAVIOR + 0x3C] = 2
            self.size = len(code)
            machine.run(code)
        fake = SimpleNamespace(read_u32=memory.__getitem__, allocate=lambda size: SCRATCH, free=lambda a: None,
                               write_bytes=lambda a, d: None, one_shot=one_shot)
        order = Ordering(fake, None)
        order._functions = FUNCTIONS
        behavior = SimpleNamespace(address=BEHAVIOR, _addr=lambda member: BEHAVIOR + 0x34)
        return order, behavior, machine

    def set_companions(self, wanted, count=3, **kwargs):
        order, army, machine = self.run_code(**kwargs)
        self.units = [Companion(0x1_0000_0000 * (i + 1) + i, i, f"unit {i}", i) for i in range(count)]
        slots = {unit: 0x7000 + 0x10 * unit.slot for unit in self.units}
        with mock.patch.object(order, "_companions", lambda player: (army, slots)):
            order.set_companions(None, [self.units[i] for i in wanted], 0, 0)
        self.assertEqual(machine.stack, [])
        return machine

    def test_companions(self):
        machine = self.set_companions([2])
        made = [(low, high) for name, _, low, high in
                (c for c in machine.calls if c[0] == "companion")]
        self.assertEqual(made, [(2, 3), (0, 1), (1, 2)])
        self.assertEqual([machine.memory[0x7000 + 0x10 * i] for i in range(3)], [1, 2, 0])
        self.assertEqual(machine.calls[-2:], [("send_companions", BEHAVIOR, SCRATCH), ("release", SCRATCH)])
        names = [c[0] for c in machine.calls]
        self.assertEqual(names.count("share"), names.count("release"))
        added = {c[1:] for c in machine.calls if c[0] == "add_companion"}
        self.assertEqual(added, {(0x100, SCRATCH + 8)})

    def test_a_large_crew_fits_into_the_client(self):
        self.set_companions([30], count=60)
        self.assertLess(self.size, 1024)

    def test_nothing_to_change_sends_nothing(self):
        self.assertEqual(self.set_companions([0, 1]).calls, [])

    def test_a_list_that_changed_meanwhile_is_left_alone(self):
        self.assertEqual(self.set_companions([2], changed=True).calls, [])

    def test_powers(self):
        order, behavior, machine = self.run_code()
        powers = [Power(10 + i, f"power {i}", i) for i in range(4)]
        with mock.patch.object(order, "_powers", lambda player: (behavior, powers)):
            order.set_powers(None, [powers[1]], 0, 0)
        self.assertEqual(machine.stack, [])
        self.assertEqual([c for c in machine.calls if c[0] == "add_power"],
                         [("add_power", 0x100, 1, 0), ("add_power", 0x100, 0, 1)])
        self.assertEqual(machine.calls[-2:], [("send_powers", BEHAVIOR, SCRATCH), ("release", SCRATCH)])

    def test_order(self):
        self.assertEqual(rearranged([1, 2, 3, 4], [4, 2]), [4, 2, 1, 3])
        for wrong in ([5], [1, 1]):
            with self.assertRaises(ValueError):
                rearranged([1, 2, 3], wrong)


if __name__ == "__main__":
    unittest.main()
