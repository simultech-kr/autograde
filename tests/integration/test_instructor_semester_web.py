"""Real instructor HTTP navigation, snapshot downloads, and permission fences."""
import base64
import csv
import io
import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import parse_qs, urlencode, urlsplit

from autograde.domain import utc_iso
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from test_course_portal import portal, request
from test_instructor_download_http import attach_admin, BASE, read_zip
from test_instructor_portal import Elements
from test_instructor_submission_review import submit, AUTH

ROOT = BASE + '/semester-results'


def _get(portal, url, auth=AUTH):
    return request(portal[0], url, authorization=auth)


def _find(body, path, **params):
    for anchor in Elements(body.decode()).all('a'):
        url = anchor.get('href', '')
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        if parsed.path == path and all(query.get(key) == [value] for key, value in params.items()):
            return url
    raise AssertionError(f'missing link {path}, {params}')


def _csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))


def _extra(state, number=2, *, opens_at=None):
    original = asdict(state.get_bundle_assignment('asn_come3105'))
    del original['created_at'], original['updated_at']
    original.update(assignment_id=f'extra{number:02}', assignment_key=f'lab{number:02}', title=f'보충 과제 {number}')
    if opens_at is not None:
        original['opens_at'] = opens_at
    state.register_bundle_assignment_release(**original)


def _selections(page):
    return [link['href'].split('#')[0] for link in Elements(page.decode()).all('a')
            if link.get('href', '').endswith('#semester-selection')]


def test_opening_an_assignment_updates_csv_zip_and_expires_preview_links(portal, tmp_path, monkeypatch):
    _, admin = attach_admin(portal, tmp_path)
    state = admin.state
    sid, _, _ = submit(portal, tmp_path, {'main.cpp': b'// completed\n'})
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='finished', score=8, max_score=10)
    state.publish_bundle_result(sid)
    opens = datetime.now(timezone.utc) + timedelta(hours=1)
    _extra(state, opens_at=opens)
    clock = opens - timedelta(microseconds=1)
    monkeypatch.setattr('autograde.semester_results.utc_iso', lambda: utc_iso(clock))

    def downloads(policy, expected_keys):
        status, _, page = _get(portal, ROOT + '?policy=' + policy)
        assert status == 200
        assert 'IDE와 학생 포털에서 접수한 공식 제출' in page.decode()
        assert '예제 실행, 직접 입력 연습과 자동 저장은 제외' in page.decode()
        links = [_find(page, ROOT + '/' + path, scope='all') for path in ('grades.csv', 'submissions.zip')]
        data, archive = [_get(portal, link) for link in links]
        assert data[0] == archive[0] == 200
        files = read_zip(archive[2])
        assert files['grades.csv'] == data[2] and b'// completed\n' in files.values()
        manifest = json.loads(files['manifest.json'])
        assert [a['assignment_key'] for a in manifest['assignments']] == expected_keys
        assert manifest['students'][0]['cells'][0]['submission_id'] == sid
        row, = _csv(data[2])
        assert ('보충 과제 2' in page.decode()) == ('lab02' in expected_keys)
        assert list(row) == ['학번', '이름', *(a['title'] for a in manifest['assignments']), '총점']
        assert manifest['students'][0]['total_max'] == 10 * len(expected_keys)
        assert float(row['come3105 실습']) == 8
        if 'lab02' in expected_keys:
            assert manifest['students'][0]['cells'][1]['status'] == '미제출'
        return links, row

    stale = []
    for policy in ('latest', 'best'):
        links, row = downloads(policy, ['lab01'])
        assert float(row['총점']) == 8
        stale.extend(links)
    clock = opens
    for link in stale:
        status, headers, _ = _get(portal, link)
        assert status == 409 and 'Content-Disposition' not in headers
    for policy in ('latest', 'best'):
        _, row = downloads(policy, ['lab01', 'lab02'])
        assert row['보충 과제 2'] == row['총점'] == ''


