"""Run the packaged Mac classroom IDE through a two-student recovery on the current portal."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]

from playwright.sync_api import expect, sync_playwright
import check_installed_interruption as flow
from board_mac_student import STARTER, READ
from board_seat_enrollment import STUDENTS, enroll_pair, get_score, issue
from check_mac_shared_close import Turnover
from graded_lesson import first, _enable, _zip
from installed_mac_seat import _home, _ledgers, _restore, _save_unsubmitted, _seat
from institution_guard import exclusive_rehearsal
from receipt_mac_bundle import checked_bundle
from test_mac_seat_turnover import workbench
import test_python_mac_desktop as desktop
from scripts.ide import check_receipt_delivery as release
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read

DRAFT_A = READ + "print(0)\n# saved separately on the first seat\n"
DRAFT_B = READ + "print(x - y)\n# second student draft\n"


def retry_on_same_screen(page, seat, previous, fresh):
    """After rejecting A's spent code, the same home must accept B without any reset."""
    workspace = seat / "current/workspace"
    assert workspace.resolve(strict=True) == workspace and not any(workspace.iterdir())
    page.wait_for_selector(".monaco-workbench .part.editor", timeout=60_000)
    desktop._action(page, "button[data-action=manageTrust]")
    trust = page.get_by_role("button", name=re.compile("^(Trust|신뢰)$")).first
    trust.click(timeout=15_000)
    expect(page.get_by_text("You trust this folder", exact=True)).to_be_visible(timeout=15_000)
    modal = page.locator(".monaco-modal-editor-block:visible")
    if modal.count():
        modal.locator('[aria-label^="Close Modal Editor"]').first.click(timeout=10_000)
        expect(modal).to_have_count(0)
    _home(page)
    field = flow.webview(page, "#claim-code:enabled").locator("#claim-code")
    assert field.input_value() == ""
    field.fill(previous)
    field.press("Enter")
    current = flow.webview(page, "#learning-feedback", "다시 입력")
    expect(current.locator("#learning-feedback")).not_to_contain_text(previous)
    field = current.locator("#claim-code:enabled")
    expect(field).to_have_value("")
    assert not any(workspace.iterdir()) and not os.path.lexists(seat / "current/.autograde-auth-used")
    assert not current.locator(".result, #switch-assignment").count()
    field.fill(fresh())
    field.press("Enter")
    editor = page.locator('.monaco-editor[data-uri$="/main.py"]:visible').first
    editor.wait_for(timeout=45_000)
    entry, = workspace.rglob("main.py")
    assert editor.get_attribute("data-uri") == entry.as_uri()
    return entry, editor


