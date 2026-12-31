"""Check a lesson in a disposable production build, including a real loopback receipt."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "src")]

from check_assignment_navigation import ROOM, RESULTS, TASK, fit
import check_nextjs_pilot as pilot
from scripts import portal_browser_smoke as harness

HOME = "/courses/come2201/instructor"
OTHER = "/courses/come3105/instructor"


def exercise(page, origin, width, shots):
    # Follow the actual Python gateway and confirm the server's SSE snapshot.
    page.goto(origin + HOME)
    target = page.get_by_test_id("course-lessons").locator('a[href$="/classroom?assignment_id=qa_feedback"]')
    expect(target).to_have_count(1)
    target.click()
    expect(page).to_have_url(origin + ROOM + TASK)
    expect(page.locator('[data-stream="live"]')).to_be_visible()
    expect(page.get_by_test_id("classroom-counts")).to_contain_text("1 / 25명")
    rows = page.locator("button[data-student]")
    expect(rows).to_have_count(25)
    strip = page.get_by_test_id("room-receipts")
    expect(strip).to_contain_text("미제출 24명")
    fit(page)
    if width in (390, 1366):
        page.evaluate("window.scrollTo(0,0)")
        shots[f"room-{width}.png"] = page.screenshot(animations="disabled")
    search = page.get_by_role("textbox", name="학생 검색")
    search.fill(" 20260001 ")
    expect(rows).to_have_count(1)
    strip.get_by_role("button", name="미제출만 보기").click()
    expect(search).to_have_value("")
    expect(page.get_by_role("combobox", name="제출 상태")).to_have_value("unsubmitted")
    expect(rows).to_have_count(24)
    assert "20260001" not in rows.evaluate_all("(rows) => rows.map(x => x.dataset.student)")
    strip.get_by_role("button", name="전체 학생 보기").click()
    expect(rows).to_have_count(25)
    search.fill("absent-student")
    empty = page.get_by_test_id("room-no-matches")
    expect(empty).to_be_visible()
    empty.get_by_role("button").click()
    expect(rows).to_have_count(25)
    expect(page.get_by_role("combobox", name="공식 제출 확인 과제")).to_have_value("qa_feedback")
    result = strip.get_by_role("link", name="이 과제 채점 결과")
    expect(result).to_have_attribute("href", RESULTS + TASK)
    result.click()
    expect(page.get_by_test_id("assignment-select")).to_have_value("qa_feedback")
    first = page.get_by_test_id("result-row").first
    expect(first).to_contain_text("20260001")
    expect(first).to_contain_text("35")
    expect(first).to_contain_text("95")
    page.get_by_test_id("student-search").fill("absent-student")
    page.get_by_test_id("apply-filters").click()
    no_match = page.get_by_test_id("results-no-matches")
    expect(no_match).to_be_visible()
    fit(page)
    no_match.get_by_role("button", name="검색 조건 해제").click()
    expect(first).to_contain_text("20260001")
    assert parse_qs(urlsplit(page.url).query)["assignment_id"] == ["qa_feedback"]
    expect(page.get_by_test_id("student-search")).to_have_value("")
    # Same course title, different enrollment. Never offer the first class's links.
    page.goto(origin + "/app/classroom?course_key=come3105")
    room_start = page.get_by_test_id("room-no-students")
    expect(room_start).to_be_visible()
    expect(room_start.get_by_role("link", name="수강생 관리")).to_have_attribute("href", OTHER + "/students")
    expect(room_start.get_by_role("link", name="수업 개요")).to_have_attribute("href", OTHER)
    expect(rows).to_have_count(0)
    expect(search).to_have_count(0)
    expect(strip).to_have_count(0)
    fit(page)
    page.goto(origin + "/app?course_key=come3105")
    setup = page.get_by_test_id("results-no-students")
    expect(setup).to_be_visible()
    expect(setup.get_by_role("link", name="수업 개요")).to_have_attribute("href", OTHER)
    expect(page.get_by_test_id("student-search")).to_have_count(0)
    fit(page)
    if width == 390:
        setup.scroll_into_view_if_needed()
        shots["results-start-390.png"] = page.screenshot(animations="disabled")
    setup.get_by_role("link", name="수업 개요").click()
    expect(page).to_have_url(origin + OTHER)
    expect(page.get_by_test_id("course-start")).to_be_visible()
    return dict(submitted=1, recipients=25, missing=24, latest=35, previous_best=95,
                deep_link=True, live=True, search_recovered=True, empty_peer=True)


def navigation(port, destination):
    assert __debug__ and 1024 <= port <= 65535 and not os.path.lexists(destination)
    assert destination.parent.resolve(strict=True) == destination.parent
    origin = f"http://127.0.0.1:{port}"
    auth = dict(origin=origin, username="reviewer", password="synthetic-next-pilot-password")
    checks, shots = {}, {}
    with sync_playwright() as kit, kit.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for width, theme in [(390, "dark"), (1366, "light"), (320, "light"), (768, "dark")]:
            failures = []
            with browser.new_context(viewport={"width": width, "height": 960}, locale="ko-KR",
                                     color_scheme=theme, service_workers="block", reduced_motion="reduce",
                                     http_credentials=auth) as context:
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
                page = context.new_page()
                page.on("pageerror", lambda _: failures.append("pageerror"))
                page.set_default_timeout(8000)
                checks[str(width)] = {**exercise(page, origin, width, shots), "theme": theme}
                assert not failures
    summary = dict(synthetic=True, production_approved=False, browser=version, passed=True, checks=checks,
                   images={name: sha256(data).hexdigest() for name, data in shots.items()})
    destination.mkdir(mode=0o700)
    for name, data in shots.items():
        with (destination / name).open("xb") as output:
            output.write(data)
    with (destination / "flow.json").open("x") as output:
        json.dump(summary, output, sort_keys=True, indent=2)
        output.write("\n")


def receipt(port):
    origin = f"http://127.0.0.1:{port}"
    # All authentication and data handling is confined to our own temporary fixture.
    pilot.API_ORIGIN = pilot.WEB_ORIGIN = origin
    server = SimpleNamespace(server_address=("127.0.0.1", port))
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        root = Path(tmp)
        answer = root / "answer"
        answer.mkdir()
        (answer / "answer.txt").write_text("Synthetic receipt for the first lab.\n")
        source = pilot.BundleStore(root / "blobs").create_from_directory(answer, kind="submission")
        student = SimpleNamespace(source=source, assignment=lambda _: "qa_urgent")
        auth = dict(origin=origin, username="reviewer", password=pilot.PASSWORD)
        with p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            with browser.new_context(http_credentials=auth, locale="ko-KR", service_workers="block",
                                     viewport={"width":390, "height":900}, color_scheme="dark") as ctx:
                ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
                page = ctx.new_page()
                errors, loads = [], []
                page.on("pageerror", lambda _: errors.append(True))
                page.on("domcontentloaded", lambda: loads.append(True))
                page.goto(origin + "/courses/come2201/instructor/classroom?assignment_id=qa_urgent")
                expect(page.locator("[data-stream=live]")).to_be_visible()
                strip = page.get_by_test_id("room-receipts")
                rows = page.locator("button[data-student]")
                expect(strip).to_contain_text("미제출 25명")
                strip.get_by_role("button", name="미제출만 보기").click()
                expect(rows).to_have_count(25)
                candidate = page.locator('button[data-student="20260002"]')
                expect(candidate).to_have_count(1)
                assert len(loads) == 1
                # Enrollments exist in the fixture. Use real loopback login, claim,
                # device, download, upload and status routes. Never persist secrets.
                try:
                    result = pilot.PilotFixture.student_flow(student, server, server, 2)
                except Exception as exc:
                    raise RuntimeError("Synthetic admission failed: " + type(exc).__name__) from None
                ops = [row["operation"] for row in result["samples"]]
                assert ops == ["login_page","password_login","claim","device_start","redeem","token","download","submit","status"]
                expect(strip).to_contain_text("미제출 24명", timeout=15000)
                expect(rows).to_have_count(24)
                expect(candidate).to_have_count(0)
                expect(page.get_by_test_id("classroom-counts")).to_contain_text("1 / 25명")
                expect(page.locator("[data-stream=live]")).to_be_visible()
                strip.scroll_into_view_if_needed()
                page.evaluate("document.querySelector('[data-stream]').scrollIntoView({block:'start',behavior:'instant'})")
                shot = page.screenshot(animations="disabled")
                strip.get_by_role("button", name="전체 학생 보기").click()
                expect(candidate).to_contain_text("공식 제출")
                expect(rows).to_have_count(25)
                assert len(loads) == 1 and not errors
    assert not root.exists()
    return dict(passed=True, synthetic=True, production_approved=False, browser=version, operations=ops,
                missing_before=25, missing_after=24, submitted_after=1, reloads=0, graded=False,
                image=sha256(shot).hexdigest()), shot


def exercise_build(port, output):
    """Called only inside the staged, isolated source tree."""
    address = harness.free_port()
    assert port != address
    with harness.stop_requests() as stopped:
        args = [sys.executable, "-B", "scripts/check_student_portal_fixture.py", "--scenario", "roles",
                "--port", str(address), "--next-port", str(port)]
        with harness.running(args, cwd=ROOT, capture=True) as fixture:
            harness.confirm_fixture(address, [fixture], stopped, "roles")
            navigation(address, output)
            proof, _ = receipt(address)
            harness.alive(stopped, [fixture])
    assert fixture.returncode == 0
    with (output / "receipt.json").open("x") as file:
        json.dump(proof, file, indent=2, sort_keys=True)
        file.write("\n")


def checks():
    import check_portal_layout as layout
    from scripts.qa_files import _read
    paths = layout.checks()
    paths[Path(__file__).resolve().relative_to(ROOT)] = _read(Path(__file__), 65536)
    return paths


def run(output):
    # Build-only modules are deliberately absent from a staged portal.
    import check_portal_layout as layout
    from scripts import portal_source_bundle
    from scripts.maintenance import stable_run
    from scripts.qa_files import _read, _require

    _require(__debug__ and output.resolve() == output and output.is_relative_to(ROOT / "build")
             and output != ROOT / "build" and output.parent.is_dir()
             and not output.is_relative_to((ROOT.parent / "output").resolve()),
             "저장소 build 안의 새 시험 경로를 지정하세요.")
    tools = checks()
    with stable_run.attempt(output, ROOT / "web", retry_key=sha256(b"lesson-review-v1").hexdigest()) as (stage, result):
        if stage is None:
            return
        info, sources = portal_source_bundle.inspect(ROOT)
        layout.prepare(stage, sources, tools)
        groups = layout.exercise(stage)
        assert groups == sorted(c.name for c in harness.CHECKS)
        # Keep harness.ROOT immutable. The child loads the staged scripts and imports
        # the disposable backend. The parent compares the original inputs after exit.
        dest = stage / "lesson"
        port = harness.free_port()
        command = ["node", "node_modules/next/dist/bin/next", "start", "--hostname", harness.HOST, "--port", str(port)]
        with harness.stop_requests() as stopped, harness.running(command, cwd=stage / "web") as web:
            harness.health(port, "/app/healthz", harness.NEXT_HEALTH, [web], stopped)
            code = ("import sys;sys.path.insert(0,'tests/isolated');"
                    "from check_lesson_portal import exercise_build,Path;"
                    "exercise_build(int(sys.argv[1]),Path(sys.argv[2]))")
            subprocess.run([sys.executable, "-IB", "-c", code, str(port), str(dest)], cwd=stage,
                           env=dict(harness.environment(), PYTHONPATH=str(stage / "src")), check=True, timeout=240)
            harness.alive(stopped, [web])
        flow = json.loads(_read(dest / "flow.json", 4096))
        receipt_proof = json.loads(_read(dest / "receipt.json", 4096))
        assert flow["passed"] and set(flow["checks"]) == {"320", "390", "768", "1366"}
        assert receipt_proof["passed"] and not receipt_proof["graded"] and receipt_proof["reloads"] == 0
        assert receipt_proof["missing_before"] == 25 and receipt_proof["missing_after"] == 24
        assert all(_read(stage / k, 2 << 20) == data for k, data in tools.items())
        assert info["inputs_sha256"] == portal_source_bundle.inspect(ROOT)[0]["inputs_sha256"] and tools == checks()
        result.update(passed=True, synthetic=True, production_approved=False, checks=flow["checks"],
                      receipt=receipt_proof, screen_groups=groups, inputs_sha256=info["inputs_sha256"],
                      checks_sha256=sha256(b"".join(sha256(tools[k]).digest() for k in sorted(tools))).hexdigest(),
                      scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*") if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    cmd = ArgumentParser(description=__doc__, allow_abbrev=False)
    cmd.add_argument("--output", type=Path, required=True)
    args = cmd.parse_args()
    run(args.output.absolute())
