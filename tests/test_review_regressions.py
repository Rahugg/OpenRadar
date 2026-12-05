import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.cli import main
from radar.governor import Governor, Deferred

ROOT = Path(__file__).resolve().parents[1]


class ReviewRegressions(unittest.TestCase):
    def test_invalid_arguments_do_not_echo_accidental_credentials(self):
        with contextlib.redirect_stderr(io.StringIO()) as error:
            with self.assertRaises(SystemExit) as caught:
                main(['--api-key','SYNTHETIC_CREDENTIAL_CANARY'])
        self.assertEqual(caught.exception.code,2)
        self.assertNotIn('SYNTHETIC_CREDENTIAL_CANARY', error.getvalue())

    def test_interactive_eof_is_sanitized_cancellation(self):
        with patch('sys.stdin.isatty',return_value=True), patch('builtins.input',side_effect=EOFError), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([]),130)
    def test_wrong_shape_coverage_is_a_sanitized_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / 'presets', root / 'presets')
            (root / 'docs').mkdir()
            for value in ([], {}, {'records': []}):
                (root / 'docs/source-access-matrix.json').write_text(json.dumps(value))
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(['coverage', '--root', tmp]), 2)

    def test_zero_or_past_retry_after_does_not_allow_same_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Governor(Path(tmp) / 'g.sqlite3', now=lambda: 100000, jitter=lambda: 0) as g:
                for value in ('0', 'Thu, 01 Jan 1970 00:00:00 GMT'):
                    g.rate_limited('github', value)
                    with self.assertRaises(Deferred):
                        g.reserve('same-run', 'github')

    def test_rollback_clock_does_not_reset_daily_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [100000]
            with Governor(Path(tmp) / 'g.sqlite3', now=lambda: now[0], jitter=lambda: 0) as g:
                g.reserve('one', 'github')
                now[0] = 1
                with self.assertRaises(Deferred):
                    g.reserve('two', 'hn')
