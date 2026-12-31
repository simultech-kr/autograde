"""Local-only presenter control for a disposable two-section class.

Only the controller context owns a binding. The instructor and learner use
ordinary portal sessions. No additional route is installed on either server.
"""
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
import re
import secrets
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlencode, urlsplit

from faculty_live import TrialError, require

ROOT = Path(__file__).resolve().parents[1]
STUDENT = '990004'
LIMIT = 30 * 60
LAB = (ROOT.parent / 'output/Autograde-Python-Class-Mac-Ready/.live/'
       'Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip')
RELEASE = ROOT.parent / 'output/Autograde-Python-Institution-R10.49.40/server/standard.tar.gz'
RELEASE_HASH = '8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8'
TITLE = '캠퍼스 자전거 대여료 계산하기'


def _lab_template(lab):
    """Prefer the reviewed distribution. Never extract arbitrary archive paths."""
    from autograde.python_lab_browser import PACKAGE, LabUnavailable, read_template

    try:
        if lab is not None or not RELEASE.exists():
            return read_template(Path(lab) if lab is not None else LAB, packaged=True)
        if RELEASE.is_symlink() or not RELEASE.is_file():
            raise LabUnavailable()
        with RELEASE.open('rb') as handle:
            data = handle.read(16 * 1024 * 1024)
        if sha256(data).hexdigest() != RELEASE_HASH:
            raise LabUnavailable()
        with tarfile.open(fileobj=BytesIO(data), mode='r:gz') as package, TemporaryDirectory() as tmp:
            item = package.getmember('Autograde-Institution-Python/source/release/' + PACKAGE)
            if not item.isfile() or not 0 < item.size <= 8 * 1024 * 1024:
                raise LabUnavailable()
            path = Path(tmp) / PACKAGE
            with package.extractfile(item) as stream, path.open('xb') as output:
                output.write(stream.read())
            return read_template(path, packaged=True)
    except (LabUnavailable, OSError, KeyError, tarfile.TarError):
        raise TrialError('시연용 Python 실습 ZIP을 확인하세요. --lab으로 검토한 파일을 지정할 수 있습니다.') from None


def add_learner(admin, target, lab=None):
    """Enroll a *new* synthetic member. Source students must stay in section 01."""
    from autograde.course_admin import EnrollmentAdminService
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.python_lab_browser import PAGE
    from demo_python_class import seed_members

    template = _lab_template(lab)
    page = admin.paths.root / 'python-lab' / PAGE
    page.parent.mkdir(mode=0o700, exist_ok=True)
    with page.open('xb') as output:
        output.write(template)
    password = secrets.token_urlsafe(32)
    seed_members(admin.state, target, {STUDENT: password})
    roster = EnrollmentAdminService(admin.state, create_or_load_auth_secret(admin.paths.platform_auth_secret))
    roster.update_name(target, STUDENT, name='실습생 가', expected_name='', reason='합성 수업')
    return password


def student_cookie(web, password):
    from demo_python_class import Browser

    client = Browser(web)
    csrf = client.request('/student/api/bootstrap')['result']['csrf']
    info = client.request('/student/api/login', form={
        'csrf': csrf, 'student_key': STUDENT, 'password': password})['result']
    name, _, value = client.cookie.partition('=')
    require(info['student'] == {'student_key': STUDENT, 'verified': True} and name and value,
            '모의 학생의 수강 등록과 로그인을 확인하세요.')
    return dict(url=web.public_base_url, name=name, value=value, httpOnly=True, secure=True, sameSite='Strict')


