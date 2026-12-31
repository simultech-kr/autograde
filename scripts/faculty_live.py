"""Loopback-only live faculty trial. Run only from the prepared, disposable Mac classroom."""
from __future__ import annotations

from argparse import ArgumentParser
import base64
from contextlib import ExitStack, contextmanager
from datetime import date
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE / "Autograde-Institution-Python/source"
IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
PEOPLE = {"teacher": "교수자", "a": "학생 A", "b": "학생 B"}
SEATS = {"a": "990001", "b": "990002"}
LIMIT = 45 * 60


class TrialError(Exception):
    pass


def require(condition, hint):
    if not condition:
        raise TrialError(hint)


@contextmanager
def single_session(path):
    """A second double-click must never replace an active class. No persistent lock file."""
    import fcntl
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise TrialError("이미 수업을 실행하고 있습니다. Chrome의 창 메뉴에서 ‘수업 전환 · Autograde’를 선택하세요.") from None
        yield


def preflight():
    require(os.geteuid() != 0 and sys.version_info[:2] == (3, 12) and __debug__,
            "Python 3.12의 일반 사용자 환경에서 다시 실행하세요.")
    require((ROOT / "web/.next/BUILD_ID").is_file(), "준비한 웹 파일을 찾지 못했습니다. 새 폴더에 다시 설치하세요.")
    for cmd in ("nginx", "git", "node", "docker"):
        require(shutil.which(cmd), f"{cmd} 설치 경로를 확인하세요.")
    require(not os.environ.get("DOCKER_HOST"), "Docker Desktop의 기본 로컬 환경으로 실행하세요.")

    def docker(*args):
        try:
            return subprocess.check_output(["docker", *args], text=True, timeout=12, stdin=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.SubprocessError):
            raise TrialError("Docker Desktop 실행과 로컬 Python 채점기 등록 상태를 확인하세요.") from None
    context = docker("context", "show")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", context), "로컬 Docker 환경을 확인하세요.")
    require(docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}").startswith("unix:///"),
            "이 Mac에서 실행하는 Docker Desktop을 선택하세요.")
    os.environ["DOCKER_CONTEXT"] = context
    require(docker("image", "inspect", IMAGE, "--format", "{{.Os}}/{{.Architecture}}") == "linux/arm64",
            "Apple Silicon Mac용 Python 채점기를 준비하세요.")


def dependencies(source):
    sys.path[:0] = [str(source / part) for part in ("src", "scripts", "tests/isolated")]
    import autograde
    import demo_python_class as demo
    import classroom_https as tls
    require(Path(autograde.__file__).resolve().is_relative_to(source) and tls.ROOT == source,
            "설치한 수업 서버의 경로가 다릅니다.")
    return demo, tls


def login(demo, web, role, password):
    user = demo.Browser(web)
    if role == "teacher":
        form = user.request("/instructor/login")
        dest = user.request("/instructor/login", expected=(303,), form={
            "csrf": demo.field(form, "csrf"), "username": "faculty", "password": password, "factor": ""})
        require(dest == "/instructor", "교수자 로그인을 확인하세요.")
    else:
        csrf = user.request("/student/api/bootstrap")["result"]["csrf"]
        info = user.request("/student/api/login", form={
            "student_key": SEATS[role], "password": password, "csrf": csrf})["result"]
        require(info["student"] == dict(student_key=SEATS[role], verified=True), "학생 로그인을 확인하세요.")
    name, value = user.cookie.split("=", 1)
    require(name and value, "임시 계정으로 로그인할 수 없습니다.")
    return dict(url=web.public_base_url, name=name, value=value, httpOnly=True, secure=True)


