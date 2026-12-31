import json
from dataclasses import replace

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, PlatformStateStore
from autograde.semester_results import semester_report
from test_gradebook_excel import excel
from test_semester_results import COURSE, offering, submit


@pytest.fixture
def setup(tmp_path):
    state = PlatformStateStore(tmp_path / 'state.sqlite')
    courses = CourseAdminService(state)
    students = EnrollmentAdminService(state, b's' * 32)
    for course in ('come2201', 'come3105'):
        for key in ('001', '002'):
            students.add_student(course, student_key=key, name='Synthetic ' + key, password='123' + key)
    return state, courses, students, CourseGradebook(state)


def credential(setup, key='001', course='come2201'):
    return setup[0].get_student_password_credential(student_key=key, course_key=course)


def upload(setup, rows=None, course='come2201'):
    return setup[3].import_workbook(course, excel(rows or [['학번', '중간', '기말', '출석'], ['001', 0, None, 9.5], ['002', 90, 80, 10]]), '성적.xlsx')


def publish(setup, draft, **kwargs):
    return setup[3].publish(draft['course_key'], draft['draft_id'], draft['revision'], **kwargs)


def test_preview_not_public_then_own_selected_values_only(setup):
    service = setup[3]
    draft = upload(setup)
    assert draft['student_count'] == draft['matched_count'] == 2
    assert draft['unmatched_keys'] == [] and draft['version'] == 0
    assert draft['selected_columns'] == []
    assert service.current_for_instructor('come2201') is None
    assert service.student_view('come2201', credential(setup)) is None
    book = publish(setup, draft, selected_columns=['column_2', 'column_3'])
    assert book['version'] == 1 and book['revision'] == 2
    own = service.student_view('come2201', credential(setup))
    assert own['items'] == [{'key': 'column_2', 'label': '중간', 'value': 0}, {'key': 'column_3', 'label': '기말', 'value': None}]
    assert 'student_key' not in own and 'rows' not in own and 'filename' not in own
    assert service.student_view('come2201', credential(setup, '002'))['items'][0]['value'] == 90
    assert service.student_view('come3105', credential(setup, course='come3105')) is None
    assert service.current_for_instructor('come2201')['selected_columns'] == ['column_2', 'column_3']
    assert service.current_for_instructor('come3105') is None


def test_atomic_replacement_does_not_merge_missing_students_or_publish_draft(setup):
    service = setup[3]
    first = publish(setup, upload(setup))
    replacement = upload(setup, [['학번', '출석'], ['001', 8]])
    assert replacement['missing_student_count'] == 1
    assert service.student_view('come2201', credential(setup, '002'))['version'] == 1
    second = publish(setup, replacement)
    assert second['version'] == 2 and service.review('come2201', first['draft_id'])['status'] == 'superseded'
    assert service.student_view('come2201', credential(setup))['items'] == [{'key': 'column_2', 'label': '출석', 'value': 8}]
    assert service.student_view('come2201', credential(setup, '002')) is None


def test_unmatched_and_revoked_roster_are_rechecked_at_publish(setup):
    state, _, students, service = setup
    draft = upload(setup, [['학번', '기말'], ['unknown', 100]])
    assert draft['unmatched_keys'] == ['unknown']
    with pytest.raises(PlatformConflict, match='명단'):
        publish(setup, draft)
    students.add_student('come2201', student_key='unknown', password='123456')
    assert publish(setup, draft)['matched_count'] == 1
    another = upload(setup)
    second_id = credential(setup, '002').student_id
    with state._write() as db:
        db.execute("UPDATE platform_enrollments SET active=0 WHERE student_id=? AND course_key='come2201'", (second_id,))
    with pytest.raises(PlatformConflict, match='명단'):
        publish(setup, another)


