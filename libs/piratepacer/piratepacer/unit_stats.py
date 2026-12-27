"""The stats of any unit at any level, worked out from the game's object templates.

A unit's class gives each stat a value at a few levels, with straight lines in
between, and the unit's own template then adjusts some of them.
"""
import re
import struct

_NUMBER = rb"\x60\0\0\0"  # size in bits, before the property's name hash and value
_POINT = _NUMBER + rb"\x99\xcb\x49\x3b(....)" + _NUMBER + rb"\x9e\x66\xfc\x3b(....)"
POINT = re.compile(_POINT, re.DOTALL)
CURVE = re.compile(
    rb"((?:\x58\x06\xae\x47\x40\x01\0\0" + _POINT + _NUMBER + rb"\xb1\x07\x99\x3e....)+)"
    rb"\x48\0\0\0\xa7\xfd\xda\x7c.....\xfa\x10\xf9\x73.STATS_([A-Z_]+)", re.DOTALL)
ADJUSTMENT = re.compile(
    rb"\xfa\x10\xf9\x73.STATS_([A-Z_]+)" + _NUMBER + rb"\x46\x5c\x3f\x12(....)"
    rb".{0,40}?MT_STANDARD.{0,16}?OP_([A-Z]+)", re.DOTALL)
UNIT_CLASS = re.compile(rb"\x61\x29\x92\xb1(....)", re.DOTALL)
CREW_ENTRY = re.compile(_NUMBER + rb"\x19\xe6\x91\x4b(....)" + _NUMBER + rb"\x74\x66\x87\x16(....)", re.DOTALL)


def read_curves(data: bytes) -> dict:
    """A class template's stats: name -> [(level, value)]."""
    return {match[4].decode(): [struct.unpack("<ii", level + value) for level, value in POINT.findall(match[1])]
            for match in CURVE.finditer(data)}


def read_unit(data: bytes):
    """A unit template's class and adjustments, (stat, operation, value), or None."""
    unit_class = UNIT_CLASS.search(data)
    if unit_class is None:
        return None
    return struct.unpack("<I", unit_class[1])[0], [
        (stat.decode(), operation.decode(), struct.unpack("<f", value)[0])
        for stat, value, operation in ADJUSTMENT.findall(data)]


def read_crew(data: bytes) -> list:
    """Who a roster template puts in a fight: (unit's template id, share)."""
    return [(struct.unpack("<I", unit)[0], struct.unpack("<f", share)[0]) for unit, share in CREW_ENTRY.findall(data)]


def _at(points: list, level: float) -> float:
    if level <= points[0][0]:
        return float(points[0][1])
    for (low, start), (high, end) in zip(points, points[1:]):
        if level <= high:
            return start + (end - start) * (level - low) / (high - low)
    return float(points[-1][1])


def stats(curves: dict, adjustments: list, level: float) -> dict:
    found = {}
    for stat, points in curves.items():
        value = _at(points, level)
        mine = [(operation, by) for name, operation, by in adjustments if name == stat]
        for operation, by in mine:
            if operation == "SET":
                value = by
        value *= 1 + sum(by for operation, by in mine if operation == "MULTADD")
        value += sum(by for operation, by in mine if operation == "ADD")
        for operation, by in mine:
            if operation == "MULTIPLY":
                value *= by
        found[stat] = value
    return found
