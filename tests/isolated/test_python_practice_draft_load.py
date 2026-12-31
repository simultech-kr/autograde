"""Concurrent private drafts in a disposable classroom behind the institution proxy."""
import base64
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import secrets
import shutil
from threading import Barrier
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlencode

from institution_capacity import _logout_portal
from institution_web_capacity import _connect, _post, _visible
from python_class_load import _enroll, _seconds
from test_bicycle_portal import WORKSHOP
from test_python_https_classroom import _export, classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab


def _prepare(classroom_tls, size, tmp_path):
    demo, _, (web, _, course, _, existing, admin, _), teacher, base = classroom_tls
    installed = admin.paths.root / 'python-lab' / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    pins = _enroll(admin, course, size, existing)
    assignment = demo['publish'](teacher, base, course, admin)
    path = base + '/assignments/' + assignment
    detail = teacher.request(path)
    teacher.request(path + '/browser-setup', form={
        **{k:demo['field'](detail, k) for k in ('csrf', 'practice_revision', 'web_revision')},
        'confirm_practice':'yes', 'confirm_web':'yes'}, expected=(303,))
    return pins, assignment


def test_concurrent_practice_saves(classroom_tls, request, tmp_path):
    demo, _, (web, _, course, _, _, admin, _), _, _ = classroom_tls
    size = request.config.getoption('--classroom-size')
    pins, assignment = _prepare(classroom_tls, size, tmp_path)
    target = f'/student/api/course/{course}/assignments/{assignment}'
    clients, times = {}, {}

    def seat(student):
        client = demo['Browser'](web)
        csrf = client.request('/student/api/bootstrap')['result']['csrf']
        client.request('/student/api/login', form=dict(student_key=student, password=pins[student], csrf=csrf))
        page = client.request(target)['result']
        assert page['student_key'] == student
        item, = page['overview']['assignments']
        assert item['practice_draft'] is None
        clients[student] = (client, dict(csrf=page['csrf'], revision=item['web_submission_revision']))

    # Login is not part of the draft timings. Give every seat a separate
    # browser cookie and synchronize all saves, reads and deletes independently.
    with ThreadPoolExecutor(max_workers=min(size, 5)) as pool:
        list(pool.map(seat, pins))
    versions = {student:'none' for student in pins}
    with ThreadPoolExecutor(max_workers=size) as pool:
        for action in ('save','restore','delete'):
            ready = Barrier(size)

            def exercise(student):
                client, fields = clients[student]
                raw = ('# ' + student + '\n#').encode().ljust(32768, b'x')
                encoded = base64.urlsafe_b64encode(raw).decode().rstrip('=')
                values = dict(fields, action=action, version=versions[student])
                if action == 'save':
                    values['source'] = encoded
                ready.wait(timeout=15)
                begin = monotonic()
                result = client.request(target + '/practice-draft', form=values)['result']
                delay = monotonic() - begin
                assert result['student_key'] == student and result['assignment_id'] == assignment
                meta = result['practice_draft']
                if action == 'save':
                    assert 'source' not in result
                    versions[student] = meta['version']
                elif action == 'restore':
                    assert result['source'] == encoded and meta['version'] == versions[student]
                else:
                    assert meta is None and 'source' not in result
                return delay

            times[action] = _seconds(list(pool.map(exercise, pins)))
            if action == 'save':
                assert len(set(versions.values())) == size
    assert not any(client.retries_429 or client.retries_busy for client, _ in clients.values())
    with admin.state._connection() as db:
        for table in ('python_practice_drafts', 'bundle_submission_receipts', 'bundle_submission_requests'):
            assert not db.execute(f'SELECT 1 FROM {table} WHERE assignment_id=?', (assignment,)).fetchone()
    print('Private practice load', json.dumps(dict(students=size, bytes=32768, retries=0,
          seconds=times, receipts=0, remaining=0), sort_keys=True), flush=True)


def test_restored_drafts_to_gradebook(classroom_tls, request, tmp_path):
    """New sessions submit the retrieved bytes. Check the teacher's entire export."""
    _roundtrip(classroom_tls, request, tmp_path)


