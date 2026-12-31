"""Exercise a staged Next production build and Python on loopback, with synthetic users."""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
COURSE = "/courses/come2201/instructor"
PATH = "/student/api/v1/maintenance"
WIDTHS = (320, 390, 768, 1101, 1366)
KST = timezone(timedelta(hours=9))


def port():
    with socket.socket() as conn:
        conn.bind(("127.0.0.1", 0))
        return conn.getsockname()[1]


@contextmanager
def run(command, work, ready, env):
    with subprocess.Popen(command, cwd=work, env=env, stdout=subprocess.DEVNULL) as process:
        try:
            deadline = monotonic() + 30
            while monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("시험 서버 기동 실패")
                try:
                    with urlopen(ready, timeout=1) as response:
                        assert response.status == 200
                        break
                except OSError:
                    sleep(.15)
            else:
                raise RuntimeError("준비 시간 초과")
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=20)


def exercise(browser, base, output, when):
    local = when.astimezone(KST)
    label = local.strftime("%H:%M")
    errors, headers, checks = [], [], []

    def create(*, instructor=False, scripts=True):
        auth = dict(origin=base, username="reviewer", password="synthetic-next-pilot-password")
        page = browser.new_page(http_credentials=auth if instructor else None,
                                java_script_enabled=scripts, timezone_id="America/Los_Angeles")
        page.set_default_timeout(7500)
        page.on("pageerror", lambda error: errors.append(str(error)[:160]))
        page.on("console", lambda msg: errors.append(msg.text[:140]) if
                "content security policy" in msg.text.lower() else None)
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
        page.on("request", lambda req: headers.append(set(req.all_headers())) if req.url == base+PATH else None)
        return page

    def inspect(page, kind):
        box = page.locator("[data-maintenance]")
        expect(box).to_be_visible()
        expect(box).to_contain_text(label)
        expect(box).to_contain_text("한국 시간")
        if kind != "static":
            expect(box).to_have_attribute("data-level", "attention")
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 820})
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                if kind == "student":
                    root = page.locator("[data-theme]").first
                    if root.get_attribute("data-theme") != theme:
                        page.get_by_role("button", name="어두운 테마" if theme == "dark" else "밝은 테마").click()
                    expect(root).to_have_attribute("data-theme", theme)
                assert box.evaluate("""b => {
                  const rect=b.getBoundingClientRect();
                  return rect.x >= -1 && rect.right <= innerWidth+1 && b.scrollWidth <= b.clientWidth+1
                    && b.scrollHeight <= b.clientHeight+1;
                }"""), (kind, width, theme)
                checks.append([kind, width, theme])
                if (kind, width, theme) in {("student", 390, "dark"), ("teacher", 1366, "light")}:
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(path=output/(kind+".png"))

    student = create()
    student.goto(base + "/app/student")
    form = student.locator("form:has(input[name=student_key])")
    form.locator("input[name=student_key]").fill("20260001")
    form.locator("input[name=password]").fill("synthetic portal password 1")
    form.locator("button").first.click()
    student.get_by_role("button", name="나중에 선택하고 닫기").click()
    student.get_by_role("button", name="수업 열기").first.click()
    tabs = student.locator('main nav[aria-label="수업 메뉴"]')
    expect(tabs).to_be_visible()
    inspect(student, "student")
    for index in (1, 2, 0):
        tabs.locator("a").nth(index).click()
        expect(tabs.locator("a").nth(index)).to_have_attribute("aria-current", "page")
        expect(student.locator("[data-maintenance]")).to_have_count(1)
    student.reload()
    expect(tabs).to_be_visible()
    expect(student.locator("[data-maintenance]")).to_contain_text("접수 내역")
    assert len(headers) >= 2 and all(not {"cookie", "authorization", "referer"}.intersection(h) for h in headers)
    # Simulate a missed check and restored connectivity in the same signed-in
    # browser. No submission or login is triggered by any maintenance probe.
    probe = student.locator("[data-maintenance]")
    student.route(base+PATH, lambda r: r.abort())
    student.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
    expect(probe).to_contain_text("연결을 확인하고 있습니다")
    expect(probe).to_contain_text(label)
    student.unroute(base+PATH)
    student.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
    expect(probe).not_to_contain_text("연결을 확인하고 있습니다")
    expect(probe).to_contain_text(label)
    student.close()

    teacher = create(instructor=True)
    teacher.goto(base + COURSE + "/assignments/new")
    inspect(teacher, "teacher")
    field = teacher.locator('input[name="due_at"][type="datetime-local"]').first
    field.evaluate("e=>{for(const item of document.querySelectorAll('details')) if(item.contains(e))item.open=true}")
    future = local + timedelta(days=10)
    hint = teacher.locator(".ag-deadline-advice")
    for minutes in (-31, -30, 0, 30, 31):
        value = (future + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")
        field.fill(value)
        expect(field).to_have_value(value)
        expect(hint).to_have_count(int(abs(minutes) <= 30))
        if minutes == 0:
            expect(hint).to_contain_text(label)
            assert hint.get_attribute("id") in field.get_attribute("aria-describedby").split()
            assert field.evaluate("e => e.validity.valid")
            field.locator("xpath=..").screenshot(path=output/"deadline.png")
    field.fill(future.strftime("%Y-%m-%dT%H:%M"))
    teacher.locator('input[name="no_deadline"]').first.check()
    expect(hint).to_have_count(0)
    expect(field).to_have_value("")
    teacher.close()

    dashboard = create(instructor=True)
    dashboard.goto(base + "/app?course_key=come2201")
    expect(dashboard.locator('[data-task="results"][aria-current="page"]').first).to_be_visible()
    inspect(dashboard, "results")
    dashboard.goto(base + "/app/classroom?course_key=come2201")
    inspect(dashboard, "classroom")
    dashboard.close()

    static = create(instructor=True, scripts=False)
    static.goto(base + COURSE + "/assignments/new")
    inspect(static, "static")
    static.close()
    count = len(headers)
    preview = create()
    preview.goto(base + "/app/preview/portal", wait_until="networkidle")
    expect(preview.locator("[data-maintenance]")).to_have_count(0)
    assert count == len(headers)
    preview.close()
    assert not errors, errors[:3]
    return dict(screens=sorted({kind for kind, _, _ in checks}), layouts=len(checks), time_zone="America/Los_Angeles",
                widths=WIDTHS, themes=["light", "dark"], production_approved=False, synthetic=True,
                bare_student_probe=True, deadline_minutes=[-31,-30,0,30,31], no_script=True,
                chrome=browser.version, preview_silent=True, passed=True)


def check(root, output):
    web = root / "web"
    assert (web / ".next/BUILD_ID").is_file()
    next_port = port()
    service = port()
    assert next_port != service
    when = (datetime.now(timezone.utc) + timedelta(minutes=20)).replace(second=0, microsecond=0)
    base = "http://127.0.0.1:" + str(service)
    env = dict(os.environ, PYTHONPATH=str(root/"src"), NEXT_TELEMETRY_DISABLED="1",
               AUTOGRADE_MAINTENANCE_UTC=when.strftime("%H:%M"))
    with run(["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(next_port)],
             web, f"http://127.0.0.1:{next_port}/app/healthz", env), run([
                 sys.executable, "-B", str(ROOT/"scripts/check_student_portal_fixture.py"), "--scenario", "roles",
                 "--port", str(service), "--next-port", str(next_port)], ROOT, base+PATH, env):
        with urlopen(base+PATH, timeout=3) as reply:
            assert "no-store" in reply.headers["Cache-Control"]
            assert json.load(reply)["daily_utc"] == env["AUTOGRADE_MAINTENANCE_UTC"]
        with sync_playwright() as kit:
            browser = kit.chromium.launch(channel="chrome", chromium_sandbox=True)
            result = exercise(browser, base, output, when)
            browser.close()
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from scripts.maintenance import stable_run
    from scripts import portal_source_bundle
    output = args.output.absolute()
    if (not __debug__ or output.resolve() != output or
            not output.is_relative_to(ROOT/"build") or not (ROOT/"web/node_modules").is_dir()):
        parser.error("저장소의 build 아래 새 경로와 설치한 웹 의존성이 필요합니다.")
    info, files = portal_source_bundle.inspect(ROOT)
    output.mkdir(mode=0o700)
    with stable_run.attempt(output/"trial", ROOT.parent/"output") as (stage, proof):
        for name, content in files.items():
            if name.startswith(("src/autograde/", "web/")):
                target = stage/name
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(content)
        web = stage/"web"
        modules = ROOT/"web/node_modules"
        (web/"node_modules").symlink_to(modules, target_is_directory=True)
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", CI="1")
        for command in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                        ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *command], cwd=web, env=env, check=True, timeout=300)
        result = check(stage, output)
        assert result["layouts"] == 50 and result["passed"]
        for name, content in files.items():
            if name.startswith(("src/autograde/", "web/src/")):
                assert content == (ROOT/name).read_bytes() == (stage/name).read_bytes(), name
        assert (web/"node_modules").readlink() == modules
        proof.update(result, source=info["inputs_sha256"], files=info["installation_files"],
                     images={name: sha256((output/name).read_bytes()).hexdigest()
                             for name in ("deadline.png", "student.png", "teacher.png")},
                     bytes=sum(f.stat().st_size for f in stage.rglob("*") if f.is_file()))
    print((output/"trial/summary.json").read_text())


if __name__ == "__main__":
    main()
