"""Exercise the actual login-protected operations UI with two disposable failed receipts."""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import socket
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from unittest.mock import patch
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_operations_board import (bundle, STATUS, build_fixture, create_server, SharedCourseWorker,
                                    PlatformStateStore, ResultPolicy)
from autograde.platform_service import StudentPlatformService, BundleStore
from autograde.operations_interruptions import PATH
from autograde.platform_bundle_worker import GRADING_BUDGET_MESSAGE

WIDTHS = (320, 360, 390, 600, 768, 900, 1024, 1366)
THEMES = ("light", "dark")


@contextmanager
def classroom():
    with TemporaryDirectory(prefix="interruptions-") as folder:
        with socket.socket() as port:
            port.bind(("127.0.0.1", 0))
            address = port.getsockname()
        root = Path(folder).resolve()
        origin = "http://%s:%d" % address
        facade = build_fixture(root, origin)
        web = facade.instructor
        ops = web.operations
        store = PlatformStateStore(ops.paths.database)
        worker = SharedCourseWorker(store, {}, worker_count=4)
        worker.pool_status = lambda: (True, 4, 4)
        ops.workers = [worker, SimpleNamespace(healthy=True)]
        # Only the normal queue and review paths are exercised. No worker is started.
        web.assignments.grading_runtime = "docker"
        archives = BundleStore(ops.paths.root / "bundles")
        service = StudentPlatformService(state=store, server_secret=web.secret, course_key=bundle.COURSE,
                                         public_base_url=origin, bundle_store=archives,
                                         instructor_authorizer=web.identities.authorize_course)

        def review(key, auth, sid, index, **options):
            assert key == bundle.COURSE
            return service.instructor_submission_page(auth, sid, index, fragment=True, **options)

        web.submission_review = review
        with store._write() as db:
            db.execute("""INSERT INTO admin_courses(course_key,code,name,year,semester,section,status,created_at,updated_at)
                          VALUES (?,?,?,2026,'2학기','01분반','active','now','now')""",
                       (bundle.COURSE, "CSE101", "파이썬 프로그래밍 실습"))
        source = root / "sample"
        source.mkdir()
        now = datetime.now(timezone.utc) - timedelta(minutes=5)
        with patch.object(bundle, "NOW", now):
            student = bundle.BundleFixture(store, student_key="private-student")
            student.assignment(opens_at=now, due_at=None, result_policy=ResultPolicy.MANUAL)
            for i in (1, 2):
                at = now + timedelta(minutes=i)
                (source / "main.py").write_text(f"print({i})\n", encoding="utf-8")
                artifact = archives.create_from_directory(source, kind="submission")
                sid = f"bsub_{i:024d}"
                store.create_accepted_bundle_submission(
                    submission_id=sid, receipt_id=f"brcp_{i:024d}", access_token_hash=student.token,
                    course_key=bundle.COURSE, assignment_id="bundle_asn_01", idempotency_key=f"fixture-sub-{i}",
                    request_hash=bundle.verifier("f"), source_path=str(artifact.path), source_digest=artifact.digest,
                    source_size_bytes=artifact.compressed_bytes, max_outstanding_per_student=3, max_daily_per_student=50, at=at)
                store.transition_bundle_submission(sid, "queued", at=at)
            store.transition_bundle_submission(sid, "running", at=at)
        server = create_server(address, facade, public_base_url=origin)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield origin + "/student/fixture-login", store, ops
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


def examine(page, selector, title, shots):
    for theme in THEMES:
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 940})
            node = page.locator(selector)
            expect(node).to_be_visible()
            assert page.evaluate("""selector => {
              const root = document.querySelector(selector);
              const bad = el => {
                // In the stacked layout, a clipped one-pixel header remains for screen readers.
                const head = el.closest('thead');
                if (head && getComputedStyle(head).clipPath === 'inset(50%)' && head.clientWidth <= 1) return false;
                const rect = el.getBoundingClientRect();
                return rect.width && (rect.left < -1 || rect.right > innerWidth + 1 ||
                    el.scrollWidth > el.clientWidth + 1);
              };
              return document.documentElement.scrollWidth <= innerWidth && !bad(root)
                && ![...root.querySelectorAll('th,td,button,a.ui-action,div.cell-value')].some(bad);
            }""", selector), (title, theme, width)
            if (theme, width) in (("dark", 390), ("light", 1366)) and title in ("board", "courses"):
                page.evaluate("window.scrollTo(0,0)")
                shots[f"{title}-{theme}"] = page.screenshot()
    page.set_viewport_size({"width": 1366, "height": 940})


