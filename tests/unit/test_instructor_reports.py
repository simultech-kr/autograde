"""Published Python assignment → instructor-managed report and private draft review."""
import json
from types import SimpleNamespace

import pytest

from autograde import lab_reports
from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorPrincipal
from autograde.instructor_web import InstructorWeb
from autograde.platform_service import PlatformAPIError
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_web_submission import DETAIL, KEY, classroom, enabled, encode, form, read, submit  # noqa: F401


_ORIGIN = 'https://school.example.edu'
_ASSIGNMENT = f'/courses/{COURSE}/instructor/assignments/{RELEASE}'
_PATH = _ASSIGNMENT + '/reports'
_CATALOG = f'/courses/{COURSE}/instructor/reports'


def instructor(admin, store):
    site = InstructorWeb(CourseAdminService(admin.state), None, admin, authorize=lambda _: None,
                         secret=b'x' * 32, web_url=_ORIGIN, bundle_store=store)
    session, cookie = site._session({}, required=False)
    cookies = {'autograde_instructor_web': cookie}
    form = dict(csrf=session['csrf'], revision='0', state='on', q='Python',
                b1_order='2', b1_title='결과', b1_prompt='입력과 출력\r\n관찰 내용',
                b2_order='1', b2_title='목표', b2_prompt='실험 <목적>', b2_required='yes')
    return SimpleNamespace(site=site, state=admin.state, form=form, cookies=cookies,
                           get=lambda path=_PATH, **query: site.request('GET', path, query, cookies),
                           post=lambda **changes: site.request('POST', _PATH, form | changes, cookies, _ORIGIN))


@pytest.fixture
def web(publish):
    admin, store, _ = publish()
    return instructor(admin, store)


def test_opt_in_order_status_revision_and_catalog_context(web):
    detail = web.get(_ASSIGNMENT, q='Python')
    target = f'data-testid="report-settings-link" href="{_PATH}?q=Python&amp;via=assignment"'
    assert detail.status == 200 and target in detail.body
    draft = web.site.catalog.get_release(COURSE, RELEASE)['draft_id']
    published_draft = web.get(f'/courses/{COURSE}/instructor/drafts/{draft}', q='Python')
    assert target in published_draft.body
    page = web.get(q='Python', via='assignment')
    assert page.status == 200 and '아직 저장한 학생이 없습니다' in page.body
    assert 'data-testid="report-template"' in page.body and '실험 목적' in page.body
    assert 'name="state"><option value="off" selected' in page.body
    assert f'href="{_ASSIGNMENT}?q=Python"' in page.body
    assert 'name="via" value="assignment"' in page.body
    response = web.post(via='assignment')
    assert response.status == 303 and response.headers['Location'] == _PATH + '?q=Python&via=assignment#report-status'
    current = lab_reports.setting(web.state, COURSE, RELEASE)
    assert current['enabled'] and current['version'] == 1
    assert [block['title'] for block in current['blocks']] == ['목표', '결과']
    assert [block['required'] for block in current['blocks']] == [True, False]
    assert current['blocks'][1]['prompt'] == '입력과 출력\n관찰 내용'
    assert '실험 &lt;목적&gt;' in web.get().body
    # A stale revision must stay stale, even when the user retries the failed form.
    failed = web.post(b1_title='충돌한 변경', via='assignment')
    assert failed.status == 409 and '충돌한 변경' in failed.body and 'name="revision" value="0"' in failed.body
    assert f'href="{_PATH}?q=Python&amp;via=assignment"' in failed.body
    assert lab_reports.setting(web.state, COURSE, RELEASE) == current
    assert web.post(revision='1', state='off').status == 303
    assert not lab_reports.setting(web.state, COURSE, RELEASE)['enabled']


