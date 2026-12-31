"""Instructor report rosters project two independent facts from a real course database."""
import json
import re

import pytest

from autograde import lab_reports
from autograde.instructor_identity import InstructorPrincipal
from test_instructor_reports import _CATALOG, _PATH, instructor
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_web_submission import DETAIL, KEY, classroom, enabled, encode, form, read, submit  # noqa: F401


@pytest.fixture
def room(enabled):
    enabled.web = instructor(enabled.admin, enabled.portal.instructor.bundle_store)
    assert enabled.web.post().status == 303
    return enabled


def _enroll(room, key, *, course=COURSE, active=True):
    state = room.web.state
    student = state.upsert_local_student(student_key=key, auth_subject='local:' + key, active=active)
    state.upsert_enrollment(student_id=student.id, course_key=course)
    return student.id


def _save(room, base=''):
    blocks = lab_reports.setting(room.web.state, COURSE, RELEASE)['blocks']
    blocks[0].update(markdown='비공개 실험 기록 ' + ('수정' if base else '처음'), evidence=None)
    blocks[1].update(markdown='', evidence=None)
    fields = dict(csrf=read(room)['csrf'], action='save', base=base, template_version='1',
                  blocks=encode(json.dumps(blocks).encode()))
    assert submit(room, fields, path=DETAIL + '/report').status == 200
    return lab_reports.list_reports(room.web.state, COURSE, RELEASE)[0]


def _panel(room, **params):
    page = room.web.get(**params)
    assert page.status == 200
    return page.body.split('id="report-list"', 1)[1].split('</section>', 1)[0]


def test_scope_filters_and_unconfirmed_submissions(room):
    other = _enroll(room, '990002')
    _enroll(room, '990003', course='come3105')
    _enroll(room, '990004', active=False)
    with room.web.state._write() as db:
        db.execute("INSERT INTO admin_student_profiles VALUES (?,?,?)", (other, '윤<학생>', '2026-01-01'))
    all_rows = _panel(room)
    assert '현재 수강생 2명' in all_rows and '보고서 미저장 <strong>2명' in all_rows
    assert '윤&lt;학생&gt; (990002)' in all_rows and '윤<학생>' not in all_rows
    assert '990003' not in all_rows and '990004' not in all_rows and '작성본 보기' not in all_rows
    assert '해당하는 학생이 없습니다' in _panel(room, progress='submitted')
    sid = submit(room, form(room)).body['result']['submission_id']
    state = room.web.state
    state.transition_bundle_submission(sid, 'queued')
    received = _panel(room, progress='submitted')
    assert '코드 접수 <strong>1명' in received and KEY in received and '990002' not in received
    assert '미저장' in received and '작성본 보기' not in received and sid not in received
    assert KEY not in _panel(room, progress='missing')
    assert '990002' in _panel(room, progress='missing')
    assert room.notifications == [sid]
    with state._write() as db:
        db.execute('DELETE FROM bundle_submission_receipts WHERE submission_id=?', (sid,))
    assert KEY not in _panel(room, progress='submitted')
    assert KEY in _panel(room, progress='missing')


def test_saved_report_keeps_course_origin_and_filter_through_history(room):
    _enroll(room, '990002')
    first = _save(room)
    latest = _save(room, first['commit'])
    assert latest['version'] == 2
    params = dict(q='Python', page='2', via='assignment', progress='saved')
    active = _panel(room, **params)
    assert '보고서 저장 <strong>1명' in active and '코드 미제출 <strong>2명' in active
    assert '버전 2' in active and '비공개 실험' not in active
    assert '990002' not in active and '990002' in _panel(room, progress='unsaved')
    assert KEY in _panel(room, progress='missing') and KEY not in _panel(room, progress='unsaved')
    suffix = '?q=Python&amp;page=2&amp;via=assignment&amp;progress=saved'
    path = f'{_PATH}/{latest["student_id"]}'
    assert f'href="{path}{suffix}"' in active and 'aria-current="true"' in active
    detail = room.web.get(path, **params)
    assert f'href="{_PATH}{suffix}#report-list"' in detail.body
    assert f'href="{path}/{first["commit"]}{suffix}"' in detail.body
    assert room.notifications == []
    submit(room, form(room))
    assert KEY in _panel(room, progress='submitted')
    assert KEY not in _panel(room, progress='missing')
    assert lab_reports.list_reports(room.web.state, COURSE, RELEASE) == [latest]


