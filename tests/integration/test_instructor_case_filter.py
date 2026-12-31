"""Exercise the same receipt through the authenticated next and server-rendered routes."""
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from autograde.assignment_admin import AssignmentAdminService
from autograde.python_workshop import build_workshop
from autograde.settings import AppPaths
from autograde.submission_guidance import save_guidance
from test_course_portal import WEB, connect, cookie, csrf, login, portal, request
from test_instructor_submission_review import AUTH, BASE
from test_instructor_web_api import ROOT, api, read


def graded_case_submission(api, tmp_path):
    """Create an unpublished Python submission through the web and IDE endpoints."""
    (web, ide, services, _, bundles), instructor = api
    state = services['come3105'].state
    instructor.assignments = AssignmentAdminService(state, AppPaths(tmp_path))
    instructor.submissions = lambda key, auth: services[key].instructor_dashboard_page(auth, portal=True, fragment=True)
    template = state.get_bundle_assignment('asn_come3105')
    shared = {name: getattr(template, name) for name in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'result_policy')}
    assignment = 'case-lesson'
    state.register_bundle_assignment_release(**shared, assignment_id=assignment, assignment_key='python',
        release_id='v1', title='요금 계산', ready=True, rubric_version='fixed-stdio-v1', max_score=100)
    document = build_workshop()['document']
    with state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('lesson','come3105',1,?,?,'now','now')""", (json.dumps(document), assignment))
    _, headers, page = login(web, 'come3105')
    status, _, page = request(web, '/courses/come3105/claims', method='POST', cookie=cookie(headers), origin=WEB,
                              data={'csrf': csrf(page), 'assignment_id': assignment})
    assert status == 200
    _, session = connect(ide, re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', page)[1].decode())
    work = tmp_path / 'solution'
    work.mkdir()
    (work / 'main.py').write_text('print(100)')
    bundle = bundles.create_from_directory(work, kind='submission')
    status, _, raw = request(ide, f'/v1/assignments/{assignment}/submissions', method='POST',
                             token=session['access_token'], raw=bundle.path.read_bytes())
    assert status == 202
    sid = json.loads(raw)['submission']['submission_id']
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='case-result', score=80, max_score=100,
        rubric={f'case_{n}': {'status': 'failed' if n == 3 else 'passed', 'feedback': 'private feedback'}
                for n in range(1, 6)})
    return state, assignment, sid, work, session


def test_case_filter_reaches_only_published_latest_receipts_through_http(api, tmp_path):
    (web, ide, services, _, bundles), instructor = api
    state, assignment, sid, work, session = graded_case_submission(api, tmp_path)
    args = dict(assignment_id=assignment, case_filter='failed:3')
    assert read(api, authorization=None, **args)[0] == 401
    assert read(api, case_filter='failed:3')[0] == 400
    assert read(api, assignment_id=assignment, case_filter='passed:3')[0] == 400
    assert read(api, ROOT + '/courses/come2201/results', **args)[0] == 404
    before = read(api, **args)[2]
    assert 'case_insights' not in before and before['total'] == 0 and not before['rows']
    state.publish_bundle_result(sid)
    status, headers, after = read(api, **args)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert after['case_insights']['cases'][0]['index'] == 3
    assert [row['submission_id'] for row in after['rows']] == [sid]
    assert 'private feedback' not in json.dumps(after)
    assert read(api, version=before['version'], **args)[0] == 409
    path = BASE + '?' + urlencode(args)
    status, headers, _ = request(web, path, authorization=AUTH)
    assert status == 303
    target = urlsplit(headers['Location'])
    assert target.path == '/app'
    assert parse_qs(target.query)['case_filter'] == ['failed:3']
    assert read(api, ROOT + '/entry', screen='results', course_key='come3105', **args)[1]['Location'] == headers['Location']
    for change in ('resolved', 'repeated', 'regressed'):
        selection = dict(args, case_filter=change + ':3')
        assert read(api, authorization=None, **selection)[0] == 401
        assert read(api, ROOT + '/courses/come2201/results', **selection)[0] == 404
        filtered = read(api, **selection)[2]
        assert filtered['total'] == 0 and not filtered['rows']
        destination = read(api, ROOT + '/entry', screen='results', course_key='come3105', **selection)[1]['Location']
        assert parse_qs(urlsplit(destination).query)['case_filter'] == [change + ':3']
    (work / 'main.py').write_text('print(101)')
    bundle = bundles.create_from_directory(work, kind='submission')
    # Reusing the first receipt key with different code must not create an attempt.
    assert request(ide, f'/v1/assignments/{assignment}/submissions', method='POST',
                   token=session['access_token'], raw=bundle.path.read_bytes())[0] == 409
    status, _, reply = request(ide, f'/v1/assignments/{assignment}/submissions', method='POST',
                               token=session['access_token'], raw=bundle.path.read_bytes(),
                               idempotency_key='second-case-submission')
    assert status == 202
    last = json.loads(reply)['submission']['submission_id']
    state.transition_bundle_submission(last, 'queued')
    state.transition_bundle_submission(last, 'running')
    state.record_bundle_graded_result(last, result_id='second-result', score=80, max_score=100,
        rubric={f'case_{n}': {'status': 'failed' if n == 4 else 'passed', 'feedback': 'private wording'}
                for n in range(1, 6)})
    assert 'case_insights' not in read(api, assignment_id=assignment, case_filter='resolved:3')[2]
    state.publish_bundle_result(last)
    for change in ('resolved:3', 'regressed:4'):
        status, headers, results = read(api, assignment_id=assignment, case_filter=change)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        assert [row['submission_id'] for row in results['rows']] == [last]
        assert results['rows'][0]['score'] == results['rows'][0]['previous_best']['score'] == 80
        assert 'private wording' not in json.dumps(results)
    assert read(api, **args)[2]['total'] == 0
    instructor.next_ui_policy = lambda: frozenset()
    assert read(api, **args)[0] == 404
    for change, term in (('failed:4', '실패'), ('resolved:3', '실패 → 통과'), ('regressed:4', '통과 → 실패')):
        path = BASE + '?' + urlencode(dict(args, case_filter=change))
        status, _, html = request(web, path, authorization=AUTH)
        assert status == 200 and (BASE + '/' + last).encode() in html and (BASE + '/' + sid).encode() not in html
        assert f'테스트 {change[-1]} · {term}'.encode() in html
        assert b'private feedback' not in html and b'private wording' not in html
    status, _, html = request(web, BASE + '?' + urlencode(dict(args, case_filter='resolved:50')), authorization=AUTH)
    assert status == 200 and b'case-teach' not in html and b'case-review' in html

    # A Next.js fallback keeps both the selected test and pending feedback.
    instructor.dashboard_service = lambda key: services[key]
    instructor.submission_review = lambda key, auth, sid, index, **kw: services[key].instructor_submission_page(
        auth, sid, index, fragment=True, **kw)
    fallback = dict(args, case_filter='failed:4', legacy='1', status='guidance_pending')
    path = BASE + '?' + urlencode(fallback)
    status, _, html = request(web, path, authorization=AUTH)
    assert status == 200 and last.encode() not in html
    save_guidance(state, 'come3105', last, revision=0, message='private instructor note', actor='teacher')
    status, _, html = request(web, path, authorization=AUTH)
    assert status == 200 and b'private instructor note' not in html
    assert f'data-guidance="pending" href="{BASE}/{last}#submission-guidance"'.encode() in html
    assert f'href="{BASE}/{last}#review-case-4"'.encode() in html
    status, _, html = request(web, BASE + '?' + urlencode(dict(fallback, case_filter='failed:3')), authorization=AUTH)
    assert status == 200 and last.encode() not in html

    # A syntax error only enters the precheck cohort after publication.
    instructor.next_ui_policy = lambda: frozenset({'come3105'})
    selection = dict(args, case_filter='precheck')
    assert read(api, **selection)[2]['total'] == 0
    (work / 'main.py').write_text('print(')
    bundle = bundles.create_from_directory(work, kind='submission')
    status, _, reply = request(ide, f'/v1/assignments/{assignment}/submissions', method='POST',
                               token=session['access_token'], raw=bundle.path.read_bytes(),
                               idempotency_key='third-case-submission')
    assert status == 202
    syntax = json.loads(reply)['submission']['submission_id']
    state.transition_bundle_submission(syntax, 'queued')
    state.transition_bundle_submission(syntax, 'running')
    rubric = {f'case_{n}': {'status': 'blocked'} for n in range(1, 6)}
    rubric['compile'] = {'status': 'failed', 'feedback': 'private compiler output'}
    state.record_bundle_graded_result(syntax, result_id='syntax-result', score=0, max_score=100, rubric=rubric)
    assert read(api, **selection)[2]['total'] == 0
    state.publish_bundle_result(syntax)
    status, _, results = read(api, **selection)
    assert status == 200 and [row['submission_id'] for row in results['rows']] == [syntax]
    assert results['case_insights']['precheck_failed'] == 1 and 'private compiler output' not in json.dumps(results)
    path = BASE + '?' + urlencode(selection)
    status, headers, _ = request(web, path, authorization=AUTH)
    assert status == 303 and parse_qs(urlsplit(headers['Location']).query)['case_filter'] == ['precheck']
    instructor.next_ui_policy = lambda: frozenset()
    status, _, html = request(web, path, authorization=AUTH)
    assert status == 200 and (BASE + '/' + syntax).encode() in html and b'main.py' in html
    assert b'case-teach' not in html and b'private compiler output' not in html
