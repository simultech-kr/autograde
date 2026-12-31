"""Real HTTP, durable queue, migration and process-launch integration coverage."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import base64
import json
import re
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import autograde.platform_state as state_module
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.pilot_config import PilotConfigError, load_pilot_config
from autograde.pilot_roster import initialize_student_roster, initialize_web_roster, RosterBootstrapError
from autograde.platform_auth import hash_student_password
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PilotLocalGrader
from autograde.platform_portal import CourseAPI, CoursePortal
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths
from autograde.workspace import WorkspaceBuilder
from test_course_portal import API, WEB, SECRET, connect, cookie, csrf, login, register_member, request, serving


@pytest.fixture
def runtime(tmp_path):
    paths = AppPaths.from_value(tmp_path / 'data').ensure()
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    students = EnrollmentAdminService(state, SECRET)
    bundles = BundleStore(paths.bundles)
    graders, created = [], []
    password_slots = threading.BoundedSemaphore(4)

    def factory(key):
        created.append(key)
        grader = PilotLocalGrader()
        graders.append(grader)
        processor = BundleSubmissionProcessor(state=state, course_key=key,
            workspace_builder=WorkspaceBuilder(paths.workspaces), grader=grader)
        service = StudentPlatformService(state=state, server_secret=SECRET, course_key=key,
            public_base_url=API, bundle_store=bundles, instructor_token='instructor' * 4,
            notify_bundle_submission=lambda value: worker.submission_available(value))
        service._password_verification_slots = password_slots
        return service, processor

    registry = CourseRuntimeRegistry(courses, factory)
    courses.before_activate = lambda key: registry[key]
    worker = SharedCourseWorker(state, registry, worker_count=4, recovery_interval_seconds=0.05)
    portal = CoursePortal(registry, SECRET, WEB, API, courses=courses)
    api = CourseAPI(registry, SECRET, courses=courses)
    worker.start()
    try:
        with ExitStack() as stack:
            web_server = stack.enter_context(serving(portal, WEB))
            api_server = stack.enter_context(serving(api, API))
            yield SimpleNamespace(paths=paths, state=state, courses=courses, students=students, bundles=bundles,
                                  registry=registry, worker=worker, web=web_server, api=api_server,
                                  created=created)
    finally:
        worker.stop(10)
        for grader in graders:
            grader.close()


def add_assignment(runtime, key):
    starter = runtime.paths.root / ('starter-' + key)
    starter.mkdir()
    (starter / 'answer.txt').write_text('answer', encoding='utf-8')
    bundle = runtime.bundles.create_from_directory(starter, kind='starter')
    assessment = runtime.paths.root / ('assessment-' + key)
    assessment.mkdir()
    (assessment / 'grade.py').write_text(
        'import json,os\nfrom pathlib import Path\n'
        'answer=(Path(os.environ["AUTOGRADE_SUBMISSION_DIR"])/"answer.txt").read_text()\n'
        'print(json.dumps({"score":10 if answer=="solution" else 0,"max_score":10,"rubric":{},"diagnostics":[]}))\n',
        encoding='utf-8')
    digest = WorkspaceBuilder(runtime.paths.workspaces).digest_instructor_tree(assessment).sha256
    now = datetime.now(timezone.utc)
    return runtime.state.register_bundle_assignment_release(assignment_id='asn_' + key, course_key=key,
        assignment_key='lab01', release_id='v1', title='Synthetic lab ' + key,
        starter_path=str(bundle.path), starter_digest=bundle.digest, starter_size_bytes=bundle.compressed_bytes,
        assessment_path=str(assessment), assessment_digest=digest, runner_image='pilot-local:v1',
        rubric_version='v1', max_score=10, result_policy='immediate',
        opens_at=now - timedelta(days=1), due_at=now + timedelta(days=1), ready=True)


def claim_assignment(runtime, key, student, password):
    status, headers, body = login(runtime.web, key, password, student)
    assert status == 200, body
    status, _, body = request(runtime.web, f'/courses/{key}/claims', method='POST', origin=WEB,
        cookie=cookie(headers), data={'csrf': csrf(body), 'assignment_id': 'asn_' + key})
    assert status == 200, body
    return re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', body)[1].decode()


def test_new_course_after_pool_started_real_http_acceptance_and_archive(runtime):
    original_threads = tuple(runtime.worker._threads)
    assert len(original_threads) == 4 and runtime.worker.healthy
    key = runtime.courses.create_course(code='new101', name='New course', year=2026, semester='2')['course_key']
    assert key not in runtime.created
    assert request(runtime.web, '/courses/' + key)[0] == 403
    assert key.encode() not in request(runtime.web, '/student')[2]
    runtime.courses.set_status(key, 'active')
    register_member(runtime.state, '0001', [key])
    add_assignment(runtime, key)
    assert runtime.created.count(key) == 1
    assert key.encode() in request(runtime.web, '/courses/' + key)[2]
    _, tokens = connect(runtime.api, claim_assignment(runtime, key, '0001', 'student-pass-2026'))
    status, _, body = request(runtime.api, '/v1/accepted-assignments', token=tokens['access_token'])
    assert status == 200 and key.encode() in body
    assert request(runtime.api, '/v1/assignments/asn_come2201/starter', token=tokens['access_token'])[0] in (403, 404)
    status, headers, body = login(runtime.web, key, student='0001')
    old_cookie, old_csrf = cookie(headers), csrf(body)
    runtime.courses.set_status(key, 'archived')
    # Course archival erases personal records and permanently closes enrollment.
    assert runtime.courses.archive_status(key)['cleanup_status'] == 'complete'
    assert runtime.students.list_students(key) == []
    with pytest.raises(PlatformConflict):
        runtime.courses.set_status(key, 'active')
    assert key.encode() not in request(runtime.web, '/student')[2]
    assert request(runtime.web, '/courses/' + key, cookie=old_cookie)[0] == 403
    assert request(runtime.web, f'/courses/{key}/claims', method='POST', origin=WEB, cookie=old_cookie,
                   data={'csrf': old_csrf, 'assignment_id': 'asn_' + key})[0] == 403
    assert request(runtime.api, '/v1/me', token=tokens['access_token'])[0] == 401
    assert request(runtime.api, '/v1/tokens/refresh', method='POST',
                   data={'refresh_token': tokens['refresh_token']})[0] == 401
    assert request(runtime.web, f'/courses/{key}/login')[0] == 403
    assert tuple(runtime.worker._threads) == original_threads
    assert request(runtime.web, '/courses/unknown101')[0] == 404
    assert 'unknown101' not in runtime.created


def test_late_course_joins_the_next_refill_during_an_actual_grading_backlog(runtime, monkeypatch):
    pool = runtime.worker
    assert pool.stop(3)
    for course in ('come2201', 'come3105'):
        add_assignment(runtime, course)
    source = runtime.paths.root / 'solution'
    source.mkdir()
    (source / 'answer.txt').write_text('solution', encoding='utf-8')
    bundle = runtime.bundles.create_from_directory(source, kind='submission').path.read_bytes()

    def submit(course, student):
        register_member(runtime.state, student, [course])
        _, tokens = connect(runtime.api, claim_assignment(runtime, course, student, 'student-pass-2026'))
        status, _, body = request(runtime.api, f'/v1/assignments/asn_{course}/submissions',
                                  method='POST', token=tokens['access_token'], raw=bundle)
        assert status == 202, body
        return json.loads(body)['submission']['submission_id']

    # Recover durable SQLite receipts after a restart. Hold the first wave
    # until the second course obtains an HTTP receipt, without holding a DB lock.
    size = pool.worker_count
    early = [submit('come2201', f'{i:06}') for i in range(2 * size + 1)]
    started = threading.Barrier(size + 1, timeout=5)
    proceed, finished = threading.Event(), threading.Event()
    admitted, completed = [], []
    notify, process = pool.notify, pool.processor.process

    def admit(sid):
        admitted.append(sid)
        return notify(sid)

    def grade(sid):
        if sid in admitted[:size]:
            started.wait()
            assert proceed.wait(10)
        outcome = process(sid)
        completed.append(sid)
        if len(completed) == len(early) + 1:
            finished.set()
        return outcome

    monkeypatch.setattr(pool, 'notify', admit)
    monkeypatch.setattr(pool.processor, 'process', grade)
    pool.start()
    try:
        started.wait()
        late = submit('come3105', '101010')
        assert runtime.state.get_bundle_submission(late).state.value == 'accepted'
        proceed.set()
        assert finished.wait(15)
    finally:
        proceed.set()
        assert pool.stop(5)
    assert admitted[size] == late
    assert sorted(admitted) == sorted(completed) == sorted([*early, late])
    with runtime.state._connection() as db:
        assert db.execute("SELECT count(*) FROM bundle_submission_requests WHERE state='published'").fetchone()[0] == len(admitted)
        assert db.execute("SELECT count(*) FROM bundle_submission_results WHERE score=10").fetchone()[0] == len(admitted)


def test_twenty_five_real_http_submissions_across_dynamic_courses_fixed_pool(runtime):
    keys = ['come2201', 'come3105']
    key = runtime.courses.create_course(code='extra', name='Third course', year=2026, semester='2')['course_key']
    runtime.courses.set_status(key, 'active')
    keys.append(key)
    for key in keys:
        add_assignment(runtime, key)
    for i in range(25):
        register_member(runtime.state, f'{i:06}', [keys[i % 3]])
    source = runtime.paths.root / 'solution'
    source.mkdir()
    (source / 'answer.txt').write_text('solution', encoding='utf-8')
    bundle = runtime.bundles.create_from_directory(source, kind='submission').path.read_bytes()
    threads = tuple(runtime.worker._threads)

    def submit(i):
        key = keys[i % 3]
        _, tokens = connect(runtime.api, claim_assignment(runtime, key, f'{i:06}', 'student-pass-2026'))
        status, _, body = request(runtime.api, f'/v1/assignments/asn_{key}/submissions', method='POST',
                                  token=tokens['access_token'], raw=bundle)
        assert status == 202, body
        submission_id = json.loads(body)['submission']['submission_id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status, _, body = request(runtime.api, f'/v1/submissions/{submission_id}/result', token=tokens['access_token'])
            result = json.loads(body).get('result')
            if status == 200 and result:
                assert result['score'] == 10, body
                return submission_id
            time.sleep(0.05)
        pytest.fail(f'submission did not finish: {submission_id}')

    with ThreadPoolExecutor(max_workers=25) as executor:
        futures = [executor.submit(submit, i) for i in range(25)]
        added = runtime.courses.create_course(code='during-load', name='Added during student load', year=2026, semester='2')
        runtime.courses.set_status(added['course_key'], 'active')
        register_member(runtime.state, '20269999', [added['course_key']])
        ids = [future.result() for future in futures]
    assert len(set(ids)) == 25
    assert tuple(runtime.worker._threads) == threads
    assert len(threads) == 4 and all(thread.is_alive() for thread in threads)
    assert runtime.worker.healthy
    with runtime.state._connection() as db:
        assert db.execute("SELECT count(*) FROM bundle_submission_requests WHERE state='published'").fetchone()[0] == 25


@pytest.mark.parametrize('code', ['_lab', '-lab'])
def test_every_permitted_course_code_gets_a_reachable_student_url(runtime, code):
    key = runtime.courses.create_course(code=code, name='Allowed code', year=2026, semester='2')['course_key']
    runtime.courses.set_status(key, 'active')
    register_member(runtime.state, '0001', [key])
    assert request(runtime.web, '/courses/' + key)[0] == 200
    assert login(runtime.web, key, student='0001')[0] == 200


def test_metadata_edit_does_not_revoke_student_web_login(runtime):
    register_member(runtime.state, '0001', ['come2201'])
    add_assignment(runtime, 'come2201')
    status, headers, body = login(runtime.web, 'come2201', student='0001')
    assert status == 200
    runtime.courses.update_course('come2201', name='Updated course title', description='Corrected description')
    status, _, body = request(runtime.web, '/courses/come2201/claims', method='POST', origin=WEB,
        cookie=cookie(headers), data={'csrf': csrf(body), 'assignment_id': 'asn_come2201'})
    assert status == 200, body
    assert b'AK1-' in body


@pytest.mark.parametrize("options", [{}, {"seed_pilot_courses": False}])
def test_v10_migration_preserves_identifiers_credentials_and_bootstrap(tmp_path, monkeypatch, options):
    with monkeypatch.context() as patch:
        patch.setattr(state_module, '_LATEST_SCHEMA_VERSION', 10)
        state = PlatformStateStore(tmp_path / 'state.sqlite3')
    student = state.upsert_local_student(student_key='001', auth_subject='local:001')
    state.upsert_enrollment(student_id=student.id, course_key='come2201')
    verifier = hash_student_password('123456')
    state.set_student_password_hash(student_id=student.id, course_key='come2201', password_hash=verifier)
    with state._write() as db:
        db.execute("INSERT INTO platform_roster_bootstrap VALUES(1,1,'2026-09-15T00:00:00Z')")
    with state._connection() as db:
        before = {table: [tuple(r) for r in db.execute(f'SELECT * FROM {table}')] for table in
                  ('platform_students', 'platform_enrollments', 'platform_student_passwords', 'platform_roster_bootstrap')}
    assert state.schema_version() == 10
    assert state.migrate(**options) == PlatformStateStore.LATEST_SCHEMA_VERSION
    with state._connection() as db:
        after = {table: [tuple(r) for r in db.execute(f'SELECT * FROM {table}')] for table in before}
        assert list(db.execute('PRAGMA foreign_key_check')) == []
    assert before == after
    assert CourseAdminService(state).get_course('come2201')['year'] is None
    assert initialize_web_roster(state)['status'] == 'already_initialized'


def test_empty_web_bootstrap_once_and_strict_csv_mode(tmp_path):
    state = PlatformStateStore(tmp_path / 'state.sqlite3')
    with pytest.raises(RosterBootstrapError):
        initialize_student_roster(state, tmp_path / 'missing.csv')
    assert state.roster_bootstrap_status() is None
    assert initialize_web_roster(state)['status'] == 'web_initialized'
    students = EnrollmentAdminService(state, SECRET)
    students.add_student('come2201', student_key='001', password='123456')
    students.set_active('come2201', '001', False)
    assert initialize_web_roster(state)['status'] == 'already_initialized'
    assert initialize_student_roster(state, tmp_path / 'missing.csv')['status'] == 'already_initialized'
    assert not students.get_student('come2201', '001')['active']
    assert state.roster_bootstrap_status()['enrollment_count'] == 0
    other = PlatformStateStore(tmp_path / 'other.sqlite3')
    EnrollmentAdminService(other, SECRET).add_student('come2201', student_key='001', password='123456')
    with pytest.raises(RosterBootstrapError):
        initialize_web_roster(other)


def test_v11_failed_migration_rolls_back_all_new_tables(tmp_path, monkeypatch):
    import autograde.instructor_schema as schema
    with monkeypatch.context() as patch:
        patch.setattr(state_module, '_LATEST_SCHEMA_VERSION', 10)
        state = PlatformStateStore(tmp_path / 'state.sqlite3')
    student = state.upsert_local_student(student_key='001', auth_subject='local:001')
    original = schema.initialize_instructor_runtime
    def fail_after_changes(connection):
        original(connection)
        raise RuntimeError('synthetic migration failure')
    with monkeypatch.context() as patch:
        patch.setattr(schema, 'initialize_instructor_runtime', fail_after_changes)
        with pytest.raises(RuntimeError, match='synthetic'):
            state.migrate()
    assert state.schema_version() == 10
    assert state.get_student_by_key('001').id == student.id
    with state._connection() as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='admin_courses'").fetchone() is None
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='platform_roster_bootstrap'").fetchone()
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='platform_roster_bootstrap_v9'").fetchone() is None
    assert state.migrate() == PlatformStateStore.LATEST_SCHEMA_VERSION


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


@pytest.mark.parametrize('auth_mode,rubric_enabled,empty_catalog', [
    ('shared', False, False), ('shared', True, False),
    ('personal', False, False), ('personal', True, False),
    ('personal', False, True),
])
def test_feature_enabled_real_cli_process_launch_and_readiness(tmp_path, rubric_enabled, auth_mode, empty_catalog):
    api_port, web_port = free_port(), free_port()
    while web_port == api_port:
        web_port = free_port()
    config = tmp_path / 'pilot.csv'
    catalog = '' if empty_catalog else 'seed_pilot_courses,true\n'
    config.write_text('key,value\ncourse_key,come2201\ndata_root,data\nlisten,127.0.0.1\n'
        f'port,{api_port}\npublic_base_url,http://127.0.0.1:{api_port}\n'
        f'web_port,{web_port}\nweb_public_base_url,http://127.0.0.1:{web_port}\n'
        'grading_runtime,pilot-local\nbundle_worker_count,4\n'
        'instructor_assignment_web_enabled,true\nroster_bootstrap_mode,web\n'
        f'instructor_rubric_web_enabled,{str(rubric_enabled).lower()}\n'
        f'instructor_auth_mode,{auth_mode}\n{catalog}', encoding='utf-8')
    config.chmod(0o600)
    assert load_pilot_config(config).values['roster_bootstrap_mode'] == 'web'
    if auth_mode == 'personal':
        from autograde.instructor_identity import InstructorIdentityStore
        (tmp_path / 'data').mkdir(mode=0o700)
        identities = InstructorIdentityStore(tmp_path / 'data' / 'instructor-identities.sqlite3')
        identities.initialize()
        identities.create('owner', 'Synthetic owner', 'admin', 'synthetic-owner-password-2026')
    process = subprocess.Popen([sys.executable, '-m', 'autograde.pilot_portal_cli', '--config', str(config)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    web = SimpleNamespace(server_address=('127.0.0.1', web_port))
    api = SimpleNamespace(server_address=('127.0.0.1', api_port))
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process.poll() is None:
            try:
                if request(web, '/readyz')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.05)
        else:
            pytest.fail('CLI process failed to become ready')
        assert request(api, '/readyz')[0] == 200
        assert request(web, '/instructor')[0] == (303 if auth_mode == 'personal' else 401)
        token = (tmp_path / 'data' / 'platform-instructor-token').read_text().strip()
        auth = 'Basic ' + base64.b64encode(('instructor:' + token).encode()).decode()
        auth_cookie = None
        if auth_mode == 'personal':
            from autograde.instructor_sessions import totp
            assert request(web, '/instructor', authorization=auth)[0] == 303
            auth = None
            origin = f'http://127.0.0.1:{web_port}'
            _, headers, body = request(web, '/instructor/login')
            status, headers, body = request(web, '/instructor/login', method='POST', origin=origin,
                cookie=cookie(headers), data={'csrf':csrf(body), 'username':'owner', 'password':'synthetic-owner-password-2026'})
            assert status == 303 and headers['Location'] == '/instructor/account'
            auth_cookie = cookie(headers)
            _, _, body = request(web, '/instructor/account', cookie=auth_cookie)
            status, _, body = request(web, '/instructor/account/mfa', method='POST', origin=origin,
                cookie=auth_cookie, data={'csrf':csrf(body)})
            assert status == 200, body
            seed = re.search(rb'<code>([A-Z2-7]{32})</code>', body)[1].decode()
            status, headers, body = request(web, '/instructor/account/mfa/confirm', method='POST', origin=origin,
                cookie=auth_cookie, data={'csrf':csrf(body), 'factor':totp(seed, int(time.time())//30)})
            assert status == 200, body
            auth_cookie = cookie(headers)
        status, headers, body = request(web, '/instructor', authorization=auth, cookie=auth_cookie)
        assert status == 200, body
        assert '<h2>교수자 포털</h2>'.encode() in body
        assert request(web, '/courses/come2201/instructor/rubrics', authorization=auth, cookie=auth_cookie)[0] == (200 if rubric_enabled else 404)
        assert (tmp_path / 'data' / 'rubric-catalog.sqlite3').exists() is rubric_enabled
        assert request(api, '/courses/come2201/instructor/rubrics', authorization=auth)[0] == 404
        assert request(web, '/courses/come2201/instructor/submissions', authorization=auth, cookie=auth_cookie)[0] == (404 if empty_catalog else 200)
        status, headers, body = request(web, '/instructor/admin', authorization=auth, cookie=auth_cookie)
        assert status == 200 and b'action="/instructor/courses"' in body
        instructor_cookie, instructor_csrf = cookie(headers) if 'Set-Cookie' in headers else auth_cookie, csrf(body)
        origin = f'http://127.0.0.1:{web_port}'
        status, headers, body = request(web, '/instructor/courses', method='POST', authorization=auth,
            origin=origin, cookie=instructor_cookie, data={'csrf': instructor_csrf, 'code': 'live101',
                'name': 'Live process course', 'year': '2026', 'semester': '2', 'section': '01',
                'description': 'Created after server start\r\nNo restart required'})
        assert status == 303, body
        base = headers['Location']
        key = base.split('/')[2]
        assert request(web, '/courses/' + key)[0] == 403
        status, _, page = request(web, base + '/settings', authorization=auth, cookie=instructor_cookie)
        assert status == 200
        review = re.search(rb'name="opening_review" value="([a-f0-9]{64})"', page)[1].decode()
        status, _, body = request(web, base + '/status', method='POST', authorization=auth, origin=origin,
            cookie=instructor_cookie, data={'csrf': instructor_csrf, 'confirm': 'yes', 'status': 'active',
                                            'opening_review': review})
        assert status == 303, body
        status, _, body = request(web, base + '/students', method='POST', authorization=auth, origin=origin,
            cookie=instructor_cookie, data={'csrf': instructor_csrf, 'student_key': '0001'})
        assert status == 200, body
        change_id = re.search(rb'name="change_id" value="([^"]+)"', body)[1].decode()
        status, _, body = request(web, base + '/registrations/roster/confirm', method='POST', authorization=auth,
            origin=origin, cookie=instructor_cookie, data={'csrf': instructor_csrf, 'change_id': change_id, 'confirm': 'yes'})
        assert status == 200 and '추가 1명'.encode() in body
        status, _, body = request(web, base + '/students', authorization=auth, cookie=instructor_cookie)
        assert status == 200 and b'0001' in body and '회원 가입 필요'.encode() in body
        # Join the new class through the student account and teacher verification flows.
        status, headers, body = request(web, '/student/register')
        assert status == 200
        status, headers, body = request(web, '/student/register', method='POST', origin=origin, cookie=cookie(headers),
            data={'csrf': csrf(body), 'student_key': '0001', 'password': 'student-pass-2026'})
        assert status == 303, body
        member_cookie = cookie(headers)
        status, _, body = request(web, '/student/account', cookie=member_cookie)
        assert status == 200, body
        status, _, body = request(web, '/student/enroll', method='POST', origin=origin, cookie=member_cookie,
            data={'csrf': csrf(body), 'course_key': key})
        assert status == 200, body
        member_csrf = csrf(body)
        status, _, body = request(web, base + '/registrations/code', method='POST', authorization=auth, origin=origin,
            cookie=instructor_cookie, data={'csrf': instructor_csrf, 'student_key': '0001', 'purpose': 'activate',
                                           'reason': 'Synthetic identity verification', 'confirm': 'yes'})
        assert status == 200, body
        token = re.search(rb'<input readonly value="([^"]+)"', body)[1].decode()
        status, _, body = request(web, '/student/activate', method='POST', origin=origin, cookie=member_cookie,
            data={'csrf': member_csrf, 'token': token})
        assert status == 200 and '본인 확인이 완료되었습니다'.encode() in body
        status, _, body = request(web, '/courses/' + key, cookie=member_cookie)
        assert status == 200 and '학생 인증은 완료되었습니다'.encode() in body
        assert request(api, '/instructor', authorization=auth)[0] == 404
        assert not (tmp_path / 'student_roster.csv').exists()
        # Optional instructor stores degrade only web readiness, not student API.
        # Move only synthetic test databases and restore them before shutdown.
        optional_stores = []
        if auth_mode == 'personal':
            optional_stores.append('instructor-identities.sqlite3')
        if rubric_enabled:
            optional_stores.append('rubric-catalog.sqlite3')
        for filename in optional_stores:
            original = tmp_path / 'data' / filename
            held = original.with_suffix('.held')
            original.rename(held)
            try:
                assert request(web, '/readyz')[0] == 503
                assert request(web, '/healthz')[0] == 200
                assert request(api, '/readyz')[0] == 200
                if filename == 'instructor-identities.sqlite3':
                    assert request(web, '/instructor', authorization=auth, cookie=auth_cookie)[0] == 503
                assert not original.exists()
            finally:
                held.rename(original)
            assert request(web, '/readyz')[0] == 200
    finally:
        process.terminate()
        try:
            output, error = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            output, error = process.communicate(timeout=5)
            pytest.fail('server process did not shut down')
    assert process.returncode == 0, (output, error)
    assert '"workers": 4' in output
    if empty_catalog:
        assert json.loads(output)['courses'] == []
        # Opening an initialized database with the original defaults must
        # preserve the newly registered class and never inject pilot courses.
        state = PlatformStateStore(tmp_path / 'data' / 'state.sqlite3')
        assert [course['course_key'] for course in CourseAdminService(state).list_courses()] == [key]
        assert state.migrate(seed_pilot_courses=False) == PlatformStateStore.LATEST_SCHEMA_VERSION
        assert CourseAdminService(state).is_active(key)
        assert state.get_student_by_key('0001').student_key == '0001'


def test_web_bootstrap_requires_explicit_admin_feature(tmp_path):
    config = tmp_path / 'pilot.csv'
    config.write_text('key,value\ncourse_key,come2201\ndata_root,data\nlisten,127.0.0.1\n'
                      'port,18080\npublic_base_url,http://127.0.0.1:18080\nroster_bootstrap_mode,web\n')
    with pytest.raises(PilotConfigError):
        load_pilot_config(config)
