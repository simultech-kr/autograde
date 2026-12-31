"""Single-user local rehearsal console. Never mounted on an institution server."""
from __future__ import annotations

from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import secrets
import select
import subprocess
import sys
import threading
import webbrowser
from xml.parsers.expat import ExpatError

from autograde import instructor_assignment_handoff, instructor_case_insights
from autograde.assignment_choice import add_choice_contexts, display_title, due_label
from autograde.instructor_assignment_handoff import student_assignment_url
from autograde.platform_state import utc_iso

HERE = Path(__file__).resolve().parent
ORIGIN = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{3,4})")
COHORT = ("990001", "990002", "990003")
MAX_SOURCE = 512 * 1024


class Practice:
    """One synthetic learner's in-memory editor, scoped to an immutable release."""

    def __init__(self, client):
        self.client = client
        self.attempt = secrets.token_hex(24)
        self.latest = self.receipt = self.digest = self.pending = None
        self.source = client.starter["source"]
        self.rubric = None

    def submit(self, source):
        # Keep both the key and the exact source until the API acknowledges it.
        # A transport failure must not turn a retry into a second submission.
        self.pending = source
        try:
            self.receipt, self.digest = self.client.submit(source, self.attempt)
        except (ValueError, RuntimeError) as exc:
            if isinstance(exc, ValueError) or 400 <= getattr(exc, "status", 0) < 500:
                self.pending = None
            raise
        self.source = source.decode("utf-8")
        self.pending = self.rubric = None
        self.latest = self.receipt
        self.attempt = secrets.token_hex(24)

    def observe(self, row, state):
        latest = row.latest_submission_id if row.submission_count else None
        if latest != self.latest:
            # An IDE submission invalidates the form in every open tab. An
            # unacknowledged POST may already have committed, so reconcile
            # against the learner's result and digest without posting again.
            if self.pending is not None:
                request = state.get_bundle_submission(latest) if latest else None
                if (request and request.idempotency_key == self.attempt
                        and request.source_digest == self.client.pending_digest):
                    self.digest, self.receipt = request.source_digest, latest
                    self.source = self.pending.decode("utf-8")
                self.pending = None
            self.latest = latest
            self.attempt = secrets.token_hex(24)
            self.rubric = None
        current = bool(self.pending is None and latest and latest == self.receipt)
        published = bool(current and row.latest_published_at and row.latest_state
                         and row.latest_state.value == "published")
        if published and self.rubric is None:
            try:
                result = self.client.result(latest, self.digest)
            except (OSError, RuntimeError):
                result = None  # Leave the editor available. Retry only the read.
            if result and result["score"] == row.latest_score:
                self.rubric = {
                    name: {key: check[key] for key in ("title", "status", "score", "max_score", "feedback", "hint", "line")
                           if key in check}
                    for name, check in result["rubric"].items()
                }
        return dict(attempt=self.attempt, pending=self.pending is not None,
                    current=current, rubric=list(self.rubric.values()) if published and self.rubric is not None else None)

    def contents(self):
        return dict(readme=self.client.starter["readme"],
                    source=self.source if self.pending is None else self.pending.decode("utf-8"))


def check_mac_ide_os(info, manifest):
    # Running the bundled Node executable directly bypasses Launch Services.
    # Check both declarations before launching it, even from the command line.
    def parts(raw):
        if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){0,2}", raw):
            raise ValueError("학생 IDE의 macOS 요구 사양을 확인할 수 없습니다. 브라우저 제출을 선택하세요.")
        values = tuple(map(int, raw.split(".")))
        return values + (0,) * (3 - len(values))

    required = max((13, 5, 0), parts(info.get("LSMinimumSystemVersion", "13.5")),
                   parts(manifest.get("minimumMacOS", "13.5")))
    if parts(platform.mac_ver()[0]) < required:
        version = ".".join(map(str, required if required[-1] else required[:2]))
        raise ValueError(f"학생 IDE는 macOS {version} 이상에서 열립니다. 브라우저 제출을 선택하세요.")


