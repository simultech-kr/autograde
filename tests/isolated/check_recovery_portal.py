"""Exercise the recovery form and progress page on temporary, authenticated loopback portals only."""
from argparse import ArgumentParser
from base64 import b64encode
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sys
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests/integration")]
from scripts.maintenance import qa_run
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read
from test_instructor_grading_recovery import (
    IMAGE, INTERRUPTED, InstructorIdentityStore, _additional_interruption, interrupted, participation, portal, request,
)

COURSE = "come3105"
CANARY = "QA_PRIVATE_FAILURE"
WIDTHS = (320, 390, 768, 1100, 1101, 1366)


@contextmanager
def classroom(path):
    """Real HTTP and SQLite, with explicit worker transitions and no actual grader or Docker."""
    path.mkdir(mode=0o700)
    with contextmanager(portal.__wrapped__)(path, SimpleNamespace(param=IMAGE)) as fixture:
        web = fixture[0]
        assert web.server_address[0] == "127.0.0.1"
        ui, first, _ = interrupted(fixture, path, message=CANARY)
        ui.assignments.grading_runtime = "docker"
        state = ui.assignments.state
        with patch.object(participation, "NOW", datetime.now(timezone.utc) - timedelta(minutes=2)):
            second = _additional_interruption(state, "20260002")
            old = _additional_interruption(state, "20260003")
            participation.submit(state, participation.digest("access-come3105-20260003"), "asn_come3105",
                                 "newer_submission", course=COURSE, second=3)
            _additional_interruption(state, "20260004", "come2201")
        ids = InstructorIdentityStore(path / "instructors.sqlite3")
        ids.initialize()
        password = secrets.token_urlsafe(28)
        ids.create("teacher", "시험 교수자", "instructor", password)
        ids.set_grant("teacher", COURSE, allowed=True)
        ui.identities = ids
        fixture[2][COURSE]._instructor_authorizer = ids.authorize_course
        auth = "Basic " + b64encode(("teacher:" + password).encode()).decode()
        origin = web.public_base_url = ui.web_url = f"http://127.0.0.1:{web.server_port}"
        assert request(web, INTERRUPTED)[0] == 401
        assert request(web, INTERRUPTED.replace(COURSE, "come2201"), authorization=auth)[0] == 404
        yield origin, auth, state, first.submission_id, second.submission_id
        assert state.get_bundle_submission(old.submission_id) == old
        with state._connection() as db:
            retried = list(db.execute("SELECT submission_id, actor_id FROM bundle_grading_retries"))
            assert len(retried) == 2 and {r[0] for r in retried} == {first.submission_id, second.submission_id}
            assert {r[1] for r in retried} == {ids.authenticate(auth).user_id}


def layout(page, output, name, images):
    """Check both sides of the table/card breakpoint, then keep a small pair of synthetic examples."""
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("""() => {
            const root = document.documentElement;
            if (root.scrollWidth > root.clientWidth) return false;
            const controls = [...document.querySelectorAll('main input[type=checkbox],main button,main a')];
            return controls.filter(el => el.getClientRects().length).every(el => {
                const rect = el.getBoundingClientRect();
                return rect.left >= -1 && rect.right <= root.clientWidth + 1;
            });
        }"""), (name, width)
        if width in (390, 1366):
            filename = f"{name}-{width}.png"
            page.emulate_media(color_scheme="dark" if width == 390 else "light", reduced_motion="reduce")
            # Capture a single viewport. Chrome may tile a sticky header across
            # full-page images taken during responsive layout changes.
            # The site's min-height reserves 72px for a header that wraps on phones.
            # Use the visible content boundary rather than the extra page padding.
            extent = "() => Math.ceil(document.querySelector('main').getBoundingClientRect().bottom + scrollY)"
            height = page.evaluate(extent) + 32
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("window.scrollTo(0, 0)")
            assert page.evaluate(extent) <= height
            shot = page.screenshot(animations="disabled")
            _write(output / filename, shot)
            assert _read(output / filename, 2 << 20) == shot
            images[filename] = sha256(shot).hexdigest()


