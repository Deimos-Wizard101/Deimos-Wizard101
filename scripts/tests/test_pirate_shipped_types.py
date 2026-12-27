"""The type list piratepacer ships has every class it reads, as most users have no other."""
import importlib
import os
import pkgutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
import piratepacer  # noqa: E402
from piratepacer.objects import FALLBACK_DUMP, PirateMemoryObject  # noqa: E402
from piratepacer.type_dump import TypeDump  # noqa: E402


def subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from subclasses(sub)


class ShippedTypesTests(unittest.TestCase):
    def test_has_every_class(self):
        for module in pkgutil.iter_modules(piratepacer.__path__):
            importlib.import_module(f"piratepacer.{module.name}")
        shipped = TypeDump(FALLBACK_DUMP)
        names = {cls.KI_TYPE for cls in subclasses(PirateMemoryObject) if cls.KI_TYPE}
        self.assertIn("ArmyBehavior", names)
        self.assertEqual([name for name in sorted(names) if shipped._entry(name) is None], [])


if __name__ == "__main__":
    unittest.main()
