import struct
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from wizwalker.errors import HookNotActive, PatternFailed
from wizwalker.memory.hooks import CameraWheelHook
from wizwalker.memory.memory_objects.camera_controller import ElasticCameraController

CAMERA = 0x5000


class Camera(ElasticCameraController):
    def __init__(self, handler):
        self.hook_handler = handler
        self.values = {300: 300.0, 304: 300.0, 328: 450.0, 332: 150.0, 476: 450.0}

    async def read_base_address(self):
        return CAMERA

    async def read_value_from_offset(self, offset, primitive):
        return self.values[offset]

    async def write_value_to_offset(self, offset, value, primitive):
        self.values[offset] = value


class CameraDistanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.handler = SimpleNamespace(
            read_camera_wheel_limits=AsyncMock(side_effect=HookNotActive('Camera wheel')),
            activate_camera_wheel_hook=AsyncMock(),
            write_camera_wheel_limits=AsyncMock(),
        )
        self.camera = Camera(self.handler)

    async def test_distance_past_the_maximum_widens_it(self):
        await self.camera.set_distances(distance=1200.0, limit_wheel=True)
        self.assertEqual(self.camera.values, {300: 1200.0, 304: 1200.0, 328: 1200.0, 332: 150.0, 476: 1200.0})
        self.handler.write_camera_wheel_limits.assert_awaited_once_with(CAMERA, 150.0, 1200.0)

    async def test_bounds_pull_the_distance_in(self):
        await self.camera.set_distances(maximum=200.0)
        self.assertEqual(self.camera.values[304], 200.0)
        self.handler.activate_camera_wheel_hook.assert_not_awaited()

    async def test_invalid_values_change_nothing(self):
        before = dict(self.camera.values)
        for bad in ({'distance': 0.0}, {'maximum': float('inf')}, {'minimum': 500.0},
                    {'distance': 500.0, 'maximum': 400.0}):
            with self.assertRaises(ValueError):
                await self.camera.set_distances(**bad, limit_wheel=True)
        self.assertEqual(self.camera.values, before)
        self.handler.activate_camera_wheel_hook.assert_not_awaited()

    async def test_hook_that_does_not_fit_changes_nothing(self):
        before = dict(self.camera.values)
        self.handler.activate_camera_wheel_hook.side_effect = PatternFailed('')
        with self.assertRaises(PatternFailed):
            await self.camera.set_distances(maximum=900.0, limit_wheel=True)
        self.assertEqual(self.camera.values, before)

    async def test_wheel_limits_only_count_for_their_camera(self):
        self.handler.read_camera_wheel_limits = AsyncMock(return_value=(CAMERA, 10.0, 900.0))
        self.assertEqual(await self.camera.distance_bounds(), (10.0, 900.0))
        self.handler.read_camera_wheel_limits = AsyncMock(return_value=(CAMERA + 8, 10.0, 900.0))
        self.assertEqual(await self.camera.distance_bounds(), (150.0, 450.0))


class CameraWheelBytecodeTests(unittest.IsolatedAsyncioTestCase):
    async def test_jumps_land_on_the_code_they_replace(self):
        for build, update in ((1, 0x31), (2, 0x41)):
            with self.subTest(build=build):
                await self.check_jumps(build, update)

    async def check_jumps(self, build, update):
        site, cave, limits = 0x140001000, 0x140900000, 0x7000
        hook = CameraWheelHook(SimpleNamespace(process=SimpleNamespace(allocate=lambda size: limits),
                                               _game_compiled_type=build))
        hook.jump_address, hook.hook_address = site, cave
        code = await hook.get_hook_bytecode()
        self.assertLessEqual(len(code), 100)

        def target(opcode):
            end = code.index(opcode) + len(opcode) + 4
            return cave + end + struct.unpack_from('<i', code, end - 4)[0]

        self.assertEqual(target(b'\x0F\x85'), site + update + 0x54)
        self.assertEqual(target(b'\x48\x89\xC8\xE9'), site + update)
        self.assertEqual(target(b'\x80\xBE\xE8\x01\x00\x00\x00\xE9'), site + 7)
        short = code.index(b'\x48\x3B\x30\x75') + 5
        self.assertEqual(code[short + code[short - 1]:][:2], b'\x58\x80')
        self.assertEqual(len(await hook.get_jump_bytecode()), 7)


if __name__ == '__main__':
    unittest.main()
