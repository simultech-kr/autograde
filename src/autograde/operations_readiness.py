"""Explicit, single-flight classroom checks. Viewing a report never probes.

Targets come only from startup configuration. Network observations stay in
memory and contain no response bodies, credentials, addresses or private paths.
This report is not an institution's production acceptance or a restore drill.
"""
from __future__ import annotations

from collections import deque
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import threading
import time
from typing import NamedTuple

from .instructor_submission_downloads import InstructorExportCacheError, InstructorSubmissionDownloads
from . import operations_history as history
from .operations_interruptions import readiness as interruption_readiness
from .operations import GRADING_DELAY_SECONDS
from .operations_probe import probe_health
from .operations_portal import CHECKS as PORTAL_CHECKS
from .operations_portal_view import sanitized, summarize_portal
from .operations_public import describe, observe, public_targets, submission_targets, summarize_public
from .operations_grading_engine import check_grading_engine, check_instructor_image
from .operations_python import exercise_python
from .operations_reasons import public_failures, selected


COOLDOWN_SECONDS = 30
FRESH_SECONDS = 300
_IDE_COVERAGE = ('ide_changed', 'ide_unknown')
_PUBLICATION_COVERAGE = ('publication_changed', 'publication_unknown')
_REPORT_COVERAGE = ('report_changed', 'report_unknown')
_COMPARABLE_BACKUPS = ('current', 'expired', *_IDE_COVERAGE, *_PUBLICATION_COVERAGE, *_REPORT_COVERAGE,
                       'rubric_changed', 'rubric_unknown')


def _utc_now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z')


def _card(key, title, state, summary, *, details=(), actions=(), checked_at=None, reasons=()):
    card = dict(id=key, title=title, state=state, summary=summary,
                details=list(details), actions=list(actions), checked_at=checked_at)
    if codes := selected(key, state, reasons):
        card['reasons'] = codes
    return card


def backup_changes(backup):
    """Describe each lifecycle event separately. A result can predate its release."""
    from .backup_health import MAX_SUBMISSIONS

    unknown = ('unknown', '비교할 수 없음', '새 백업을 검증한 뒤 다시 확인하세요.')
    if backup.get('status') != 'verified' or backup.get('coverage') not in _COMPARABLE_BACKUPS:
        return ('unavailable', '비교할 수 없음', '최근 백업 상태를 먼저 확인하세요.')
    delta = backup.get('submission_delta')
    if not isinstance(delta, dict):
        return unknown
    counts = [delta.get(key) for key in ('receipts', 'results', 'published')]
    if not all(type(n) is int and 0 <= n <= MAX_SUBMISSIONS for n in counts):
        return unknown
    state = 'changed' if any(counts) else 'same'
    if delta.get('status') != state:
        return unknown
    counts_text = '접수 {:,}건 · 채점 {:,}건 · 공개 {:,}건'.format(*counts)
    action = ('채점 종료 후 새 백업 권장' if state == 'changed'
              else '정식 제출 기록에 변화가 없습니다.')
    return state, counts_text, action


def _backup_detail(backup, key, title):
    if (backup.get('status') != 'verified' or backup.get('coverage') not in _COMPARABLE_BACKUPS
            or key not in backup):
        return ''
    state = backup[key]
    label = '변경 없음' if state == 'same' else '변경 있음' if state == 'changed' else '비교 불가'
    return '백업 이후 ' + title + ' · ' + label


def backup_rubric_detail(backup):
    return _backup_detail(backup, 'rubric_changes', '루브릭 기준·평가')


def backup_publication_detail(backup):
    return _backup_detail(backup, 'publication_changes', '성적표·개인 자료·시험지·과제 마감')


def backup_report_detail(backup):
    return _backup_detail(backup, 'report_changes', '실습 보고서 양식·저장 이력')


def backup_ide(backup):
    """Keep both rows in place. Only fixed labels may reach the board or the alert links."""
    from .backup_health import ISSUES

    coverage = backup.get('coverage')
    issue = ISSUES.get(coverage) if isinstance(coverage, str) else None
    comparable = backup.get('status') == 'verified' and coverage in _COMPARABLE_BACKUPS
    changes = backup.get('ide_changes') if comparable else None
    labels = {'same': '변경 없음', 'changed': '변경 있음', 'unknown': '비교 불가'}
    rows, problems = [], []
    for key, title in (('checkpoints', 'IDE 작업 저장본'), ('extensions', 'IDE 확장 등록·승인·철회')):
        state = changes.get(key) if isinstance(changes, dict) else None
        if not comparable or 'ide_changes' not in backup:
            text = '미확인'
        else:
            text = labels.get(state, '비교 불가') if isinstance(state, str) else '비교 불가'
            if state != 'same':
                problems.append(f'{title} {text}')
        rows.append(('백업 이후 ' + title, text))
    if coverage in _IDE_COVERAGE:
        if not comparable:
            issue = None
        elif issue and problems:
            issue = ('백업 이후 ' + ' · '.join(problems), issue[1])
        if issue and (detail := backup_rubric_detail(backup)) and backup.get('rubric_changes') != 'same':
            issue = (issue[0] + ' · ' + detail, issue[1])
    if issue and coverage not in _PUBLICATION_COVERAGE and backup.get('publication_changes') != 'same':
        if detail := backup_publication_detail(backup):
            issue = (issue[0] + ' · ' + detail, issue[1])
    if issue and coverage not in _REPORT_COVERAGE and backup.get('report_changes') != 'same':
        if detail := backup_report_detail(backup):
            issue = (issue[0] + ' · ' + detail, issue[1])
    return rows, issue


