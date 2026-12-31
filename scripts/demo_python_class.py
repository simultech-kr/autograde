"""Run a private Python class with synthetic accounts, real HTTP and isolated grading."""
from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack, contextmanager, suppress
from datetime import date
from html import unescape
import http.client
from importlib.resources import files
import io
import json
from pathlib import Path
import re
import secrets
import signal
import tarfile
import tempfile
import threading
import time
from urllib.parse import urlencode, urlsplit
import webbrowser
import zipfile

from autograde import assignment_documents
from autograde.assignment_admin import AssignmentAdminService
from autograde.content_store import ContentService
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde import pilot_portal_cli
from autograde.instructor_web import InstructorWeb
from autograde.pilot_portal_cli import _create_course_runtime
from autograde.platform_auth import create_or_load_auth_secret, create_or_load_instructor_token
from autograde.platform_bundle import BUNDLE_MANIFEST_NAME, BundleError, BundleStore
from autograde.platform_http import DEFAULT_MAX_CONCURRENT_REQUESTS, create_server
from autograde.platform_portal import CourseAPI, CoursePortal
from autograde.platform_readiness import PortalReadiness
from autograde.platform_runner_image import RunnerImageAvailabilityError, normalize_runner_image
from autograde.platform_state import PlatformNotFound, PlatformStateStore
from autograde.python_workshop import build_workshop
from autograde.settings import AppPaths
from autograde.student_materials import StudentMaterialService
from autograde.student_registration import StudentRegistration


LAB_PRESETS = {"signal": "python-02-signal", "studio": "python-01-studio",
               "route": "python-03-route", "votes": "python-04-votes"}


def require(condition, step):
    if not condition:
        raise RuntimeError(step)


def publish_reference(content, course):
    """A separate Git-backed reading, never included with the official starter."""
    actor = "demo instructor"
    collection = content.create(course, title="몫과 나머지 연습",
                                instructions="먼저 10과 11의 몫과 나머지를 예측하고 결과를 비교하세요.", actor=actor)
    sample = ('# 숫자를 바꾸어 몫과 나머지가 어떻게 달라지는지 확인하세요.\n'
              'for number in (0, 1, 9, 10, 11, 20):\n'
              '    print(number, number // 10, number % 10)\n')
    item = content.upload(course, collection["collection_id"], revision=collection["revision"],
                          path="division.py", data=sample.encode("utf-8"), actor=actor)
    content.publish(course, item["collection_id"], revision=item["revision"],
                    idempotency_key="demo-python-reference", actor=actor)


def seed_members(state, course, passwords):
    """Exercise the same roster, membership and single-use proof as a real class."""
    members = StudentRegistration(state)
    members.upload_eligibility(course, ("student_key\n" + "\n".join(passwords)).encode())
    for student, password in passwords.items():
        account = members.register(student, password)
        members.request_course(account, course)
        issued = members.issue_token(course, student, "activate", actor="demo instructor",
                                     reason="합성 학생 본인 확인")
        activated = members.activate_token(account, issued["token"])
        require(activated["student_id"] is not None, "모의 학생 수강 연결")


@contextmanager
def classroom(image, runtime="docker", *, proxy=None, identities=None, server_factory=create_server):
    """No configuration file, persistent data, public bind or static credentials."""
    with tempfile.TemporaryDirectory(prefix="autograde-python-demo-") as directory:
        paths = AppPaths(Path(directory).resolve() / "data").ensure()
        with _serve_demo(paths, image, runtime, proxy=proxy, identities=identities,
                         server_factory=server_factory) as demo:
            yield demo