def _roundtrip(classroom_tls, request, tmp_path, *, pressure=None):
    """Optionally exercise draft status from a second tab during official submission."""
    demo, _, (web, api, course, _, existing, admin, _), teacher, base = classroom_tls
    size = request.config.getoption('--classroom-size')
    pins, assignment = _prepare(classroom_tls, size, tmp_path)
    trial = SimpleNamespace(course=course, assignment=assignment)
    original, fixed = [(WORKSHOP / 'instructor' / name).read_bytes() for name in ('partial.py', 'solution.py')]

    def login(student):
        return _connect(demo, web, api, course, student, pins[student], assignment)

    def draft(seat, action, version, **extra):
        fields = dict(csrf=seat.course_csrf, revision=seat.revision, action=action, version=version, **extra)
        return seat.portal.request(seat.scope + '/practice-draft', form=fields)['result']

    def handoff(student):
        first = login(student)
        mark = b'\n# ' + secrets.token_hex(8).encode() + b'\n'
        encoded = base64.urlsafe_b64encode(original + mark).decode().rstrip('=')
        meta = draft(first, 'save', 'none', source=encoded)['practice_draft']
        _logout_portal(first)
        if pressure:
            assert not first.portal.retries_429 and not first.portal.retries_busy
        second = login(student)
        result = draft(second, 'restore', meta['version'])
        assert result['source'] == encoded and result['practice_draft'] == meta
        return second, meta, result['source'], mark

    with ThreadPoolExecutor(max_workers=min(5, size)) as pool:
        seats = dict(zip(pins, pool.map(handoff, pins), strict=True))
    print('HTTPS · restored drafts on new logins', size, flush=True)
    prior, timings = {}, []
    for score in (60, 100):
        ready = Barrier(size * (2 if pressure else 1), timeout=30)

        def other_tab(student):
            seat, meta, _, _ = seats[student]
            # Start synchronized rather than waiting until grading has finished.
            ready.wait()
            return pressure(seat, student, meta)

        def submit(student):
            seat, meta, restored, mark = seats[student]
            code = original + mark if score == 60 else fixed + mark
            form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=secrets.token_hex(16),
                        source=restored if score == 60 else base64.urlsafe_b64encode(code).decode().rstrip('='))
            ready.wait()
            start = monotonic()
            receipt = _post(seat, form)
            accepted = monotonic() - start
            assert receipt['student_key'] == student and not receipt['replayed']
            sid = receipt['submission_id']
            stored = admin.state.get_bundle_receipt(sid)
            assert stored.runner_image == admin.runner_image
            record = (sid, score, stored.source_digest, code)
            _visible(seat, trial, student, record, prior.get(student))
            seen = monotonic() - start
            # Neither official hand-in may overwrite the private draft.
            assert draft(seat, 'restore', meta['version'])['source'] == restored
            if score == 100:
                assert draft(seat, 'delete', meta['version'])['practice_draft'] is None
            return record, accepted, seen

        with ThreadPoolExecutor(max_workers=ready.parties) as pool:
            tabs = list(pool.submit(other_tab, k) for k in pins) if pressure else []
            records, accepted, visible = zip(*pool.map(submit, pins), strict=True)
            for task in tabs:
                task.result()
        assert len({row[0] for row in records}) == len({row[2] for row in records}) == size
        dashboard = teacher.request(f'/instructor/api/v1/courses/{course}/results?' +
                                    urlencode(dict(assignment_id=assignment, page_size=100)))
        rows = {row['student_key']:row for row in dashboard['rows']}
        for student, record in zip(pins, records, strict=True):
            row = rows[student]
            assert (row['submission_id'], row['score']) == record[:2]
            if score == 100:
                best = row['previous_best']
                assert (best['submission_id'], best['score']) == prior[student][:2]
        prior = dict(zip(pins, records, strict=True))
        timings.append(dict(score=score, accepted=_seconds(accepted), visible=_seconds(visible)))
        print('HTTPS · results visible', score, size, flush=True)

    grades, manifest = _export(teacher, base, submitted=size, missing=len(existing))
    sheet = csv.reader(io.StringIO(grades.decode('utf-8-sig'), newline=''), strict=True)
    assert next(sheet) == ['학번', '이름', manifest['assignments'][0]['title'], '총점']
    for row, student in zip(sheet, manifest['students'], strict=True):
        key = student['student_key']
        assert row[:2] == [key, student['name']]
        if key in pins:
            assert list(map(float, row[2:])) == [100, 100]
        else:
            assert key in existing and row[2:] == ['', '']
    exported = {row['student_key']:row['cells'][0]['source_digest'] for row in manifest['students']
                if row['cells'][0]['has_receipt']}
    assert exported == {student:record[2] for student, record in prior.items()}
    with admin.state._connection() as db:
        for table, count in [('python_practice_drafts', 0), ('bundle_submission_receipts', size * 2)]:
            assert db.execute(f'SELECT count(*) FROM {table} WHERE assignment_id=?', (assignment,)).fetchone()[0] == count
    result = dict(students=size, receipts=size*2, seconds=timings,
                  remaining=0, exported=len(exported), missing=len(existing))
    if pressure:
        for seat, _, _, _ in seats.values():
            _logout_portal(seat)
            assert not seat.portal.retries_429 and not seat.portal.retries_busy
        result.update(previous_best_verified=size, student_retries=0, handovers=size)
    print('Draft gradebook', json.dumps(result, sort_keys=True), flush=True)
    return result