@contextmanager
def class_server(temp, *, source=ROOT, proxy_factory=None):
    demo, tls = dependencies(source)
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.python_lab_browser import PAGE, PACKAGE, read_template

    paths = demo.AppPaths(temp / "data").ensure()
    state = demo.PlatformStateStore(paths.database)
    courses = demo.CourseAdminService(state)
    today = date.today()
    course = courses.create_course(code="py101", name="Python 프로그래밍 입문 · 시연", year=today.year,
                                   semester="1" if today.month <= 6 else "2")["course_key"]
    courses.set_status(course, "active")
    passwords = {role: secrets.token_urlsafe(24) for role in PEOPLE}
    pins = {student: passwords[role] for role, student in SEATS.items()}
    demo.seed_members(state, course, pins)
    students = demo.EnrollmentAdminService(state, demo.create_or_load_auth_secret(paths.platform_auth_secret))
    for role, student in SEATS.items():
        students.update_name(course, student, name=PEOPLE[role], expected_name="", reason="모의 수업")
    identities = InstructorIdentityStore(temp / "users.sqlite3", browser_auth=True)
    identities.initialize()
    identities.create("owner", "시연 관리자", "admin", secrets.token_urlsafe(24))
    identities.create("faculty", "시연 교수자", "instructor", passwords["teacher"])
    identities.set_grant("faculty", course, allowed=True)
    identities.check_ready()
    proxy = (proxy_factory(tls) if proxy_factory else
             tls.ClassroomHTTPS(IMAGE, "native", source / "web", worker_count=4))
    lab = paths.root / "python-lab" / PAGE
    lab.parent.mkdir(mode=0o700, exist_ok=True)
    lab.write_bytes(read_template(source / "release" / PACKAGE, packaged=True))
    with demo._serve_demo(paths, IMAGE, "docker", restored=(course, pins), proxy=proxy, identities=identities) as session:
        web, api, _, _, _, admin, _ = session
        for listener in (web, api):
            require(re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", listener.public_base_url),
                    "로컬 주소로만 실행할 수 있습니다.")
        require(all(tls.check_portal(web, api).values()), "포털 또는 채점 API를 확인하세요.")
        yield web.public_base_url, proxy, course, admin, lambda role: login(demo, web, role, passwords[role])


def certificate_flag(proxy):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    leaf = x509.load_pem_x509_certificate(proxy.ca_path.with_name("leaf.pem").read_bytes())
    spki = leaf.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return "--ignore-certificate-errors-spki-list=" + base64.b64encode(sha256(spki).digest()).decode()


def desk_response(remaining):
    nonce = secrets.token_urlsafe(24)
    policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
              "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    return dict(content_type="text/html; charset=utf-8",
                headers={"Content-Security-Policy": policy, "Cache-Control": "no-store"},
                body=(HERE / "live-desk.html").read_text(encoding="utf-8").replace("DESK_NONCE", nonce)
                .replace("REMAINING_SECONDS", str(max(0, min(int(remaining), LIMIT)))))


def progress(state, course, assignment_id=None):
    """Only the instructor's private controller may request this synthetic class snapshot."""
    filters = {} if assignment_id is None else {"assignment_id": assignment_id}
    rows = state.list_bundle_dashboard_rows(course_key=course, **filters)
    require(assignment_id is None or all(row.assignment_id == assignment_id for row in rows),
            "선택한 과제의 결과를 확인할 수 없습니다.")
    if not rows:
        return {"teacher": "공개 과제 없음", **{role: "공개 대기" for role in SEATS}}
    if len({row.assignment_id for row in rows}) != 1:
        return {"teacher": "여러 과제 · 현황에서 확인", **{role: "과제별 점수 확인" for role in SEATS}}
    members = {row.student_key: row for row in rows}
    require(len(members) == len(rows) and set(members) == set(SEATS.values()), "모의 수강 인원이 변경되었습니다.")
    count = sum(bool(row.submission_count) for row in rows)
    status = {"teacher": f"제출 {count}명 · 미제출 {len(rows) - count}명"}
    for role, student in SEATS.items():
        row = members[student]
        if not row.submission_count:
            status[role] = "미제출"
        elif row.latest_published_at is None or row.latest_score is None:
            status[role] = f"{row.submission_count}차 접수 · 결과 확인 필요"
        else:
            prior = state.get_bundle_previous_best(row.latest_submission_id)
            status[role] = f"{row.submission_count}차 {row.latest_score:g}점"
            if prior is not None:
                status[role] += f" · 이전 최고 {prior['score']:g}점"
    return status


def new_context(browser):
    context = browser.new_context(locale="ko-KR", service_workers="block", accept_downloads=True, no_viewport=True)
    context.set_default_timeout(12_000)
    context.route_web_socket("**/*", lambda socket: socket.close())
    return context