@contextmanager
def _serve_demo(paths, image, runtime, *, restored=None, proxy=None, identities=None, server_factory=create_server):
    with ExitStack() as stack:
        state = PlatformStateStore(paths.database)
        courses = CourseAdminService(state)
        secret = create_or_load_auth_secret(paths.platform_auth_secret)
        teacher = create_or_load_instructor_token(paths.platform_instructor_token)
        students = EnrollmentAdminService(state, secret)
        if restored:
            key, pins = restored
            require(courses.get_course(key)["status"] == "active", "저장된 수업 복원")
        else:
            today = date.today()
            key = courses.create_course(code="py101", name="Python 프로그래밍 입문 · 시연",
                                        year=today.year, semester="1" if today.month <= 6 else "2")["course_key"]
            courses.set_status(key, "active")
            pins = {f"99000{number}": secrets.token_hex(12) for number in range(1, 4)}
            seed_members(state, key, pins)
            for student, name in zip(pins, ("연습생 가", "연습생 나", "연습생 다"), strict=True):
                students.update_name(key, student, name=name, expected_name="", reason="합성 학생")

        # Bind both ephemeral ports before constructing the facades to avoid a free-port race.
        web, api = [stack.enter_context(server_factory(
            ("127.0.0.1", 0), None, max_pending_requests=DEFAULT_MAX_CONCURRENT_REQUESTS,
        )) for _ in range(2)]
        if proxy is not None:
            # An opt-in acceptance fixture owns two loopback-only TLS listeners.
            # No URL, CA or credentials can be set from the demo command line.
            origins, context = stack.enter_context(proxy(web, api))
            for server, public in zip((web, api), origins, strict=True):
                require(re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", public), "로컬 HTTPS 주소")
                server.public_base_url = public
                server.demo_tls_context = context
        # HTTPS rehearsals use the same shared OCI cap as the installed portal.
        workers = proxy.configured_workers if proxy is not None else 2
        # The same rehearsal also runs against archived pre-limit wheels.
        # A new portal imports both modules unconditionally at startup.
        admission = {}
        if hasattr(pilot_portal_cli, "portal_grading_slots"):
            admission = dict(grading_slots=pilot_portal_cli.portal_grading_slots(runtime, workers))
        assignments = AssignmentAdminService(state, paths, course_status=courses.get_course,
                                             grading_runtime=runtime, runner_image=image,
                                             languages=getattr(proxy, "languages", ("python",)),
                                             **admission)
        bundles = BundleStore(paths.bundles)
        slots = threading.BoundedSemaphore(4)

        def factory(course):
            service, processor, _, resources = _create_course_runtime(
                {"grading_runtime": runtime, "public_base_url": api.public_base_url},
                paths, state, course, isolated=True, secret=secret, instructor=teacher,
                bundles=bundles, password_slots=slots, notify=worker.submission_available, identities=identities)
            stack.callback(resources.close)
            return service, processor

        services = CourseRuntimeRegistry(courses, factory)
        configure_course_deletion(paths, courses, services)
        worker = SharedCourseWorker(state, services, worker_count=workers, recovery_interval_seconds=.2,
                                    **admission)
        content = ContentService(state, paths.root / "content")
        materials = StudentMaterialService(state, paths.root / "student-materials")
        web_modules, checks = {}, {}
        if getattr(proxy, "configured_rubrics", False):
            web_modules["rubrics"] = pilot_portal_cli._open_instructor_rubrics(
                {"instructor_rubric_web_enabled": proxy.configured_rubrics},
                paths, state, secret, bundles, identities, checks)
        controller = InstructorWeb(
            courses, students, assignments, secret=secret, web_url=web.public_base_url,
            content_service=content, student_materials=materials, identities=identities,
            next_ui_policy=(lambda: frozenset({key})) if proxy else None,
            authorize=services[key]._authorize_instructor, bundle_store=bundles,
            dashboard_service=lambda k: services[k], **web_modules,
            submission_review=lambda k, auth, sid, index, **kw:
                services[k].instructor_submission_page(auth, sid, index, fragment=True, **kw))
        web.facade = CoursePortal(services, secret, web.public_base_url, api.public_base_url,
                                  courses=courses, instructor=controller, student_materials=materials)
        api.facade = CourseAPI(services, secret, courses=courses, content_service=content,
                               student_materials=materials)
        stopping = threading.Event()
        web.readiness_check = api.readiness_check = PortalReadiness(paths, [worker, assignments], stopping)
        if checks:
            web.readiness_check = PortalReadiness(paths, [worker, assignments], stopping, module_checks=checks)
        for task in (assignments, worker):
            task.start()
            stack.callback(task.stop)
        for server in (web, api):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join, 5)
            stack.callback(server.shutdown)
            if hasattr(server, "wait_started"):
                require(server.wait_started(timeout=10), "시연용 웹 서버 시작")
        stack.callback(stopping.set)
        yield web, api, key, teacher, pins, assignments, bundles


class DemoHTTPError(RuntimeError):
    def __init__(self, path, status):
        self.status = status
        super().__init__(f"{path.split('?')[0]} · HTTP {status}")


