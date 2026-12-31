"""Two real, separate portals for a single synthetic Mac class. No persistent accounts."""
from __future__ import annotations

import base64
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time

RESOURCES = Path(__file__).resolve().parent
if __package__:
    from .trial_cohort import DemoCohort
    from .trial_drafts import DraftError, DraftShelf
    from .trial_examples import cafe_examples
    from .trial_insights import class_summary
    from .trial_settlement import save_results
    from .trial_review import ACTIONS as REVIEW_ACTIONS, FacultyReview
    from .trial_term import ACTIONS as TERM_ACTIONS, TermArchive
    from .trial_recovery import Recovery
else:
    # Finder invokes this file with isolated Python (-I).
    sys.path.insert(0, str(RESOURCES))
    try:
        from trial_cohort import DemoCohort
        from trial_drafts import DraftError, DraftShelf
        from trial_examples import cafe_examples
        from trial_insights import class_summary
        from trial_settlement import save_results
        from trial_review import ACTIONS as REVIEW_ACTIONS, FacultyReview
        from trial_term import ACTIONS as TERM_ACTIONS, TermArchive
        from trial_recovery import Recovery
    finally:
        sys.path.pop(0)

IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
STUDENT = "990002"
STATIC_WEB = "fcc18c91fa053b65c4a1338155f25c3341314cd28915ce85813e3dea4dcd1b67"
PINS = {
    ".autograde-source-manifest.json": "78e0d5245c81cd37e2b9cf67725bbdc88da86380449dfc86e48d510353487611",
    "scripts/demo_python_class.py": "509a2c8d35c93cb85593d4d715af6b127956788fc600c3aec7a4bce69df648ec",
    "tests/isolated/classroom_https.py": "112ae27ed430c3974070c4432a139648c911a6d5012a28abeeab6fcfc82ba6f3",
}
# The compact trial can still be built with its original server. The newer
# guide must only advertise the combined publish flow on the reviewed backend.
COMBINED_PUBLICATION = PINS[".autograde-source-manifest.json"] == "192f3269c1d12b6f3d89bb31667ece425cbcf8fff2f00c14cc28caac55af6565"


class TrialError(RuntimeError):
    """Only fixed messages in this class may be shown to the presenter."""


class TrialLoginExpired(TrialError):
    """Only an explicit refresh may start a new synthetic session."""


def report(text):
    try:
        print(text, flush=True)
    except BrokenPipeError:
        pass


def verify_inputs(source):
    def verify(pins):
        for name, expected in pins.items():
            path = source / name
            if not path.is_file() or path.resolve() != path or sha256(path.read_bytes()).hexdigest() != expected:
                raise TrialError("수업 파일이 없거나 변경됐습니다. 같은 버전의 원본으로 시연 폴더를 다시 준비하세요.")
    verify(PINS)
    verify(json.loads((source / ".autograde-source-manifest.json").read_bytes()))


def verify_source(source):
    verify_inputs(source)
    if _static_profile(source):
        return
    if not (source / "web/.next/BUILD_ID").is_file():
        raise TrialError("학생 포털 빌드가 없습니다. 시연 폴더를 다시 준비하세요.")


def _static_profile(source):
    # Select only the pinned profile inside the signed application. A stray
    # folder or a broken Next build must never select a different backend.
    settings = RESOURCES / "settings.json"
    try:
        if not settings.is_file() or json.loads(settings.read_bytes()).get("web") != STATIC_WEB:
            return False
    except (OSError, ValueError, AttributeError) as exc:
        raise TrialError("포털 실행 설정을 확인하세요.") from exc
    if (not (source.parents[1] / "static-portal/inventory.json").is_file()
            or any(os.path.lexists(source / "web" / folder) for folder in (".next", "node_modules"))):
        raise TrialError("경량 포털과 이전 설치 파일을 분리하세요. 새 폴더에 다시 설치하세요.")
    return True


def _static_proxy(source, https=None):
    sys.path.insert(0, str(RESOURCES))
    try:
        import mac_portal_static
        from static_proxy import StaticProxy
        pages = mac_portal_static.load(source.parents[1] / "static-portal", STATIC_WEB)
        if https is not None:
            return StaticProxy(https, mac_portal_static, pages, IMAGE)
    except (ImportError, ValueError, OSError) as exc:
        raise TrialError("경량 포털 파일이 없거나 변경됐습니다. 새 폴더에 다시 설치하세요.") from exc
    finally:
        sys.path.pop(0)


def verify_web(source):
    if _static_profile(source):
        _static_proxy(source)
        return
    settings = json.loads((RESOURCES / "settings.json").read_bytes())
    sys.path.insert(0, str(source / "scripts/deploy"))
    try:
        from deploy import web_runtime_digest
        if web_runtime_digest(source.parent) != settings["web"]:
            raise ValueError
    except (KeyError, ValueError, OSError) as exc:
        raise TrialError("학생 포털 실행 파일이 변경됐습니다. 시연 폴더를 다시 준비하세요.") from exc
    finally:
        sys.path.pop(0)


class StartupError(TrialError):
    def __init__(self, issue, message):
        super().__init__(message)
        self.issue = issue


def browser_check():
    executable = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if not os.access(executable, os.X_OK):
        raise StartupError("chrome", "응용 프로그램 폴더에 Google Chrome을 설치한 뒤 다시 시도하세요.")
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError as exc:
        raise StartupError("browser_tools", "시연용 Python에서 Playwright를 불러오지 못했습니다. 시연 도구를 다시 준비하세요.") from exc


def check_tools():
    for tool, argument, label in (("node", "--version", "Node.js"), ("nginx", "-v", "Nginx")):
        try:
            output = subprocess.check_output([tool, argument], text=True, stderr=subprocess.STDOUT,
                                             stdin=subprocess.DEVNULL, timeout=6).strip()
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise StartupError(tool, f"{label}를 실행할 수 없습니다. 시연 앱을 준비할 때 지정한 설치 경로를 확인하세요.") from exc
        if tool == "node":
            match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", output)
            if not match or not (match[1] == "26" or match[1] == "24" and int(match[2]) >= 15):
                raise StartupError("node", "이 학생 포털에는 Node.js 24.15 이상 24.x 또는 26.x가 필요합니다. 전용 실행 경로를 확인하세요.")


def verify_grading(result):
    expected = {"solution_score": 100, "negative_score": 0, "tests_per_answer": 5}
    if (not isinstance(result, dict) or result.get("code") != "ok"
            or any(type(result.get(key)) is not int or result[key] != value for key, value in expected.items())):
        raise TrialError("Python 예제의 점수와 평가 항목을 확인하지 못했습니다.")