def check(browser, work, output, images, *, js):
    errors, responses, denied = [], [], []
    name = "script" if js else "fallback"
    with classroom(work / name) as (origin, auth, state, sid, other):
        url = origin + INTERRUPTED
        before = [state.get_bundle_receipt(key) for key in (sid, other)]

        def only_local(route):
            if not route.request.url.startswith(origin + "/"):
                denied.append(True)
                route.abort()
                return
            route.continue_(headers={**route.request.headers, "authorization": auth})

        with browser.new_context(locale="ko-KR", java_script_enabled=js, service_workers="block",
                                 accept_downloads=False, reduced_motion="reduce",
                                 viewport={"width": 1366 if js else 390, "height": 960}) as ctx:
            ctx.route("**/*", only_local)
            page = ctx.new_page()
            page.set_default_timeout(6500)
            page.on("pageerror", lambda _: errors.append(True))
            page.on("response", lambda r: responses.append((r.request.method, r.url, r.status)))
            response = page.goto(url)
            assert response.status == 200 and "no-store" in response.headers["cache-control"]
            main = page.get_by_role("main")
            expect(main).to_contain_text("20260003")
            expect(main).not_to_contain_text("20260004")
            assert CANARY not in page.content()
            form = main.locator("form:has(input[name=confirm])")
            choices = form.locator("input[name^=retry_]")
            confirm = form.locator("input[name=confirm]")
            submit = form.get_by_role("button", name="선택한 접수로 채점 복구", exact=True)
            expect(choices).to_have_count(2)
            expect(form.locator("input:checked")).to_have_count(0)
            if js:
                select = main.get_by_role("button", name="이 페이지 모두 선택", exact=True)
                clear = main.get_by_role("button", name="선택 해제", exact=True)
                expect(submit).to_be_disabled()
                expect(confirm).to_be_disabled()
                select.click()
                expect(main.locator("[data-recovery-count]")).to_contain_text("2건 선택")
                expect(confirm).not_to_be_checked()
                confirm.check()
                expect(submit).to_be_enabled()
                clear.click()
                expect(form.locator("input:checked")).to_have_count(0)
                choices.first.check()
                expect(main.locator("[data-recovery-count]")).to_contain_text("1건 선택")
                confirm.check()
                select.click()
                expect(confirm).not_to_be_checked()
                expect(submit).to_be_disabled()
                layout(page, output, "selection", images)
            else:
                for choice in choices.all():
                    choice.check()
            expect(form.locator("input:checked")).to_have_count(2)
            confirm.check()
            submit.click()
            page.wait_for_url(re.compile(re.escape(url + "/requests/") + r"[^/?#]+$"))
            receipt = page.url
            expect(main.get_by_role("heading", name="채점 복구 진행 상황", exact=True)).to_be_visible()
            progress = main.locator("[data-recovery-progress]")
            expect(progress.locator("[data-recovery-badge]")).to_have_text(["채점 대기", "채점 대기"])
            expect(progress.locator("[data-metric=pending]")).to_have_text("2")
            for key in ("20260001", "20260002"):
                expect(progress).to_contain_text(key)
            for key in ("20260003", "20260004", CANARY):
                expect(progress).not_to_contain_text(key)
            assert all(state.get_bundle_submission(k).state == "queued" for k in (sid, other))

            def advance():
                for key in (sid, other):
                    state.transition_bundle_submission(key, "running")
                state.record_bundle_graded_result(sid, result_id="result-recovered", score=8, max_score=10)
                state.publish_bundle_result(sid)
                state.transition_bundle_submission(other, "infra_failed",
                    failure_code="worker_interrupted", failure_message=CANARY)

            if js:
                with page.expect_response(receipt + "/status", timeout=14000) as pending:
                    advance()
                status = pending.value
                assert status.status == 200 and "no-store" in status.headers["cache-control"]
                assert all(key not in status.text() for key in ("20260001", "20260002", CANARY))
                assert all(set(row) == {"label", "tone", "newer"} for row in status.json()["rows"])
            else:
                advance()
                main.get_by_text("상태 새로고침", exact=True).first.click()
            expect(progress.locator("[data-metric=pending]")).to_have_text("0")
            expect(progress.locator("[data-metric=published]")).to_have_text("1")
            expect(progress.locator("[data-metric=attention]")).to_have_text("1")
            expect(progress.locator("[data-recovery-done]")).to_contain_text("1 / 2건")
            for student, label in (("20260001", "공개 완료"), ("20260002", "다시 중단")):
                row = progress.locator("tr").filter(has_text=student)
                expect(row.locator("[data-recovery-badge]")).to_have_text(label)
            if js:
                expect(progress.locator("[data-recovery-live]")).to_contain_text("자동 확인 종료")
                layout(page, output, "progress", images)
            assert CANARY not in page.content()
            assert page.url == receipt
            main.get_by_role("link", name="중단된 채점 목록", exact=True).first.click()
            page.wait_for_url(url)
            history = main.locator('[aria-label="최근 복구 요청"]')
            history.get_by_role("link").filter(has_text="2건").click()
            page.wait_for_url(receipt)
            expect(progress.locator("[data-metric=published]")).to_have_text("1")
            expect(progress.locator("[data-metric=attention]")).to_have_text("1")
            if js:
                issues = progress.get_by_role("checkbox", name="확인 필요만 보기")
                issues.check()
                expect(progress.locator("[data-recovery-badge]:visible")).to_have_text(["다시 중단"])
                issues.uncheck()
                expect(progress.locator("[data-recovery-badge]:visible")).to_have_count(2)
            assert [state.get_bundle_receipt(k) for k in (sid, other)] == before
            assert [(u, code) for method, u, code in responses if method == "POST"] == [(url, 303)]
            assert any(u == receipt and code == 200 for _, u, code in responses)
            assert not denied and not errors
    return dict(selected=2, excluded_older=1, posts=1, published=1, interrupted_again=1, original_receipts=True,
                status_polls=sum(u == receipt + "/status" for _, u, _ in responses), external_requests=0, errors=0)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        parser.error("Run with python -IB")
    os.umask(0o077)
    with qa_run.attempt(args.output, ROOT.parent / "output") as (work, report):
        images = {}
        with sync_playwright() as client:
            with client.chromium.launch(channel="chrome", chromium_sandbox=True,
                                        args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]) as browser:
                for js in (True, False):
                    report["javascript" if js else "fallback"] = check(browser, work, args.output, images, js=js)
                report.update(chrome=browser.version, widths=WIDTHS, images=images)
        report.update(synthetic=True, simulated_worker=True, production_approved=False, passed=True,
                      temporary_file_bytes=sum(f.stat().st_size for f in work.rglob("*") if f.is_file()))
    print(json.dumps(dict(passed=True, synthetic=True, screenshots=len(images))))


if __name__ == "__main__":
    main()