class Class:
    def __init__(self, session, browser, private):
        self.session = session
        self.errors = []

        def page():
            ctx = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
            ctx.set_default_timeout(20_000)
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(session.origin + "/") else r.abort())
            ctx.on("weberror", lambda _: self.errors.append("web"))
            return ctx.new_page()

        admin, self.teacher, a, b = (page() for _ in range(4))
        self.students = (a, b)
        self.base, codes = first.create_class(admin, session)
        self.key = self.base.split("/")[2]
        first.permission_setup(admin, session, self.base, codes, self.teacher, private)
        self.invite = enroll_pair(self.teacher, [a, b], self.base, private)
        self.task = first.publish(self.teacher, self.base, private, readiness=True)
        assert a.goto(self.invite).ok
        a.get_by_role("button", name="나중에 선택", exact=True).click()
        _enable(session, self.key)
        room = self.teacher.context.new_page()
        assert room.goto(self.base).ok
        room.get_by_test_id("course-lessons").locator('a[href$="/classroom?assignment_id=' + self.task + '"]').click()
        expect(room.locator('[data-stream="live"]')).to_be_visible()
        self.results_url = room.get_by_test_id("room-receipts").get_by_role("link").get_attribute("href")
        assert self.results_url.startswith("/app?") and self.task in self.results_url
        room.close()
        self.results = self.teacher.context.new_page()
        self.codes = []
        self.clean_logins = Turnover(private)
        self.closed = 0
        self.audit((0, 0), 0)
        flow.stage("empty course created and published by instructor")

    def audit(self, counts, expected_posts):
        records = {r.student_key: r for r in self.session.state.list_bundle_dashboard_rows(
            course_key=self.key, assignment_id=self.task)}
        assert set(records) == set(STUDENTS)
        assert tuple(records[n].submission_count for n in STUDENTS) == counts
        path = self.session.paths.root.parent / "logs/qa-posts"
        assert path.read_text().splitlines() == ["202"] * expected_posts
        return records

    def score(self, who):
        return get_score(self.students[who], self.key, self.task)

    def published(self, who, receipt, version, value, best=None, prior=None):
        actual = self.score(who)
        assert (actual["submission_id"], actual["version"], actual["score"],
                actual["previous_best_score"], actual["previous_best_id"]) == (receipt, version, value, best, prior)
        assert not actual.get("grading_interrupted")

    def stopped(self, who, receipt):
        actual = self.score(who)
        assert actual["submission_id"] == receipt and actual["grading_interrupted"] and actual["score"] is None
        assert self.session.state.get_bundle_submission(receipt).failure_code == "sandbox_execution_failed"
        return self.session.state.get_bundle_receipt(receipt)

    def archived_answer(self, who, receipt, source):
        assert self.results.goto(self.results_url).ok
        row = self.results.get_by_test_id("result-row").filter(has_text=STUDENTS[who])
        expect(row).to_have_count(1)
        _zip(self.results, row, receipt, source)

    def recover(self, page, receipt, evidence):
        flow._regrade(self.teacher, self.base, receipt)
        store = self.session.state
        desktop._until(page, lambda: store.get_bundle_submission(receipt).state.value == "published",
                       "same receipt republished", seconds=50)
        assert store.get_bundle_receipt(receipt) == evidence

    @contextmanager
    def open(self, pw, app, seat, host, who, *, crash=False, retry=False):
        web, api = [SimpleNamespace(public_base_url=value)
                    for value in (self.session.origin, self.session.api_origin)]
        with workbench(pw, app / "Contents/Resources", seat, host, web, api, ca=self.session.proxy.ca_path,
                       interrupt=crash) as ide:
            def fresh():
                self.clean_logins.check_signed_out(ide, seat)
                code = issue(self.students[who], self.key, self.task, self.session.api_origin)
                assert code not in self.codes
                self.codes.append(code)
                return code

            if retry:
                entry, editor = retry_on_same_screen(ide, seat, self.codes[0], fresh)
            else:
                entry, editor = desktop._receive(ide, seat, fresh, starter_token="input().split()")
            workspace = seat / "current/workspace"
            assert entry.resolve() == entry and entry.is_relative_to(workspace / STUDENTS[who])
            assert entry.read_bytes() == STARTER and not os.path.lexists(workspace / STUDENTS[1-who])
            assert not any(p.name == ".autograde-auth-used" for p in workspace.rglob("*"))
            assert (seat / "current/.autograde-auth-used").is_file()
            yield ide, entry, editor
            assert not os.path.lexists(workspace / STUDENTS[1-who])
        assert not any(seat.iterdir())
        assert (host / "previous").read_bytes() == b"untouched"
        self.closed += 1
        flow.stage("isolated session closed and empty " + str(self.closed))


def checkpoint(ide, entry, source):
    # Respect the minimum interval even if the periodic save just ran.
    ide.wait_for_timeout(10_500)
    saved = _save_unsubmitted(ide, flow.editor(ide, entry), entry, source)
    assert saved[2].strip() == source.encode().strip()
    return saved

