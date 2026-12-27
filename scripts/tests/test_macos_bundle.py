import base64
import json
import os
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'macos'))
from build_app import build_app, bundle_info
from collect_wizwalker import collect_wizwalker
from bundle_tools import check_portable, TEST_ID
import package_release
from test_updates import appcast, update_confirmed, SPARKLE_NS


class BundleTests(unittest.TestCase):
    key = base64.b64encode(bytes(range(32))).decode()

    def test_build_prefers_apple_tools_but_keeps_selected_python(self):
        with TemporaryDirectory() as directory:
            with (patch('build_app.sys.platform', 'darwin'),
                  patch('build_app.sys.version_info', (3, 13)),
                  patch('build_app.sys.executable', '/nix/store/test-python/bin/python3'),
                  patch('build_app.importlib.util.find_spec', return_value=object()),
                  patch.dict(os.environ, {'PATH': '/nix/store/coreutils/bin:/custom/bin'}),
                  patch('build_app.run', side_effect=RuntimeError('stop before build')) as command):
                with self.assertRaisesRegex(RuntimeError, 'stop before build'):
                    build_app(Path(directory), {}, Path(directory) / 'Sparkle')
                self.assertEqual(command.call_args.args[0], '/nix/store/test-python/bin/python3')
                self.assertEqual(command.call_args.kwargs['env']['PATH'],
                                 '/usr/bin:/bin:/usr/sbin:/sbin:/nix/store/coreutils/bin:/custom/bin')
                self.assertEqual(os.environ['PATH'], '/nix/store/coreutils/bin:/custom/bin')

    def test_wizwalker_discovery_does_not_import_and_keeps_extension_overlay(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / 'first'
            second = Path(directory) / 'second'
            package = first / 'wizwalker'
            package.mkdir(parents=True)
            (package / '__init__.py').write_text('raise SystemExit(1)')
            (package / 'client.py').write_text('raise RuntimeError("must not import")')
            extension = second / 'wizwalker/extensions/wizsprinter'
            extension.mkdir(parents=True)
            (extension / '__init__.py').write_text('raise SystemExit(1)')
            (extension / 'combat.py').write_text('')
            (extension / 'zones.json').write_text('{}')
            (extension / '__pycache__').mkdir()
            (extension / '__pycache__/combat.pyc').write_bytes(b'cache')
            modules, data, binaries = collect_wizwalker([first, second, first])
            self.assertIn('wizwalker.client', modules)
            self.assertIn('wizwalker.extensions.wizsprinter.combat', modules)
            self.assertEqual(len(modules), len(set(modules)))
            self.assertEqual({Path(src).name for src, _ in data},
                             {'__init__.py', 'combat.py', 'zones.json'})
            self.assertEqual(len(data), 3)
            self.assertEqual(binaries, [])

    def test_wizwalker_discovery_rejects_missing_install(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, 'Installed wizwalker'):
                collect_wizwalker([directory])

    def test_production_metadata_has_no_test_transport_exception(self):
        info = bundle_info('3.14.1', self.key, 'https://example.com/appcast.xml')
        self.assertNotEqual(info['CFBundleIdentifier'], TEST_ID)
        self.assertNotIn('NSAppTransportSecurity', info)
        self.assertNotIn('DeimosSparkleTestReceipt', info)
        with self.assertRaises(ValueError):
            bundle_info('1.0', self.key, 'http://localhost/appcast.xml')

    def test_http_is_restricted_to_local_test_bundle(self):
        info = bundle_info('1.0', self.key, 'http://localhost:8123/appcast.xml', test_receipt='/tmp/receipt')
        self.assertEqual(info['CFBundleIdentifier'], TEST_ID)
        domains = info['NSAppTransportSecurity']['NSExceptionDomains']
        self.assertEqual(list(domains), ['localhost'])
        self.assertNotIn('NSAllowsArbitraryLoads', info['NSAppTransportSecurity'])
        with self.assertRaises(ValueError):
            bundle_info('1.0', self.key, 'http://example.com/appcast.xml', test_receipt='/tmp/receipt')

    def test_appcast_preserves_signature_and_archive_metadata(self):
        tree = ET.fromstring(appcast('http://localhost:8123', 'signed-data==', 123))
        item = tree.find('channel/item')
        self.assertEqual(item.find(f'{{{SPARKLE_NS}}}version').text, '1.1')
        enclosure = item.find('enclosure')
        self.assertEqual(enclosure.get('url'), 'http://localhost:8123/Deimos-1.1.zip')
        self.assertEqual(enclosure.get(f'{{{SPARKLE_NS}}}edSignature'), 'signed-data==')
        self.assertEqual(enclosure.get('length'), '123')

    def test_release_appcast_verifies_against_the_bundled_key(self):
        with TemporaryDirectory() as directory:
            archive = Path(directory) / 'Deimos-3.15.0-macos-arm64.zip'
            archive.write_bytes(b'app')
            key = package_release.private_key(self.key)
            tree = ET.fromstring(package_release.appcast('3.15.0', archive, key))
            enclosure = tree.find('channel/item/enclosure')
            self.assertEqual(enclosure.get('url'), 'https://github.com/Deimos-Wizard101/Deimos-Wizard101/'
                             'releases/download/v3.15.0/Deimos-3.15.0-macos-arm64.zip')
            signature = base64.b64decode(enclosure.get(f'{{{SPARKLE_NS}}}edSignature'))
            shipped = base64.b64decode(bundle_info('3.15.0', package_release.public_key(key),
                                                   'https://example.com/appcast.xml')['SUPublicEDKey'])
            Ed25519PublicKey.from_public_bytes(shipped).verify(signature, b'app')

    def test_replacement_without_relaunch_is_not_success(self):
        with TemporaryDirectory() as directory:
            app = Path(directory) / 'Deimos.app'
            (app / 'Contents').mkdir(parents=True)
            (app / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleVersion': '1.1'}))
            receipt = Path(directory) / 'started.json'
            self.assertFalse(update_confirmed(app, receipt))
            for version, location in [('1.0', str(app)), ('1.1', '/another/Deimos.app')]:
                receipt.write_text(json.dumps({'version': version, 'app': location}))
                self.assertFalse(update_confirmed(app, receipt))
            receipt.write_text(json.dumps({'version': '1.1', 'app': str(app)}))
            self.assertTrue(update_confirmed(app, receipt))

    def test_external_symlink_rejected(self):
        with TemporaryDirectory() as directory:
            app = Path(directory) / 'Deimos.app'
            app.mkdir()
            (app / 'python').symlink_to('/nix/store/external-python')
            with self.assertRaisesRegex(RuntimeError, 'Non-portable'):
                check_portable(app)

    def test_external_macho_dependency_rejected(self):
        with TemporaryDirectory() as directory:
            app = Path(directory)
            (app / 'module.so').write_bytes(b'\xcf\xfa\xed\xfe')
            with patch('bundle_tools.run', return_value=SimpleNamespace(stdout=
                       'module.so:\n\t/nix/store/python/lib/libpython.dylib (compatibility version 1.0)\n')):
                with self.assertRaisesRegex(RuntimeError, 'External library'):
                    check_portable(app)
            with patch('bundle_tools.run', return_value=SimpleNamespace(stdout=
                       'module.so:\n\t@rpath/libpython.dylib (compatibility version 1.0)\n\t/usr/lib/libSystem.B.dylib (compatibility version 1.0)\n')):
                check_portable(app)


if __name__ == '__main__':
    unittest.main()
