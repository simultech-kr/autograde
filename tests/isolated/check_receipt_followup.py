"""Exercise receipt recovery in headless Chrome against a local production Next build.

    python -IB tests/isolated/check_receipt_followup.py --next-port 18185
    python -IB tests/isolated/check_receipt_followup.py --build-trial build/receipt-trial

Requires pytest, Playwright and Google Chrome. Each case uses a fresh synthetic
student, SQLite store and loopback HTTP server. Only the grade and the transport
failure are injected. No student code is run and no credentials go to Next.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / name) for name in ("src", "scripts", "tests/unit", ".")]
import check_nextjs_pilot as pilot
import test_python_web_submission as fixture
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path


def check(browser, upstream, mode, room, origin):
    errors, posts = [], []
    receipt, expected_lookup = {}, {}
    failed_at = elapsed = None
    session_actions = {origin + "/student/api/login", origin + "/student/api/privacy/dismiss"}

    def intercept(route):
        nonlocal failed_at, elapsed
        req = route.request
        if req.url.startswith(origin + "/app/") and req.method == "GET":
            response = upstream.get(req.url[len(origin):], max_redirects=0)
            route.fulfill(response=response)
            response.dispose()
            return
        if req.url != origin + fixture.SUBMIT:
            if req.url.startswith(origin + "/student/api/") and (
                req.method == "GET" or (req.method == "POST" and req.url in session_actions)
            ):
                route.continue_()
            else:
                errors.append(f"unexpected {req.method} {urlsplit(req.url).path}")
                route.abort()
            return

        fields = parse_qs(req.post_data or "", keep_blank_values=True, strict_parsing=True)
        posts.append(set(fields))
        assert req.method == "POST"
        if len(posts) == 1:
            assert posts[0] == {"csrf", "revision", "request_id", "source"}
            assert all(len(v) == 1 and v[0] for v in fields.values())
            assert fields["source"] == [fixture.encode(fixture.SOURCE)]
            expected_lookup.update(csrf=fields["csrf"], request_id=fields["request_id"], action=["lookup"])
            if mode == "unavailable":
                failed_at = monotonic()
                route.fulfill(status=503, headers={"Retry-After": "4"},
                              json={"error": {"code": "submission_unavailable", "message": "Unavailable"}})
                return
            response = route.fetch(max_redirects=0)
            assert response.status == 202
            receipt.update(response.json()["result"])
            assert not receipt["replayed"]
            response.dispose()
            # Supply the synthetic grader verdict while Chrome is waiting for the receipt.
            sid = receipt["submission_id"]
            state = room.admin.state
            state.transition_bundle_submission(sid, "queued")
            state.transition_bundle_submission(sid, "running")
            state.record_bundle_graded_result(sid, result_id="result_01", score=3, max_score=4)
            state.publish_bundle_result(sid)
            failed_at = monotonic()
            route.abort("connectionreset")
            return
        # Never forward a second answer, a changed request ID or an extra lookup.
        if len(posts) != 2 or fields != expected_lookup or mode == "navigate":
            errors.append("unexpected follow-up")
            route.abort()
            return
        elapsed = monotonic() - failed_at
        response = route.fetch(max_redirects=0)
        if mode == "unavailable":
            assert response.status == 404 and response.json()["error"]["code"] == "receipt_not_found"
        else:
            assert response.status == 200 and response.json()["result"] == dict(receipt, replayed=True)
        route.fulfill(response=response)
        response.dispose()

    mobile = mode in ("automatic", "unavailable")
    with browser.new_context(viewport={"width": 375 if mobile else 1280, "height": 850},
                             color_scheme="dark" if mobile else "light",
                             reduced_motion="reduce", service_workers="block") as context:
        context.route("**/*", intercept)
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda _: errors.append("pageerror"))
        get = page.get_by_test_id
        page.goto(f"{origin}/app/student?course_key={fixture.COURSE}")
        page.locator("form input[name=student_key]").fill(fixture.KEY)
        page.locator("form input[name=password]").fill(fixture.PERSONAL_PASSWORD)
        page.locator("form:has(input[name=student_key]) button").first.click()
        page.get_by_role("button", name="나중에 선택하고 닫기").click()
        card = page.locator(f'article[data-assignment="{fixture.RELEASE}"]')
        card.get_by_test_id("web-submission-open").click()
        get("web-submission-file").set_input_files(
            {"name": "main.py", "mimeType": "text/x-python", "buffer": fixture.SOURCE})
        expect(get("web-submission-preview")).to_be_visible()
        get("web-submission-confirm").check()
        get("web-submission-send").click()
        issue = get("web-receipt-issue")
        expect(issue).to_contain_text("자동으로 조회")
        lookup = get("web-receipt-lookup")
        progress = get("web-submission-receipt")
        expect(progress).to_have_count(0)
        assert len(posts) == 1
        if mode == "unavailable":
            expect(lookup).to_be_disabled()
            expect(get("web-receipt-review")).to_be_visible(timeout=10_000)
            assert elapsed >= 4
            expect(lookup).to_be_enabled()
            page.wait_for_timeout(4_500)
            expect(progress).to_have_count(0)
            fixture.assert_no_receipt(room)
        elif mode == "navigate":
            page.get_by_role("navigation", name="학생 메뉴").get_by_role("link", name="내 수업").click()
            expect(issue).not_to_contain_text("자동으로 조회")
            page.wait_for_timeout(4_500)
            expect(progress).to_have_count(0)
            expect(lookup).to_be_enabled()
        else:
            if mode == "manual":
                lookup.click()
            expect(progress).to_have_attribute("data-submission-id", receipt["submission_id"], timeout=10_000)
            expect(progress.get_by_role("status")).to_contain_text("3 / 4점")
            expect(issue).to_have_count(0)
            if mode == "manual":
                assert elapsed < 2  # The click took effect before the automatic timer.
                page.wait_for_timeout(4_500)
            else:
                assert elapsed >= 2
        assert not errors, (mode, errors)
        assert len(posts) == (1 if mode == "navigate" else 2)
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        if receipt:
            assert room.notifications == [receipt["submission_id"]]
        with room.admin.state._connection() as db:
            count = db.execute("SELECT COUNT(*) FROM bundle_submission_receipts").fetchone()[0]
        assert count == (0 if mode == "unavailable" else 1)
        return {"source_posts": sum("source" in p for p in posts), "lookup_posts": len(posts) - 1,
                "delay_ms": round(elapsed * 1000) if elapsed is not None else None,
                "receipts": count, "notifications": len(room.notifications)}


def exercise(port):
    results = {}
    with sync_playwright() as pw:
        upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{port}", timeout=10_000)
        health = upstream.get("/app/healthz", max_redirects=0)
        assert health.ok and health.json()["service"] == "autograde-instructor-web"
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for mode in ("automatic", "manual", "navigate", "unavailable"):
                with TemporaryDirectory(prefix="receipt-check-") as root, pytest.MonkeyPatch.context() as patch:
                    with socket.socket() as listener:
                        listener.bind(("127.0.0.1", 0))
                        port = listener.getsockname()[1]
                    origin = f"http://127.0.0.1:{port}"
                    patch.setattr(fixture, "WEB", origin)
                    patch.setattr(fixture, "API", origin)
                    publish = fixture.publish.__wrapped__(Path(root), patch)
                    room = fixture.classroom.__wrapped__(publish, None)
                    fixture.login(room.portal)
                    fixture.grant(room)
                    with pilot.serving(room.portal, origin, port):
                        results[mode] = check(browser, upstream, mode, room, origin)
        upstream.dispose()
    return {"ok": True, "synthetic_grade": True, "checks": results}


@contextmanager
def trial_server(work):
    # Reuse the installed toolchain, never the developer's .next, .env or runtime.
    original = ROOT / "web"
    web = work / "web"
    web.mkdir()
    for name in ("src", "tests"):
        source = original / name
        if source.is_symlink() or any(path.is_symlink() for path in source.rglob("*")):
            raise ValueError("Unexpected link in web sources")
        shutil.copytree(source, web / name)
    for name in ("package.json", "package-lock.json", "tsconfig.json", "next.config.ts", "next-env.d.ts"):
        shutil.copyfile(original / name, web / name)
    shared = work / "src/autograde"
    shared.mkdir(parents=True)
    for name in ("web_tokens.css", "instructor_seat.js"):
        shutil.copyfile(ROOT / "src/autograde" / name, shared / name)
    (web / "node_modules").symlink_to((original / "node_modules").resolve(strict=True), target_is_directory=True)
    env = dict(PATH=os.environ["PATH"], HOME=str(work), NEXT_TELEMETRY_DISABLED="1")
    command = ["node", "node_modules/next/dist/bin/next"]
    with (work / "build.log").open("xb") as log:
        subprocess.run([*command, "build", "--webpack"], cwd=web, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True)
        assert (web / ".next/BUILD_ID").read_text().strip()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        process = subprocess.Popen([*command, "start", "-H", "127.0.0.1", "-p", str(port)],
                                   cwd=web, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            limit = monotonic() + 30
            while process.poll() is None and monotonic() < limit:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    conn.request("GET", "/app/healthz")
                    if conn.getresponse().status == 200:
                        break
                except OSError:
                    sleep(.1)
                finally:
                    conn.close()
            else:
                raise RuntimeError("Temporary Next server did not become ready")
            yield port
            assert process.poll() is None
        finally:
            process.terminate()
            process.wait(timeout=20)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--next-port", type=int)
    source.add_argument("--build-trial", type=_cli_path, help="New directory under build/ for an isolated build and checks.")
    parser.add_argument("--output", type=Path, help="Optional new JSON file with --next-port only.")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    if args.build_trial:
        if (args.output or not sys.flags.isolated or not sys.dont_write_bytecode or os.name != "posix"
                or os.geteuid() == 0 or args.build_trial.parent != ROOT / "build"):
            parser.error("Use python -IB as a normal user and --build-trial build/NEW_DIRECTORY only.")
        with attempt(args.build_trial, ROOT / "web") as (work, report):
            with trial_server(work) as port:
                result = exercise(port)
            size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
            report.update(passed=True, production_approved=False, temporary_file_bytes=size, **result)
        print((args.build_trial / "summary.json").read_text())
        return
    if not 1024 <= args.next_port <= 65535:
        parser.error("Use a port in 1024..65535.")
    report = json.dumps(exercise(args.next_port), indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(report + "\n")
    print(report)


if __name__ == "__main__":
    os.umask(0o077)
    main()