def test_selected_assignments_bound_to_course_and_every_download_scope(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    ui.students.add_student('come3105', student_key='0007', password='123456')
    sid, _, _ = submit(portal, tmp_path, {'main.cpp': b'// original\n'})
    _extra(admin.state)
    _, _, page = _get(portal, ROOT + '?policy=best&q=2026')
    exclude_first, only_first, exclude_second, only_second = _selections(page)
    assert '정산 범위 · 과제 2 / 2개'.encode() in page
    status, _, selected = _get(portal, exclude_second)
    assert status == 200 and '정산 범위 · 과제 1 / 2개'.encode() in selected
    assert '점검 필요 · 학생 1명 · 1건'.encode() in selected
    assert '검색 결과 1명'.encode() in selected
    assert '개 · 공개 최고점</p>'.encode() in selected
    best_csv = _find(selected, ROOT + '/grades.csv', scope='all')
    assert parse_qs(urlsplit(best_csv).query)['policy'] == ['best']
    # The all-student export ignores the search and keeps only the selected score column.
    best_rows = _csv(_get(portal, best_csv)[2])
    assert [row['학번'] for row in best_rows] == ['0007', '20260001']
    assert list(best_rows[0]) == ['학번', '이름', 'come3105 실습', '총점']
    assert all(row['come3105 실습'] == row['총점'] == '' for row in best_rows)
    fields = parse_qs(urlsplit(exclude_second).query)
    assert '정산 범위 · 과제 1 / 2개'.encode() in _get(portal, only_first)[2]
    params = {'policy': 'latest', 'selection': fields['selection'][0], 'q': '2026'}
    status, _, latest = _get(portal, ROOT + '?' + urlencode(params))
    assert status == 200
    assert any(i.get('name') == 'selection' and i['value'] == params['selection']
               for i in Elements(latest.decode()).all('input'))
    for scope in ('all', 'page', 'student'):
        csv_url = _find(latest, ROOT + '/grades.csv', scope=scope) if scope != 'student' else None
        zip_url = _find(latest, ROOT + '/submissions.zip', scope=scope)
        if scope == 'student':
            identifier = parse_qs(urlsplit(zip_url).query)['student'][0]
            detail_url = _find(latest, ROOT, student=identifier)
            status, _, detail = _get(portal, detail_url)
            assert status == 200 and '보충 과제'.encode() not in detail
            csv_url = _find(detail, ROOT + '/grades.csv', scope=scope)
        status, _, raw = _get(portal, csv_url)
        assert status == 200 and '보충 과제'.encode() not in raw
        status, _, zipped = _get(portal, zip_url)
        files = read_zip(zipped)
        manifest = json.loads(files['manifest.json'])
        assert status == 200 and files['grades.csv'] == raw
        assert len(manifest['students']) == (2 if scope == 'all' else 1)
        assert [a['assignment_key'] for a in manifest['assignments']] == ['lab01']
        assert sid.encode() in files['manifest.json'] and b'// original\n' in files.values()
    _, _, other = _get(portal, exclude_first.replace('policy=best', 'policy=latest'))
    assert '점검 필요 ·'.encode() not in other
    other_files = read_zip(_get(portal, _find(other, ROOT + '/submissions.zip', scope='all'))[2])
    assert sid.encode() not in other_files['manifest.json'] and not any(k.endswith('main.cpp') for k in other_files)
    token = params['selection']
    for altered in (zip_url.replace(token, 'unknown'), zip_url.replace('&selection=' + token, ''),
                    zip_url.replace(token, parse_qs(urlsplit(only_second).query)['selection'][0]),
                    zip_url.replace('come3105', 'come2201')):
        status, headers, _ = _get(portal, altered)
        assert status == 409 and 'Content-Disposition' not in headers
    _extra(admin.state, 3)
    for stale in (zip_url, csv_url, exclude_second):
        status, headers, _ = _get(portal, stale)
        assert status == 409 and 'Content-Disposition' not in headers


def test_selected_columns_page_navigation_does_not_trim_unseen_assignments(portal, tmp_path):
    _, admin = attach_admin(portal, tmp_path)
    for index in range(2, 22):
        _extra(admin.state, index)
    _, _, page = _get(portal, ROOT)
    status, _, second = _get(portal, _selections(page)[-1])
    assert status == 200 and '보충 과제 21'.encode() in second
    status, _, selected = _get(portal, _selections(second)[0])
    assert status == 200 and '과제 20 / 21개'.encode() in selected
    _, _, csv_file = _get(portal, _find(selected, ROOT + '/grades.csv', scope='all'))
    keys = _csv(csv_file)[0]
    assert list(keys) == ['학번', '이름', 'come3105 실습', *(f'보충 과제 {i}' for i in range(2, 21)), '총점']


def test_best_grade_keeps_its_source_and_invalidates_pre_pending_receipt_links(portal, tmp_path):
    _, admin = attach_admin(portal, tmp_path)
    state = admin.state
    sid, token, _ = submit(portal, tmp_path, {'main.cpp': b'first source'})
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='grade-first', score=8, max_score=10)
    state.publish_bundle_result(sid)
    _extra(state)
    _, _, page = _get(portal, ROOT + '?policy=best')
    selection = _selections(page)[1]
    _, _, page = _get(portal, selection)
    assert '점검 필요 ·'.encode() not in page
    first_zip = _find(page, ROOT + '/submissions.zip', scope='all')
    first_csv = _find(page, ROOT + '/grades.csv', scope='all')
    first_check = _find(page, ROOT + '/check.html', scope='all')
    new = tmp_path / 'new'
    new.mkdir()
    (new / 'main.cpp').write_bytes(b'second source')
    artifact = portal[4].create_from_directory(new, kind='submission')
    response = portal[2]['come3105'].submit_bundle(token, 'second-semester-attempt', 'asn_come3105',
        io.BytesIO(artifact.path.read_bytes()), artifact.compressed_bytes)
    latest_id = response['submission']['submission_id']
    state.transition_bundle_submission(latest_id, 'queued')
    for link in (first_zip, first_csv, first_check):
        status, headers, stale = _get(portal, link)
        assert status == 409 and 'Content-Disposition' not in headers
        assert _find(stale, ROOT, policy='best') == selection
    status, _, updated = _get(portal, selection)
    assert status == 200 and '점검 필요 · 학생 1명 · 1건'.encode() in updated
    selected = _find(updated, ROOT + '/submissions.zip', scope='student')
    student_id = parse_qs(urlsplit(selected).query)['student'][0]
    status, _, detail = _get(portal, _find(updated, ROOT, student=student_id))
    assert status == 200 and '최신 접수 · 채점 대기'.encode() in detail
    assert _find(detail, BASE + '/submissions/' + latest_id)
    assert _find(detail, BASE + '/submissions/' + sid + '/download.zip')
    files = read_zip(_get(portal, selected)[2])
    row, = _csv(files['grades.csv'])
    assert list(row) == ['학번', '이름', 'come3105 실습', '총점']
    assert float(row['come3105 실습']) == float(row['총점']) == 8
    assert json.loads(files['manifest.json'])['review_count'] == 1
    assert b'first source' in files.values() and b'second source' not in files.values()
    cell, = json.loads(files['manifest.json'])['students'][0]['cells']
    assert cell['submission_id'] == sid and cell['latest']['submission_id'] == latest_id
    assert cell['latest']['state'] == 'queued' and cell['needs_review']


