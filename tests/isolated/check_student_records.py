"""Exercise a long semester using Chrome, a production Next build and isolated SQLite.

Start Next on a free loopback port, then run this file with Python 3.12,
--next-port PORT and --output NEW_DIRECTORY. Only synthetic accounts and
coursework are used. The fixture supplies grades without running student code.
"""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import sys
import zipfile
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "src")]
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, STUDENT_PASSWORD, accept_assignment
from autograde.platform_service import StudentPlatformService, SubmissionPolicy, TokenPolicy
from autograde.student_portal_data import submission_overview
from scripts.maintenance import qa_run

OLD, TITLE = "old_semester", "첫 주 실습 · 정렬 알고리즘"
OBSERVATION = "첫 제출에서 입력 순서와 관계없이 오름차순으로 정렬했습니다."
RECORDS = f"/student/api/course/{pilot.COURSE}/records"


def seed(fixture):
    state = fixture.state
    student = state.get_student_password_credential(student_key=STUDENT_KEY, course_key=pilot.COURSE)
    original = state.get_bundle_assignment(fixture.assignment(0))
    fields = ("starter_path", "starter_digest", "starter_size_bytes", "assessment_path",
              "assessment_digest", "runner_image", "rubric_version")
    state.register_bundle_assignment_release(
        assignment_id=OLD, assignment_key=OLD, course_key=pilot.COURSE, title=TITLE,
        ready=True, max_score=100, release_id="v1", result_policy="immediate",
        opens_at=fixture.now - timedelta(days=4), due_at=fixture.now - timedelta(days=1),
        **{field: getattr(original, field) for field in fields})
    # Compress a semester into two instants. These limits and the clock only
    # belong to this seeding client, never to the portal used by Chrome.
    instant = fixture.now - timedelta(days=2)
    api = StudentPlatformService(
        state=state, course_key=pilot.COURSE, server_secret=pilot.SECRET,
        public_base_url=pilot.API_ORIGIN, bundle_store=fixture.bundles, now=lambda: instant,
        token_policy=TokenPolicy(max_daily_session_issuances=110),
        submission_policy=SubmissionPolicy(max_daily_per_student=110))
    source = fixture.root / "answer"
    source.mkdir()

    def publish(assignment, token, version, score):
        (source / "main.py").write_text(f"print({version})\n", encoding="utf-8")
        bundle = fixture.bundles.create_from_directory(source, kind="submission")
        key = f"long-{assignment}-{version}"
        with bundle.path.open("rb") as stream:
            receipt = api.submit_bundle(token, key, assignment, stream, bundle.compressed_bytes)
        sid = receipt["submission"]["submission_id"]
        for phase in ("queued", "running"):
            state.transition_bundle_submission(sid, phase, at=instant)
        rubric = {"case_1": dict(status="passed", score=100, max_score=100, feedback=OBSERVATION)
                  } if assignment == OLD and version == 1 else {}
        state.record_bundle_graded_result(sid, result_id=key, score=score, max_score=100,
                                         at=instant, rubric=rubric)
        state.publish_bundle_result(sid, at=instant)
        return sid

    token = accept_assignment(api, student, OLD)
    old = [publish(OLD, token, i, 100 if i == 1 else 60 if i == 101 else 40) for i in range(1, 102)]
    instant = fixture.now - timedelta(hours=1)
    for i in range(101):
        if i:
            fixture.release(i)
        assignment = fixture.assignment(i)
        publish(assignment, accept_assignment(api, student, assignment), 1, 80)
    overview = submission_overview(state, student)
    for key in ("assignments", "latest", "history"):
        assert overview[key + "_truncated"] and len(overview[key]) == 100
        assert all(row["assignment_id"] != OLD for row in overview[key])
    return old


def classic_source(browser, origin, storage, width, scheme, sid):
    # A closed assignment must work without issuing a new IDE claim or using
    # client-side script. Keep the synthetic login entirely in memory.
    with browser.new_context(viewport=dict(width=width, height=920), locale="ko-KR",
                             storage_state=storage, java_script_enabled=False, color_scheme=scheme) as classic:
        page = classic.new_page()
        page.set_default_timeout(12000)
        root = f"{origin}/courses/{pilot.COURSE}/results"
        assert page.goto(root).status == 200
        page.get_by_role("link", name="전체 과제 보기", exact=True).first.click()

        def last():
            field = page.locator('form.records-jump input[name="page"]').first
            field.fill("6")
            field.press("Enter")
            expect(field).to_have_value("6")

        last()
        page.locator(f'a[href*="assignment={OLD}"]').first.click()
        last()
        group = page.locator(f'article[data-submission-id="{sid}"] .portal-source')
        group.locator("summary").click()
        expect(group).to_contain_text("공용 PC")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        with page.expect_download() as saved:
            group.get_by_role("button", name="ZIP 저장").click()
        assert saved.value.suggested_filename == f"submission-v1-{sid}.zip"
        with zipfile.ZipFile(saved.value.path()) as archive:
            assert archive.namelist() == ["main.py"] and archive.read("main.py") == b"print(1)\n"
        saved.value.delete()


