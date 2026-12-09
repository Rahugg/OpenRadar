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

    def test_compose_bot_is_opt_in_and_uses_bounded_failure_restarts(self):
        compose = (ROOT / 'compose.yaml').read_text()
        bot = compose.split('  bot:\n', 1)[1].split('\n  ollama:\n', 1)[0]

        self.assertIn('profiles: [telegram]', bot)
        self.assertIn('command: ["bot"]', bot)
        self.assertIn('restart: "on-failure:3"', bot)
        self.assertIn('stop_grace_period: 40s', bot)
        self.assertIn('radar_data:/data', compose)

        docs = (ROOT / 'docs/docker.md').read_text()
        self.assertIn('at most three automatic restart attempts', docs)
        self.assertIn('Restart with `docker compose up -d bot` after host reboot', docs)


    def test_official_deployment_research_records_dates_and_scope_limits(self):
        docker = (ROOT / 'docs/docker.md').read_text()
        self.assertIn('## Official deployment research', docker)
        self.assertIn('Research checked on 2026-12-09', docker)
        self.assertIn('did not display a publication or last-updated date', docker)
        for source in (
            'https://docs.docker.com/engine/security/rootless/',
            'https://docs.docker.com/compose/',
            'https://docs.docker.com/reference/compose-file/services/',
            'https://docs.docker.com/compose/how-tos/profiles/',
            'https://docs.docker.com/build/building/multi-platform/',
            'https://docs.astral.sh/uv/getting-started/installation/',
            'https://docs.astral.sh/uv/concepts/projects/sync/',
            'https://docs.astral.sh/uv/guides/integration/docker/',
            'https://docs.ollama.com/docker',
        ):
            with self.subTest(source=source):
                self.assertIn(source, docker)
        for limit in ('does not prove runtime enforcement',
                      'does not verify our image layers',
                      'remains experimental'):
            with self.subTest(limit=limit):
                self.assertIn(limit, docker)


if __name__ == '__main__':
    unittest.main()