class Browser:
    """A loopback-only HTTP client. Never follows redirects or prints access codes."""
    def __init__(self, server, authorization=None):
        self.server, self.authorization, self.cookie = server, authorization, ""
        self.retries_429 = self.retries_busy = self.result_retries = 0
        self.catalog_retries = 0

    def request(self, path, *, form=None, payload=None, archive=None, expected=(200,), method=None, idempotency_key=None):
        headers = {}
        if self.authorization:
            headers["Authorization"] = self.authorization
        if self.cookie:
            headers["Cookie"] = self.cookie
        data = None
        if form is not None:
            data = urlencode(form).encode()
            headers.update({"Content-Type": "application/x-www-form-urlencoded", "Origin": self.server.public_base_url})
        elif payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        elif archive is not None:
            data = archive
            headers.update({"Content-Type": "application/gzip", "Idempotency-Key": idempotency_key or secrets.token_hex(16)})
        origin = urlsplit(self.server.public_base_url)
        require(origin.hostname == "127.0.0.1" and origin.port, "로컬 시연 서버")
        verb = method or ("GET" if data is None else "POST")
        # Restrict transport retries to read-only resources. A starter download
        # creates an event, and login / redemption may consume a credential.
        result_read = (verb == "GET" and data is None and
                       re.fullmatch(r"/v1/submissions/[A-Za-z0-9_-]+(?:/result)?", path) is not None)
        catalog_read = verb == "GET" and data is None and path in {
            "/v1/accepted-assignments", "/v1/accepted-assignments/catalog"}
        attempts = 2 if catalog_read else 3
        for attempt in range(attempts):
            if origin.scheme == "https":
                conn = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=20, context=self.server.demo_tls_context)
            else:
                conn = http.client.HTTPConnection(*self.server.server_address[:2], timeout=20)
            try:
                conn.request(verb, path, data, headers)
                response = conn.getresponse()
                body = response.read()
            except (TimeoutError, ConnectionError, http.client.IncompleteRead):
                if not (result_read or catalog_read) or attempt + 1 == attempts:
                    raise
                response = None
            finally:
                conn.close()
            if response is None:
                if catalog_read:
                    self.catalog_retries += 1
                    time.sleep((300 + secrets.randbelow(451)) / 1000)
                else:
                    self.result_retries += 1
                    time.sleep(.5 * 2**attempt)
                continue
            if response.status in expected or attempt + 1 == attempts:
                break
            # Busy upload responses reuse the original archive and key.
            if result_read and response.status in (408, 502, 503, 504):
                self.result_retries += 1
            elif origin.scheme != "https":
                break
            elif response.status == 429:
                self.retries_429 += 1
            elif archive is not None and response.status in (502, 503, 504):
                self.retries_busy += 1
            else:
                break
            after = response.getheader("Retry-After", "")
            time.sleep(min(30, int(after)) if after.isdecimal() else .5 * 2**attempt)
        if response.status not in expected:
            raise DemoHTTPError(path, response.status)
        cookies = [v.split(";", 1)[0] for k, v in response.getheaders() if k.lower() == "set-cookie"]
        if cookies:
            self.cookie = cookies[-1]
        if response.status == 303:
            return response.getheader("Location")
        if "application/json" in response.getheader("Content-Type", ""):
            return json.loads(body)
        return body


def field(page, name):
    match = re.search(r'name="' + name + r'" value="([^"]+)"', page.decode())
    require(match, f"입력 항목 {name}을 찾지 못했습니다.")
    return unescape(match[1])


def publish(instructor, base, key, admin, *, due_at=None, preset="python-bicycle"):
    expected = build_workshop(preset)["document"]["negative_score"]
    page = instructor.request(base + "/assignments/new")
    form = dict(csrf=field(page, "csrf"), creation_key=field(page, "creation_key"), preset=preset)
    path = instructor.request(base + "/drafts", form=form, expected=(303,))
    require(path.startswith(base + "/drafts/"), "예제 초안 생성")
    page = instructor.request(path)
    draft_id = path.rsplit("/", 1)[1]
    if due_at:
        admin.update_draft(key, draft_id, 1, due_at=due_at)
    form = dict(csrf=field(page, "csrf"), revision="2" if due_at else "1")
    instructor.request(path + "/checks", form=dict(form, trusted_code="yes"), expected=(303,))
    deadline = time.monotonic() + 270
    while time.monotonic() < deadline:
        draft = admin.get_draft(key, draft_id)
        check = draft["latest_check"]
        if check["status"] not in ("queued", "running"):
            break
        time.sleep(.2)
    require(draft["can_publish"], "정답·오답 검증 실패 · " + check["details"].get("error_type", check["status"]))
    require([case["score"] for case in check["details"]["cases"]] == [100, expected], "정답·오답 점수 불일치")
    instructor.request(path + "/publish", form=dict(form, confirm="yes"), expected=(303,))
    return admin.get_draft(key, draft_id)["published_assignment_id"]


def claim(web, key, student, pin, assignment):
    return _claim(Browser(web), key, student, pin, assignment)


def _claim(portal, key, student, pin, assignment):
    course = "/courses/" + key
    login = portal.request(course)
    choices = portal.request(course + "/login", form=dict(csrf=field(login, "csrf"), student_key=student, password=pin))
    response = portal.request(course + "/claims", form=dict(csrf=field(choices, "csrf"), assignment_id=assignment))
    code = re.search(rb"<code>(AK1-[A-Z0-9-]+)</code>", response)
    require(code, "학생 수령 코드 발급")
    return code[1].decode()


def connect(web, api, key, student, pin, assignment, *, starter_source=None):
    portal = Browser(web)
    code = _claim(portal, key, student, pin, assignment)
    client = redeem(api, code, assignment, starter_source=starter_source)
    client.web_retries_429 = portal.retries_429
    return client


