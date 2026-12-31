"""Run inside a freshly staged portal, on private loopback origins and disposable data only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_first_course as first
from board_mac_student import exercise
from board_seat_enrollment import STUDENTS, enroll_pair, get_score, issue


def detail_status(page, course, receipt):
    assert re.fullmatch(r'bsub_[A-Za-z0-9_-]+', receipt)
    path = f'/student/api/course/{course}/submissions/{receipt}'
    return page.evaluate("""async path => {
        const r = await fetch(path, {mode:'same-origin', credentials:'same-origin',
            redirect:'error', cache:'no-store', signal:AbortSignal.timeout(10000)});
        return r.status;
    }""", path)


def watch(pw, teacher, pages, session, base, assignment, bundle, output):
    course = base.split('/')[2]
    assert teacher.goto(base).ok
    teacher.bring_to_front()
    teacher.locator(f'a[href="{base}?view=board"]').first.click()
    board = teacher.locator('[data-course-board]')
    lesson = board.locator('[data-board-list] .cb-lesson')
    expect(lesson).to_have_attribute('data-assignment', assignment)
    expect(lesson.locator('.cb-rate strong')).to_have_text('전체 제출 0명 / 2명')
    expect(lesson.locator('[data-count=accepted]')).to_have_text('0명')
    expect(board.locator('[data-board-mode]')).to_have_text('10초마다 자동 확인')
    assert all(get_score(p, course, assignment) is None for p in pages.values())
    history = {student: [] for student in STUDENTS}
    accepted = set()
    events = []
    versions = set()
    cross_checks = 0
    live = []
    teacher.on('response', lambda r: live.append(r.status) if r.url.endswith('/overview/live') else None)

    def claim(student):
        assert student not in accepted
        return issue(pages[student], course, assignment, session.api_origin)

    def observe(student, stage, receipt, score, previous_best):
        nonlocal cross_checks
        assert stage in ('accepted', 'graded')
        who = 'A' if student == STUDENTS[0] else 'B'
        if stage == 'accepted':
            assert receipt is None and student not in accepted
            accepted.add(student)
        else:
            assert student in accepted
            history[student].append((receipt, score))
        for number, attempts in history.items():
            result = get_score(pages[number], course, assignment)
            if not attempts:
                assert result is None
                continue
            latest, current = attempts[-1]
            old_id, old = max(attempts[:-1], key=lambda x:x[1], default=(None, None))
            assert (result['submission_id'], result['score']) == (latest, current)
            assert (result['previous_best_id'], result['previous_best_score']) == (old_id, old)
            assert re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', result['code_version'])
            if number == student:
                assert previous_best == old
                if who == 'A':
                    assert result['code_version'] not in versions
                    versions.add(result['code_version'])
                other, = [p for key, p in pages.items() if key != student]
                assert detail_status(pages[student], course, receipt) == 200
                assert detail_status(other, course, receipt) == 404
                cross_checks += 1

        teacher.bring_to_front()
        if not events:
            # Verify the first IDE acceptance arrives without a refresh button.
            expect(lesson.locator('[data-count=accepted]')).to_have_text('1명', timeout=22000)
            assert 200 in live
            board.locator('[data-board-pause]').click()
            expect(board).to_have_attribute('data-state','paused')
        with teacher.expect_response('**' + base + '/overview/live', timeout=15000) as seen:
            board.locator('[data-board-refresh]').click()
        res = seen.value
        assert res.ok and 'no-store' in res.headers['cache-control'] and not res.header_value('set-cookie')
        expect(board.locator('[data-board-refresh]')).not_to_have_attribute('aria-disabled','true')
        payload = res.json()
        assert payload['course'] == course and payload['total'] == 1
        row, = payload['rows']
        sent = sum(bool(seq) for seq in history.values())
        counts = dict(accepted=len(accepted), resubmitted=sum(len(seq)>1 for seq in history.values()),
                      waiting=0, published=sent, errors=0)
        assert row == dict(assignment=assignment, title=row['title'], due=row['due'], submitted=sent,
                           enrolled=2, **counts)
        expect(lesson.locator('.cb-rate strong')).to_have_text(f'전체 제출 {sent}명 / 2명')
        expect(lesson.locator('.cb-rate span')).to_have_text(f'미제출 {2-sent}명' if sent < 2 else '전원 제출')
        for name, n in counts.items():
            expect(lesson.locator(f'[data-count="{name}"]')).to_have_text(f'{n}명')
        assert not any(k in board.inner_text() for k in (*STUDENTS,'bsub_','0점'))
        # Compare with the authoritative receipt ledger, not only a cached screen.
        rows = session.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
        assert {r.student_key for r in rows} == set(history)
        for item in rows:
            seq = history[item.student_key]
            assert item.submission_count == len(seq)
            if seq:
                assert (item.latest_submission_id, item.latest_score) == seq[-1]
        events.append(dict(seat=who, stage=stage, submitted=sent, missing=2-sent, **counts))
        if stage == 'graded' and (score == 0 or who == 'B'):
            lesson.screenshot(path=output / f'board-{who}.png', animations='disabled')
        print('OBSERVED', who, stage, len(events), flush=True)

    facts = exercise(pw, bundle, SimpleNamespace(public_base_url=session.origin),
                     SimpleNamespace(public_base_url=session.api_origin), session.proxy.ca_path,
                     output.parent / 'private-host', output, claim, observe)
    assert len(events)==6 and len(versions)==3 and cross_checks==4 and set(live)=={200}
    return dict(**facts, board=events, cross_checks=cross_checks, automatic_acceptance=True,
                portal_scores=True, dashboard_history=True, code_versions_a=len(versions))


def run(bundle, output):
    root = HERE.parents[1]
    assert root == Path.cwd() and output == root / 'screens'
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode
    assert bundle.name == 'Autograde IDE.app' and bundle.resolve(strict=True) == bundle
    assert os.getuid() == os.geteuid() != 0 and not os.environ.get('DOCKER_HOST')
    assert first.ROOT == root
    output.mkdir(mode=0o700)
    with first.first_course_server(root / 'web', first.IMAGE) as session, sync_playwright() as pw, pw.chromium.launch(
            channel='chrome', headless=True, chromium_sandbox=True,
            args=[first.certificate_flag(session.proxy), '--no-proxy-server']) as browser:
        errors = []

        def page():
            ctx = browser.new_context(base_url=session.origin, locale='ko-KR', service_workers='block',
                                      viewport={'width':1366,'height':930}, reduced_motion='reduce')
            ctx.set_default_timeout(14000)
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(session.origin+'/') else r.abort())
            ctx.on('weberror',lambda _:errors.append('page error'))
            return ctx.new_page()

        admin, teacher = page(), page()
        students = {s:page() for s in STUDENTS}
        with patch.object(first, 'capture', lambda *args:None):
            base, codes = first.create_class(admin, session)
            first.permission_setup(admin, session, base, codes, teacher, output)
            print('READY faculty',flush=True)
            enroll_pair(teacher, list(students.values()), base, output)
            print('READY enrolled',flush=True)
            assignment = first.publish(teacher, base, output, readiness=True)
            print('READY assignment',flush=True)
        report = watch(pw,teacher,students,session,base,assignment,bundle,output)
        assert not errors
    assert not session.paths.root.exists()
    with (output/'class.json').open('x') as stream:
        json.dump(report,stream,sort_keys=True)
    print('READY complete',flush=True)


if __name__ == '__main__':
    try:
        run(Path(sys.argv[1]), HERE.parents[1]/'screens')
    except BaseException as exc:
        # The controller accepts only fixed stage names and file/line numbers.
        import traceback
        trace = traceback.extract_tb(exc.__traceback__)
        for call in trace:
            if Path(call.filename).parent == HERE:
                print('FAILED', Path(call.filename).name, call.lineno, type(exc).__name__, flush=True)
        sys.exit(1)