def test_former_students_retain_saved_work_without_skewing_current_counts(room):
    report = _save(room)
    state, student_id = room.web.state, report['student_id']
    submit(room, form(room))
    state.upsert_enrollment(student_id=student_id, course_key=COURSE, active=False)
    panel = _panel(room)
    assert '현재 수강생이 없습니다' in panel and KEY not in panel
    assert '보고서 저장 <strong>0명' in panel and '코드 접수 <strong>0명' in panel
    assert '이전 수강생 작성본 <strong>1명' in panel
    former = _panel(room, progress='former')
    assert KEY in former and f'href="{_PATH}/{student_id}?progress=former"' in former
    assert '현재 수강생 집계에서 제외' in former and '>공식 코드<' not in former
    assert room.web.get(f'{_PATH}/{student_id}', progress='former').status == 200
    state.upsert_enrollment(student_id=student_id, course_key=COURSE)
    assert KEY in _panel(room, progress='submitted') and KEY not in _panel(room, progress='former')
    assert '이전 수강생 작성본' not in _panel(room)


def test_release_and_visibility_boundaries(room, monkeypatch):
    _save(room)
    submit(room, form(room))
    _enroll(room, '990002')
    # The course is open from 2001 until 2099. The instructor can still check
    # students' progress after the deadline, but never before the start.
    monkeypatch.setattr(lab_reports, 'utc_iso', lambda: '2100-01-01T00:00:00Z')
    assert KEY in _panel(room, progress='saved')
    monkeypatch.setattr(lab_reports, 'utc_iso', lambda: '2000-01-01T00:00:00Z')
    assert '990002' not in _panel(room) and 'report-filters' not in _panel(room)
    monkeypatch.setattr(lab_reports, 'utc_iso', lambda: '2050-01-01T00:00:00Z')
    for active, ready in ((1, 0), (0, 1)):
        with room.web.state._write() as db:
            db.execute('UPDATE bundle_assignment_releases SET active=?,ready=?', (active, ready))
        history = _panel(room)
        assert KEY in history and '990002' not in history and 'report-filters' not in history


def test_another_assignment_with_same_release_label_does_not_inherit_any_progress(room):
    _save(room)
    submit(room, form(room))
    state = room.web.state
    original = state.get_bundle_assignment(RELEASE)
    state.register_bundle_assignment_release(
        course_key=COURSE, assignment_id='another', assignment_key='another', release_id=original.release_id,
        title='새 과제', starter_path=original.starter_path, starter_digest=original.starter_digest,
        starter_size_bytes=original.starter_size_bytes, assessment_path=original.assessment_path,
        assessment_digest=original.assessment_digest, runner_image=original.runner_image,
        rubric_version=original.rubric_version, environment_package='python-3.12', ready=True,
        max_score=4, result_policy='immediate')
    lab_reports.configure(state, COURSE, 'another', enabled=True, version=0, actor='teacher',
                          blocks=[dict(title='목표', prompt='', required=True)])
    page = room.web.get(_PATH.replace(RELEASE, 'another'))
    assert page.status == 200 and '보고서 미저장 <strong>1명' in page.body
    assert '코드 미제출 <strong>1명' in page.body and '작성본 보기' not in page.body


def test_paging_keeps_catalog_context_and_filters_scope(room):
    for n in range(2, 52):
        _enroll(room, f'9900{n:02d}')
    params = dict(q='Python', page='3', progress='unsaved')
    first = _panel(room, **params)
    assert '현재 수강생 51명' in first and '990050' in first and '990051' not in first
    assert 'q=Python&amp;page=3&amp;progress=unsaved&amp;roster_page=2#report-list' in first
    last = _panel(room, **params, roster_page='90')
    assert '2 / 2 페이지' in last and '990051' in last and '990050' not in last
    assert 'q=Python&amp;page=3&amp;progress=missing#report-list' in last
    assert 'q=Python&amp;page=3&amp;progress=unsaved#report-list' in last
    assert not re.search(r'roster_page=\d+', last)
    assert room.web.get(_CATALOG, progress='unsaved').status == 400
    assert room.web.post(revision='1', **params, roster_page='2').headers['Location'] == (
        _PATH + '?q=Python&page=3&progress=unsaved&roster_page=2#report-status')


def test_progress_query_is_bounded_and_read_access_is_enforced(room):
    for changes in (dict(progress='unknown'), dict(roster_page='0'), dict(roster_page='100000')):
        assert room.web.get(**changes).status == 400
        assert room.web.post(revision='1', **changes).status == 400
    assert lab_reports.setting(room.web.state, COURSE, RELEASE)['version'] == 1
    room.web.site.principal = InstructorPrincipal('user', 'reader', '조회자', 'assistant', 1, frozenset([COURSE]))
    result = room.web.get(progress='unsaved')
    assert result.status == 403 and KEY not in result.body