@pytest.mark.parametrize('changes', [
    {'state': 'automated'}, {'revision': '-1'}, {'b1_required': 'unchecked'}, {'b1_order': '0'},
    {'b17_title': '추가'}, {'b1_title': '', 'b2_title': '', 'b1_prompt': '', 'b2_prompt': ''},
])
def test_invalid_form_does_not_change_the_release(web, changes):
    response = web.post(**changes)
    assert response.status == 400 and '저장하지 못했습니다' in response.body
    assert lab_reports.setting(web.state, COURSE, RELEASE)['version'] == 0


def test_input_recovery_is_escaped(web):
    response = web.post(b1_title='', b1_prompt='</textarea><img src=x onerror=bad()>')
    assert response.status == 400 and '1번 블록 제목' in response.body
    assert '&lt;/textarea&gt;&lt;img' in response.body and '<img src=x' not in response.body
    assert 'name="b2_required" value="yes" checked' in response.body


def test_auth_csrf_course_and_release_boundaries(web):
    for form, origin in [(web.form, 'https://other.example.edu'), (web.form | {'csrf': 'bad'}, _ORIGIN)]:
        with pytest.raises(PlatformAPIError) as error:
            web.site.request('POST', _PATH, form, web.cookies, origin)
        assert error.value.status == 403
    assert web.get(_PATH.replace(COURSE, 'come3105')).status == 404
    assert web.get(_PATH + '/9999999999999999999').status == 404
    assert web.get(_PATH + '/123').status == 404
    assert web.site.request('POST', _PATH + '/123', web.form, web.cookies, _ORIGIN).status == 404
    assert lab_reports.setting(web.state, COURSE, RELEASE)['version'] == 0
    with web.state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    assert web.get().status == 403 and web.post().status == 403
    assert web.get(_CATALOG).status == 403


@pytest.mark.parametrize('role', ['assistant', 'evaluator'])
def test_unsubmitted_drafts_are_not_available_to_view_only_accounts(web, role):
    web.site.principal = InstructorPrincipal('user', 'reader', '조회자', role, 1, frozenset([COURSE]))
    assert 'report-settings-link' not in web.get(_ASSIGNMENT).body
    for path in [_CATALOG, _PATH, _PATH + '/1']:
        assert web.get(path).status == 403
    with pytest.raises(PlatformAPIError) as err:
        web.post()
    assert err.value.code == 'instructor_read_only'


@pytest.mark.parametrize('operation', ['configure', 'list_reports', 'course_reports'])
def test_draft_authorization_rechecked_before_write_and_after_read(web, monkeypatch, operation):
    site = web.site
    assigned = InstructorPrincipal('user', 'instructor', '교수자', 'instructor', 1, frozenset([COURSE]))
    revoked = InstructorPrincipal('user', 'instructor', '교수자', 'instructor', 2, frozenset())
    site.principal = assigned
    session, cookie = site._session({}, required=False)
    web.cookies['autograde_instructor_web'] = cookie
    original = site._scoped
    access = getattr(lab_reports, operation)
    revoked_during_request = False
    checks = []

    def revoke(*args, **kwargs):
        nonlocal revoked_during_request
        # POST opens without touching the session until CSRF is checked.
        # Revoke at the report operation, independent of session renewal.
        if operation == 'configure':
            revoked_during_request = True
            return access(*args, **kwargs)
        loaded = access(*args, **kwargs)
        revoked_during_request = True
        return loaded

    def changed(*args, touch_session=True):
        site.principal = revoked if revoked_during_request else assigned
        checks.append((revoked_during_request, touch_session))
        return original(*args, touch_session=touch_session)

    monkeypatch.setattr(site, '_scoped', changed)
    monkeypatch.setattr(lab_reports, operation, revoke)
    response = (web.post(csrf=session['csrf']) if operation == 'configure'
                else web.get(_CATALOG if operation == 'course_reports' else _PATH))
    assert response.status == 403
    assert checks[0][0] is False and checks[-1] == (True, False)
    assert lab_reports.setting(web.state, COURSE, RELEASE)['version'] == 0


