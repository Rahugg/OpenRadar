import contextlib
import io
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.governor import Deferred, Governor, RunLock
from radar.cli import main


class GovernorTests(unittest.TestCase):
    def test_two_processes_share_one_daily_reservation(self):
        script = '''
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from radar.governor import Governor, Deferred
with Governor(Path(sys.argv[2]), now=lambda: 100000, jitter=lambda: 0, day_limit=1) as g:
    print('ready', flush=True)
    sys.stdin.read(1)
    try:
        g.reserve(sys.argv[3], sys.argv[3])
        print('reserved')
    except Deferred:
        print('deferred')
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'b.sqlite3'
            with Governor(path):
                pass
            procs = [subprocess.Popen([sys.executable, '-c', script, str(Path(__file__).resolve().parents[1] / 'src'), str(path), service], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={}) for service in ('github', 'hn')]
            try:
                for proc in procs:
                    self.assertEqual(proc.stdout.readline().strip(), 'ready')
                for proc in procs:
                    proc.stdin.write('x')
                    proc.stdin.flush()
                outcomes = []
                for proc in procs:
                    output, error = proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode, 0, error)
                    outcomes.append(output.strip())
                self.assertEqual(sorted(outcomes), ['deferred', 'reserved'])
                with Governor(path) as g:
                    self.assertEqual(g.con.execute('select count(*) from attempts').fetchone()[0], 1)
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()

    def test_pacing_and_cooldown_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'budget.sqlite3'
            with Governor(path, now=lambda: 100000, jitter=lambda: 0) as g:
                g.reserve('run', 'github')
                with self.assertRaises(Deferred):
                    g.reserve('run', 'github')
                g.cooldown('github', 101000)
            with Governor(path, now=lambda: 100100, jitter=lambda: 0) as g:
                with self.assertRaises(Deferred):
                    g.reserve('other', 'github')

    def test_installation_and_service_budgets_survive_restart_new_runs_and_lowered_limit(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                'radar.governor.SERVICE_BUDGETS',
                {'service-a': (1, None), 'service-b': (10, None), 'service-c': (10, None)}):
            path = Path(tmp) / 'budget.sqlite3'
            now = [100000]
            with Governor(path, now=lambda: now[0], jitter=lambda: 0, day_limit=3) as g:
                g.reserve('first-run', 'service-a')

            now[0] += 7
            # A changed run ID cannot reset the service quota. Lowering the
            # installation limit also cannot erase the earlier reservation.
            with Governor(path, now=lambda: now[0], jitter=lambda: 0, day_limit=2) as g:
                with self.assertRaises(Deferred) as service_limit:
                    g.reserve('second-run', 'service-a')
                self.assertEqual(service_limit.exception.reason, 'service_day_budget')
                g.reserve('second-run', 'service-b')

            now[0] += 7
            with Governor(path, now=lambda: now[0], jitter=lambda: 0, day_limit=2) as g:
                with self.assertRaises(Deferred) as installation_limit:
                    g.reserve('third-run', 'service-c')
                self.assertEqual(installation_limit.exception.reason, 'installation_day_budget')

    def test_clock_rollback_does_not_allow_new_budget_reservation(self):
        now = [100000.0]
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'clock-guard.sqlite3'
            with Governor(db, now=lambda:now[0], jitter=lambda:0, day_limit=2) as governor:
                governor.reserve('first-run', 'service-one')
                now[0] = 99999.0
                with self.assertRaises(Deferred) as caught:
                    governor.reserve('after-clock-rollback', 'service-two')
                self.assertEqual(caught.exception.reason, 'clock_rollback')
                self.assertEqual(governor.con.execute('SELECT count(*) FROM attempts').fetchone()[0], 1)
                now[0] = 100001.0
                governor.reserve('clock-recovered', 'service-two')
                self.assertEqual(governor.con.execute('SELECT count(*) FROM attempts').fetchone()[0], 2)

    def test_run_and_rolling_day_limits_cannot_be_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [100000]
            with Governor(Path(tmp) / 'b.sqlite3', now=lambda: now[0], jitter=lambda: 0, run_limit=2, day_limit=3, service_limit=2) as g:
                g.reserve('one', 'github'); now[0] += 7
                g.reserve('one', 'github'); now[0] += 7
                with self.assertRaises(Deferred):
                    g.reserve('two', 'github')
                with self.assertRaises(Deferred):
                    g.reserve('one', 'hn')
                g.reserve('two', 'hn')
                with self.assertRaises(Deferred):
                    g.reserve('three', 'other')
                now[0] += 86401
                g.reserve('three', 'github')
            with self.assertRaises(ValueError):
                Governor(Path(tmp) / 'c.sqlite3', run_limit=101)

    def test_retry_after_date_and_seconds_never_shorten_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Governor(Path(tmp) / 'b.sqlite3', now=lambda: 0, jitter=lambda: 0) as g:
                g.rate_limited('github', '120')
                g.rate_limited('github', 'invalid')
                g.rate_limited('github', 'Thu, 01 Jan 1970 00:00:01 GMT')
                with self.assertRaises(Deferred):
                    g.reserve('one', 'github')
                self.assertEqual(g.con.execute('select until from cooldowns').fetchone()[0], 3600)

    def test_overlapping_lock_fails_and_release_allows_next_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'run.lock'
            with RunLock(path):
                with self.assertRaises(Deferred), RunLock(path):
                    pass
            with RunLock(path):
                pass

    def test_lock_releases_after_run_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'run.lock'
            with self.assertRaisesRegex(RuntimeError, '^synthetic run failure$'):
                with RunLock(path):
                    raise RuntimeError('synthetic run failure')
            with RunLock(path):
                pass

    def test_lock_rejects_group_readable_file_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / 'shared.lock'
            shared.touch(mode=0o600)
            shared.chmod(0o644)
            with self.assertRaisesRegex(ValueError, '^unsafe lock file$'), RunLock(shared):
                pass

            target = root / 'private-target'
            target.touch(mode=0o600)
            link = root / 'linked.lock'
            link.symlink_to(target)
            with self.assertRaises(OSError), RunLock(link):
                pass
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_lock_rejects_fifo_without_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pipe.lock'
            os.mkfifo(path, 0o600)
            script = '''
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from radar.governor import RunLock
try:
    with RunLock(Path(sys.argv[2])):
        raise SystemExit(2)
