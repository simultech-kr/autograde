"""Check lost student seats without blur or BroadcastChannel. Synthetic loopback only."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_student_shared_seat as seats
import check_portal_layout as layout
from scripts import portal_source_bundle
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _cli_path

SESSION = "/student/api/session"
MEMBER = "20260001"


def check_live(browser, base, path, images):
    """A second isolated browser replaces a login, leaving the first tab in front."""
    next_view = path.startswith("/app/")
    with seats.profile(browser, base, channel=False) as first, seats.profile(browser, base, channel=False) as other:
        errors = []
        first.on("weberror", lambda e: errors.append(type(e.error).__name__))
        page = first.new_page()
        page.clock.install()
        seats.password(page, base)
        assert page.goto(base + path).ok
        field = page.locator("[name=current_password]")
        expect(field).to_be_visible()
        if next_view:
            page.get_by_role("button", name="나중에 선택하고 닫기").click()
            expect(page.get_by_role("dialog")).to_have_count(0)
        else:
            expect(page.locator(seats.SEAT)).to_be_visible()
        field.fill("temporary input")
        page.set_viewport_size({"width": 390, "height": 780})
        field.focus()
        assert page.evaluate("!document.hidden && document.hasFocus()")
        reads = []
        page.on("request", lambda req: reads.append(req.method) if req.url == base + SESSION else None)
        if next_view:
            expect(page.locator("body")).to_contain_text(MEMBER)
        y = page.evaluate("window.scrollY")
        with page.expect_response("**" + SESSION) as probe:
            page.clock.fast_forward(20_100)
        assert probe.value.status == 200 and "set-cookie" not in probe.value.headers
        page.wait_for_timeout(150)
        expect(field).to_be_focused()
        expect(field).to_have_value("temporary input")
        assert page.evaluate("window.scrollY") == y and reads == ["GET"]

        # An upstream authentication error is not proof of sign-out. Conceal
        # student data and allow revalidation without restoring a typed password.
        page.route("**" + SESSION, lambda r: r.fulfill(status=401, content_type="text/html", body="Proxy"), times=1)
        page.clock.fast_forward(20_100)
        retry = page.get_by_role("button", name="다시 확인", exact=True)
        expect(retry).to_be_visible()
        expect(field).to_be_hidden()
        assert MEMBER not in page.locator("body").inner_text()
        page.clock.fast_forward(21_000)
        assert reads == ["GET"] * 2
        retry.click()
        expect(field).to_be_visible()
        expect(field).to_have_value("")
        if not next_view:
            assert reads == ["GET"] * 3
        replacement = other.new_page()
        seats.password(replacement, base)
        assert first.request.get(base + SESSION).status == 401
        assert other.request.get(base + SESSION).status == 200
        assert page.evaluate("!document.hidden && document.hasFocus()")
        posts = []
        page.on("request", lambda r: posts.append(True) if r.method == "POST" else None)
        with page.expect_response("**" + SESSION) as expired:
            page.clock.fast_forward(20_100)
        assert expired.value.status == 401 and "set-cookie" not in expired.value.headers
        if next_view:
            surface = page.get_by_test_id("student-seat-ended")
            expect(surface).to_be_visible()
            expect(page.locator("input,textarea,dialog")).to_have_count(0)
        else:
            seats.ended(page)
            surface = page.locator("[data-seat-panel]")
        assert MEMBER not in page.locator("body").text_content()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        images["next" if next_view else "html"] = surface.screenshot(animations="disabled")
        count = len(reads)
        page.evaluate("dispatchEvent(new Event('focus'))")
        page.clock.fast_forward(60_000)
        page.wait_for_timeout(100)
        assert len(reads) == count and not posts and not errors
        assert other.request.get(base + SESSION).status == 200
        expect(surface).to_be_visible()


def check_private_html(browser, base, path):
    with seats.profile(browser, base, channel=False) as first, seats.profile(browser, base, channel=False) as other:
        tab = first.new_page()
        tab.clock.install()
        seats.password(tab, base)
        assert tab.goto(base + path).ok
        expect(tab.locator(seats.SEAT)).to_be_visible()
        if path.endswith("/assignments"):
            with tab.expect_response("**/come2201/privacy/dismiss") as dismissed:
                tab.locator("[data-privacy-later]").click()
            assert dismissed.value.ok
            tab.locator("label.assignment-choice input").first.check()
            tab.locator(".claim-action button").click()
            expect(tab.locator("#claim-code")).to_be_visible()
        else:
            expect(tab.locator(seats.SEAT)).to_contain_text(MEMBER)
        seats.password(other.new_page(), base)
        assert tab.evaluate("!document.hidden && document.hasFocus()")
        tab.clock.fast_forward(20_100)
        seats.ended(tab)
        assert other.request.get(base + SESSION).status == 200


def check_report(browser, base):
    with seats.profile(browser, base, channel=False) as ctx:
        student = ctx.new_page()
        student.clock.install()
        student.goto(base + "/app/student")
        seats.sign_in(student, 1)
        student.get_by_role("button", name="수업 열기").first.click()
        student.get_by_test_id("report-open").click()
        field = student.get_by_test_id("report-markdown").first
        text = "합성 실습 보고서 · 임시 작성 내용"
        field.fill(text)
        field.focus()
        with student.expect_response("**" + SESSION):
            student.clock.fast_forward(20_100)
        expect(field).to_be_focused()
        expect(field).to_have_value(text)
        student.route("**" + SESSION, lambda r: r.abort(), times=1)
        student.clock.fast_forward(20_100)
        retry = student.get_by_role("button", name="다시 확인", exact=True)
        expect(retry).to_be_visible()
        expect(field).to_be_hidden()
        retry.click()
        expect(field).to_be_visible()
        expect(field).to_have_value(text)


def fingerprint_inputs():
    paths = [HERE / name for name in (Path(__file__).name, "check_student_shared_seat.py",
             "check_student_handoff.py", "check_portal_maintenance.py", "check_portal_layout.py")]
    paths.extend(ROOT / "scripts" / name for name in ("check_student_portal_fixture.py", "maintenance/stable_run.py"))
    return sha256(b"".join(sha256(_read(path, 2 << 20)).digest() for path in paths)).hexdigest()


def run(options):
    info, sources = portal_source_bundle.inspect(ROOT)
    fingerprint = fingerprint_inputs()
    key = sha256(b"student-seat-turnover-v1").hexdigest()
    images = {}
    with stable_run.attempt(options.output, ROOT / "web", retry_key=key) as (stage, proof):
        if stage is None:
            return
        layout.prepare(stage, sources, {})
        web, next_port = stage / "web", seats.port()
        env = layout.browser.environment() | dict(CI="1", NEXT_TELEMETRY_DISABLED="1")
        for args in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                     ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *args], cwd=web, check=True, env=env, timeout=420)
        cmd = ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(next_port)]
        with seats.run(cmd, web, f"http://127.0.0.1:{next_port}/app/healthz", env), sync_playwright() as pw, \
                pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            with seats.fixture(stage, next_port, "roles") as base:
                for path in ("/app/student?view=account", "/student/password"):
                    check_live(browser, base, path, images)
                    print("PASS", path, flush=True)
                for path in ("/student/account", seats.COURSE + "assignments"):
                    check_private_html(browser, base, path)
                    print("PASS", path, flush=True)
            with seats.fixture(stage, next_port, "handoff") as base:
                check_report(browser, base)
                print("PASS work on screen recovered after network failure", flush=True)
            screens = stage / "checks"
            screens.mkdir()
            regression = seats.exercise(stage, browser, next_port, screens)
            proof.update(chrome=browser.version, regression=regression)
        assert fingerprint_inputs() == fingerprint and portal_source_bundle.inspect(ROOT)[0] == info
        proof.update(synthetic=True, passed=True, production_approved=False, inputs_sha256=info["inputs_sha256"],
                     check_sha256=fingerprint, channel_disabled=True, old_login_status=401, new_login_status=200,
                     advance_ms=20100, claim_removed=True, focus_unchanged=True, password_cleared=True, report_restored=True,
                     previews={name:sha256(data).hexdigest() for name, data in images.items()},
                     scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*") if p.is_file() and not p.is_symlink()))
    if options.previews:
        options.previews.mkdir(mode=0o700)
        for name, data in images.items():
            with (options.previews / (name + ".png")).open("xb") as out:
                out.write(data)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--previews", type=_cli_path)
    args = parser.parse_args()
    if not sys.flags.isolated or not __debug__ or not sys.dont_write_bytecode or os.geteuid() == 0:
        parser.error("Python 3.12 -IB")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        for frame in traceback.extract_tb(exc.__traceback__):
            if Path(frame.filename).is_relative_to(ROOT):
                print("FAILED", Path(frame.filename).name, frame.lineno, type(exc).__name__, flush=True)
        sys.exit(1)
