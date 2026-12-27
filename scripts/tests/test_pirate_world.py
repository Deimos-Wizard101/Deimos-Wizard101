"""Pirate101 camera, entities, window text and class names, over a fake memory."""
import asyncio
import os
import struct
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "libs", "piratepacer")]

from piratepacer.camera import CameraController, ElasticCameraController, FreeCamera, rotated  # noqa: E402
from piratepacer.client import PirateClient  # noqa: E402
from piratepacer.memory import PirateMemory, PirateMemoryError  # noqa: E402
from piratepacer.objects import ClassNames, ClientObject, Window  # noqa: E402
from piratepacer.windlanes import FieldEmitter, LaneField, PathRange, SkywayObjectBehavior  # noqa: E402

# Camera::SetOrientation of Pirate.exe r816418, run in an emulator.
BASE = (.1, .2, .3, .4, .5, .6, .7, .8, .95)
ANGLES = (0.4, -0.7, 1.9)
TURNED = (0.15382, 0.09238, -0.32834, 0.20914, 0.11402, -0.84455, 0.30805, 0.13934, -1.38499)


class Memory(PirateMemory):
    def __init__(self):
        self.data = bytearray(0x10000)
        self.top = 0x100

    def read_bytes(self, address, size):
        if not 0x100 <= address <= len(self.data) - size:
            raise PirateMemoryError(f"unreadable {address:#x}")
        return bytes(self.data[address:address + size])

    def write_bytes(self, address, data):
        self.read_bytes(address, len(data))
        self.data[address:address + len(data)] = data

    def new(self, size=0x240):
        address, self.top = self.top, self.top + size
        return address

    def u32(self, address, *values):
        self.write_bytes(address, struct.pack(f"<{len(values)}I", *values))
        return address

    def string(self, address, text, width=1):
        data = text.encode("latin1" if width == 1 else "utf-16-le")
        inline = 16 // width
        if len(text) < inline:
            self.write_bytes(address, data)
            self.u32(address + 16, len(text), inline - 1)
        else:
            buffer = self.new(len(data) + 4)
            self.write_bytes(buffer, data)
            self.u32(address, buffer)
            self.u32(address + 16, len(text), len(text))

    def of_class(self, *names):
        """An object whose vtable leads to reflection data for ``names`` (class, bases...)."""
        properties = 0
        for name in reversed(names):
            kind = self.new(0x80)
            self.string(kind + ClassNames.TYPE_NAME, f"class {name}")
            base, properties = properties, self.new(0x40)
            self.u32(properties + ClassNames.LIST_BASE, base, kind)
        getter = self.new(0xC0)
        self.write_bytes(getter + 0x50, b"\xb9" + struct.pack("<I", properties) + b"\xe8")
        thunk = self.new(0x10)
        self.write_bytes(thunk, b"\x6a\x00\xe8" + struct.pack("<i", getter - thunk - 7))
        vtable = self.new(0x40)
        self.u32(vtable + ClassNames.GETTER_SLOT, thunk)
        return self.u32(self.new(), vtable)

    def entity(self, name, gid, xyz, scale=1.0):
        template = self.new(0x80)
        self.string(template + 0x38 + 4, name)
        address = self.of_class("ClientObject", "CoreObject")
        self.write_bytes(address + 0x28, struct.pack("<Q", gid))
        self.u32(address + 0x38, template)
        self.write_vec3(address + 0x40, xyz)
        self.write_f32(address + 0x74, scale)
        return address