class Trial:
    def __init__(self, browser, session, temp, *, check=False):
        self.browser = browser
        self.origin, _, self.course, self.admin, self.authenticate = session
        self.check = check
        self.materials = temp / "수업 자료"
        if (HERE / "Samples").is_dir():
            shutil.copytree(HERE / "Samples", self.materials)
            (self.materials / "student").rename(self.materials / "학생용")
        else:
            shutil.copytree(HERE / "수업 자료", self.materials)
        self.deadline = time.monotonic() + LIMIT
        self.wall_limit = time.time() + LIMIT
        self.stopping = False
        self.views = {}
        self.contexts = {}
        self.errors = []
        self.address = self.origin + "/__faculty_live"
        controller = new_context(browser)
        controller.route("**/*", lambda r: r.fulfill(**desk_response(min(
            self.deadline - time.monotonic(), self.wall_limit - time.time()) + 1))
            if r.request.url == self.address else r.abort())
        self.control = controller.new_page()
        self.control.on("close", self.stop)
        self.control.on("pageerror", lambda _: self.errors.append("전환 화면"))
        self.control.expose_binding("facultyAction", self.action)
        self.control.goto(self.address)

    def stop(self, *_):
        self.stopping = True

    def active(self):
        return (not self.stopping and time.monotonic() < self.deadline and time.time() < self.wall_limit
                and self.browser.is_connected() and not self.control.is_closed())

    def lesson_action(self, command):
        if command == "progress":
            return {"ok": True, "status": progress(self.admin.state, self.course)}
        return None

    def action(self, source, command):
        if (not self.active() or source.get("page") is not self.control or
                source.get("frame") is not self.control.main_frame or self.control.url != self.address
                or not isinstance(command, str)):
            return {"ok": False}
        try:
            result = self.lesson_action(command)
            if result is not None:
                return result
            if command in PEOPLE:
                self.focus(command)
            elif command == "kit":
                if not self.check:
                    subprocess.run(["/usr/bin/open", str(self.materials)], check=True, timeout=6)
            elif command == "end":
                self.stop()
            else:
                return {"ok": False}
        except Exception:
            if command != "progress":
                print("창을 열지 못했습니다. 다시 선택하거나 시연을 종료하고 재시작하세요.", flush=True)
            if self.check:
                raise
            return {"ok": False}
        return {"ok": True}

    def download(self, role, item):
        try:
            name = item.suggested_filename
            require(name == Path(name).name and not name.startswith(".") and not re.search(r"[\\:\x00-\x1f]", name)
                    and Path(name).suffix.lower() in {
                ".csv", ".zip", ".html", ".py", ".txt", ".json", ".md", ".pdf", ".xlsx", ".agdraft"
            }, "저장할 수 없는 파일 형식입니다.")
            target = self.materials / "받은 파일" / PEOPLE[role] / (time.strftime("%H-%M-%S") + "-" + secrets.token_hex(2))
            target.mkdir(mode=0o700, parents=True)
            item.save_as(target / name)
            print(f"{PEOPLE[role]} 다운로드 완료 · 수업 자료 → 받은 파일", flush=True)
            return target / name
        except Exception:
            self.errors.append("파일 받기")
            print("임시 파일을 저장하지 못했습니다. 디스크 용량과 파일 형식을 확인하세요.", flush=True)

    def focus(self, role):
        current = self.views.get(role)
        if current and not current.is_closed():
            current.bring_to_front()
            return
        if role in self.contexts:
            for page in reversed(self.contexts[role].pages):
                if not page.is_closed() and page.url.startswith(self.origin + "/"):
                    self.views[role] = page
                    page.bring_to_front()
                    return
        path = (f"/courses/{self.course}/instructor/assignments" if role == "teacher"
                else f"/app/student?course_key={self.course}")
        self.open_role_page(role, path)

    def open_role_page(self, role, path):
        ctx = self.contexts.get(role)
        if not ctx or not ctx.pages:
            if ctx:
                ctx.close()
            ctx = self.new_role_context(role)
            self.contexts[role] = ctx
        page = ctx.new_page()
        try:
            response = page.goto(self.origin + path)
            require(response and response.ok, "수업 화면을 열지 못했습니다.")
        except Exception:
            page.close()
            raise
        self.views[role] = page
        page.bring_to_front()
        return page

    def new_role_context(self, role):
        """Build an isolated context without replacing a role's existing tabs."""
        cookie = self.authenticate(role)
        ctx = new_context(self.browser)
        try:
            self.configure_role_context(ctx, role)
            ctx.add_cookies([cookie])
        except Exception:
            ctx.close()
            raise
        return ctx

    def configure_role_context(self, ctx, role):
        ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(self.origin + "/")
                  else route.abort())
        ctx.on("weberror", lambda _: self.errors.append(role))
        ctx.on("page", lambda p: p.on("download", lambda item: self.download(role, item)))
        # Label native Chrome windows without adding navigation or privileges to lesson pages.
        ctx.add_init_script("""(() => {
          if (window !== window.top || location.origin !== '%s') return;
          const label = '[%s] ';
          const tag = () => {
            if (document.title && !document.title.startsWith(label)) document.title = label + document.title;
          };
          addEventListener('DOMContentLoaded', () => {
            tag();
            if (document.head) new MutationObserver(tag).observe(document.head,
                {childList:true,characterData:true,subtree:true});
          }, {once:true});
        })()""" % (self.origin, PEOPLE[role]))

    def smoke(self):
        from playwright.sync_api import expect
        expect(self.control.locator("#teacher")).to_be_visible()
        for role in PEOPLE:
            self.control.locator("#" + role).click()
            expect(self.control.locator("#status")).to_contain_text(PEOPLE[role], timeout=22_000)
            page = self.views[role]
            if role == "teacher":
                expect(page).to_have_url(self.origin + f"/courses/{self.course}/instructor/assignments")
                expect(page.locator("body")).to_contain_text("과제")
            else:
                expect(page.locator("body")).to_contain_text(SEATS[role], timeout=18_000)
                if SEATS["a" if role == "b" else "b"] in page.locator("body").inner_text():
                    raise TrialError("학생별 화면 구분을 확인하세요.")
            require(page.evaluate("typeof window.facultyAction") == "undefined", "수업 전환 창을 확인하세요.")
        require(not self.errors, "창에서 오류가 발생했습니다.")
        self.control.locator("#end").click()
        self.control.locator("#cancel-end").click()
        require(self.active(), "종료 취소를 확인하세요.")

    def display(self):
        from playwright.sync_api import Error
        try:
            while self.active():
                self.control.wait_for_timeout(300)
        except Error:
            if self.active():
                raise