def _authorize_claim(client, code, assignment):
    auth = "/v1/device-authorizations"
    device = client.request(auth, payload=dict(device_name="Python 수업 시연", claim_code=code), expected=(201,))
    client.request("/v1/assignment-claims/redeem", payload=dict(device_code=device["device_code"], claim_code=code))
    token = client.request(auth + "/token", payload=dict(device_code=device["device_code"]))
    client.authorization = "Bearer " + token["access_token"]
    accepted = client.request("/v1/accepted-assignments")["assignments"]
    require(len(accepted) == 1 and accepted[0]["assignment_id"] == assignment,
            "수령한 과제와 선택 과제 대조")
    return accepted[0]


def redeem(api, code, assignment, *, starter_source=None):
    client = Browser(api)
    accepted = _authorize_claim(client, code, assignment)
    require(accepted["environment_package"] == "python-3.12"
            and accepted["remote_practice_enabled"] is False, "IDE 수령 과제와 Python 3.12 로컬 환경 확인")
    archive = client.request(f"/v1/assignments/{assignment}/starter")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as starter:
        require(sorted(starter.getnames()) == [BUNDLE_MANIFEST_NAME, "README.md", "main.py"],
                "학생용 파일과 채점 자료 분리")
        actual = starter.extractfile("main.py").read()
        require(actual == starter_source if starter_source is not None else b"rental_fee" in actual, "학생용 main.py")
    return client


def _submission_bundle(bundles, source):
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder).resolve()
        (directory / "main.py").write_bytes(source)
        return bundles.create_from_directory(directory, kind="submission")


def submit(client, assignment, bundles, source):
    return submit_bundle(client, assignment, _submission_bundle(bundles, source))


def submit_bundle(client, assignment, bundle):
    accepted = client.request(f"/v1/assignments/{assignment}/submissions",
                              archive=bundle.path.read_bytes(), expected=(202,))
    sid = accepted["submission"]["submission_id"]
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        request = client.request(f"/v1/submissions/{sid}")["submission"]
        status = request["state"]
        failure = request.get("failure") or {}
        if status == "infra_failed" and failure.get("code") in {"worker_interrupted", "sandbox_execution_failed"}:
            raise RuntimeError("채점 중단 · 접수는 유지됩니다. 교수자 수업 개요에서 ‘중단된 채점 확인’을 열어 주세요.")
        require(status not in {"infra_failed", "assessment_failed", "failed", "rejected"},
                "채점 작업 실패 · " + status)
        if status != "published":
            time.sleep(.25)
            continue
        outcome = client.request(f"/v1/submissions/{sid}/result")
        if outcome.get("result"):
            require(outcome["result"].get("submission_id") == sid
                    and outcome["result"].get("source_sha256") == bundle.digest, "이번 접수번호와 제출 원본 대조")
            return sid, outcome["result"]
        time.sleep(.25)
    raise RuntimeError("공식 제출 채점 시간 초과")


def _student_text(data):
    if not isinstance(data, bytes) or len(data) > 512 * 1024 or b"\x00" in data:
        raise ValueError("브라우저 실습은 512 KiB 이하의 UTF-8 텍스트 파일을 지원합니다.")
    return data.decode("utf-8")


