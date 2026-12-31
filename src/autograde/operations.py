"""Bounded institution health summaries and separately registered lab seats.

Diagnostics deliberately contain no students, source code, paths, cookies,
configuration dumps, authentication keys or arbitrary exception messages.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
import threading
import time
import uuid

from . import backup_health
from .operations_identity import installation_identity
from .operations_interruptions import interrupted_counts
from .platform_service import PlatformAPIError
from .workspace import is_bundle_workspace_key

CLEANUP_MODES = frozenset({'next_start', 'on_exit'})
DEFAULT_CLEANUP_MODE = 'on_exit'
# Tolerate only a small backwards clock adjustment, never treat a distant
# future receipt/backup timestamp as fresh or throttle a device indefinitely.
CLOCK_SKEW_SECONDS = 5
GRADING_SAMPLE_LIMIT = 200
GRADING_DELAY_SECONDS = 300
_WORKSPACE_ENTRIES = 50_000
_WORKSPACE_DEPTH = 24
_WORKSPACE_SECONDS = 1.5
WORKSPACE_CHECK_COOLDOWN = 60


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def age_seconds(value, now):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            return None
        elapsed = (now - parsed).total_seconds()
        return None if elapsed < -CLOCK_SKEW_SECONDS else max(0, int(elapsed))
    except (ValueError, TypeError, OverflowError):
        return None


# Both institution diagnostics and course summaries must use the same stage
# clock. "r" is the request, not the latest grade or its publication.
GRADING_STAGE_START_SQL = """
    CASE r.state
        WHEN 'running' THEN r.updated_at
        WHEN 'queued' THEN COALESCE((
            SELECT requested_at FROM bundle_grading_retries h
            WHERE h.submission_id=r.submission_id ORDER BY h.rowid DESC LIMIT 1
        ), r.received_at)
        ELSE r.received_at
    END