def test_checker_pins_both_downloads_for_each_policy_and_scope_without_student_data(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    ui.courses.update_course('come3105', name='비공개 교과목 이름')
    ui.students.add_student('come3105', student_key='private0007', password='123456', name='비공개 테스트 이름')
    ui.students.add_student('come3105', student_key='20269999', password='654321')
    sid, token, _ = submit(portal, tmp_path, {'main.cpp': b'// private-source-sentinel\n'})
    state = admin.state
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='grade-check', score=7.375, max_score=10)
    state.publish_bundle_result(sid)
    _extra(state)
    for policy in ('latest', 'best'):
        _, _, page = _get(portal, ROOT + '?policy=' + policy + '&q=2026')
        status, _, preview = _get(portal, _selections(page)[1])
        assert status == 200
        student_link = _find(preview, ROOT + '/submissions.zip', scope='student')
        identifier = parse_qs(urlsplit(student_link).query)['student'][0]
        status, _, detail = _get(portal, _find(preview, ROOT, student=identifier))
        assert status == 200
        for scope in ('all', 'page', 'student'):
            screen = detail if scope == 'student' else preview
            csv_url, zip_url, check_url = [_find(screen, ROOT + '/' + name, scope=scope)
                                            for name in ('grades.csv', 'submissions.zip', 'check.html')]
            assert urlsplit(csv_url).query == urlsplit(zip_url).query == urlsplit(check_url).query
            status, headers, checker = _get(portal, check_url)
            assert status == 200
            assert headers['Cache-Control'] == 'no-store' and headers['X-Content-Type-Options'] == 'nosniff'
            assert headers['Content-Type'] == 'application/octet-stream'
            status_csv, _, grades = _get(portal, csv_url)
            status_zip, _, archive = _get(portal, zip_url)
            files = read_zip(archive)
            assert status_csv == status_zip == 200 and files['grades.csv'] == grades
            manifest = json.loads(files['manifest.json'])
            assert manifest['policy'] == policy and sid.encode() in files['manifest.json']
            assert len(_csv(grades)) == {'all': 3, 'page': 2, 'student': 1}[scope]
            assert b'7.375' in grades and sid.encode() not in grades
            settings, _ = json.JSONDecoder().raw_decode(checker.decode().split('\nconst settings=', 1)[1])
            assert settings == {'expected': {
                'csv': 'sha256:' + sha256(grades).hexdigest(),
                'archive': 'sha256:' + sha256(archive).hexdigest(),
                'scope': scope, 'policy': policy}}
            assert headers['Content-Disposition'] == (
                'attachment; filename="Autograde-Check-' + sha256(archive).hexdigest()[:12] + '.html"')
            for private in ('20260001', '20269999', 'private0007', '비공개 테스트 이름', 'come3105',
                            '비공개 교과목 이름', sid, token, '7.375', 'private-source-sentinel', manifest['snapshot_id']):
                assert private.encode() not in checker
            assert _get(portal, check_url.replace('come3105', 'come2201'))[0] == 409
        assert _get(portal, check_url, None)[0] == 401
        assert request(portal[0], check_url, token=token)[0] == 401
        assert _get(portal, check_url.replace('scope=student', 'scope=all'))[0] == 400
        other = 'latest' if policy == 'best' else 'best'
        assert _get(portal, check_url.replace('policy=' + policy, 'policy=' + other))[0] == 409