class StudentWork:
    """One synthetic student's claim-scoped API session. Never run the source here."""

    def __init__(self, demo, assignment):
        web, api, course, _, pins, admin, self.bundles = demo
        if (not admin.python_enabled or not admin.paths.root.parent.name.startswith("autograde-python-demo-")
                or set(pins) != {"990001", "990002", "990003"} or not re.fullmatch(r"py101-[a-z0-9-]+", course)
                or not re.fullmatch(r"basn_[a-zA-Z0-9_-]{1,123}", assignment)
                or web.public_base_url == api.public_base_url
                or not all(re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{3,4}", server.public_base_url)
                           and server.server_address[0] == "127.0.0.1" for server in (web, api))):
            raise ValueError("격리 채점기를 사용하는 로컬 Python 시연 수업이 필요합니다.")
        try:
            release = admin.state.get_bundle_assignment(assignment)
        except PlatformNotFound as exc:
            raise ValueError("시연 과제를 찾을 수 없습니다.") from exc
        if (release.course_key != course or not release.ready or not release.active
                or release.environment_package != "python-3.12" or release.rubric_version != "fixed-stdio-oci-v1"
                or release.runner_image != admin.runner_image):
            raise ValueError("검증 후 공개된 Python 3.12 단일 파일 과제를 선택하세요.")
        self.assignment = assignment
        self.pending_digest = None
        self.client = Browser(api)
        code = claim(web, course, "990003", pins["990003"], assignment)
        try:
            accepted = _authorize_claim(self.client, code, assignment)
            self.starter = self._download(accepted, release)
            self.revision = 0
            self.refresh_instructions((accepted.get("document") or {}).get("revision", 0))
        except Exception:
            # A rejected starter must not leave a usable device session behind.
            with suppress(Exception):
                self.close()
            raise

    def _download(self, accepted, release):
        starter = accepted.get("starter") or {}
        if (accepted.get("course_key") != release.course_key or accepted.get("release_id") != release.release_id
                or accepted.get("environment_package") != "python-3.12" or accepted.get("delivery_mode") != "bundle"
                or starter.get("sha256") != release.starter_digest or starter.get("size_bytes") != release.starter_size_bytes):
            raise ValueError("수령한 과제의 배포 정보가 일치하지 않습니다.")
        path = f"/v1/assignments/{self.assignment}"
        archive = self.client.request(path + "/starter")
        if not isinstance(archive, bytes) or len(archive) != release.starter_size_bytes:
            raise ValueError("학생용 파일 크기가 일치하지 않습니다.")
        # Ingest validates the canonical manifest, file hashes, kinds, paths and
        # member types before tarfile can follow a link or resolve a duplicate.
        try:
            verified = self.bundles.ingest(io.BytesIO(archive), expected_kind="starter",
                                           expected_sha256=release.starter_digest)
        except BundleError as exc:
            raise ValueError("학생용 파일의 형식과 무결성을 확인하세요.") from exc
        sizes = {item.path: item.size for item in verified.metadata.files}
        if (not {"main.py", "README.md"} <= sizes.keys()
                or any(name != "main.py" and Path(name).suffix.lower() not in {".md", ".txt"} for name in sizes)
                or max(sizes["main.py"], sizes["README.md"]) > 512 * 1024):
            raise ValueError("학생용 묶음에 최상위 main.py와 README.md가 필요합니다.")
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
            source = _student_text(bundle.extractfile("main.py").read())
            readme = _student_text(bundle.extractfile("README.md").read())
        # A correction replaces only the description. Keep the appendix that
        # matches both the accepted student projection and the immutable file.
        examples = accepted.get("practice_examples", [])
        if not isinstance(examples, list) or any(
            not isinstance(item, dict) or set(item) != {"title", "input", "output"}
            or not all(isinstance(value, str) for value in item.values()) for item in examples
        ):
            raise ValueError("수령한 과제의 연습 예제를 확인하세요.")
        self.appendix = assignment_documents.student_readme("", examples) if examples else ""
        if not readme.endswith(self.appendix):
            raise ValueError("수령한 과제와 학생용 파일의 연습 예제가 다릅니다.")
        return {"source": source, "readme": readme}

    def refresh_instructions(self, revision):
        """Refresh through this learner's API without re-claiming or downloading the starter."""
        if type(revision) is not int or revision < 0:
            raise ValueError("과제 설명 버전을 확인하세요.")
        if revision <= self.revision:
            return
        require(self.client.authorization, "수령 세션이 종료되었습니다.")
        document = self.client.request(f"/v1/assignments/{self.assignment}/document").get("document")
        if (not isinstance(document, dict) or document.get("assignment_id") != self.assignment
                or type(document.get("revision")) is not int or document["revision"] < revision
                or not isinstance(document.get("content"), str) or not 0 < len(document["content"]) <= 20000
                or document.get("sha256") != assignment_documents.digest(document["content"])):
            raise ValueError("학생용 과제 설명의 버전과 내용을 확인하세요.")
        self.starter["readme"] = document["content"] + self.appendix
        self.revision = document["revision"]

    def submit(self, source: bytes, attempt: str) -> tuple[str, str]:
        self.pending_digest = None
        require(self.client.authorization, "수령 세션이 종료되었습니다.")
        if not isinstance(attempt, str) or not re.fullmatch(r"[0-9a-f]{48}", attempt):
            raise ValueError("제출 시도 키가 올바르지 않습니다.")
        _student_text(source)
        bundle = _submission_bundle(self.bundles, source)
        archive = bundle.path.read_bytes()
        self.pending_digest = bundle.digest
        receipt = self.client.request(f"/v1/assignments/{self.assignment}/submissions",
                                      archive=archive, expected=(202,), idempotency_key=attempt)["submission"]
        sid = receipt["submission_id"]
        require(re.fullmatch(r"bsub_[a-zA-Z0-9_-]{1,123}", sid)
                and receipt["assignment_id"] == self.assignment and receipt["source_sha256"] == bundle.digest,
                "과제와 접수 원본 대조")
        return sid, bundle.digest

    def result(self, sid: str, digest: str) -> dict | None:
        require(self.client.authorization, "수령 세션이 종료되었습니다.")
        require(re.fullmatch(r"bsub_[a-zA-Z0-9_-]{1,123}", sid), "접수번호 확인")
        path = f"/v1/submissions/{sid}"
        receipt = self.client.request(path)["submission"]
        require(receipt["assignment_id"] == self.assignment and receipt["submission_id"] == sid
                and receipt["source_sha256"] == digest, "과제와 접수 원본 대조")
        if receipt["state"] != "published":
            return None
        # Only the student API applies result disclosure policy (including score only).
        result = self.client.request(path + "/result")["result"]
        require(result["state"] == "published" and result["submission_id"] == sid
                and result["source_sha256"] == digest, "이번 접수번호와 제출 원본 대조")
        return result

    def close(self):
        if self.client.authorization:
            try:
                self.client.request("/v1/sessions/current", method="DELETE", expected=(204,))
            finally:
                self.client.authorization = None
                self.client.cookie = ""


