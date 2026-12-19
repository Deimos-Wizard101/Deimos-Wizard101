import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from katsuba.op import Object
from src import entity_collision as collision


class CollisionDependencyTests(unittest.TestCase):
    def test_mac_footprint_cache_saves_in_user_library(self):
        with TemporaryDirectory() as home, patch.dict(os.environ, {'HOME': home}), \
                patch('appdirs.system', 'darwin'), \
                patch.object(collision.os, 'getcwd', side_effect=AssertionError('installation directory')):
            path = collision._footprint_cache_path('r1.Wizard_Test')
            self.assertEqual(path, Path(home) / 'Library/Caches/Deimos/footprint_cache/r1_Wizard_Test.json')
            resolver = collision._Resolver()
            resolver._cache_file = path
            resolver._hull_cache['example.nif'] = [(1, 2), (3, 4)]
            resolver._cache_dirty = True
            resolver._save_footprint_cache()
            self.assertFalse(resolver._cache_dirty)
            loaded = collision._Resolver()
            loaded._cache_file = path
            loaded._load_footprint_cache()
            self.assertEqual(loaded._hull_cache, resolver._hull_cache)

    @unittest.skipUnless(os.environ.get('WIZLAUNCH_GAME_PATH') and
                         os.environ.get('DEIMOS_TEST_TYPE_LIST'),
                         'requires local game archives and a matching type dump')
    def test_manifest_read_does_not_change_zone_deserialization(self):
        resolver = collision._Resolver()
        resolver._gamedata = Path(os.environ['WIZLAUNCH_GAME_PATH']) / 'Data' / 'GameData'
        resolver._setup_serializers(Path(os.environ['DEIMOS_TEST_TYPE_LIST']))
        archive = resolver._open_wad('WizardCity-WC_Streets-WC_Unicorn.wad')
        before = archive.deserialize('gamedata.bin', resolver._world_serializer)
        resolver._load_manifest()
        self.assertTrue(resolver._id2name)
        after = archive.deserialize('gamedata.bin', resolver._world_serializer)
        self.assertGreater(len(after['m_objectList']), 0)
        self.assertEqual(len(before['m_objectList']), len(after['m_objectList']))
        resolver._state = True
        self.assertTrue(resolver.zone_static_objects('WizardCity/WC_Streets/WC_Unicorn'))

    def test_vector_formats(self):
        for value in ({'x': 1, 'y': 2, 'z': 3}, SimpleNamespace(x=1, y=2, z=3)):
            self.assertEqual(collision._vector_xyz(value), (1, 2, 3))

    def test_published_katsuba_supports_precise_resolver(self):
        self.assertTrue(collision._PRECISE_AVAILABLE,
                        getattr(collision, '_PRECISE_IMPORT_ERROR', None))

    def test_eager_templates_expose_geometry_and_collision_assets(self):
        behavior = Object(0)
        behavior['m_assetName'] = b'example.nif'
        behavior['m_solidCollisionFilename'] = b'example.xml'
        behavior['m_bDisableCollision'] = False
        template = Object(1)
        template['m_behaviors'] = [behavior]
        self.assertEqual(collision._extract_nif_asset(template), 'example.nif')
        self.assertEqual(collision._solid_collision_filename(template), 'example.xml')
        behavior['m_bDisableCollision'] = True
        self.assertIsNone(collision._solid_collision_filename(template))


if __name__ == '__main__':
    unittest.main()