except ValueError as exc:
    print(str(exc))
'''
            result = subprocess.run(
                [sys.executable, '-c', script, str(Path(__file__).resolve().parents[1] / 'src'), str(path)],
                capture_output=True, text=True, timeout=3, env={},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'unsafe lock file')

    def test_lock_blocks_an_independent_process(self):
        script = '''
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from radar.governor import RunLock, Deferred
try:
    with RunLock(Path(sys.argv[2])):
        raise SystemExit(3)
except Deferred:
    print('deferred')
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'run.lock'
            with RunLock(path):
                result = subprocess.run([sys.executable, '-c', script, str(Path(__file__).resolve().parents[1] / 'src'), str(path)], capture_output=True, text=True, timeout=10, env={})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'deferred')


class CliTests(unittest.TestCase):
    def test_fixture_run_twice_offline(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            args = ['run', 'ai-engineering', '--fixtures', '--data-dir', tmp]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(args), 0)
                self.assertEqual(main(args), 0)
            self.assertIn('new=4 duplicates=0', out.getvalue())
            self.assertIn('new=0 duplicates=4', out.getvalue())
            self.assertIn('outbound_attempts=0', out.getvalue())

    def test_live_run_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()), patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            self.assertEqual(main(['run', 'ai-engineering', '--data-dir', tmp]), 2)


if __name__ == '__main__':
    unittest.main()
