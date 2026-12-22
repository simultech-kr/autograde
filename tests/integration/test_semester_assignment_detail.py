"""The semester detail page explains the selected scores without expanding the CSV."""
import base64
import io
from urllib.parse import parse_qs, urlencode, urlsplit

from autograde.instructor_identity import InstructorIdentityStore
from test_course_portal import portal
from test_instructor_download_http import attach_admin, read_zip
from test_instructor_semester_web import ROOT, _csv, _extra, _find, _get, _selections
from test_student_results_download import _published


def _view(**params):
    return ROOT + '?' + urlencode({'view': 'assignment', **params})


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
