import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.verify_docker_image import find_canaries


def _image_archive(path, layer_files):
    layer_data = io.BytesIO()
    with tarfile.open(fileobj=layer_data, mode='w') as layer:
        for name, contents in layer_files.items():
            data = contents.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            layer.addfile(info, io.BytesIO(data))
    layer_data.seek(0)
    with tarfile.open(path, mode='w') as image:
        manifest = json.dumps([{'Config': 'config.json', 'RepoTags': ['test:ci'], 'Layers': ['layer.tar']}]).encode()
        info = tarfile.TarInfo('manifest.json')
        info.size = len(manifest)
        image.addfile(info, io.BytesIO(manifest))
        info = tarfile.TarInfo('layer.tar')
        info.size = len(layer_data.getvalue())
        image.addfile(info, layer_data)


class DockerImageCanaryTests(unittest.TestCase):
    def test_detects_canary_in_a_layer_file(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'image.tar'
            _image_archive(archive, {'app/.env': 'unique-env-canary'})
            self.assertEqual(find_canaries(archive, {'env': 'unique-env-canary'}), {'env'})

    def test_scans_across_streaming_chunk_boundary(self):
        marker = 'boundary-canary'
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'image.tar'
            _image_archive(archive, {'large.bin': ('a' * (1024 * 1024 - 4)) + marker})
            self.assertEqual(find_canaries(archive, {'model': marker}), {'model'})

    def test_ignores_images_without_canaries(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'image.tar'
            _image_archive(archive, {'app/main.py': 'ordinary application source'})
            self.assertEqual(find_canaries(archive, {'env': 'unique-env-canary'}), set())

    def test_single_byte_canary_is_detected_without_overlap_buffer(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'image.tar'
            _image_archive(archive, {'app/main.py': 'x' * (1024 * 1024) + '!end'})
            self.assertEqual(find_canaries(archive, {'marker': '!'}), {'marker'})


if __name__ == '__main__':
    unittest.main()