@contextmanager
def start(check=False):
    from playwright.sync_api import sync_playwright

    preflight()
    with single_session(HERE / "faculty_live.py"), TemporaryDirectory(prefix="faculty-") as folder, ExitStack() as stack:
        temp = Path(folder).resolve()
        print("임시 수업과 포털, Python 채점기를 준비합니다.", flush=True)
        session = stack.enter_context(class_server(temp))
        pw = stack.enter_context(sync_playwright())
        browser = stack.enter_context(pw.chromium.launch(
            channel="chrome", headless=check, chromium_sandbox=True,
            args=[certificate_flag(session[1]), "--no-proxy-server"],
            handle_sigint=False, handle_sigterm=False, handle_sighup=False))
        yield Trial(browser, session, temp, check=check)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="실제 창을 띄우지 않고 세 역할과 종료 확인")
    args = parser.parse_args()
    os.umask(0o077)
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        with start(args.check) as trial:
            if args.check:
                trial.smoke()
                print("수업 준비 점검 통과 · 교수자와 모의 학생 두 명의 화면을 각각 열었습니다.", flush=True)
            else:
                print("Chrome의 수업 전환 창을 사용하세요. 이 터미널을 닫으면 실습도 종료됩니다.", flush=True)
                trial.display()
    except KeyboardInterrupt:
        if args.check:
            raise SystemExit("수업 점검을 중지했습니다.") from None
        print("수업을 중지했습니다.")
    except TrialError as issue:
        raise SystemExit(f"수업 시작 중단 · {issue}") from None
    except Exception as issue:
        raise SystemExit(f"실행 오류({type(issue).__name__}) · Chrome, Docker Desktop과 웹 설치를 확인하세요. "
                         "수업 창이 남아 있으면 다시 시작하기 전에 모두 닫아 주세요.") from None
    print("시연 종료 · 임시 수업을 정리했습니다.")


if __name__ == "__main__":
    main()