def exercise(pw, app, session, browser, tmp, arm):
    cl = Class(session, browser, tmp)
    host = tmp / "host"
    host.mkdir(mode=0o700)
    (host / "previous").write_bytes(b"untouched")
    with _seat() as one, _seat() as two:
        assert one != two and not _ledgers(session)
        with cl.open(pw, app, one, host, 0, crash=True) as (ide, entry, _):
            flow.stage("A received starter")
            flow._save(ide, entry, flow.PARTIAL)
            flow._action(ide, "submit")
            modal = ide.locator(".monaco-dialog-box:visible")
            arm.mkdir(mode=0o700)
            modal.get_by_role("button", name="본인 작업물 확인 후 제출", exact=True).click()
            flow.webview(ide, ".result", "채점 중단", timeout=45)
            first_id = cl.score(0)["submission_id"]
            receipt = cl.stopped(0, first_id)
            flow._interruption(ide, first_id, same=True)
            cl.audit((1, 0), 1)
            assert cl.score(1) is None and not arm.exists()
            flow.stage("A inspected original IDE interruption without resubmission")
            saved_a = checkpoint(ide, entry, DRAFT_A)
            assert cl.stopped(0, first_id) == receipt
        a_only = _ledgers(session)
        assert len(a_only) == 1
        with cl.open(pw, app, one, host, 1, retry=True) as (ide, entry, _):
            flow.stage("A spent code rejected and B accepted in same form")
            _home(ide)
            home = flow.webview(ide, "section.next", "제출")
            assert not home.locator(".result").count() and first_id not in home.locator("body").inner_text()
            assert not ide.locator(".monaco-dialog-box:visible").count() and cl.score(1) is None
            flow._save(ide, entry, flow.SOLUTION)
            b_id = desktop._publish(ide, ["100 / 100점"], None)
            cl.published(1, b_id, 1, 100)
            cl.audit((1, 1), 2)
            assert first_id != b_id and cl.stopped(0, first_id) == receipt
            cl.recover(ide, first_id, receipt)
            cl.published(0, first_id, 1, 60)
            cl.published(1, b_id, 1, 100)
            _home(ide)
            flow._action(ide, "result")
            flow._visible_score(ide, b_id, [100])
            cl.archived_answer(0, first_id, flow.PARTIAL)
            cl.archived_answer(1, b_id, flow.SOLUTION)
            flow.stage("original A answer restored to 60 while B remained on own 100")
            saved_b = checkpoint(ide, entry, DRAFT_B)
            cl.audit((1, 1), 2)
        ledgers = _ledgers(session)
        assert len(ledgers) == 2 and a_only.items() <= ledgers.items() and saved_a[2] != saved_b[2]
        web_id = flow._web_submit(cl.students[0], cl.invite, cl.task, arm)
        assert web_id not in (first_id, b_id) and not arm.exists()
        web_receipt = cl.stopped(0, web_id)
        assert cl.score(0)["previous_best_id"] == first_id
        cl.audit((2, 1), 2)
        assert _ledgers(session) == ledgers
        flow.stage("A web answer stopped without changing either student's saved work")
        with cl.open(pw, app, two, host, 0) as (ide, entry, _):
            restored = _restore(ide, two / "current/workspace", entry, saved_a)
            assert restored.is_relative_to(two / "current/workspace" / STUDENTS[0])
            flow._interruption(ide, web_id, same=False)
            cl.audit((2, 1), 2)
            cl.recover(ide, web_id, web_receipt)
            _home(ide)
            flow._action(ide, "result")
            flow._visible_score(ide, web_id, [100, 60])
            cl.published(0, web_id, 2, 100, 60, first_id)
            cl.published(1, b_id, 1, 100)
            assert restored.read_bytes() == saved_a[2] and entry.read_bytes() == STARTER
            cl.archived_answer(0, web_id, flow.SOLUTION)
            assert _ledgers(session) == ledgers
            cl.audit((2, 1), 2)
            flow.stage("seat 2 restored private draft and recovered web receipt at 100 previous 60")
            _home(ide)
            flow._action(ide, "submit")
            ide.locator(".monaco-dialog-box:visible").get_by_role(
                "button", name="본인 작업물 확인 후 제출", exact=True).click()
            desktop._until(ide, lambda: cl.score(0)["version"] == 3, "explicit IDE submission")
            last = cl.score(0)["submission_id"]
            assert last not in (b_id, web_id, first_id)
            flow._visible_score(ide, last, [0, 100])
            cl.published(0, last, 3, 0, 100, web_id)
            cl.archived_answer(0, last, DRAFT_A)
            flow.stage("explicit draft submission shows actual zero and previous best 100")
        cl.audit((3, 1), 3)
        before = _ledgers(session)
        with cl.open(pw, app, one, host, 1) as (ide, entry, _):
            own = _restore(ide, one / "current/workspace", entry, saved_b)
            assert own.is_relative_to(one / "current/workspace" / STUDENTS[1])
            flow._visible_score(ide, b_id, [100])
            assert cl.score(1)["submission_id"] == b_id and own.read_bytes() == saved_b[2]
        rows = cl.audit((3, 1), 3)
        assert before == _ledgers(session) and not cl.errors
        for student, sid, score in zip(STUDENTS, (last, b_id), (0, 100), strict=True):
            row = rows[student]
            assert (row.latest_submission_id, row.latest_score) == (sid, score)
        assert cl.closed == cl.clean_logins.signed_out == len(cl.codes) == 4
        assert not any(one.iterdir()) and not any(two.iterdir())
    assert not os.path.lexists(one) and not os.path.lexists(two)
    flow.stage("B resumed private draft and only B's single receipt; both seats clean")
    return dict(sessions=cl.closed, seat_roots=2, students=2, starter_checks=4, clean_exits=3,
                interrupted_exits=1, empty_after_exit=4, spent_code_rejected=True, same_form_retry=True,
                recovered_while_peer_active=True, unchanged_receipts=2, student_drafts_verified=2,
                ide_posts=3, web_posts=1, downloads_compared=4, official=4, result_tabs_checked=2,
                current=[[60, 100, 0], [100]], previous_best=[[None, 60, 100], [None]], browser=browser.version)


