"""Real HTTP/source bundles/SQLite, synthetic students; no live records."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
import copy
from html import unescape
import io
import json
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_web import InstructorWeb
from autograde.rubric_assessment import SubmissionEvidenceSource
from autograde.rubric_catalog import open_web_catalog
from autograde.platform_auth import sign_browser_value
from autograde.settings import AppPaths
from test_course_portal import portal, claim, connect, request, cookie, csrf, WEB
from test_instructor_web import Forms
from test_student_portal_ux import add_assignment
from test_submission_timeline import grade


BASE = '/courses/come3105/instructor'
PASSWORD = 'synthetic-rubric-password-2026'


def basic(user='teacher'):
    return 'Basic ' + base64.b64encode((user + ':' + PASSWORD).encode()).decode()


@pytest.fixture
def connected(portal, tmp_path):
    web, api, services, facade, bundles = portal
    service = services['come3105']
    state = service.state
    paths = AppPaths.from_value(tmp_path / 'admin').ensure()
    courses = CourseAdminService(state)
    assignments = AssignmentAdminService(state, paths, course_status=courses.get_course)
    identities = InstructorIdentityStore(paths.root / 'identities.sqlite3')
    identities.initialize()
    identities.create('owner', 'Admin', 'admin', PASSWORD)
    identities.create('teacher', 'Teacher', 'instructor', PASSWORD)
    identities.create('other', 'Other', 'instructor', PASSWORD)
    identities.set_grant('teacher', 'come3105', allowed=True)
    identities.set_grant('other', 'come2201', allowed=True)
    controller = InstructorWeb(courses, EnrollmentAdminService(state, b'p'*32), assignments,
        authorize=service._authorize_instructor, secret=b'p'*32, web_url=WEB, identities=identities,
        submission_review=lambda key, auth, sid, index, **options: services[key].instructor_submission_page(auth, sid, index, **options))
    for item in services.values():
        item._instructor_authorizer = identities.authorize_course
    catalog = open_web_catalog(paths, controller.catalog, b'p'*32, evidence_source=SubmissionEvidenceSource(state, bundles))
    from autograde.course_privacy_files import plan_privacy_files, _cleanup_rubric
    data_paths = AppPaths.from_value(state.database.parent).ensure()
    courses.privacy_file_planner = lambda db, key, rows: plan_privacy_files(data_paths, db, key, rows)
    courses.privacy_after_archive = lambda key: _cleanup_rubric(paths, key)
    controller.rubrics = catalog
    facade.instructor = controller
    document = json.loads((Path(__file__).parents[2] / 'examples/rubric/observer.rubric.json').read_text())
    document['course_key'], document['assignment_id'] = 'come3105', 'asn_come3105'
    document['criteria'] = [document['criteria'][1]]
    document['criteria'][0]['maximum_points'] = '100'
    document['scoring']['maximum_points'] = '100'
    row = catalog.store.register(document, 'fixture')
    _, session = connect(api, claim(web, 'come3105'))
    folder = tmp_path / 'source'
    folder.mkdir()
    (folder / 'main.cpp').write_text('// <script>student text</script>\nint main() { return 0; }\n')
    artifact = bundles.create_from_directory(folder, kind='submission')
    def send(key):
        return service.submit_bundle(session['access_token'], key, 'asn_come3105', io.BytesIO(artifact.path.read_bytes()), artifact.compressed_bytes)['submission']['submission_id']
    sid = send('initial')
    grade(state, sid, 8)
    return dict(web=web, api=api, ui=controller, catalog=catalog, identities=identities, courses=courses,
                row=row, document=document, sid=sid, send=send, state=state, service=service,
                token=session['access_token'], artifact=artifact, root=BASE + '/rubrics/versions/' + row['rubric_id'] + '/1')


def page(c, path, user='teacher'):
    status, headers, body = request(c['web'], path, authorization=basic(user))
    assert status == 200, body
    return headers, body


def post(c, path, headers, body, user='teacher', **values):
    return request(c['web'], path, method='POST', authorization=basic(user), origin=WEB,
                   cookie=cookie(headers), data=dict(csrf=csrf(body), **values))


def approve(c):
    headers, body = page(c, c['root'])
    assert post(c, c['root'] + '/approve', headers, body, confirm='yes', digest=c['row']['digest'])[0] == 303


def assessment_form(c, sid=None):
    path = c['root'] + '/submissions/' + (sid or c['sid'])
    headers, body = page(c, path)
    fields = next(f['fields'] for f in Forms(body.decode()).forms if f['action'] == path)
    fields.pop('csrf')
    fields.update(confirm='yes', review_0_level='partial', review_0_file='0', review_0_start='1', review_0_end='2', review_0_reason='Interface review <script>inert</script>')
    return path, headers, body, fields


@pytest.mark.parametrize('role', ['assistant', 'evaluator'])
def test_read_only_rubric_catalog_does_not_offer_an_unsavable_editor(connected, role):
    c = connected
    c['identities'].create('reader', 'Reader', role, PASSWORD)
    c['identities'].set_grant('reader', 'come3105', allowed=True)
    path = BASE + '/rubrics'
    _, body = page(c, path, user='reader')
    assert b'/rubrics/new' not in body
    status, headers, _ = request(c['web'], path + '/new/asn_come3105', authorization=basic('reader'))
    assert status == 303 and headers['Location'] == path


def test_real_submission_manual_evaluation_history_and_grade_isolation(connected, tmp_path):
    c = connected
    original = c['state'].get_bundle_assignment('asn_come3105')
    add_assignment(c['state'], original, number=2, title=original.title, due_at=original.due_at)
    approve(c)
    _, listing = page(c, c['root'] + '/submissions')
    assert c['sid'].encode() in listing
    path, headers, body, fields = assessment_form(c)
    assert b'data-dirty-guard' in body and b'main.cpp' in body
    fields.update(actor='forged', source_digest='0'*64, score='999')
    status, result_headers, _ = post(c, path, headers, body, **fields)
    assert status == 303
    result_path = result_headers['Location']
    _, result_body = page(c, result_path)
    assert b'50.00 / 100' in result_body
    assert b'&lt;script&gt;' in result_body and b'<script>inert</script>' not in result_body
    result = c['catalog'].assessments.get(c['courses'].get_course('come3105'), c['identities'].authenticate(basic()), result_path.rsplit('/', 1)[1])
    assert result['assessed_by'] == c['identities'].authenticate(basic()).user_id
    assert result['source_digest'] == c['artifact'].digest.removeprefix('sha256:')
    assert result['publication_allowed'] is False and result['gradebook_updated'] is False
    assert result['evidence_provenance'] == 'server_verified_source_and_authenticated_instructor'
    assert c['service'].get_result(c['token'], c['sid'])['result']['score'] == 8
    assert request(c['api'], result_path, token=c['token'])[0] == 404
    assert request(c['web'], result_path, token=c['token'])[0] == 401
    # New submission, same source, never receives the previous assessment.
    second = c['send']('resubmit')
    _, second_history = page(c, BASE + '/rubrics/history/' + second)
    assert '저장된 평가가 없습니다'.encode() in second_history
    assert '20260001 · 제출 버전 2 · 최신 제출'.encode() in second_history
    path2, headers2, body2, fields2 = assessment_form(c)
    assert '이 학생의 새 제출이 있습니다'.encode() in body2
    fields2['review_0_level'] = 'met'
    assert post(c, path2, headers2, body2, **fields2)[0] == 303
    _, history = page(c, BASE + '/rubrics/history/' + c['sid'])
    assert b'50.00' in history and b'100.00' in history
    assert '20260001 · 제출 버전 1 · 이전 제출'.encode() in history
    _, previous_result = page(c, result_path)
    assert '20260001 · 제출 버전 1 · 이전 제출'.encode() in previous_result
    for fragment in (listing, body, result_body, previous_result, history, second_history):
        assert '과제 01 · come3105 실습'.encode() in fragment
        assert b' KST</time>' in fragment
        assert '과제 02 · come3105 실습'.encode() not in fragment
    for name, content in [('form', body), ('result', result_body), ('history', history), ('submissions', listing)]:
        (tmp_path / ('connected-rubric-' + name + '.html')).write_bytes(content)


def test_double_click_idempotency_and_changed_retry_conflict(connected):
    c = connected
    approve(c)
    path, headers, body, fields = assessment_form(c)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(lambda _: post(c, path, headers, body, **fields), range(3)))
    assert all(response[0] == 303 for response in responses)
    assert len({response[1]['Location'] for response in responses}) == 1
    fields['review_0_level'] = 'met'
    status, _, conflict = post(c, path, headers, body, **fields)
    assert status == 409
    assert '같은 제출 다시 열기'.encode() in conflict
    assert b'name="ticket"' not in conflict and b'Interface review &lt;script&gt;' in conflict
    with c['catalog'].store._connect() as db:
        assert db.execute('SELECT COUNT(*) FROM rubric_web_assessments').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM rubric_assessments').fetchone()[0] == 0


@pytest.mark.parametrize('change', ['line', 'file', 'level', 'reason', 'ticket', 'confirmation'])
def test_invalid_review_preserves_input_without_saving(connected, change):
    c = connected
    approve(c)
    path, headers, body, fields = assessment_form(c)
    field, value = {'line': ('review_0_end', '9999'), 'file': ('review_0_file', '-1'),
                    'level': ('review_0_level', 'unknown'), 'reason': ('review_0_reason', ''),
                    'ticket': ('ticket', 'tampered'), 'confirmation': ('confirm', '')}[change]
    fields[field] = value
    status, _, error = post(c, path, headers, body, **fields)
    assert status == 400
    assert b'<textarea' in error
    assert '20260001 · 제출 버전 1 · 최신 제출'.encode() in error
    assert (b'name="ticket"' in error) == (change != 'ticket')
    with c['catalog'].store._connect() as db:
        assert db.execute('SELECT COUNT(*) FROM rubric_web_assessments').fetchone()[0] == 0


def test_scope_revocation_archival_and_unapproved_version(connected):
    c = connected
    assert request(c['web'], c['root'] + '/submissions/' + c['sid'], authorization=basic())[0] == 400
    approve(c)
    path, headers, body, fields = assessment_form(c)
    assert request(c['web'], path, authorization=basic('other'))[0] == 404
    assert request(c['web'], path.replace('come3105', 'come2201'), authorization=basic('owner'))[0] == 404
    second = c['send']('second')
    assert post(c, path.replace(c['sid'], second), headers, body, **fields)[0] == 400
    c['identities'].set_grant('teacher', 'come3105', allowed=False)
    assert post(c, path, headers, body, **fields)[0] in (403, 404)
    c['identities'].set_grant('teacher', 'come3105', allowed=True)
    path, headers, body, fields = assessment_form(c)
    grade(c['state'], second, 9)
    c['courses'].set_status('come3105', 'archived')
    assert post(c, path, headers, body, **fields)[0] == 403


def test_missing_or_corrupted_source_cannot_be_assessed(connected):
    c = connected
    approve(c)
    path, headers, body, fields = assessment_form(c)
    # Only a synthetic artifact owned by this fixture is corrupted.
    c['artifact'].path.chmod(0o600)
    c['artifact'].path.write_bytes(b'corrupted-test-artifact')
    status, _, error = post(c, path, headers, body, **fields)
    assert status == 503 and b'rubric_source_unavailable' in error
    assert str(c['artifact'].path).encode() not in error


def test_hybrid_does_not_infer_case_passes_from_existing_grade(connected):
    c = connected
    hybrid = copy.deepcopy(c['document'])
    original = json.loads((Path(__file__).parents[2] / 'examples/rubric/observer.rubric.json').read_text())
    hybrid['criteria'] = original['criteria']
    hybrid['version'] = 2
    c['row'] = c['catalog'].store.register(hybrid, 'fixture')
    c['root'] = c['root'][:-1] + '2'
    approve(c)
    path, headers, body, fields = assessment_form(c)
    fields = {k: v for k, v in fields.items() if not k.startswith('review_')}
    fields.update(review_1_level='met', review_1_file='0', review_1_start='1', review_1_end='2', review_1_reason='Reviewed interface',
                  review_2_level='met', review_2_file='0', review_2_start='1', review_2_end='2', review_2_reason='Reviewed ownership')
    status, saved, _ = post(c, path, headers, body, **fields)
    assert status == 303
    _, result = page(c, saved['Location'])
    assert '총점 미확정'.encode() in result and b'60 / 60' in result
    assert '검사 근거 연결 필요'.encode() in result


def test_expired_ticket_and_another_instructor_ticket_rejected(connected):
    c = connected
    approve(c)
    path, headers, body, fields = assessment_form(c)
    owner_headers, owner_body = page(c, path, user='owner')
    assert post(c, path, owner_headers, owner_body, user='owner', **fields)[0] == 400
    fields['ticket'] = sign_browser_value(b'p'*32, 'rubric-web-assessment', {}, lifetime_seconds=1, now=1)
    status, _, expired = post(c, path, headers, body, **fields)
    assert status == 400 and b'name="ticket"' not in expired
    assert f'href="{path}?from_page=1"'.encode() in expired and '같은 제출 다시 열기'.encode() in expired
    assert b'Interface review &lt;script&gt;' in expired and b'readonly' in expired
    assert all(f['action'] != path for f in Forms(expired.decode()).forms if 'action' in f)
    with c['catalog'].store._connect() as db:
        assert db.execute('SELECT COUNT(*) FROM rubric_web_assessments').fetchone()[0] == 0


def test_unreviewed_is_not_zero_and_new_version_needs_own_approval(connected):
    c = connected
    approve(c)
    path, headers, body, fields = assessment_form(c)
    fields['review_0_level'] = ''
    status, saved, _ = post(c, path, headers, body, **fields)
    assert status == 303
    result = c['catalog'].assessments.get(c['courses'].get_course('come3105'), c['identities'].authenticate(basic()), saved['Location'].rsplit('/', 1)[1])
    assert result['status'] == 'review_required' and result['total'] is None
    assert result['decisions'][0]['earned'] is None
    second = copy.deepcopy(c['document'])
    second['version'] = 2
    c['catalog'].store.register(second, 'fixture')
    assert request(c['web'], c['root'][:-1] + '2/submissions/' + c['sid'], authorization=basic())[0] == 400


def test_submission_links_never_use_an_external_return_address(connected):
    c = connected
    approve(c)
    path = c['root'] + '/submissions/' + c['sid']
    _, body = page(c, path + '?from_page=2')
    target = c['root'] + '/submissions/page/2'
    assert f'href="{target}"'.encode() in body
    history = unescape(re.search(r'href="([^"]+)">이 제출의 평가 이력</a>', body.decode())[1])
    assert history.startswith(BASE + '/rubrics/history/' + c['sid'] + '?')
    _, empty = page(c, history)
    assert f'href="{target}"'.encode() in empty
    _, forged = page(c, path + '?from_page=//example.invalid')
    assert f'href="{c["root"]}/submissions"'.encode() in forged and b'example.invalid' not in forged
    foreign = BASE.replace('come3105', 'come2201') + '/rubrics/history/' + c['sid']
    assert request(c['web'], foreign, authorization=basic('owner'))[0] == 404


def test_submission_versions_cover_page_boundaries_and_ties_without_opening_sources():
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        db.executescript('''
            CREATE TABLE platform_students (id INTEGER PRIMARY KEY, student_key TEXT);
            CREATE TABLE bundle_assignment_releases (assignment_id TEXT PRIMARY KEY, course_key TEXT);
            CREATE TABLE bundle_submission_requests (submission_id TEXT PRIMARY KEY, assignment_id TEXT,
                student_id INTEGER, state TEXT, received_at TEXT, source_digest TEXT);
            INSERT INTO platform_students VALUES (1,'student1'), (2,'student2');
            INSERT INTO bundle_assignment_releases VALUES ('alpha', 'c1'), ('beta', 'c2');
        ''')
        db.executemany('INSERT INTO bundle_submission_requests VALUES (?,?,?,?,?,?)', [
            (f'bsub_{n}', 'alpha' if n < 55 else 'beta', 2 if n == 54 else 1,
             'rejected' if n == 53 else 'queued', '2030-05-03T09:17:15Z', 'private')
            for n in range(1, 56)])
        source = SubmissionEvidenceSource(SimpleNamespace(_connection=lambda: nullcontext(db)), None)
        queries = []
        db.set_trace_callback(queries.append)
        first = source.list_submissions('c1', 'alpha')
        second = source.list_submissions('c1', 'alpha', page=2)
        assert len(queries) == 2 and len(first) == 51 and len(second) == 4
        assert first[-1] == second[0] and second[0]['version'] == 4
        assert first[0]['student_key'] == 'student2' and first[0]['version'] == 1 and first[0]['latest']
        assert first[1]['version'] == 53 and first[1]['latest'] and not first[1]['eligible']
        assert first[2]['version'] == 52 and not first[2]['latest'] and first[2]['eligible']
        assert 'source_digest' not in first[0]
        assert source.submission_context('c1', 'bsub_4') == second[0] | {'source_digest': 'private'}
        assert source.submission_context('c1', 'bsub_55') is None
        assert not source.list_submissions('c2', 'alpha')
        with pytest.raises(ValueError, match='접수가 거절'):
            source.snapshot('c1', 'bsub_53', {'assignment_id': 'alpha'})