def test_missing_checker_asset_or_original_never_returns_a_partial_download(portal, tmp_path, monkeypatch):
    from autograde import semester_check
    ui, _ = attach_admin(portal, tmp_path)
    submit(portal, tmp_path)
    _, _, page = _get(portal, ROOT)
    check_url = _find(page, ROOT + '/check.html', scope='all')
    def unavailable(_):
        raise FileNotFoundError('private-checker-path')
    with monkeypatch.context() as patch:
        patch.setattr(semester_check, '_asset', unavailable)
        status, headers, body = _get(portal, check_url)
        assert status == 503 and 'Content-Disposition' not in headers
        assert b'private-checker-path' not in body and b'checker_unavailable' in body
    # The service factory now uses a different, empty bundle store.
    monkeypatch.setattr(ui, 'bundle_store', None)
    status, headers, body = _get(portal, check_url)
    assert status == 503 and 'Content-Disposition' not in headers
    assert '제출 원본 확인 필요'.encode() in body and str(tmp_path).encode() not in body


def test_checker_and_zip_fail_closed_when_bundle_service_cannot_start(portal, tmp_path, monkeypatch):
    from autograde import instructor_semester_web as web
    from autograde.platform_bundle import BundleStorageError

    attach_admin(portal, tmp_path)
    submit(portal, tmp_path)
    _, _, page = _get(portal, ROOT)
    for error in (PermissionError, BundleStorageError):
        def unavailable(_, failure=error):
            raise failure('private-bundle-root')

        monkeypatch.setattr(web, '_services', unavailable)
        for route in ('check.html', 'submissions.zip'):
            status, headers, body = _get(portal, _find(page, ROOT + '/' + route, scope='all'))
            assert status == 503 and 'Content-Disposition' not in headers
            assert b'private-bundle-root' not in body
        assert _get(portal, _find(page, ROOT + '/grades.csv', scope='all'))[0] == 200