def run(coro):
    return asyncio.run(coro)


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.memory = m = Memory()
        self.controller = m.of_class("ElasticCamController", "CameraController")
        self.camera, self.ni = m.new(), m.new()
        m.u32(self.controller + 0x58, self.camera)
        m.u32(self.camera + 0xA8, self.ni)
        m.write_bytes(self.camera + 0x84, struct.pack("<9f", *BASE))

    def test_turning_matches_the_client(self):
        for got, want in zip(rotated(BASE, ANGLES), TURNED):
            self.assertAlmostEqual(got, want, 4)
        m, camera = self.memory, CameraController(self.memory, self.controller)
        m.write_bytes(self.controller + 0x54, b"\1")
        camera.update_orientation(ANGLES)
        for got, want in zip(camera.orientation(), ANGLES):
            self.assertAlmostEqual(got, want, 5)
        self.assertEqual(m.read_u8(self.controller + 0x54), 0)
        self.assertEqual(m.read_bytes(self.camera + 0x40, 36), m.read_bytes(self.ni + 0x30, 36))
        self.assertAlmostEqual(m.read_f32(self.ni + 0x30), TURNED[0], 4)
        camera.write_yaw(0.5)
        self.assertAlmostEqual(camera.pitch(), ANGLES[0], 5)
        self.assertAlmostEqual(camera.yaw(), 0.5, 5)

    def test_a_destroyed_controller_is_not_written(self):
        camera = ElasticCameraController(self.memory, self.controller)
        self.memory.u32(self.controller, 0x1234)
        for write in (lambda: camera.write_distance(1.0), lambda: camera.update_orientation(ANGLES),
                      lambda: camera.write_target(4), lambda: camera.write_check_collisions(True)):
            self.assertRaises(PirateMemoryError, write)

    def test_finds_the_following_camera_behind_another(self):
        free = FreeCamera(self.memory)
        other = self.memory.of_class("FreeCamController", "CameraController")
        free.controllers = lambda: [other, self.controller]
        self.assertEqual(free.selected().address, other)
        self.assertEqual(free.elastic().address, self.controller)
        free.controllers = lambda: [other]
        self.assertRaises(PirateMemoryError, free.elastic)

    def test_projects_a_point_in_front_to_the_middle(self):
        from src.world_to_screen import pirate_camera_state, project_point

        m = self.memory
        # Columns: forward, up, right. Looking along +x with z up.
        m.write_bytes(self.ni + 0x30, struct.pack("<9f", 1, 0, 0, 0, 0, -1, 0, 1, 0))
        m.write_vec3(self.ni + 0x54, (10, 0, 5))
        m.write_bytes(self.ni + 0xEC, struct.pack("<4f", -0.8, 0.8, 0.5, -0.5))
        m.write_bytes(self.ni + 0x110, struct.pack("<4f", 0, 1, 1, 0))
        view = {**CameraController(m, self.controller).view(), "size": (1600, 1000)}
        state = pirate_camera_state(view)
        self.assertEqual(project_point(state, 110, 0, 5), (800, 500))
        x, y = project_point(state, 110, -40, 30)  # to the right and up
        self.assertTrue(x > 800 and y < 500, (x, y))
        self.assertIsNone(project_point(state, -50, 0, 5))


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.memory = m = Memory()
        self.root = m.of_class("ClientObject", "CoreObject")
        self.player = m.entity("PlayerTemplate", 1, (0, 0, 0))
        self.near = m.entity("SI_Guard_Fort", 2, (10, 0, 0), 2.0)
        self.far = m.entity("SI_Guard_Dock", 3, (90, 0, 0))
        m.u32(self.player + ClientObject.PARENT_PTR, self.root)
        children = m.new(0x40)
        for i, child in enumerate((self.far, self.player, 0xFFFFFF00, self.near)):
            m.u32(children + 8 * i, child)
        m.u32(self.root + ClientObject.CHILDREN, children, children + 32)
        self.client = pc = object.__new__(PirateClient)
        pc.memory, pc.classes = m, ClassNames(m)
        pc._player_object = lambda: ClientObject(m, self.player)
        pc._live_movement_behavior = lambda: 0x2000

    def test_lists_and_finds_entities(self):
        entities = {e.gid: e for e in run(self.client.entities())}
        self.assertEqual({g: e.name for g, e in entities.items()},
                         {1: "Player Object", 2: "SI_Guard_Fort", 3: "SI_Guard_Dock"})
        self.assertEqual(entities[2].scale, 2.0)
        self.assertEqual(run(self.client.find_entity("guard")).gid, 2)
        self.assertEqual(run(self.client.find_entity(gid=3)).gid, 3)
        self.assertIsNone(run(self.client.find_entity("nobody")))
        self.memory.write_vec3(self.near + 0x40, (11, 0, 0))
        self.assertEqual(run(entities[2].location()).x, 11)
        self.memory.write_bytes(self.near + 0x28, bytes(8))
        with self.assertRaises(PirateMemoryError):
            run(entities[2].location())

    def test_reads_windlanes_but_not_stormgates(self):
        m = self.memory
        for owner, kinds in ((self.near, ("PathRange", "LaneField")), (self.far, ("CollisionRange", "VelocityField"))):
            behavior, emitter = m.of_class("SkywayObjectBehavior"), m.new()
            path, field = (m.of_class(kind) for kind in kinds)
            pairs, nodes = m.u32(m.new(), behavior, 0), [m.new() for _ in range(3)]
            m.u32(owner + ClientObject.member("m_behaviors") + 4, pairs, pairs + 8)
            m.u32(behavior + SkywayObjectBehavior.member("m_spFieldEmitter"), emitter)
            m.u32(emitter + FieldEmitter.member("m_range"), path)
            m.u32(emitter + FieldEmitter.member("m_field"), field)
            m.write_bytes(field + LaneField.member("m_fDistance"), struct.pack("<d", 6500))
            m.u32(path + PathRange.member("m_controlPoints") + 4, nodes[0], 2)
            for i, node in enumerate(nodes):
                m.u32(node, nodes[(i + 1) % 3])
                m.write_vec3(node + 8, (i * 100, 5, 0))
        lane, = run(self.client.windlanes())
        self.assertEqual(([p.x for p in lane.points], lane.reach), ([100, 200], 6500))

    def test_scale_and_facing_tell_the_client_they_changed(self):
        flags = self.player + ClientObject.CHANGED
        self.memory.u32(flags, 1)
        run(self.client.write_scale(3.0))
        self.assertEqual(self.memory.read_u32(flags), 0x11)
        run(self.client.write_yaw(1.5))
        self.assertEqual(self.memory.read_u32(flags), 0x1F)
        self.assertEqual(run(self.client.orientation()).yaw, 1.5)
        self.assertEqual(run(self.client.scale()), 3.0)

    def test_only_text_windows_are_asked_for_text(self):
        m, classes = self.memory, ClassNames(self.memory)
        for names, text in ((("ControlSpecial", "ControlText", "Window"), "You received: Yum"),
                            (("ControlEdit", "Window"), "short")):
            window = m.of_class(*names)
            m.string(window + Window.TEXT + 4, text, width=2)
            self.assertEqual(Window(m, window).text(classes), text)
        plain = m.of_class("ControlButton", "Window")
        m.string(plain + Window.TEXT + 4, "junk", width=2)
        self.assertEqual(Window(m, plain).text(classes), "")

    def test_reflection_data_that_is_not_built_yet_is_asked_for_again(self):
        m, classes = self.memory, ClassNames(self.memory)
        window = m.of_class("ControlText", "Window")
        getter = next(a for a in range(0x100, m.top) if m.data[a:a + 1] == b"\xb9" and m.data[a + 5:a + 6] == b"\xe8"
                      and struct.unpack_from("<I", m.data, a + 1)[0] > window - 0x500)
        properties = struct.unpack_from("<I", m.data, getter + 1)[0]
        kind = m.read_u32(properties + ClassNames.LIST_TYPE)
        m.u32(properties + ClassNames.LIST_TYPE, 0)
        self.assertEqual(classes.of(window), ())
        m.u32(properties + ClassNames.LIST_TYPE, kind)
        self.assertEqual(classes.of(window), ("ControlText", "Window"))


class LootTests(unittest.TestCase):
    def test_reads_loot_out_of_the_chat(self):
        from src.drop_logger import find_new_stuff, pirate_drops

        chat = ("<font COLOR='#00FF00'>You received: Yum Hat</font><br>Morgan: hello\n"
                "<color;00FF00>You received: Gold Ring</color>")
        drops = pirate_drops(chat)
        self.assertEqual(drops, ["Yum Hat", "Gold Ring"])
        more = pirate_drops(chat + "\nYou received: Cutlass")
        self.assertEqual(find_new_stuff("\n".join(drops), "\n".join(more)).strip(), "Cutlass")


if __name__ == "__main__":
    unittest.main()
