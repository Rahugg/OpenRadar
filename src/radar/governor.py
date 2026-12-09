"""Persistent atomic rolling request reservations and provider cooldowns."""

import fcntl
import math
import os
import random
import stat
import time
from email.utils import parsedate_to_datetime

from radar.core import Store


class Deferred(Exception):
    """Policy says to defer; callers must not turn this into an immediate retry."""

    def __init__(self, message, *, reason=None, next_at=None):
        super().__init__(message)
        self.reason, self.next_at = reason, next_at


# Owner-approved local ceilings, not provider entitlement. Unknown services fail
# back to 20/day. Public GitHub always stays unauthenticated.
SERVICE_BUDGETS = {'github': (120, 30), 'bsky.app': (200, 60), 'hn': (120, None)}


class Governor:
    def __init__(self, path, *, now=time.time, jitter=lambda: random.uniform(0, 2), run_limit=100, day_limit=500, service_limit=None):
        if any(type(value) is not int or not 1 <= value <= ceiling for value, ceiling in ((run_limit, 100), (day_limit, 500))):
            raise ValueError('budgets may only be lowered')
        if service_limit is not None and (type(service_limit) is not int or not 1 <= service_limit <= 20):
            raise ValueError('service override may only lower budgets')
        self.store = Store(path)
        self.con = self.store.con
        self.now, self.jitter = now, jitter
        self.monotonic = time.monotonic
        self.run_limit, self.day_limit, self.service_limit = run_limit, day_limit, service_limit
        with self.con:
            self.con.execute('CREATE TABLE IF NOT EXISTS attempts (run TEXT NOT NULL, service TEXT NOT NULL, at REAL NOT NULL)')
            self.con.execute('CREATE INDEX IF NOT EXISTS attempts_service_time ON attempts(service, at)')
            self.con.execute('CREATE TABLE IF NOT EXISTS run_byte_usage (run TEXT PRIMARY KEY, used INTEGER NOT NULL CHECK(used >= 0))')
            self.con.execute('CREATE TABLE IF NOT EXISTS run_active_time (run TEXT PRIMARY KEY, seconds REAL NOT NULL CHECK(seconds >= 0))')
            self.con.execute('CREATE TABLE IF NOT EXISTS starts (service TEXT PRIMARY KEY, next_start REAL NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS cooldowns (service TEXT PRIMARY KEY, until REAL NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS clock_guard (id INTEGER PRIMARY KEY CHECK(id=1), last_seen REAL NOT NULL)')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.store.__exit__(*args)

    def reserve(self, run, service):
        # Service comes from the reviewed endpoint map, never model output.
        if not run or not service or len(run) > 100 or len(service) > 100:
            raise ValueError('invalid reservation identity')
        now = self.now()
        jitter = self.jitter()
        if not math.isfinite(now) or not 0 <= jitter <= 2:
            raise ValueError('invalid clock/jitter')
        with self.con:
            self.con.execute('BEGIN IMMEDIATE')
            reason, next_at = self.reservation_wait(run, service, now=now)
            if reason:
                raise Deferred(reason, reason=reason, next_at=next_at)
            self.con.execute('INSERT INTO attempts VALUES (?,?,?)', (run, service, now))
            self.con.execute('INSERT INTO clock_guard VALUES (1,?) ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen', (now,))
            self.con.execute('INSERT INTO starts VALUES (?,?) ON CONFLICT(service) DO UPDATE SET next_start=excluded.next_start', (service, now + 5 + jitter))

    def service_budget(self, service):
        daily, hourly = SERVICE_BUDGETS.get(service, (20, None))
        return (min(daily, self.service_limit) if self.service_limit is not None else daily), hourly

    def run_bytes(self, run):
        row = self.con.execute('SELECT used FROM run_byte_usage WHERE run=?', (run,)).fetchone()
        return row[0] if row else 0

    def reserve_run_bytes(self, run, amount, limit):
        """Persist a worst-case response reservation before outbound I/O."""
        if not run or type(amount) is not int or amount < 1 or type(limit) is not int or limit < 1:
            raise ValueError('invalid byte reservation')
        with self.con:
            self.con.execute('BEGIN IMMEDIATE')
            used = self.run_bytes(run)
            if used + amount > limit:
                return False
            self.con.execute(
                'INSERT INTO run_byte_usage VALUES (?,?) ON CONFLICT(run) DO UPDATE SET used=excluded.used',
                (run, used + amount),
            )
            return True

    def settle_run_bytes(self, run, reserved, actual):
        """Replace a request's worst-case reservation with received bytes."""
        if (not run or type(reserved) is not int or reserved < 1 or type(actual) is not int
                or actual < 0):
            raise ValueError('invalid byte settlement')
        with self.con:
            row = self.con.execute('SELECT used FROM run_byte_usage WHERE run=?', (run,)).fetchone()
            if row is None or row[0] < reserved:
                raise ValueError('missing byte reservation')
            self.con.execute('UPDATE run_byte_usage SET used=? WHERE run=?',
                             (row[0] - reserved + actual, run))

    def begin_run(self, run):
        if not run:
            raise ValueError('invalid run identity')
        row = self.con.execute('SELECT seconds FROM run_active_time WHERE run=?', (run,)).fetchone()
        self.run_id = run
        self._active_time_run = run
        self._active_time_base = row[0] if row else 0.0
        self.started = self.monotonic()

    def active_elapsed(self, run):
        row = self.con.execute('SELECT seconds FROM run_active_time WHERE run=?', (run,)).fetchone()
        saved = row[0] if row else 0.0
        if run != getattr(self, '_active_time_run', None):
            return saved
        return max(saved, self._active_time_base + max(0.0, self.monotonic() - self.started))

    def persist_active_time(self, run):
        elapsed = self.active_elapsed(run)
        with self.con:
            row = self.con.execute('SELECT seconds FROM run_active_time WHERE run=?', (run,)).fetchone()
            saved = max(elapsed, row[0] if row else 0.0)
            self.con.execute(
                'INSERT INTO run_active_time VALUES (?,?) ON CONFLICT(run) DO UPDATE SET seconds=excluded.seconds',
                (run, saved),
            )
        if run == getattr(self, '_active_time_run', None):
            self._active_time_base = saved
            self.started = self.monotonic()
        return saved

    def reservation_wait(self, run, service, *, now=None):
        """Read-only estimate; reserve repeats it inside BEGIN IMMEDIATE."""
        now = self.now() if now is None else now
        previous = self.con.execute('SELECT last_seen FROM clock_guard WHERE id=1').fetchone()
        if previous and now < previous[0]:
            return 'clock_rollback', previous[0]
        waits = []
        for table, column, reason in [('cooldowns','until','service_cooldown'), ('starts','next_start','service_pacing')]:
            row = self.con.execute(f'SELECT {column} FROM {table} WHERE service=?',(service,)).fetchone()
            if row and row[0]>now: waits.append((reason,row[0]))
        daily, hourly = self.service_budget(service)
        for reason, window, limit, match, args in [
            ('installation_day_budget',86400,self.day_limit,'',()),
            ('service_day_budget',86400,daily,' AND service=?',(service,)),
            ('service_hour_budget',3600,hourly,' AND service=?',(service,)),
        ]:
            if limit is None: continue
            row = self.con.execute('SELECT at FROM attempts WHERE at>?'+match+' ORDER BY at DESC LIMIT 1 OFFSET ?',
                                   (now-window,*args,limit-1)).fetchone()
            if row: waits.append((reason,row[0]+window))
        if run is not None and self.con.execute('SELECT count(*) FROM attempts WHERE run=?',(run,)).fetchone()[0]>=self.run_limit:
            return 'run_budget', None
        return max(waits,key=lambda row:row[1]) if waits else (None,None)

    def cooldown(self, service, until):
        if not math.isfinite(until):
            raise ValueError('invalid cooldown')
        with self.con:
            self.con.execute('INSERT INTO cooldowns VALUES (?,?) ON CONFLICT(service) DO UPDATE SET until=max(until,excluded.until)', (service, until))

    def rate_limited(self, service, retry_after):
        now = self.now()
        until = now + 3600
        try:
            if isinstance(retry_after, str) and retry_after.isascii() and retry_after.isdigit():
                seconds = int(retry_after)
                if seconds > 31536000:
                    raise ValueError('unbounded retry date')
                until = now + seconds
            else:
                dt = parsedate_to_datetime(retry_after)
                if dt.tzinfo is None:
                    raise ValueError('missing retry timezone')
                until = max(now, dt.timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
        # A response allowing an immediate retry does not override our
        # conservative no-same-run rate-limit policy (runs max 15 minutes).
        self.cooldown(service, max(now + 3600, until))


class RunLock:
    def __init__(self, path):
        self.path = path
        self.fd = None

    def __enter__(self):
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
                raise ValueError('unsafe lock file')
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd)
            self.fd = None
            raise Deferred('another run is active') from None
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise
        return self

    def __exit__(self, *args):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)
        self.fd = None