"""


def active_grading_times(db, now):
    """Measure time in the current queue or running attempt, without changing receipts.

    A retry after an interruption starts a new wait for a worker. For that
    job the old receipt is still authoritative for end-to-end latency. As in
    bundle_grading_inputs, the last committed retry wins, even after clock skew.
    Only active jobs are visited. Stream the rows rather than retaining IDs.
    """
    rows = db.execute(f"""
        SELECT state, {GRADING_STAGE_START_SQL}
          FROM bundle_submission_requests r
         WHERE state IN ('received','accepted','queued','running')
        """)
    oldest = {'wait': None, 'running': None}
    missing = {'wait': 0, 'running': 0}
    for state, timestamp in rows:
        phase = 'running' if state == 'running' else 'wait'
        age = age_seconds(timestamp, now)
        if age is None:
            missing[phase] += 1
        elif oldest[phase] is None or age > oldest[phase]:
            oldest[phase] = age
    return dict(oldest_wait_seconds=oldest['wait'], wait_time_unavailable=missing['wait'],
                oldest_running_seconds=oldest['running'], running_time_unavailable=missing['running'])


def recent_grading_latency(db, since, now):
    """Completed submissions only. Never count the instructor's release delay.

    Each side of the merge uses the (state, received_at, submission_id) index.
    Limit before joining or parsing timestamps, even on semester-sized databases.
    Neither per-submission timings nor identifiers enter diagnostics.
    """
    rows = db.execute("""
        WITH recent AS (
            SELECT submission_id, student_id, received_at FROM bundle_submission_requests
             WHERE state='graded' AND received_at>=:since
            UNION ALL
            SELECT submission_id, student_id, received_at FROM bundle_submission_requests
             WHERE state='published' AND received_at>=:since
            ORDER BY received_at DESC, submission_id DESC LIMIT :cap
        )
        SELECT t.accepted_at, g.created_at FROM recent r
        LEFT JOIN bundle_submission_receipts t USING (submission_id, student_id)
        LEFT JOIN bundle_submission_results g USING (submission_id, student_id)
        """, {"since": since, "cap": GRADING_SAMPLE_LIMIT})
    samples = []
    unavailable = 0
    for accepted, graded in rows:
        try:
            start, end = (datetime.fromisoformat(value.replace('Z', '+00:00')) for value in (accepted, graded))
            if not start <= end <= now + timedelta(seconds=CLOCK_SKEW_SECONDS):
                raise ValueError
        except (ValueError, TypeError, AttributeError, OverflowError):
            unavailable += 1
            continue
        samples.append((end - start).total_seconds())
    samples.sort()
    count = len(samples)
    return {'samples': count, 'limit': GRADING_SAMPLE_LIMIT, 'unavailable': unavailable,
            'mean_seconds': round(sum(samples) / count, 2) if count else None,
            'p95_seconds': round(samples[(95 * count - 1) // 100], 2) if count else None}


class SeatRegistry:
    def __init__(self, root, *, read_only=False):
        self._read_only = read_only
        self.path = Path(root) / 'operations.sqlite3'
        if Path(root).is_symlink() or self.path.is_symlink():
            raise ValueError('unsafe operations database')
        marker = Path(root) / '.operations-registry-created'
        if marker.is_symlink():
            raise ValueError('unsafe operations marker')
        if read_only:
            # CLI health checks must not provision, chmod or migrate a registry
            # in a data tree they have been asked only to inspect.
            if not self.path.is_file():
                raise OSError('operations registry unavailable')
            return
        if not self.path.exists():
            if marker.exists():
                raise OSError('operations registry missing; restore it before provisioning')
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        with closing(self._connect()) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS seats (
                seat_id TEXT PRIMARY KEY, label TEXT NOT NULL, token_hash TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1, registered_at TEXT NOT NULL,
                last_seen_at TEXT, report_id TEXT, report_json TEXT);
                CREATE TABLE IF NOT EXISTS seat_reports (
                seat_id TEXT NOT NULL REFERENCES seats(seat_id), report_id TEXT NOT NULL,
                reported_at TEXT NOT NULL, PRIMARY KEY(seat_id,report_id));
                CREATE TABLE IF NOT EXISTS seat_policy_audit (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                seat_id TEXT NOT NULL REFERENCES seats(seat_id), actor TEXT NOT NULL,
                previous_mode TEXT NOT NULL, cleanup_mode TEXT NOT NULL, changed_at TEXT NOT NULL);''')
            # Older registries retain their credentials, reports and revocations.
            # Serialize the additive migration across concurrently starting services.
            with db:
                db.execute('BEGIN IMMEDIATE')
                if 'cleanup_mode' not in {row['name'] for row in db.execute('PRAGMA table_info(seats)')}:
                    db.execute("ALTER TABLE seats ADD COLUMN cleanup_mode TEXT NOT NULL DEFAULT 'on_exit' "
                               "CHECK(cleanup_mode IN ('next_start','on_exit'))")
        self.path.chmod(0o600)
        if not marker.exists():
            try:
                with open(marker, 'x', opener=lambda p,f: os.open(p,f,0o600)) as stream:
                    stream.write('1\n')
            except FileExistsError:
                pass

    def _connect(self):
        mode = 'ro' if self._read_only else 'rw'
        db = sqlite3.connect(self.path.absolute().as_uri() + '?mode=' + mode, uri=True, timeout=2)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def register(self, seat_id, label, *, deliver=None):
        if not isinstance(seat_id, str) or not re.fullmatch('[a-z0-9][a-z0-9_-]{0,63}', seat_id):
            raise ValueError('seat id must be a lowercase identifier of up to 64 characters')
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 100 or any(ord(c) < 32 for c in label):
            raise ValueError('seat label required')
        token = secrets.token_urlsafe(32)
        with closing(self._connect()) as db, db:
            if db.execute('SELECT COUNT(*) FROM seats').fetchone()[0] >= 10000:
                raise ValueError('seat registry limit reached')
            # Older databases keep their original column default and every stored
            # operator choice. New seats use the current policy explicitly.
            db.execute('INSERT INTO seats(seat_id,label,token_hash,registered_at,cleanup_mode) VALUES(?,?,?,?,?)',
                       (seat_id, label.strip(), hashlib.sha256(token.encode()).hexdigest(), now_iso(), DEFAULT_CLEANUP_MODE))
            if deliver is not None:
                deliver({'seat_id': seat_id, 'report_token': token})
        return {'seat_id': seat_id, 'report_token': token}

    def revoke(self, seat_id):
        with closing(self._connect()) as db, db:
            if not db.execute('UPDATE seats SET active=0 WHERE seat_id=?', (seat_id,)).rowcount:
                raise ValueError('unknown seat')
        return {'seat_id': seat_id, 'active': False}

    def rotate(self, seat_id, *, deliver=None):
        token = secrets.token_urlsafe(32)
        with closing(self._connect()) as db, db:
            if not db.execute('UPDATE seats SET token_hash=?,active=1 WHERE seat_id=?',
                              (hashlib.sha256(token.encode()).hexdigest(), seat_id)).rowcount:
                raise ValueError('unknown seat')
            if deliver is not None:
                deliver({'seat_id': seat_id, 'report_token': token})
        return {'seat_id': seat_id, 'report_token': token}

    @staticmethod
    def _authenticate(seat, token):
        if not isinstance(token, str) or not token or len(token) > 128:
            raise PlatformAPIError(401, 'invalid_seat_token', '기기 등록 정보를 확인하세요.')
        supplied = hashlib.sha256(token.encode()).hexdigest()
        if not seat or not seat['active'] or not hmac.compare_digest(seat['token_hash'], supplied):
            raise PlatformAPIError(401, 'invalid_seat_token', '기기 등록 정보를 확인하세요.')

    def policy(self, token, seat_id):
        with closing(self._connect()) as db:
            seat = db.execute('SELECT * FROM seats WHERE seat_id=?', (seat_id,)).fetchone()
        self._authenticate(seat, token)
        return {'schema': 1, 'seat_id': seat_id, 'cleanup_mode': seat['cleanup_mode']}

    def set_policy(self, seat_id, cleanup_mode, *, actor='local_operator'):
        if not isinstance(cleanup_mode, str) or cleanup_mode not in CLEANUP_MODES:
            raise PlatformAPIError(400, 'invalid_seat_policy', '정리 시점은 다음 시작 또는 종료 시점으로 선택하세요.')
        if not isinstance(actor, str) or not actor or len(actor) > 128:
            raise ValueError('invalid policy actor')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            seat = db.execute('SELECT cleanup_mode FROM seats WHERE seat_id=?', (seat_id,)).fetchone()
            if not seat:
                raise PlatformAPIError(404, 'seat_not_found', '등록된 좌석을 확인하세요.')
            db.execute('UPDATE seats SET cleanup_mode=? WHERE seat_id=?', (cleanup_mode, seat_id))
            db.execute('INSERT INTO seat_policy_audit(seat_id,actor,previous_mode,cleanup_mode,changed_at) '
                       'VALUES(?,?,?,?,?)', (seat_id, actor, seat['cleanup_mode'], cleanup_mode, now_iso()))
        return {'schema': 1, 'seat_id': seat_id, 'cleanup_mode': cleanup_mode}

    @staticmethod
    def _validate_report(payload):
        required = {'seat_id', 'report_id', 'ide_version', 'extension_version', 'platform', 'architecture', 'cleanup', 'update'}
        if (not isinstance(payload, dict) or not required <= payload.keys()
                or set(payload) - required - {'package_sha256', 'cleanup_mode'}):
            raise PlatformAPIError(400, 'invalid_seat_report', '기기 상태 보고 형식을 확인하세요.')
        if any(not isinstance(value, str) for value in payload.values()):
            raise PlatformAPIError(400, 'invalid_seat_report', '기기 상태 보고 형식을 확인하세요.')
        try:
            if str(uuid.UUID(payload['report_id'])) != payload['report_id']:
                raise ValueError()
            if not re.fullmatch('[a-z0-9][a-z0-9_-]{0,63}', payload['seat_id']):
                raise ValueError()
            for name in ('ide_version', 'extension_version'):
                if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', payload[name]):
                    raise ValueError()
            if payload['platform'] not in {'darwin', 'win32', 'linux'} or payload['architecture'] not in {'arm64', 'x64'}:
                raise ValueError()
            if payload['cleanup'] not in {'unknown', 'ok', 'failed'} or payload['update'] not in {'unknown', 'current', 'pending', 'failed'}:
                raise ValueError()
            if 'package_sha256' in payload and not re.fullmatch('[0-9a-f]{64}', payload['package_sha256']):
                raise ValueError()
            if 'cleanup_mode' in payload and payload['cleanup_mode'] not in CLEANUP_MODES:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise PlatformAPIError(400, 'invalid_seat_report', '기기 상태 보고 형식을 확인하세요.') from None

    def report(self, token, payload):
        self._validate_report(payload)
        timestamp = now_iso()
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            seat = db.execute('SELECT * FROM seats WHERE seat_id=?', (payload['seat_id'],)).fetchone()
            self._authenticate(seat, token)
            if db.execute('SELECT 1 FROM seat_reports WHERE seat_id=? AND report_id=?', (payload['seat_id'], payload['report_id'])).fetchone():
                return {'accepted': True, 'duplicate': True}
            age = age_seconds(seat['last_seen_at'], datetime.now(timezone.utc))
            if age is not None and age < 2:
                raise PlatformAPIError(429, 'seat_report_rate_limited', '잠시 후 다시 보고하세요.', headers={'Retry-After': '2'})
            db.execute('INSERT INTO seat_reports VALUES(?,?,?)', (payload['seat_id'], payload['report_id'], timestamp))
            db.execute('UPDATE seats SET last_seen_at=?,report_id=?,report_json=? WHERE seat_id=?',
                       (timestamp, payload['report_id'], json.dumps(payload, sort_keys=True), payload['seat_id']))
            # Bounded replay window. Old replays cannot authenticate another seat.
            db.execute('DELETE FROM seat_reports WHERE seat_id=? AND report_id NOT IN '
                       '(SELECT report_id FROM seat_reports WHERE seat_id=? ORDER BY rowid DESC LIMIT 100)',
                       (payload['seat_id'], payload['seat_id']))
        return {'accepted': True, 'duplicate': False, 'server_time': timestamp}

    def list(self, *, now=None):
        now = now or datetime.now(timezone.utc)
        with closing(self._connect()) as db:
            rows = db.execute('SELECT seat_id,label,active,last_seen_at,report_json,cleanup_mode FROM seats ORDER BY label,seat_id').fetchall()
        result = []
        for row in rows:
            payload, report_state = {}, 'unreported'
            raw = row['report_json']
            if raw is not None:
                try:
                    # Retained data may predate validation or come from a damaged
                    # backup. Isolate that seat rather than hide every device.
                    if not isinstance(raw, str) or len(raw) > 8192:
                        raise ValueError('invalid retained report')
                    candidate = json.loads(raw)
                    self._validate_report(candidate)
                    if candidate['seat_id'] != row['seat_id']:
                        raise ValueError('retained report belongs to another seat')
                    payload, report_state = candidate, 'valid'
                except (ValueError, TypeError, RecursionError, PlatformAPIError):
                    report_state = 'invalid'
            timestamp = row['last_seen_at'] if isinstance(row['last_seen_at'], str) else None
            age = age_seconds(timestamp, now)
            if age is None:
                timestamp = None
            presence = 'unreported' if age is None else 'recent' if age < 180 else 'stale'
            reported_mode = payload.get('cleanup_mode')
            # This is a comparison of the device's current-session self-report,
            # never evidence that file cleanup happened or that its result was OK.
            if not row['active']:
                policy_state = 'inactive'
            elif presence != 'recent' or report_state != 'valid':
                policy_state = 'unknown'
            elif payload['platform'] != 'win32':
                policy_state = 'not_applicable'
            elif reported_mode is None:
                policy_state = 'unknown'
            else:
                policy_state = 'matched' if reported_mode == row['cleanup_mode'] else 'pending_restart'
            result.append({'seat_id': row['seat_id'], 'label': row['label'], 'active': bool(row['active']),
                'cleanup_mode': row['cleanup_mode'],
                'reported_cleanup_mode': reported_mode, 'policy_state': policy_state,
                'last_seen_at': timestamp, 'age_seconds': age, 'report_state': report_state,
                'presence': presence,
                **{key: payload.get(key, 'unknown') for key in
                   ('ide_version', 'extension_version', 'platform', 'architecture', 'cleanup', 'update', 'package_sha256')}})
        return result


_HTTP_COUNTERS = ('active', 'limit', 'waiting', 'wait_limit', 'rejected', 'slow', 'completed', 'timeouts')
_LOGIN_COUNTERS = ('succeeded', 'rejected', 'limited', 'auth_busy', 'service_busy', 'failed')


def _login_request_counts(web):
    """Only accept complete, anonymous totals from the web listener."""
    raw = web.get('student_login_requests') if type(web) is dict else None
    if type(raw) is not dict or raw.keys() != set(_LOGIN_COUNTERS):
        return None
    counts = {key: raw[key] for key in _LOGIN_COUNTERS}
    if any(type(value) is not int or not 0 <= value < 2**63 for value in counts.values()):
        return None
    return counts


def attachment_transfer_counts(web):
    """Web attachment writes only. A timeout is already included in interrupted."""
    raw = web.get('attachment_transfers') if type(web) is dict else None
    if type(raw) is not dict or raw.keys() != {'completed', 'interrupted', 'timed_out'}:
        return None
    counts = raw.copy()
    if any(type(v) is not int or not 0 <= v < 2**63 for v in counts.values()):
        return None
    return counts if counts['timed_out'] <= counts['interrupted'] else None


def _submission_request_counts(web):
    """An incomplete optional breakdown must not hide the listener totals."""
    raw = web.get('submission_requests') if type(web) is dict else None
    if type(raw) is not dict:
        return None
    counts = {key: raw.get(key) for key in ('waited', 'expired', 'full', 'busy')}
    if any(type(value) is not int or not 0 <= value < 2**63 for value in counts.values()):
        return None
    return counts if counts['expired'] <= counts['waited'] else None


def _http_overview(provider):
    """Copy only bounded, anonymous listener counters into shareable diagnostics."""
    if provider is None:
        return None
    try:
        raw = provider()
        transport = raw['transport']
        if type(transport) is not str or transport not in {'builtin-pilot', 'uvicorn-asgi'}:
            return None
        report = {'transport': transport}
        for role in ('web', 'api'):
            counters = {key: raw[role][key] for key in _HTTP_COUNTERS}
            if any(type(value) is not int or not 0 <= value < 2**63 for value in counters.values()):
                return None
            if (not counters['limit'] or counters['active'] > counters['limit']
                    or counters['waiting'] > counters['wait_limit']):
                return None
            report[role] = counters
        login_requests = _login_request_counts(raw['web'])
        if login_requests is not None:
            report['web']['student_login_requests'] = login_requests
        transfers = attachment_transfer_counts(raw['web'])
        if transfers is not None:
            report['web']['attachment_transfers'] = transfers
        if transport == 'uvicorn-asgi':
            submission_requests = _submission_request_counts(raw['web'])
            if submission_requests is not None:
                report['web']['submission_requests'] = submission_requests
        return report
    except Exception:
        # Optional instrumentation must never disrupt operations or disclose
        # exception details in the page, CLI or downloadable support file.
        return None


def _grading_slot_snapshot(worker):
    from .operations_readiness import grading_slot_counts

    try:
        slots = getattr(worker, 'grading_slots', None)
        return grading_slot_counts(slots.snapshot()) if slots is not None else None
    except Exception:
        # Optional telemetry must not expose errors or mask worker health.
        return None


def _worker_snapshot(report, workers):
    """Submission concurrency and background service health use different units."""
    from .platform_bundle_worker import BundleSubmissionWorker

    healthy = live = configured = 0
    for worker in workers:
        if isinstance(worker, BundleSubmissionWorker):
            ok, running, size = worker.pool_status()
            healthy += ok
            live += running
            configured += size
            # A single gate is shared across courses and validation. Count it
            # once, outside the database cache, independently of thread health.
            if 'grading_slots' not in report:
                slots = _grading_slot_snapshot(worker)
                if slots is not None:
                    report['grading_slots'] = slots
        else:
            # Includes the instructor's private assignment validation service.
            healthy += getattr(worker, 'healthy', False) is True
    report['workers'] = {'registered': len(workers), 'healthy': healthy}
    if configured:
        report['submission_pool'] = {'configured': configured, 'live': live}
    if not workers or healthy != len(workers):
        report['alerts'].insert(0, 'workers_unavailable')
    report['status'] = 'attention' if report['alerts'] else 'ok'


@contextmanager
def _inspection_directory(name, *, parent=None, device=None, before=None):
    """Open only a service-owned directory. Never open a student's file."""
    if before is None:
        before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (not stat.S_ISDIR(before.st_mode) or before.st_uid != os.geteuid()
            or before.st_mode & 0o022 or (device is not None and before.st_dev != device)):
        raise OSError('unsafe directory')
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent)
    try:
        actual = os.fstat(fd)
        if (not os.path.samestat(before, actual) or actual.st_uid != os.geteuid()
                or actual.st_mode & 0o022):
            raise OSError('directory changed')
        yield fd
    finally:
        os.close(fd)


