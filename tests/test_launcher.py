"""Native launcher contract tests; uv is replaced with a local fake."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'run'


class LauncherTests(unittest.TestCase):
    def tools_dir(self, root):
        tools = root / 'bin'
        tools.mkdir()
        dirname = shutil.which('dirname')
        if dirname:
            (tools / 'dirname').symlink_to(dirname)
        return tools

    def test_missing_uv_fails_before_application_start(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = self.tools_dir(Path(temp))
            result = subprocess.run(['/bin/sh', str(RUN)], env={
                'PATH': str(tools), 'HOME': temp, 'LC_ALL': 'C',
            }, capture_output=True, text=True, check=False)

        self.assertEqual(result.returncode, 127)
        self.assertIn('Install uv', result.stderr)

    def test_locked_dependency_sync_failure_stops_before_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); tools = self.tools_dir(root)
            log = root / 'uv.log'
            fake_uv = tools / 'uv'
            fake_uv.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$*" >> "$FAKE_UV_LOG"\n'
                'exit 31\n'
            )
            fake_uv.chmod(0o700)
            result = subprocess.run(['/bin/sh', str(RUN), '--no-ai'], env={
                'PATH': str(tools), 'HOME': temp, 'LC_ALL': 'C',
                'FAKE_UV_LOG': str(log),
            }, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 31)
            self.assertEqual(log.read_text().splitlines(), [
                'sync --locked --no-install-project --no-dev',
            ])

    def test_launcher_runs_app_only_after_locked_sync_and_forwards_flags(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); tools = self.tools_dir(root)
            log = root / 'uv.log'
            fake_uv = tools / 'uv'
            fake_uv.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$*" >> "$FAKE_UV_LOG"\n'
                'if [ "$1" = sync ]; then exit 0; fi\n'
                'if [ "$1" = run ]; then printf "PYTHONPATH=%s\\nPYTHONNOUSERSITE=%s\\n" "$PYTHONPATH" "$PYTHONNOUSERSITE" >> "$FAKE_UV_LOG"; exit 37; fi\n'
                'exit 99\n'
            )
            fake_uv.chmod(0o700)
            result = subprocess.run(['/bin/sh', str(RUN), '--no-ai', '--max-polls', '1'], env={
                'PATH': str(tools), 'HOME': temp, 'LC_ALL': 'C',
                'FAKE_UV_LOG': str(log),
            }, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 37)
            self.assertEqual(log.read_text().splitlines(), [
                'sync --locked --no-install-project --no-dev',
                'run --locked --no-sync --no-dev python -m radar start --no-ai --max-polls 1',
                f'PYTHONPATH={ROOT}/src',
                'PYTHONNOUSERSITE=1',
            ])


if __name__ == '__main__':
    unittest.main()