def submit_example(demo, assignment, variant):
    """Submit a fixed classroom example through the student API, never browser-provided code."""
    require(variant in {"partial", "solution"}, "시연용 답안을 선택하세요.")
    web, api, key, _, pins, _, bundles = demo
    source = files("autograde").joinpath("workshops/python_bicycle/instructor", variant + ".py")
    client = connect(web, api, key, "990003", pins["990003"], assignment)
    try:
        _, result = submit(client, assignment, bundles, source.read_bytes())
        return result
    finally:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))


def rehearse(web, api, key, teacher, pins, admin, bundles):
    """Use the same forms and claim/submission endpoints as the two clients."""
    base = f"/courses/{key}/instructor"
    instructor = Browser(web, "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode())
    publish_reference(api.facade.content_service, key)
    require("몫과 나머지 연습" in instructor.request(base + "/content").decode(), "교수자 강의자료 공개")
    assignment = publish(instructor, base, key, admin)
    print("교수자 검증 통과 · 정답 100점, 오답 0점 · 임시 수업에 공개", flush=True)
    private = files("autograde").joinpath("workshops").joinpath("python_bicycle").joinpath("instructor")
    partial, solution = [private.joinpath(name + ".py").read_bytes() for name in ("partial", "solution")]
    first = connect(web, api, key, "990001", pins["990001"], assignment)
    [reference] = first.request("/v1/content/collections")["collections"]
    catalog = first.request(f"/v1/content/releases/{reference['release_id']}/manifest")
    require([entry["path"] for entry in catalog["files"]] == ["division.py"], "Python 참고 자료 목록")
    print("강의자료 공개 확인 · 답안과 분리된 division.py", flush=True)
    return _check_cohort(web, api, key, pins, bundles, instructor, base, assignment, first,
                         partial, solution, 60)


def rehearse_lab(web, api, key, teacher, pins, admin, bundles, *, topic="signal"):
    """Publish only the requested reviewed lesson in this temporary classroom."""
    preset = LAB_PRESETS[topic]
    kit = build_workshop(preset)
    document = kit["document"]
    with zipfile.ZipFile(io.BytesIO(kit["starter"])) as starter:
        initial = starter.read("main.py")
    with zipfile.ZipFile(io.BytesIO(kit["grading"])) as grading:
        partial, solution = (grading.read(name + "/main.py") for name in ("negative", "solution"))
    base = f"/courses/{key}/instructor"
    instructor = Browser(web, "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode())
    assignment = publish(instructor, base, key, admin, preset=preset)
    print(f"과제 공개 · {document['title']} · 저장한 답안을 모의 학생 990003의 편집기에서 여세요.", flush=True)
    first = connect(web, api, key, "990001", pins["990001"], assignment, starter_source=initial)
    return _check_cohort(web, api, key, pins, bundles, instructor, base, assignment, first,
                         partial, solution, document["negative_score"], starter=initial)


def _check_cohort(web, api, key, pins, bundles, instructor, base, assignment, first,
                  partial, solution, expected, *, starter=None):
    # The IDE requests this catalogue separately from shared lecture content.
    require(first.request("/v1/materials") == {"course_key": key, "materials": [], "next_cursor": None},
            "시연 학생의 개인 배포 자료 목록 확인")
    old, result = submit(first, assignment, bundles, partial)
    hints = result["rubric"]
    require(result["score"] == expected and result["max_score"] == 100 and
            (hints["case_3"].get("hint") if starter is None else any(c.get("hint") for c in hints.values())),
            "부분 점수 및 수정 힌트")
    latest, result = submit(first, assignment, bundles, solution)
    require(latest != old and result["score"] == 100 and result["previous_best"]["score"] == expected,
            "재제출 결과 및 이전 최고점")
    second = connect(web, api, key, "990002", pins["990002"], assignment, starter_source=starter)
    other, result = submit(second, assignment, bundles, partial)
    require(result["score"] == expected and not result["previous_best"], "학생별 점수 구분")
    second.request(f"/v1/submissions/{latest}/result", expected=(403, 404))
    for client in (first, second):
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    instructor.request(base + "/submissions")
    instructor.request(base + "/submissions/" + latest)
    detail = instructor.request(base + "/assignments/" + assignment).decode()
    require('id="case-insights"' in detail and '재제출로 만점 달성</dt><dd>1명' in detail
            and '집계 대상</dt><dd>2명' in detail, "테스트별 학습 현황 집계")
    print(f"학생 수령·다운로드·채점 통과 · {expected:g}점 → 100점, 다른 학생 {expected:g}점, 한 명 미제출", flush=True)
    path = base + "/semester-results"
    report = instructor.request(path).decode()
    links = [unescape(url) for url in re.findall(r'href="([^"]+)"', report)]
    def download(name):
        url = next((link for link in links if link.startswith(path + "/" + name + "?") and "scope=all" in link), None)
        require(url, "전체 학생 다운로드 링크 " + name)
        return instructor.request(url)
    with zipfile.ZipFile(io.BytesIO(download("submissions.zip"))) as zipped:
        require(zipped.read("grades.csv") == download("grades.csv"), "점수 CSV 일치")
        entries = json.loads(zipped.read("manifest.json"))["students"]
        rows = {row["student_key"]: row["cells"][0] for row in entries}
        for student, sid, source in (("990001", latest, solution), ("990002", other, partial)):
            row = rows[student]
            require(row["submission_id"] == sid and zipped.read(row["directory"] + "/main.py") == source,
                    "학기 정산 원본 일치")
        require(len(rows) == 3 and not rows["990003"]["has_receipt"] and rows["990003"]["score"] is None,
                "미제출 학생 정산")
    print("학기 정산 통과 · 전체 학생 CSV, ZIP 원본, 미제출 상태 확인", flush=True)
    return assignment


def check_restore(image, runtime="docker"):
    """Full rebuild in a disposable, synthetic classroom. Never accepts a live data path."""
    from autograde.backup_integrity import SnapshotCheckError
    from autograde.deployment_backup import create_snapshot, rehearse_restore, restore_snapshot
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.instructor_sessions import totp

    with tempfile.TemporaryDirectory(prefix="autograde-python-restore-") as directory:
        root = Path(directory).resolve()
        paths = AppPaths(root / "data").ensure()
        identity_db = paths.root / "instructor-identities.sqlite3"
        accounts = InstructorIdentityStore(identity_db, browser_auth=True)
        accounts.initialize()
        password = secrets.token_hex(20)
        accounts.create("workshop", "시연 관리자", "admin", password)
        accounts.check_ready()
        auth = accounts.browser
        now = int(time.time())
        auth.clock = lambda: now
        token, _ = auth.login("workshop", password)
        seed = auth.begin_enrollment(token)
        auth.finish_enrollment(token, totp(seed, now // 30))
        with _serve_demo(paths, image, runtime) as demo:
            web, api, key, teacher, pins, *_ = demo
            assignment = rehearse(*demo)
            old = connect(web, api, key, "990002", pins["990002"], assignment)
        backups = root / "backups"
        backups.mkdir(mode=0o700)
        snapshot = create_snapshot(paths, backups, release_id="python-class-restore")
        previous = root / "previous"
        paths.root.rename(previous)
        options = dict(sha256=snapshot["sha256"], compare_data_root=previous)
        rehearsal = rehearse_restore(snapshot["archive"], **options)
        checks = rehearsal["checks"]
        require(checks["assignments"] == 1 and checks["submission_receipts"] == 3 and
                checks["material_objects"] == 1 and not paths.root.exists(), "백업 제출물·자료 대조")
        restore_snapshot(snapshot["archive"], paths.root, **options)
        restored = InstructorIdentityStore(identity_db, browser_auth=True)
        restored.check_ready()
        restored.browser.clock = lambda: now + 30
        _, level = restored.browser.login("workshop", password, totp(seed, now // 30 + 1))
        require(level == "full", "복원 후 교수자 2단계 인증")
        print("백업 복원 통과 · 과제 1개, 제출 3건, 강의자료 1개, 교수자 2단계 인증 확인", flush=True)
        with _serve_demo(paths, image, runtime, restored=(key, pins)) as resumed:
            web, api, _, recovered_teacher, _, _, bundles = resumed
            require(recovered_teacher == teacher, "교수자 인증 복원")
            Browser(api, old.authorization).request("/v1/accepted-assignments", expected=(401,))
            client = connect(web, api, key, "990002", pins["990002"], assignment)
            require(len(client.request("/v1/content/collections")["collections"]) == 1, "강의자료 재조회")
            solution = files("autograde").joinpath("workshops/python_bicycle/instructor/solution.py").read_bytes()
            _, result = submit(client, assignment, bundles, solution)
            require(result["score"] == 100 and result["previous_best"]["score"] == 60, "복원 후 재제출")
            client.request("/v1/sessions/current", method="DELETE", expected=(204,))
        print("수업 재개 통과 · 이전 IDE 세션 거절, 새 수령 코드, 재제출 100점, 이전 최고 60점", flush=True)
        courses = api.facade.courses
        courses.set_status(key, "archived")
        require(courses.archive_status(key)["cleanup_status"] == "complete", "수업 보관 후 파기")
        try:
            rehearse_restore(snapshot["archive"], sha256=snapshot["sha256"], compare_data_root=paths.root)
        except SnapshotCheckError as exc:
            require(exc.code == "restore_would_revive_data", "파기 이력 대조")
        else:
            raise RuntimeError("파기 전 백업 복원 차단 실패")
        print("파기 이력 대조 통과 · 수업 보관 이전의 백업 복원 차단", flush=True)
        return checks


def demo_image_reference(value, runtime):
    # Docker Desktop displays single-name RepoDigests without the default
    # registry and namespace. Keep the reviewed digest and the server policy.
    if runtime == "docker" and re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*@sha256:[0-9a-f]{64}", value):
        value = "docker.io/library/" + value
    return normalize_runner_image(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="로컬에 준비한 runtime/fixed-stdio 이미지의 저장소@sha256:…")
    parser.add_argument("--runtime", choices=("docker", "podman"), default="docker")
    parser.add_argument("--open-browser", action="store_true", help="준비가 끝나면 교수자 화면 열기")
    parser.add_argument("--mac-ide-app", help="시연을 위해 직접 선택한 Mac용 Autograde IDE.app")
    parser.add_argument("--lab", choices=tuple(LAB_PRESETS), help="오프라인 Python 실습실과 같은 과제로 시연")
    parser.add_argument("--browser-lab", type=Path, help="교수자가 과제별 연습 ZIP을 만들 때 쓸 검증된 학생 실습실")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="실제 채점과 다운로드를 점검한 뒤 임시 수업 삭제")
    mode.add_argument("--restore-check", action="store_true", help="임시 수업에서 백업·복원 후 재로그인과 재제출까지 점검")
    mode.add_argument("--empty", action="store_true", help="자동 시연 없이 교수자가 직접 과제를 등록")
    mode.add_argument("--teach", action="store_true", help="교수자와 학생 역할을 오가는 로컬 시연 화면 열기")
    args = parser.parse_args()
    if args.mac_ide_app and not args.teach:
        parser.error("--mac-ide-app은 --teach와 함께 사용하세요.")
    if args.lab and not (args.teach or args.check):
        parser.error("--lab은 --teach 또는 --check와 함께 사용하세요.")
    if args.browser_lab and not (args.teach and args.lab):
        parser.error("--browser-lab은 --teach --lab과 함께 사용하세요.")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        args.image = demo_image_reference(args.image, args.runtime)
        if args.restore_check:
            return check_restore(args.image, args.runtime)
        if args.teach:
            from python_demo_console import DemoSeat, present
            seat = DemoSeat(args.mac_ide_app)
        with classroom(args.image, args.runtime) as demo:
            web, api, key, teacher, pins, assignments, _ = demo
            if args.browser_lab:
                from autograde.python_lab_browser import PAGE, LabUnavailable, read_template
                try:
                    page = read_template(args.browser_lab)
                except LabUnavailable:
                    parser.exit(1, "학생 실습실을 확인할 수 없습니다. 교수자 ZIP의 student 폴더를 함께 풀어 주세요.\n")
                directory = assignments.paths.root / "python-lab"
                directory.mkdir(mode=0o700)
                (directory / PAGE).write_bytes(page)
                del page
            assignment = None
            if not args.empty:
                print("Python 수업을 준비합니다. 격리 채점기로 정답과 오답을 확인합니다.", flush=True)
                assignment = rehearse_lab(*demo, topic=args.lab) if args.lab else rehearse(*demo)
            if args.teach:
                return present(demo, assignment, claim, seat, stop, submit_example, StudentWork,
                               guided=not args.lab)
            if not args.check:
                base = f"{web.public_base_url}/courses/{key}"
                start = f"{base}/instructor/assignments/{assignment or 'new'}"
                print(f"교수자  {start}\n교수자 계정  instructor  {teacher}\n"
                      f"학생    {base}\n학생 계정  990003  {pins['990003']}\nIDE 서버  {api.public_base_url}\n"
                      "이 컴퓨터 전용 임시 수업입니다. 실제 학생 정보를 입력하지 마세요. 종료는 Ctrl+C입니다.", flush=True)
                if args.open_browser:
                    webbrowser.open_new_tab(start)
                stop.wait()
    except KeyboardInterrupt:
        if args.check or args.restore_check:
            parser.exit(130, "점검을 중단했습니다.\n")
    except RunnerImageAvailabilityError as exc:
        parser.exit(1, f"격리 채점기를 확인해 주세요 ({exc.code}). runtime/fixed-stdio 이미지의 전체 digest가 필요합니다.\n")
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"Python 수업 시연 실패 · {exc}\n")


if __name__ == "__main__":
    main()