def docker_check():
    def output(*args, issue, message):
        try:
            return subprocess.check_output(["docker", *args], text=True, stderr=subprocess.DEVNULL,
                                           stdin=subprocess.DEVNULL, timeout=12).strip()
        except FileNotFoundError as exc:
            raise StartupError("docker_cli", "Docker 명령을 찾지 못했습니다. Docker Desktop과 시연 앱의 실행 경로를 확인하세요.") from exc
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise StartupError(issue, message) from exc

    context_hint = "Docker Desktop에서 이 Mac의 로컬 Linux 환경을 선택한 뒤 다시 시도하세요."
    context = output("context", "show", issue="docker_context", message=context_hint)
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", context):
        raise StartupError("docker_context", context_hint)
    endpoint = output("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}",
                      issue="docker_context", message=context_hint)
    if not endpoint.startswith("unix:///") or os.getenv("DOCKER_HOST"):
        raise StartupError("docker_context", context_hint)
    os.environ["DOCKER_CONTEXT"] = context
    engine_hint = "Docker Desktop을 열고 엔진이 실행 중으로 바뀌면 다시 시도하세요. 이미 실행 중이면 로컬 엔진 연결을 확인하세요."
    if output("info", "--format", "{{.OSType}}", issue="docker_engine", message=engine_hint) != "linux":
        raise StartupError("docker_context", context_hint)
    image_hint = "지정된 Python 3.12 채점 이미지를 확인하지 못했습니다. Docker Desktop을 실행하고 설치 앱의 채점기 점검을 다시 진행하세요."
    if output("image", "inspect", IMAGE, "--format", "{{.Os}}/{{.Architecture}}",
              issue="docker_image", message=image_hint) != "linux/arm64":
        raise StartupError("docker_arch", "이 Mac에서는 Linux arm64 채점 이미지가 필요합니다. 이 Mac에서 설치 앱을 다시 열어 채점기를 점검하세요.")


def instructor(demo, web, password):
    browser = demo.Browser(web)
    login = browser.request("/instructor/login")
    target = browser.request("/instructor/login", expected=(303,), form=dict(
        csrf=demo.field(login, "csrf"), username="faculty", password=password, factor=""))
    if target != "/instructor":
        raise TrialError("모의 교수자 로그인에 실패했습니다. 앱을 다시 열어 주세요.")
    return browser


def learner(demo, web, pin):
    browser = demo.Browser(web)
    csrf = browser.request("/student/api/bootstrap")["result"]["csrf"]
    auth = browser.request("/student/api/login", form=dict(student_key=STUDENT, password=pin, csrf=csrf))["result"]
    if auth["student"] != {"student_key": STUDENT, "verified": True}:
        raise TrialError("모의 학생 계정을 확인할 수 없습니다.")
    return browser


def authorize_practice(demo, owner, url):
    page = owner.request(url)
    panel, = re.findall(rb'<form [^>]*data-testid="browser-setup".*?</form>', page, re.S)
    fields = {key: demo.field(panel, key) for key in ("csrf", "practice_revision", "web_revision")}
    fields.update(confirm_practice="yes", confirm_web="yes")
    location = owner.request(url + "/browser-setup", form=fields, expected=(303,))
    if not location.endswith("#browser-setup") or b'data-testid="browser-setup"' in owner.request(url):
        raise TrialError("모의 과제의 브라우저 실습과 공식 제출 권한을 준비하지 못했습니다.")


def cert_pin(leaf):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    pub = x509.load_pem_x509_certificate(leaf.read_bytes()).public_key()
    return base64.b64encode(sha256(pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).digest()).decode()


def score_of(state, course, assignment):
    """Keep a pending receipt distinct from the preceding published result."""
    rows = state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
    row = next((r for r in rows if r.student_key == STUDENT and r.assignment_id == assignment), None)
    if row is None:
        return dict(attempts=0, latest=None, best=None)
    previous = state.get_bundle_previous_best(row.latest_submission_id) if row.latest_submission_id else None
    latest = row.latest_score if row.latest_published_at else None
    scores = [v for v in (latest, previous["score"] if previous else None) if v is not None]
    return dict(attempts=row.submission_count, latest=latest, best=max(scores, default=None))


def student_view(portal, course, cookie):
    """Use the same authorization, visibility and result policy as the student portal."""
    from autograde.student_portal_api import request
    key, raw = cookie.split("=", 1)
    response = request(portal, "GET", f"/student/api/course/{course}", {}, {key: raw}, None)
    if response.status == 401:
        raise TrialLoginExpired("모의 학생의 로그인이 만료되었습니다. 목록 새로고침을 눌러 다시 연결하세요.")
    if response.status != 200:
        raise TrialError("모의 분반의 운영 상태와 학생의 수강 여부를 확인한 뒤 목록을 새로고침하세요.")
    result = response.body["result"]
    if result["student_key"] != STUDENT or result["course"]["course_key"] != course:
        raise TrialError("이 모의 수업의 학생 계정을 확인할 수 없습니다.")
    return result["overview"], result["server_time"]


def public_score(receipt):
    from autograde.submission_presentation import SUBMISSION_LABELS, valid_score

    if not receipt:
        return dict(attempts=0, latest=None, best=None, maxScore=None, gradeLabel="", resultHint="", grading=False)
    state = receipt["state"]
    label = SUBMISSION_LABELS.get(state, "상태 확인 필요")
    grading = state in ("verifying", "pinning", "received", "accepted", "queued", "running")
    latest = None
    if grading:
        hint = "결과가 자동으로 갱신됩니다. 같은 답안을 다시 제출할 필요가 없습니다."
    elif state in ("graded", "result_pending"):
        label = SUBMISSION_LABELS["graded"]
        hint = "점수가 공개되면 여기에 표시됩니다. 교수자 화면에서 공개 일정을 확인하세요."
    elif state == "infra_failed" and receipt.get("grading_interrupted"):
        label = "채점 중단 · 접수 유지"
        hint = "채점이 자동으로 재개되지 않습니다. 교수자 화면에서 접수번호와 재채점 가능 여부를 확인하세요."
    elif state in ("infra_failed", "assessment_failed", "failed", "rejected"):
        hint = "교수자 화면에서 이번 제출 기록과 처리 상태를 확인하세요."
    elif state == "published" and receipt.get("published_at") and valid_score(receipt.get("score"), receipt.get("max_score")):
        latest = receipt["score"]
        hint = "" if receipt.get("feedback_policy") == "details_allowed" else "이 과제는 점수만 공개합니다."
    else:
        label = "결과 확인 필요"
        hint = "이번 제출의 공개 점수를 확인하지 못했습니다. 교수자 화면에서 결과를 확인하세요."
    previous, maximum = receipt.get("previous_best_score"), receipt.get("previous_best_max_score")
    if not valid_score(previous, maximum):
        previous = maximum = None
    grades = [n for n in (latest, previous) if n is not None]
    return dict(attempts=receipt["version"], latest=latest, best=max(grades, default=None),
                maxScore=receipt["max_score"] if latest is not None else maximum,
                gradeLabel=label, resultHint=hint, grading=grading)


RECEIPT_ACTIONS = ("review-latest", "review-compare")
COURSE_TOOLS = ("semester", "author", "drafts", "import-assignment")
EXAMPLES = ("partial", "solution")
ROSTER_FILTERS = {"class-submitted": "submitted", "class-missing": "unsubmitted"}
CLASS_ACTIONS = ("class-results", "class-lesson", "class-start", *ROSTER_FILTERS)


