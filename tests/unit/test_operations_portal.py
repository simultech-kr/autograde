"""Failure isolation, resource limits and operator-facing portal results."""
from collections import Counter
from email.message import Message
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from zipfile import ZipFile

import pytest

from autograde import operations_portal as module
from autograde.operations_portal_view import sanitized, summarize_portal
from scripts.build_public_check import PORTAL_SOURCES, build, build_kit


WEB = 'https://portal.example.edu:20010'
API = 'https://api.example.edu:20000'
BASE = '/app/_next/static/'
CSS = BASE + 'css/abc.css'
JS = BASE + 'chunks/abc.js'
FACULTY = BASE + 'chunks/app/page-abc123.js'
STUDENT = BASE + 'chunks/app/student/page-aaa5.js'
ENTRY = 'autograde_member_entry=DO_NOT_PRINT; Path=/student; HttpOnly; Secure; Max-Age=600; SameSite=Lax'
LOGIN = 'autograde_instructor_entry=DO_NOT_PRINT; Path=/instructor/login; HttpOnly; Secure; Max-Age=600; SameSite=Strict'
NORMAL = dict.fromkeys(module.CHECKS, 'ok')


def _response(body, cookie=None):
    headers = Message()
    headers['Cache-Control'] = 'private, no-store'
    if cookie:
        headers['Set-Cookie'] = cookie
    return headers, body if isinstance(body, bytes) else body.encode()


def _shell(student):
    return _response(f'<title>{"학생" if student else "교수자"} 포털 | Autograde</title>'
                     f'<link rel="stylesheet" href="{CSS}"><script src="{JS}"></script>'
                     f'<script src="{STUDENT if student else FACULTY}"></script>'
                     '<a class="skip-link" href="#main">본문으로 이동</a>')


@pytest.fixture
def campus(monkeypatch):
    pages = {
        '/app': _shell(False), '/app/student': _shell(True),
        '/instructor/login': _response('<form action="/instructor/login"><input name="csrf">'
                                       '<input name="username"><input name="password"><input name="factor"></form>',
                                       LOGIN),
        '/student/api/bootstrap': _response(json.dumps(dict(ok=True, result=dict(
            authenticated=False, csrf='DO_NOT_PRINT', courses=[], student=None, api_base_url=API))), ENTRY),
        CSS: _response('main {}'), JS: _response('/* shared */'), FACULTY: _response('auth-entry'),
        STUDENT: _response('practice-open web-receipt-lookup courseTabs'),
    }
    calls = Counter()

    def fetch(job, path, media, limit):
        assert job.target.host == 'portal.example.edu' and job.target.port == 20010
        assert 0 < limit <= 2 << 20
        calls[path] += 1
        return pages[path]

    monkeypatch.setattr(module, '_get', fetch)
    return pages, calls


def test_both_pages_share_a_bounded_cache_per_invocation(campus):
    pages, calls = campus
    assert module.inspect_portal(WEB, API + '/') == NORMAL
    assert calls == Counter(pages.keys())
    pages[CSS] = 'not_found'
    assert module.inspect_portal(WEB, API)['stylesheet'] == 'not_found'
    assert calls[CSS] == 2


@pytest.mark.parametrize('key,value,expected', [
    ('/app', 'not_found', {'instructor_portal': 'not_found', 'stylesheet': 'not_checked'}),
    ('/app/student', 'redirect', {'student_portal': 'redirect', 'javascript': 'not_checked'}),
    ('/app/student', _shell(False), {'student_portal': 'wrong_page'}),
    ('/instructor/login', _response('<html/>'), {'instructor_login': 'wrong_page'}),
    ('/student/api/bootstrap', _response('{"ok":true,"ok":false}'), {'student_bootstrap': 'invalid_response'}),
    (STUDENT, _response('web-receipt-lookup practice-open'), {'javascript': 'stale_bundle'}),
    (FACULTY, _response('web-receipt-lookup practice-open courseTabs'), {'javascript': 'stale_bundle'}),
    (JS, _response(b'\xef\xbb\xbf \t<html>'), {'javascript': 'wrong_content'}),
    (CSS, 'not_found', {'stylesheet': 'not_found'}),
    (CSS, _response(''), {'stylesheet': 'wrong_content'}),
])
def test_bad_routes_cannot_appear_ready(campus, key, value, expected):
    pages, _ = campus
    pages[key] = value
    result = module.inspect_portal(WEB, API)
    assert expected.items() <= result.items()
    card = summarize_portal(result)
    assert card['state'] == 'error' and card['actions'] and len(card['details']) == 6
    assert '정상' not in card['details'][0] and 'DO_NOT_PRINT' not in str(card)


