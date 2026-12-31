"""Check the offline restore guide against fresh server exports from a disposable SQLite course."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT / "tests/unit"), str(ROOT)]
from autograde.semester_results import semester_report
from check_restore_check_guide import _private, _select
from scripts.qa_files import _read
from test_bundle_platform_state import COURSE
from test_instructor_submission_downloads import downloads
from test_semester_downloads import semester


def exercise(page, scratch):
    service, first, second, old, latest, _ = semester.__wrapped__(downloads.__wrapped__(scratch))
    assert service.cache_root.resolve().is_relative_to(scratch.resolve())
    private = [first.student_key, second.student_key, COURSE, old, latest, "main.cpp", "picture.bin",
               "previous code", "latest code", "brcp_test_", "bundle_asn_01"]
    exports = set()

    def choose(slot, key=None):
        # Each download gets a fresh server snapshot, even with unchanged grades.
        pair = []
        for policy in (("best", "latest") if slot == "before" else ("latest", "best")):
            report = semester_report(service.state, COURSE, policy=policy, student_keys=[key] if key else None)
            assert len(report["assignments"]) == 1
            expected = {key} if key else {first.student_key, second.student_key}
            assert {row["student_key"] for row in report["students"]} == expected
            archive = service.semester(COURSE, report)
            data = archive["path"].read_bytes()
            digest = "sha256:" + sha256(data).hexdigest()
            assert digest == archive["sha256"] and digest not in exports
            exports.add(digest)
            pair.append(data)
        _select(page, slot, pair)
        expect(page.locator(f"#{slot}.ready")).to_be_visible(timeout=12000)
        _private(page)
        assert page.evaluate("""markers => {
            const html = document.querySelector('main').outerHTML;
            return !markers.some(s => html.includes(s));
        }""", private)

    def verify(reason, status, students, submissions, message):
        expect(page.locator(".pair.ready")).to_have_count(2)
        expect(page.locator("#result")).to_have_attribute("data-reason", reason)
        expect(page.locator("#result")).to_have_attribute("data-status", status)
        expect(page.locator("#summary")).to_contain_text(message)
        expect(page.locator("#print")).to_be_enabled()
        expect(page.locator("#totals strong")).to_have_text([
            f"복원 {when} · {students}명 · 과제 1개" for when in ("전", "후")])
        expect(page.locator("#totals p")).to_have_text([
            f"최신 제출 {submissions}건 · 공개 최고점 {submissions}건"] * 2)

    def clear():
        page.locator("#clear").click()
        expect(page.locator("#result")).to_have_attribute("data-reason", "waiting")
        expect(page.locator("#totals")).to_be_hidden()
        expect(page.locator("#print")).to_be_disabled()
        _private(page)

    # A prior published score exists while the newest receipt is still pending.
    choose("before")
    choose("after")
    verify("matched", "warning", 2, 1, "점검할 항목")

    # Publish the resubmission, leaving both membership and submission counts unchanged.
    service.state.transition_bundle_submission(latest, "queued")
    service.state.transition_bundle_submission(latest, "running")
    service.state.record_bundle_graded_result(latest, result_id="graded-new", score=9, max_score=10)
    service.state.publish_bundle_result(latest)
    choose("after")
    verify("changed", "warning", 2, 1, "달라졌습니다")
    clear()

    for key, status, count, text in ((first.student_key, "pass", 1, "일치합니다"),
                                     (second.student_key, "warning", 0, "부족합니다")):
        choose("before", key)
        choose("after", key)
        verify("matched", status, 1, count, text)
        clear()
    assert len(exports) == 14
    return len(exports)


def check(path):
    assert path.is_absolute() and path.resolve(strict=True) == path and path.suffix == ".html"
    source = _read(path, 4 << 20)
    uri, errors = path.as_uri(), []
    with TemporaryDirectory(prefix="ag-restore-exports-") as temp, sync_playwright() as pw:
        # Export storage disallows symlinked ancestors, including the macOS /var alias.
        scratch = Path(temp).resolve(strict=True) / "course"
        scratch.mkdir()
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=temp) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url == uri else r.abort())
            ctx.on("request", lambda r: errors.append("request") if r.url != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(6000)
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("console", lambda event: errors.append("console") if event.type == "error" else None)
            page.on("download", lambda _: errors.append("download"))
            page.on("websocket", lambda _: errors.append("socket"))
            page.goto(uri)
            count = exercise(page, scratch)
            assert not ctx.cookies() and len(ctx.pages) == 1 and not errors, errors
            version = browser.version
            ctx.close()
    assert not os.path.lexists(temp) and _read(path, 4 << 20) == source
    return dict(passed=True, production_approved=False, synthetic=True, students=2, chrome=version,
                page_sha256=sha256(source).hexdigest(), external_requests=0, temporary_removed=True,
                no_persistent_data=True, server_exports=count, comparisons=4,
                pending="matched_warning", publication="changed", published_only="matched_pass",
                unsubmitted_only="matched_warning")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--page", type=Path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().page), sort_keys=True, indent=2))