def test_publication_cas_prevents_old_draft_overwriting_newer_gradebook(setup):
    service = setup[3]
    first, second = upload(setup), upload(setup)
    publish(setup, second)
    with pytest.raises(PlatformConflict, match='다른 성적표'):
        publish(setup, first)
    with pytest.raises(PlatformConflict):
        service.publish('come2201', second['draft_id'], second['revision'])
    assert service.student_view('come2201', credential(setup))['publication_id'] == second['draft_id']


def test_hide_and_delete_draft_are_scope_and_revision_checked(setup):
    service = setup[3]
    draft = upload(setup)
    with pytest.raises(PlatformNotFound):
        service.review('come3105', draft['draft_id'])
    with pytest.raises(PlatformConflict):
        service.delete_draft('come2201', draft['draft_id'], 999)
    service.delete_draft('come2201', draft['draft_id'], draft['revision'])
    with pytest.raises(PlatformNotFound):
        service.review('come2201', draft['draft_id'])
    book = publish(setup, upload(setup))
    with pytest.raises(PlatformConflict):
        service.delete_draft('come2201', book['draft_id'], book['revision'])
    assert service.hide('come2201', book['draft_id'], book['revision'])['status'] == 'hidden'
    assert service.student_view('come2201', credential(setup)) is None
    assert service.current_for_instructor('come2201') is None
    with pytest.raises(PlatformNotFound):
        service.current_for_instructor('unknown-course')


def restore(setup, book):
    return setup[3].restore_draft(book['course_key'], book['draft_id'], book['revision'])


def stored(state, draft):
    with state._connection() as db:
        return dict(db.execute('SELECT b.*,s.revision AS active_revision FROM course_gradebooks b '
                               'JOIN course_gradebook_state s USING(course_key) WHERE b.draft_id=?',
                               (draft['draft_id'],)).fetchone())


def test_only_pending_restoration_is_incompatible_with_old_revision_gate(setup):
    state, _, _, service = setup
    ordinary = upload(setup, [['학번', '출석률'], ['001', '95.0%']])
    before = stored(state, ordinary)
    assert before['base_revision'] == before['active_revision'] == 0
    book = publish(setup, ordinary)
    hidden = service.hide('come2201', book['draft_id'], book['revision'])
    pending = restore(setup, hidden)
    staged = stored(state, pending)
    # 6927bcf50145 compares these values directly and refuses an unequal pair.
    assert staged['base_revision'] == -1 - staged['active_revision'] < 0
    assert service.student_view('come2201', credential(setup)) is None
    republished = publish(setup, pending, reviewed_id=pending['review_id'], selected_columns=['column_2'])
    row = stored(state, republished)
    assert row['base_revision'] == staged['active_revision']
    column = json.loads(row['columns_json'])[0]
    assert column['_restore'] == {'version': 1}
    assert column['_published_draft'] == republished['draft_id'] and column['_published_rows'] == 1
    assert republished['columns'] == [{'key': 'column_2', 'label': '출석률'}]
    assert service.student_view('come2201', credential(setup))['items'][0]['value'] == '95.0%'


@pytest.mark.parametrize('damage', ['missing_marker', 'unprotected_revision'])
def test_incomplete_restore_binding_is_not_an_ordinary_upload(setup, damage):
    state, _, _, service = setup
    book = publish(setup, upload(setup))
    draft = restore(setup, service.hide('come2201', book['draft_id'], book['revision']))
    row = stored(state, draft)
    columns = json.loads(row['columns_json'])
    if damage == 'missing_marker':
        del columns[0]['_restore']
    else:
        row['base_revision'] = row['active_revision']
    with state._write() as db:
        db.execute('UPDATE course_gradebooks SET columns_json=?,base_revision=? WHERE draft_id=?',
                   (json.dumps(columns), row['base_revision'], draft['draft_id']))
    with pytest.raises(PlatformConflict, match='복원'):
        publish(setup, draft)
    assert service.current_for_instructor('come2201') is None


