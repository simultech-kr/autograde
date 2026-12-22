"""Bounded institution health summaries and separately registered lab seats.

Diagnostics deliberately contain no students, source code, paths, cookies,
configuration dumps, authentication keys or arbitrary exception messages.
"""
from __future__ import annotations

from contextlib import closing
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
import threading
import time
import uuid

from .platform_service import PlatformAPIError

CLEANUP_MODES = frozenset({'next_start', 'on_exit'})
DEFAULT_CLEANUP_MODE = 'on_exit'
# Tolerate only a small backwards clock adjustment, never treat a distant
# future receipt/backup timestamp as fresh or throttle a device indefinitely.
CLOCK_SKEW_SECONDS = 5
GRADING_SAMPLE_LIMIT = 200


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
    def __init__(self, root):
        self.path = Path(root) / 'operations.sqlite3'
        if Path(root).is_symlink() or self.path.is_symlink():
            raise ValueError('unsafe operations database')
        marker = Path(root) / '.operations-registry-created'
        if marker.is_symlink():
            raise ValueError('unsafe operations marker')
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
        db = sqlite3.connect(self.path.absolute().as_uri() + '?mode=rw', uri=True, timeout=2)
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
        return report
    except Exception:
        # Optional instrumentation must never disrupt operations or disclose
        # exception details in the page, CLI or downloadable support file.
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
        else:
            # Includes the instructor's private assignment validation service.
            healthy += getattr(worker, 'healthy', False) is True
    report['workers'] = {'registered': len(workers), 'healthy': healthy}
    if configured:
        report['submission_pool'] = {'configured': configured, 'live': live}
    if not workers or healthy != len(workers):
        report['alerts'].insert(0, 'workers_unavailable')
    report['status'] = 'attention' if report['alerts'] else 'ok'


class OperationsService:
    def __init__(self, paths, *, workers=(), runtime_configured=False, cache_seconds=15, readiness=None):
        from .operations_readiness import ClassroomReadiness
        self.paths = paths
        self.workers = workers
        self.runtime_configured = runtime_configured
        self.readiness = readiness if readiness is not None else ClassroomReadiness()
        self.http_overview = None
        try:
            self.seats = SeatRegistry(paths.root)
        except (OSError, sqlite3.Error, ValueError):
            self.seats = None
        self.cache_seconds = cache_seconds
        self._lock = threading.Lock()
        self._cached = None
        self._cached_at = 0.0

    def snapshot(self, *, force=False):
        with self._lock:
            if not force and self._cached is not None and time.monotonic() - self._cached_at < self.cache_seconds:
                result = json.loads(json.dumps(self._cached))
            else:
                result = self._read()
                self._cached = result
                self._cached_at = time.monotonic()
                result = json.loads(json.dumps(result))
        # Worker liveness must not remain green throughout the database TTL.
        _worker_snapshot(result, tuple(self.workers))
        # Read cached network observations outside the operations lock; page
        # views and diagnostic downloads never initiate outbound requests.
        result['readiness'] = self.readiness.snapshot(result)
        # Read in-process counters only after releasing the database cache
        # lock. A refresh should reflect a burst even within the cache TTL.
        listeners = _http_overview(self.http_overview)
        if listeners is not None:
            result['http'] = listeners
        return result

    def check_readiness(self, *, with_python=False):
        return self.readiness.start(with_python=with_python)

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
            report['storage'] = {'free_bytes': disk.free, 'total_bytes': disk.total,
                                 'free_percent': round(disk.free / disk.total * 100, 1)}
            if disk.free < 1024 ** 3 or disk.free / disk.total < .1:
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
                states = dict(db.execute('SELECT state,COUNT(*) FROM bundle_submission_requests GROUP BY state'))
                earliest = db.execute("SELECT MIN(received_at) FROM bundle_submission_requests WHERE state IN ('received','accepted','queued')").fetchone()[0]
                since = (now - timedelta(hours=24)).isoformat().replace('+00:00', 'Z')
                count, failures, finished, unpublished, avg_seconds = db.execute('''SELECT COUNT(*),
                    COALESCE(SUM(state IN ('infra_failed','assessment_failed')),0),
                    COALESCE(SUM(state IN ('graded','published')),0),
                    COALESCE(SUM(state='graded'),0),
                    AVG(CASE WHEN state IN ('graded','published') THEN MAX(0,(julianday(updated_at)-julianday(received_at))*86400) END)
                    FROM bundle_submission_requests WHERE received_at>=?''', (since,)).fetchone()
                report['grading'] = {'states': states, 'queued': sum(states.get(key, 0) for key in ('received','accepted','queued')),
                    'running': states.get('running', 0), 'oldest_wait_seconds': age_seconds(earliest, now),
                    'received_24h': count, 'failed_24h': failures, 'completed_24h': finished,
                    'graded_unpublished_24h': unpublished,
                    'receipt_to_graded_24h': recent_grading_latency(db, since, now),
                    'failure_rate_24h': round(failures / (finished + failures), 4) if finished + failures else None,
                    'mean_receipt_to_current_completed_state_seconds': round(avg_seconds, 1) if avg_seconds is not None else None}
                if report['grading']['oldest_wait_seconds'] is not None and report['grading']['oldest_wait_seconds'] > 300:
                    report['alerts'].append('queue_wait_high')
                if failures:
                    report['alerts'].append('grading_failures')
                report['database'] = 'readable'
        except (OSError, sqlite3.Error):
            report['grading'] = None
            report['database'] = 'unavailable'
            report['alerts'].append('database_unavailable')
        backup = {'status': 'unknown', 'last_success_at': None, 'age_seconds': None}
        try:
            path = self.paths.root / '.operations' / 'backup-status.json'
            if path.is_symlink() or path.stat().st_size > 8192:
                raise ValueError()
            raw = json.loads(path.read_text())
            if not isinstance(raw, dict):
                raise ValueError()
            timestamp = raw.get('last_success_at')
            if timestamp is not None and (not isinstance(timestamp, str) or len(timestamp) > 40 or age_seconds(timestamp, now) is None):
                raise ValueError()
            backup = {'status': raw['status'] if raw.get('status') in {'failed','verified'} else 'unknown',
                'last_success_at': raw.get('last_success_at'), 'age_seconds': age_seconds(raw.get('last_success_at'), now)}
            if backup['last_success_at'] is not None and not isinstance(backup['last_success_at'], str):
                raise ValueError()
        except (OSError, ValueError, TypeError):
            pass
        report['backup'] = backup
        if backup['status'] != 'verified' or backup['age_seconds'] is None or backup['age_seconds'] > 36 * 3600:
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