def submission_pool_counts(report):
    pool = report.get('submission_pool')
    if isinstance(pool, dict):
        live, configured = pool.get('live'), pool.get('configured')
        if type(live) is int and type(configured) is int and configured > 0 and 0 <= live <= configured:
            return live, configured
    return None


def grading_slot_counts(raw):
    """Only bounded counters may appear in diagnostics and readiness details."""
    if not isinstance(raw, dict):
        return None
    counts = {key: raw.get(key) for key in ('limit', 'in_use', 'waiting')}
    if any(type(value) is not int or not 0 <= value < 2**63 for value in counts.values()):
        return None
    if not counts['limit'] or counts['in_use'] > counts['limit']:
        return None
    return counts


def _submission_health(report):
    """Check live acceptance dependencies, separately from historical failures and lab seats."""
    # Embedded callers can supply worker counters alone. OperationsService always
    # supplies a versioned report, where an absent measurement must block green.
    full = 'schema' in report
    alerts = report.get('alerts')
    if not isinstance(alerts, (list, tuple)):
        alerts = ()
    errors, warnings, actions, details = [], [], [], []
    areas = []  # Fixed, non-identifying categories for the authorized course view.
    database = report.get('database')
    if 'database_unavailable' in alerts or ((full or 'database' in report) and database != 'readable'):
        areas.append('records')
        errors.append('제출 기록 DB를 조회할 수 없습니다.')
        actions.append('서버 로그에서 DB 연결·읽기 권한과 잠금 상태를 확인하세요. 제출 기록을 확인하기 전에는 재제출을 요청하지 마세요.')
    elif database == 'readable':
        details.append('제출 기록 DB 조회 가능')

    storage = report.get('storage')
    free = storage.get('free_bytes') if isinstance(storage, dict) else None
    total = storage.get('total_bytes') if isinstance(storage, dict) else None
    known = type(free) is int and 0 <= free < 2**63 and type(total) is int and 0 < total < 2**63 and free <= total
    if 'storage_low' in alerts or (known and (free < 1024**3 or free * 10 < total)):
        areas.append('storage')
        errors.append('제출물 저장 공간이 부족합니다.')
        actions.append('데이터 저장소에 1 GiB 이상, 전체 용량의 10% 이상 여유를 확보하세요. 제출 원본과 백업은 보존하세요.')
    elif 'storage_unknown' in alerts or (full and not known) or ('storage' in report and not isinstance(storage, dict)):
        areas.append('storage')
        warnings.append('남은 저장 공간을 확인할 수 없습니다.')
        actions.append('데이터 저장소가 연결되어 있는지, 서비스 계정에 접근 권한이 있는지 확인하세요.')
    if known:
        # Rounding 9.99% to 10.0% would contradict the low space warning.
        details.append(f'남은 공간 {free * 100 // 1024**3 / 100:.2f} GiB · 전체의 {free * 1000 // total / 10:.1f}%')

    grading = report.get('grading')
    if not isinstance(grading, dict):
        grading = {}

    def counter(value):
        return type(value) is int and 0 <= value < 2**63

    wait = grading.get('oldest_wait_seconds')
    running = grading.get('oldest_running_seconds')
    if 'queue_wait_high' in alerts or (counter(wait) and wait > GRADING_DELAY_SECONDS):
        areas.append('delay')
        warnings.append('5분 넘게 채점을 기다리는 제출물이 있습니다.')
        actions.append('채점 대기 건수와 작업자 로그를 함께 확인하세요. 접수된 제출물은 다시 제출할 필요가 없습니다.')
    if 'grading_running_long' in alerts or (counter(running) and running > GRADING_DELAY_SECONDS):
        areas.append('delay')
        warnings.append('5분 넘게 채점 중인 제출물이 있습니다.')
        actions.append('과제의 실행 제한 시간과 작업자 로그를 확인하세요. 채점 중인 답안을 다시 제출하거나 작업 사본을 삭제하지 마세요.')
    uncertain = []
    for name, label, duration, missing in (
        ('queued', '채점 대기', wait, grading.get('wait_time_unavailable', 0)),
        ('running', '채점 진행', running, grading.get('running_time_unavailable', 0)),
    ):
        count = grading.get(name)
        if not counter(count):
            if database == 'readable' and (full or name in grading):
                uncertain.append(label)
            continue
        if not count:
            details.append(label + ' 없음')
            if not counter(missing) or missing or duration is not None:
                uncertain.append(label)
            continue
        measured = counter(missing) and missing < count and counter(duration)
        if not measured or missing:
            uncertain.append(label)
        timing = f'최장 {duration}초' if measured else '시간 미확인'
        if measured and missing:
            timing = f'측정한 {count - missing}건 중 ' + timing
        details.append(f'{label} {count}건 · {timing}')
    if uncertain or 'grading_time_unknown' in alerts:
        areas.append('timing')
        label = '와 '.join(f'{name} 상태' for name in uncertain)
        warnings.append(f'{label}를 확인할 수 없습니다.' if label else '일부 채점 시각을 확인할 수 없습니다.')
        actions.append('접수·복구·채점 시작 시각과 서버 시계를 확인하고 운영 현황을 다시 점검하세요.')
    return errors, warnings, actions, details, tuple(dict.fromkeys(areas))