def _inspect_workspace_copies(root):
    """One bounded observation of published copies, never a deletion estimate."""
    if not hasattr(os, 'geteuid') or not hasattr(os, 'O_NOFOLLOW') or not hasattr(os, 'O_DIRECTORY'):
        raise OSError('directory inspection unavailable')
    expires = time.monotonic() + _WORKSPACE_SECONDS
    folders = size = entries = 0
    partial = False
    owner = os.geteuid()

    class LimitReached(Exception):
        pass

    def visit(fd, depth):
        nonlocal folders, size, entries, partial
        start = os.fstat(fd)
        with os.scandir(fd) as listing:
            for entry in listing:
                entries += 1
                if entries > _WORKSPACE_ENTRIES or time.monotonic() >= expires:
                    raise LimitReached()
                # Exclude staging, lock files, instructor work and unrelated directories.
                if depth == 0 and not is_bundle_workspace_key(entry.name):
                    continue
                try:
                    info = os.stat(entry.name, dir_fd=fd, follow_symlinks=False)
                    if info.st_dev != start.st_dev or info.st_uid != owner:
                        partial = True
                    elif stat.S_ISDIR(info.st_mode):
                        if depth >= _WORKSPACE_DEPTH:
                            partial = True
                            continue
                        with _inspection_directory(entry.name, parent=fd, device=start.st_dev, before=info) as child:
                            if depth == 0:
                                folders += 1
                            visit(child, depth + 1)
                    elif depth and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        size += info.st_size
                    else:
                        partial = True
                except OSError:
                    partial = True
        # Grading and cleanup may have published or removed a copy mid-scan.
        if start.st_mtime_ns != os.fstat(fd).st_mtime_ns:
            partial = True

    with _inspection_directory(root) as root_fd:
        with _inspection_directory('workspaces', parent=root_fd, device=os.fstat(root_fd).st_dev) as fd:
            try:
                visit(fd, 0)
            except LimitReached:
                partial = True
    return {'status': 'partial' if partial else 'complete',
            'folders': folders if folders or not partial else None,
            'logical_bytes': size if size or not partial else None}


