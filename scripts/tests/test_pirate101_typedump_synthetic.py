"""Exercise piratepacer/type_dumper.py against a synthetic 32-bit registry image.

No client is needed: a fake process memory holding an MSVC std::map of three
classes (Window : PropertyClass, CoreObject) with Window's two calibration
properties is built with an arbitrary x86 layout, and the dumper must recover
every offset from structure alone and emit the expected V2 JSON.
"""
import os
import struct
import sys

# Run straight from a checkout, with or without piratepacer installed.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))

from piratepacer import type_dumper as typedump  # noqa: E402

BASE = 0x10000000


class Image:
    def __init__(self):
        self.buf = bytearray(0x20000)
        self.cursor = 0x100

    def alloc(self, size, align=16):
        self.cursor = (self.cursor + align - 1) & ~(align - 1)
        a = self.cursor
        self.cursor += size
        return BASE + a

    def w32(self, addr, v):
        struct.pack_into("<I", self.buf, addr - BASE, v & 0xFFFFFFFF)

    def w8(self, addr, v):
        self.buf[addr - BASE] = v & 0xFF

    def wbytes(self, addr, b):
        self.buf[addr - BASE: addr - BASE + len(b)] = b

    def string(self, addr, s):
        b = s.encode()
        if len(b) < 16:
            self.wbytes(addr, b + b"\0")
            self.w32(addr + 16, len(b))
            self.w32(addr + 20, 15)
        else:
            heap = self.alloc(len(b) + 1)
            self.wbytes(heap, b + b"\0")
            self.w32(addr, heap)
            self.w32(addr + 16, len(b))
            self.w32(addr + 20, len(b) | 0xF)

    def cstring(self, s):
        a = self.alloc(len(s) + 1)
        self.wbytes(a, s.encode() + b"\0")
        return a


class FakeMemory:
    def __init__(self, img):
        self.img = img
        self.pid = 1

    def read_bytes(self, addr, n):
        off = addr - BASE
        if off < 0 or off + n > len(self.img.buf):
            raise typedump.PirateMemoryError(f"unmapped {addr:#x}")
        return bytes(self.img.buf[off:off + n])


# Arbitrary x86 layouts (the dumper must not assume these).
T_NAME, T_HASH, T_SIZE, T_NAME2, T_ISPTR, T_PL = 0x24, 0x3C, 0x40, 0x44, 0x5C, 0x60
PL_SING, PL_OFF, PL_BASE, PL_TYPE, PL_PROPS = 0x9, 0xC, 0x10, 0x14, 0x34
P_LIST, P_CONT, P_INDEX, P_NAME, P_NHASH, P_FHASH, P_OFF, P_TYPE, P_FLAGS, P_ENUM = (
    0x18, 0x1C, 0x24, 0x2C, 0x30, 0x34, 0x38, 0x3C, 0x48, 0x58)


