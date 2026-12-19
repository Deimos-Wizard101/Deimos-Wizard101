import struct
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from wizwalker.memory.memory_objects.window import DynamicWindow


class Memory:
    def __init__(self):
        self.data = bytearray(65536)
        self.reads = []

    def read_bytes(self, address, size):
        self.reads.append((address, size))
        return bytes(self.data[address:address + size])

    def pack(self, address, fmt, *values):
        struct.pack_into(fmt, self.data, address, *values)


class UIReadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.memory = Memory()
        self.handler = SimpleNamespace(
            process=self.memory, _type_name_cache={},
            client=SimpleNamespace(render_context=SimpleNamespace(
                ui_scale=AsyncMock(return_value=1.0))))
        self.window = DynamicWindow(self.handler, 1024)

    def define_type(self, vtable, name):
        function, text = vtable + 128, vtable + 512
        self.memory.pack(vtable, '<q', function)
        self.memory.pack(function + 66, '<i', text - function - 70)
        encoded = name.encode() + b'\0'
        self.memory.data[text:text + len(encoded)] = encoded

    async def test_type_cache_shared_but_object_identity_is_fresh(self):
        self.define_type(4096, 'SpellCheckBox')
        self.define_type(8192, 'Window')
        self.memory.pack(1024, '<q', 4096)
        self.assertEqual(await self.window.read_type_name(), 'SpellCheckBox')
        self.assertEqual(len(self.memory.reads), 5)
        self.memory.reads.clear()
        replacement_wrapper = DynamicWindow(self.handler, 1024)
        self.assertEqual(await replacement_wrapper.read_type_name(), 'SpellCheckBox')
        self.assertEqual(self.memory.reads, [(1024, 8)])
        self.memory.pack(1024, '<q', 8192)
        self.assertEqual(await replacement_wrapper.read_type_name(), 'Window')
        other_handler = SimpleNamespace(process=self.memory, _type_name_cache={})
        self.define_type(8192, 'AnotherClientClass')
        self.assertEqual(await DynamicWindow(other_handler, 1024).read_type_name(),
                         'AnotherClientClass')

    async def test_inline_and_heap_strings_remain_fresh(self):
        self.memory.data[2048:2052] = b'Hand'
        self.memory.pack(2064, '<i', 4)
        self.assertEqual(await self.window.read_string(2048), 'Hand')
        self.assertEqual(len(self.memory.reads), 1)
        self.memory.pack(2048, '<q', 4096)
        self.memory.pack(2064, '<i', 20)
        self.memory.data[4096:4116] = b'x' * 20
        self.memory.reads.clear()
        self.assertEqual(await self.window.read_string(2048), 'x' * 20)
        self.assertEqual(len(self.memory.reads), 2)

    async def test_text_content_not_cached(self):
        self.window.dynamic_member_offset = AsyncMock(return_value=256)
        self.memory.pack(1280, '<q', 4096)
        self.memory.pack(1296, '<i', 3)
        for text in ('one', 'two'):
            self.memory.data[4096:4102] = text.encode('utf-16-le')
            self.assertEqual(await self.window.maybe_text(), text)
        self.assertEqual(len(self.memory.reads), 4)

    async def test_parent_positions_and_reparenting_remain_fresh(self):
        self.memory.pack(1024 + 160, '<4i', 10, 20, 110, 120)
        self.memory.pack(1024 + 136, '<q', 2048)
        self.memory.pack(2048 + 160, '<4i', 30, 40, 300, 400)
        first = await self.window.scale_to_client()
        self.assertEqual(len(self.memory.reads), 3)
        self.memory.pack(2048 + 160, '<4i', 60, 70, 300, 400)
        moved = await self.window.scale_to_client()
        self.assertNotEqual(tuple(first), tuple(moved))
        self.memory.pack(1024 + 136, '<q', 3072)
        self.memory.pack(3072 + 160, '<4i', 90, 100, 300, 400)
        reparented = await self.window.scale_to_client()
        self.assertNotEqual(tuple(moved), tuple(reparented))

    async def test_children_vector_is_read_again_after_removal(self):
        self.memory.pack(1024 + 112, '<qq', 4096, 4128)
        self.memory.pack(4096, '<qqqq', 2048, 0, 3072, 0)
        self.assertEqual(await self.window.read_shared_vector(112), [2048, 3072])
        self.assertEqual(len(self.memory.reads), 2)
        self.memory.pack(1024 + 120, '<q', 4112)
        self.assertEqual(await self.window.read_shared_vector(112), [2048])