def fingerprint():
    modules = ("test_mac_seat_turnover.py", "python_mac_desktop.mjs", "check_mac_shared_close.py",
               "installed_mac_seat.py", "board_mac_student.py", "receipt_mac_bundle.py", Path(__file__).name)
    hashes = [flow.tools()] + [sha256(_read(HERE / name, 1 << 20)).hexdigest() for name in modules]
    return sha256(json.dumps(hashes).encode()).hexdigest()


def verify(web, lab, app):
    with TemporaryDirectory(dir="/private/tmp", prefix="agr-") as private, flow.count_uploads(), \
            flow.fail_one_execution(Path(private)) as arm, first.first_course_server(web, first.IMAGE, lab=lab) as session, \
            sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True, headless=True,
            args=[first.certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        result = exercise(pw, app, session, browser, Path(private), arm)
    assert not os.path.lexists(private) and not os.path.lexists(session.paths.root.parent)
    return result


def run(options):
    from autograde.python_lab_browser import read_template, PACKAGE_SHA256
    out = options.output
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}", str(out))
    assert out.resolve(strict=True) == out and out.stat().st_uid == os.getuid() and not out.stat().st_mode & 0o077
    assert not options.lab.is_relative_to(out) and set(os.listdir(out)) <= {"portal", "ide"}
    read_template(options.lab, packaged=True)
    start, files = flow.checks.portal_source_bundle.inspect(ROOT)
    tools = fingerprint()
    key = sha256(json.dumps(["mac-receipt-v1", start["inputs_sha256"], release.MAC_PIN,
                             release.RELEASE.pin, PACKAGE_SHA256], sort_keys=True).encode()).hexdigest()
    with exclusive_rehearsal(), stable_run.attempt(out / "portal", ROOT / "web", retry_key=key) as (work, record):
        if work is None:
            return
        flow.checks.layout.prepare(work, files, {})
        web = work / "web"
        for command in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                        ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *command], cwd=web, timeout=420, check=True,
                           env=dict(os.environ, CI="1", NEXT_TELEMETRY_DISABLED="1"))
        with checked_bundle(options.media, out / "ide") as app:
            flow.stage("validated packaged Mac app and self-hosted portal")
            result = verify(web, options.lab, app)
            assert tools == fingerprint() and start == flow.checks.portal_source_bundle.inspect(ROOT)[0]
        record.update(result, synthetic=True, passed=True, production_approved=False,
                      inputs_sha256=start["inputs_sha256"], tools_sha256=tools, lab_sha256=PACKAGE_SHA256,
                      extension=release.RELEASE.version, mac_ide_sha256=release.MAC_PIN,
                      vsix_sha256=release.RELEASE.pin, workers=4,
                      scratch_bytes=sum(f.stat().st_size for f in work.rglob("*") if not f.is_symlink() and f.is_file()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output", "lab"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and (sys.platform, platform.machine()) == ("darwin", "arm64") and os.getuid() == os.geteuid() != 0):
        parser.error("Apple Silicon 시험 Mac의 일반 계정과 Python 3.12 -IB를 사용하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as error:
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).is_relative_to(ROOT):
                print("FAILED", Path(frame.filename).name, frame.lineno, type(error).__name__, flush=True)
        sys.exit(1)
