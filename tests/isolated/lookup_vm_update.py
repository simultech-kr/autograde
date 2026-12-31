"""Loopback-only Ubuntu .62 → .63 → .62 exercise. Run inside the disposable guest.

Use the issued .62 Compact directly. Verify the actual server through its two
HTTPS origins. Never place synthetic access keys or submission IDs in the report.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import secrets
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_field_release as field
import receipt_vm_update as baseline
import recovered_python_class as recovery
import test_python_institution_install as installation
from receipt_installed_files import inspect_receipt_files
from ide_update_payload import inspect_files
from scripts.portal_update import lookup_release as current, receipt_install as previous
from scripts.qa_files import _read

VERSIONS = {62: previous, 63: current}
STARTS = (62, 62, 63, 62)
READERS = ((62, 2), (63, 2), (63, 2), (63, 3), (62, 3), (62, 3))


def _installed(root, number):
    # Existing .62 web recovery must still be available on both versions.
    evidence = inspect_receipt_files(root, 62)
    markers = {"platform_http.py": b'"submission-receipt"', "platform_portal.py": b'"lookup_bundle_receipt"',
               "platform_state.py": b"def lookup_owned_bundle_receipt(", "platform_service.py": b"def lookup_bundle_receipt("}
    for module, marker in markers.items():
        installed = (root / ".venv/lib/python3.12/site-packages/autograde" / module).read_bytes()
        assert installed == (root / "source/src/autograde" / module).read_bytes()
        assert (marker in installed) == (number == 63)
    return dict(evidence, lookup_enabled=number == 63, lookup_modules_checked=len(markers))


def _lookup(client, assignment, key, *, record=None, latest=None, unsupported=False):
    origin = field.accounts._origin(client.server)
    assert client.authorization.startswith("Bearer ")
    conn = HTTPSConnection(origin.hostname, origin.port, timeout=field.account.upgrade.qa_timeout(20),
                           context=client.server.demo_tls_context)
    try:
        conn.request("GET", f"/v1/assignments/{assignment}/submission-receipt",
                     headers={"Authorization": client.authorization, "Idempotency-Key": key})
        response = conn.getresponse()
        assert response.status == (404 if unsupported else 200)
        value = json.loads(response.read(64 << 10))
    finally:
        conn.close()
    if unsupported:
        assert value["error"]["code"] == "not_found"
        return
    assert value["lookup"] == "bundle-receipt-v1"
    assert value["key_sha256"] == sha256(key.encode("ascii")).hexdigest()
    assert value["latest_submission_id"] == latest
    if record is None:
        assert value["submission"] is None
        return
    row = value["submission"]
    assert row["submission_id"] == record[0] and row["source_sha256"] == record[2]
    assert row["assignment_id"] == assignment and row["state"] == "published"
    assert row["source_size_bytes"] > 0 and row["received_at"] and "score" not in row


@contextmanager
def _lookups(evidence):
    """Use only the installed service. Observe its original IDE submissions and grade history."""
    progress, history = installation._submit_with_progress, recovery._check_history
    keys = [secrets.token_hex(16) for _ in range(3)]
    uploaded, checked = [], []

    def keyed(client, assignment, index):
        # Change only the synthetic client's choice of upload key. Preserve the
        # ordinary HTTPS submission, polling, grade checks, and original backups.
        request = client.request

        def send(path, **kwargs):
            if path != f"/v1/assignments/{assignment}/submissions":
                return request(path, **kwargs)
            assert "archive" in kwargs and "idempotency_key" not in kwargs and len(uploaded) == index
            reply = request(path, idempotency_key=keys[index], **kwargs)
            assert reply["replayed"] is False
            uploaded.append(reply["submission"]["submission_id"])
            return reply
        return send

    def before(submit, client, assignment, *args, **kwargs):
        if kwargs.get("web"):
            return progress(submit, client, assignment, *args, **kwargs)
        with patch.object(client, "request", keyed(client, assignment, 0)):
            sid, result = progress(submit, client, assignment, *args, **kwargs)
        assert uploaded == [sid] and result["score"] == 100
        _lookup(client, assignment, keys[0], unsupported=True)
        return sid, result

    def observe(client, assignment, records):
        history(client, assignment, records)
        latest = records[0][0]
        if not checked:
            assert [r[1] for r in records] == [100, 60] and uploaded == [latest]
            _lookup(client, assignment, keys[0], record=records[0], latest=latest)
            hooks.enter_context(patch.object(client, "request", keyed(client, assignment, 1)))
        elif len(checked) == 1:
            assert records[1:] == checked[0] and records[0][1] == 60
            assert uploaded == [records[1][0], latest]
            _lookup(client, assignment, keys[1], record=records[0], latest=latest)
            _lookup(client, assignment, keys[0], record=records[1], latest=latest)
            _lookup(client, assignment, keys[2])
            history(client, assignment, records)
        else:
            assert len(checked) == 2 and records == checked[1]
            _lookup(client, assignment, keys[1], unsupported=True)
        checked.append(list(records))

    with ExitStack() as hooks:
        hooks.enter_context(patch.object(installation, "_submit_with_progress", before))
        hooks.enter_context(patch.object(recovery, "_check_history", observe))
        yield
    assert len(checked) == 3 and len(uploaded) == 2
    evidence.update(confirmed=3, distinct_ide_uploads=2, missing_key_empty=True,
                    unsupported_before_and_after=True, older_and_latest_distinguished=True,
                    history_unchanged=True, rollback_original_ids_preserved=True)


def run(args, work):
    """Exercise one edition using the previous Compact, its cached dependencies and the .63 update."""
    account = field.account
    upgrade, switch = account.upgrade, account.switch
    target = upgrade.host()
    if not (sys.platform == 'linux' and os.getuid() == 1000 and os.listdir('/sys/class/net') == ['lo']
            and ((target == 'ubuntu-arm64' and Path('/dev/vdb').is_block_device()
                  and Path('/dev/vdc').is_block_device()) or (target == 'ubuntu-amd64' and upgrade.tcg_guest()))):
        raise RuntimeError('Use an isolated Ubuntu guest')
    assert args.mode == 'update' and args.edition in ('standard', 'google')
    interruptions = not upgrade.tcg_guest()
    # The two extra ARM checks deliberately stop a switch and remove CSS.
    stopped = (62, 62, 62, 63, 62) if interruptions else (62, 63, 62)
    panel = {}
    assert work.is_dir() and not work.is_symlink() and not any(work.iterdir())
    assert not work.resolve().is_relative_to(args.media.resolve(strict=True))
    proxy, recover, navigate = upgrade._proxy, upgrade.verify_recovered, upgrade._portal_navigation
    course_setup, check_release = upgrade._course, upgrade._check_release
    temporary = switch.TemporaryDirectory
    checks = {'starts': []}
    replies = baseline._RestoreReplies()
    receipt_lookup = {}
    courses, stored, scores, boards = [], [], [], []

    @contextmanager
    def installation(*, prefix, dir):
        # The interruption probes require the original ag-setup-* directory.
        # Check again after the final HTTPS shutdown, just before cleanup.
        assert (prefix, dir) == ('ag-setup-', '/tmp')
        with temporary(prefix=prefix, dir=dir) as tmp:
            yield tmp
            assert len(stored) == len(stopped)
            assert inspect_files(Path(tmp).resolve() / 'server', *courses[0]) == stored[0]

    def observed_course(*a, **kw):
        state = course_setup(*a, **kw)
        courses.append((state.course, state.assignment))
        return state

    def stopped_release(root, expected, release, env):
        check_release(root, expected, release, env)
        number = stopped[len(stored)]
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
            checks['starts'].append(baseline._probe(root, web, number))
            yield

    def observed_navigation(root, teacher, student, course, **kw):
        report = navigate(root, teacher, student, course, **kw)
        (expected_course, assignment), = courses
        assert course == expected_course
        overview = teacher.request(f'/courses/{course}/instructor')
        assert b'data-testid="overview-section"' in overview and '접수 1건'.encode() in overview
        assert b'data-faculty-scope=' in overview and f'/submissions?assignment_id={assignment}'.encode() in overview
        field.check_faculty(teacher, overview, 60)  # These versions retain the same faculty menu.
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
            raw = owner.request('/instructor/operations')
            assert '웹 답안 요청 · 서버 시작 후 누적'.encode() in raw
            assert 'submission_requests' not in status['overview'] and b'<div data-ops-submissions hidden>' in raw
            panel.update(admin_visible=True, empty_counters_hidden=True)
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

    # Keep .62's exact restore/launch checks. Scope the new version numbers
    # and extra module checks to this trial, leaving all installers intact.
    with ExitStack() as stack:
        stack.enter_context(patch.multiple(baseline, VERSIONS=VERSIONS, READERS=READERS,
                                            inspect_receipt_files=_installed))
        stack.enter_context(_lookups(receipt_lookup))
        stack.enter_context(patch.object(account, 'VERSIONS', VERSIONS))
        stack.enter_context(patch.object(switch, 'TemporaryDirectory', installation))
        stack.enter_context(patch.object(field.seat.assets, '_route', field.seat.seat_route))
        stack.enter_context(patch.object(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, 62, 63)))
        for driver in (account.install, switch, upgrade):
            stack.enter_context(patch.object(driver, 'compact_release', VERSIONS.__getitem__))
        stack.enter_context(patch.multiple(upgrade, _proxy=observed_proxy, _course=observed_course,
                                           _check_release=stopped_release, verify_recovered=observed_recovery,
                                           _portal_navigation=observed_navigation, json=replies))
        assert upgrade.reviewed_pair(63) == (previous, current) and current.WHEEL != previous.WHEEL
        assert previous.ARCHIVES == current.previous.ARCHIVES and previous.VERSION == current.previous.VERSION
        sums = _read(ROOT / "docs/testing/assets/compact62/SHA256SUMS", 4096)
        compact = args.media / f"Autograde-Compact-{previous.VERSION}"
        assert sha256(sums).hexdigest() == previous.SUMS_PIN and _read(compact / "SHA256SUMS", 4096) == sums
        # switch.compact_inputs verifies the exact ZIP and server archive
        # against the reviewed hashes before unpacking into the scratch tree.
        update = args.media / f'Autograde-Portal-Update-{current.VERSION}' / current.UPDATE
        options = SimpleNamespace(media=args.media, release=63, cache_release=62, edition=args.edition,
                                  operator_status=False, interruptions=interruptions, update=update,
                                  sha256=current.DELIVERIES[current.UPDATE])
        report = switch.run(options, work)

    assert [s['release'] for s in checks['starts']] == [VERSIONS[n].VERSION for n in STARTS]
    assert [s['lookup_enabled'] for s in checks['starts']] == [False, False, True, False]
    assert checks['admin']['grant_from_backup'] and checks['faculty_history_denied'] == 403
    assert report['ok'] and report['clean_stops'] == 4 and report['rollback']['resubmission_preserved']
    assert panel and report['interruption_recovery'] is interruptions
    assert report['missing_css_recovery'] is interruptions
    assert len(replies.observed) == len(READERS) and len(boards) == 1
    assert scores == [[100, 60], [60, 100]]
    guard = dict(installed_guard_matched=True, anonymous_status=401, authenticated_status=200, no_store=True,
                 nonrenewing_reads=True, renewal_csrf_required=True, stale_session=401, bootstrap_scope_matched=True,
                 old_scope_rejected=True, browser=None)
    operations = dict(anonymous=401, teacher=403, administrator=200, logged_out=401,
                      no_store=True, read_only=True, session_scope=True, nonrenewing=True,
                      student_navigation=True, student_scores=scores[0], browser=None,
                      verified_backup_baseline=True, faculty_caption=True)
    return dict(report, update_only=True, operator_status_tested=False,
                submission_diagnostics=panel, receipt_lookup=receipt_lookup,
                account_checks=checks, faculty_seat=guard, operations_board=operations,
                course_start=dict(after_restore_or_upgrade=1, prior_faculty_menu_restored=True),
                ide_files_preserved=dict(versions=2, published_vsix=1, verified_after_both_switches=True),
                restore_readers=replies.observed, ide_backup_status=boards[0],
                student_latest_and_previous_best=scores)


if __name__ == '__main__':
    with patch.multiple(field.account, trial=run, current=current, __doc__=__doc__):
        raise SystemExit(field.account.main())