class OperationsService:
    def __init__(self, paths, *, workers=(), runtime_configured=False, cache_seconds=15, readiness=None,
                 read_only_seats=False):
        from .operations_readiness import ClassroomReadiness
        self.paths = paths
        # Bind the hint to this service lifetime. A poll must never scan deployment files.
        self._installation = installation_identity(paths.root)
        self.workers = workers
        self.runtime_configured = runtime_configured
        self.readiness = readiness if readiness is not None else ClassroomReadiness()
        self._backup_monitor = backup_health.SubmissionMonitor()
        self.http_overview = None
        try:
            self.seats = SeatRegistry(paths.root, read_only=read_only_seats)
        except (OSError, sqlite3.Error, ValueError):
            self.seats = None
        self.cache_seconds = cache_seconds
        self._lock = threading.Lock()
        self._cached = None
        self._cached_at = 0.0
        self._workspace_lock = threading.Lock()
        self._workspace_check = {'status': 'not_checked', 'checked_at': None, 'folders': None, 'logical_bytes': None}
        self._workspace_next_check = 0.0

    def course_signal(self):
        """Never read seats, course data, backups or disk health on a lesson page."""
        live = {'alerts': []}
        _worker_snapshot(live, tuple(self.workers))
        return self.readiness.course_signal(live)

    def _observe(self, *, force):
        with self._lock:
            if not force and self._cached is not None and time.monotonic() - self._cached_at < self.cache_seconds:
                result = json.loads(json.dumps(self._cached))
            else:
                # A failed forced refresh must not leave a previous pass in the cache.
                self._cached = None
                result = self.readiness.observe_submissions(self._read)
                self._cached = result
                self._cached_at = time.monotonic()
                result = json.loads(json.dumps(result))
        # Worker liveness must not remain green throughout the database TTL.
        result['installation'] = self._installation.copy()
        _worker_snapshot(result, tuple(self.workers))
        return result

    def snapshot(self, *, force=False):
        result = self._observe(force=force)
        # Read cached network observations outside the operations lock; page
        # views and diagnostic downloads never initiate outbound requests.
        result['readiness'] = self.readiness.snapshot(result)
        # Read in-process counters only after releasing the database cache
        # lock. A refresh should reflect a burst even within the cache TTL.
        listeners = _http_overview(self.http_overview)
        if listeners is not None:
            result['http'] = listeners
        # GETs, polling and diagnostic downloads only copy aggregate counters.
        with self._workspace_lock:
            result['workspace_check'] = self._workspace_check.copy()
        return result

    def check_workspace_copies(self):
        """An explicit admin action. Never hold a service lock across filesystem I/O."""
        with self._workspace_lock:
            if self._workspace_check['status'] == 'running' or time.monotonic() < self._workspace_next_check:
                return False
            self._workspace_check = {'status': 'running', 'checked_at': None, 'folders': None, 'logical_bytes': None}
        try:
            measurement = _inspect_workspace_copies(self.paths.root)
        except Exception:
            # Optional diagnostics must not expose directory names or OS errors.
            measurement = {'status': 'unavailable', 'folders': None, 'logical_bytes': None}
        with self._workspace_lock:
            self._workspace_check = {**measurement, 'checked_at': now_iso()}
            self._workspace_next_check = time.monotonic() + WORKSPACE_CHECK_COOLDOWN
        return True

    def check_readiness(self, *, with_python=False):
        # Capture current worker and backup observations once after the probes,
        # even if the administrator leaves the page before the first poll.
        with self._lock:
            started = self.readiness.start(with_python=with_python, read_local=lambda: self._observe(force=True))
            if started:
                self._cached = None
            return started

    def get_seat_policy(self, token, seat_id):
        try:
            if self.seats is None:
                raise OSError('registry unavailable')
            return self.seats.policy(token, seat_id)
        except (OSError, sqlite3.Error):
            raise PlatformAPIError(503, 'seat_registry_unavailable', '기기 상태 저장소를 확인하세요. 잠시 후 다시 시도하세요.',
                                   headers={'Retry-After': '2'}) from None

    def report_seat_status(self, token, payload):
        try:
            if self.seats is None:
                raise OSError('registry unavailable')
            # Use the same lock order as snapshot/policy updates: service lock,
            # then a bounded SQLite operation. Never call snapshot while locked.
            with self._lock:
                result = self.seats.report(token, payload)
                self._cached = None
            return result
        except (OSError, sqlite3.Error):
            raise PlatformAPIError(503, 'seat_registry_unavailable', '기기 상태 저장소를 확인하세요. 잠시 후 다시 시도하세요.',
                                   headers={'Retry-After': '2'}) from None

    def set_seat_policy(self, seat_id, cleanup_mode, *, actor):
        try:
            if self.seats is None:
                raise OSError('registry unavailable')
            with self._lock:
                result = self.seats.set_policy(seat_id, cleanup_mode, actor=actor)
                self._cached = None
            return result
        except (OSError, sqlite3.Error):
            raise PlatformAPIError(503, 'seat_registry_unavailable', '기기 상태 저장소를 확인하세요. 잠시 후 다시 시도하세요.',
                                   headers={'Retry-After': '2'}) from None

    def _read(self):
        now = datetime.now(timezone.utc)
        report = {'schema': 'autograde-operations-v1', 'observed_at': now_iso(), 'alerts': [],
                  'runtime': 'configured-unverified' if self.runtime_configured else 'not-configured'}
        try:
            disk = shutil.disk_usage(self.paths.root)
            if not (type(disk.total) is int and type(disk.free) is int
                    and 0 < disk.total < 2**63 and 0 <= disk.free <= disk.total):
                raise OSError('unavailable storage measurement')
            report['storage'] = {'free_bytes': disk.free, 'total_bytes': disk.total,
                                 'free_percent': disk.free * 1000 // disk.total / 10}
            if disk.free < 1024 ** 3 or disk.free * 10 < disk.total:
                report['alerts'].append('storage_low')
        except OSError:
            report['storage'] = None
            report['alerts'].append('storage_unknown')
        try:
            if self.paths.database.is_symlink():
                raise OSError('unsafe database')
            with closing(sqlite3.connect(self.paths.database.as_uri() + '?mode=ro', uri=True, timeout=.25)) as db:
                # Abort expensive scans rather than competing with submissions indefinitely.
                deadline = time.monotonic() + 2
                db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
                # SELECT alone does not pin a snapshot across statements. Read
                # active attempts, totals, latency and closures at one WAL cut.
                db.execute('PRAGMA trusted_schema=OFF')
                before = self._backup_monitor.snapshot_key(self.paths.root)
                db.execute('BEGIN')
                states = dict(db.execute('SELECT state,COUNT(*) FROM bundle_submission_requests GROUP BY state'))
                active = active_grading_times(db, now)
                interruptions = interrupted_counts(db, states)
                since = (now - timedelta(hours=24)).isoformat().replace('+00:00', 'Z')
                count, failures, finished, unpublished, avg_seconds = db.execute('''SELECT COUNT(*),
                    COALESCE(SUM(state IN ('infra_failed','assessment_failed')),0),
                    COALESCE(SUM(state IN ('graded','published')),0),
                    COALESCE(SUM(state='graded'),0),
                    AVG(CASE WHEN state IN ('graded','published') THEN MAX(0,(julianday(updated_at)-julianday(received_at))*86400) END)
                    FROM bundle_submission_requests WHERE received_at>=?''', (since,)).fetchone()
                report['grading'] = {'states': states, 'queued': sum(states.get(key, 0) for key in ('received','accepted','queued')),
                    'running': states.get('running', 0), 'interruptions': interruptions, **active,
                    'received_24h': count, 'failed_24h': failures, 'completed_24h': finished,
                    'graded_unpublished_24h': unpublished,
                    'receipt_to_graded_24h': recent_grading_latency(db, since, now),
                    'failure_rate_24h': round(failures / (finished + failures), 4) if finished + failures else None,
                    'mean_receipt_to_current_completed_state_seconds': round(avg_seconds, 1) if avg_seconds is not None else None}
                if (active['oldest_wait_seconds'] or 0) > GRADING_DELAY_SECONDS:
                    report['alerts'].append('queue_wait_high')
                if (active['oldest_running_seconds'] or 0) > GRADING_DELAY_SECONDS:
                    report['alerts'].append('grading_running_long')
                if active['wait_time_unavailable'] or active['running_time_unavailable']:
                    report['alerts'].append('grading_time_unknown')
                if interruptions['total']:
                    report['alerts'].append('grading_interrupted')
                if failures:
                    report['alerts'].append('grading_failures')
                report['database'] = 'readable'
                # Compare committed closures, including WAL changes, on the same bounded connection.
                backup = backup_health.observe(self.paths.root, db, now,
                                               monitor=self._backup_monitor, before=before)
        except (OSError, sqlite3.Error):
            report['grading'] = None
            report['database'] = 'unavailable'
            report['alerts'].append('database_unavailable')
            backup = backup_health.observe(self.paths.root, None, now)
        report['backup'] = backup
        if not backup_health.recent(backup):
            report['alerts'].append('backup_attention')
        try:
            if self.seats is None:
                raise OSError('registry unavailable')
            report['seats'] = self.seats.list(now=now)
        except (OSError, sqlite3.Error, ValueError, TypeError):
            report['seats'] = []
            report['alerts'].append('seat_registry_unavailable')
        active_seats = [seat for seat in report['seats'] if seat['active']]
        if any(s['presence'] != 'recent' or s['report_state'] != 'valid' for s in active_seats):
            report['alerts'].append('seat_reporting_attention')
        if any(s['presence'] == 'recent' and s['report_state'] == 'valid'
               and (s['cleanup'] == 'unknown' or s['update'] == 'unknown') for s in active_seats):
            report['alerts'].append('seat_state_unknown')
        if any(s['cleanup'] == 'failed' or s['update'] == 'failed' for s in active_seats):
            report['alerts'].append('seat_attention')
        if any(s['policy_state'] == 'pending_restart' for s in active_seats):
            report['alerts'].append('seat_policy_pending')
        return report

    def diagnostics(self):
        report = self.snapshot()
        # Institution seat labels/IDs are excluded from shareable support data.
        seats = report.pop('seats')
        report['seat_counts'] = {status: sum(s['presence'] == status for s in seats)
                                 for status in ('recent', 'stale', 'unreported')}
        report['diagnostic_id'] = secrets.token_hex(16)
        return report