def room_status(admin, target):
    """Only the selected synthetic class is eligible for the presenter view.

    Never transfer source code, feedback, account data or assignment IDs to the
    controls. The second return value is a server-side navigation hint.
    """
    from autograde.python_lab_sharing import shared_release_ids
    from autograde.python_web_policy import status

    items = admin.list_drafts(target)
    if not items:
        return {'phase': 'copy'}, None
    if len(items) != 1 or items[0]['title'] != TITLE:
        return {'phase': 'choose'}, None
    draft = items[0]
    assignment = draft['published_assignment_id']
    if not assignment:
        check = draft['latest_check']
        policy = draft['result_policy']
        if policy != 'immediate':
            return {'phase': 'policy'}, None
        if not check or check['revision'] != draft['revision']:
            return {'phase': 'validate'}, None
        if check['status'] in ('queued', 'running'):
            return {'phase': 'checking'}, None
        if check['status'] != 'succeeded':
            return {'phase': 'failed'}, None
        return {'phase': 'publish'}, None
    if draft['visibility'] != 'open':
        return {'phase': 'closed'}, None
    if draft['result_policy'] != 'immediate':
        return {'phase': 'delayed'}, None
    _, granted, eligible = status(admin, target, assignment)
    selected = [{'assignment_id': assignment, 'environment_package': 'python-3.12'}]
    if not granted or not eligible or assignment not in shared_release_ids(admin, target, selected):
        return {'phase': 'web'}, None
    rows = admin.state.list_bundle_dashboard_rows(course_key=target, assignment_id=assignment)
    if len(rows) != 1 or rows[0].student_key != STUDENT or rows[0].assignment_id != assignment:
        return {'phase': 'roster'}, None
    row = rows[0]
    if not row.submission_count:
        return {'phase': 'solve', 'count': 0}, assignment
    data = {'count': row.submission_count}
    if row.latest_state in ('rejected', 'infra_failed', 'assessment_failed'):
        return dict(data, phase='grading_issue', reason=row.latest_state), assignment
    if row.latest_published_at is None or row.latest_score is None:
        return dict(data, phase='waiting'), assignment
    previous = admin.state.get_bundle_previous_best(row.latest_submission_id)
    data.update(score=row.latest_score, previous=previous['score'] if previous else None)
    return dict(data, phase='results' if row.latest_score == 100 else 'retry'), assignment


def controller_response():
    """No sessions, instructor routes or grading data are embedded in this HTML."""
    from importlib.resources import files

    nonce = secrets.token_urlsafe(25)
    partial = files('autograde').joinpath('workshops/python_bicycle/instructor/partial.py').read_text(encoding='utf-8')
    require(partial.count('extra_minutes // 10') == 1, '시연용 학생 예시를 확인하세요.')
    html = Path(__file__).with_name('section_rehearsal.html').read_text(encoding='utf-8')
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
           "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    return dict(content_type='text/html; charset=utf-8', headers={
        'Content-Security-Policy': csp, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'},
        body=html.replace('DESK_NONCE', nonce).replace('PARTIAL_SOURCE', escape(partial)))


def _context(browser, check):
    context = browser.new_context(locale='ko-KR', timezone_id='Asia/Seoul', no_viewport=not check,
                                  service_workers='block', accept_downloads=False)
    context.set_default_timeout(15000)
    context.route_web_socket('**/*', lambda ws: ws.close())
    return context


