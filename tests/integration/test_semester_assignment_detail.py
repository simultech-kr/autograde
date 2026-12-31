"""The semester detail page explains the selected scores without expanding the CSV."""
import base64
import io
import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from autograde.workspace import WorkspaceBuilder
from test_course_portal import connect, portal, request
from test_instructor_download_http import attach_admin, read_zip
from test_instructor_semester_web import ROOT, _csv, _extra, _find, _get, _selections
from test_student_results_download import ROSTER, _file, _published, _student_id


def _view(**params):
    return ROOT + '?' + urlencode({'view': 'assignment', **params})


def _follow_warning(portal, href):
    # Browser fragments scroll to the list but are never sent in the HTTP request.
    url, anchor = href.split('#')
    assert anchor == 'semester-matches'
    status, _, page = _get(portal, url)
    assert status == 200 and b'id="semester-matches"' in page
    return page


def test_unreleased_zero_visible_before_download_and_scoped_to_exact_csv(portal, tmp_path):
    from test_instructor_submission_review import submit

    ui, admin = attach_admin(portal, tmp_path)
    state = admin.state
    sid, _, _ = submit(portal, tmp_path, {'main.py': b'print(1)'})
    ui.students.add_student('come3105', student_key='0007', password='123456', name='Another')
    student = _student_id(state)
    other = _student_id(state, '0007')
    state.transition_bundle_submission(sid, 'queued')
    assert b'data-semester-unreleased' not in _get(portal, ROOT)[2]
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='awaiting', score=0, max_score=10)
    for policy in ('latest', 'best'):
        # A search narrows the page download, not the entire class download.
        status, _, home = _get(portal, ROOT + '?q=0007&policy=' + policy)
        assert status == 200 and b'20260001' not in home and home.count(b'data-semester-unreleased') == 1
        assert home.index(b'data-semester-unreleased') < home.index(b'data-testid="semester-scores"')
        assert '공개 전 점수 1건 · 학생 1명' in home.decode()
        assert ('아직 공개하지 않은 점수도 반영' if policy == 'latest' else '미공개 점수가 반영되지 않습니다') in home.decode()
        path = _find(home, ROOT, view='assignment', assignment_id='asn_come3105', status='unreleased', policy=policy)
        page = _follow_warning(portal, path)
        assert b'20260001' in page and b'Another' not in page
        assert '최신 점수 공개 전 · 1명' in page.decode()
        assert b'data-semester-unreleased' in _get(portal, _find(page, ROOT, student=student))[2]
        assert b'data-semester-unreleased' not in _get(portal, _find(home, ROOT, student=other))[2]
        scores = _csv(_get(portal, _find(home, ROOT + '/grades.csv', scope='all'))[2])
        total = next(s['총점'] for s in scores if s['학번'] == '20260001')
        assert (float(total) == 0 if policy == 'latest' else total == '')
        roster = _get(portal, ROSTER + '&policy=' + policy)[2]
        assert roster.count(b'data-student-unreleased') == 1
        personal = _get(portal, _find(roster, ROOT, view='students', student=student))[2]
        assert b'data-student-unreleased' in personal
        assert float(_csv(_get(portal, _file(personal, student))[2])[0]['최신 점수']) == 0
    _extra(state)
    exclude_first, only_first, _, _ = _selections(_get(portal, ROOT)[2])
    status, _, excluded = _get(portal, exclude_first)
    assert status == 200 and b'data-semester-unreleased' not in excluded
    assert '보충 과제 2' in _csv(_get(portal, _find(excluded, ROOT + '/grades.csv', scope='all'))[2])[0]
    status, _, selected = _get(portal, only_first)
    assert status == 200 and '분반 전체 · 공개 전 점수 1건' in selected.decode()
    state.publish_bundle_result(sid)
    assert b'data-semester-unreleased' not in _get(portal, ROOT)[2]
    assert b'data-student-unreleased' not in _get(portal, ROSTER)[2]


