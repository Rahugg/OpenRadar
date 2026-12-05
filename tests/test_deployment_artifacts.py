import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PINNED_IMAGE = re.compile(r'\S+@sha256:[0-9a-f]{64}')


class DeploymentArtifactTests(unittest.TestCase):
    def test_all_dockerfile_and_compose_image_references_pin_digests(self):
        dockerfile = (ROOT / 'Dockerfile').read_text()
        compose = (ROOT / 'compose.yaml').read_text()

        syntax = re.search(r'^# syntax=(\S+)$', dockerfile, re.MULTILINE)
        stages = re.findall(r'^FROM\s+(?:--platform=\S+\s+)?(\S+)', dockerfile, re.MULTILINE)
        compose_images = re.findall(r'^\s+image:\s+(\S+)', compose, re.MULTILINE)
        references = ([syntax.group(1)] if syntax else []) + stages + compose_images

        self.assertIsNotNone(syntax)
        self.assertTrue(stages)
        self.assertTrue(compose_images)
        self.assertTrue(all(PINNED_IMAGE.fullmatch(reference) for reference in references))
        python_images = [reference for reference in stages if reference.startswith('python:')]
        self.assertGreaterEqual(len(python_images), 2)
        self.assertEqual(len(set(python_images)), 1)


if __name__ == '__main__':
    unittest.main()