def test_non_python_release_cannot_be_configured(publish):
    admin, store, _ = publish(environment_package=None)
    web = instructor(admin, store)
    assert 'report-settings-link' not in web.get(_ASSIGNMENT).body
    assert web.get().status == 404 and web.post().status == 404
    assert '등록된 Python 실습 과제가 없습니다' in web.get(_CATALOG).body


def test_course_catalog_includes_unconfigured_and_inactive_but_excludes_deleted(web):
    page = web.get(_CATALOG)
    assert page.status == 200 and '수업 자료' in page.body and '미설정' in page.body
    assert f'href="{_PATH}"' in page.body and '저장 기록 없음' in page.body
    assert 'via=assignment' not in page.body
    assert web.site.request('POST', _CATALOG, web.form, web.cookies, _ORIGIN).status == 404
    assert web.get(_CATALOG, via='assignment').status == 400
    assert web.get(via='https://other.example.edu').status == 400
    assert web.post(via='other').status == 400
    assert lab_reports.setting(web.state, COURSE, RELEASE)['version'] == 0
    assert web.post().headers['Location'] == _PATH + '?q=Python#report-status'
    assert '사용 중' in web.get(_CATALOG).body
    assert '등록된 Python 실습 과제가 없습니다' in web.get(_CATALOG.replace(COURSE, 'come3105')).body
    admin = web.site.assignments
    admin.archive_release(COURSE, RELEASE)
    archived = web.get(_CATALOG)
    assert '보관됨' in archived.body and '비활성' in archived.body
    admin.delete_release(COURSE, RELEASE)
    assert '등록된 Python 실습 과제가 없습니다' in web.get(_CATALOG).body
    assert web.get().status == 404


def test_report_catalog_search_pagination_and_literal_titles(web):
    original = web.state.get_bundle_assignment(RELEASE)
    for i in range(21):
        web.state.register_bundle_assignment_release(
            course_key=COURSE, assignment_id=f'lesson-{i}', assignment_key=f'lesson-{i}', release_id='v1',
            title=f'Lab <{i}>', starter_path=original.starter_path, starter_digest=original.starter_digest,
            starter_size_bytes=original.starter_size_bytes, assessment_path=original.assessment_path,
            assessment_digest=original.assessment_digest, runner_image=original.runner_image,
            rubric_version=original.rubric_version, environment_package='python-3.12', ready=True,
            max_score=4, result_policy='immediate')
    first = web.get(_CATALOG, q='lab')
    assert first.status == 200 and 'Python 실습 과제 21개' in first.body
    assert first.body.count('data-testid="report-manage"') == 20 and 'Lab &lt;' in first.body
    assert f'href="{_CATALOG}?q=lab&amp;page=2"' in first.body
    last = web.get(_CATALOG, q='lab', page='50')
    assert last.body.count('data-testid="report-manage"') == 1 and '2 / 2 페이지' in last.body
    assert '/reports?q=lab&amp;page=2"' in last.body and 'via=assignment' not in last.body
    workspace = web.get(q='lab', page='2')
    assert f'data-parent-link href="{_CATALOG}?q=lab&amp;page=2"' in workspace.body
    assert '일치하는 과제가 없습니다' in web.get(_CATALOG, q='%').body
    assert web.get(_CATALOG, q='x' * 201).status == 400
    assert web.get(_CATALOG, page='0').status == 400