@pytest.mark.parametrize('bad', [
    '<base href="https://untrusted.example">', '<script src="//untrusted.example/f.js"></script>',
    '<script src="/app/_next/static/../../auth.js"></script>',
    '<script src="/app/_next/static/chunks/ab.js?q=private"></script>',
    '<link rel="stylesheet" href="/app/_next/static/a.js">',
    '<script src="/app/_next/static/a.js" src="/student/api/bootstrap"></script>',
    ''.join(f'<script src="{BASE}a-{i}.js"></script>' for i in range(33)),
])
def test_reject_foreign_or_ambiguous_assets_without_requesting_them(campus, bad):
    pages, calls = campus
    headers, body = pages['/app/student']
    pages['/app/student'] = headers, body + bad.encode()
    assert module.inspect_portal(WEB, API)['student_portal'] == 'unsafe_asset'
    assert set(calls) <= set(pages) and calls[STUDENT] == 0


@pytest.mark.parametrize('change', ['Path=/student', 'Secure', 'HttpOnly', 'SameSite=Lax', 'Max-Age=600',
                                    'domain', 'twice', 'no-store'])
def test_bootstrap_cookie_and_cache(campus, change):
    pages, _ = campus
    headers, _ = pages['/student/api/bootstrap']
    if change == 'domain':
        headers.replace_header('Set-Cookie', ENTRY + '; Domain=example.edu')
    elif change == 'twice':
        headers['Set-Cookie'] = ENTRY
    elif change == 'no-store':
        headers.replace_header('Cache-Control', 'private')
    else:
        headers.replace_header('Set-Cookie', ENTRY.replace(change, ''))
    assert module.inspect_portal(WEB, API)['student_bootstrap'] == (
        'cache_policy' if change == 'no-store' else 'cookie_policy')


def test_bootstrap_does_not_follow_advertised_api(campus):
    pages, calls = campus
    headers, body = pages['/student/api/bootstrap']
    pages['/student/api/bootstrap'] = headers, body.replace(API.encode(), b'https://untrusted.example')
    assert module.inspect_portal(WEB, API)['student_bootstrap'] == 'api_mismatch'
    assert calls == Counter(pages.keys())


@pytest.mark.parametrize('change', ['Path=/instructor/login', 'Secure', 'HttpOnly', 'SameSite=Strict', 'Max-Age=600',
                                    'root', 'session', 'both', 'twice'])
def test_instructor_login_requires_a_short_lived_separate_entry_cookie(campus, change):
    headers, _ = campus[0]['/instructor/login']
    session = 'autograde_instructor_session=DO_NOT_PRINT; Path=/; HttpOnly; Secure; Max-Age=600; SameSite=Strict'
    if change in ('both', 'twice'):
        headers['Set-Cookie'] = session if change == 'both' else LOGIN
    elif change == 'session':
        headers.replace_header('Set-Cookie', session)
    elif change == 'root':
        headers.replace_header('Set-Cookie', LOGIN.replace('Path=/instructor/login', 'Path=/'))
    else:
        headers.replace_header('Set-Cookie', LOGIN.replace(change, ''))
    assert module.inspect_portal(WEB, API)['instructor_login'] == 'cookie_policy'


@pytest.mark.parametrize('value', [None, WEB + '/other', 'https://user:pass@example.edu',
                                   'http://portal.example.edu', WEB + '?private', 'https://169.254.2.1'])