class DemoSeat:
    """Launch only the local app explicitly selected before the server starts."""

    def __init__(self, app):
        self.process = None
        self.started = threading.Event()
        self.interrupted = threading.Event()
        self.observed = threading.Event()
        self.finalized = False
        self.app = None
        if app:
            self.app = Path(app).resolve(strict=True)
            self._verify()

    def _verify(self):
        if sys.platform != "darwin" or self.app.suffix != ".app":
            raise ValueError("Mac용 Autograde IDE.app을 선택하세요.")
        contents = self.app / "Contents"
        resources = contents / "Resources"
        try:
            info = plistlib.loads((contents / "Info.plist").read_bytes())
            manifest = json.loads((resources / "autograde/bundle.json").read_text(encoding="utf-8"))
            if not isinstance(info, dict) or not isinstance(manifest, dict):
                raise ValueError()
        except (OSError, ValueError, plistlib.InvalidFileException, ExpatError, RecursionError) as exc:
            raise ValueError("앱 정보를 읽을 수 없습니다. Autograde IDE.app 전체를 선택하세요.") from exc
        version = manifest.get("extensionVersion", "")
        if (info.get("CFBundleIdentifier") != "info.cbchoi.autograde.launcher"
                or manifest.get("node") != "runtime/bin/node"
                or not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", version)
                or tuple(map(int, version.split("."))) < (0, 5, 28)):
            raise ValueError("Autograde IDE 0.5.28 이상을 선택하세요.")
        check_mac_ide_os(info, manifest)
        for name in ("runtime/bin/node", "autograde/mac-launcher.mjs"):
            target = resources / name
            if not target.is_file() or target.resolve() != target:
                raise ValueError("앱의 실행 파일을 확인할 수 없습니다. 앱 전체를 다시 설치하세요.")
        try:
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--deep", str(self.app)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=60)
        except subprocess.SubprocessError as exc:
            raise ValueError("앱 파일이 변경됐거나 서명 검증에 실패했습니다. 배포본을 확인하세요.") from exc
        return resources

    @property
    def status(self):
        if not self.app:
            return "manual"
        if self.process is None:
            return "ready"
        code = self.process.poll()
        if code is None:
            return "running" if self.started.is_set() else "starting"
        if code in (0, 32) and not self.observed.wait(0.25):
            return "failed"
        if code == 32 and self.interrupted.is_set():
            # Only the private supervisor can certify cleanup after a crash.
            # Retain the warning until the instructor explicitly ends the class.
            return "cleaned" if self.finalized else "interrupted"
        return "cleaned" if code == 0 and self.started.is_set() and not self.interrupted.is_set() else "failed"

    def start(self, web, api):
        if not self.app or self.status in ("running", "starting"):
            raise ValueError("현재 IDE를 시작할 수 없습니다.")
        resources = self._verify()
        env = {key: os.environ[key] for key in ("HOME", "TMPDIR", "USER", "LOGNAME", "LANG") if key in os.environ}
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        process = subprocess.Popen(
            [resources / "runtime/bin/node", HERE / "ide/demo-macos-seat.mjs", resources, web, api],
            cwd=resources, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )
        self.process = process
        self.finalized = False
        self.started = started = threading.Event()
        self.interrupted = interrupted = threading.Event()
        self.observed = observed = threading.Event()

        def observe():
            try:
                with process.stdout:
                    if process.stdout.readline(32) == b"started\n":
                        started.set()
                        if process.stdout.readline(32) == b"interrupted-cleaned\n":
                            interrupted.set()
            finally:
                observed.set()
        threading.Thread(target=observe, daemon=True).start()

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=20)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("시연용 IDE 종료를 확인하지 못했습니다. IDE에서 직접 종료하세요.") from exc
        if self.status == "failed":
            print("시연용 IDE를 열지 못했거나 정리를 확인하지 못했습니다. 앱 버전과 이전 실행을 확인하세요.", file=sys.stderr)
        elif self.status == "interrupted":
            self.finalized = True