def test_archiving_erases_pending_and_published_restore_bindings(setup):
    state, courses, _, service = setup
    original = publish(setup, upload(setup))
    second = publish(setup, restore(setup, service.hide('come2201', original['draft_id'], original['revision'])))
    pending = restore(setup, service.hide('come2201', second['draft_id'], second['revision']))
    courses.set_status('come2201', 'archived')
    with state._connection() as db:
        for table in ('course_gradebook_state', 'course_gradebooks', 'course_gradebook_rows'):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE course_key='come2201'").fetchone()
    with pytest.raises(PlatformConflict, match='보관'):
        publish(setup, pending)


@pytest.mark.parametrize('copied', ['none', 'count_only', 'publication', 'unowned_publication'])
def test_semester_draft_after_legacy_rollback_rebinds_only_own_publication_metadata(offering, copied):
    state, first, _, _ = offering
    submit(state, first, 'zero', score=0)
    service = CourseGradebook(state)
    old = service.import_workbook(COURSE, excel([['학번', '출석률'], ['0001', '95.0%']]), 'scores.xlsx')
    original = service.publish(COURSE, old['draft_id'], old['revision'])
    hidden = service.hide(COURSE, original['draft_id'], original['revision'])
    restored = service.restore_draft(COURSE, hidden['draft_id'], hidden['revision'])
    current = service.publish(COURSE, restored['draft_id'], restored['revision'])
    snapshot = semester_report(state, COURSE)['snapshot_id']
    draft = service.draft_semester(COURSE, policy='latest', mode='all', assignment_keys=None,
                                   expected_snapshot=snapshot)
    assert draft['student_count'] == 2 and current['student_count'] == 1
    if copied != 'none':
        # The old planner copies the previous book's raw columns and appends
        # a fresh semester_review. It does not know the new internal fields.
        extra = json.loads(stored(state, current)['columns_json'])[0]
        if copied == 'count_only':
            del extra['_restore']
        if copied == 'unowned_publication':
            del extra['_published_draft']
        columns = draft['columns']
        columns[0] = extra
        with state._write() as db:
            db.execute('UPDATE course_gradebooks SET columns_json=? WHERE draft_id=?',
                       (json.dumps(columns), draft['draft_id']))
    before = stored(state, draft)
    review = service.review(COURSE, draft['draft_id'])
    assert stored(state, draft) == before
    assert 'restored_from_version' not in review and review['semester_review']['snapshot'] == snapshot
    assert review['columns'][0] == {'key': 'column_2', 'label': '출석률'}
    published = service.publish(COURSE, draft['draft_id'], draft['revision'], reviewed_id=review['review_id'])
    column = json.loads(stored(state, published)['columns_json'])[0]
    assert column['_published_rows'] == 2 and column['_published_draft'] == draft['draft_id']
    assert '_restore' not in column and published['rows'][0]['values']['column_2'] == '95.0%'
    hidden = service.hide(COURSE, published['draft_id'], published['revision'])
    with state._write() as db:
        db.execute("DELETE FROM course_gradebook_rows WHERE draft_id=? AND student_key='0002'",
                   (hidden['draft_id'],))
    with pytest.raises(PlatformConflict, match='불완전'):
        service.restore_draft(COURSE, hidden['draft_id'], hidden['revision'])


