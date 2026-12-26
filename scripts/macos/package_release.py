#!/usr/bin/env python3
"""Zip Deimos.app and write the signed appcast its updater reads.

The Sparkle private key (base64, as `generate_keys -x` exports it) is taken from
SPARKLE_PRIVATE_KEY. `--public-key` prints the matching key build_app.py needs.
"""
import argparse
import base64
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

SPARKLE_NS = 'http://www.andymatuschak.org/xml-namespaces/sparkle'
RELEASES = 'https://github.com/Deimos-Wizard101/Deimos-Wizard101/releases'


def private_key(encoded):
    seed = base64.b64decode(encoded.strip(), validate=True)
    if len(seed) != 32:
        raise ValueError('SPARKLE_PRIVATE_KEY must decode to 32 bytes')
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_key(key):
    return base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def appcast(version, archive, key):
    data = archive.read_bytes()
    ET.register_namespace('sparkle', SPARKLE_NS)
    rss = ET.Element('rss', version='2.0')
    channel = ET.SubElement(rss, 'channel')
    ET.SubElement(channel, 'title').text = 'Deimos'
    item = ET.SubElement(channel, 'item')
    ET.SubElement(item, 'title').text = f'Deimos {version}'
    ET.SubElement(item, 'link').text = f'{RELEASES}/tag/v{version}'
    ET.SubElement(item, f'{{{SPARKLE_NS}}}version').text = version
    ET.SubElement(item, f'{{{SPARKLE_NS}}}minimumSystemVersion').text = '12.0'
    ET.SubElement(item, 'enclosure', {
        'url': f'{RELEASES}/download/v{version}/{archive.name}',
        f'{{{SPARKLE_NS}}}edSignature': base64.b64encode(key.sign(data)).decode(),
        'length': str(len(data)), 'type': 'application/octet-stream',
    })
    return ET.tostring(rss, encoding='utf-8', xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public-key', action='store_true', help='print the public key and exit')
    parser.add_argument('--app', type=Path)
    parser.add_argument('--version')
    parser.add_argument('--output', type=Path, default=Path('.'))
    args = parser.parse_args()
    key = private_key(os.environ['SPARKLE_PRIVATE_KEY'])
    if args.public_key:
        print(public_key(key))
        return
    args.output.mkdir(parents=True, exist_ok=True)
    archive = args.output / f'Deimos-{args.version}-macos-arm64.zip'
    # ditto keeps the symlinks and signatures a plain zip would lose.
    subprocess.run(['/usr/bin/ditto', '-c', '-k', '--sequesterRsrc', '--keepParent',
                    str(args.app), str(archive)], check=True)
    (args.output / 'appcast.xml').write_bytes(appcast(args.version, archive, key))
    print(f'Packaged {archive}')


if __name__ == '__main__':
    main()