def review_paths(receipt, history):
    """Only formal receipts from the same authenticated student_view snapshot."""
    def published(row):
        sid = row.get("submission_id")
        return (isinstance(sid, str) and re.fullmatch(r"bsub_[A-Za-z0-9_-]{1,128}", sid)
                and type(row.get("version")) is int and row["version"] > 0
                and public_score(row)["latest"] is not None)

    if not receipt or not published(receipt):
        return {}
    latest = receipt["submission_id"]
    paths = {"review-latest": f"/submissions/{latest}"}
    # History can be truncated across assignments. Never substitute the
    # previous best, a non-adjacent attempt or another release with the same title.
    previous = [row for row in history if row["assignment_id"] == receipt["assignment_id"]
                and row["version"] == receipt["version"] - 1]
    if len(previous) == 1 and published(previous[0]) and previous[0]["submission_id"] != latest:
        paths["review-compare"] = paths["review-latest"] + "/compare/" + previous[0]["submission_id"]
    return paths


class AssignmentPicker:
    """Keep identifiers, session details and full student responses out of the guide."""
    def __init__(self, sample_id):
        self.sample_id = sample_id
        self.tokens = {}
        self.selected_id = sample_id
        self.visible = {}
        self.reviews = {}
        self.cafe = None

    def project(self, overview, now, samples, *, select=None, resolve_cafe=None):
        visible = {}
        for item in overview["assignments"]:
            key = item["assignment_id"]
            if item.get("environment_package") != "python-3.12" or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", key):
                continue
            if key not in self.tokens:
                self.tokens[key] = secrets.token_hex(12)
            shared, allowed = bool(item.get("practice_zip")), bool(item.get("web_submission_revision"))
            closed = bool(item.get("due_at") and item["due_at"] <= now)
            if closed:
                hint = "마감된 과제입니다. 제출 결과와 과제 원본을 확인할 수 있습니다."
            elif not shared or not allowed:
                missing = " · ".join(x for x, enabled in (("연습 ZIP 공유", shared), ("웹 제출 성적 반영", allowed)) if not enabled)
                hint = f"허용이 필요한 항목 · {missing}"
            else:
                hint = "브라우저 실습과 공식 제출이 모두 허용되었습니다."
            title = item["title"]
            if item.get("title_context"):
                context = item["title_context"].split(" · 과제 구분 ")[0]
                number, _, due = context.partition(" · ")
                if re.fullmatch(r"과제 [0-9]{2,}", number) and due:
                    title = f"{number} · {title} · {due}"
                else:
                    title += f" · {context} · {list(self.tokens).index(key) + 1}번"
            visible[key] = dict(token=self.tokens[key], title=title, ready=shared and allowed and not closed,
                                closed=closed, hint=hint, sample=key == self.sample_id)
        # Revalidate even a choice from a previously valid dropdown. A vanished
        # assignment must never transfer a queued action to a different one.
        if select is not None:
            self.selected_id = next((key for key, row in visible.items() if row["token"] == select), None)
        if self.selected_id not in visible:
            self.selected_id = None
        self.visible = visible
        active = visible.get(self.selected_id)
        self.cafe = None
        if active and active["ready"] and not active["sample"] and resolve_cafe is not None:
            self.cafe = resolve_cafe(self.selected_id)
        receipt = next((r for r in overview["latest"] if r["assignment_id"] == self.selected_id), None)
        self.reviews = review_paths(receipt, overview.get("history", ())) if active else {}
        code = samples if active and active["ready"] and active["sample"] else dict(partial="", solution="")
        # Only after two adjacent, public results. Give the third exercise a
        # distinct source so the instructor can identify it in both exports.
        score = public_score(receipt)
        third = bool(code["partial"] and "review-compare" in self.reviews and score["attempts"] == 2
                     and score["latest"] == score["maxScore"] == 100 and receipt.get("previous_best_score") == 60
                     and receipt.get("previous_best_max_score") == 100)
        if third:
            code = dict(code, partial=code["partial"] + "\n# 세 번째 제출\n")
        if self.cafe:
            code = {name: self.cafe[name] for name in EXAMPLES}
        ordered = [visible[k] for k in self.tokens if k in visible]
        return dict(assignments=ordered, selected=active["token"] if active else None,
                    cafe=self.cafe["preset"] if self.cafe else None,
                    canReview="review-latest" in self.reviews, canCompare="review-compare" in self.reviews,
                    thirdExample=third, **code, **score)

    def require(self, action):
        item = self.visible.get(self.selected_id)
        if not item:
            raise TrialError("현재 목록에서 실습할 과제를 선택하세요.")
        if action in RECEIPT_ACTIONS and action not in self.reviews:
            raise TrialError("현재 과제의 공개된 제출 기록을 확인해 주세요.")
        if action in ("student", *EXAMPLES) and not item["ready"]:
            raise TrialError(item["hint"])
        if action in EXAMPLES and not (item["sample"] or self.cafe):
            raise TrialError("이 과제의 예시를 확인할 수 없습니다. 학생 화면에서 직접 작성하세요.")
        return self.selected_id


def publish_example(demo, owner, base, course, admin):
    # Only translate the two known diagnostics from the pinned publisher.
    # Its check details must never reach the launcher's UI.
    try:
        return demo.publish(owner, base, course, admin)
    except RuntimeError as exc:
        if str(exc).startswith("정답·오답 검증 실패 · "):
            raise StartupError("grading_files",
                               "Docker Desktop에서 임시 폴더를 읽을 수 있는지, 컨테이너 실행 권한과 여유 공간이 있는지 "
                               "확인하고 다시 시도하세요. 오프라인 실습은 채점 없이 진행할 수 있습니다.") from None
        if str(exc) == "정답·오답 점수 불일치":
            raise StartupError("grading_files",
                               "정답 100점과 오답 0점이 예상대로 나오지 않았습니다. 설치본과 채점 이미지를 다시 확인하세요. "
                               "오프라인 실습은 채점 없이 진행할 수 있습니다.") from None
        raise