class Lesson:
    def __init__(self, demo, assignment, claim, seat, submit_example, student_work=None, *, guided=True):
        web, api, key, teacher, pins, admin, _ = demo
        urls = (web.public_base_url, api.public_base_url)
        if (len(set(urls)) != 2 or not all(ORIGIN.fullmatch(url) and
                1024 <= int(ORIGIN.fullmatch(url)[1]) <= 65535 for url in urls)
                or not admin.paths.root.parent.name.startswith("autograde-python-demo-")
                or set(pins) != set(COHORT) or not re.fullmatch(r"py101-[a-z0-9-]+", key)
                or admin.state.get_bundle_assignment(assignment).course_key != key):
            raise ValueError("이 실행기는 로컬 Python 시연 수업에서만 사용할 수 있습니다.")
        self.web, self.api, self.course = web, api, key
        self.assignment, self.state, self.seat = assignment, admin.state, seat
        # The default selection is also the bookmark for file-based labs, but
        # only the bicycle demo may ever expose its prewritten answer routes.
        self.guided_assignment = assignment if guided else None
        self.teacher, self.pin, self.claim = teacher, pins["990003"], claim
        self.submit_example = lambda variant: submit_example(demo, assignment, variant)
        self.make_client = (lambda key: student_work(demo, key)) if student_work else None
        self.editors = {}
        # The guided buttons and free-form editor share a single learner.
        # Switching to editing is deliberate and applies to all open tabs.
        self.guided_editing = False
        self.feedback = None
        self.feedback_submission = None
        # Local to this process. Polling from an older tab must not move the
        # bookmark, and reopening a tab must never replay the last command.
        self.bookmark = assignment
        self.steps = {}
        self.lock = threading.Lock()
        self.ended = threading.Event()

    def _choices(self):
        # Only active releases in this synthetic course may be addressed. Do
        # not return paths, instructor tests, reference code or private hints.
        now = utc_iso()
        choices = []
        for item in self.state.list_operator_bundle_assignments(
                course_key=self.course, ready_only=True, active_only=True):
            if item.course_key != self.course or item.environment_package != "python-3.12":
                continue
            availability = ("시작 전" if item.opens_at and now < item.opens_at else
                            "마감" if item.due_at and now >= item.due_at else "수령 가능")
            choices.append(dict(assignment_id=item.assignment_id, title=item.title, due_at=item.due_at,
                                deadline=due_label(item.due_at), maximum=item.max_score,
                                availability=availability, guided=item.assignment_id == self.guided_assignment,
                                sample=item.assignment_id == self.assignment))
        with self.state._connection() as db:
            add_choice_contexts(choices, db, self.course)
        for choice in choices:
            if context := choice.get("title_context"):
                choice["heading"] = display_title(choice["title"], context, include_due=False)
        return sorted(choices, key=lambda x: (not x["guided"], x["title"].casefold(), x["assignment_id"]))

    def _teaching_options(self, assignment):
        """Link only to available lessons. The instructor route rechecks access."""
        if (not hasattr(instructor_case_insights, "lesson_content")
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", assignment)):
            return None, False
        with self.state._connection() as db:
            db.execute("BEGIN")
            projection = instructor_case_insights.read_case_insights(db, self.course, assignment)
        if not projection or not projection.public["total"]:
            return None, False
        focus = instructor_case_insights.teaching_focus(
            projection.public["cases"], projection.public.get("precheck_failed", 0))
        index = focus["index"] if focus else None
        valid_index = index if type(index) is int and 1 <= index <= 50 else None
        return valid_index, instructor_case_insights.can_teach_precheck(projection.public)

    def _instruction_revision(self, assignment):
        # Only the version is read locally. Fetch the text with the accepted
        # student's API credentials, never from instructor drafts or history.
        with self.state._connection() as db:
            return db.execute(
                "SELECT COALESCE(MAX(d.revision), 0) FROM assignment_document_revisions d "
                "JOIN bundle_assignment_releases a ON a.assignment_id=d.assignment_id "
                "WHERE a.course_key=? AND a.assignment_id=?", (self.course, assignment),
            ).fetchone()[0]

    def status(self, assignment=None, *, opening_editor=False):
        assignment = self.assignment if assignment is None else assignment
        with self.state.request_connections():
            choices = self._choices()
            selected = next((c for c in choices if c["assignment_id"] == assignment), None)
            if selected is None:
                # A second tab can hide the release during a rehearsal. Never
                # replace its scores or its claim with the guided example.
                return dict(choices=choices, assignment=None, students=[], seat=self.seat.status,
                            course=f"{self.web.public_base_url}/courses/{self.course}")
            rows = sorted(self.state.list_bundle_dashboard_rows(course_key=self.course, assignment_id=assignment),
                          key=lambda row: row.student_key)
            if {row.student_key for row in rows} != set(COHORT):
                raise ValueError("시연 명단이 변경되었습니다. 임시 수업을 다시 시작하세요.")
            students = []
            for row in rows:
                best = (self.state.get_bundle_previous_best(row.latest_submission_id)
                        if row.submission_count > 1 else None)
                students.append(dict(student=row.student_key, submitted=row.submission_count,
                                     downloaded=bool(row.download_count), accepted=bool(row.acceptance_count),
                                     state=row.latest_state.value if row.latest_state else None,
                                     score=row.latest_score if (row.latest_published_at and row.latest_state
                                                                and row.latest_state.value == "published") else None,
                                     previous=best["score"] if best else None))
            teaching_index, precheck = None, False
            if selected["availability"] != "시작 전" and any(row.latest_published_at for row in rows):
                teaching_index, precheck = self._teaching_options(assignment)
            practice = (instructor_assignment_handoff.practice_content(self.state, self.course, assignment)
                        if selected["availability"] == "수령 가능" else None)
        browser = self.seat.status == "manual" and self.make_client is not None
        guided = selected["guided"]
        editor = self.editors.get(assignment) if browser else None
        observed = editor.observe(rows[-1], self.state) if editor else None
        pending = bool(observed and observed["pending"])
        # A prefilled answer can be edited only when the receipt belongs to
        # this browser. Never seed a new edit from an unrelated IDE submission.
        me = students[-1]
        can_edit_guided = bool(browser and guided and not self.guided_editing
                               and selected["availability"] == "수령 가능" and not pending
                               and (not me["submitted"] or
                                    (observed and observed["current"] and me["state"] == "published")))
        editable = browser and (not guided or self.guided_editing or (opening_editor and can_edit_guided))
        if editable and editor and selected["availability"] == "수령 가능":
            try:
                editor.client.refresh_instructions(self._instruction_revision(assignment))
            except (HTTPException, OSError, RuntimeError, ValueError):
                # A stale explanation must not hide receipts or destroy edits.
                observed["instructions_pending"] = True
            observed["revision"] = editor.client.revision
            if editor.client.revision:
                observed["correction"] = editor.client.starter["readme"]
        feedback = None
        if guided and self.seat.status == "manual" and not editable and me["score"] == 60 and not pending:
            if editor and observed["current"] and observed["rubric"]:
                feedback = editor.rubric.get("case_3", {}).get("hint")
            elif self.feedback_submission and self.feedback_submission == rows[-1].latest_submission_id:
                feedback = self.feedback
        # Expose a receipt only for the active synthetic student. A timeout
        # before acknowledgement must never borrow the previous receipt.
        receipt = None
        if students[-1]["submitted"] and not pending:
            receipt = dict(number=rows[-1].latest_submission_id, received_at=rows[-1].latest_received_at)
        return dict(students=students, seat=self.seat.status, editable=editable, teaching_index=teaching_index,
                    precheck_lesson=precheck,
                    can_edit_guided=can_edit_guided and not editable,
                    guided_resubmit=bool(guided and not editable and self.seat.status == "manual"
                                         and me["submitted"] == 1 and me["score"] == 60
                                         and (not self.make_client or can_edit_guided or pending)),
                    practice_count=len(practice[1]) if practice else 0,
                    work=observed if editable else None, receipt=receipt, pending=pending,
                    course=f"{self.web.public_base_url}/courses/{self.course}",
                    student_url=student_assignment_url(self.web.public_base_url, self.course, assignment),
                    choices=choices, assignment=assignment, selected=selected, api=self.api.public_base_url,
                    feedback=feedback)

    def practice(self, action, assignment, attempt, source):
        if not assignment or not self.make_client or self.seat.status != "manual":
            return 404, {}
        opening = action == "/open-work"
        data = self.status(assignment, opening_editor=opening)
        if (not data["assignment"] or not data["editable"]
                or data["selected"]["availability"] != "수령 가능"):
            return 409, {}
        editor = self.editors.get(assignment)
        if opening:
            if not editor:
                try:
                    editor = self.editors[assignment] = Practice(self.make_client(assignment))
                except ValueError:
                    return 422, {}
                data = self.status(assignment, opening_editor=True)
                if (not data["assignment"] or not data["editable"]
                        or data["selected"]["availability"] != "수령 가능"):
                    return 409, {}
            response = dict(data, starter=editor.contents())
            if assignment == self.guided_assignment:
                self.guided_editing = True
            return 200, response
        if (not editor or not attempt or not secrets.compare_digest(attempt, editor.attempt)
                or data["students"][-1]["state"] in ("received", "accepted", "queued", "running")
                or editor.pending is not None and editor.pending != source):
            return 409, {}
        if not source or len(source) > MAX_SOURCE or b"\x00" in source or not source.decode("utf-8").strip():
            return 400, {}
        editor.submit(source)
        return 200, self.status(assignment)

    def invoke(self, action, assignment=None, *, step=None, attempt=None, source=None):
        # A submission may take minutes. Don't accumulate waiting request
        # threads while a re-opened tab polls for its result.
        if action in ("/status", "/position") and self.lock.locked():
            return 423, {}
        if action == "/position" and (not assignment or step not in ("select", "0", "1", "2")):
            return 400, {}
        if action != "/position" and step is not None:
            return 400, {}
        restore = assignment is None
        assignment = self.assignment if assignment is None else assignment
        with self.lock:
            if self.ended.is_set():
                return 410, {}
            if action in ("/open-work", "/submit-code"):
                return self.practice(action, None if restore else assignment, attempt, source)
            if action in ("/status", "/position"):
                if restore:
                    assignment = self.bookmark
                data = self.status(assignment)
                if action == "/position" and data["assignment"]:
                    self.bookmark = assignment
                    if step != "select":
                        self.steps[assignment] = int(step)
                return 200, dict(data, step=self.steps.get(assignment, 0))
            if action == "/teacher":
                return 200, {"value": self.teacher}
            if action == "/pin":
                return 200, {"value": self.pin}
            if action in ("/claim", "/partial", "/solution", "/submit-partial", "/submit-solution"):
                if action != "/claim" and assignment != self.guided_assignment:
                    return 404, {}
                status = self.status(assignment)
                if not status["assignment"] or status["selected"]["availability"] != "수령 가능":
                    return 409, {}
            if action == "/claim":
                return 200, {"value": self.claim(self.web, self.course, "990003", self.pin, assignment)}
            if action in ("/partial", "/solution"):
                source = files("autograde").joinpath("workshops/python_bicycle/instructor", action[1:] + ".py")
                return 200, {"value": source.read_text(encoding="utf-8")}
            if action in ("/submit-partial", "/submit-solution") and self.seat.status == "manual":
                if self.guided_editing:
                    return 409, {}
                row = status["students"][-1]
                if not ((action == "/submit-partial" and row["submitted"] == 0)
                        or (action == "/submit-solution" and row["submitted"] == 1 and row["score"] == 60)):
                    return 409, {}
                variant = action.removeprefix("/submit-")
                if self.make_client:
                    # Start.command uses the same receipt-only, idempotent
                    # client as authored lessons. Release the lesson lock
                    # before grading so reopening a tab can read progress.
                    editor = self.editors.get(assignment)
                    if row["submitted"] and (not editor or editor.receipt != editor.latest):
                        # An IDE answer with the same score is not our guided sample.
                        return 409, {}
                    if not editor:
                        editor = self.editors[assignment] = Practice(self.make_client(assignment))
                    source = files("autograde").joinpath("workshops/python_bicycle/instructor", variant + ".py")
                    answer = source.read_bytes()
                    if editor.pending is not None and editor.pending != answer:
                        return 409, {}
                    editor.submit(answer)
                    return 200, self.status()
                result = self.submit_example(variant)
                self.feedback_submission = result["submission_id"]
                self.feedback = result["rubric"]["case_3"].get("hint") if result["score"] < 100 else None
                return 200, self.status()
            if action == "/launch" and self.seat.status != "manual":
                if self.seat.status in ("starting", "running"):
                    return 409, {}
                self.seat.start(self.web.public_base_url, self.api.public_base_url)
                return 200, {"seat": self.seat.status}
            if action == "/finish":
                if self.seat.status in ("starting", "running"):
                    return 409, {}
                self.ended.set()
                return 200, {}
            return 404, {}


class ConsoleHandler(BaseHTTPRequestHandler):
    """Only a pinned origin + the random, per-run tab key can issue a command."""

    def log_message(self, *args):
        pass

    def reply(self, status, content=None, *, nonce=None):
        html = nonce is not None
        data = content if html else json.dumps(content or {}, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if html else "application/json") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        policy = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        if html:
            policy += f"; connect-src 'self'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'"
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(data)

    def allowed_host(self):
        return self.headers.get_all("Host") == [self.server.host]

    def do_GET(self):
        if self.path != "/" or not self.allowed_host():
            return self.reply(404)
        nonce = secrets.token_hex(18)
        return self.reply(200, self.server.page.replace(b"__NONCE__", nonce.encode()), nonce=nonce)

    def do_POST(self):
        keys = self.headers.get_all("X-Lesson-Key", [])
        if (not self.allowed_host() or self.headers.get_all("Origin") != [self.server.origin]
                or "Transfer-Encoding" in self.headers
                or len(keys) != 1 or not secrets.compare_digest(keys[0].encode(), self.server.key)):
            return self.reply(403)
        lengths = self.headers.get_all("Content-Length", [])
        attempts = self.headers.get_all("X-Lesson-Attempt", [])
        writing = self.path == "/submit-code"
        if not writing and (lengths != ["0"] or attempts):
            return self.reply(403)
        selected = self.headers.get_all("X-Lesson-Assignment", [])
        if selected and (len(selected) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", selected[0])):
            return self.reply(400)
        steps = self.headers.get_all("X-Lesson-Step", [])
        if len(steps) > 1:
            return self.reply(400)
        source = None
        if writing:
            if (not selected or steps or len(attempts) != 1 or not re.fullmatch("[0-9a-f]{48}", attempts[0])
                    or len(lengths) != 1 or not re.fullmatch("[1-9][0-9]{0,8}", lengths[0])
                    or self.headers.get_all("Content-Type") != ["text/plain;charset=UTF-8"]):
                return self.reply(400)
            length = int(lengths[0])
            if length > MAX_SOURCE:
                return self.reply(413)
            source = self.rfile.read(length)
            if len(source) != length:
                return self.reply(400)
        try:
            status, data = self.server.lesson.invoke(self.path, *selected, step=steps[0] if steps else None,
                                                     attempt=attempts[0] if attempts else None, source=source)
        except UnicodeDecodeError:
            return self.reply(400)
        except Exception:
            return self.reply(503)
        # Each tab can be on a different revision. Omit unchanged public text
        # on repeated status polls. Opening already includes the full README.
        work = data.get("work") if isinstance(data, dict) else None
        if work and (self.path == "/open-work" or
                     self.headers.get_all("X-Lesson-Revision") == [str(work.get("revision"))]):
            work.pop("correction", None)
        self.reply(status, data)


class ConsoleServer(ThreadingHTTPServer):
    daemon_threads = False

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(4)
        return client, address

    def handle_error(self, request, client_address):
        # Browser closed a tab. Never log request headers or synthetic credentials.
        pass


@contextmanager
def console(lesson):
    with ConsoleServer(("127.0.0.1", 0), ConsoleHandler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.origin = "http://" + server.host
        server.key = secrets.token_urlsafe(32).encode()
        server.page = (HERE / "python_demo_console.html").read_bytes()
        server.lesson = lesson
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.origin + "/#" + server.key.decode()
        finally:
            server.shutdown()
            thread.join()
            with lesson.lock:
                lesson.ended.set()
                for editor in lesson.editors.values():
                    try:
                        editor.client.close()
                    except Exception:
                        # The entire synthetic course is destroyed on shutdown.
                        pass
                lesson.editors.clear()
                lesson.seat.close()


def run_console(url, lesson, stop):
    interactive = os.name == "posix" and sys.stdin is not None and sys.stdin.isatty()

    def open_tab():
        try:
            if webbrowser.open_new_tab(url):
                return
        except (OSError, webbrowser.Error):
            pass
        if interactive:
            print("기본 브라우저를 열지 못했습니다. 브라우저를 실행한 뒤 R을 입력하고 Enter를 누르세요.", flush=True)
        else:
            print("브라우저 주소창에 아래 주소를 붙여넣으세요. 주소를 다른 사람에게 공유하지 마세요.\n" + url, flush=True)

    print("시연 전용 화면을 엽니다. 종료할 때는 학생 IDE를 닫고 ‘시연 끝내기’를 누르세요.", flush=True)
    if interactive:
        print("탭을 닫았다면 이 창에 R을 입력하고 Enter를 누르세요. 같은 수업 화면이 다시 열립니다.", flush=True)
    open_tab()
    while not lesson.ended.wait(.3) and not stop.is_set():
        if not interactive:
            continue
        try:
            if not select.select([sys.stdin], [], [], 0)[0]:
                continue
            command = os.read(sys.stdin.fileno(), 128)
        except (OSError, ValueError):
            interactive = False
            continue
        if not command:
            interactive = False
        elif command.strip().lower() == b"r" and not (lesson.ended.is_set() or stop.is_set()):
            open_tab()


def present(demo, assignment, claim, seat, stop, submit_example, student_work=None, *, guided=True):
    lesson = Lesson(demo, assignment, claim, seat, submit_example, student_work, guided=guided)
    with console(lesson) as url:
        run_console(url, lesson, stop)
    print("시연을 종료합니다. 내려받은 파일과 클립보드에 복사한 내용은 직접 정리하세요.", flush=True)