def test_invalid_origin_stops_before_io(campus, value):
    assert set(module.inspect_portal(value, API).values()) == {'invalid_target'}
    assert set(module.inspect_portal(WEB, value).values()) == {'invalid_target'}
    assert not campus[1]


@pytest.mark.parametrize('value', [None, {}, [], dict(NORMAL, student_portal='DO_NOT_PRINT'),
                                   dict(NORMAL, student_bootstrap=['DO_NOT_PRINT']), dict(NORMAL, unknown='extra')])
def test_only_allowlisted_codes_are_reported(value):
    assert 'DO_NOT_PRINT' not in str(sanitized(value))
    assert summarize_portal(value)['state'] == 'error'


def test_unresponsive_resolution_is_bounded_and_recovers(monkeypatch):
    entered, release, done = threading.Event(), threading.Event(), threading.Event()

    def slow(job, api):
        entered.set()
        release.wait(2)
        done.set()
        return NORMAL

    monkeypatch.setattr(module, '_inspect', slow)
    start = time.monotonic()
    try:
        result = module.inspect_portal(WEB, API, timeout=.08)
        assert entered.is_set() and time.monotonic() - start < 1
        assert set(result.values()) == {'timeout'}
    finally:
        release.set()
        assert done.wait(1)
    assert module.inspect_portal(WEB, API, timeout=.5) == NORMAL


@pytest.mark.parametrize('path,expected', [
    ('/app', dict(instructor_portal='timeout')),
    ('/student/api/bootstrap', dict(instructor_portal='ok', student_portal='ok',
                                    instructor_login='ok', student_bootstrap='timeout')),
    (CSS, dict(instructor_portal='ok', student_portal='ok', instructor_login='ok',
               student_bootstrap='ok', stylesheet='timeout')),
    (STUDENT, dict(NORMAL, javascript='timeout')),
])
def test_deadline_keeps_completed_checks_and_late_success_cannot_change_result(
        campus, monkeypatch, path, expected):
    fetch = module._get
    outstanding = []
    release = threading.Event()

    def delayed(job, route, kind, limit):
        if route == path:
            outstanding.append(job)
            release.wait(3)
        return fetch(job, route, kind, limit)

    monkeypatch.setattr(module, '_get', delayed)
    expected = dict.fromkeys(module.CHECKS, 'not_checked') | expected
    try:
        result = module.inspect_portal(WEB, API, timeout=.15)
        assert len(outstanding) == 1 and outstanding[0].cancelled
        assert result == expected
        assert summarize_portal(result)['state'] == 'error'
        # Each attempt has its own observations even while a timed-out worker still exits.
        monkeypatch.setattr(module, '_get', fetch)
        assert module.inspect_portal(WEB, API) == NORMAL
    finally:
        release.set()
        for job in outstanding:
            assert job.done.wait(1)
    assert result == expected and 'DO_NOT_PRINT' not in str(result)


def test_worker_timeout_does_not_mask_an_earlier_route_error(campus, monkeypatch):
    pages, calls = campus
    pages['/app/student'] = 'not_found'
    fetch = module._get

    def interrupted(job, route, kind, limit):
        if route == '/instructor/login':
            raise TimeoutError('DO_NOT_PRINT')
        return fetch(job, route, kind, limit)

    monkeypatch.setattr(module, '_get', interrupted)
    result = module.inspect_portal(WEB, API)
    assert result == dict(instructor_portal='ok', student_portal='not_found',
                          instructor_login='timeout', student_bootstrap='not_checked',
                          stylesheet='not_checked', javascript='not_checked')
    assert calls == Counter(['/app', '/app/student'])
    assert 'DO_NOT_PRINT' not in str(summarize_portal(result))