def test_revised_points_flag_only_the_affected_submissions_and_keep_original_exports(portal, tmp_path, monkeypatch):
    from autograde import instructor_semester_web as web
    from test_instructor_submission_review import submit

    ui, admin = attach_admin(portal, tmp_path)
    state = admin.state
    sid, _, _ = submit(portal, tmp_path, {'main.py': b'print(1)'})
    _published(state, sid, 10)
    fields = asdict(state.get_bundle_assignment('asn_come3105'))
    del fields['created_at'], fields['updated_at']
    admin.archive_release('come3105', 'asn_come3105')
    revised = tmp_path / 'revised-tests'
    revised.mkdir()
    (revised / 'tests.json').write_text(json.dumps({
        'mode': 'direct', 'language': 'python',
        'tests': [{'title': 'Quiz v2', 'weight': 100, 'input': '', 'output': '2\n', 'public': True}],
    }))
    digest = WorkspaceBuilder(tmp_path / 'workspaces').digest_instructor_tree(revised).sha256
    fields.update(assignment_id='revised', release_id='v2', title='Quiz v2', max_score=100,
                  dataset_digest=digest, data_path=str(revised))
    second = _publish_new_learner(portal, tmp_path, ui, state, fields)
    student = _student_id(state)
    other = _student_id(state, '0007')
    label = '배점 차이 · 제출 당시 10점 만점 / 대표 배점 100점'
    for policy in ('latest', 'best'):
        # Search hides the old submission, but class downloads include both students.
        status, _, home = _get(portal, ROOT + '?q=0007&policy=' + policy)
        assert status == 200 and b'20260001' not in home and '배점 차이 1건' in home.decode()
        path = _find(home, ROOT, view='assignment', assignment_id='revised', status='points', policy=policy)
        page = _follow_warning(portal, path)
        assert label in page.decode() and '배점 차이 1명' in page.decode()
        assert '채점 기준 차이 · 테스트 데이터' in page.decode()
        assert b'20260001' in page and b'Revised learner' not in page and b'10 / 10' in page
        history = _find(page, ROOT.rsplit('/', 1)[0] + '/submissions/' + sid)
        assert b'main.py' in _get(portal, history)[2]
        detail = _find(page, ROOT, student=student, policy=policy)
        assert label in _get(portal, detail)[2].decode()
        raw = _get(portal, _find(page, ROOT + '/grades.csv', scope='all'))[2]
        rows = _csv(raw)
        assert list(rows[0]) == ['학번', '이름', 'Quiz v2', '총점']
        assert [(r['학번'], float(r['Quiz v2']), float(r['총점'])) for r in rows] == [
            ('0007', 100, 100), ('20260001', 10, 10)]
        files = read_zip(_get(portal, _find(home, ROOT + '/submissions.zip', scope='all'))[2])
        assert files['grades.csv'] == raw and {b'print(1)', b'print(2)'}.issubset(files.values())
        manifest = json.loads(files['manifest.json'])
        assert manifest['review_count'] == 0
        previous = manifest['students'][1]['cells'][0]
        assert previous['submission_id'] == sid and previous['max_score'] == 10 and not previous['needs_review']
        for key, affected in ((student, True), (other, False)):
            status, _, personal = _get(portal, ROSTER + '&policy=' + policy + '&student=' + key)
            assert status == 200 and (label in personal.decode()) == affected
            assert (sid.encode() in personal) == affected and (second.encode() in personal) != affected

    # The shortcut keeps the assignment selection and opens the correct page when paginated.
    fields.update(assignment_id='extra', assignment_key='lab00', title='Quiz zero')
    state.register_bundle_assignment_release(**fields)
    home = _get(portal, ROOT)[2]
    exclude_extra, only_extra = _selections(home)[:2]
    excluded = _get(portal, only_extra)[2].decode()
    assert '배점 차이' not in excluded and '채점 기준 차이' not in excluded
    other_page = _get(portal, _view(assignment_id='extra'))[2]
    assert '다른 과제의 채점 기준 차이 1건' in other_page.decode()
    other_link = _find(other_page, ROOT, view='assignment', assignment_id='revised', status='basis')
    assert label in _follow_warning(portal, other_link).decode()
    selected = _get(portal, exclude_extra)[2]
    selection = parse_qs(urlsplit(exclude_extra).query)['selection'][0]
    link = _find(selected, ROOT, view='assignment', selection=selection, status='points')
    assert label in _follow_warning(portal, link).decode()
    monkeypatch.setattr(web, 'PAGE_SIZE', 1)
    for prefix in (ROOT + '?', ROSTER + '&'):
        roster = _get(portal, prefix + 'q=20260001')[2]
        jump = _find(roster, ROOT, student=student, page='2')
        assert urlsplit(jump).fragment == 'points-1'
        target = _get(portal, jump.split('#')[0])[2]
        assert b'id="points-1"' in target and label in target.decode()
        assert b'#basis-1' in roster and b'id="basis-1"' in target


