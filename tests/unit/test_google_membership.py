"""Synthetic verified identities, real SQLite membership, no credentials or network."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.google_membership import GoogleMembership, parse_csv
from autograde.platform_state import PlatformAccessDenied, PlatformNotFound, PlatformStateStore
from autograde.student_registration import InvalidStudentCredentials, RegistrationError

COURSE = 'come2201'
OTHER = 'come3105'
KEY = '0020260001'
EMAIL = 'synthetic.member@gmail.com'
ACTOR = 'teacher'
ROSTER = [{'id': 'classroom-id', 'email': EMAIL}]
PASSWORD = 'standard local login'


@pytest.fixture
def google(tmp_path):
    return GoogleMembership(PlatformStateStore(tmp_path / 'google.sqlite'))


def upload(google, course=COURSE, key=KEY, email=EMAIL):
    content = f'student_key,email\n{key},{email}\n'.encode()
    change = google.preview_csv(course, content, actor=ACTOR)
    return google.apply_csv(course, change['change_id'], actor=ACTOR)


def login(google, *, sub='google-id', email=EMAIL, verified=True, hd=None):
    return google.authenticate(sub=sub, email=email, email_verified=verified, hd=hd)


def sync(google, roster=ROSTER, course=COURSE, classroom_id='abc123', **kwargs):
    return google.sync_classroom(course, classroom_id, 'Synthetic class', roster, actor=ACTOR, **kwargs)


def enrolled(google, account):
    return {r['course_key'] for r in google.members.summary(account) if r['enrolled']}


def test_preview_authentication_and_enrollment_share_the_member_verifier(google):
    checks = []
    preview = google.preview_csv(COURSE, f'학번,이메일\r\n{KEY},{EMAIL.upper()}\r\n'.encode('utf-8-sig'),
                                 actor=ACTOR, reauthorize=lambda: checks.append('preview'))
    assert preview['sample'] == [{'student_key': KEY, 'email': EMAIL}]
    assert preview['added'] == 1 and preview['removed'] == 0
    assert google.overview(COURSE)['total'] == 0
    with pytest.raises(RegistrationError):
        login(google)
    response = google.apply_csv(COURSE, preview['change_id'], actor=ACTOR, reauthorize=lambda: checks.append('apply'))
    assert checks == ['preview', 'apply']
    assert response['rows'][0]['status'] == 'awaiting_login'
    with pytest.raises(RegistrationError):
        google.members.register(KEY, PASSWORD)
    account = login(google)
    assert account['verified'] and account['login_provider'] == 'google'
    assert account['student_key'] == KEY and account['student_id']
    assert google.members.account(KEY) == login(google, email=EMAIL.upper()) == account
    assert enrolled(google, account) == {COURSE}
    assert google.overview(COURSE)['matched'] == 1
    assert google.members.roster_overview(COURSE)[0]['eligible']
    assert next(c for c in google.members.summary(account) if c['course_key'] == COURSE)['eligible']
    assert 'sub' not in account and 'email' not in account
    with google.state._connection() as db:
        assert db.execute('SELECT password_hash FROM platform_student_passwords').fetchone()[0] == account['password_hash']
        assert db.execute('SELECT COUNT(*) FROM google_roster_changes').fetchone()[0] == 0
        assert db.execute("SELECT status FROM student_course_registrations").fetchone()[0] == 'matched'
    with pytest.raises(InvalidStudentCredentials):
        google.members.authenticate(KEY, PASSWORD)
    for purpose in ('activate', 'reset'):
        with pytest.raises(RegistrationError, match='Google'):
            google.members.issue_token(COURSE, KEY, purpose, actor=ACTOR, reason='test reason')


@pytest.mark.parametrize('value', [
    b'', b'student_key,email\n', b'student_key,name\n1234,A\n', b'student_key,email\n1234,invalid\n',
    b'student_key,email\n1234,student@gmail.com\n1234,other@gmail.com\n',
    b'student_key,email\n1234,student@gmail.com\n5678,Student@gmail.com\n',
    b'student_key,email\n1234,student@gmail.com,extra\n', b'student_key,email\n1234,"student@gmail.com\n',
    b'student_key,email\n1234,=student@gmail.com\n', b'student_key,email\n1234,student@.com\n',
    b'student_key,email\n12,student@gmail.com\n', b'\xff', b'x' * (1024 * 1024 + 1),
])
def test_malformed_or_ambiguous_csv_is_rejected(value):
    with pytest.raises(RegistrationError):
        parse_csv(value)


def test_preview_is_bound_to_actor_course_snapshot_and_single_use(google):
    def preview():
        return google.preview_csv(COURSE, f'student_key,email\n{KEY},{EMAIL}\n'.encode(), actor=ACTOR)['change_id']
    change = preview()
    with pytest.raises(RegistrationError):
        google.apply_csv(COURSE, change, actor='another')
    with pytest.raises(RegistrationError):
        google.apply_csv(OTHER, change, actor=ACTOR)
    sync(google)
    with pytest.raises(RegistrationError):
        google.apply_csv(COURSE, change, actor=ACTOR)
    change = preview()
    with google.state._write() as db:
        db.execute('UPDATE google_roster_changes SET expires_at=0')
    with pytest.raises(RegistrationError):
        google.apply_csv(COURSE, change, actor=ACTOR)
    change = preview()
    with pytest.raises(PlatformAccessDenied):
        google.apply_csv(COURSE, change, actor=ACTOR, reauthorize=deny)
    assert google.overview(COURSE)['total'] == 0
    google.apply_csv(COURSE, change, actor=ACTOR)
    with pytest.raises(RegistrationError):
        google.apply_csv(COURSE, change, actor=ACTOR)


def deny():
    raise PlatformAccessDenied()


def test_google_requires_verified_authoritative_mailbox_and_pins_subject(google):
    upload(google)
    for invalid in ({'verified': False}, {'verified': 'true'}, {'sub': ''}, {'email': 'syntheticmember@gmail.com'}):
        with pytest.raises(RegistrationError):
            login(google, **invalid)
    linked = login(google)
    for invalid in ({'sub': 'different-id'}, {'email': 'renamed@gmail.com'}):
        with pytest.raises(RegistrationError):
            login(google, **invalid)
    assert login(google) == linked
    assert upload(google, OTHER, '20260002', EMAIL)['blocked'] == 1
    assert upload(google, OTHER, KEY, 'other@gmail.com')['blocked'] == 1
    assert enrolled(google, login(google)) == {COURSE}
    target = 'synthetic@school.example'
    upload(google, OTHER, '20260002', target)
    with pytest.raises(RegistrationError):
        login(google, sub='workspace', email=target)
    assert enrolled(google, login(google, sub='workspace', email=target, hd='school.example')) == {OTHER}


def test_classroom_and_csv_both_required_sync_is_atomic_and_never_suspends(google):
    old = sync(google, [{'id': 'another', 'email': 'another@gmail.com'}], expected_synced_at='')
    assert old['classroom_only'] == 1
    assert upload(google)['rows'][0]['status'] == 'missing_classroom'
    with pytest.raises(RegistrationError):
        login(google)
    for roster in ([{'id': 'abc'}], [*ROSTER, *ROSTER], [{'id': 'other', 'email': EMAIL}, *ROSTER]):
        with pytest.raises(RegistrationError):
            sync(google, roster)
    with pytest.raises(PlatformAccessDenied):
        sync(google, reauthorize=deny)
    with pytest.raises(RegistrationError):
        sync(google, course=OTHER)
    with pytest.raises(RegistrationError):
        sync(google, classroom_id='changed')
    with pytest.raises(RegistrationError):
        sync(google, expected_synced_at='')
    assert google.overview(COURSE)['synced_at'] == old['synced_at']
    result = sync(google, expected_synced_at=old['synced_at'])
    assert result['classroom_only'] == 0 and result['rows'][0]['status'] == 'awaiting_login'
    account = login(google)
    assert enrolled(google, account) == {COURSE}
    removed = sync(google, [])
    assert removed['rows'][0]['status'] == 'missing_classroom' and removed['rows'][0]['enrolled']
    assert enrolled(google, account) == {COURSE}


def test_sync_enrolls_a_previously_known_subject_and_cannot_reactivate(google):
    upload(google, OTHER)
    account = login(google)
    sync(google, [])
    upload(google)
    assert enrolled(google, login(google)) == {OTHER}
    assert sync(google)['matched'] == 1
    assert enrolled(google, account) == {COURSE, OTHER}
    EnrollmentAdminService(google.state, b's' * 32).set_active(COURSE, KEY, False)
    assert sync(google)['blocked'] == 1
    assert upload(google)['blocked'] == 1
    assert enrolled(google, login(google)) == {OTHER}
    with google.state._write() as db:
        db.execute('UPDATE student_accounts SET active=0')
    with pytest.raises(RegistrationError):
        login(google)


def test_replaced_google_list_cannot_leak_enrollment_via_local_roster(google):
    upload(google, OTHER)
    account = login(google)
    sync(google, [])
    upload(google)
    google.members.upload_eligibility(COURSE, f'student_key\n{KEY}\n'.encode())
    with pytest.raises(RegistrationError):
        google.members.request_course(account, COURSE)
    upload(google, COURSE, '20260002', 'other@gmail.com')
    sync(google)
    assert enrolled(google, login(google)) == {OTHER}


def test_local_review_matches_reservation_and_hides_global_account_facts(google):
    m = google.members
    roster = f'student_key\n{KEY}\n'.encode()
    m.upload_eligibility(OTHER, roster)
    assert m.roster_overview(OTHER)[0]['admission'] is None
    upload(google)
    with pytest.raises(RegistrationError) as denied:
        m.register(KEY, PASSWORD)
    assert denied.value.status == 409
    before, = m.roster_overview(OTHER)
    assert before['admission'] == 'account_method'
    account = login(google)
    with google.state._write() as db:
        db.execute('INSERT INTO admin_student_profiles VALUES (?, ?, ?)',
                   (account['student_id'], 'Private name', 'now'))
    after, = m.roster_overview(OTHER)
    assert before == after and not after['name']
    assert after['account_active'] is None and after['student_id'] is None and after['verified'] is None
    with pytest.raises(RegistrationError) as denied:
        m.request_course(account, OTHER)
    assert denied.value.status == 403
    assert enrolled(google, account) == {COURSE}
    assert m.preview_eligibility(OTHER, roster, 'add', actor=ACTOR)['account_checks'] == 1
    # A matching instructor Google roster can now connect the same student.
    assert upload(google, OTHER)['matched'] == 1
    assert enrolled(google, account) == {COURSE, OTHER}


def test_external_collision_does_not_disable_an_existing_local_member(google):
    m = google.members
    roster = f'student_key\n{KEY}\n'.encode()
    m.upload_eligibility(OTHER, roster)
    account = m.register(KEY, PASSWORD, course=OTHER)
    assert upload(google)['rows'][0]['status'] == 'conflict'
    assert m.roster_overview(OTHER)[0]['admission'] is None
    token = m.issue_token(OTHER, KEY, 'activate', actor=ACTOR, reason='local identity checked')
    active = m.activate_token(account, token['token'])
    assert m.preview_eligibility(OTHER, roster, 'replace', actor=ACTOR)['account_checks'] == 0
    assert m.roster_overview(OTHER)[0]['has_password'] and enrolled(google, active) == {OTHER}


def test_never_adopts_local_unverified_login_or_preexisting_platform_identity(google):
    local = google.members.register(KEY, PASSWORD, course=COURSE)
    assert upload(google)['rows'][0]['status'] == 'conflict'
    with pytest.raises(RegistrationError):
        login(google)
    assert google.members.authenticate(KEY, PASSWORD) == local
    google.members.upload_eligibility(COURSE, f'student_key\n{KEY}\n'.encode())
    token = google.members.issue_token(COURSE, KEY, 'activate', actor=ACTOR, reason='test reason')
    verified = google.members.activate_token(local, token['token'])
    assert not enrolled(google, verified)
    EnrollmentAdminService(google.state, b's' * 32).add_student(OTHER, student_key='20260002', password='102938')
    assert upload(google, OTHER, '20260002', 'other@gmail.com')['blocked'] == 1
    with pytest.raises(RegistrationError):
        login(google, email='other@gmail.com')


def test_ambiguous_first_binding_is_blocked_across_sections(google):
    upload(google, COURSE)
    upload(google, OTHER, '20260002')
    assert google.overview(COURSE)['blocked'] == 1
    with pytest.raises(RegistrationError):
        login(google)
    upload(google, OTHER)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(login, [google, google])
    assert a == b and enrolled(google, a) == {COURSE, OTHER}


@pytest.mark.parametrize('operation', ['delete', 'archive'])
def test_privacy_closure_preserves_shared_identity_then_erases_google_data(google, operation):
    courses = CourseAdminService(google.state)
    sync(google)
    upload(google)
    member = login(google)
    upload(google, OTHER)
    google.preview_csv(COURSE, f'student_key,email\n{KEY},{EMAIL}\n'.encode(), actor=ACTOR)
    for course in (COURSE, OTHER):
        if operation == 'archive':
            courses.set_status(course, 'archived')
        else:
            review = courses.deletion_preview(course)
            courses.delete_course(course, confirm_course=course, expected_state=review['expected_state'])
        with google.state._connection() as db:
            for table in ('google_roster_students', 'google_classrooms', 'google_classroom_students', 'google_roster_changes'):
                assert not db.execute(f'SELECT 1 FROM {table} WHERE course_key=?', (course,)).fetchone()
            assert db.execute('SELECT COUNT(*) FROM google_student_links').fetchone()[0] == int(course == COURSE)
        if course == COURSE:
            assert enrolled(google, login(google)) == {OTHER} and google.members.account(KEY) == member
        with pytest.raises(PlatformNotFound):
            upload(google, course)
    with pytest.raises(RegistrationError):
        login(google)


def test_archiving_a_conflicting_google_csv_does_not_erase_an_unrelated_account(google):
    courses = CourseAdminService(google.state)
    account = google.members.register(KEY, PASSWORD)
    upload(google)
    courses.set_status(COURSE, 'archived')
    assert google.members.authenticate(KEY, PASSWORD) == account


def test_classroom_can_be_prepared_but_not_joined_until_active(google):
    courses = CourseAdminService(google.state)
    key = courses.create_course(code='test', name='New section', year=2026, semester=2)['course_key']
    assert not google.uses_google(key)
    sync(google, course=key)
    assert google.uses_google(key)
    assert google.linked_courses([OTHER]) == {}
    assert google.linked_courses([key]) == {'abc123': key}
    upload(google, key)
    with pytest.raises(RegistrationError):
        login(google)
    upload(google, OTHER)
    assert google.uses_google(OTHER)
    assert enrolled(google, login(google)) == {OTHER}
    assert sync(google, course=key)['matched'] == 0
    courses.set_status(key, 'active')
    assert google.overview(key)['rows'][0]['status'] == 'awaiting_login'
    assert enrolled(google, login(google)) == {key, OTHER}


def test_google_identity_cannot_enroll_through_another_sections_id_only_roster(google):
    upload(google)
    account = login(google)
    content = f'student_key\n{KEY}\n'.encode()
    google.members.upload_eligibility(OTHER, content)
    with pytest.raises(RegistrationError, match='Google'):
        google.members.request_course(account, OTHER)
    with pytest.raises(RegistrationError, match='Google'):
        google.members.request_courses(account, [COURSE, OTHER])
    assert google.members.request_course(account, COURSE)['status'] == 'matched'
    # A stale pending request must not bypass the manual request guard.
    with google.state._write() as db:
        db.execute("INSERT INTO student_course_registrations VALUES('stale',?,?,'pending','now','now',NULL)",
                   (KEY, OTHER))
    assert google.members.upload_eligibility(OTHER, content)['matched'] == 0
    assert enrolled(google, account) == {COURSE}
    assert upload(google, OTHER)['matched'] == 1
    assert enrolled(google, account) == {COURSE, OTHER}


def test_restore_blocks_rollback_of_google_requirements_and_links(google):
    import sqlite3
    from contextlib import closing
    from autograde.backup_integrity import SnapshotCheckError
    from autograde.restore_students import check_students

    def snapshot():
        result = sqlite3.connect(':memory:')
        result.row_factory = sqlite3.Row
        with google.state._connection() as db:
            db.backup(result)
        return closing(result)

    with snapshot() as old:
        old.execute('DROP VIEW student_effective_eligibility')
        for table in ('google_classroom_students', 'google_classrooms', 'google_roster_students', 'google_student_links'):
            old.execute('DROP TABLE ' + table)
        with google.state._connection() as current:
            check_students(old, current)
        upload(google)
        with google.state._connection() as current, pytest.raises(SnapshotCheckError):
            check_students(old, current)
    with snapshot() as csv:
        sync(google)
        with google.state._connection() as current, pytest.raises(SnapshotCheckError):
            check_students(csv, current)
    login(google)
    for change in ("UPDATE google_student_links SET sub='different'",
                   "DELETE FROM google_classroom_students", "DELETE FROM google_roster_students"):
        with snapshot() as saved, snapshot() as current:
            check_students(saved, current)
            current.execute(change)
            with pytest.raises(SnapshotCheckError) as denied:
                check_students(saved, current)
            assert denied.value.code == 'student_authority_mismatch'


def test_local_catalog_does_not_offer_automatic_google_sections(google):
    local = google.members.register('12340000', PASSWORD)
    assert {c['course_key'] for c in google.members.summary(local)} == {COURSE, OTHER}
    upload(google)
    assert {c['course_key'] for c in google.members.summary(local)} == {OTHER}
    with pytest.raises(RegistrationError, match='Google'):
        google.members.request_courses(local, [OTHER, COURSE])
    assert all(not row['request_status'] for row in google.members.summary(local))
    google_account = login(google)
    assert {c['course_key'] for c in google.members.summary(google_account)} == {COURSE}


def test_concurrent_first_logins_keep_sections_and_students_separate(google):
    rows = [{'id': str(i + 1), 'email': f'synthetic.autograde{i}@gmail.com'} for i in range(25)]
    sync(google, rows)
    content = 'student_key,email\n' + ''.join(f"{20260001+i},{row['email']}\n" for i, row in enumerate(rows))
    change = google.preview_csv(COURSE, content.encode(), actor=ACTOR)
    google.apply_csv(COURSE, change['change_id'], actor=ACTOR)

    def join(index):
        member = login(GoogleMembership(google.state), sub=rows[index]['id'], email=rows[index]['email'])
        assert member['student_key'] == str(20260001 + index)
        assert enrolled(google, member) == {COURSE}
        return member['student_id']

    with ThreadPoolExecutor(max_workers=10) as workers:
        ids = list(workers.map(join, range(len(rows))))
        assert len(set(ids)) == len(rows)
        assert list(workers.map(join, range(len(rows)))) == ids
    assert google.overview(COURSE)['matched'] == len(rows)


def policy_for(store, login_enabled, classroom):
    from autograde.institution_plugins import InstitutionPlugins
    return InstitutionPlugins(store.state, configured=True, default_login=login_enabled, default_classroom=classroom)


def change_plugins(policy, *, login_enabled, classroom):
    policy.update(google_login=login_enabled, classroom=classroom, revision=policy.flags().revision,
                  actor=ACTOR, reauthorize=lambda: None)


def test_classroom_only_checks_email_intersection_then_needs_real_local_member_proof(google):
    policy = policy_for(google, False, True)
    with pytest.raises(RegistrationError, match='Classroom'):
        upload(google)
    sync(google, [])
    assert upload(google)['rows'][0]['status'] == 'missing_classroom'
    with pytest.raises(RegistrationError):
        google.members.register(KEY, PASSWORD, course=COURSE)
    with pytest.raises(RegistrationError):
        google.members.issue_token(COURSE, KEY, 'activate', actor=ACTOR, reason='synthetic')
    assert sync(google)['rows'][0]['status'] == 'awaiting_account'
    with pytest.raises(RegistrationError):
        login(google)
    account = google.members.register(KEY, PASSWORD)
    assert google.overview(COURSE)['rows'][0]['status'] == 'awaiting_activation'
    assert google.members.roster_overview(COURSE)[0]['eligible']
    assert next(row for row in google.members.summary(account) if row['course_key'] == COURSE)['eligible']
    assert google.members.request_course(account, COURSE)['status'] == 'pending'
    token = google.members.issue_token(COURSE, KEY, 'activate', actor=ACTOR, reason='synthetic')
    assert not sync(google)['matched']
    sync(google, [])
    with pytest.raises(RegistrationError):
        google.members.activate_token(account, token['token'])
    assert not enrolled(google, account)
    sync(google)
    activated = google.members.activate_token(account, token['token'])
    assert enrolled(google, activated) == {COURSE}
    assert google.members.authenticate(KEY, PASSWORD) == activated
    assert not policy.snapshot().google_students
    assert google.overview(COURSE)['matched'] == 1
    EnrollmentAdminService(google.state, b's' * 32).set_active(COURSE, KEY, False)
    assert sync(google)['blocked'] == 1
    assert not enrolled(google, activated)


def test_classroom_only_allows_id_signup_only_with_eligible_intersection(google):
    policy_for(google, False, True)
    m = google.members
    roster = f'student_key\n{KEY}\n'.encode()
    m.upload_eligibility(OTHER, roster)
    sync(google, [])
    upload(google)
    assert m.roster_overview(OTHER)[0]['admission'] == 'account_method'
    with pytest.raises(RegistrationError):
        m.register(KEY, PASSWORD)
    sync(google)
    assert m.preview_eligibility(OTHER, roster, 'replace', actor=ACTOR)['account_checks'] == 0
    assert m.roster_overview(OTHER)[0]['admission'] is None
    local = m.register(KEY, PASSWORD, course=OTHER)
    code = m.issue_token(OTHER, KEY, 'activate', actor=ACTOR, reason='local identity checked')
    assert enrolled(google, m.activate_token(local, code['token'])) == {OTHER}


def test_google_disabled_cannot_bypass_classroom_gate_with_local_list(google):
    policy = policy_for(google, False, True)
    sync(google, [])
    upload(google)
    google.members.upload_eligibility(COURSE, f'student_key\n{KEY}\n'.encode())
    with pytest.raises(RegistrationError):
        google.members.issue_token(COURSE, KEY, 'activate', actor=ACTOR, reason='synthetic')
    sync(google)
    local = google.members.register(KEY, PASSWORD, course=COURSE)
    issued = google.members.issue_token(COURSE, KEY, 'activate', actor=ACTOR, reason='synthetic')
    change_plugins(policy, login_enabled=False, classroom=False)
    with pytest.raises(RegistrationError):
        google.members.activate_token(local, issued['token'])
    with pytest.raises(RegistrationError):
        sync(google)
    with pytest.raises(RegistrationError):
        upload(google)
    assert not enrolled(google, local)


def test_student_only_login_does_not_weaken_a_previous_classroom_gate(google):
    policy = policy_for(google, True, True)
    sync(google)
    upload(google)
    change_plugins(policy, login_enabled=True, classroom=False)
    with pytest.raises(RegistrationError):
        login(google)
    with pytest.raises(RegistrationError):
        upload(google)
    with pytest.raises(RegistrationError):
        sync(google)
    upload(google, OTHER)
    assert enrolled(google, login(google)) == {OTHER}
    change_plugins(policy, login_enabled=True, classroom=True)
    assert enrolled(google, login(google)) == {OTHER, COURSE}
    change_plugins(policy, login_enabled=True, classroom=False)
    assert enrolled(google, login(google)) == {OTHER, COURSE}
    change_plugins(policy, login_enabled=False, classroom=True)
    with pytest.raises(RegistrationError):
        google.members.register(KEY, PASSWORD)
    with pytest.raises(RegistrationError):
        google.members.issue_token(COURSE, KEY, 'reset', actor=ACTOR, reason='synthetic')


def test_fresh_config_required_for_csv_google_signin_and_roster_sync(google):
    policy = policy_for(google, True, True)
    upload(google)
    earlier = policy.flags().revision
    preview = google.preview_csv(COURSE, b'student_key,email\n001122,second@gmail.com\n', actor=ACTOR)
    change_plugins(policy, login_enabled=False, classroom=False)
    change_plugins(policy, login_enabled=True, classroom=True)
    with pytest.raises(RegistrationError):
        google.apply_csv(COURSE, preview['change_id'], actor=ACTOR)
    with pytest.raises(RegistrationError):
        google.authenticate(sub='id', email=EMAIL, email_verified=True, expected_revision=earlier)
    with pytest.raises(RegistrationError):
        sync(google, expected_revision=earlier)
    assert not policy.snapshot().google_students and not policy.snapshot().linked_courses