def test_restore_superseded_copies_only_public_values_and_publishes_new_version(setup):
    state, _, _, service = setup
    first = publish(setup, upload(setup), selected_columns=['column_3', 'column_2'])
    current = publish(setup, upload(setup, [['학번', '대체'], ['001', 25]]))
    previous = service.review('come2201', first['draft_id'])
    snapshot = restore(setup, previous)
    assert snapshot['status'] == 'draft' and snapshot['version'] == 0
    assert snapshot['draft_id'] not in (first['draft_id'], current['draft_id'])
    assert snapshot['title'] == first['title'] and snapshot['restored_from_version'] == 1
    assert snapshot['columns'] == first['columns'][:2]
    assert snapshot['selected_columns'] == ['column_2', 'column_3']
    assert [r['values'] for r in snapshot['rows']] == [
        {'column_2': 0, 'column_3': None}, {'column_2': 90, 'column_3': 80}]
    assert service.review('come2201', first['draft_id']) == previous
    assert service.current_for_instructor('come2201') == current
    assert service.student_view('come2201', credential(setup, '002')) is None
    assert service.list_for_instructor('come2201')[0]['restored_from_version'] == 1
    with state._connection() as db:
        values = db.execute('SELECT values_json FROM course_gradebook_rows WHERE draft_id=?',
                            (snapshot['draft_id'],)).fetchall()
        assert all('column_4' not in row[0] for row in values)
    with pytest.raises(ValueError, match='점수 항목'):
        publish(setup, snapshot, selected_columns=['column_4'])
    third = publish(setup, snapshot, reviewed_id=snapshot['review_id'], selected_columns=['column_2'])
    assert third['version'] == 3 and third['restored_from_version'] == 1
    student = service.student_view('come2201', credential(setup, '002'))
    assert student['items'] == [{'key': 'column_2', 'label': '중간', 'value': 90}]
    assert set(student) == {'publication_id', 'title', 'published_at', 'version', 'items'}
    again = restore(setup, service.hide('come2201', third['draft_id'], third['revision']))
    assert again['restored_from_version'] == 3 and again['columns'] == first['columns'][:1]
    assert service.student_view('come2201', credential(setup)) is None
    assert publish(setup, again)['version'] == 4


def test_restore_legacy_hidden_drops_semester_bindings_and_stays_private(setup):
    state, _, _, service = setup
    book = publish(setup, upload(setup), selected_columns=['column_4'])
    hidden = service.hide('come2201', book['draft_id'], book['revision'])
    # A release predating row counts, including a now-obsolete semester review.
    columns = book['columns']
    columns[-1].update(origin='semester_total', assignment_keys=['previous'], semester_review={'policy': 'stale'})
    with state._write() as db:
        db.execute('UPDATE course_gradebooks SET columns_json=? WHERE draft_id=?',
                   (json.dumps(columns), book['draft_id']))
    snapshot = restore(setup, hidden)
    assert snapshot['columns'] == [{'key': 'column_4', 'label': '출석'}]
    assert 'semester_review' not in snapshot
    assert service.current_for_instructor('come2201') is None
    assert publish(setup, snapshot)['version'] == 2


def test_restore_rejects_wrong_status_scope_stale_revision_and_archived_course(setup):
    state, _, _, service = setup
    draft = upload(setup)
    with pytest.raises(PlatformConflict):
        restore(setup, draft)
    book = publish(setup, draft)
    with pytest.raises(PlatformConflict):
        restore(setup, book)
    hidden = service.hide('come2201', book['draft_id'], book['revision'])
    with pytest.raises(PlatformConflict, match='다른 화면'):
        restore(setup, book)
    with pytest.raises(PlatformNotFound):
        service.restore_draft('come3105', hidden['draft_id'], hidden['revision'])
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key='come2201'")
    with pytest.raises(PlatformConflict, match='보관'):
        restore(setup, hidden)
    assert len(service.list_for_instructor('come2201')) == 1