@contextmanager
def running_class(source):
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.python_lab_browser import read_template, PAGE, PACKAGE
    import classroom_https
    import demo_python_class as demo
    if classroom_https.ROOT != source:
        raise TrialError("시연 서버의 설치 경로를 확인하세요.")
    proxy = (_static_proxy(source, classroom_https) if _static_profile(source)
             else classroom_https.ClassroomHTTPS(IMAGE, "native", source / "web", worker_count=2))
    with tempfile.TemporaryDirectory(prefix="autograde-trial-") as tmp, ExitStack() as stack:
        identities = InstructorIdentityStore(Path(tmp) / "accounts.sqlite3", browser_auth=True)
        identities.initialize()
        password = secrets.token_urlsafe(24)
        identities.create("owner", "모의 관리자", "admin", secrets.token_urlsafe(24))
        identities.create("faculty", "시연 교수자", "instructor", password)
        identities.check_ready()
        session = stack.enter_context(demo.classroom(IMAGE, proxy=proxy, identities=identities))
        web, api, course, _, pins, admin, bundles = session
        if not course.startswith("py101-") or not all(classroom_https.check_portal(web, api).values()):
            raise TrialError("임시 수업의 포털과 API 연결을 확인할 수 없습니다.")
        directory = admin.paths.root / "python-lab"
        directory.mkdir(mode=0o700, exist_ok=True)
        (directory / PAGE).write_bytes(read_template(source / "release" / PACKAGE, packaged=True))
        identities.set_grant("faculty", course, allowed=True)
        owner = instructor(demo, web, password)
        base = f"/courses/{course}/instructor"
        report("PROGRESS 자전거 요금 과제의 정답과 오답을 격리 채점기로 검증합니다.")
        assignment = publish_example(demo, owner, base, course, admin)
        detail = f"{base}/assignments/{assignment}"
        authorize_practice(demo, owner, detail)
        student = learner(demo, web, pins[STUDENT])
        origin = web.public_base_url
        if not re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin):
            raise TrialError("이 Mac의 임시 수업 주소를 확인하세요.")

        def login_student():
            nonlocal student
            student = learner(demo, web, pins[STUDENT])
            return student.cookie

        samples = source / "src/autograde/workshops/python_bicycle/instructor"
        cohort = DemoCohort(demo, web, api, course, pins, assignment, bundles, samples)
        stack.callback(cohort.close)
        yield dict(origin=origin, pin=cert_pin(proxy.ca_path.with_name("leaf.pem")),
                   course=course, base=origin + base, view=lambda: student_view(web.facade, course, student.cookie),
                   instructor=web.facade.instructor, cohort=cohort,
                   cookies={"teacher": owner.cookie, "student": student.cookie},
                   login={"teacher": lambda: instructor(demo, web, password).cookie,
                          "student": login_student},
                   assignment=assignment, starter=(samples.parent / "starter/main.py").read_text(encoding="utf-8"),
                   samples={key: (samples / (key + ".py")).read_text(encoding="utf-8")
                            for key in EXAMPLES},
                   status=lambda: score_of(admin.state, course, assignment),
                   temporary=(admin.paths.root, proxy.ca_path.parent, Path(tmp)))


def isolated(context, origin):
    def handler(route):
        url = route.request.url
        if url.startswith(origin + "/"):
            route.continue_()
        else:
            route.abort()
    context.route("**/*", handler)
    context.set_default_timeout(12_000)


def export_file(download, directory):
    return export_stream(download.suggested_filename, directory, lambda: download.path().open("rb"))


def export_stream(name, directory, source):
    # Chrome's disposable profile deletes temporary downloads. Save only a
    # user-requested file under a unique folder, never a server-provided path.
    if (not name or name.startswith(".") or len(name.encode()) > 200 or
            any(x in name for x in ("/", "\\", ":")) or not name.isprintable() or
            Path(name).suffix.lower() not in {".csv", ".zip", ".html", ".py", ".pdf", ".json", ".txt"}):
        raise ValueError("unsupported trial download")
    if directory.is_symlink() or directory.resolve() != directory:
        raise ValueError("invalid export folder")
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.resolve() != directory:
        raise ValueError("unexpected export path")
    # Keep both grading policies even if the two files have the same name.
    with source() as original:
        for index in range(100):
            file = directory / (name if not index else f"{Path(name).stem}-{index + 1}{Path(name).suffix}")
            try:
                target = file.open("xb")
            except FileExistsError:
                continue
            try:
                with target:
                    while chunk := original.read(1 << 20):
                        target.write(chunk)
            except OSError:
                file.unlink(missing_ok=True)
                raise
            return file
    raise ValueError("too many downloads")