class CourseSignal(NamedTuple):
    state: str
    checked_at: str | None = None
    issues: tuple[str, ...] = ()
    fresh_for_ms: int = 0


class ClassroomReadiness:
    def __init__(self, *, public_api_url=None, public_web_url=None, next_port=18082,
                 probe=probe_health, clock=time.monotonic, now=_utc_now, grading_runtime=None,
                 export_cache=None, portal_probe=None):
        if type(next_port) is not int or not 1 <= next_port <= 65535:
            raise ValueError('next_web_port must be a valid port')
        if grading_runtime not in {None, 'pilot-local', 'docker', 'podman'}:
            raise ValueError('unsupported grading runtime')
        self.grading_runtime = grading_runtime
        self._validation = None
        self._export_cache = export_cache
        self.next_port = next_port
        self._configured = bool(public_api_url and public_web_url)
        # Embedded API-only services have no web application. The portal
        # launcher supplies the full check with its two immutable origins.
        self._portal_probe = portal_probe
        self._origins = public_web_url, public_api_url
        self._targets = (
            ('local_next', f'http://127.0.0.1:{next_port}/app/healthz', 'next'),
            *public_targets(public_web_url, public_api_url),
            *submission_targets(public_api_url),
        )
        self._probe, self._clock, self._now = probe, clock, now
        self._lock = threading.Lock()
        self._checking = False
        self._attempted = self._completed = None
        self._submission_sample = None
        self._checked_at = None
        self._results = None
        self._python_failed = False
        self._with_python = False
        self._history = deque(maxlen=history.LIMIT)

    def recent_checks(self):
        with self._lock:
            return tuple(self._history), self._checking

    def register_validation_worker(self, worker, *, runner_image):
        """Bind the portal's validation worker and independent startup pin before serving."""
        with self._lock:
            if self._validation is not None or self._attempted is not None:
                raise RuntimeError('register the validation worker once before readiness checks')
            self._validation = (worker, runner_image)

    @property
    def python_available(self):
        return bool(self._validation and self._validation[1] and
                    self.grading_runtime in {'docker', 'podman'} and
                    getattr(self._validation[0], 'python_enabled', False) is True)

    def start(self, *, with_python=False, read_local=None):
        """Start at most one bounded background check per cooldown, without I/O here."""
        with self._lock:
            if with_python and not self.python_available:
                raise ValueError('Python 과제 검증을 사용할 수 없는 구성입니다.')
            if self._checking or (self._attempted is not None and self._clock() - self._attempted < COOLDOWN_SECONDS):
                return False
            self._checking = True
            self._with_python = with_python
            self._attempted = self._clock()
            self._submission_sample = None
            try:
                # Give the explicit OCI check a chance to close its containers
                # and private workspace on normal server shutdown.
                threading.Thread(target=lambda: self._run(read_local), name='classroom-readiness',
                                 daemon=not with_python).start()
            except RuntimeError:
                self._checking = False
                self._attempted = None
                raise
            return True

    def _exercise_python(self, worker, pin):
        # A synthetic check must not queue ahead of classroom work.
        slots = getattr(worker, 'grading_slots', None)
        admission = slots.acquire(blocking=False) if slots is not None else nullcontext(True)
        with admission as admitted:
            if not admitted:
                return dict(code='python_busy',
                            summary='채점이나 과제 검증이 진행 중이어서 Python 예제 점검을 시작하지 못했습니다.',
                            action='동시 채점에 여유가 생기면 ‘Python 3.12 예제 채점 포함’을 선택해 다시 시도하세요.')
            return exercise_python(self.grading_runtime, pin)

    def _check_grading(self, results, mark):
        if self.grading_runtime not in {'docker', 'podman'}:
            return
        try:
            engine = check_grading_engine(self.grading_runtime)
        except Exception:
            engine = dict(code='unavailable', summary='격리 채점 점검을 완료하지 못했습니다.',
                          action='엔진 상태를 확인하고 다시 점검하세요.')
        results['grading_engine'] = engine
        mark('engine')
        if self._validation is None or engine['code'] != 'ok':
            return
        worker, pin = self._validation
        try:
            image = check_instructor_image(self.grading_runtime, pin)
        except Exception:
            image = dict(code='runner_image_inspect_failed', summary='검증 이미지 확인이 중단됐습니다.',
                         action='서버에서 검증 이미지와 실행 권한을 확인하고 다시 점검하세요.')
        results['instructor_image'] = image
        mark('image')
        if self._with_python and image['code'] == 'ok':
            try:
                if (self.python_available and worker.healthy is True and
                        worker.grading_runtime == self.grading_runtime and worker.runner_image == pin):
                    results['python'] = self._exercise_python(worker, pin)
            except Exception:
                results['python'] = dict(code='python_check_failed', summary='Python 예제 점검이 중단됐습니다.',
                                         action='채점 자원과 작업자 상태를 확인한 뒤 Python 예제를 다시 점검하세요.')
            if 'python' in results:
                mark('python')

    def _run(self, read_local=None):
        results, durations = {}, {}
        moment = self._clock()

        def mark(stage):
            nonlocal moment
            now = self._clock()
            durations[stage] = max(0, round((now - moment) * 1000))
            moment = now

        for name, url, expected in self._targets:
            results[name] = observe(url, expected, self._probe, configured=self._configured)
            if name == 'local_next':
                mark('next')
        mark('external')
        if self._portal_probe is not None:
            try:
                results['portal'] = (sanitized(self._portal_probe(*self._origins)) if self._configured
                                     else dict.fromkeys(PORTAL_CHECKS, 'not_configured'))
            except Exception:
                results['portal'] = dict.fromkeys(PORTAL_CHECKS, 'invalid_response')
            mark('portal')
        self._check_grading(results, mark)
        if self._export_cache is not None:
            try:
                InstructorSubmissionDownloads.check_cache(self._export_cache)
                results['exports'] = 'ok'
            except InstructorExportCacheError as exc:
                results['exports'] = exc.code
            except Exception:
                results['exports'] = 'export_cache_unavailable'
            mark('exports')
        # Single-flight still holds. Never take the service/SQLite lock
        # while holding the readiness lock, including on a failed read.
        local = None
        if read_local is not None:
            try:
                local = read_local()
            except Exception:
                pass  # Mark local cards unknown, preserve the other observations.
            mark('local')
        finished, tick = self._now(), self._clock()
        python_code = results.get('python', {}).get('code')
        failed = self._python_failed
        if self._with_python and python_code != 'python_busy':
            failed = python_code != 'ok'
        results['python_failed'] = failed
        entry = None
        if read_local is not None:
            try:
                cards = self._cards(local, results, False, _iso(finished))
                entry = history.completed(cards, finished=finished, elapsed=tick - self._attempted,
                                          with_python=self._with_python, durations=durations)
            except Exception:
                # A history failure must never strand an in-flight check.
                entry = None
        with self._lock:
            self._python_failed = failed
            self._results = results
            self._completed = tick
            self._checked_at = _iso(finished)
            if entry is not None:
                self._history.appendleft(entry)
            self._checking = False
        if read_local is not None:
            try:
                if entry is None:
                    from .platform_events import emit_operator_event
                    emit_operator_event('readiness_history_unavailable', component='operations')
                else:
                    history.log_result(entry)
            except Exception:
                pass  # stderr can be closed by the supervisor during shutdown.

    def observe_submissions(self, read):
        """Project a fresh operations read once, never a cached report or a course request."""
        with self._lock:
            attempt = self._attempted
            sampled = self._clock()
        if attempt is None:
            return read()
        # The operations lock serializes reads. Never hold the readiness lock
        # while waiting for SQLite, storage or the seat registry.
        stamp = _iso(self._now())
        areas = ('submission_unknown',)
        try:
            report = read()
            if (report.get('schema') == 'autograde-operations-v1'
                    and isinstance(report.get('alerts'), (list, tuple))):
                errors, warnings, _, _, codes = _submission_health(report)
                if codes or not (errors or warnings):
                    areas = codes
            return report
        finally:
            # A failed refresh supersedes a prior pass. A read started before
            # the next operator check cannot supply evidence for that check.
            with self._lock:
                if attempt == self._attempted:
                    self._submission_sample = sampled, stamp, areas

    def course_signal(self, live) -> CourseSignal:
        """Only coarse signals. No probe, identifiers, counts or diagnostics."""
        with self._lock:
            if self._checking:
                return CourseSignal('checking')
            if self._completed is None:
                return CourseSignal('not_checked')
            now = self._clock()
            age = now - self._completed
            if not 0 <= age < FRESH_SECONDS:
                return CourseSignal('stale', self._checked_at)
            checked_at = self._checked_at
            areas = ('submission_unknown',)
            if self._submission_sample is not None:
                sampled, stamp, areas = self._submission_sample
                if not 0 <= now - sampled < FRESH_SECONDS:
                    return CourseSignal('stale', stamp)
                if sampled < self._completed:
                    checked_at = stamp
                    age = now - sampled
            remaining = math.ceil((FRESH_SECONDS - age) * 1000)
            results = deepcopy(self._results)
        # Reuse the operator's own network and engine judgments, including certificate
        # expiry during the cache interval. A missing observation cannot pass.
        local, external = self._network_cards(results, False, checked_at)
        portal = (summarize_portal(results['portal'])['state']
                  if self._portal_probe is not None else 'unknown')
        worker = self._workers(live, results, False, checked_at)
        issues = []
        if local['state'] != 'ok' or portal != 'ok':
            issues.append('portal')
        if external['state'] != 'ok':
            issues.append('external')
        if worker['state'] != 'ok' or submission_pool_counts(live) is None:
            issues.append('workers')
        issues.extend(areas)
        return CourseSignal('attention' if issues else 'observed', checked_at, tuple(issues), remaining)

    def _cards(self, operations, results, checking, checked_at):
        checks = self._network_cards(results, checking, checked_at)
        if self._portal_probe is not None:
            if checking:
                portal = _card('portal', '교수자·학생 포털', 'checking', '첫 화면과 로그인 준비, 화면 파일을 확인하고 있습니다.')
            elif results is None:
                portal = _card('portal', '교수자·학생 포털', 'unknown', '아직 첫 화면과 로그인 준비를 점검하지 않았습니다.',
                               actions=['준비 상태 점검을 누르면 로그인 없이 서버에서 두 포털에 접속합니다.'])
            else:
                observed = results['portal']
                reasons = [f'{k}.{observed[k]}' for k in PORTAL_CHECKS if observed[k] != 'ok']
                portal = _card('portal', '교수자·학생 포털', checked_at=checked_at,
                               reasons=reasons, **summarize_portal(observed))
            checks.append(portal)
        if operations is None:
            engine = results.get('grading_engine', {}).get('code')
            reasons = ['observation_failed']
            if engine and engine != 'ok':
                reasons.append('engine.' + engine)
            checks.append(_card('workers', '', 'error' if len(reasons) > 1 else 'unknown', '', reasons=reasons))
            checks.append(_card('backup', '', 'unknown', '', reasons=['observation_failed']))
        else:
            checks.extend((self._workers(operations, results, checking, checked_at), self._backup(operations)))
        if self._validation is not None:
            checks.append(self._validation_card(results, checking, checked_at))
        if self._export_cache is not None:
            checks.append(self._exports_card(results, checking, checked_at))
        return checks

    def snapshot(self, operations):
        with self._lock:
            results = deepcopy(self._results)
            checking, checked_at = self._checking, self._checked_at
            fresh_for = max(0, math.ceil(FRESH_SECONDS - (self._clock() - self._completed))) if self._completed is not None else 0
            stale = self._completed is not None and fresh_for == 0
            retry_after = max(0, math.ceil(COOLDOWN_SECONDS - (self._clock() - self._attempted))) if self._attempted is not None else 0
        checks = self._cards(operations, results, checking, checked_at)
        state = ('checking' if checking else 'not_checked' if checked_at is None else 'stale' if stale else
                 'ready' if all(card['state'] == 'ok' for card in checks) else 'attention')
        if state not in ('ready', 'attention'):
            for card in checks:
                card.pop('reasons', None)
        return dict(schema='autograde-classroom-readiness-v1', state=state, checked_at=checked_at,
                    python_available=self.python_available,
                    checking=checking, stale=stale, retry_after_seconds=retry_after,
                    fresh_for_seconds=fresh_for, checks=checks)

    @staticmethod
    def _exports_card(results, checking, checked_at):
        title = '제출물 내보내기'
        if checking:
            return _card('exports', title, 'checking', '모의 ZIP으로 임시 저장소를 확인하고 있습니다.')
        if results is None:
            return _card('exports', title, 'unknown', '아직 제출물 임시 저장소를 점검하지 않았습니다.',
                         actions=['준비 상태 점검을 누르면 학생 자료 없이 다운로드 준비 과정을 확인합니다.'])
        code = results.get('exports')
        if code == 'ok':
            return _card('exports', title, 'ok', '모의 ZIP을 만들고 이름 변경·읽기·삭제까지 확인했습니다.',
                         details=['개별 제출 원본과 대용량 파일의 여유 공간은 검사하지 않습니다.'], checked_at=checked_at)
        summary, action = {
            'export_cache_path': ('임시 저장 경로나 잠금 파일을 사용할 수 없습니다.',
                                  '서버 데이터 경로에 심볼릭 링크가 있는지 확인하세요. macOS에서는 /var 대신 /private/var로 시작하는 실제 경로를 사용하세요.'),
            'export_cache_permissions': ('서버에 임시 파일을 관리할 권한이 없습니다.',
                                         '서비스 계정의 임시 폴더 소유권, 읽기·쓰기 권한과 읽기 전용 마운트 여부를 확인하세요.'),
            'export_cache_space': ('임시 저장 공간이 부족합니다.',
                                   '디스크 여유 공간과 서비스 계정의 저장 한도를 확인하세요. 제출 원본은 삭제하지 마세요.'),
            'export_cache_busy': ('내보내기 또는 정리가 진행 중이거나 임시 보관 한도에 도달했습니다.',
                                  '진행 중인 작업이 끝나면 다시 점검하세요. 최근에 다운로드한 파일은 10분간 보관됩니다.'),
        }.get(code, ('임시 ZIP을 준비할 수 없습니다.', '서버의 임시 저장소 상태를 확인하고 다시 점검하세요.'))
        return _card('exports', title, 'warning' if code == 'export_cache_busy' else 'error',
                     summary, actions=[action], checked_at=checked_at, reasons=[code])

    def _network_cards(self, results, checking, checked_at):
        if checking:
            return [_card('next', 'Next.js 실행', 'checking', '내부 화면 서버를 확인하고 있습니다.'),
                    _card('external', '외부 주소 연결', 'checking', '공개 웹·API 연결과 IDE 제출 헤더를 확인하고 있습니다.')]
        if results is None:
            return [_card('next', 'Next.js 실행', 'unknown', '아직 실행 상태를 점검하지 않았습니다.',
                          actions=['준비 상태 점검을 눌러 내부 화면 서버를 확인하세요.']),
                    _card('external', '외부 주소 연결', 'unknown', '아직 공개 주소를 점검하지 않았습니다.',
                          actions=['준비 상태 점검을 눌러 공개 웹·API 연결과 IDE 제출 헤더 전달을 확인하세요.'])]
        local = results['local_next']
        local_actions = [] if local['state'] == 'ok' else [
            f'서버 터미널에서 curl -i http://127.0.0.1:{self.next_port}/app/healthz 를 확인하세요.',
            '기관 설치판은 설치 때 사용한 프로필로 배포 실행기의 status와 로그를 확인하세요. '
            '웹 의존성을 직접 다시 설치하면 내장 코드 수정본이 사라집니다. 파일이 다르면 수업 자료를 백업하고 같은 판의 복원 절차를 따르세요.',
            'Git으로 운영하는 서버는 기존 설정으로 ./scripts/run-portal.sh --check를 실행하세요. '
            '빌드가 필요하면 기존 서비스를 중지한 뒤 같은 설정에 --build를 사용하세요. '
            'npm start는 Next.js를 별도 서비스로 운영할 때만 사용하세요.',
            '운영 설정의 next_web_port와 실제 실행 포트가 같은지 확인하세요. 점검은 서버를 실행하거나 Nginx를 변경하지 않습니다.',
        ]
        if local['code'] == 'not_configured':
            local_actions = ['현재 운영 CSV를 사용하는 autograde-pilot 실행기로 웹·API를 시작하세요.']
        local_summary = ('Next.js 상태 응답을 확인했습니다.' if local['state'] == 'ok' else
                         '점검 설정을 확인하세요.' if local['code'] == 'not_configured' else
                         'Next.js 내부 상태 응답을 확인하지 못했습니다.')
        next_card = _card('next', 'Next.js 실행', 'ok' if local['state'] == 'ok' else 'unknown' if local['code'] == 'not_configured' else 'error',
                          local_summary, details=[describe('내부 화면 서버', local)], actions=local_actions,
                          checked_at=checked_at, reasons=[local['code']])
        now = self._now()
        public = summarize_public(results, now, local_failed=local['state'] != 'ok', include_submission=True)
        external = _card('external', '외부 주소 연결', checked_at=checked_at,
                         reasons=public_failures(results, now), **public)
        return [next_card, external]

    def _workers(self, report, results, checking, checked_at):
        workers = report.get('workers', {})
        registered, healthy = workers.get('registered'), workers.get('healthy')
        known = type(registered) is int and type(healthy) is int and 0 <= healthy <= registered
        good = known and registered > 0 and healthy == registered
        reasons = [] if good else ['services']
        services = f'정상 서비스 {healthy} / {registered}' if known else '서비스 상태 미확인'
        counts = submission_pool_counts(report)
        details = []
        if counts:
            live, configured = counts
            capacity = f'제출물 채점 작업자 {live} / {configured}개 가동'
            if not good and live == configured:
                summary = services
                details.append(capacity)
            else:
                summary = capacity
                details.append(services)
            details.append('과제 검증 서비스는 제출물 채점 작업자 수에서 제외합니다.')
            if live != configured:
                reasons.append('pool')
            good = good and live == configured
        else:
            summary = services
            details.append('제출물 채점 작업자 수를 확인할 수 없습니다.')
            if 'submission_pool' in report:
                reasons.append('pool')
                good = known = False
        slots = grading_slot_counts(report.get('grading_slots'))
        if slots:
            details.append(f"동시 채점 상한 {slots['limit']}건 · 사용 중 {slots['in_use']}건 · 실행 대기 {slots['waiting']}건")
            details.append('학생 제출물 채점, 교수자 과제 검증과 이 화면의 Python 점검이 같은 한도를 사용합니다.')
        state = 'ok' if good else 'error' if known else 'unknown'
        details.append('수업 전 기준 답안을 제출해 실제 채점 결과를 확인하세요.')
        actions = [] if good else ['채점·과제 검증 서비스의 실행 상태와 작업자 시작·중단 기록을 확인하세요.',
                                   '채점 대기 건수와 가장 오래 기다린 시간을 함께 확인하세요. 학생에게 같은 제출을 반복하도록 안내하지 마세요.']
        observed_at = report.get('observed_at')
        if self.grading_runtime in {'docker', 'podman'}:
            observed_at = checked_at
            if checking or results is None:
                details.append('격리 채점 엔진 연결 확인 중입니다.' if checking else '준비 상태 점검을 눌러 격리 채점 엔진 연결을 확인하세요.')
                if good:
                    state = 'checking' if checking else 'unknown'
            else:
                engine = results['grading_engine']
                if engine['code'] == 'ok':
                    details.append(engine['summary'])
                else:
                    state = 'error'
                    details.insert(0, summary)
                    reasons.append('engine.' + engine['code'])
                    summary = engine['summary']
                    actions.insert(0, engine['action'])
        errors, warnings, steps, observations, areas = _submission_health(report)
        reasons.extend(interruption_readiness(report, warnings, observations, steps))
        if errors or warnings:
            issues = errors + warnings
            if state == 'error':
                details[:0] = issues
            else:
                details[:0] = [*issues[1:], summary]
                summary = issues[0]
            state = 'error' if errors or state == 'error' else 'warning'
            actions[:0] = steps
            observed_at = report.get('observed_at')
        details.extend(observations)
        return _card('workers', '채점 작업자·제출 상태', state, summary, details=details,
                     actions=actions, checked_at=observed_at, reasons=reasons + list(areas))

    def _validation_card(self, results, checking, checked_at):
        worker, pin = self._validation
        # Worker health can change while the image observation is cached.
        live_at = _iso(self._now())
        title = ('교수자 검증 환경 · Python 과제' if getattr(worker, 'python_enabled', True)
                 else '교수자 검증 환경')
        if getattr(worker, 'healthy', False) is not True:
            return _card('validation', title, 'error', '교수자 과제 검증 작업자가 응답하지 않습니다.',
                         reasons=['worker_unavailable'],
                         actions=['서버 로그에서 교수자 검증 작업자의 시작·중단 오류를 확인하세요.',
                                  '작업자가 복구되면 초안의 검증 상태를 확인하고 중단된 검증을 다시 요청하세요.'],
                         checked_at=live_at)
        if (getattr(worker, 'grading_runtime', None) != self.grading_runtime or
                getattr(worker, 'runner_image', None) != pin):
            return _card('validation', title, 'error', '검증 작업자의 실행 환경이 서버 설정과 다릅니다.',
                         reasons=['worker_mismatch'],
                         actions=['운영 CSV의 grading_runtime과 instructor_runner_image를 확인한 뒤 같은 설정으로 포털을 다시 시작하세요.',
                                  '이미지가 변경된 과제는 현재 저장 버전으로 다시 검증하세요.'], checked_at=live_at)
        if self.grading_runtime not in {'docker', 'podman'}:
            return _card('validation', title, 'warning', '현재 격리 채점이 꺼져 있어 Python 과제를 검증할 수 없습니다.',
                         reasons=['isolation_disabled'],
                         details=['pilot-local은 신뢰하는 연습 코드 전용입니다. 학생 제출물을 실행하지 마세요.'],
                         actions=['별도 시험 환경에서 grading_runtime을 docker 또는 podman으로 설정하세요.',
                                  'Python 3.12를 포함한 runtime/fixed-stdio 이미지를 준비하고 instructor_runner_image에 승인한 SHA-256을 지정하세요.',
                                  '포털을 --isolated로 시작하고 준비 상태를 다시 점검하세요.'], checked_at=live_at)
        runtime = 'Docker' if self.grading_runtime == 'docker' else 'Podman'
        details = [runtime + ' 검증 작업자가 실행 중이며 이미지 설정이 서버와 일치합니다.']
        if checking and self._with_python:
            return _card('validation', title, 'checking', 'Python 3.12 예제의 정답과 오답을 점검하고 있습니다.',
                         details=details)
        if not results or 'python' not in results:
            details.append('이 점검은 이미지를 내려받거나 실행하지 않습니다.')
        if checking or results is None:
            return _card('validation', title, 'checking' if checking else 'unknown',
                         '격리 채점 환경을 점검 중입니다.' if checking else '준비 상태 점검을 눌러 서버에 저장된 검증 이미지를 확인하세요.',
                         details=details)
        if results['grading_engine']['code'] != 'ok':
            return _card('validation', title, 'error', '엔진에 연결하지 못해 검증 이미지를 조회하지 못했습니다.',
                         reasons=['engine_unavailable'],
                         details=details, actions=['채점 작업자 항목의 엔진 문제를 해결한 뒤 다시 점검하세요.'],
                         checked_at=checked_at)
        image = results['instructor_image']
        if image['code'] != 'ok':
            return _card('validation', title, 'error', image['summary'], details=details, reasons=[image['code']],
                         actions=[image['action']], checked_at=checked_at)
        if 'python' in results:
            check = results['python']
            if check['code'] == 'python_busy':
                if results.get('python_failed'):
                    details.append('이전 Python 실채점 점검에 통과하지 못했습니다.')
                reasons = ['python_busy', 'python_previous_failure'] if results.get('python_failed') else ['python_busy']
                return _card('validation', title, 'warning', check['summary'], details=details, reasons=reasons,
                             actions=[check['action']], checked_at=checked_at)
            if check['code'] != 'ok':
                return _card('validation', title, 'error', check['summary'], details=details, reasons=[check['code']],
                             actions=[check['action']], checked_at=checked_at)
            details.append(f"자전거 대여료 예제 · 답안별 테스트 5개 · {check['elapsed_ms']/1000:.1f}초")
            return _card('validation', title, 'ok', check['summary'], details=details, reasons=['python_passed'],
                         actions=['수업 과제의 코드를 확인하고 해당 초안에서 검증 후 공개하세요.'], checked_at=checked_at)
        if results.get('python_failed'):
            return _card('validation', title, 'warning', '이전 Python 실채점 점검에 통과하지 못했습니다.',
                         reasons=['python_previous_failure'],
                         details=details, actions=['Python 예제 채점을 포함해 다시 점검하세요.'], checked_at=checked_at)
        if not getattr(worker, 'python_enabled', True):
            return _card('validation', title, 'ok', '격리 이미지 확인 완료 · Python 과제 등록은 꺼져 있습니다.',
                         reasons=['python_disabled'],
                         details=details, checked_at=checked_at)
        return _card('validation', title, 'ok', image['summary'], details=details, reasons=['image_only'],
                     actions=['과제 만들기에서 ‘예제 초안 만들기’를 선택하고 자전거 대여료 예제의 정답·오답 코드를 검토하세요.',
                              '‘현재 저장 버전 검증 시작’을 눌러 정답 100점과 오답 0점을 확인하세요. 이 검증에는 학생 공개가 필요하지 않습니다.'],
                     checked_at=checked_at)

    def _backup(self, report):
        from .backup_health import MAX_AGE, recent

        backup = report.get('backup', {})
        status, age, timestamp = backup.get('status'), backup.get('age_seconds'), backup.get('last_success_at')
        valid_time = False
        try:
            parsed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            elapsed = (self._now() - parsed).total_seconds()
            label = parsed.astimezone(timezone(timedelta(hours=9))).strftime('%Y.%m.%d %H:%M:%S KST')
            valid_time = parsed.tzinfo is not None and elapsed >= -5
        except (AttributeError, TypeError, ValueError, OverflowError):
            pass
        ide_rows, issue = backup_ide(backup)
        good = recent(backup) and valid_time and elapsed < MAX_AGE
        delta, counts, followup = backup_changes(backup)
        reason = 'unverified'
        if good and delta == 'changed':
            summary = '백업 이후 제출 기록이 늘었습니다. ' + counts
        elif good and delta == 'unknown':
            summary = '최근 백업은 검증됐지만 이후 제출 기록은 비교할 수 없습니다.'
        elif good:
            summary = '최근 36시간 이내 백업 검증 기록이 있습니다.'
        elif issue:
            reason = backup.get('coverage')
            summary = issue[0]
        elif status == 'failed':
            reason = 'failed'
            summary = '최근 백업 시도가 실패했습니다.'
        elif status == 'verified' and valid_time and type(age) is int and max(age, elapsed) >= MAX_AGE:
            reason = 'expired'
            summary = '마지막 백업 검증 후 36시간이 지났습니다.'
        else:
            summary = '유효한 백업 검증 기록을 확인할 수 없습니다.'
        details = [f'{name} · {value}' for name, value in ide_rows]
        if rubric := backup_rubric_detail(backup):
            details.append(rubric)
        if publication := backup_publication_detail(backup):
            details.append(publication)
        if reports := backup_report_detail(backup):
            details.append(reports)
        if valid_time and delta != 'unavailable':
            if not good or delta == 'same':
                details.insert(0, '백업 이후 정식 제출 기록 · ' + counts)
            if not issue:
                details.append(followup)
        details.append('백업 검증 기록은 외부 보관 완료나 별도 장비 복원시험의 성공을 뜻하지 않습니다.')
        if valid_time:
            details.insert(0, '마지막 검증 성공 시각은 ' + label + '입니다.')
        blocking = status == 'failed' or backup.get('coverage') in ('closure_changed', 'closure_pending')
        return _card('backup', '백업 상태', 'ok' if good else 'error' if blocking else 'warning', summary,
                     details=details, reasons=[reason], actions=[] if good else [
                         *([issue[1]] if issue else []),
                         '제출과 채점이 끝난 뒤 운영 담당자가 서비스를 중지하고 백업하세요. 이 화면에서는 서버를 중지하지 않습니다.',
                         '백업을 다른 저장소에 보관하고 복원 시험을 진행하세요.'], checked_at=report.get('observed_at'))