def test_instructor_reads_real_student_versions_and_code_after_disabling_reports(enabled):
    room = enabled
    web = instructor(room.admin, room.portal.instructor.bundle_store)
    assert web.post().status == 303
    state = room.admin.state
    sid = submit(room, form(room)).body['result']['submission_id']
    receipt = state.get_bundle_receipt(sid)
    report_path = _PATH + '/' + str(receipt.student_id)
    blocks = lab_reports.setting(state, COURSE, RELEASE)['blocks']
    blocks[0].update(markdown='첫 실험', evidence=dict(kind='submission', submission_id=sid))
    blocks[1].update(markdown='### 관찰\n<script>bad()</script>', evidence=dict(
        kind='browser', source='print(input())', stdin='<샘플>', stdout='<샘플>'))

    def save(base=''):
        response = submit(room, {'csrf': read(room)['csrf'], 'action': 'save', 'base': base,
                                'template_version': '1', 'blocks': encode(json.dumps(blocks).encode())},
                          path=DETAIL + '/report')
        assert response.status == 200, response.body
        return lab_reports.list_reports(state, COURSE, RELEASE)[0]['commit']

    first = save()
    blocks[0]['markdown'] = '다시 실험'
    assert save(first) != first
    assert web.post(revision='1', state='off', b1_title='새 양식').status == 303
    with state._write() as db:
        db.execute("INSERT INTO admin_student_profiles VALUES (?,?,?)", (receipt.student_id, '윤<학생>', receipt.received_at))
    overview = lab_reports.course_reports(state, COURSE)['items'][0]
    assert overview['students'] == 1 and overview['last_saved'] == lab_reports.list_reports(state, COURSE, RELEASE)[0]['saved_at']
    catalog = web.get(_CATALOG)
    assert '사용 안 함' in catalog.body and '1명' in catalog.body and '저장 기록 없음' not in catalog.body
    assert KEY not in catalog.body and '윤' not in catalog.body
    listing = web.get(q='Python')
    assert listing.status == 200 and '학생별 작성본 · 1명' in listing.body
    assert KEY in listing.body and f'href="{report_path}?q=Python"' in listing.body
    assert '윤&lt;학생&gt;' in listing.body and '윤<학생>' not in listing.body
    assert f'href="{report_path}?via=assignment"' in web.get(via='assignment').body
    assert '다시 실험' not in listing.body and 'print(input())' not in listing.body
    latest = web.get(report_path, q='Python')
    assert latest.status == 200 and '다시 실험' in latest.body and '첫 실험' not in latest.body
    assert '윤&lt;학생&gt;' in latest.body and '<h3>수업 자료</h3>' in latest.body
    from_assignment = web.get(report_path, via='assignment')
    assert f'href="{report_path}/{first}?via=assignment"' in from_assignment.body
    assert f'data-parent-link href="{_PATH}?via=assignment#report-list"' in from_assignment.body
    assert f'href="{report_path}?via=assignment"' in web.get(report_path + '/' + first, via='assignment').body
    assert '새 양식' not in latest.body and '양식 1' in latest.body
    assert '버전 2' in latest.body and f'href="{report_path}/{first}?q=Python"' in latest.body
    assert f'href="{_PATH}?q=Python#report-list"' in latest.body
    assert '<script>bad()' not in latest.body and '&lt;script&gt;bad()&lt;/script&gt;' in latest.body
    assert '브라우저 실행 기록 · 학생 제공' in latest.body and 'print(input())' in latest.body
    assert '&lt;샘플&gt;' in latest.body and '공식 제출본 · 버전 1' in latest.body
    assert 'print(int(input()) * 2)' in latest.body and '점수 정보 없음' in latest.body
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='result_01', score=3, max_score=4)
    assert '점수 정보 없음' in web.get(report_path).body
    state.publish_bundle_result(sid)
    old = web.get(report_path + '/' + first)
    assert '공식 제출본 · 버전 1 · 3 / 4점' in old.body
    assert old.status == 200 and '첫 실험' in old.body and '다시 실험' not in old.body
    assert '최신 작성본 열기' in old.body and '점수 정보 없음' not in old.body
    assert web.get(report_path + '/' + 'f' * 40).status == 404
    assert web.get(f'{_PATH}/{receipt.student_id + 1}/{first}').status == 404
    assert room.notifications == [sid]
