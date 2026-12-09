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

    def test_build_context_private_canaries_are_ignored_and_copy_sources_are_allowlisted(self):
        dockerfile = (ROOT / 'Dockerfile').read_text()
        ignore = (ROOT / '.dockerignore').read_text().splitlines()
        ignored_patterns = {line.strip() for line in ignore if line.strip() and not line.lstrip().startswith('#')}
        for pattern in ('.git', '.env', '.env.*', '*.sqlite3*', '*.db', '*.pem', '*.key',
                        '**/*.token', 'reports/', 'private/', 'models/', '*.gguf'):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, ignored_patterns)

        canary_patterns = {
            '.env': '.env', '.env.production': '.env.*', 'radar.sqlite3': '*.sqlite3*',
            'user.db': '*.db', 'telegram.token': '**/*.token', 'private/report.md': 'private/',
            'reports/report.md': 'reports/', 'models/model.gguf': 'models/',
            'weights.gguf': '*.gguf', 'identity.pem': '*.pem', 'credential.key': '*.key',
        }
        for canary, pattern in canary_patterns.items():
            with self.subTest(canary=canary):
                self.assertIn(pattern, ignored_patterns)

        copy_sources = []
        for line in dockerfile.splitlines():
            if not line.startswith('COPY '):
                continue
            tokens = [token for token in line.split()[1:] if not token.startswith('--')]
            self.assertGreaterEqual(len(tokens), 2, line)
            if '--from=' not in line:
                copy_sources.extend(tokens[:-1])
        self.assertTrue(copy_sources)
        self.assertNotIn('.', copy_sources)
        self.assertTrue(all(source in {'pyproject.toml', 'uv.lock', 'README.md', 'LICENSE',
                                       'src', 'presets', 'schemas', 'docs/source-access-matrix.json'}
                            for source in copy_sources))

    def test_compose_runtime_has_no_privileged_host_or_docker_socket_access(self):
        compose = (ROOT / 'compose.yaml').read_text()
        self.assertNotRegex(compose, r'(?m)^\s*privileged:\s*true\s*$')
        self.assertNotRegex(compose, r'(?m)^\s*network_mode:\s*["\']?host\b')
        self.assertNotIn('/var/run/docker.sock', compose)
        self.assertNotRegex(compose, r'(?m)^\s*ports:\s*$')
        for setting in ('read_only: true', 'cap_drop:', 'no-new-privileges:true',
                        'mem_limit:', 'cpus:', 'tmpfs:', 'user: "10001:10001"',
                        'radar_data:/data'):
            with self.subTest(setting=setting):
                self.assertIn(setting, compose)


if __name__ == '__main__':
    unittest.main()