def exercise(browser, upstream, origin, output, old, width, scheme, first_login):
    errors, writes = [], []
    downloads = []
    source_path = f"/student/api/course/{pilot.COURSE}/submissions/{old[0]}/source"
    consent = f"/student/api/course/{pilot.COURSE}/privacy"
    dismiss = "/student/api/privacy/dismiss"

    def proxy(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url.startswith(origin + "/app/") and req.method == "GET":
            return route.fulfill(response=upstream.get(req.url[len(origin):], max_redirects=0))
        if req.url.startswith(origin + "/student/api/"):
            if req.method == "GET":
                return route.continue_()
            if req.method == "POST" and path == source_path:
                downloads.append(path)
                return route.continue_()
            if req.method == "POST" and path in ("/student/api/login", consent, dismiss, "/student/api/logout"):
                writes.append(path)
                return route.continue_()
        errors.append((req.method, path))
        route.abort()

    with browser.new_context(viewport=dict(width=width, height=920), locale="ko-KR",
                             color_scheme=scheme, reduced_motion="reduce", service_workers="block") as context:
        context.route("**/*", proxy)
        page = context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        url = origin + "/app/student"
        page.goto(url)
        login = page.locator("input[name=student_key]")
        login.fill(STUDENT_KEY)
        page.locator("input[name=password]").fill(STUDENT_PASSWORD)
        page.locator("form").get_by_role("button", name="로그인", exact=True).click()
        expect(page.get_by_role("navigation", name="학생 메뉴")).to_be_visible()
        if first_login:
            dialog = page.get_by_role("dialog")
            dialog.get_by_role("button", name="동의하지 않습니다", exact=True).click()
            expect(dialog).to_have_count(0)
        page.goto(f"{url}?course_key={pilot.COURSE}&view=scores")
        panel = page.get_by_test_id("student-records")
        rows = panel.get_by_test_id("record-row")
        forward, back = (panel.get_by_test_id(key) for key in ("records-next", "records-previous"))
        toggle = page.get_by_test_id("student-records-toggle")
        expect(toggle).to_be_visible()
        overview = page.locator("[data-score-assignment]").first
        expect(overview).to_be_visible()
        assert TITLE not in page.locator("body").inner_text()

        def turn(button, kind, number):
            with page.expect_response(lambda r: urlsplit(r.url).path == RECORDS) as ready:
                if callable(button):
                    button()
                else:
                    button.click()
            response = ready.value
            assert response.status == 200 and "no-store" in response.headers.get("cache-control", "")
            data = response.json()["result"]
            total = 102 if kind == "assignments" else 101
            assert (data["kind"], data["page"], data["page_size"], data["total"]) == (kind, number, 20, total)
            items = data[kind]
            assert len(items) == min(20, total - 20 * (number - 1))
            expect(rows).to_have_count(len(items))
            expect(overview).to_be_hidden()
            expect(page.locator("[data-score-assignment]:visible")).to_have_count(0)
            if kind == "assignments":
                for index, item in enumerate(items):
                    expect(rows.nth(index)).to_contain_text(item["title"])
            else:
                assert data["assignment_id"] == OLD
                for index, item in enumerate(items):
                    version = 101 - 20 * (number - 1) - index
                    assert item["submission_id"] == old[version-1] and item["version"] == version
                    expect(rows.nth(index)).to_contain_text(re.compile(rf"버전\s*{version}(?!\d)"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            return [item["assignment_id" if kind == "assignments" else "submission_id"] for item in items]

        def capture(name):
            panel.evaluate("el => el.scrollIntoView({block:'start'})")
            page.screenshot(path=output / f"{name}-{width}.png", animations="disabled")

        def jump(number):
            field = panel.get_by_test_id("records-page")
            field.fill(str(number))
            field.press("Enter")

        assigned = turn(toggle, "assignments", 1)
        for n in range(2, 7):
            assigned.extend(turn(forward, "assignments", n))
        assert len(set(assigned)) == len(assigned) == 102 and assigned[-1] == OLD
        assert turn(back, "assignments", 5) == assigned[80:100]
        assert turn(forward, "assignments", 6) == assigned[100:]
        closed = rows.filter(has_text=TITLE)
        expect(closed).to_contain_text(re.compile(r"60\s*/\s*100점"))
        expect(closed).to_contain_text(re.compile(r"100\s*/\s*100점"))
        capture("assignments")
        attempts = turn(closed.get_by_test_id("record-attempts"), "history", 1)
        for n in range(2, 7):
            attempts.extend(turn(forward, "history", n))
        assert attempts == old[::-1]
        expect(rows.first).to_contain_text(re.compile(r"100\s*/\s*100점"))
        feedback = f"/student/api/course/{pilot.COURSE}/submissions/{old[0]}"
        with page.expect_response(lambda r: urlsplit(r.url).path == feedback) as first_read:
            rows.first.get_by_role("button", name="평가 항목 보기", exact=True).click()
        assert first_read.value.status == 200
        details = rows.first.locator(f"#records-feedback-{old[0]}")
        expect(details.locator("h4")).to_contain_text("버전 1 · 평가 항목")
        details.locator("summary").first.click()
        expect(details.get_by_text(OBSERVATION, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        capture("history")
        trigger = rows.first.get_by_test_id("student-source-toggle")
        trigger.click()
        cancel = rows.first.get_by_test_id("student-source-cancel")
        expect(cancel).to_be_focused()
        expect(rows.first).to_contain_text("공용 PC")
        cancel.click()
        expect(trigger).to_be_focused()
        assert not downloads
        trigger.click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        capture("source")
        with page.expect_download() as saved, page.expect_response(lambda r: urlsplit(r.url).path == source_path) as result:
            rows.first.get_by_test_id("student-source-confirm").click()
        assert result.value.status == 200 and "no-store" in result.value.headers["cache-control"]
        assert downloads == [source_path]
        assert saved.value.suggested_filename == f"submission-v1-{old[0]}.zip"
        path = saved.value.path()
        assert result.value.headers["x-autograde-sha256"] == "sha256:" + sha256(path.read_bytes()).hexdigest()
        with zipfile.ZipFile(path) as z:
            assert z.namelist() == ["main.py"] and z.read("main.py") == b"print(1)\n"
        saved.value.delete()
        expect(trigger).to_be_focused()
        restore = panel.get_by_role("button", name="과제 목록으로 돌아가기", exact=True)
        assert turn(restore, "assignments", 6) == assigned[100:]
        expect(closed).to_be_visible()
        expect(panel.locator("h3").first).to_be_focused()
        expect(details).to_have_count(0)
        assert turn(lambda: jump(1), "assignments", 1) == assigned[:20]
        assert turn(lambda: jump(6), "assignments", 6) == assigned[100:]
        expect(closed).to_be_visible()
        classic_source(browser, origin, {"cookies": context.cookies(), "origins": []}, width, scheme, old[0])
        page.bring_to_front()
        page.get_by_role("button", name="로그아웃", exact=True).click()
        expect(login).to_be_visible()
        expect(panel).to_have_count(0)
        assert all(private not in page.content() for private in (TITLE, old[0], OBSERVATION))
        assert context.request.get(origin + RECORDS + "?kind=assignments&page=1").status == 401
        # Saving consent may also send a best-effort session reminder dismissal.
        privacy_writes = [consent, dismiss] if first_login and dismiss in writes else [consent]
        assert writes == ["/student/api/login", *(privacy_writes if first_login else []), "/student/api/logout"]
        assert not errors, errors
        return dict(width=width, scheme=scheme, assignments=len(assigned), versions=len(attempts),
                    latest=60, previous_best=100, earliest_version=1, logout_verified=True,
                    record_writes=0, pages_per_list=6, no_horizontal_overflow=True,
                    first_feedback=True, restored_page=6, direct_page=True, overview_hidden=True,
                    source_cancelled=True, source_downloads=1, source_version=1, source_verified=True,
                    html_source_verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next-port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.next_port <= 65535:
        parser.error("Enable assertions and use a non-privileged local port")
    output = args.output.absolute()
    with qa_run.attempt(output, ROOT.parent / "output") as (work, report):
        with sync_playwright() as pw:
            upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{args.next_port}", timeout=12000)
            assert upstream.get("/app/healthz", max_redirects=0).json()["service"] == "autograde-instructor-web"
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f"http://127.0.0.1:{port}"
            pilot.STUDENTS = 1
            fixture = pilot.PilotFixture(work)
            old = seed(fixture)
            with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
                views = [exercise(browser, upstream, origin, output, old, width, scheme, i == 0)
                         for i, (width, scheme) in enumerate(((1366, "light"), (375, "dark")))]
                report.update(chrome=browser.version, views=views)
            upstream.dispose()
        shots = {}
        for name in ("assignments", "history", "source"):
            for view in views:
                path = output / f"{name}-{view['width']}.png"
                raw = path.read_bytes()
                assert raw.startswith(b"\x89PNG\r\n\x1a\n")
                shots[path.name] = sha256(raw).hexdigest()
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(synthetic=True, passed=True, production_approved=False, screenshots=shots, temporary_file_bytes=size)
    print(json.dumps(json.loads((output / "summary.json").read_bytes()), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
