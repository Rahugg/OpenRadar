import io
import tempfile
import unittest
import tarfile
from pathlib import Path

from scripts.verify_source_archive import scan_archive


def _archive(path, members):
    with tarfile.open(path, 'w:gz') as archive:
        for name, contents in members.items():
            data = contents.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


class SourceArchivePrivacyTests(unittest.TestCase):
    def test_detects_private_paths_and_canary_content(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'release.tar.gz'
            _archive(archive, {
                'OpenRadar/.env.production': 'environment canary',
                'OpenRadar/docs/public.md': 'token-canary split across archive stream',
            })
            private, found = scan_archive(archive, [('token', 'token-canary')])
            self.assertEqual(private, ['OpenRadar/.env.production'])
            self.assertEqual(found, {'token'})

    def test_detects_private_data_and_model_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'release.tar.gz'
            _archive(archive, {
                'OpenRadar/state.sqlite3': 'database',
                'OpenRadar/models/weights.bin': 'weights',
            })
            private, found = scan_archive(archive)
            self.assertEqual(private, ['OpenRadar/state.sqlite3', 'OpenRadar/models/weights.bin'])
            self.assertEqual(found, set())

    def test_allows_public_source_files(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'release.tar.gz'
            _archive(archive, {'OpenRadar/src/radar.py': 'public source'})
            self.assertEqual(scan_archive(archive), ([], set()))


if __name__ == '__main__':
    unittest.main()
