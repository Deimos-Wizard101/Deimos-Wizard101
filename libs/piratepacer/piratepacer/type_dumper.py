"""Type-registry dump for the 32-bit Pirate101 client (wiztype's job, ported).

wiztype finds Wizard101's PropertyClass registry with x64 code signatures and
hardcoded x64 struct offsets. Pirate.exe is x86, so neither transfers. This
module instead finds the registry by *structure* at runtime and calibrates
every field offset from invariants:

* The registry is an MSVC ``std::map<hash, Type*>``. A node is
  ``{left, parent, right, color, isnil, key, value}`` (4-byte pointers).
* Class hashes are derived from the class name, so the hashes recorded in the
  r772167 dump still identify the same classes today. Searching memory for a
  known hash finds its node; reading the node's ``value`` and locating the class
  name string inside the ``Type`` confirms it and yields ``Type.name``'s offset.
* From any node the map head is reached through ``parent`` links (the head is
  the one node with ``isnil`` set) and the whole tree is walked from
  ``head.parent`` (the root).
* ``Type``/``PropertyList``/``Property`` fields are located by back-pointers and
  by the Window class's known property values (``m_sName``: id 0, offset 40,
  flags 135, hash 1710802752), never by assumed x86 offsets.

Output is wiztype's V2 JSON, which ``piratepacer.type_dump.TypeDump`` loads
unchanged. Everything here runs against a live client only; nothing is cached
from this session's offline analysis beyond the anchor hashes.
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

from .memory import PirateMemory, PirateMemoryError

# Class hashes from the r772167 dump (name-derived; stable across patches).
ANCHORS = {
    "class Window": 2033793043,
    "class Camera": 1241563044,
    "class Font": 306919730,
    "class Color": 1534856506,
    "class BaseZone": 1860139154,
    "class CoreObject": 10530203,
    "class ClientObject": 1030776017,
    "class PropertyClass": 1205142806,
}
# Window properties used to calibrate the Property layout.
WINDOW_PROPS = {
    "m_sName": {"id": 0, "offset": 40, "flags": 135, "hash": 1710802752},
    "m_Children": {"id": 1, "offset": 68, "flags": 65671, "hash": 1135781365},
}

# MSVC std::map node layouts: VC2010+ keeps color/isnil before the value,
# VC2005 (msvcp80, which Pirate.exe links) keeps them after it.
NODE_LAYOUTS = {
    "vc10": dict(left=0x0, parent=0x4, right=0x8, isnil=0xD, key=0x10, value=0x14, size=0x18),
    "vc8": dict(left=0x0, parent=0x4, right=0x8, key=0xC, value=0x10, isnil=0x15, size=0x18),
}
STRING_SIZE = 24
IDENT = re.compile(rb"[A-Za-z_][A-Za-z0-9_.:<>, *&$]*")


def u32(b, o=0):
    return struct.unpack_from("<I", b, o)[0]


def i32(b, o=0):
    return struct.unpack_from("<i", b, o)[0]


class Regions:
    """Readable memory regions of the 32-bit target (addresses < 4 GiB)."""

    def __init__(self, mem: PirateMemory):
        self.mem = mem
        self.regions = self._enumerate()

    def _enumerate(self):
        out = []
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class MBI(ctypes.Structure):
                _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                            ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                            ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD),
                            ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD)]
            k32 = ctypes.windll.kernel32
            handle = k32.OpenProcess(0x0410, False, self.mem.pid)
            try:
                addr = 0
                mbi = MBI()
                while addr < 0xFFFF0000 and k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
                    readable = mbi.State == 0x1000 and mbi.Protect & 0xEE and not mbi.Protect & 0x100
                    if readable:
                        out.append((mbi.BaseAddress or 0, mbi.RegionSize, bool(mbi.Protect & 0xCC), mbi.Type != 0x1000000))
                    addr = (mbi.BaseAddress or 0) + mbi.RegionSize
            finally:
                k32.CloseHandle(handle)
            return out
        with open(f"/proc/{self.mem.pid}/maps") as f:
            for line in f:
                parts = line.split()
                lo, hi = (int(x, 16) for x in parts[0].split("-"))
                perms = parts[1]
                path = parts[5] if len(parts) > 5 else ""
                if "r" not in perms or lo >= 0x1_0000_0000:
                    continue
                if path.startswith("[") and path not in ("[heap]",):
                    continue
                out.append((lo, min(hi, 0x1_0000_0000) - lo, "w" in perms, not path or path == "[heap]"))
        return out

    def iter_data(self, writable_only=True, chunk=16 << 20):
        for base, size, writable, anon in self.regions:
            if writable_only and not writable:
                continue
            off = 0
            while off < size:
                n = min(chunk, size - off)
                try:
                    data = self.mem.read_bytes(base + off, n)
                except Exception:
                    break
                yield base + off, data
                off += n

    def find_u32(self, value: int, limit=64):
        needle = struct.pack("<I", value)
        hits = []
        for base, data in self.iter_data():
            start = 0
            while True:
                i = data.find(needle, start)
                if i < 0:
                    break
                if i % 4 == 0:
                    hits.append(base + i)
                    if len(hits) >= limit:
                        return hits
                start = i + 1
        return hits


class Dumper:
    def __init__(self, mem: PirateMemory, log=print):
        self.mem = mem
        self.log = log
        self.regions = Regions(mem)
        self.layout = {}
        self.node_layout = NODE_LAYOUTS["vc8"]
        self.head = None
        self._type_cache = {}

    def rd(self, addr, n):
        return self.mem.read_bytes(addr, n)

    def ptr_ok(self, p):
        return 0x10000 <= p < 0xFFFF0000

    def read_string_at(self, addr, max_len=512):
        """MSVC x86 std::string {buf[16]|ptr, size, cap}; None if implausible."""
        try:
            raw = self.rd(addr, STRING_SIZE)
        except Exception:
            return None
        size, cap = u32(raw, 16), u32(raw, 20)
        if cap < 15 or cap < size or size > max_len or cap > 0x100000:
            return None
        try:
            if cap >= 16:
                p = u32(raw, 0)
                if not self.ptr_ok(p):
                    return None
                data = self.rd(p, size) if size else b""
            else:
                data = raw[:size]
        except Exception:
            return None
        if b"\0" in data:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def read_cstring(self, addr, max_len=128):
        try:
            data = self.rd(addr, max_len)
        except Exception:
            try:
                data = self.rd(addr, 32)
            except Exception:
                return None
        end = data.find(b"\0")
        if end <= 0:
            return None
        s = data[:end]
        return s.decode("utf-8", errors="replace") if IDENT.fullmatch(s) else None

    def node(self, addr, layout=None):
        n = layout or self.node_layout
        raw = self.rd(addr, n["size"])
        return dict(addr=addr, left=u32(raw, n["left"]), parent=u32(raw, n["parent"]),
                    right=u32(raw, n["right"]), isnil=raw[n["isnil"]], key=u32(raw, n["key"]),
                    value=u32(raw, n["value"]))

    def find_head(self):
        for name, h in ANCHORS.items():
            hits = self.regions.find_u32(h)
            self.log(f"registry: {len(hits)} hit(s) for {name!r} hash")
            for hit in hits:
                for lname, lay in NODE_LAYOUTS.items():
                    node_addr = hit - lay["key"]
                    try:
                        n = self.node(node_addr, lay)
                    except Exception:
                        continue
                    if n["isnil"] != 0 or not self.ptr_ok(n["value"]) or not self.ptr_ok(n["parent"]):
                        continue
                    name_off = self._find_name_offset(n["value"], name)
                    if name_off is None:
                        continue
                    self.node_layout = lay
                    self.layout["type.name"] = name_off
                    head = self._climb_to_head(n)
                    if head is None:
                        continue
                    self.log(f"registry: anchor {name!r} node {node_addr:#x} ({lname} node layout), "
                             f"Type.name @+{name_off:#x}, head {head:#x}")
                    self.head = head
                    return head
        raise PirateMemoryError("type registry not found (no anchor class hash matched a map node)")

    def _find_name_offset(self, type_addr, expected):
        try:
            blob = self.rd(type_addr, 0x100)
        except Exception:
            return None
        for k in range(0x8, 0x100 - STRING_SIZE, 4):
            size, cap = u32(blob, k + 16), u32(blob, k + 20)
            if size != len(expected) or cap < 15 or cap < size:
                continue
            if self.read_string_at(type_addr + k) == expected:
                return k
        return None

    def _climb_to_head(self, n):
        seen = set()
        cur = n
        for _ in range(64):
            if cur["addr"] in seen:
                return None
            seen.add(cur["addr"])
            try:
                parent = self.node(cur["parent"])
            except Exception:
                return None
            if parent["isnil"]:
                root = self.node(parent["parent"])
                return parent["addr"] if root["parent"] == parent["addr"] else None
            cur = parent
        return None

    def nodes(self):
        head = self.head or self.find_head()
        root = self.node(head)["parent"]
        out = []
        stack = [root]
        seen = set()
        while stack:
            a = stack.pop()
            if not a or a == head or a in seen:
                continue
            seen.add(a)
            try:
                n = self.node(a)
            except Exception:
                continue
            if n["isnil"]:
                continue
            out.append(n)
            stack.append(n["left"])
            stack.append(n["right"])
        self.log(f"registry: {len(out)} nodes")
        return out

    def calibrate(self, nodes):
        L = self.layout
        by_name = {}
        for n in nodes:
            nm = self.read_string_at(n["value"] + L["type.name"])
            if nm:
                by_name[nm] = n
        window = by_name.get("class Window")
        if window is None:
            raise PirateMemoryError("class Window not in registry; cannot calibrate")
        t = window["value"]
        blob = self.rd(t, 0x120)
        name_end = L["type.name"] + STRING_SIZE
        # Type.hash == node key, right after the name in x64; search forward.
        for k in range(name_end, name_end + 0x40, 4):
            if u32(blob, k) == window["key"]:
                L["type.hash"] = k
                break
        else:
            raise PirateMemoryError("Type.hash not found after Type.name")
        # size: the next small positive int; name_2: the next std::string.
        L["type.size"] = next((k for k in (L["type.hash"] + 4, L["type.hash"] + 8)
                               if 0 < u32(blob, k) < 0x100000), L["type.hash"] + 4)
        for k in range(L["type.hash"] + 8, L["type.hash"] + 0x40, 4):
            if self.read_string_at(t + k) is not None:
                L["type.name2"] = k
                break
        else:
            L["type.name2"] = None
        after = (L["type.name2"] + STRING_SIZE) if L["type.name2"] is not None else L["type.size"] + 4
        # is_pointer: the byte that is 1 for "class Window*" and 0 for "class Window".
        L["type.is_pointer"] = after
        ptr_node = by_name.get("class Window*")
        if ptr_node is not None:
            try:
                pblob = self.rd(ptr_node["value"], 0x120)
                for k in range(after, after + 0x20):
                    if pblob[k] == 1 and blob[k] == 0:
                        L["type.is_pointer"] = k
                        break
            except Exception:
                pass
        L["type.is_ref"] = L["type.is_pointer"] + 1
        # property_list: first pointer after the bools whose target points back at the Type.
        type_values = {n["value"] for n in nodes}
        pl_off = pl_type_off = None
        for k in range(after + 4, after + 0x20, 4):
            cand = u32(blob, k)
            if not self.ptr_ok(cand):
                continue
            try:
                pl = self.rd(cand, 0x40)
            except Exception:
                continue
            for j in range(4, 0x40, 4):
                if u32(pl, j) == t:
                    pl_off, pl_type_off = k, j
                    break
            if pl_off is not None:
                break
        if pl_off is None:
            raise PirateMemoryError("Type.property_list not found")
        L["type.property_list"] = pl_off
        L["pl.type"] = pl_type_off
        L["pl.base_class_list"] = pl_type_off - 4
        L["pl.offset"] = pl_type_off - 8
        L["pl.is_singleton"] = pl_type_off - 11
        pl_addr = u32(blob, pl_off)
        plb = self.rd(pl_addr, 0x100)
        # properties vector: among the PropertyList's (begin,end,cap) vectors (VC8
        # keeps a 4-byte allocator before each), the one whose elements include
        # the Property carrying Window.m_sName's known hash. The vector of
        # derived PropertyLists also points back here, so a back-pointer alone
        # is not enough.
        exp = WINDOW_PROPS
        props_off = None
        found = {}
        want_hashes = {v["hash"] & 0xFFFFFFFF: k for k, v in exp.items()}
        for k in range(4, 0x100 - 12, 4):
            b, e, c = u32(plb, k), u32(plb, k + 4), u32(plb, k + 8)
            if not (self.ptr_ok(b) and b <= e <= c and (e - b) % 8 == 0 and 0 < e - b <= 8 * 4096):
                continue
            try:
                elems = self._vector_ptrs(pl_addr + k)
            except Exception:
                continue
            blobs = []
            for p in elems:
                try:
                    blobs.append((p, self.rd(p, 0x120)))
                except Exception:
                    continue
            # Locate m_sName first; its hash offset is then the field offset for
            # every other Property (so a neighbour's hash can't be mistaken).
            anchor = next(((p, pb, j) for p, pb in blobs for j in range(0, 0x120, 4)
                           if u32(pb, j) == exp["m_sName"]["hash"]), None)
            if anchor is None:
                continue
            hits = {"m_sName": anchor}
            hoff = anchor[2]
            for p, pb in blobs:
                nm = want_hashes.get(u32(pb, hoff))
                if nm and nm not in hits:
                    hits[nm] = (p, pb, hoff)
            props_off, found = k, hits
            break
        if props_off is None:
            raise PirateMemoryError("PropertyList.properties not found (no Property with Window.m_sName's hash)")
        L["pl.properties"] = props_off
        p, pb, hash_off = found["m_sName"]
        L["prop.full_hash"] = hash_off
        L["prop.name_hash"] = hash_off - 4
        L["prop.list"] = next((j for j in range(0, 0x120, 4) if u32(pb, j) == pl_addr), None)
        if L["prop.list"] is None:
            raise PirateMemoryError("Property.list back-pointer not found")
        # name: char* to the identifier, or an inline std::string (VC8 builds).
        L["prop.name"] = L["prop.name_kind"] = None
        for j in range(0, 0x120, 4):
            cand = u32(pb, j)
            if self.ptr_ok(cand) and self.read_cstring(cand) == "m_sName":
                L["prop.name"], L["prop.name_kind"] = j, "ptr"
                break
            if self.read_string_at(p + j, 64) == "m_sName":
                L["prop.name"], L["prop.name_kind"] = j, "inline"
                break
        if L["prop.name"] is None:
            raise PirateMemoryError("Property.name not found on Window.m_sName")
        e = exp["m_sName"]
        p2, pb2, _ = found.get("m_Children", (None, None, None))
        e2 = exp["m_Children"]
        def both(v1, v2, skip=()):
            for j in range(0, 0x120, 4):
                if j in skip:
                    continue
                if u32(pb, j) == (v1 & 0xFFFFFFFF) and (pb2 is None or u32(pb2, j) == (v2 & 0xFFFFFFFF)):
                    return j
            return None
        L["prop.offset"] = both(e["offset"], e2["offset"])
        L["prop.flags"] = both(e["flags"], e2["flags"])
        if L["prop.offset"] is None or L["prop.flags"] is None:
            raise PirateMemoryError("Property.offset/flags not found from Window.m_sName/m_Children")
        def is_type(cand):
            return cand in type_values or (
                self.ptr_ok(cand) and self.read_string_at(cand + L["type.name"]) is not None)
        L["prop.type"] = next((j for j in range(0, 0x120, 4)
                               if j not in (L["prop.list"],) and is_type(u32(pb, j))
                               and (pb2 is None or is_type(u32(pb2, j)))), None)
        if L["prop.type"] is None:
            raise PirateMemoryError("Property.type not found")
        # container: pointer to an object whose vtable slot 1 returns a name
        # (`mov eax, imm32; ret`) -- see container_info.
        L["prop.container"] = None
        for j in range(0, 0x120, 4):
            cand = u32(pb, j)
            if j in (L["prop.list"], L["prop.type"]) or not self.ptr_ok(cand):
                continue
            name, _dyn = self.container_info(cand, strict=True)
            if name:
                L["prop.container"] = j
                break
        known = {L["prop.list"], L["prop.type"], L["prop.offset"], L["prop.flags"], L["prop.full_hash"],
                 L["prop.name"], L["prop.container"]}
        L["prop.index"] = both(e["id"], e2["id"], skip=known) if pb2 is not None else None
        # enum options: a (begin,end) vector of fixed-size entries, each holding
        # the value as a string, the value as an int and the option name as a
        # string. Calibrated from the first Window property that has options
        # (m_Style/m_Flags); strings are located by their std::string structs.
        L["prop.enum_begin"] = None
        for q in self._vector_ptrs(pl_addr + props_off):
            if L["prop.enum_begin"] is not None:
                break
            try:
                qb = self.rd(q, 0x120)
            except Exception:
                continue
            for j in range(L["prop.flags"] + 4, min(L["prop.flags"] + 0x60, 0x118), 4):
                if j in known:
                    continue
                b, en = u32(qb, j), u32(qb, j + 4)
                if not (self.ptr_ok(b) and en > b and (en - b) < 0x8000):
                    continue
                strs = [k for k in range(0, min(en - b, 0x100), 4)
                        if (self.read_string_at(b + k, 64) or "") != ""]
                if len(strs) < 3:
                    continue
                value_off, name_off, nxt = strs[0], strs[1], strs[2]
                stride = nxt - value_off
                if stride <= 0 or (en - b) % stride or name_off - value_off < STRING_SIZE:
                    continue
                L.update({"prop.enum_begin": j, "enum.stride": stride, "enum.value": value_off,
                          "enum.name": name_off, "enum.int": value_off + STRING_SIZE})
                break
        self.log("layout: " + ", ".join(f"{k}={v:#x}" if isinstance(v, int) else f"{k}={v}" for k, v in L.items()))
        return by_name

    def _vector_ptrs(self, vec_addr):
        raw = self.rd(vec_addr, 8)
        b, e = u32(raw, 0), u32(raw, 4)
        if not b or e < b or (e - b) % 8:
            return []
        data = self.rd(b, e - b)
        return [u32(data, i) for i in range(0, len(data), 8)]

    def type_info(self, t):
        if t in self._type_cache:
            return self._type_cache[t]
        L = self.layout
        info = {"addr": t, "name": self.read_string_at(t + L["type.name"]) or "",
                "hash": u32(self.rd(t + L["type.hash"], 4)),
                "is_pointer": bool(self.rd(t + L["type.is_pointer"], 1)[0]),
                "property_list": u32(self.rd(t + L["type.property_list"], 4))}
        self._type_cache[t] = info
        return info

    def bases(self, pl):
        out = []
        L = self.layout
        seen = set()
        while pl and pl not in seen:
            seen.add(pl)
            base = u32(self.rd(pl + L["pl.base_class_list"], 4))
            if not base or not self.ptr_ok(base):
                break
            t = u32(self.rd(base + L["pl.type"], 4))
            if not self.ptr_ok(t):
                break
            out.append(self.type_info(t)["name"])
            pl = base
        return out

    def container_info(self, cont, strict=False):
        """(name, is_dynamic) from the container's vtable: slot 1 returns the
        name (`mov eax, imm32; ret`), slot 4 returns is_dynamic (`xor al,al` /
        `mov al,1`). Falls back to the RTTI class name. With `strict`, only a
        vtable whose slot-1 getter yields a known container name counts."""
        try:
            vt = u32(self.rd(cont, 4))
            if not self.ptr_ok(vt):
                return (None, None) if strict else ("Static", False)
            fn_name = u32(self.rd(vt + 4, 4))
            if not self.ptr_ok(fn_name):
                return (None, None) if strict else ("Static", False)
            code = self.rd(fn_name, 8)
            name = None
            if code[0] == 0xB8 and code[5] == 0xC3:
                name = self.read_cstring(u32(code, 1))
            if strict:
                return (name, None) if name in ("Static", "Vector", "List", "Map", "Set") else (None, None)
            fn_dyn = u32(self.rd(vt + 0x10, 4))
            dcode = self.rd(fn_dyn, 4)
            dynamic = None
            if dcode[:3] == b"\x32\xc0\xc3":
                dynamic = False
            elif dcode[:3] == b"\xb0\x01\xc3":
                dynamic = True
            if name is None:
                col = u32(self.rd(vt - 4, 4))
                td = u32(self.rd(col + 0xC, 4))
                rtti = self.read_cstring(td + 8, 96) or ""
                for key in ("Vector", "List", "Static"):
                    if key.lower() in rtti.lower():
                        name = key
                        break
            if dynamic is None:
                dynamic = name in ("Vector", "List")
            return name or "Static", dynamic
        except Exception:
            return "Static", False

    def enum_options(self, pb_addr):
        L = self.layout
        if L.get("prop.enum_begin") is None:
            return None
        raw = self.rd(pb_addr + L["prop.enum_begin"], 8)
        b, e = u32(raw, 0), u32(raw, 4)
        if not b or e <= b or not self.ptr_ok(b) or (e - b) % L["enum.stride"]:
            return None
        opts = {}
        for i in range((e - b) // L["enum.stride"]):
            entry = b + i * L["enum.stride"]
            name = self.read_string_at(entry + L["enum.name"], 128)
            if not name:
                continue
            value = self.read_string_at(entry + L["enum.value"], 64)
            try:
                opts[name] = int(value) & 0xFFFFFFFF
            except (TypeError, ValueError):
                opts[name] = value if value else u32(self.rd(entry + L["enum.int"], 4))
        return opts or None

    def properties(self, pl):
        L = self.layout
        out = {}
        for p in self._vector_ptrs(pl + L["pl.properties"]):
            try:
                pb = self.rd(p, 0x120)
                if L.get("prop.name_kind") == "inline":
                    name = self.read_string_at(p + L["prop.name"], 128)
                else:
                    name = self.read_cstring(u32(pb, L["prop.name"]))
                name = name or f"unk_{p:#x}"
                t = self.type_info(u32(pb, L["prop.type"]))
                if L.get("prop.container") is not None:
                    cont_name, dynamic = self.container_info(u32(pb, L["prop.container"]))
                else:
                    cont_name, dynamic = "Static", False
                plist = u32(pb, L["prop.list"])
                singleton = bool(self.rd(plist + L["pl.is_singleton"], 1)[0]) if plist else False
                info = {
                    "type": t["name"],
                    "id": i32(pb, L["prop.index"]) if L.get("prop.index") is not None else len(out),
                    "offset": i32(pb, L["prop.offset"]),
                    "flags": u32(pb, L["prop.flags"]),
                    "container": cont_name,
                    "dynamic": dynamic,
                    "singleton": singleton,
                    "pointer": t["is_pointer"],
                    "hash": u32(pb, L["prop.full_hash"]),
                }
                opts = self.enum_options(p)
                if opts:
                    info["enum_options"] = opts
                out[name] = info
            except Exception as e:
                self.log(f"property @{p:#x} skipped: {e}")
        return out

    def dump(self):
        t0 = time.time()
        nodes = self.nodes()
        self.calibrate(nodes)
        classes = {}
        for n in nodes:
            try:
                t = self.type_info(n["value"])
                if not t["name"]:
                    continue
                pl = t["property_list"]
                classes[str(t["hash"])] = {
                    "name": t["name"],
                    "bases": self.bases(pl) if pl else [],
                    "hash": t["hash"],
                    "properties": self.properties(pl) if pl else {},
                }
            except Exception as e:
                self.log(f"class node @{n['addr']:#x} skipped: {e}")
        self.log(f"dumped {len(classes)} classes in {time.time() - t0:.1f}s")
        return {"version": 2, "classes": classes}


def dump_process(pid: int, output, log=print):
    mem = PirateMemory(pid)
    data = Dumper(mem, log).dump()
    Path(output).write_text(json.dumps(data))
    return data


def dump_file_name(install) -> str:
    try:
        rev = (Path(install) / "Bin" / "revision.dat").read_text().strip()
    except OSError:
        rev = "unknown"
    return f"{rev}.json"
