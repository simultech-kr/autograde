"""Test the .39 administrator page offline with the actual update ZIP and Chrome."""
import argparse
import json
from pathlib import Path
import shutil
from subprocess import run
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from check_publication_start import check as check_common_controls


def check_current_release(page, html, archive):
    page.goto(html.as_uri())
    commands = page.locator("#commands")
    checks = page.locator("#items input")
    progress = page.locator("#progress")
    status = page.locator("#status-result")

    def choose(key, value):
        page.locator(f"input[name={key}][value={value}]").check()

    expect(page.locator("header")).to_contain_text("R10.49.39")
    expect(commands).to_be_hidden()
    expect(page.locator("#smoke")).to_be_hidden()
    picker = page.locator("#archive")
    picker.set_input_files(archive)
    expect(commands).to_be_visible()
    expect(page.locator("#installed-result")).to_have_text("installed_version=R10.49.38")
    expect(status).to_have_text("status=upgrade-available")
    expect(page.locator("#compatibility")).to_be_visible()
    expect(page.locator("#compatibility")).to_contain_text("performance-r10.49.38-r10.49.39")
    expect(page.locator("#edition-result")).to_have_text("edition=standard")
    expect(page.locator("#action")).to_contain_text("read -r")
    expect(page.locator("#items")).to_contain_text("이전 최고점")
    expect(page.locator("#items")).to_contain_text("이전 초안 공개")
    expect(checks).to_have_count(7)
    for i in range(7):
        checks.nth(i).check()
        expect(progress).to_have_text(f"{i+1} / 7개 확인")
    checks.first.uncheck()
    expect(progress).to_have_text("6 / 7개 확인")

    choose("edition", "google")
    expect(page.locator("#edition-result")).to_have_text("edition=google")
    expect(page.locator("#items")).to_contain_text("Google")
    expect(progress).to_have_text("0 / 8개 확인")
    checks.last.check()
    choose("route", "current")
    expect(page.locator("#installed-result")).to_have_text("installed_version=R10.49.39")
    expect(status).to_have_text("status=up-to-date")
    expect(page.locator("#compatibility")).to_be_hidden()
    expect(progress).to_have_text("0 / 6개 확인")
    checks.first.check()
    choose("route", "other")
    expect(page.locator("#steps")).to_contain_text("R10.49.38 갱신 도구")
    expect(page.locator("#steps")).to_contain_text("Git")
    expect(checks).to_have_count(0)
    expect(page.locator("#smoke")).to_be_hidden()
    expect(page.locator("#expected")).to_be_hidden()
    expect(status).to_be_empty()
    expect(page.locator("#first-check")).to_be_empty()
    choose("route", "new")
    expect(page.locator("#expected")).to_be_hidden()
    expect(progress).to_have_text("0 / 6개 확인")
    checks.first.check()
    picker.set_input_files(archive)
    expect(progress).to_have_text("0 / 6개 확인")
    checks.first.check()
    page.locator("#reset").click()
    expect(checks).to_have_count(0)
    expect(page.locator("#progress")).to_be_empty()
    expect(page.locator("#verdict")).to_have_attribute("data-state", "idle")
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert page.evaluate("document.cookie === ''")

    # Execute the browser's two read-only verification commands and each
    # fresh unpack verbatim. Never run commands against an existing deployment.
    picker.set_input_files(archive)
    expect(commands).to_be_visible()
    files = {}
    with ZipFile(archive) as package:
        for edition in ("standard", "google"):
            choose("edition", edition)
            with TemporaryDirectory() as dest:
                package.extractall(dest)
                for key in ("first-check", "action"):
                    block = page.locator("#" + key).inner_text()
                    output = run(["bash", "-ec", block], check=True, cwd=dest, capture_output=True, text=True)
                    lines = output.stdout.splitlines()
                    assert lines and all(row.endswith(": OK") for row in lines)
                    if key == "first-check":
                        assert len(lines) == len(package.namelist()) - 1
                    else:
                        files[edition] = len(lines)
        return {"outer_files": len(package.namelist()) - 1, "server_files": files}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("html", "archive", "dest"):
        args.add_argument(key, type=Path)
    opts = args.parse_args()
    # Never execute text from a page or ZIP supplied by an arbitrary caller.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts import build_performance_start
    if not __debug__:
        raise RuntimeError("Tests require assertions enabled.")
    with TemporaryDirectory() as tmp:
        html, archive = Path(tmp) / "START.html", Path(tmp) / build_performance_start.ARCHIVE
        shutil.copyfile(opts.archive, archive)
        reviewed = build_performance_start.build(archive, html)
        if opts.html.read_bytes() != html.read_bytes():
            raise ValueError("This page differs from the reviewed local build")
        run_checks(opts, html, archive, reviewed, build_performance_start.ARCHIVE_SHA256)


def run_checks(opts, html, archive, reviewed, digest):
    opts.dest.mkdir(exist_ok=False)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            context = browser.new_context(offline=True, locale="ko-KR")
            context.on("request", lambda r: errors.append("request") if not r.url.startswith("file:") else None)
            pages = []
            for _ in range(2):
                page = context.new_page()
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                pages.append(page)
            count = check_common_controls(pages[0], html, archive, opts.dest)
            unpack = check_current_release(pages[1], html, archive)
            assert not errors, errors
            result = {"chrome": browser.version, "layouts": count, "external_requests": 0,
                      "late_success_ignored": ["reset", "replace"],
                      "file_errors": ["size", "hash", "crypto unavailable", "crypto error"],
                      "checklist_cleared": ["edition", "route", "selection", "reset"],
                      "commands": unpack, "html_sha256": reviewed,
                      "archive_sha256": digest}
            data = json.dumps(result, ensure_ascii=False, indent=2)
            (opts.dest / "check.json").write_text(data + "\n", encoding="utf-8")
            print(data)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