def test_links_download_same_selected_results_and_actual_receipt(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    sid, token, _ = submit(portal, tmp_path, {'main.cpp': b'// original\n'})
    ui.students.add_student('come3105', student_key='0007', password='123456', name='<경계>')
    assert ROOT.encode() in _get(portal, BASE)[2]
    status, _, page = _get(portal, ROOT)
    assert status == 200 and '&lt;경계&gt;'.encode() in page
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    zip_url = _find(page, ROOT + '/submissions.zip', scope='all')
    assert all('download' not in a for a in Elements(page.decode()).all('a')
               if a.get('href', '').startswith(ROOT + '/'))
    assert _get(portal, csv_url, None)[0] == 401
    assert request(portal[0], zip_url, token=token)[0] == 401
    status, headers, raw = _get(portal, csv_url)
    assert status == 200 and headers['Content-Type'] == 'text/csv; charset=utf-8'
    assert headers['Cache-Control'] == 'no-store' and headers['Content-Disposition'].startswith('attachment;')
    rows = _csv(raw)
    assert {row['학번'] for row in rows} == {'0007', '20260001'}
    assert '개 · 최신 제출</p>'.encode() in page
    assert list(rows[0]) == ['학번', '이름', 'come3105 실습', '총점']
    assert sid not in raw.decode()
    status, headers, zipped = _get(portal, zip_url)
    assert status == 200 and headers['Content-Type'] == 'application/zip'
    files = read_zip(zipped)
    assert files['grades.csv'] == raw
    assert b'// original\n' in files.values()
    report = json.loads(files['manifest.json'])
    assert report['policy'] == 'latest'
    student = next(s for s in report['students'] if s['student_key'] == '20260001')
    assert student['cells'][0]['submission_id'] == sid
    status, _, selected = _get(portal, ROOT + '?policy=best&q=0007')
    assert status == 200
    filenames = []
    for scope, expected in [('all', 2), ('page', 1), ('student', 1)]:
        url = _find(selected, ROOT + '/submissions.zip', scope=scope)
        status, headers, result = _get(portal, url)
        filenames.append(headers['Content-Disposition'])
        members = read_zip(result)
        assert status == 200 and len(_csv(members['grades.csv'])) == expected
        assert not any(path.endswith('main.cpp') for path in members)
    assert len(set(filenames)) == 3 and 'student-0007' in filenames[-1]
    single = _find(selected, ROOT + '/submissions.zip', scope='student')
    assert _get(portal, single.replace('scope=student', 'scope=all'))[0] == 400
    assert _get(portal, csv_url.replace('policy=latest', 'policy=best'))[0] == 409
    ui.students.add_student('come3105', student_key='0008', password='654321')
    for old_link in [csv_url, zip_url, single]:
        status, headers, message = _get(portal, old_link)
        assert status == 409 and '최신 정산 결과 열기'.encode() in message
        assert 'Content-Disposition' not in headers


def test_oversized_zip_recovers_through_same_review_and_specific_receipt(portal, tmp_path, monkeypatch):
    attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _, _, page = _get(portal, ROOT)
    url = _find(page, ROOT + '/submissions.zip', scope='student')
    monkeypatch.setattr(InstructorSubmissionDownloads, 'MAX_BATCH_SUBMISSIONS', 0)
    status, headers, error = _get(portal, url)
    assert status == 413 and 'Content-Disposition' not in headers
    status, headers, _ = _get(portal, url.replace('submissions.zip', 'check.html'))
    assert status == 413 and 'Content-Disposition' not in headers
    fields = parse_qs(urlsplit(url).query)
    detail_url = _find(error, ROOT, snapshot=fields['snapshot'][0], student=fields['student'][0])
    status, _, detail = _get(portal, detail_url)
    assert status == 200
    exact = _find(detail, BASE + f'/submissions/{sid}/download.zip')
    assert _get(portal, exact)[0] == 200


def test_scope_roles_archive_and_mid_download_revocation(portal, tmp_path, monkeypatch):
    ui, admin = attach_admin(portal, tmp_path)
    identities = InstructorIdentityStore(tmp_path / 'semester-teachers.sqlite3')
    identities.initialize()
    ui.identities = identities
    password = 'synthetic-semester-password'
    def account(name, role):
        identities.create(name, name, role, password)
        identities.set_grant(name, 'come3105', allowed=True)
        return 'Basic ' + base64.b64encode((name + ':' + password).encode()).decode()
    teacher, assistant = account('teacher', 'instructor'), account('helper', 'assistant')
    assert _get(portal, ROOT.replace('come3105', 'come2201'), teacher)[0] == 404
    assert ROOT.encode() not in _get(portal, BASE, assistant)[2]
    assert _get(portal, ROOT, assistant)[0] == 403
    status, _, page = _get(portal, ROOT, teacher)
    assert status == 200
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    zip_url = _find(page, ROOT + '/submissions.zip', scope='all')
    check_url = _find(page, ROOT + '/check.html', scope='all')
    assert _get(portal, check_url, assistant)[0] == 403
    original = InstructorSubmissionDownloads.semester
    def revoked(*args):
        result = original(*args)
        identities.set_grant('teacher', 'come3105', allowed=False)
        return result
    monkeypatch.setattr(InstructorSubmissionDownloads, 'semester', revoked)
    for url in (zip_url, check_url):
        status, headers, _ = _get(portal, url, teacher)
        assert status == 404 and 'Content-Disposition' not in headers
        identities.set_grant('teacher', 'come3105', allowed=True)
    monkeypatch.setattr(InstructorSubmissionDownloads, 'semester', original)
    from autograde import instructor_semester_web as web
    encode = web.semester_csv
    def archived(report):
        result = encode(report)
        with admin.state._write() as db:
            db.execute("UPDATE admin_courses SET status='archived' WHERE course_key='come3105'")
        return result
    monkeypatch.setattr(web, 'semester_csv', archived)
    status, headers, _ = _get(portal, csv_url, teacher)
    assert status == 409 and 'Content-Disposition' not in headers
    status, headers, _ = _get(portal, check_url, teacher)
    assert status == 409 and 'Content-Disposition' not in headers
    assert _get(portal, ROOT, teacher)[0] == 409
    assert ROOT.encode() not in _get(portal, BASE, teacher)[2]


def test_second_page_batch_has_exact_members_and_large_csv_uses_attachment_limit(portal, tmp_path, monkeypatch):
    _, admin = attach_admin(portal, tmp_path)
    for index in range(21):
        key = f'00{index:02d}'
        person = admin.state.upsert_local_student(student_key=key, auth_subject='local:' + key)
        admin.state.upsert_enrollment(student_id=person.id, course_key='come3105')
    status, _, page = _get(portal, ROOT + '?page=2')
    assert status == 200
    batch = _find(page, ROOT + '/grades.csv', scope='page', page='2')
    status, _, data = _get(portal, batch)
    assert status == 200 and [row['학번'] for row in _csv(data)] == ['0020', '20260001']
    csv_url = _find(page, ROOT + '/grades.csv', scope='all')
    from autograde import instructor_semester_web as web
    data = b'1,2\r\n' * 250000
    monkeypatch.setattr(web, 'semester_csv', lambda report: data)
    status, headers, raw = _get(portal, csv_url)
    assert status == 200 and headers['Content-Type'] == 'text/csv; charset=utf-8' and raw == data
    monkeypatch.setattr(web, '_CSV_LIMIT', len(data) - 1)
    status, headers, raw = _get(portal, csv_url)
    assert status == 413 and 'Content-Disposition' not in headers
    status, headers, _ = _get(portal, _find(page, ROOT + '/check.html', scope='all'))
    assert status == 413 and 'Content-Disposition' not in headers
