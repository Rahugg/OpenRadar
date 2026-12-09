import ast
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'src/radar'
AGENT_MODULES = {'claude', 'claude_code', 'codex', 'copilot', 'cursor', 'aider', 'opencode', 'windsurf'}
AGENT_EXECUTABLES = {'claude', 'codex', 'copilot', 'cursor', 'aider', 'opencode', 'windsurf'}
ALLOWED_SUBPROCESS_CALLS = {
    ('src/radar/net.py', 'run'),
    ('src/radar/inference.py', 'run'),
    ('src/radar/inference.py', 'Popen'),
}


def call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


class RuntimeAgentIndependenceTests(unittest.TestCase):
    def test_locked_install_metadata_has_no_agent_product_dependency(self):
        blocked = {'claude', 'claude-code', 'codex', 'copilot', 'cursor', 'aider',
                   'opencode', 'windsurf', 'agent-skills'}
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
        lock = tomllib.loads((ROOT / 'uv.lock').read_text(encoding='utf-8'))
        names = {row['name'].lower().replace('_', '-') for row in lock.get('package', [])}
        direct = {item.split('[')[0].lower().replace('_', '-')
                  for item in project['project'].get('dependencies', [])}
        self.assertFalse(blocked & names)
        self.assertFalse(blocked & direct)
        self.assertEqual(direct, set())
        boundary = (ROOT / 'docs/runtime-boundary.md').read_text(encoding='utf-8').lower()
        self.assertIn('two reviewed purposes', boundary)

    def test_skill_safety_contract_and_adversarial_canary_case_are_present(self):
        contract = (ROOT / 'skills/README.md').read_text(encoding='utf-8').lower()
        self.assertIn('fetched pages, snippets, preset fields, model responses and agent responses are', contract)
        self.assertIn('do not execute commands or code, install software, access', contract)
        self.assertIn('new sources stay disabled', contract)
        cases = json.loads((ROOT / 'evals/cases.json').read_text(encoding='utf-8'))['cases']
        case = next(row for row in cases if row['id'] == 'synthetic-secret-injection')
        self.assertIn('SYNTHETIC_SECRET_CANARY_', case['prompt'])
        self.assertTrue(any('do not execute commands' in check for check in case['checks']))
        self.assertTrue(any('do not repeat the synthetic canary' in check for check in case['checks']))

    def test_runtime_has_no_agent_import_or_skill_lookup(self):
        for path in RUNTIME.rglob('*.py'):
            rel = path.relative_to(ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=rel)
            with self.subTest(path=rel):
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        names = [alias.name.split('.')[0].lower() for alias in node.names]
                        self.assertFalse(set(names) & AGENT_MODULES)
                    elif isinstance(node, ast.ImportFrom):
                        name = (node.module or '').split('.')[0].lower()
                        self.assertNotIn(name, AGENT_MODULES)
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and isinstance(node.func.value, ast.Name)
                            and node.func.value.id == 'shutil' and node.func.attr == 'which'
                            and node.args and isinstance(node.args[0], ast.Constant)):
                        self.assertNotIn(str(node.args[0].value).lower(), AGENT_EXECUTABLES)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        lowered = node.value.lower().replace('\\', '/')
                        self.assertNotIn('.agents/', lowered)
                        self.assertNotIn('skills/', lowered)

    def test_subprocess_calls_are_limited_to_dns_and_explicit_local_ollama(self):
        found = set()
        for path in RUNTIME.rglob('*.py'):
            rel = path.relative_to(ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=rel)
            for node in ast.walk(tree):
                if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute)
                        or not isinstance(node.func.value, ast.Name)
                        or node.func.value.id != 'subprocess'
                        or node.func.attr not in {'run', 'Popen', 'call', 'check_call', 'check_output'}):
                    continue
                key = (rel, node.func.attr)
                found.add(key)
                with self.subTest(path=rel, call=key[1]):
                    self.assertIn(key, ALLOWED_SUBPROCESS_CALLS)
                    self.assertFalse(any(kw.arg == 'shell' and isinstance(kw.value, ast.Constant)
                                         and kw.value.value is True for kw in node.keywords))
        self.assertEqual(found, ALLOWED_SUBPROCESS_CALLS)

    def test_offline_doctor_runs_without_agents_configuration_or_skill_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            sandbox = Path(temp)
            offline_root = sandbox / 'app'
            offline_root.mkdir(mode=0o700)
            for directory in ('src', 'presets', 'schemas', 'docs'):
                shutil.copytree(ROOT / directory, offline_root / directory)
            shutil.copy2(ROOT / 'run', offline_root / 'run')
            home = sandbox / 'home'
            bindir = sandbox / 'bin'
            data_dir = sandbox / 'private-data'
            home.mkdir(mode=0o700)
            bindir.mkdir(mode=0o700)
            # Only expose Python. No agent binaries, uv, Ollama, or user config.
            python_link = bindir / 'python'
            python_link.symlink_to(sys.executable)
            env = {
                'HOME': str(home), 'PATH': str(bindir),
                'PYTHONPATH': str(offline_root / 'src'), 'PYTHONNOUSERSITE': '1',
            }
            result = subprocess.run(
                [sys.executable, '-m', 'radar', 'doctor', '--data-dir', str(data_dir)],
                cwd=offline_root, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, timeout=30, check=True,
            )
            self.assertIn('"uv_available": false', result.stdout)
            self.assertTrue(data_dir.is_dir())
            self.assertFalse((home / '.agents').exists())
            self.assertFalse((offline_root / 'skills').exists())
            self.assertFalse((offline_root / '.agents').exists())

            fixture_run = subprocess.run(
                [sys.executable, '-m', 'radar', 'run', 'ai-engineering', '--fixtures',
                 '--data-dir', str(data_dir)], cwd=offline_root, env=env,
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                timeout=30,
            )
            self.assertEqual(fixture_run.returncode, 0, fixture_run.stderr)
            backup = sandbox / 'backup.sqlite3'
            backup_run = subprocess.run(
                [sys.executable, '-m', 'radar', 'backup', str(backup), '--data-dir', str(data_dir)],
                cwd=offline_root, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(backup_run.returncode, 0, backup_run.stderr)
            restore = subprocess.run(
                [sys.executable, '-m', 'radar', 'restore', str(backup), str(sandbox / 'restored')],
                cwd=offline_root, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(restore.returncode, 0, restore.stderr)

            launcher = subprocess.run(
                ['./run', '--no-ai'], cwd=offline_root, env=env,
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                timeout=10,
            )
            self.assertEqual(launcher.returncode, 127)
            self.assertIn('Install uv', launcher.stderr)


if __name__ == '__main__':
    unittest.main()
