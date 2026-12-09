"""Fail if synthetic private-file canaries occur in any saved Docker image layer."""

import json
import sys
import tarfile
from pathlib import Path


def find_canaries(archive_path, canaries):
    """Return canary labels found in any regular file of any image layer."""
    if not canaries or any(not label or not marker for label, marker in canaries.items()):
        raise ValueError('at least one labeled, non-empty canary is required')
    markers = {label: marker.encode('utf-8') for label, marker in canaries.items()}
    overlap_size = max(map(len, markers.values())) - 1
    found = set()
    with tarfile.open(archive_path, 'r:*') as image:
        manifest_file = image.extractfile('manifest.json')
        if manifest_file is None:
            raise ValueError('Docker image archive has no manifest.json')
        manifest = json.load(manifest_file)
        layers = [layer for image_entry in manifest for layer in image_entry.get('Layers', [])]
        if not layers:
            raise ValueError('Docker image archive has no layers')
        for layer_name in layers:
            layer_file = image.extractfile(layer_name)
            if layer_file is None:
                raise ValueError(f'Docker image archive is missing layer {layer_name}')
            with tarfile.open(fileobj=layer_file, mode='r:*') as layer:
                for member in layer:
                    if not member.isfile():
                        continue
                    stream = layer.extractfile(member)
                    if stream is None:
                        continue
                    tail = b''
                    with stream:
                        while chunk := stream.read(1024 * 1024):
                            data = tail + chunk
                            for label, marker in markers.items():
                                if marker in data:
                                    found.add(label)
                            tail = data[-overlap_size:] if overlap_size else b''
    return found


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        print('usage: verify_docker_image.py IMAGE.tar LABEL=CANARY [LABEL=CANARY ...]', file=sys.stderr)
        return 2
    archive = Path(args.pop(0))
    canaries = {}
    for item in args:
        label, separator, marker = item.partition('=')
        if not separator or not label or not marker or label in canaries:
            print('invalid or duplicate canary argument', file=sys.stderr)
            return 2
        canaries[label] = marker
    try:
        found = find_canaries(archive, canaries)
    except (OSError, tarfile.TarError, ValueError, json.JSONDecodeError) as exc:
        print(f'cannot inspect Docker image: {exc}', file=sys.stderr)
        return 2
    if found:
        print('Docker image layers contain canaries: ' + ', '.join(sorted(found)), file=sys.stderr)
        return 1
    print(f'Inspected {archive}; no canaries found in any image layer.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