def _publish_new_learner(portal, tmp_path, ui, state, fields):
    state.register_bundle_assignment_release(**fields)
    ui.students.add_student('come3105', student_key='0007', password='123456', name='Revised learner')
    credential = state.get_student_password_credential(student_key='0007', course_key='come3105')
    _, code = portal[2]['come3105'].create_authenticated_assignment_claim(credential, 'revised')
    _, session = connect(portal[1], code)
    source = tmp_path / 'second'
    source.mkdir()
    (source / 'main.py').write_bytes(b'print(2)')
    blob = portal[4].create_from_directory(source, kind='submission')
    status, _, data = request(portal[1], '/v1/assignments/revised/submissions', method='POST',
                              token=session['access_token'], raw=blob.path.read_bytes())
    assert status == 202
    second = json.loads(data)['submission']['submission_id']
    state.transition_bundle_submission(second, 'queued')
    state.transition_bundle_submission(second, 'running')
    points = fields['max_score']
    state.record_bundle_graded_result(second, result_id='second-grade', score=points, max_score=points)
    state.publish_bundle_result(second)
    return second


def test_revised_grader_at_same_points_warns_across_students_without_changing_exports(portal, tmp_path):
    from test_instructor_submission_review import submit

    ui, admin = attach_admin(portal, tmp_path)
    state = admin.state
    first, token, _ = submit(portal, tmp_path, {'main.py': b'print(9)'})
    _published(state, first, 9)
    repeat = tmp_path / 'repeat'
    repeat.mkdir()
    (repeat / 'main.py').write_bytes(b'print(4)')
    blob = portal[4].create_from_directory(repeat, kind='submission')
    status, _, data = request(portal[1], '/v1/assignments/asn_come3105/submissions', method='POST',
                              token=token, raw=blob.path.read_bytes(), idempotency_key='portal-submission-02')
    assert status == 202
    latest = json.loads(data)['submission']['submission_id']
    _published(state, latest, 4)
    fields = asdict(state.get_bundle_assignment('asn_come3105'))
    del fields['created_at'], fields['updated_at']
    original = fields['assessment_digest']
    admin.archive_release('come3105', 'asn_come3105')
    revised = tmp_path / 'revised-grader'
    revised.mkdir()
    (revised / 'grade.py').write_text('print("revised private assessment")\n')
    digest = WorkspaceBuilder(tmp_path / 'workspaces').digest_instructor_tree(revised).sha256
    fields.update(assignment_id='revised', release_id='v2', title='Quiz v2',
                  assessment_digest=digest, assessment_path=str(revised))
    current = _publish_new_learner(portal, tmp_path, ui, state, fields)
    old_id, new_id = _student_id(state), _student_id(state, '0007')
    for policy, chosen, score in [('latest', latest, 4), ('best', first, 9)]:
        status, _, home = _get(portal, ROOT + '?q=0007&policy=' + policy)
        assert status == 200 and b'20260001' not in home and '채점 기준 차이 1건' in home.decode()
        assert '배점 차이 1건' not in home.decode()
        path = _find(home, ROOT, view='assignment', assignment_id='revised', status='basis', policy=policy)
        page = _follow_warning(portal, path)
        assert '채점 기준 차이 1명' in page.decode()
        assert chosen.encode() in page and current.encode() not in page and b'Revised learner' not in page
        label = '채점 기준 차이 · 채점 프로그램'
        assert any(label in row for row in page.decode().split('</tr>') if '20260001' in row)
        detail = _get(portal, _find(page, ROOT, student=old_id, policy=policy))[2]
        assert label in detail.decode()
        raw = _get(portal, _find(page, ROOT + '/grades.csv', scope='all'))[2]
        rows = _csv(raw)
        assert list(rows[0]) == ['학번', '이름', 'Quiz v2', '총점']
        assert [(r['학번'], float(r['Quiz v2']), float(r['총점'])) for r in rows] == [
            ('0007', 10, 10), ('20260001', score, score)]
        files = read_zip(_get(portal, _find(home, ROOT + '/submissions.zip', scope='all'))[2])
        assert files['grades.csv'] == raw and {b'print(2)', f'print({score})'.encode()}.issubset(files.values())
        manifest = json.loads(files['manifest.json'])
        assert manifest['students'][1]['cells'][0]['submission_id'] == chosen
        assert all(k not in files['manifest.json'] for k in (b'assessment_digest', b'dataset_digest',
                                                             b'runner_image', b'basis_changes'))
        visible = [home, page, detail, *files.values()]
        for key, affected in ((old_id, True), (new_id, False)):
            status, _, personal = _get(portal, ROSTER + '&policy=' + policy + '&student=' + key)
            assert status == 200 and (label in personal.decode()) == affected
            personal_csv = _get(portal, _file(personal, key))[2]
            row, = _csv(personal_csv)
            assert float(row['점수']) == (score if affected else 10)
            archive = read_zip(_get(portal, _file(personal, key, 'submissions.zip'))[2])
            assert [v for k, v in archive.items() if k.endswith('/main.py')] == [
                f'print({score})'.encode() if affected else b'print(2)']
            visible.extend((personal, personal_csv, *archive.values()))
        for private in (original, digest, fields['runner_image']):
            assert all(private.encode() not in document for document in visible)