def build():
    img = Image()
    # Container vtable: slot1 -> name getter, slot4 -> is_dynamic getter.
    name_static = img.cstring("Static")
    fn_name = img.alloc(8)
    img.wbytes(fn_name, b"\xb8" + struct.pack("<I", name_static) + b"\xc3")
    fn_dyn = img.alloc(8)
    img.wbytes(fn_dyn, b"\x32\xc0\xc3")
    vt = img.alloc(0x20)
    img.w32(vt + 4, fn_name)
    img.w32(vt + 0x10, fn_dyn)
    container = img.alloc(0x10)
    img.w32(container, vt)

    def make_type(name, h, pl):
        t = img.alloc(0x80)
        img.string(t + T_NAME, name)
        img.w32(t + T_HASH, h)
        img.w32(t + T_SIZE, 0x40)
        img.string(t + T_NAME2, name)
        img.w8(t + T_ISPTR, 0)
        img.w32(t + T_PL, pl)
        return t

    def make_pl():
        pl = img.alloc(0x80)
        img.w8(pl + PL_SING, 0)
        return pl

    def make_prop(pl, idx, name, fhash, off, t, flags):
        p = img.alloc(0x80)
        img.w32(p + P_LIST, pl)
        img.w32(p + P_CONT, container)
        img.w32(p + P_INDEX, idx)
        img.w32(p + P_NAME, img.cstring(name))
        img.w32(p + P_NHASH, fhash ^ 0x1234)
        img.w32(p + P_FHASH, fhash)
        img.w32(p + P_OFF, off)
        img.w32(p + P_TYPE, t)
        img.w32(p + P_FLAGS, flags)
        return p

    pl_pc = make_pl()
    pl_win = make_pl()
    pl_core = make_pl()
    t_pc = make_type("class PropertyClass", typedump.ANCHORS["class PropertyClass"], pl_pc)
    t_win = make_type("class Window", typedump.ANCHORS["class Window"], pl_win)
    t_core = make_type("class CoreObject", typedump.ANCHORS["class CoreObject"], pl_core)
    t_str = make_type("std::string", 0x11111111, 0)
    t_vec = make_type("class SharedPointer<class Window>", 0x22222222, 0)
    for pl, t in ((pl_pc, t_pc), (pl_win, t_win), (pl_core, t_core)):
        img.w32(pl + PL_TYPE, t)
    img.w32(pl_win + PL_BASE, pl_pc)
    img.w32(pl_core + PL_BASE, pl_pc)
    props = [
        make_prop(pl_win, 0, "m_sName", 1710802752, 40, t_str, 135),
        make_prop(pl_win, 1, "m_Children", 1135781365, 68, t_vec, 65671),
    ]
    vec = img.alloc(8 * len(props))
    for i, p in enumerate(props):
        img.w32(vec + 8 * i, p)
    img.w32(pl_win + PL_PROPS, vec)
    img.w32(pl_win + PL_PROPS + 4, vec + 8 * len(props))
    img.w32(pl_win + PL_PROPS + 8, vec + 8 * len(props))

    # std::map: head(isnil) ; root=Window ; left=CoreObject ; right=PropertyClass
    head, root, left, right = (img.alloc(0x18) for _ in range(4))
    img.w8(head + 0xD, 1)
    img.w32(head + 0x4, root)
    img.w32(head + 0x0, left)
    img.w32(head + 0x8, right)
    for node, l, r, parent, t in ((root, left, right, head, t_win),
                                  (left, head, head, root, t_core),
                                  (right, head, head, root, t_pc)):
        img.w32(node + 0x0, l)
        img.w32(node + 0x4, parent)
        img.w32(node + 0x8, r)
        img.w8(node + 0xD, 0)
        h = struct.unpack("<I", img.buf[t + T_HASH - BASE: t + T_HASH - BASE + 4])[0]
        img.w32(node + 0x10, h)
        img.w32(node + 0x14, t)
    return img


def main():
    img = build()
    mem = FakeMemory(img)
    typedump.Regions._enumerate = lambda self: [(BASE, len(img.buf), True, True)]
    dumper = typedump.Dumper(mem, log=lambda *_: None)
    data = dumper.dump()
    L = dumper.layout
    expect = {"type.name": T_NAME, "type.hash": T_HASH, "type.property_list": T_PL, "pl.type": PL_TYPE,
              "pl.base_class_list": PL_BASE, "pl.properties": PL_PROPS, "prop.list": P_LIST,
              "prop.name": P_NAME, "prop.full_hash": P_FHASH, "prop.offset": P_OFF, "prop.type": P_TYPE,
              "prop.flags": P_FLAGS, "prop.index": P_INDEX}
    bad = {k: (L.get(k), v) for k, v in expect.items() if L.get(k) != v}
    assert not bad, f"calibration mismatches: {bad}"
    classes = {c["name"]: c for c in data["classes"].values()}
    assert set(classes) == {"class Window", "class CoreObject", "class PropertyClass"}, set(classes)
    win = classes["class Window"]
    assert win["bases"] == ["class PropertyClass"], win["bases"]
    assert win["properties"]["m_sName"]["offset"] == 40 and win["properties"]["m_sName"]["flags"] == 135
    assert win["properties"]["m_Children"]["id"] == 1 and win["properties"]["m_Children"]["type"] == "class SharedPointer<class Window>"
    assert win["properties"]["m_sName"]["container"] == "Static" and win["properties"]["m_sName"]["dynamic"] is False
    print("synthetic type dump OK:", {k: hex(v) for k, v in L.items() if isinstance(v, int)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
