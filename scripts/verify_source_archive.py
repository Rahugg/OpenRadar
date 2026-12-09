"""Reject private paths and caller-supplied canaries in a source release archive."""

import sys
import tarfile
import posixpath
from pathlib import PurePosixPath


PRIVATE_DIRS = {'private', 'reports', 'models'}


def _is_private_path(name):
    path = PurePosixPath(name)
    parts = [part.lower() for part in path.parts]
    filename = parts[-1] if parts else ''
    return (
        any(part in PRIVATE_DIRS for part in parts)
        or filename == '.env'
        or (filename.startswith('.env.') and filename != '.env.example')
        or filename.endswith(('.sqlite', '.sqlite3', '.db', '.pem', '.key', '.token', '.gguf'))
    )


def _private_link_target(member):
    """Check archive links too, so a public-looking name cannot alias private data."""
    if member.issym():
        target = posixpath.normpath(posixpath.join(posixpath.dirname(member.name), member.linkname))
    elif member.islnk():
        target = posixpath.normpath(member.linkname)
    else:
        return False
    return _is_private_path(target)


def scan_archive(archive_path, canaries=()):
    """Return private member names and canary labels found in regular files."""
    markers = {label: marker.encode('utf-8') for label, marker in canaries}
    if any(not label or not marker for label, marker in canaries):
        raise ValueError('canaries must have non-empty labels and values')
    private_members = []
    found_canaries = set()
    with tarfile.open(archive_path, 'r:*') as archive:
        for member in archive:
            if _is_private_path(member.name) or _private_link_target(member):
                private_members.append(member.name)
            if not member.isfile() or not markers:
                continue
            stream = archive.extractfile(member)
            if stream is None:
                continue
            tail = b''
            overlap = max(map(len, markers.values())) - 1
            with stream:
                while chunk := stream.read(1024 * 1024):
                    data = tail + chunk
                    found_canaries.update(label for label, marker in markers.items() if marker in data)
                    tail = data[-overlap:] if overlap else b''
    return private_members, found_canaries


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print('usage: verify_source_archive.py ARCHIVE [LABEL=CANARY ...]', file=sys.stderr)
        return 2
    archive = args.pop(0)
    canaries = []
    for item in args:
        label, separator, marker = item.partition('=')
        if not separator or not label or not marker or any(existing == label for existing, _ in canaries):
            print('invalid or duplicate canary argument', file=sys.stderr)
            return 2
        canaries.append((label, marker))
    try:
        private, found = scan_archive(archive, canaries)
    except (OSError, tarfile.TarError, ValueError) as exc:
        print(f'cannot inspect source archive: {exc}', file=sys.stderr)
        return 2
    if private or found:
        if private:
            print('source archive contains private paths: ' + ', '.join(sorted(private)), file=sys.stderr)
        if found:
            print('source archive contains canaries: ' + ', '.join(sorted(found)), file=sys.stderr)
        return 1
    print(f'Inspected {archive}; no private paths or supplied canaries found.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