class SessionDesk:
    """Keep operator capabilities isolated from portal pages and student Python."""
    def __init__(self, browser, web, admin, target, teacher_login, learner_login, *, check):
        self.origin = web.public_base_url
        require(re.fullmatch(r'https://127\.0\.0\.1:[1-9][0-9]{0,4}', self.origin), '로컬 주소를 확인하세요.')
        self.admin, self.target, self.browser, self.check = admin, target, browser, check
        self.logins = {'teacher': teacher_login, 'learner': learner_login}
        self.roles = {}
        self.errors = []
        self.finished = False
        self.expires = time.monotonic() + LIMIT
        self.wall_expires = time.time() + LIMIT
        self.url = self.origin + '/__local_section_desk'
        controller = _context(browser, check)
        controller.route('**/*', lambda r: r.fulfill(**controller_response())
                         if r.request.url == self.url and r.request.method == 'GET' else r.abort())
        self.control = controller.new_page()
        self.control.on('close', self.finish)
        controller.on('weberror', lambda _: self.errors.append('control'))
        self.control.expose_binding('sections', self.action)
        self.control.goto(self.url)
        self.control.locator('[data-phase=copy]').wait_for()

    def remaining(self):
        return max(0, int(min(self.expires - time.monotonic(), self.wall_expires - time.time()) + 0.999))

    def finish(self, *_):
        self.finished = True

    def active(self):
        return not self.finished and self.remaining() > 0 and self.browser.is_connected() and not self.control.is_closed()

    def action(self, source, command):
        if (not self.active() or source.get('page') is not self.control
                or source.get('frame') is not self.control.main_frame or self.control.url != self.url
                or not isinstance(command, str)):
            return {'ok': False}
        if command == 'end':
            self.finish()
            return {'ok': True}
        if command not in ('status', 'teacher', 'learner', 'results'):
            return {'ok': False}
        try:
            info, assignment = room_status(self.admin, self.target)
            if command == 'status':
                return {'ok': True, **info, 'seconds': self.remaining()}
            if command in ('results', 'learner') and assignment is None:
                return {'ok': False}
            self.open_role(command, assignment)
            return {'ok': True}
        except Exception:
            if self.check:
                raise
            return {'ok': False}

    def _role_context(self, role):
        context = _context(self.browser, self.check)
        try:
            context.route('**/*', lambda r: r.continue_() if r.request.url.startswith(self.origin + '/') else r.abort())
            context.on('weberror', lambda _: self.errors.append(role))
            context.on('response', lambda r: self.errors.append((role, r.status)) if r.status >= 500 else None)
            context.on('page', lambda page: page.on('filechooser', lambda picker: picker.set_files([])))
            context.add_cookies([self.logins[role]()])
            return context
        except Exception:
            context.close()
            raise

    def open_role(self, command, assignment):
        role = 'learner' if command == 'learner' else 'teacher'
        base = f'/courses/{self.target}/instructor'
        if command == 'learner':
            path = '/app/student?' + urlencode(dict(course_key=self.target, assignment=assignment))
        elif command == 'results':
            path = base + '/assignments/' + assignment
        else:
            path = base + '/assignments'
        ctx = self.roles.get(role)
        if ctx and ctx.pages:
            existing = ctx.pages[-1]
            if existing.url.startswith(self.origin + '/'):
                on_login = (urlsplit(existing.url).path == '/instructor/login' if role == 'teacher'
                            else existing.locator('form input[name=student_key]').is_visible())
                if on_login:
                    # Only restore this local role, and only on the sign-in screen.
                    ctx.add_cookies([self.logins[role]()])
                    response = existing.goto(self.origin + path)
                    require(response and response.ok and existing.url == self.origin + path,
                            '시연 포털에 다시 로그인할 수 없습니다.')
                    existing.bring_to_front()
                    return
                if command != 'results':
                    existing.bring_to_front()
                    return
            # Get current results in a new tab. Do not reload an unsaved edit.
        else:
            if ctx:
                ctx.close()
            ctx = self._role_context(role)
            self.roles[role] = ctx
        page = ctx.new_page()
        try:
            response = page.goto(self.origin + path)
            require(response and response.ok and page.url == self.origin + path,
                    '시연 포털을 열 수 없습니다.')
            page.bring_to_front()
        except Exception:
            page.close()
            raise

    def show(self, *, commands=None, report=None):
        from playwright.sync_api import Error
        if commands is not None:
            from live_supervisor import _command
            if not self.active() or _command(commands) == 'finish':
                return
            report('READY')
        else:
            print('수업 진행 창에서 교수자와 학생 화면을 여세요. 창을 닫거나 30분이 지나면 임시 수업이 삭제됩니다.', flush=True)
        try:
            while self.active():
                if commands is not None:
                    event = _command(commands)
                    if event == 'finish':
                        self.finish()
                        return
                    if event == 'show-guide' and self.control.url == self.url:
                        self.control.bring_to_front()
                        if self.check:
                            report('GUIDE')
                self.control.wait_for_timeout(250)
        except Error:
            if self.active():
                raise
