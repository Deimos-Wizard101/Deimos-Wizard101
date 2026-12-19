#!/usr/bin/env python3
"""Build, serve, and verify a local Sparkle update without publishing a release."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

from build_app import build_app, bundle_info
from bundle_tools import TEST_ID, read_plist, run, sign_app, sparkle_distribution, write_plist

SPARKLE_NS = 'http://www.andymatuschak.org/xml-namespaces/sparkle'
KEY_ACCOUNT = TEST_ID + '.updates'


def appcast(base_url, signature, length):
    ET.register_namespace('sparkle', SPARKLE_NS)
    rss = ET.Element('rss', version='2.0')
    channel = ET.SubElement(rss, 'channel')
    ET.SubElement(channel, 'title').text = 'Deimos local update test'
    item = ET.SubElement(channel, 'item')
    ET.SubElement(item, 'title').text = 'Local test build 1.1'
    ET.SubElement(item, f'{{{SPARKLE_NS}}}version').text = '1.1'
    ET.SubElement(item, f'{{{SPARKLE_NS}}}minimumSystemVersion').text = '12.0'
    ET.SubElement(item, 'enclosure', {
        'url': base_url + '/Deimos-1.1.zip',
        f'{{{SPARKLE_NS}}}edSignature': signature,
        'length': str(length), 'type': 'application/octet-stream',
    })
    return ET.tostring(rss, encoding='utf-8', xml_declaration=True)


def update_confirmed(app, receipt):
    try:
        started = json.loads(receipt.read_text())
        return (read_plist(app)['CFBundleVersion'] == '1.1'
                and started['version'] == '1.1'
                and Path(started['app']).resolve() == app.resolve())
    except (OSError, ValueError, KeyError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sparkle-dir', help='use an existing Sparkle distribution instead of downloading')
    parser.add_argument('--timeout', type=int, default=900, help='seconds to finish the interactive update')
    parser.add_argument('--launch', action='store_true', help='explicitly open the app and run the interactive update test')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('run on macOS with the Deimos Python 3.13 build environment')

    parent = Path.home() / 'Library/Caches/Deimos/update-tests'
    parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=parent))
    feed = work / 'feed'
    feed.mkdir()
    receipt = work / 'started.json'
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(feed)))
    base_url = f'http://localhost:{server.server_port}'
    print(f'Test files: {work}', flush=True)
    sparkle = sparkle_distribution(args.sparkle_dir)
    # A separate Keychain account keeps production update keys untouched.
    run(sparkle / 'bin/generate_keys', '--account', KEY_ACCOUNT)
    public_key = run(sparkle / 'bin/generate_keys', '--account', KEY_ACCOUNT, '-p',
                     capture_output=True, text=True).stdout.strip()
    older = build_app(work / 'build', bundle_info('1.0', public_key,
                      base_url + '/appcast.xml', test_receipt=receipt), sparkle)
    installed = work / 'installed/Deimos.app'
    installed.parent.mkdir()
    run('/usr/bin/ditto', older, installed)
    newer = work / 'newer/Deimos.app'
    newer.parent.mkdir()
    run('/usr/bin/ditto', older, newer)
    info = read_plist(newer)
    info.update(CFBundleVersion='1.1', CFBundleShortVersionString='1.1')
    write_plist(newer, info)
    sign_app(newer)
    archive = feed / 'Deimos-1.1.zip'
    run('/usr/bin/ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', newer, archive)
    signature = run(sparkle / 'bin/sign_update', '--account', KEY_ACCOUNT, '-p', archive,
                    capture_output=True, text=True).stdout.strip()
    run(sparkle / 'bin/sign_update', '--account', KEY_ACCOUNT, '--verify', archive, signature)
    (feed / 'appcast.xml').write_bytes(appcast(base_url, signature, archive.stat().st_size))
    if not args.launch:
        server.server_close()
        print('Build and process checks complete. No GUI was opened.\n'
              'The interactive macOS update remains unverified. Use --launch only when ready to test it.', flush=True)
        return
    # Only the archive and appcast are exposed; app copies and the receipt remain
    # outside the document root. HTTP is allowed solely for this test's localhost.
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        run('/usr/bin/open', '-n', installed)
        print('In the test Deimos app, click Check for Updates, then install build 1.1.\n'
              'Keep this terminal running. Waiting for Sparkle to replace and relaunch the app...', flush=True)
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            if update_confirmed(installed, receipt):
                print('PASS: Sparkle installed build 1.1 and relaunched it from the same location.\n'
                      f'Close the test app; its files can then be deleted: {work}', flush=True)
                return
            time.sleep(1)
        raise SystemExit(f'Update did not complete within {args.timeout}s. Inspect Console.app for Sparkle errors.\nTest files retained: {work}')
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
