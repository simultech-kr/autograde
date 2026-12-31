"""Offline Ubuntu ARM64 exercise for the issued .60 → .61 → .60 update.

The guest entry point owns the rehearsal lock, private work directory and
receipt. All probes here run against the disposable installation over loopback
HTTPS or its own stopped interpreter. Browser checks belong to the Mac trial.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import check_mac_field_release as field
from ide_update_payload import inspect_files
from scripts.portal_update import ide_release as current


VERSIONS = {60: field.current, 61: current}
STARTS = (60, 60, 61, 60)
# Baseline, power cut, missing CSS, update, rollback.
STOPPED = (60, 60, 60, 61, 60)
# Version of the installed reader and number of receipts in the archive.
READERS = ((60, 2), (61, 2), (61, 2), (61, 3), (60, 3), (60, 3))
IDE_CHECKS = dict(learning_checkpoints=2, checkpoint_history_compared=True,
                  ide_extension_releases=1, ide_extensions_published=1, extension_history_compared=True)


class _RestoreReplies:
    """Check .61 fields before the older driver compares shared restore fields.

    Only wrap the caller's JSON decoder. Both versions of the installed
    restore command, their backups and the update package run unchanged.
    """

    def __init__(self):
        self.observed = []

    def __getattr__(self, name):
        return getattr(json, name)

    def loads(self, *args, **kwargs):
        reply = json.loads(*args, **kwargs)
        result = reply.get('result') if isinstance(reply, dict) else None
        if not isinstance(result, dict) or result.get('offline_checks_passed') is not True:
            return reply
        reader, count = READERS[len(self.observed)]
        checks = dict(result['checks'])
        assert reply['ok'] is True and checks['submission_receipts'] == count
        ide = {k: checks.pop(k) for k in IDE_CHECKS if k in checks}
        expected = IDE_CHECKS if reader == 61 else {}
        assert ide == expected and all(type(ide[k]) is type(v) for k, v in expected.items())
        self.observed.append(dict(reader=VERSIONS[reader].VERSION, submission_receipts=count, **ide))
        return {**reply, 'result': {**result, 'checks': checks}}


def _probe(root, web, number):
    source = root / 'source'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    for name in ('backup_checkpoints.py', 'backup_extensions.py', 'backup_ide_health.py',
                 'instructor_course_opening.py'):
        packaged, installed = source / 'src/autograde' / name, site / name
        if number == 60:
            assert not packaged.exists() and not installed.exists()
        else:
            assert installed.read_bytes() == packaged.read_bytes()
    if number == 60:
        return field.probe(root, web, number)
    assert number == 61 and current.VERSION == 'R10.49.61'
    wheel, = (source / 'release').glob('*.whl')
    assert sha256(wheel.read_bytes()).hexdigest() == current.WHEEL
    for name in (*field.RESTORE_FILES, 'backup_integrity.py', 'backup_health.py', 'operations_live_view.py',
                 'operations_readiness.py', 'instructor_web.py', 'instructor_seat.js', 'instructor_sessions.py',
                 'instructor_account_web.py', 'instructor_navigation.py', 'student_portal_view.py'):
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    assert field.seat.STATUS.encode() in (site / 'instructor_seat.js').read_bytes()
    assert b'instructor_seat' in (source / 'web/src/app/useFacultySession.ts').read_bytes()
    dest = field.accounts._origin(web)
    conn = HTTPSConnection(dest.hostname, dest.port, timeout=20, context=web.demo_tls_context)
    try:
        conn.request('GET', field.accounts.LOGIN)
        with conn.getresponse() as reply:
            assert reply.status == 200 and b'action="/instructor/login"' in reply.read()
            cookie = field.accounts._login_cookie(reply.headers, 55)
    finally:
        conn.close()
    field.seat.session(web, expected=401)
    field.board(web, expected=401)
    deploy = (source / 'scripts/deploy/deploy.py').read_bytes()
    return dict(release=current.VERSION, deploy_sha256=sha256(deploy).hexdigest(), cookie=cookie,
                installed_sources_matched=True, wheel_sha256=current.WHEEL)


def run(args, work):
    """Exercise one edition using only pinned server ZIPs and its .61 update."""
    account = field.account
    upgrade, switch = account.upgrade, account.switch
    target = upgrade.host()
    assert target == 'ubuntu-arm64' and args.edition in ('standard', 'google')
    assert work.is_dir() and not work.is_symlink() and not any(work.iterdir())
    assert not work.resolve().is_relative_to(args.media.resolve(strict=True))
    proxy, recover, navigate = upgrade._proxy, upgrade.verify_recovered, upgrade._portal_navigation
    course_setup, check_release = upgrade._course, upgrade._check_release
    temporary = switch.TemporaryDirectory
    checks = {'starts': []}
    replies = _RestoreReplies()
    courses, stored, scores, boards = [], [], [], []

    @contextmanager
    def installation(*, prefix, dir):
        # The interruption probes require the original ag-setup-* directory.
        # Check again after the final HTTPS shutdown, just before cleanup.
        assert (prefix, dir) == ('ag-setup-', '/tmp')
        with temporary(prefix=prefix, dir=dir) as tmp:
            yield tmp
            assert len(stored) == len(STOPPED)
            assert inspect_files(Path(tmp).resolve() / 'server', *courses[0]) == stored[0]

    def observed_course(*a, **kw):
        state = course_setup(*a, **kw)
        courses.append((state.course, state.assignment))
        return state

    def stopped_release(root, expected, release, env):
        check_release(root, expected, release, env)
        number = STOPPED[len(stored)]
        wheel, = (expected / 'release').glob('*.whl')
        assert sha256(wheel.read_bytes()).hexdigest() == VERSIONS[number].WHEEL
        assert root.parent.name.startswith('ag-setup-') and root.name == 'server'
        scope, = courses
        stored.append(inspect_files(root, *scope, seed=not stored))
        assert stored[-1] == stored[0]

    @contextmanager
    def observed_proxy(root, config, env, web):
        number = STARTS[len(checks['starts'])]
        with proxy(root, config, env, web):
            checks['starts'].append(_probe(root, web, number))
            yield

    def observed_navigation(root, teacher, student, course, **kw):
        report = navigate(root, teacher, student, course, **kw)
        (expected_course, assignment), = courses
        assert course == expected_course
        overview = teacher.request(f'/courses/{course}/instructor')
        assert b'data-testid="overview-section"' in overview and '접수 1건'.encode() in overview
        assert b'data-faculty-scope=' in overview and f'/submissions?assignment_id={assignment}'.encode() in overview
        field.check_faculty(teacher, overview, 60)  # The .60 faculty menu is retained in .61.
        field.accounts.verify_teacher(teacher)
        field.board(teacher.server, teacher.cookie, expected=403)
        checks['faculty_history_denied'] = 403
        expected = [100, 60] if checks['starts'][-1]['release'] == current.VERSION else [60, 100]
        field.student_navigation(student, course, expected, mac=False)
        scores.append(expected)
        return report

    def observed_recovery(state, web, api, *, inspect_admin):
        assert checks['starts'][-1]['release'] == current.VERSION
        active = []

        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            active.append(field.authenticated(owner, csrf))
            status = field.board(owner.server, owner.cookie)
            assert status['overview']['flow']['label'] == '대기 없음'
            assert status['overview']['request_wait'] == ''
            field.check_backup_baseline(status)
            health = dict(status['overview']['health'])
            assert health['백업 이후 IDE 작업 저장본'] == '변경 없음'
            assert health['백업 이후 IDE 확장 등록·승인·철회'] == '변경 없음'
            boards.append(dict(checkpoints='same', extensions='same'))
            checks['admin'] = field.accounts.administrator(owner, state)

        result = recover(state, web, api, inspect_admin=inspect)
        (cookie, _), = active
        field.seat.session(web, cookie, expected=401)
        field.board(web, cookie, expected=401)
        return result

    with ExitStack() as stack:
        stack.enter_context(patch.object(account, 'VERSIONS', VERSIONS))
        stack.enter_context(patch.object(switch, 'TemporaryDirectory', installation))
        stack.enter_context(patch.object(field.seat.assets, '_route', field.seat.seat_route))
        stack.enter_context(patch.object(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 60, 61)))
        for driver in (account.install, switch, upgrade):
            stack.enter_context(patch.object(driver, 'compact_release', VERSIONS.__getitem__))
        stack.enter_context(patch.multiple(upgrade, _proxy=observed_proxy, _course=observed_course,
                                           _check_release=stopped_release, verify_recovered=observed_recovery,
                                           _portal_navigation=observed_navigation, json=replies))
        assert upgrade.reviewed_pair(61) == (field.current, current) and current.WHEEL != field.current.WHEEL
        for number in VERSIONS:
            account.inputs(args.media, work, number, args.edition, target)
        update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
        options = SimpleNamespace(media=work, release=61, cache_release=60, edition=args.edition,
                                  operator_status=True, interruptions=True, update=update,
                                  sha256=current.DELIVERIES[current.UPDATE])
        report = switch.run(options, work)

    assert [s['release'] for s in checks['starts']] == [VERSIONS[n].VERSION for n in STARTS]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert report['ok'] and report['clean_stops'] == 4 and report['rollback']['resubmission_preserved']
    assert report['interruption_recovery'] and report['missing_css_recovery']
    assert len(replies.observed) == len(READERS) and len(boards) == 1
    assert scores == [[100, 60], [60, 100]]
    guard = dict(installed_guard_matched=True, anonymous_status=401, authenticated_status=200, no_store=True,
                 nonrenewing_reads=True, renewal_csrf_required=True, stale_session=401, bootstrap_scope_matched=True,
                 old_scope_rejected=True, browser=None)
    operations = dict(anonymous=401, teacher=403, administrator=200, logged_out=401,
                      no_store=True, read_only=True, session_scope=True, nonrenewing=True,
                      student_navigation=True, student_scores=scores[0], browser=None,
                      verified_backup_baseline=True, faculty_caption=True)
    return dict(report, account_checks=checks, faculty_seat=guard, operations_board=operations,
                course_start=dict(after_restore_or_upgrade=1, prior_faculty_menu_restored=True),
                ide_files_preserved=dict(versions=2, published_vsix=1, verified_after_both_switches=True),
                restore_readers=replies.observed, ide_backup_status=boards[0],
                student_latest_and_previous_best=scores)