def test_changing_only_release_title_and_due_time_is_not_a_grading_change(portal, tmp_path):
    from test_instructor_submission_review import submit

    _, admin = attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _published(admin.state, sid, 7)
    fields = asdict(admin.state.get_bundle_assignment('asn_come3105'))
    del fields['created_at'], fields['updated_at']
    admin.archive_release('come3105', 'asn_come3105')
    fields.update(assignment_id='revised', release_id='v2', title='Revised title',
                  due_at=datetime.now(timezone.utc) + timedelta(days=3))
    admin.state.register_bundle_assignment_release(**fields)
    for policy in ('latest', 'best'):
        status, _, home = _get(portal, ROOT + '?policy=' + policy)
        assert status == 200 and '채점 기준 차이 1건' not in home.decode()
        status, _, page = _get(portal, _view(status='basis', assignment_id='revised', policy=policy))
        assert status == 200 and b'Revised title' in page and b'20260001' not in page
        assert sid.encode() not in page and '채점 기준 차이 1명' not in page.decode()


def test_review_by_assignment_keeps_all_students_export_and_scope(portal, tmp_path, monkeypatch):
    from autograde import instructor_semester_web as web
    from test_instructor_submission_review import submit

    ui, admin = attach_admin(portal, tmp_path)
    sid, _, _ = submit(portal, tmp_path)
    _published(admin.state, sid, 0)
    _extra(admin.state)
    ui.students.add_student('come3105', student_key='0007', password='123456', name='<sample>')
    status, _, home = _get(portal, ROOT)
    assert status == 200 and b'data-testid="semester-scores"' in home
    path = _find(home, ROOT, view='assignment', assignment_id='asn_come3105')
    status, headers, page = _get(portal, path)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    for label in ('반영 점수 / 배점', '0 / 10', '최신 접수 상태', '제출 ID', '최신 접수 ID',
                  '제출 이력 보기', '미제출', '점검 필요', '과제별 상세'):
        assert label in page.decode()
    assert b'&lt;sample&gt;' in page and b'<sample>' not in page
    assert sid.encode() in page
    assert _find(page, ROOT.rsplit('/', 1)[0] + '/submissions/' + sid)
    _, _, scoped = _get(portal, _view(assignment_id='asn_come3105', q='0007', status='missing'))
    assert b'20260001' not in scoped and b'&lt;sample&gt;' in scoped
    csv_url = _find(scoped, ROOT + '/grades.csv', scope='all')
    assert 'q=' not in csv_url and 'status=' not in csv_url
    raw = _get(portal, csv_url)[2]
    results = _csv(raw)
    assert [r['학번'] for r in results] == ['0007', '20260001']
    assert list(results[0]) == ['학번', '이름', 'come3105 실습', '보충 과제 2', '총점']
    assert results[0]['come3105 실습'] == '' and float(results[1]['come3105 실습']) == 0
    assert results[1]['총점'] == ''
    assert sid.encode() not in raw and '미제출'.encode() not in raw
    assert read_zip(_get(portal, _find(home, ROOT + '/submissions.zip', scope='all'))[2])['grades.csv'] == raw
    selection = parse_qs(urlsplit(_selections(home)[1]).query)['selection'][0]
    status, _, filtered = _get(portal, _view(selection=selection, policy='best', q='0007'))
    assert status == 200 and '보충 과제 2' not in filtered.decode()
    assert _find(filtered, ROOT, policy='best', q='0007', selection=selection)
    assert _get(portal, _view(selection=selection, assignment_id='extra02'))[0] == 404
    assert _get(portal, _view(selection='invalid'))[0] == 409
    monkeypatch.setattr(web, 'PAGE_SIZE', 1)
    _, _, first = _get(portal, _view(assignment_id='extra02', status='missing', policy='best'))
    next_url = _find(first, ROOT, view='assignment', assignment_id='extra02', status='missing', policy='best', page='2')
    _, _, second = _get(portal, next_url)
    assert b'20260001' not in first and b'20260001' in second