def guide_headers(html):
    def pin(tag):
        raw, = re.findall("<" + tag + ">(.*?)</" + tag + ">", html, re.S)
        digest = base64.b64encode(sha256(raw.encode()).digest()).decode()
        return "'sha256-" + digest + "'"
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
           f"script-src {pin('script')}; style-src {pin('style')}")
    return {"Content-Security-Policy": csp, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


class Portals:
    def __init__(self, browser, room, commands, downloads, *, recovery_folder=None):
        self.browser, self.room, self.commands = browser, room, commands
        self.downloads = downloads
        self.guide_url = room["origin"] + "/local-class-guide"
        self.picker = AssignmentPicker(room["assignment"])
        self.shelf = DraftShelf(room)
        self.review = None
        self.term = TermArchive()
        self.recovery = Recovery(recovery_folder or Path.home() / "Library/Application Support/Autograde Python Recovery")
        self.connect(browser, resume=False)

    def connect(self, browser, *, resume):
        self.browser = browser
        self.pages, self.profiles, self.tabs = {}, {}, {}
        self._last_example = None
        self.display = dict(stage="ready", combinedPublication=COMBINED_PUBLICATION)
        self.catalog_error = ""
        self.guide = None
        self.resumed = resume
        if resume:
            # User chose to reopen the same synthetic class. A closed profile
            # consumed its bootstrap cookie. Never copy a departed browser's cookies.
            for role in ("teacher", "student"):
                if role not in self.room["cookies"]:
                    try:
                        self.room["cookies"][role] = self.room["login"][role]()
                    except Exception:
                        # An expired login can be retried from its own portal.
                        pass
            if self.review is not None:
                self.display.update(review=self.review.view(), reviewTask=self.picker.tokens.get(self.review.assignment))
        self.refresh()
        if resume and not self.catalog_error:
            self.update(message="같은 수업을 다시 열었습니다. 저장한 초안과 제출 기록은 유지됩니다. "
                                "닫은 창에서 저장하지 않은 내용은 확인할 수 없습니다.")
        self.open_guide()

    def detach(self):
        # Keep the server, selection, export receipts and rehearsal progress
        # in memory only. No browser references or outstanding file approvals.
        self.guide = self.browser = None
        self.pages.clear()
        self.profiles.clear()
        self.tabs.clear()
        self._last_example = None
        self.shelf.editors.clear()
        self.term.pending = None
        if hasattr(self, "recovery"):
            self.recovery.detach()

    def open_guide(self):
        if self.guide and not self.guide.is_closed():
            self.guide.bring_to_front()
            return
        profile = self.profiles.get("guide")
        if profile is None:
            profile = self.profiles["guide"] = self.browser.new_context(
                no_viewport=True, service_workers="block", locale="ko-KR", accept_downloads=False)
            html = (RESOURCES / "guide.html").read_text(encoding="utf-8")
            headers = guide_headers(html)
            profile.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8",
                          headers=headers, body=html) if r.request.url == self.guide_url else r.abort())
        self.guide = profile.new_page()
        self.guide.expose_binding("trialAction", self.action)
        self.guide.on("load", lambda *_: self.commands.put("refresh-guide"))
        self.guide.goto(self.guide_url)
        self.update(**self.display)

    def open_board(self):
        # Public examples only. Never reuse an authenticated profile, bind the
        # launcher bridge, or forward a request to the course server.
        profile = self.profiles.get("board")
        url = self.room["origin"] + "/local-python-board"
        if profile is None:
            html = (RESOURCES / "teaching_board.html").read_text(encoding="utf-8")
            headers = guide_headers(html)
            profile = self.browser.new_context(no_viewport=True, service_workers="block", locale="ko-KR",
                                               accept_downloads=False, offline=True)
            profile.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8",
                          headers=headers, body=html) if r.request.url == url else r.abort())
            self.profiles["board"] = profile
        page = self.pages.get("board")
        if page is None or page.is_closed():
            page = self.pages["board"] = profile.new_page()
        page.goto(url)
        page.locator("#begin").wait_for(timeout=5000)
        page.bring_to_front()

    def action(self, source, event, token=None):
        if (source["page"] != self.guide or source["frame"] != self.guide.main_frame
                or self.guide.url != self.guide_url):
            raise ValueError("Unknown trial action")
        if event == "select" and any(token == row["token"] for row in self.display["assignments"]):
            self.commands.put(("select", token))
        elif event in CLASS_ACTIONS and self.display.get("stage") == "ready":
            # A click is bound to the assignment and teaching focus the instructor saw.
            # Neither the course nor a student, source file or URL can be passed in.
            if (not isinstance(token, list) or len(token) != 2 or not self.display.get("selected")
                    or token[0] != self.display["selected"]
                    or (token[1] is not None and type(token[1]) is not int)
                    or token[1] != self.class_target(event)):
                raise ValueError("Unknown classroom action")
            self.commands.put((event, (self.picker.selected_id, token[1])))
        elif (event in RECEIPT_ACTIONS and self.display.get("stage") == "ready"
              and isinstance(token, list) and len(token) == 2 and type(token[1]) is int
              and token == [self.display["selected"], self.display["attempts"]]
              and event in self.picker.reviews):
            # Capture the receipt at click time. It never enters the guide DOM.
            self.commands.put((event, (self.picker.selected_id, self.picker.reviews[event])))
        elif event == "settlement" and self.display.get("stage") == "ready" and token in ("latest", "best"):
            self.commands.put(("settlement", token))
        elif event == "finish" and token is None:
            self.commands.put(("finish-guide", self.exit_warning()))
        elif event == "board" and self.display.get("stage") == "ready" and token is None:
            self.commands.put("board")
        elif event == "recovery" and self.display.get("stage") == "ready":
            self.commands.put(self.recovery.request(token))
        elif event == "term" and isinstance(token, str) and token in TERM_ACTIONS:
            self.commands.put(("term", token))
        elif event == "review" and isinstance(token, str) and token in REVIEW_ACTIONS and (
                token == "start" or self.review is not None):
            self.commands.put(("review", token))
        elif event in ("editDraft", "saveDraft") and any(token == row["token"] for row in self.display["drafts"]):
            self.commands.put((event, token))
        elif (event in EXAMPLES and self.display.get(event) and self.display.get("stage") == "ready"
              and isinstance(token, list) and len(token) == 2 and type(token[1]) is int
              and token == [self.display["selected"], self.display["attempts"]]):
            # Bind the click to the visible exercise, never accept source text from the guide.
            self.commands.put((event, (self.picker.selected_id, self.display[event], token[1])))
        elif event == "import-assignment" and (not COMBINED_PUBLICATION or self.display.get("stage") != "ready"):
            raise ValueError("Unknown trial action")
        elif token is None and event in ("student", "teacher", "downloads", "refresh", *COURSE_TOOLS):
            self.commands.put(event)
        else:
            raise ValueError("Unknown trial action")

    def update(self, **values):
        self.display.update(values)
        if self.guide and not self.guide.is_closed():
            self.guide.evaluate("values => window.updateTrial?.(values)", values)

    def on_download(self, download):
        try:
            file = export_file(download, self.downloads)
        except Exception:
            self.commands.put(("failed", ""))
            return
        self.commands.put(("saved", file.name))
        # Proof is optional and must never change the outcome of a download.
        if self.review is not None:
            try:
                if download.page.context == self.profiles.get("teacher"):
                    self.review.pairs.observe(self.room, self.faculty_context()[0], download.url, file)
            except Exception:
                pass

    def review_command(self, verb):
        if self.review is None:
            if verb != "start":
                return
            self.review = FacultyReview()
        if verb == "check":
            self.refresh()
        self.review.run(verb, self, STUDENT, export_stream)
        self.update(review=self.review.view(), reviewTask=self.picker.tokens.get(self.review.assignment))

    def faculty_context(self):
        profile = self.profiles.get("teacher")
        if profile is None:
            # A teacher can inspect a prior term before opening the first portal tab.
            cookie = self.room.get("cookies", {}).get("teacher")
            return (dict([cookie.split("=", 1)]) if cookie else {}), []
        return {cookie["name"]: cookie["value"] for cookie in profile.cookies(self.room["base"])}, profile.pages

    def class_state(self):
        key = self.picker.selected_id
        summary = stage = None
        if key and "cohort" in self.room:
            try:
                # If the worker finishes during a query, the next refresh must
                # read both committed submissions before announcing completion.
                current = self.room["cohort"].snapshot()["stage"] if key == self.room["assignment"] else None
                summary = class_summary(self.shelf, self.faculty_context()[0], key)
                if summary is not None:
                    stage = current
            except Exception:
                summary = None
        return dict(classSummary=summary, cohortStage=stage)

    def class_target(self, action):
        summary = self.display.get("classSummary")
        if not summary:
            raise TrialError("교수자 화면을 열어 다시 연결한 뒤 분반 현황을 확인하세요.")
        if action == "class-start":
            item = self.picker.visible.get(self.picker.selected_id)
            if (self.display.get("cohortStage") != "idle" or not item or not item["ready"]
                    or self.picker.selected_id != self.room["assignment"]):
                raise TrialError("기본 과제에서 한 번만 모의 학생의 제출을 시작할 수 있습니다.")
        elif action == "class-lesson":
            if not summary["teachable"] or type(summary["focus"]) is not int or not 0 <= summary["focus"] <= 50:
                raise TrialError("현재 설명할 항목을 다시 확인하세요.")
            return summary["focus"]
        return None

    def draft_state(self):
        if ("teacher" not in self.profiles and not getattr(self, "resumed", False)
                and not (hasattr(self, "term") and self.term.restored)):
            return dict(drafts=[], draftNotice="")
        try:
            return self.shelf.refresh(*self.faculty_context())
        except Exception:
            return dict(drafts=[], draftNotice="교수자 연결을 확인한 뒤 초안 목록을 다시 열어 주세요.")

    def exit_warning(self):
        # The confirmation can be pressed before the next poll sees an edit.
        backup = self.display.get("recovery", {})
        return (self.display.get("draftNotice"), frozenset(
            (row["token"], row["dirty"]) for row in self.display.get("drafts", [])
            if row["dirty"] or not row["saved"]),
            backup.get("token") if backup.get("danger") or backup.get("mode") == "active" else None,
            self.term.unprotected if hasattr(self, "term") else ())

    def draft_command(self, action, token):
        try:
            cookies, pages = self.faculty_context()
            self.shelf.refresh(cookies, pages)
            key, _, _ = self.shelf.resolve(token)
            if action == "editDraft":
                page = self.shelf.editors.get(key)
                if page is None:
                    self.open_role("author", draft=key)
                else:
                    self.pages["author"] = self.tabs["author", None] = page
                    page.bring_to_front()
                self.update(message="")
            else:
                def write(name, stream):
                    return export_stream(name, self.downloads, lambda: stream)
                path = self.shelf.save(token, cookies, pages, write)
                self.update(message=f"교수자용 ZIP 저장 완료 · 다운로드 → {self.downloads.name} → {path.name}")
                self.open_guide()
        except DraftError as exc:
            self.update(message=str(exc))
            self.open_guide()
        except Exception:
            self.update(message="초안을 처리하지 못했습니다. 교수자 연결 상태와 다운로드 폴더 권한을 확인하세요.")
            self.open_guide()
        self.refresh()

    def catalog(self, *, reconnect):
        try:
            return self.room["view"]()
        except TrialLoginExpired:
            if not reconnect:
                raise
        # Only the built-in synthetic student can log in through this callback.
        # Leave old editors open for copying, but do not reuse their stale CSRF.
        cookie = self.room["login"]["student"]()
        if "student" in self.profiles:
            self.set_cookie(self.profiles["student"], cookie)
        else:
            self.room["cookies"]["student"] = cookie
        self.tabs = {k: page for k, page in self.tabs.items() if k[0] != "student"}
        return self.room["view"]()

    def resolve_cafe(self, key):
        try:
            return cafe_examples(self.shelf, self.faculty_context()[0], key)
        except Exception:
            # A missing faculty session cannot authorize an answer or prevent
            # the ordinary student editor opening on a viewable assignment.
            return None

    def refresh(self, *, select=None, announce=False):
        error = ""
        try:
            overview, now = self.catalog(reconnect=announce)
        except Exception as exc:
            overview, now = {"assignments": [], "latest": []}, ""
            error = str(exc) if isinstance(exc, TrialError) else "과제 목록을 읽을 수 없습니다. 목록 새로고침을 눌러 주세요."
        patch = self.picker.project(overview, now, self.room["samples"], select=select, resolve_cafe=self.resolve_cafe)
        patch.update(self.draft_state())
        patch.update(self.class_state())
        if hasattr(self, "recovery"):
            patch["recovery"] = self.recovery.poll(self, force=announce)
        if hasattr(self, "term"):
            patch["publishedRisk"] = self.term.published_risk(self)
        if error or error != self.catalog_error:
            patch["message"] = error
        elif select is not None or self.display.get("selected") != patch["selected"]:
            patch["message"] = "" if patch["selected"] else "선택한 과제가 더 이상 공개 목록에 없습니다."
        elif announce:
            patch["message"] = f"공개된 Python 과제 {len(patch['assignments'])}개를 확인했습니다."
        if overview.get("assignments_truncated") or overview.get("latest_truncated"):
            patch["message"] = "시연 목록은 최대 100개입니다. 전체 내역은 교수자 화면에서 확인하세요."
        self.catalog_error = error
        if announce or select is not None or any(self.display.get(k) != v for k, v in patch.items()):
            self.update(**patch)
        self.last_check = time.monotonic()

    def destination(self, action):
        base = self.room["base"]
        if action == "import-assignment":
            return base + "/assignments/import", None
        if action == "author":
            return base + "/assignments/new", None
        if action == "drafts":
            return base + "/assignments?visibility=draft", None
        if action == "semester":
            return base + "/semester-results", None
        if action == "plan":
            return base + "/assignments/semester", None
        key = self.picker.require(action)
        if action in RECEIPT_ACTIONS:
            return base + self.picker.reviews[action], key
        if action in ROSTER_FILTERS:
            return f"{base}/submissions?assignment_id={key}&result_view={ROSTER_FILTERS[action]}", key
        if action == "class-lesson":
            focus = self.class_target(action)
            return f"{base}/assignments/{key}/teach/{focus or 'precheck'}", key
        if action == "student":
            url = f'{self.room["origin"]}/app/student?course_key={self.room["course"]}&assignment={key}'
        else:
            url = f"{base}/assignments/{key}"
            if action == "downloads":
                url += "/downloads"
            elif action != "class-results" and not self.picker.visible[key]["ready"] and not self.picker.visible[key]["closed"]:
                url += "#browser-setup"
        return url, key

    def can_resume(self, page, action, url, key):
        # The import page can hold an unsaved file and preview at its initial URL.
        if (action in ("teacher", "semester", "drafts", "import-assignment", "plan", *RECEIPT_ACTIONS, *CLASS_ACTIONS)
                or page.is_closed() or not page.url.startswith(self.room["origin"] + "/")):
            return False
        if page.locator('form input[name="student_key"], form input[name="username"]').first.is_visible():
            return False
        if action == "student":
            return page.locator(f'article[data-assignment="{key}"], article[data-score-assignment="{key}"]').first.is_visible()
        # Only reuse the chooser itself. An open draft has its own shelf
        # action, and must never swallow "new assignment" or lose a dirty form.
        return page.url == url

    def open_role(self, action, *, draft=None):
        role = "student" if action == "student" else "teacher"
        url, key = self.destination(action)
        if draft is not None:
            url = self.shelf.editor_url(draft)
        page = self.tabs.get((action, key)) if draft is None else None
        if page and self.can_resume(page, action, url, key):
            self.pages[action] = page
            page.bring_to_front()
            return
        # A tab may have navigated to a different editor. Never replace it.
        if action in ("plan", "class-lesson", *RECEIPT_ACTIONS):
            if page and page.url != url:
                page = None
        elif action in ("teacher", "class-results"):
            # This page can also contain a form. Never replace an instructor's
            # working tab. A fresh GET avoids stale server-rendered aggregates.
            page = None
        elif action not in ("semester", "drafts") or (page and not page.url.startswith(url)):
            page = None
        if role not in self.profiles:
            profile = self.browser.new_context(no_viewport=True, service_workers="block", locale="ko-KR",
                                               accept_downloads=True)
            isolated(profile, self.room["origin"])
            profile.on("page", lambda p: p.on("download", self.on_download))
            self.profiles[role] = profile
        profile = self.profiles[role]
        if not page or page.is_closed():
            page = self.tabs[action, key] = profile.new_page()
        self.pages[action] = page
        if role in self.room["cookies"]:
            self.set_cookie(profile, self.room["cookies"].pop(role))
        for attempt in range(2):
            response = page.goto(url, wait_until="domcontentloaded")
            if response and response.ok:
                if role == "student":
                    page.locator('form input[name="student_key"], [data-testid="practice-open"]').first.wait_for()
                if not page.locator('form input[name="password"]').first.is_visible():
                    if action == "class-results":
                        section = page.locator("#case-insights")
                        if section.count():
                            section.evaluate("node => node.scrollIntoView({block:'start'})")
                    if role == "student":
                        # Leave optional consent unanswered for this temporary student.
                        later = page.get_by_role("button", name="나중에 선택하고 닫기")
                        if later.is_visible():
                            later.click()
                    page.bring_to_front()
                    return
            if attempt == 0:
                self.set_cookie(profile, self.room["login"][role]())
        raise TrialError("모의 수업에 다시 로그인하지 못했습니다. 시연을 종료하고 다시 시작하세요.")

    def example(self, sample):
        """Fill one reviewed example in its own editor. Never run or submit code."""
        assignment = self.picker.require(sample)
        cafe = self.picker.cafe
        code = self.display[sample]
        self.open_role("student")
        page = self.pages["student"]
        score = page.locator(f'article[data-score-assignment="{assignment}"]')
        if score.is_visible():
            back = score.get_by_text("과제로 돌아가기", exact=True)
            if not back.is_visible():
                back = page.locator("[data-parent-link]")
            back.click()
        task = page.locator(f'article[data-assignment="{assignment}"]')
        editor = task.get_by_test_id("practice-editor-code")
        if not editor.is_visible():
            task.get_by_test_id("practice-open").click()
            editor.wait_for(state="visible")
        if not task.count() or not editor.is_editable():
            raise TrialError("선택한 과제의 실습 편집기를 열어 주세요.")
        if cafe:
            if self.resolve_cafe(assignment) != cafe or code != cafe[sample]:
                self.refresh()
                raise TrialError("실습 자료나 공개 설정이 바뀌었습니다. 과제를 다시 확인하세요.")
            replaceable = (cafe["starter"], cafe["partial"], cafe["solution"])
        else:
            replaceable = (self.room["starter"], *self.room["samples"].values())
        # No programmatic clipboard writes. Only the requested example enters the
        # temporary student profile. Do not replace even one unsaved edit.
        before = editor.input_value()
        if ((before not in replaceable and self._last_example != (page, assignment, before))
                or not editor.evaluate("""(el, [before, code]) => {
                    if (!el.isConnected || el.disabled || el.readOnly || el.value !== before) return false;
                    const setValue = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
                    setValue.call(el, code);
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    return true;
                }""", [before, code])):
            raise TrialError("직접 작성한 코드를 유지했습니다. ‘교수자용 코드 확인 · 직접 복사’에서 예시를 확인하세요.")
        self._last_example = (page, assignment, code)
        editor.focus()

    def set_cookie(self, profile, cookie):
        key, value = cookie.split("=", 1)
        profile.add_cookies([dict(name=key, value=value, url=self.room["origin"] + "/",
                                  secure=True, httpOnly=True, sameSite="Lax")])

    def step(self):
        # Pump browser events without timers in an inactive Chrome window.
        alive = [p for role, profile in self.profiles.items() if role != "board"
                 for p in profile.pages if not p.is_closed()]
        if not alive:
            raise WindowsClosed()
        try:
            alive[0].wait_for_timeout(120)
        except Exception:
            if not alive[0].is_closed() and self.browser.is_connected():
                raise
            return True
        while not self.commands.empty():
            command = self.commands.get_nowait()
            target = None
            if isinstance(command, tuple) and command[0] in (*RECEIPT_ACTIONS, *CLASS_ACTIONS, *EXAMPLES):
                command, target = command
            if command == "finish":
                self.update(stage="closing")
                return False
            if command == "review-exit":
                # The native menu and the web button share the live draft
                # warning, cancel-first focus and revision check before deletion.
                self.refresh()
                self.open_guide()
                if self.guide.url == self.guide_url and self.guide.evaluate(
                        "() => { confirmEnd(true); return !document.getElementById('ending').hidden; }"):
                    report("EXIT_REVIEW")
            elif command in ("show", "show-guide"):
                self.refresh()
                self.open_guide()
            elif command == "refresh-guide":
                self.update(**self.display)
            elif command == "refresh":
                self.refresh(announce=True)
            elif command == "board":
                try:
                    self.open_board()
                    self.update(message="")
                except Exception:
                    self.update(message="수업용 실험판을 열지 못했습니다. 창을 닫고 다시 열어 주세요.")
                    self.open_guide()
            elif command in ("student", "teacher", "downloads", *COURSE_TOOLS,
                             *EXAMPLES, *RECEIPT_ACTIONS, *CLASS_ACTIONS):
                try:
                    if command not in COURSE_TOOLS:
                        self.refresh()
                        if self.catalog_error:
                            raise TrialError(self.catalog_error)
                        self.picker.require(command)
                        if command in EXAMPLES and target != (self.picker.selected_id, self.display[command], self.display["attempts"]):
                            raise TrialError("실습 예시가 바뀌었습니다. 안내를 확인하고 다시 선택하세요.")
                        if command in RECEIPT_ACTIONS and target != (self.picker.selected_id, self.picker.reviews[command]):
                            raise TrialError("과제나 제출 기록이 바뀌었습니다. 최신 결과를 확인하고 다시 선택하세요.")
                        if command in CLASS_ACTIONS and target != (self.picker.selected_id, self.class_target(command)):
                            raise TrialError("과제 또는 설명할 항목이 바뀌었습니다. 분반 현황을 다시 확인하세요.")
                    if command == "class-start":
                        self.room["cohort"].start()
                        self.refresh()
                        continue
                    if command in self.room["samples"]:
                        self.example(command)
                    else:
                        self.open_role(command)
                    self.update(message="")
                except TrialError as exc:
                    self.update(message=str(exc))
                    self.open_guide()
                except Exception:
                    self.update(message="창을 열지 못했습니다. 해당 창을 닫고 다시 열어 주세요.")
                    self.open_guide()
            elif isinstance(command, tuple):
                status, name = command
                if status == "recovery":
                    if not self.guide or self.guide.is_closed() or self.guide.url != self.guide_url:
                        self.recovery.detach()
                    else:
                        self.recovery.run(self, name)
                    self.refresh()
                    continue
                if status == "settlement":
                    if self.guide and not self.guide.is_closed() and self.guide.url == self.guide_url:
                        self.update(settlement=save_results(self, name))
                    continue
                if status == "term":
                    result = self.term.run(name, self, export_stream)
                    self.refresh()
                    self.update(term=result)
                    continue
                if status == "review":
                    self.review_command(name)
                    continue
                if status == "finish-guide":
                    self.refresh()
                    current = self.exit_warning()
                    if current != name and any(current):
                        self.update(message="과제 또는 보관 상태가 바뀌었습니다. 보관할 내용이 있는지 다시 확인하세요.")
                        self.open_guide()
                        continue
                    self.update(stage="closing")
                    return False
                if status in ("editDraft", "saveDraft"):
                    self.draft_command(status, name)
                    continue
                if status == "select":
                    self.refresh(select=name)
                    continue
                if status == "saved":
                    self.update(message=f"다운로드 → {self.downloads.name}에 {name} 저장 완료")
                else:
                    self.update(message="파일을 저장하지 못했습니다. 다운로드 폴더 권한과 여유 공간을 확인하세요.")
                self.open_guide()
        waiting = self.display["grading"] or self.display.get("cohortStage") in ("running", "partial")
        if time.monotonic() - self.last_check >= (1.0 if waiting else 3.0):
            self.refresh()
        return True