@pytest.mark.parametrize('change', ['inactive', 'reassigned', 'cascade'])
def test_restore_checks_every_original_identity_on_clone_and_again_on_publish(setup, change):
    state, _, students, service = setup
    book = publish(setup, upload(setup))
    hidden = service.hide('come2201', book['draft_id'], book['revision'])
    snapshot = restore(setup, hidden)
    student_id = credential(setup, '002').student_id
    if change == 'inactive':
        students.set_active('come2201', '002', False)
    elif change == 'reassigned':
        students.add_student('come2201', student_key='003', password='789003')
        with state._write() as db:
            db.execute("UPDATE platform_students SET student_key='former' WHERE id=?", (student_id,))
            db.execute("UPDATE platform_students SET student_key='002' WHERE student_key='003'")
        assert credential(setup, '002').student_id != student_id
    else:
        with state._write() as db:
            db.execute('DELETE FROM platform_student_passwords WHERE enrollment_id IN '
                       '(SELECT id FROM platform_enrollments WHERE student_id=?)', (student_id,))
            db.execute('DELETE FROM platform_enrollments WHERE student_id=?', (student_id,))
            db.execute('DELETE FROM admin_student_profiles WHERE student_id=?', (student_id,))
            db.execute('DELETE FROM platform_students WHERE id=?', (student_id,))
        assert service.review('come2201', hidden['draft_id'])['student_count'] == 1
    with pytest.raises(PlatformConflict):
        restore(setup, hidden)
    # A freshly loaded preview cannot authorize reassignment or fewer recipients.
    reviewed = service.review('come2201', snapshot['draft_id'])
    if change != 'cascade':
        assert reviewed['unmatched_keys'] == ['002'] and not reviewed['rows'][1]['matched']
        assert service.review('come2201', hidden['draft_id'])['unmatched_keys'] == ['002']
    with pytest.raises(PlatformConflict):
        publish(setup, reviewed, reviewed_id=reviewed['review_id'])
    assert service.current_for_instructor('come2201') is None
    assert len(service.list_for_instructor('come2201')) == 2


@pytest.mark.parametrize('change', ['removed_row', 'added_enrollment', 'new_publication'])
def test_restore_publish_rejects_changes_since_clone_even_without_review_id(setup, change):
    state, _, students, service = setup
    first = publish(setup, upload(setup))
    current = publish(setup, upload(setup))
    snapshot = restore(setup, service.review('come2201', first['draft_id']))
    if change == 'removed_row':
        with state._write() as db:
            db.execute("DELETE FROM course_gradebook_rows WHERE draft_id=? AND student_key='002'",
                       (snapshot['draft_id'],))
    elif change == 'added_enrollment':
        students.add_student('come2201', student_key='003', password='789003')
    else:
        current = publish(setup, upload(setup))
    with pytest.raises(PlatformConflict, match='복원'):
        publish(setup, snapshot)
    assert service.current_for_instructor('come2201')['draft_id'] == current['draft_id']


@pytest.mark.parametrize('selected', [[], ['unknown'], ['column_2', 'column_2']])
def test_invalid_publication_column_selection(setup, selected):
    with pytest.raises(ValueError, match='점수 항목'):
        publish(setup, upload(setup), selected_columns=selected)


def test_reads_recheck_course_enrollment_password_and_current_member(setup):
    state, _, _, service = setup
    publish(setup, upload(setup))
    current = credential(setup)
    with pytest.raises(PlatformAccessDenied):
        service.student_view('come3105', current)
    with pytest.raises(PlatformAccessDenied):
        service.student_view('come2201', replace(current, password_hash='revoked'))
    from autograde.student_registration import initialize
    initialize(state)
    with state._write() as db:
        db.execute('INSERT INTO student_accounts(student_key,password_hash,student_id,verified,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                   ('001','synthetic-verifier',current.student_id,1,'now','now'))
    assert service.student_view('come2201', current, member_verifier=('001', 'synthetic-verifier'))
    with pytest.raises(PlatformAccessDenied):
        service.student_view('come2201', current, member_verifier=('001', 'revoked-verifier'))
    with state._write() as db:
        db.execute("UPDATE platform_enrollments SET active=0 WHERE course_key='come2201' AND student_id=?", (current.student_id,))
    with pytest.raises(PlatformAccessDenied):
        service.student_view('come2201', current)


def test_preparation_course_allows_instructor_draft_but_no_student_access(setup):
    course = setup[1].create_course(code='new', name='New course', year=2026, semester='2')['course_key']
    setup[2].add_student(course, student_key='001', password='123001')
    draft = upload(setup, [['학번', '점수'], ['001', 20]], course=course)
    publish(setup, draft)
    with pytest.raises(PlatformAccessDenied):
        setup[3].student_view(course, credential(setup, course=course))