def main():
    errors, shots, visited = [], {}, []
    with classroom() as (login, store, ops), sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", chromium_sandbox=True) as browser:
        base = login.split("/student/fixture-login")[0]

        def local(route):
            if urlsplit(route.request.url).netloc == urlsplit(base).netloc:
                return route.continue_()
            errors.append("external")
            route.abort()

        def check_response(response):
            if response.request.resource_type in ("document", "fetch"):
                if response.status >= 400 or "no-store" not in response.headers.get("cache-control", ""):
                    errors.append((response.status, response.request.resource_type))
                visited.append((response.request.method, urlsplit(response.url).path, response.status))

        context = browser.new_context(service_workers="block", accept_downloads=False)
        context.route("**/*", local)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda _: errors.append("javascript"))
        page.on("response", check_response)
        assert page.goto(login).status == 200
        target = f"/courses/{bundle.COURSE}/instructor/submissions/interrupted"
        jump = page.locator(f'a[href="{PATH}"]')
        expect(jump).to_have_text("수업별 채점 중단 확인")
        expect(page.locator("[data-ops-issue=grading_interrupted]")).to_have_count(0)
        store.transition_bundle_submission(f"bsub_{1:024d}", "running")
        records = []
        for n, failure, note in ((1, "worker_interrupted", "never-export-me"),
                                 (2, "sandbox_execution_failed", GRADING_BUDGET_MESSAGE)):
            sid = f"bsub_{n:024d}"
            records.append(store.transition_bundle_submission(sid, "infra_failed", failure_code=failure,
                                                               failure_message=note, at=datetime.now(timezone.utc)))
        with page.expect_response(base + STATUS) as pending:
            page.locator("[data-ops-reload]").click()
        payload = pending.value.text()
        assert not any(s in payload for s in ("bsub_", "private-student", "never-export-me", "CSE101", bundle.COURSE))
        expect(page.locator("[data-ops-issue=grading_interrupted]")).to_be_visible()
        expect(page.locator("[data-ops-flow]")).to_have_text("채점 중단")
        examine(page, "[data-ops-board]", "board", shots)
        jump.focus()
        jump.press("Enter")
        expect(page).to_have_url(base + PATH)
        expect(page.locator("body")).to_contain_text("미해결 2건")
        expect(page.locator("body")).to_contain_text("전체 시간 부족 1건")
        assert all(term not in page.content() for term in ("bsub_", "private-student", "never-export-me"))
        examine(page, ".result-table", "courses", shots)
        page.locator(f'a[href="{target}"]').click()
        expect(page).to_have_url(base + target)
        expect(page.locator("body")).to_contain_text("전체 채점 시간 부족")
        expect(page.locator("body")).to_contain_text("작업자 중단")
        expect(page.locator("body")).to_contain_text("private-student")
        assert "never-export-me" not in page.content()
        examine(page, ".result-table", "course", shots)
        receipts = [store.get_bundle_receipt(r.submission_id) for r in records]
        for i, record in enumerate(reversed(records)):
            detail = target.removesuffix("interrupted") + record.submission_id
            page.locator(f'a[href="{detail}"]').filter(has_text="답안·복구 확인").click()
            expect(page).to_have_url(base + detail)
            expect(page.locator("body")).to_contain_text("main.py")
            expect(page.locator("body")).to_contain_text("마감이 지났어도 접수 시각과 제출 횟수는 그대로 유지됩니다")
            form = page.locator(f'form[action="{detail}/retry"]')
            form.locator("input[name=confirm]").check()
            form.get_by_role("button", name="이 접수로 채점 복구").click()
            expect(page.locator("body")).to_contain_text("원래 접수로 채점 복구를 1회 요청했습니다")
            assert ops.snapshot()["grading"]["queued"] == i + 1
            page.goto(base + PATH)
            if not i:
                expect(page.locator("body")).to_contain_text("미해결 1건")
                page.locator(f'a[href="{target}"]').click()
        assert receipts == [store.get_bundle_receipt(r.submission_id) for r in records]
        with store._write() as db:
            assert db.execute("SELECT COUNT(*) FROM bundle_submission_receipts").fetchone()[0] == 2
        expect(page.locator("body")).to_contain_text("현재 미해결 채점 중단이 없습니다")
        page.get_by_role("link", name="서버·실습실 운영으로", exact=True).click()
        expect(page.locator("[data-ops-issue=grading_interrupted]")).to_have_count(0)
        expect(page.locator("[data-ops-flow]")).to_have_text("채점 시작 대기")
        assert ops.snapshot()["grading"]["queued"] == 2
        context.close()
        static = browser.new_page(java_script_enabled=False)
        static.route("**/*", local)
        static.on("response", check_response)
        static.goto(login)
        static.locator(f'a[href="{PATH}"]').click()
        expect(static.locator("body")).to_contain_text("현재 미해결 채점 중단이 없습니다")
        static.close()
        assert not errors, errors
        assert [item for item in visited if item[0] != "GET" and item != ("POST", "/instructor/session/status", 200)] == [
            ("POST", target.removesuffix("interrupted") + r.submission_id + "/retry", 303)
            for r in reversed(records)], visited
        version = browser.version
    return (dict(passed=True, synthetic=True, production_approved=False, server="loopback",
                 js_refresh=True, keyboard=True, static_navigation=True, chrome=version,
                 themes=THEMES, widths=WIDTHS, layouts=len(THEMES)*len(WIDTHS)*3,
                 external_requests=0, reported=2, workers=1, budget=1, after_recovery_queued=2,
                 receipt_count_preserved=True, mutations_from_browser=2), shots)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    assert sys.flags.isolated and sys.dont_write_bytecode and __debug__
    os.umask(0o077)
    details, images = main()
    if args.screens:
        args.screens.mkdir(mode=0o700)
        for name, data in images.items():
            with (args.screens / (name + ".png")).open("xb") as stream:
                stream.write(data)
    print(json.dumps(details, sort_keys=True, indent=2))