class WindowsClosed(Exception):
    """Losing the last page does not authorize deletion of a live class."""


@contextmanager
def windows(room, commands, downloads, *, headless=False, session=None, recovery_folder=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as engine:
        # Pin only this disposable listener's public key in this Chrome process.
        args = ["--ignore-certificate-errors-spki-list=" + room["pin"], "--window-size=1260,860"]
        with engine.chromium.launch(channel="chrome", args=args, headless=headless, chromium_sandbox=True,
                                    handle_sigterm=False, handle_sigint=False, handle_sighup=False) as browser:
            if session is None:
                if headless and recovery_folder is None:
                    recovery_folder = Path(room["temporary"][-1]).resolve() / "Recovery"
                session = Portals(browser, room, commands, downloads, recovery_folder=recovery_folder)
            else:
                session.connect(browser, resume=True)
            yield session


def wait_for_reopen(commands, paused, failed):
    """Only the launcher can reopen. Expire even across Mac sleep or a clock rollback."""
    start, wall = paused
    event = "RESUME_FAILED" if failed else "PAUSED"
    next_notice = 0
    while True:
        elapsed = max(time.monotonic() - start, time.time() - wall)
        remaining = 300 - elapsed
        if remaining <= 0:
            return False
        if elapsed >= next_notice:
            report(f"{event} {300 - int(elapsed)}")
            next_notice = elapsed + 15
        try:
            command = commands.get(timeout=min(remaining, 1))
        except queue.Empty:
            continue
        if command == "finish":
            return False
        if command == "show" and max(time.monotonic() - start, time.time() - wall) < 300:
            return True


def run_portals(room, commands, downloads, *, headless=False):
    """One disposable server can outlive a lost Chrome session, never its parent."""
    from playwright.sync_api import Error as BrowserError
    session = paused = None
    while True:
        try:
            with windows(room, commands, downloads, headless=headless, session=session) as ui:
                session, paused = ui, None
                report("READY")
                while ui.browser.is_connected():
                    if not ui.step():
                        return
        except (WindowsClosed, BrowserError):
            if session is None:
                raise
        if session.display.get("stage") == "closing":
            return
        session.detach()
        # Never replay a queued web action, file approval or stale Dock
        # activation in a new Chrome window. Parent EOF always wins.
        while not commands.empty():
            if commands.get_nowait() == "finish":
                return
        failed = paused is not None
        if not failed:
            paused = (time.monotonic(), time.time())
        if not wait_for_reopen(commands, paused, failed):
            return
        report("REOPENING")


def offline_page(source):
    """An independent, student-only fallback. Do not import an unverified server."""
    from io import BytesIO
    from zipfile import BadZipFile, ZipFile
    # Same R10.48 public template pins as autograde.python_lab_browser. The
    # server, its environment and the Next.js build may all be unavailable.
    path = source / "release/Autograde-Python-Lab.zip"
    name = "Autograde-Python-Lab.html"
    try:
        if path.resolve() != path or not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            raw = stream.read((8 << 20) + 1)
        if sha256(raw).hexdigest() != "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6":
            raise ValueError
        with ZipFile(BytesIO(raw)) as archive:
            if archive.namelist() != [name] or not 0 < archive.getinfo(name).file_size <= 24 << 20:
                raise ValueError
            page = archive.read(name)
        if sha256(page).hexdigest() != "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c":
            raise ValueError
        return page
    except (BadZipFile, OSError, ValueError, RuntimeError) as exc:
        raise StartupError("practice_files", "오프라인 실습 파일을 확인하지 못했습니다. 같은 버전의 원본으로 다시 설치하세요.") from exc


@contextmanager
def offline_window(source, downloads, *, headless=False):
    from playwright.sync_api import sync_playwright
    data = offline_page(source)
    with tempfile.TemporaryDirectory(prefix="autograde-practice-") as work, sync_playwright() as engine:
        lesson = Path(work).resolve() / "Autograde-Python-Lab.html"
        lesson.write_bytes(data)
        url = lesson.as_uri()
        with engine.chromium.launch(channel="chrome", headless=headless, chromium_sandbox=True,
                                    args=["--window-size=1260,860"], handle_sigterm=False,
                                    handle_sigint=False, handle_sighup=False) as browser:
            context = browser.new_context(no_viewport=True, locale="ko-KR", offline=True,
                                          service_workers="block", accept_downloads=True)
            context.route("**/*", lambda r: r.continue_() if r.request.url == url else r.abort())
            page = context.new_page()

            def download(item):
                try:
                    if item.suggested_filename != "main.py":
                        raise ValueError
                    file = export_file(item, downloads)
                    message = f"파일 저장 완료 · 다운로드 → {downloads.name} → {file.name}"
                except Exception:
                    message = "파일을 저장하지 못했습니다. 다운로드 폴더의 권한과 여유 공간을 확인하세요."
                if not page.is_closed():
                    page.locator("#status").evaluate("(node, message) => { node.textContent = message }", message)

            page.on("download", download)
            page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            page.locator("#source").wait_for(state="visible", timeout=15_000)
            page.evaluate("document.title = '오프라인 실습 · 성적 미반영 | Autograde'")
            yield page


def run_offline(source, downloads, commands):
    report("PROGRESS 오프라인 연습 문제 4개를 확인합니다. 공식 제출과 성적 기록은 꺼져 있습니다.")
    with offline_window(source, downloads) as page:
        report("PRACTICE")
        while not page.is_closed():
            try:
                page.wait_for_timeout(150)
                while not commands.empty():
                    if commands.get_nowait() == "finish":
                        return
                    page.bring_to_front()
            except Exception:
                if not page.is_closed():
                    raise


def command_reader(commands):
    # The parent owns this pipe. EOF, including an unexpected parent exit, ends the class.
    # A failed preflight can exit with the parent pipe still open. Do not hold
    # the interpreter's buffered stdin lock while a daemon waits for the parent.
    try:
        with os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False) as pipe:
            while line := pipe.readline(64):
                if line.strip() == b"finish":
                    return
                if line.strip() in (b"show", b"show-guide", b"review-exit"):
                    commands.put(line.strip().decode("ascii"))
    finally:
        commands.put("finish")