def test_portable_tool_reproducible_and_rejects_secrets(tmp_path):
    first = tmp_path.resolve() / 'Autograde-Portal-Check.pyz'
    stamp = build(first, with_portal=True)
    assert stamp == build(first.with_name('second.pyz'), with_portal=True)
    assert stamp['sha256'] == sha256(first.read_bytes()).hexdigest()
    with ZipFile(first) as archive:
        assert len(archive.namelist()) == 7 and 'autograde/operations_portal.py' in archive.namelist()
        assert all(Path(n).suffix == '.py' for n in archive.namelist())
    for value in [WEB + '/student', 'https://DO_NOT_PRINT@portal.example.edu', WEB + '?token=DO_NOT_PRINT']:
        result = subprocess.run([sys.executable, '-ISB', first, '--portal-url', value, '--api-url', API, '--json'],
                                capture_output=True, timeout=3)
        assert result.returncode == 1 and not result.stderr and b'DO_NOT_PRINT' not in result.stdout
        assert json.loads(result.stdout)['error'] == 'invalid_arguments'


def test_current_school_zip_uses_the_current_anonymous_login_policy(tmp_path):
    path = tmp_path.resolve() / 'Autograde-Portal-Check.zip'
    manifest = build_kit(path)
    assert manifest == build_kit(path.with_name('second.zip'))
    with ZipFile(path) as kit:
        program = path.with_suffix('.pyz')
        program.write_bytes(kit.read(program.name))
    assert sha256(program.read_bytes()).hexdigest() == manifest['diagnostic_sha256']
    with ZipFile(program) as diagnostic:
        assert diagnostic.read('autograde/operations_portal.py') == Path(module.__file__).read_bytes().replace(b'\r\n', b'\n')


def test_school_zip_is_the_checked_guide_and_diagnostic(tmp_path, monkeypatch):
    # Preserve the original .47 rehearsal proof independently of current
    # server login changes. The entire archived ZIP must reproduce exactly.
    for name in ('portal', 'probe', 'public'):
        monkeypatch.setitem(PORTAL_SOURCES, f'autograde/operations_{name}.py',
                            f'tests/fixtures/upgrade/operations_{name}_104947.py')
    evidence = Path(__file__).resolve().parents[2] / 'docs/testing/assets/portal-readiness'
    manifest = json.loads((evidence / 'field-release.json').read_bytes())
    guide = json.loads((evidence / 'field-check.json').read_bytes())
    record = json.loads((evidence / 'https.json').read_bytes())
    first = tmp_path.resolve() / 'Autograde-Portal-Check.zip'
    assert build_kit(first) == manifest == build_kit(first.with_name('same.zip'))
    with pytest.raises(ValueError):
        build_kit(first)
    assert sha256(first.read_bytes()).hexdigest() == manifest['sha256']
    with ZipFile(first) as kit:
        assert sorted(kit.namelist()) == ['Autograde-Portal-Check.pyz', 'SHA256SUMS', 'START.html']
        assert sha256(kit.read('START.html')).hexdigest() == guide['sha256'] == manifest['guide_sha256']
        program = kit.read('Autograde-Portal-Check.pyz')
        assert sha256(program).hexdigest() == record['diagnostic_sha256'] == manifest['diagnostic_sha256']
        assert kit.read('SHA256SUMS').decode().splitlines() == [
            sha256(kit.read(name)).hexdigest() + '  ' + name for name in ('Autograde-Portal-Check.pyz', 'START.html')]
    assert record['ok'] is record['loopback'] is record['clean_stop'] is True
    assert record['authenticated_requests'] is record['production_approved'] is False
    cases = record['scenarios']
    assert set(cases) == {'healthy', 'restored', 'student_404', 'instructor_404', 'login_404', 'css_404',
                          'javascript_html', 'javascript_mixed_role', 'cookie_dropped', 'missing_no_store',
                          'wrong_api_origin', 'renewal_warning'}
    for name, trial in cases.items():
        assert trial['health'] == dict.fromkeys(('public_web', 'public_api', 'public_next', 'ide_api'), 200)
        assert summarize_portal(trial['checks'])['state'] == trial['admin_card']
        if name in ('healthy', 'restored'):
            assert trial['checks'] == NORMAL and trial['cli_exit'] == 0 and trial['admin_summary'] == 'ready'
        else:
            assert trial['cli_exit'] == 2 and trial['admin_summary'] == 'attention'
            assert trial['cli_state'] == ('warning' if name == 'renewal_warning' else 'error')