def test_detail_compares_published_best_with_latest_pending(portal, tmp_path):
    from test_instructor_submission_review import submit

    _, admin = attach_admin(portal, tmp_path)
    first, token, _ = submit(portal, tmp_path)
    _published(admin.state, first, 8)
    source = tmp_path / 'second'
    source.mkdir()
    (source / 'main.cpp').write_bytes(b'// in progress')
    blob = portal[4].create_from_directory(source, kind='submission')
    result = portal[2]['come3105'].submit_bundle(token, 'check-latest-source', 'asn_come3105',
        io.BytesIO(blob.path.read_bytes()), blob.compressed_bytes)
    latest = result['submission']['submission_id']
    admin.state.transition_bundle_submission(latest, 'queued')
    for policy, score in [('best', 8), ('latest', None)]:
        status, _, page = _get(portal, _view(policy=policy, status='review'))
        assert status == 200 and '채점 대기' in page.decode() and '2차' in page.decode()
        assert latest.encode() in page and (first.encode() in page) == (policy == 'best')
        row, = _csv(_get(portal, _find(page, ROOT + '/grades.csv', scope='all'))[2])
        if score is not None:
            assert float(row['come3105 실습']) == float(row['총점']) == score
        else:
            assert row['come3105 실습'] == row['총점'] == ''
    state = admin.state
    state.transition_bundle_submission(latest, 'running')
    state.record_bundle_graded_result(latest, result_id='second-grade', score=4, max_score=10)
    state.publish_bundle_result(latest)
    _, _, page = _get(portal, _view(policy='best', status='scored'))
    assert '8 / 10' in page.decode() and '4 / 10' in page.decode()
    assert latest.encode() in page and first.encode() in page


def test_assignment_review_is_scoped_and_cannot_be_used_as_download_selector(portal, tmp_path):
    ui, admin = attach_admin(portal, tmp_path)
    assert _get(portal, _view(assignment_id='asn_come2201'))[0] == 404
    assert _get(portal, _view(), None)[0] == 401
    for params in [dict(scope='all'), dict(status='invalid'), dict(student='1'), dict(page='0')]:
        assert _get(portal, _view(**params))[0] == 400
    identities = InstructorIdentityStore(tmp_path / 'semester-roles.sqlite3')
    identities.initialize()
    ui.identities = identities
    password = 'test-semester-assistant'
    identities.create('helper', 'helper', 'assistant', password)
    identities.set_grant('helper', 'come3105', allowed=True)
    auth = 'Basic ' + base64.b64encode(('helper:' + password).encode()).decode()
    assert _get(portal, _view(assignment_id='asn_come3105'), auth)[0] == 403
