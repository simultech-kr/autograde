"""Explicit, single-flight classroom checks. Viewing a report never probes.

Targets come only from startup configuration. Network observations stay in
memory and contain no response bodies, credentials, addresses or private paths.
This report is not an institution's production acceptance or a restore drill.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import threading
import time

from .operations_probe import probe_health
from .operations_public import describe, observe, public_targets, summarize_public
from .operations_grading_engine import check_grading_engine, check_instructor_image
from .operations_python import exercise_python


COOLDOWN_SECONDS = 30
FRESH_SECONDS = 300


def _utc_now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z')


def _card(key, title, state, summary, *, details=(), actions=(), checked_at=None):
    return dict(id=key, title=title, state=state, summary=summary,
                details=list(details), actions=list(actions), checked_at=checked_at)


def submission_pool_counts(report):
    pool = report.get('submission_pool')
    if isinstance(pool, dict):
        live, configured = pool.get('live'), pool.get('configured')
        if type(live) is int and type(configured) is int and configured > 0 and 0 <= live <= configured:
            return live, configured
    return None


class ClassroomReadiness:
    def __init__(self, *, public_api_url=None, public_web_url=None, next_port=18082,
                 probe=probe_health, clock=time.monotonic, now=_utc_now, grading_runtime=None):
        if type(next_port) is not int or not 1 <= next_port <= 65535:
            raise ValueError('next_web_port must be a valid port')
        if grading_runtime not in {None, 'pilot-local', 'docker', 'podman'}:
            raise ValueError('unsupported grading runtime')
        self.grading_runtime = grading_runtime
        self._validation = None
        self.next_port = next_port
        self._configured = bool(public_api_url and public_web_url)
        self._targets = (
            ('local_next', f'http://127.0.0.1:{next_port}/app/healthz', 'next'),
            *public_targets(public_web_url, public_api_url),
        )
        self._probe, self._clock, self._now = probe, clock, now
        self._lock = threading.Lock()
        self._checking = False
        self._attempted = self._completed = None
        self._checked_at = None
        self._results = None
        self._python_failed = False
        self._with_python = False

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

    def start(self, *, with_python=False):
        """Start at most one bounded background check per cooldown, without I/O here."""
        with self._lock:
            if with_python and not self.python_available:
                raise ValueError('Python 과제 검증을 사용할 수 없는 구성입니다.')
            if self._checking or (self._attempted is not None and self._clock() - self._attempted < COOLDOWN_SECONDS):
                return False
            self._checking = True
            self._with_python = with_python
            self._attempted = self._clock()
            try:
                # Give the explicit OCI check a chance to close its containers
                # and private workspace on normal server shutdown.
                threading.Thread(target=self._run, name='classroom-readiness', daemon=not with_python).start()
            except RuntimeError:
                self._checking = False
                self._attempted = None
                raise
            return True

    def _run(self):
        results = {}
        for name, url, expected in self._targets:
            results[name] = observe(url, expected, self._probe, configured=self._configured)
        try:
            if self.grading_runtime in {'docker', 'podman'}:
                results['grading_engine'] = check_grading_engine(self.grading_runtime)
                if self._validation is not None and results['grading_engine']['code'] == 'ok':
                    worker, pin = self._validation
                    image = results['instructor_image'] = check_instructor_image(self.grading_runtime, pin)
                    if (self._with_python and image['code'] == 'ok' and self.python_available
                            and worker.healthy is True and worker.grading_runtime == self.grading_runtime
                            and worker.runner_image == pin):
                        results['python'] = exercise_python(self.grading_runtime, pin)
        except Exception:
            # Never leave a failed check running or include an exception, which
            # might contain an internal registry or command line.
            results['grading_engine'] = dict(code='unavailable', summary='격리 채점 점검을 완료하지 못했습니다.',
                                             action='엔진 상태를 확인하고 다시 점검하세요.')
        with self._lock:
            if self._with_python:
                self._python_failed = results.get('python', {}).get('code') != 'ok'
            results['python_failed'] = self._python_failed
            self._results = results
            self._completed = self._clock()
            self._checked_at = _iso(self._now())
            self._checking = False

    def snapshot(self, operations):
        with self._lock:
            results = deepcopy(self._results)
            checking, checked_at = self._checking, self._checked_at
            fresh_for = max(0, math.ceil(FRESH_SECONDS - (self._clock() - self._completed))) if self._completed is not None else 0
            stale = self._completed is not None and fresh_for == 0
            retry_after = max(0, math.ceil(COOLDOWN_SECONDS - (self._clock() - self._attempted))) if self._attempted is not None else 0
        checks = self._network_cards(results, checking, checked_at)
        checks.extend((self._workers(operations, results, checking, checked_at), self._backup(operations)))
        if self._validation is not None:
            checks.append(self._validation_card(results, checking, checked_at))
        state = ('checking' if checking else 'not_checked' if checked_at is None else 'stale' if stale else
                 'ready' if all(card['state'] == 'ok' for card in checks) else 'attention')
        return dict(schema='autograde-classroom-readiness-v1', state=state, checked_at=checked_at,
                    python_available=self.python_available,
                    checking=checking, stale=stale, retry_after_seconds=retry_after,
                    fresh_for_seconds=fresh_for, checks=checks)

    def _network_cards(self, results, checking, checked_at):
        if checking:
            return [_card('next', 'Next.js 실행', 'checking', '내부 화면 서버를 확인하고 있습니다.'),
                    _card('external', '외부 주소 연결', 'checking', '설정된 공개 주소의 화면·웹·API를 확인하고 있습니다.')]
        if results is None:
            return [_card('next', 'Next.js 실행', 'unknown', '아직 실행 상태를 점검하지 않았습니다.',
                          actions=['준비 상태 점검을 눌러 내부 화면 서버를 확인하세요.']),
                    _card('external', '외부 주소 연결', 'unknown', '아직 공개 주소를 점검하지 않았습니다.',
                          actions=['준비 상태 점검을 눌러 설정된 웹·API 주소 연결을 확인하세요.'])]
        local = results['local_next']
        local_actions = [] if local['state'] == 'ok' else [
            '서버의 web 폴더에서 npm start를 실행하거나 등록된 Next.js 서비스를 시작하세요.',
            f'서버 터미널에서 curl -i http://127.0.0.1:{self.next_port}/app/healthz 를 확인하세요.',
            '빌드가 없다는 오류이면 web 폴더에서 npm ci, npm run build 후 다시 실행하세요.',
            '별도 포트를 사용한다면 운영 CSV의 next_web_port를 실제 실행 포트에 맞추세요. 이 설정은 서버를 실행하거나 Nginx를 변경하지 않습니다.',
        ]
        if local['code'] == 'not_configured':
            local_actions = ['현재 운영 CSV를 사용하는 autograde-pilot 실행기로 웹·API를 시작하세요.']
        local_summary = ('Next.js 상태 응답을 확인했습니다.' if local['state'] == 'ok' else
                         '점검 설정을 확인하세요.' if local['code'] == 'not_configured' else
                         'Next.js 내부 상태 응답을 확인하지 못했습니다.')
        next_card = _card('next', 'Next.js 실행', 'ok' if local['state'] == 'ok' else 'unknown' if local['code'] == 'not_configured' else 'error',
                          local_summary, details=[describe('내부 화면 서버', local)], actions=local_actions, checked_at=checked_at)
        external = _card('external', '외부 주소 연결', checked_at=checked_at,
                         **summarize_public(results, self._now(), local_failed=local['state'] != 'ok'))
        return [next_card, external]

    def _workers(self, report, results, checking, checked_at):
        workers = report.get('workers', {})
        registered, healthy = workers.get('registered'), workers.get('healthy')
        known = type(registered) is int and type(healthy) is int and 0 <= healthy <= registered
        good = known and registered > 0 and healthy == registered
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
            good = good and live == configured
        else:
            summary = services
            details.append('제출물 채점 작업자 수를 확인할 수 없습니다.')
            if 'submission_pool' in report:
                good = known = False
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
                    summary = engine['summary']
                    actions.insert(0, engine['action'])
        return _card('workers', '채점 작업자', state, summary, details=details, actions=actions, checked_at=observed_at)

    def _validation_card(self, results, checking, checked_at):
        worker, pin = self._validation
        # Worker health can change while the image observation is cached.
        live_at = _iso(self._now())
        title = ('교수자 검증 환경 · Python 과제' if getattr(worker, 'python_enabled', True)
                 else '교수자 검증 환경')
        if getattr(worker, 'healthy', False) is not True:
            return _card('validation', title, 'error', '교수자 과제 검증 작업자가 응답하지 않습니다.',
                         actions=['서버 로그에서 교수자 검증 작업자의 시작·중단 오류를 확인하세요.',
                                  '작업자가 복구되면 초안의 검증 상태를 확인하고 중단된 검증을 다시 요청하세요.'],
                         checked_at=live_at)
        if (getattr(worker, 'grading_runtime', None) != self.grading_runtime or
                getattr(worker, 'runner_image', None) != pin):
            return _card('validation', title, 'error', '검증 작업자의 실행 환경이 서버 설정과 다릅니다.',
                         actions=['운영 CSV의 grading_runtime과 instructor_runner_image를 확인한 뒤 같은 설정으로 포털을 다시 시작하세요.',
                                  '이미지가 변경된 과제는 현재 저장 버전으로 다시 검증하세요.'], checked_at=live_at)
        if self.grading_runtime not in {'docker', 'podman'}:
            return _card('validation', title, 'warning', '현재 격리 채점이 꺼져 있어 Python 과제를 검증할 수 없습니다.',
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
                         details=details, actions=['채점 작업자 항목의 엔진 문제를 해결한 뒤 다시 점검하세요.'],
                         checked_at=checked_at)
        image = results['instructor_image']
        if image['code'] != 'ok':
            return _card('validation', title, 'error', image['summary'], details=details,
                         actions=[image['action']], checked_at=checked_at)
        if 'python' in results:
            check = results['python']
            if check['code'] != 'ok':
                return _card('validation', title, 'error', check['summary'], details=details,
                             actions=[check['action']], checked_at=checked_at)
            details.append(f"자전거 대여료 예제 · 답안별 테스트 5개 · {check['elapsed_ms']/1000:.1f}초")
            return _card('validation', title, 'ok', check['summary'], details=details,
                         actions=['수업 과제의 코드를 확인하고 해당 초안에서 검증 후 공개하세요.'], checked_at=checked_at)
        if results.get('python_failed'):
            return _card('validation', title, 'warning', '이전 Python 실채점 점검에 통과하지 못했습니다.',
                         details=details, actions=['Python 예제 채점을 포함해 다시 점검하세요.'], checked_at=checked_at)
        if not getattr(worker, 'python_enabled', True):
            return _card('validation', title, 'ok', '격리 이미지 확인 완료 · Python 과제 등록은 꺼져 있습니다.',
                         details=details, checked_at=checked_at)
        return _card('validation', title, 'ok', image['summary'], details=details,
                     actions=['과제 만들기에서 ‘예제 초안 만들기’를 선택하고 자전거 대여료 예제의 정답·오답 코드를 검토하세요.',
                              '‘현재 저장 버전 검증 시작’을 눌러 정답 100점과 오답 0점을 확인하세요. 이 검증에는 학생 공개가 필요하지 않습니다.'],
                     checked_at=checked_at)

    def _backup(self, report):
        backup = report.get('backup', {})
        status, age, timestamp = backup.get('status'), backup.get('age_seconds'), backup.get('last_success_at')
        valid_time = False
        try:
            parsed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            valid_time = parsed.tzinfo is not None and parsed <= self._now() + timedelta(minutes=1)
        except (AttributeError, TypeError, ValueError):
            pass
        fresh = type(age) is int and 0 <= age <= 36 * 3600 and valid_time
        good = status == 'verified' and fresh
        if good:
            summary = '최근 36시간 이내 백업 검증 기록이 있습니다.'
        elif status == 'failed':
            summary = '최근 백업 시도가 실패했습니다.'
        elif status == 'verified' and valid_time and type(age) is int and age > 36 * 3600:
            summary = '마지막 백업 검증 후 36시간이 지났습니다.'
        else:
            summary = '유효한 백업 검증 기록을 확인할 수 없습니다.'
        details = ['백업 검증 기록은 외부 보관 완료나 별도 장비 복원시험의 성공을 뜻하지 않습니다.']
        if valid_time:
            details.insert(0, '마지막 검증 성공: ' + parsed.astimezone(timezone(timedelta(hours=9))).strftime('%Y.%m.%d %H:%M:%S KST'))
        return _card('backup', '백업 상태', 'ok' if good else 'error' if status == 'failed' else 'warning', summary,
                     details=details, actions=[] if good else [
                         '관리자가 유지보수 시간을 정하고 기존 백업·검증 절차를 실행하세요. 이 화면은 서비스를 중지하거나 백업을 자동 실행하지 않습니다.',
                         '예약 백업의 실행 결과와 보관소 접근 권한을 확인하세요. docs/operations/institution-operations.md의 백업·복원 절차를 따르세요.',
                         '검증된 백업의 외부 보관과 별도 장비 복원시험도 확인하세요.'], checked_at=report.get('observed_at'))
