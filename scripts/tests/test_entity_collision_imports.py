import unittest
from katsuba.op import Object
from src import entity_collision as collision


class CollisionDependencyTests(unittest.TestCase):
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
