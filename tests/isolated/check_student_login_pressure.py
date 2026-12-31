"""Fresh local Next production build, real Chrome and synthetic login responses.

Run from the repository with a compatible Node, installed web dependencies
and a Python environment with Playwright. Pass a new --output below build/.
No credentials or server settings are required.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from check_student_report_continuity import AUTH, SEAT, START, fixture
from scripts import portal_browser_smoke as smoke
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require

WEB = ROOT / "web"
LOGIN = "/student/api/login"
BOOT = "/student/api/bootstrap"
SIZES = ((390, 844, "dark"), (1366, 900, "light"))


def inventory(web):
    paths = [web / name for name in ("package.json", "package-lock.json", "tsconfig.json", "next.config.ts",
                                    "tests/fixtures.ts")]
    paths.extend(web.parent / "src/autograde" / name for name in ("instructor_seat.js", "web_tokens.css"))
    paths.extend(p for p in sorted((web / "src").rglob("*")) if not p.is_dir())
    return {str(p.relative_to(web.parent)): sha256(_read(p, 2 << 20)).hexdigest() for p in paths}


def build(scratch, node, expected):
    web = scratch / "web"
    for name in expected:
        dest = scratch / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    _require(inventory(web) == expected, "Web inputs changed")
    deps = WEB / "node_modules"
    _require(deps.is_dir() and not deps.is_symlink(), "Prepare the web dependencies first")
    if sys.platform == "darwin":
        subprocess.run(["/bin/cp", "-cR", deps, web / "node_modules"], check=True)
    else:
        shutil.copytree(deps, web / "node_modules", symlinks=True)
    with (scratch / "next.log").open("xb") as log:
        subprocess.run([node, "node_modules/next/dist/bin/next", "build", "--webpack"], cwd=web,
                       env=smoke.environment(), check=True, timeout=500, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT)
    _require((web / ".next/BUILD_ID").is_file(), "Production build missing")
    return web


def exercise(browser, origin, destination, size, status):
    width, height, scheme = size
    limited = status == 429
    wait = 900 if limited else 2
    responses = []
    errors = []

    def serve(route):
        request = route.request
        path = urlsplit(request.url).path
        if not request.url.startswith(origin + "/"):
            errors.append("external request")
            return route.abort()
        if request.method == "GET" and (path == "/app/student" or path.startswith("/app/_next/")):
            return route.continue_()
        if path == LOGIN and request.method == "POST":
            fields = parse_qs(request.post_data or "")
            password = "synthetic-reentry" if responses else "synthetic-first"
            if fields != {"student_key": [SEAT], "password": [password], "csrf": [AUTH["csrf"]]}:
                errors.append("unexpected credential submission")
                return route.abort()
            responses.append(status if not responses else 200)
            if len(responses) == 1:
                return route.fulfill(status=status, headers={"Retry-After": str(wait)}, json=dict(
                    ok=False, error=dict(code="rate_limited" if limited else "student_auth_busy",
                                         message="synthetic general error")))
            return route.fulfill(json=dict(ok=True, result=fixture(BOOT, False, False)))
        if request.method == "GET":
            if path == BOOT and len(responses) < 2:
                return route.fulfill(json=dict(ok=True, result=dict(**AUTH, server_time=START,
                    authenticated=False, student=None, courses=[], expires_at=None)))
            result = fixture(path, False, False)
            if result is not None:
                return route.fulfill(json=dict(ok=True, result=result))
        errors.append("unexpected request")
        return route.abort()

    with browser.new_context(viewport=dict(width=width, height=height), color_scheme=scheme, locale="ko-KR",
                             reduced_motion="reduce", service_workers="block") as ctx:
        ctx.route("**/*", serve)
        page = ctx.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        page.clock.install(time="2026-10-30T02:59:00Z")
        page.clock.pause_at(START)
        address = origin + "/app/student?course_key=come2201"
        page.goto(address)
        form = page.locator("form:has([name=student_key])")
        student, password = form.locator("[name=student_key]"), form.locator("[name=password]")
        submit = form.get_by_role("button", name="로그인", exact=True)
        student.fill(SEAT)
        password.fill("synthetic-first")
        submit.click()
        cue = form.locator("#login-recovery")
        expect(cue.get_by_role("status")).to_contain_text("로그인 시도가 많아" if limited else "서버가 혼잡")
        expect(cue.get_by_role("timer")).to_be_visible()
        expect(password).to_have_value("")
        expect(password).to_be_disabled()
        expect(student).to_have_value(SEAT)
        expect(submit).to_be_disabled()
        assert form.evaluate("f=>f.scrollWidth<=f.clientWidth") and page.evaluate(
            "document.documentElement.scrollWidth<=innerWidth")
        assert page.url == address and "synthetic general error" not in page.locator("body").inner_text()
        panel = form.locator("..")
        shot = panel.screenshot(animations="disabled")
        assert shot.startswith(b"\x89PNG") and 4000 < len(shot) < 512 << 10
        name = f"login-{status}-{width}.png"
        with (destination / name).open("xb") as handle:
            handle.write(shot)
        # Even a forced submit event while disabled cannot trigger a POST.
        form.evaluate("f=>f.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
        page.clock.fast_forward(wait * 1000 - 1)
        expect(submit).to_be_disabled()
        page.clock.fast_forward(2001)
        expect(submit).to_be_enabled()
        expect(password).to_have_value("")
        expect(cue.get_by_role("timer")).to_have_count(0)
        page.clock.fast_forward(5000)
        assert responses == [status] and not errors
        password.fill("synthetic-reentry")
        submit.click()
        page.get_by_role("navigation", name="학생 메뉴").wait_for()
        page.get_by_text("신호 측정", exact=True).first.wait_for()
        assert responses == [status, 200] and page.url == address and not errors
        assert page.locator("#login-recovery").count() == 0
        return dict(width=width, height=height, color_scheme=scheme, status=status, retry_after=wait,
                    password_cleared=True, id_retained=True, course_preserved=True, automatic_posts=0,
                    submitted_by_user=2, external_requests=0, image=name, sha256=sha256(shot).hexdigest())


def run(output):
    _require(output.is_relative_to(ROOT / "build") and __debug__, "Choose a new local build folder")
    node = shutil.which("node")
    _require(node, "Select Node.js first")
    expected = inventory(WEB)
    with qa_run.attempt(output, WEB) as (scratch, report):
        web = build(scratch, node, expected)
        port = smoke.free_port()
        command = [node, "node_modules/next/dist/bin/next", "start", "-H", smoke.HOST, "-p", str(port)]
        with smoke.running(command, cwd=web) as server:
            smoke.health(port, "/app/healthz", smoke.NEXT_HEALTH, [server], [0])
            with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
                cases = [exercise(browser, f"http://{smoke.HOST}:{port}", output, size, status)
                         for size in SIZES for status in (503, 429)]
                browser_version = browser.version
        _require(inventory(WEB) == expected, "Web inputs changed")
        for row in cases:
            assert row["sha256"] == sha256(_read(output / row["image"], 512 << 10)).hexdigest()
        verified_builds.wait_idle(scratch)
        report.update(passed=True, synthetic=True, production_approved=False, api="mock", cases=cases,
                      browser="Chrome", browser_version=browser_version,
                      node=subprocess.check_output([node, "--version"], env=smoke.environment(), text=True).strip(),
                      next=json.loads(_read(web / "node_modules/next/package.json", 256 << 10))["version"],
                      inputs_sha256=sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest(),
                      temporary_file_bytes=sum(p.lstat().st_size for p in scratch.rglob("*") if p.is_file()))
    assert json.loads(_read(output / "summary.json", 64 << 10)) == dict(report, scratch_removed=True)
    print("Passed", len(cases), "production Chrome login scenarios with synthetic HTTP responses")


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    os.umask(0o077)
    run(parser.parse_args().output)
