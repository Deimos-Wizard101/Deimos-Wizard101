import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from katsuba.op import Object
from src import entity_collision as collision


class CollisionDependencyTests(unittest.TestCase):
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