def main(*, offline=False):
    os.umask(0o077)
    os.environ["NEXT_TELEMETRY_DISABLED"] = "1"
    source = RESOURCES.parents[2] / ".runtime/Autograde-Institution-Python/source"
    commands = queue.SimpleQueue()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: commands.put("finish"))
    threading.Thread(target=command_reader, args=(commands,), daemon=True).start()
    failure = "시연 폴더와 이 Mac의 Python 실행 환경을 확인하세요."
    try:
        report("PROGRESS 이 Mac의 Chrome과 Python 실행 도구를 확인합니다.")
        browser_check()
        downloads = Path.home() / "Downloads" / ("Autograde-" + secrets.token_hex(4))
        if offline:
            failure = "오프라인 실습 창을 열지 못했습니다. Google Chrome의 실행 권한을 확인하세요."
            run_offline(source, downloads, commands)
            report("STOPPED")
            return 0
        report("PROGRESS 시연 서버 원본과 웹 실행 파일을 확인합니다.")
        verify_source(source)
        verify_web(source)
        sys.path[:0] = [str(source / path) for path in ("src", "scripts", "tests/isolated")]
        report("PROGRESS Node.js와 Nginx 실행 상태를 확인합니다.")
        check_tools()
        report("PROGRESS Docker Desktop과 Python 채점 이미지를 확인합니다.")
        docker_check()
        failure = "임시 수업을 준비하지 못했습니다. Nginx와 Node.js 설치, Docker 실행 상태를 확인하세요."
        report("PROGRESS 이 Mac에서만 열리는 교수자 포털과 학생 포털을 준비합니다.")
        with running_class(source) as room:
            failure = "Chrome을 열 수 없습니다. Google Chrome 설치와 실행 권한을 확인하세요."
            run_portals(room, commands, downloads)
        report("STOPPED")
        return 0
    except StartupError as exc:
        report("ISSUE " + exc.issue)
        failure = str(exc)
    except TrialError as exc:
        failure = str(exc)
    except Exception:
        # Do not send tracebacks, auth data or local filenames to the launcher.
        pass
    report("ERROR " + failure)
    return 1


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--offline"]):
        raise SystemExit(2)
    raise SystemExit(main(offline=bool(sys.argv[1:])))
