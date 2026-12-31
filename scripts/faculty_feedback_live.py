"""Run the pre-graded Python feedback lesson from a prepared Mac installation only."""
from argparse import ArgumentParser
import base64
from contextlib import ExitStack, contextmanager, suppress
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import signal
import ssl
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import faculty_live as live
import faculty_review as review
sys.path.pop(0)


def prepare(session):
    """Create all three grades through the product's authenticated forms, never by writing scores."""
    import demo_python_class as demo
    origin, proxy, course, admin, authenticate = session
    web = SimpleNamespace(public_base_url=origin, demo_tls_context=ssl.create_default_context(cafile=proxy.ca_path))

    def browser(role):
        cookie = authenticate(role)
        client = demo.Browser(web)
        client.cookie = cookie["name"] + "=" + cookie["value"]
        return client

    teacher = browser("teacher")
    base = f"/courses/{course}/instructor"
    assignment = demo.publish(teacher, base, course, admin)
    detail = f"{base}/assignments/{assignment}"
    # Grant the two permissions together on this newly created, synthetic lesson only.
    form, = re.findall(rb'<form [^>]*data-testid="browser-setup".*?</form>', teacher.request(detail), re.S)
    fields = {key: demo.field(form, key) for key in ("csrf", "practice_revision", "web_revision")}
    teacher.request(detail + "/browser-setup", form=dict(fields, confirm_practice="yes", confirm_web="yes"),
                    expected=(303,))
    print("과제 검증 완료 · 세 학생의 예시 답안을 제출하고 채점합니다.", flush=True)
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    answer = (live.ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_bytes()
    source = base64.urlsafe_b64encode(answer).decode("ascii").rstrip("=")
    ids = {}
    for role, student in live.SEATS.items():
        client = browser(role)
        page = client.request(scope)["result"]
        item, = page["overview"]["assignments"]
        live.require(item["assignment_id"] == assignment, "공개한 실습과 제출할 실습이 다릅니다.")
        live.require(item.get("practice_zip") and item.get("web_submission_revision"), "브라우저 실습 권한을 확인하세요.")
        form = dict(csrf=page["csrf"], revision=item["web_submission_revision"],
                    request_id=secrets.token_hex(16), source=source)
        receipt = client.request(scope + "/submissions", form=form, expected=(202,))["result"]
        live.require(receipt["student_key"] == student and not receipt["replayed"], "제출 접수 내역을 확인하세요.")
        ids[student] = receipt["submission_id"]
    until = time.monotonic() + 90
    while time.monotonic() < until:
        rows = admin.state.list_bundle_dashboard_rows(course_key=course)
        if len(rows) == len(ids) and all(row.latest_published_at for row in rows):
            live.require(all(row.latest_score == 60 and row.latest_submission_id == ids[row.student_key]
                             and row.assignment_id == assignment for row in rows), "예시 답안의 채점 결과가 달라졌습니다.")
            from autograde.batch_guidance import audience
            students = audience(admin.state, course, assignment, "failed:3")["recipients"]
            live.require({item["submission_id"] for item in students} == set(ids.values()), "테스트 3의 결과를 확인하세요.")
            return assignment
        time.sleep(.25)
    raise live.TrialError("모의 채점이 지연되고 있습니다. Docker Desktop 상태를 확인하고 다시 실행하세요.")


def lessons(admin, course, seed):
    """Project only open Python releases. Never pass the private catalog to the browser."""
    from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
    from autograde.python_lab_sharing import shared_release_ids
    from autograde.python_web_policy import release_revisions

    status = admin.course_status(course) if admin.course_status else "active"
    if (status.get("status") if isinstance(status, dict) else status) != "active":
        return []
    catalog = InstructorAssignmentCatalog(admin.state)
    available = {}
    page = 1
    while True:
        result = catalog.list(course, visibility="open", page=page)
        for item in result["items"]:
            key = item["assignment_id"]
            if (item["origin"] == "web" and item["language"] == "python" and
                    re.fullmatch(r"[A-Za-z0-9_-]{1,256}", key or "")):
                available[key] = item
        if page >= result["pages"]:
            break
        page += 1
    items = list(available.values())
    practice = shared_release_ids(admin, course, items)
    web = release_revisions(admin, course, items)
    return [dict(id=key, title=row["title"], seed=key == seed, web=key in web and key in practice,
                 practice=key in practice, submission=key in web)
            for key, row in sorted(available.items(), key=lambda pair: (pair[0] != seed, pair[0]))]


def _followup(state, course, assignment):
    """Project the seed's latest published notes onto the three synthetic seats only.

    A missing projection means unavailable. An empty seat means no current note.
    Never forward raw records, dates, receipt IDs, messages or learner keys.
    """
    try:
        from autograde.domain import utc_iso
        from autograde.guidance_followup import read_followup

        rows = read_followup(state, course, assignment)["rows"]
        seats = {live.SEATS[seat]: seat for seat in ("a", "b", "c")}
        if len(seats) != 3 or not isinstance(rows, list) or len(rows) > 3:
            return None
        result = dict.fromkeys(seats.values())
        for row in rows:
            seat = seats[row["student_key"]]
            if result[seat] is not None:
                return None
            ack, status, delta = row["acknowledged_at"], row["status"], row["delta"]
            version, latest, resolved = row["version"], row["latest_version"], row["resolved"]
            if ack is not None and (not isinstance(ack, str) or utc_iso(ack) != ack):
                return None
            if type(version) is not int or not 0 < version < 2**53:
                return None
            if latest is not None and (type(latest) is not int or not version < latest < 2**53):
                return None
            if not isinstance(resolved, list) or any(type(n) is not int or n < 1 for n in resolved):
                return None
            if status in ("improved", "same", "declined"):
                if latest is None or type(delta) not in (int, float) or not -100 <= delta <= 100:
                    return None
                if status != ("improved" if delta > 0 else "declined" if delta < 0 else "same"):
                    return None
            elif (status not in ("waiting", "pending", "attention") or delta is not None or resolved
                  or (status == "waiting" and latest is not None) or (status == "pending" and latest is None)):
                return None
            result[seat] = dict(ack=ack is not None, status=status, delta=delta,
                                version=version, latest=latest, resolved3=3 in resolved)
        return result
    except Exception:
        # An unavailable follow-up must never hide scores or reuse an older snapshot.
        return None


class PreparedLesson(NamedTuple):
    token: str
    name: str
    data: bytes
    version: int
    title: str
    digest: str


# Recreate the editor's deterministic ZIP in the offline page itself. Only its
# fingerprint, the revision and the displayed title leave the editor. Never
# evaluate submitted Python code, read a user's file path or expose answers.
_EDITOR_IDENTITY = """async address => {
  const approved = () => location.href === address && window === window.top &&
    el('approve').checked && !el('download').disabled;
  if (!approved()) return null;
  const revision = version, draft = current();
  const bytes = assignmentArchive(draft, draft.negative_score);
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  if (!approved() || revision !== version || JSON.stringify(current()) !== JSON.stringify(draft)) return null;
  return [revision, draft.title, Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('')];
}"""


class FeedbackTrial(live.Trial):
    """Isolate teacher and learners and keep separate tabs for work on each lesson."""
    editor = None
    prepared = None
    editor_generation = 0
    recovering = False
    downloads = failed_downloads = reviews = 0
    review_id = review_snapshot = None
    editor_file = HERE / "수업 자료" / "MAKE-LESSON.html"

    def __init__(self, browser, session, temp, assignment, **options):
        self.assignment = self.selected = assignment
        self.tabs = {}
        super().__init__(browser, session, temp, **options)

    def open_editor(self):
        if self.editor and not self.editor.is_closed():
            self.editor.bring_to_front()
            return
        if self.editor:
            self.editor.context.close()
        # This offline page never inherits a teacher cookie or the controller binding.
        ctx = live.new_context(self.browser)
        ctx.set_offline(True)
        address = self.origin + "/__faculty_author"
        content = self.editor_file.read_bytes()
        ctx.route("**/*", lambda route: route.fulfill(
            content_type="text/html; charset=utf-8", body=content, headers={"Cache-Control": "no-store"})
            if route.request.url == address and route.request.method == "GET" else route.abort())
        page = self.editor = ctx.new_page()
        page.on("download", lambda item: self.editor_download(page, item))
        page.on("close", lambda *_: self.discard_prepared(page))
        page.on("framenavigated", lambda frame: self.discard_prepared(page) if frame is page.main_frame else None)
        page.on("pageerror", lambda _: (self.discard_prepared(page), self.errors.append("과제 제작")))
        page.goto(address)
        page.bring_to_front()

    def discard_prepared(self, page):
        if page is self.editor:
            self.prepared = None
            self.editor_generation += 1

    def editor_identity(self):
        page = self.editor
        address = self.origin + "/__faculty_author"
        if (not page or page.is_closed() or page.url != address or not self.active()
                or not re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", self.origin)):
            return None
        try:
            version, title, pin = page.evaluate(_EDITOR_IDENTITY, address)
            if (page is self.editor and not page.is_closed() and page.url == address and self.active()
                    and type(version) is int and 0 <= version < 2**53
                    and isinstance(title, str) and 0 < len(title) <= 200 and title.strip()
                    and not re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", title)
                    and isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin)):
                return version, title, pin
        except Exception:
            # A closed, reloaded, or still loading editor cannot authorize a transfer.
            return None

    def editor_download(self, page, item):
        if page is not self.editor:
            return
        instructor = item.suggested_filename.startswith("Autograde-Instructor-") and item.suggested_filename.endswith(".zip")
        if instructor:
            self.discard_prepared(page)
        generation = self.editor_generation
        path = self.download("teacher", item)
        if not path:
            if generation == self.editor_generation:
                self.discard_prepared(page)
            return
        if not instructor:
            return
        try:
            # Keep only a bounded copy of the latest browser-generated file. Never
            # read a path from JS or re-read the user's editable Finder copy.
            with item.path().open("rb") as stream:
                data = stream.read((4 << 20) + 1)
        except Exception:
            return
        if not 0 < len(data) <= 4 << 20:
            return
        identity = self.editor_identity()
        if (identity and generation == self.editor_generation and page is self.editor
                and sha256(data).hexdigest() == identity[2]):
            self.prepared = PreparedLesson(secrets.token_hex(12), path.name, data, *identity)

    def current_archive(self):
        pending = self.prepared
        if pending:
            identity = self.editor_identity()
            if self.prepared is pending:
                if identity == (pending.version, pending.title, pending.digest):
                    return pending
                self.prepared = None

    def stage_archive(self, command):
        pending = self.prepared
        stale = {"ok": False, "reason": "archive"}
        if not pending or command != "prepared:" + pending.token or self.current_archive() is not pending:
            return stale
        # Claim the one-time token before opening the portal. Loading a new tab
        # may dispatch another download, navigation or a control-window poll.
        self.prepared = None
        generation = self.editor_generation
        path = f"/courses/{self.course}/instructor/assignments/import"
        previous = self.views.get("teacher")
        page = self.open_role_page("teacher", path)
        try:
            field = page.locator('form[action$="/assignments/import"] input[name=file]')
            if (page.url != self.origin + path or field.count() != 1
                    or self.editor_identity() != (pending.version, pending.title, pending.digest)
                    or generation != self.editor_generation):
                return stale
            # Attach only. Never replace a prior selection or submit a form.
            field.set_input_files({"name": pending.name, "mimeType": "application/zip", "buffer": pending.data})
            self.tabs["teacher", None] = page
            return {"ok": True}
        finally:
            if self.tabs.get(("teacher", None)) is not page:
                if self.views.get("teacher") is page:
                    if previous is not None:
                        self.views["teacher"] = previous
                    else:
                        self.views.pop("teacher", None)
                with suppress(Exception):
                    page.close()

    def download(self, role, item):
        path = super().download(role, item)
        if path:
            self.downloads += 1
        else:
            self.failed_downloads += 1
        return path

    def file_counts(self):
        return dict(downloads=self.downloads, failed=self.failed_downloads, reviews=self.reviews)

    def save_review(self, command):
        match = re.fullmatch(r"review:([0-9a-f]{24}):([a-z,]{1,56})", command)
        if not match or self.selected != self.assignment or match[1] != self.review_id:
            return {"ok": False}
        # Never take classroom evidence from the client. Check the current
        # assignment and reject stale observations before writing anything.
        current = self.lesson_action("progress")
        if match[1] != current["reviewId"] or not self.active():
            return {"ok": False}
        try:
            record = review.build_record(current["followup"], match[2].split(","))
            review.save_record(self.materials, record)
        except ValueError:
            return {"ok": False}
        except OSError:
            return {"ok": False, "reason": "write"}
        self.reviews += 1
        self.review_id = None
        return dict(ok=True, files=self.file_counts())

    def lesson_action(self, command):
        if command.startswith("recover:"):
            return self.recover_role(command.partition(":")[2])
        if command.startswith("review:"):
            return self.save_review(command)
        if command == "file-counts":
            return dict(ok=True, files=self.file_counts())
        if command == "author" and self.editor_file.is_file():
            self.open_editor()
            return {"ok": True}
        if command.startswith("prepared:"):
            return self.stage_archive(command)
        if command == "import":
            path = f"/courses/{self.course}/instructor/assignments/import"
            self.open_tab("teacher", None, path)
            return {"ok": True}
        selecting = command.startswith("select:")
        settings = command.startswith("settings:")
        if not selecting and not settings and command != "progress" and command not in live.PEOPLE:
            return None
        items = lessons(self.admin, self.course, self.assignment)
        allowed = {item["id"] for item in items}
        if self.selected not in allowed:
            self.selected = None
        if settings:
            key = command.partition(":")[2]
            if not self.selected or key != self.selected:
                return {"ok": False}
            # Always open a fresh instructor tab. Preserve the last dashboard,
            # unsaved draft and any unchecked changes in earlier settings tabs.
            self.open_role_page("teacher", f"/courses/{self.course}/instructor/assignments/{key}#browser-setup")
            return {"ok": True}
        if command in live.PEOPLE:
            return None if self.selected else {"ok": False}
        selected = command.partition(":")[2] if selecting else self.selected
        if selecting and selected not in allowed:
            return {"ok": False}
        status = (live.progress(self.admin.state, self.course, selected) if selected else
                  {role: "과제를 선택하세요" for role in live.PEOPLE})
        self.selected = selected
        followup = (_followup(self.admin.state, self.course, selected)
                    if selected and selected == self.assignment else None)
        try:
            checks = review.flags(followup)
        except ValueError:
            followup = checks = None
        snapshot = (followup, status)
        if followup is None:
            self.review_id = self.review_snapshot = None
        elif self.review_id is None or self.review_snapshot != snapshot:
            self.review_id, self.review_snapshot = secrets.token_hex(12), snapshot
        prepared = self.current_archive()
        return dict(ok=True, status=status, lessons=items, selected=selected, files=self.file_counts(),
                    followup=followup, checks=checks, reviewId=self.review_id,
                    author=self.editor_file.is_file(), prepared=prepared.token if prepared else None,
                    preparedTitle=prepared.title if prepared else None)

    def open_tab(self, role, key, path):
        page = self.tabs.get((role, key))
        if (page and not page.is_closed() and page.url.startswith(self.origin + "/")
                and (key is not None or page.url == self.origin + path)):
            self.views[role] = page
            page.bring_to_front()
        else:
            self.tabs[role, key] = self.open_role_page(role, path)

    def role_path(self, role, assignment):
        query = f"course_key={self.course}"
        if role == "teacher":
            if not assignment:
                return f"/courses/{self.course}/instructor/assignments/import"
            return f"/app?{query}&assignment_id={assignment}"
        return f"/app/student?{query}&assignment={assignment}" + ("&view=scores" if assignment == self.assignment else "")

    def focus(self, role):
        live.require(self.selected, "공개 과제를 선택하세요.")
        self.open_tab(role, self.selected, self.role_path(role, self.selected))

    def recover_role(self, role):
        """Explicitly reopen one synthetic seat. Never navigate or close earlier work."""
        failure = {"ok": False, "reason": "recovery"}
        if (role not in ("teacher", "a", "b", "c") or role not in live.PEOPLE
                or not re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", self.origin)
                or not self.active() or self.recovering):
            return failure
        selected = self.selected
        ctx = None
        self.recovering = True
        try:
            if ((not selected and role != "teacher") or
                    (selected and selected not in {row["id"] for row in lessons(self.admin, self.course, self.assignment)})):
                return {"ok": False, "reason": "selection"}
            # Authentication is the same in-memory login issued by class_server.
            # No tab, URL, cookie, password or file is accepted from the client.
            ctx = self.new_role_context(role)
            page = ctx.new_page()
            dest = self.origin + self.role_path(role, selected)
            response = page.goto(dest)
            # The portal may normalize its query string after hydration.
            if not response or not response.ok or response.url != dest:
                return failure
            page.bring_to_front()
            # Next.js also returns HTTP 200 for the sign-in shell. Wait for an
            # authenticated view of this role before installing the new context.
            if role == "teacher":
                if selected:
                    if page.get_by_test_id("assignment-select").input_value() != selected:
                        return failure
                else:
                    page.locator('form[action$="/assignments/import"] input[name=file]').wait_for(state="attached")
            else:
                page.locator("header").get_by_text(live.SEATS[role], exact=True).wait_for(state="attached")
                kind = "score-assignment" if selected == self.assignment else "assignment"
                page.locator(f'article[data-{kind}="{selected}"]').wait_for(state="attached")
            if (not self.active() or page.is_closed() or
                    page.url.split("?", 1)[0] != dest.split("?", 1)[0]):
                return failure
            if self.selected != selected or (selected and selected not in {
                    row["id"] for row in lessons(self.admin, self.course, self.assignment)}):
                return {"ok": False, "reason": "selection"}
            # Detach all old shortcuts for this role, including import. Old
            # windows remain accessible via Chrome until the rehearsal ends.
            self.tabs = {k: tab for k, tab in self.tabs.items() if k[0] != role}
            self.tabs[role, selected] = self.views[role] = page
            self.contexts[role] = ctx
            ctx = None
            return {"ok": True, "role": role, "selected": selected, "importing": selected is None}
        except Exception:
            return failure
        finally:
            if ctx is not None:
                with suppress(Exception):
                    ctx.close()
            self.recovering = False

    def smoke(self):
        from playwright.sync_api import expect
        for role in live.PEOPLE:
            self.control.bring_to_front()
            self.control.locator("#" + role).click()
            expect(self.control.locator("#status")).to_contain_text(live.PEOPLE[role], timeout=20_000)
            page = self.views[role]
            if role == "teacher":
                expect(page.get_by_test_id("case-failed-3")).to_contain_text("3명")
                page.get_by_test_id("case-failed-3").click()
                with page.expect_popup() as opened:
                    page.get_by_test_id("case-batch-guidance").click()
                tab = opened.value
                expect(tab.get_by_test_id("batch-recipient")).to_have_count(3)
                tab.close()
            else:
                expect(page.locator("body")).to_contain_text(live.SEATS[role])
                target = page.locator(f'article[data-score-assignment="{self.assignment}"]')
                expect(target.locator("dd").first).to_have_text("60 / 100점")
                for other, key in live.SEATS.items():
                    if role != other:
                        expect(page.locator("body")).not_to_contain_text(key)
            live.require(page.evaluate("typeof window.facultyAction") == "undefined", "수업 창 권한을 확인하세요.")
        self.control.bring_to_front()
        self.control.locator("#end").click()
        self.control.locator("#cancel-end").click()
        live.require(self.active() and not self.errors, "수업 전환 화면을 확인하세요.")


@contextmanager
def start(check=False):
    from playwright.sync_api import sync_playwright

    live.preflight()
    live.PEOPLE["c"], live.SEATS["c"] = "학생 C", "990003"
    with live.single_session(HERE / "faculty_live.py"), TemporaryDirectory(prefix="feedback-") as directory, ExitStack() as stack:
        temp = Path(directory).resolve()
        print("임시 포털을 열고 Python 과제와 채점 기준을 검증합니다.", flush=True)
        session = stack.enter_context(live.class_server(temp))
        assignment = prepare(session)
        pw = stack.enter_context(sync_playwright())
        browser = stack.enter_context(pw.chromium.launch(
            channel="chrome", headless=check, chromium_sandbox=True,
            args=[live.certificate_flag(session[1]), "--no-proxy-server"],
            handle_sigint=False, handle_sigterm=False, handle_sighup=False))
        yield FeedbackTrial(browser, session, temp, assignment, check=check)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    def interrupt(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupt)
    try:
        with start(args.check) as trial:
            if args.check:
                trial.smoke()
                print("점검 통과 · 실제 3건 채점, 교수자 명단과 학생별 결과 확인", flush=True)
            else:
                print("Chrome의 수업 전환 창에서 교수자를 선택하세요. 종료할 때까지 이 터미널을 열어 두세요.", flush=True)
                trial.display()
    except KeyboardInterrupt:
        if args.check:
            raise SystemExit("점검을 취소했습니다.") from None
    except live.TrialError as issue:
        raise SystemExit(f"시연 중단 · {issue}") from None
    except Exception as issue:
        if args.check:
            raise
        raise SystemExit(f"시연 시작 실패({type(issue).__name__}) · Docker Desktop과 Chrome을 확인하세요.") from None
    print("시연 종료 · 임시 수업을 정리했습니다.")
