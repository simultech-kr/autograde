"""Two synchronized waves on a fresh, loopback-only institutional install."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_first_tariff import classroom, course
from demo_python_class import Browser
from institution_capacity import _login, _reconcile, _logout_portal
from institution_capacity_export import verify_exports
from institution_web_capacity import (
    WebSeat, _connect, _overview, _practice, _private_results, _restore_wave, _student_retries, _wave, _web_only)
from python_class_load import _setup_seats


def _verify_operations(owner, teacher, output):
    assert owner.goto('/instructor/operations').ok
    panel = owner.locator('#operations-workspaces')
    expect(panel.get_by_role('status')).to_contain_text('점검 전')
    panel.get_by_role('button', name='채점 작업 사본 점검').click()
    expect(panel.get_by_role('status')).to_contain_text('점검 완료')
    expect(panel.locator('dd').nth(0)).to_have_text('0개')
    expect(panel.locator('dd').nth(1)).to_have_text('0 B')
    timestamp = panel.locator('dd').nth(2).inner_text()
    assert timestamp and '미확인' not in timestamp
    course.capture(panel, 'operations', output)
    panel.get_by_role('button', name='채점 작업 사본 점검').click()
    expect(panel.locator('dd').nth(2)).to_have_text(timestamp)
    assert teacher.goto('/instructor/operations').status in (403, 404)
    expect(teacher.locator('#operations-workspaces')).to_have_count(0)
    print('PASS admin measurement matches disk, teacher excluded', flush=True)


def _check_backup(session, server, trial, roster, pins):
    from check_first_course_recovery import recover

    def reconnect(web, _api, course_key, student, pin, assignment):
        portal, csrf = _login({'Browser': Browser}, web, student, pin)
        scope = f'/student/api/course/{course_key}/assignments/{assignment}'
        overview, token, revision = _overview(portal, scope, course_key, student, assignment)
        first, last = roster[student]
        latest, = overview['latest']
        assert (latest['previous_best_id'], latest['previous_best_score']) == first[:2]
        assert [(r['submission_id'], r['score'], r['code_version']) for r in overview['history']] == [
            last[:3], first[:3]]
        return WebSeat(portal, csrf, scope, token, revision)

    # All paths are from the disposable fixture. No live target or archive option.
    with tempfile.TemporaryDirectory(dir=session.paths.root.parent) as directory:
        recover(session, None, Path(directory), receipts=2 * len(pins))
        assert not list(session.paths.workspaces.iterdir())
        _reconcile(session.state, trial, roster, web_users=pins)
        seats, _ = _setup_seats(reconnect, server, None, trial.course, trial.assignment, pins, True)
        result = _restore_wave(seats, trial, roster)
        with ThreadPoolExecutor(max_workers=len(pins)) as pool:
            list(pool.map(_logout_portal, seats))
    print('PASS verified backup, offline rehearsal, restore, fresh logins, score history and latest source', flush=True)
    return dict(receipts=2 * len(pins), history_checked=len(pins), **result)


def exercise(kit, output, count, *, require_clean=False):
    assert 20 <= count <= 40
    report = dict(synthetic=True, students=count, submitted=2*count, replays=2*len(range(0, count, 5)),
                  improved=(count+1)//2, regressed=count//2, retries={})
    sources = [(kit / f).read_bytes() for f in ('1-60.py', '2-100.py')]
    with classroom(kit, output, count) as (session, teacher, student, _, assignment, client, pins, base, owner):
        student.context.close()
        assert len(pins) == count == len(set(pins.values()))
        trial = SimpleNamespace(course=base.split('/')[2], assignment=assignment)
        admin = SimpleNamespace(state=session.state, runner_image=course.IMAGE)
        report['workers'] = session.proxy.configured_workers
        roster = {key: [] for key in pins}
        detail = base + '/assignments/' + assignment
        package = client.request(detail + '/downloads/practice.zip')
        seats, report['login'] = _setup_seats(lambda *a: _connect({'Browser': Browser}, *a),
                                               client.server, None, trial.course, assignment, pins, True)
        previous = dict(web_429=0, web_busy=0)

        def checkpoint(stage):
            nonlocal previous
            current = _student_retries(seats)
            report['retries'][stage] = {k: current[k] - previous[k] for k in current}
            previous = current
            print('PASS', stage, report['retries'][stage], flush=True)

        checkpoint('login')
        report['practice'] = _practice(seats, sha256(package).digest())
        checkpoint('practice')
        for second, stage in enumerate(('first', 'resubmit')):
            receipt, result, visible = _wave(admin, trial, seats, roster, sources, bool(second))
            report[stage] = dict(receipt_seconds=receipt, publication_seconds=result, visibility_seconds=visible)
            print(json.dumps(report[stage]), flush=True)
            checkpoint(stage)
        report['recovery'] = _restore_wave(seats, trial, roster)
        _private_results(seats, trial, next(iter(roster.values()))[-1])
        _web_only(admin.state, trial, pins)
        _reconcile(admin.state, trial, roster, web_users=pins)
        checkpoint('recovery')
        verify_exports(client, trial.course, assignment, roster)
        report['exports'] = ['latest', 'best']
        report['teacher_retries'] = client.retries_429
        print('PASS latest and best grade CSVs, ZIPs, manifests and source files', flush=True)
        # Count only regular files under our own temporary synthetic installation.
        # A workspace is not an original bundle and may include multiple files.
        sizes = {}
        for prefix in ('bsub_', 'bretry_', 'validation_'):
            folders = [p for p in session.paths.workspaces.glob(prefix + '*')
                       if not p.is_symlink() and p.is_dir()]
            files = [p for folder in folders for p in folder.rglob('*')
                     if not p.is_symlink() and p.is_file()]
            sizes[prefix] = dict(folders=len(folders), files=len(files),
                                 logical_bytes=sum(p.stat().st_size for p in files))
        report['scratch_before_teardown'] = sizes
        leftovers = sum(1 for _ in session.paths.workspaces.iterdir())
        report['entries_before_teardown'] = leftovers
        if require_clean:
            assert not leftovers, (sizes, leftovers)
            print('PASS no completed workspaces, staging directories or preparation locks', flush=True)
            _verify_operations(owner, teacher, output)
            report['admin_check'] = dict(folders=0, logical_bytes=0, teacher_denied=True)
        with ThreadPoolExecutor(max_workers=count) as pool:
            list(pool.map(_logout_portal, seats))
        checkpoint('logout')
        if require_clean:
            report['after_restore'] = _check_backup(session, client.server, trial, roster, pins)
    assert not session.paths.root.exists()
    report['cleanup'] = True
    (output / 'classroom.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('PASS temporary class removed', flush=True)


if __name__ == '__main__':
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit('Run with -IB, assertions enabled')
    parser = ArgumentParser()
    parser.add_argument('--kit', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--students', type=int, choices=range(20, 41), default=40)
    parser.add_argument('--require-clean', action='store_true')
    args = parser.parse_args()
    exercise(args.kit, args.evidence, args.students, require_clean=args.require_clean)
