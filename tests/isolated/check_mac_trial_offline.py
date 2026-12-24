"""Exercise the packaged Mac fallback with the engine, server and network unavailable."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import plistlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from playwright.sync_api import Browser, expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from verify_python_browser_lab import LESSONS, execute, select, trace
finally:
    sys.path.pop(0)


ZIP_DIGEST = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
HTML_DIGEST = "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"


def check_archive(trial, source, scratch):
    archive = source / "release/Autograde-Python-Lab.zip"
    original = archive.read_bytes()
    assert sha256(original).hexdigest() == ZIP_DIGEST
    assert sha256(trial.offline_page(source)).hexdigest() == HTML_DIGEST
    copy = scratch / "copy/release" / archive.name
    copy.parent.mkdir(parents=True)
    copy.write_bytes(original)
    assert sha256(trial.offline_page(copy.parent.parent)).hexdigest() == HTML_DIGEST
    damaged = bytearray(original)
    damaged[len(damaged) // 2] ^= 1
    copy.write_bytes(damaged)
    try:
        trial.offline_page(copy.parent.parent)
    except trial.TrialError:
        pass
    else:
        raise AssertionError("Corrupted lab archive was accepted")
    assert archive.read_bytes() == original
    copy.write_bytes(original)
    return copy.parent.parent


@contextmanager
def observed_window(trial, source, downloads):
    # Attach before the application navigates, including its very first request.
    requests, errors = [], []
    create_context = Browser.new_context

    def watch(browser, *args, **kwargs):
        context = create_context(browser, *args, **kwargs)
        context.on("request", lambda r: requests.append(r.url))
        context.on("weberror", lambda _: errors.append("page"))
        context.on("page", lambda p: p.on("websocket", lambda _: errors.append("socket")))
        return context

    with patch.object(Browser, "new_context", watch):
        with trial.offline_window(source, downloads, headless=True) as page:
            url = page.url
            parts = urlsplit(url)
            assert parts.scheme == "file" and not parts.netloc
            html = Path(unquote(parts.path))
            assert sha256(html.read_bytes()).hexdigest() == HTML_DIGEST
            assert not page.evaluate("navigator.onLine")
            assert "오프라인" in page.title() and "성적 미반영" in page.title()
            expect(page.locator("html")).to_have_attribute("lang", "ko")
            expect(page.locator("#lessons button")).to_have_count(len(LESSONS))
            expect(page.locator("#title")).to_have_text(LESSONS[0][0])
            expect(page.locator("#history")).to_be_disabled()
            expect(page.locator("#count")).to_have_text("")
            assert not page.context.cookies()
            yield page
            assert url == page.url and len(page.context.pages) == 1
            assert not page.context.cookies()
    assert requests.count(url) >= 1
    assert all(r == url or r.startswith(("blob:", "data:")) for r in requests)
    assert not errors
    assert not html.exists() and not html.parent.exists()


def exercise(page, evidence):
    source = page.locator("#source")
    originals, corrected = [], []
    for index, (title, before, after, wrong, right) in enumerate(LESSONS):
        select(page, index)
        code = source.input_value()
        assert code.count(before) == 1, title
        originals.append(code)
        corrected.append(code.replace(before, after))
        execute(page, "2 / 3 통과")
        expect(page.locator("#expected")).to_have_text(right)
        expect(page.locator("#actual")).to_have_text(wrong)
        if not index:
            for width, theme in ((375, "dark"), (1366, "light")):
                page.set_viewport_size(dict(width=width, height=850))
                page.emulate_media(color_scheme=theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=evidence / f"practice-{width}.png", full_page=True, caret="initial")
            trace(page, False, evidence)
        source.fill(corrected[index])
        execute(page, "3 / 3 통과")
        expect(page.locator("#actual")).to_have_text(right)
        expect(page.locator("#status")).to_contain_text("이전 최고 2 / 3")
        if not index:
            trace(page, True, evidence)
    select(page, 0)
    expect(source).to_have_value(corrected[0])
    expect(page.locator("#count")).to_have_text("3 / 3 통과")
    page.screenshot(path=evidence / "corrected.png", full_page=True, caret="initial")
    return originals, corrected[0]


def save_and_clear(page, downloads, originals, answer):
    sentinel = downloads / "main.py"
    sentinel.write_bytes(b"# saved earlier\n")
    page.locator("#export").click()
    expect(page.locator("#body")).to_contain_text("공용 PC")
    page.keyboard.press("Escape")
    assert list(downloads.iterdir()) == [sentinel]
    page.locator("#export").click()
    with page.expect_download() as saved:
        page.locator("#modal .solid").click()
    assert saved.value.suggested_filename == "main.py" and not saved.value.failure()
    assert sentinel.read_bytes() == b"# saved earlier\n"
    path = downloads / "main-2.py"
    expect(page.locator("#status")).to_contain_text(path.name)
    assert path.read_bytes() == answer.encode("utf-8")
    page.locator("#clear").click()
    page.locator("#modal .solid").click()
    expect(page.locator("#modal")).to_be_hidden()
    for index, code in enumerate(originals):
        select(page, index)
        expect(page.locator("#source")).to_have_value(code)
        expect(page.locator("#history")).to_be_disabled()
        expect(page.locator("#count")).to_have_text("")
    return path


def check(root, evidence):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    evidence.mkdir(mode=0o700)
    with TemporaryDirectory() as temp, patch.object(trial, "docker_check", side_effect=AssertionError("engine")), \
            patch.object(trial, "running_class", side_effect=AssertionError("classroom")):
        scratch = Path(temp).resolve()
        stock_only = check_archive(trial, source, scratch)
        downloads = scratch / "downloads"
        downloads.mkdir(mode=0o700)
        with observed_window(trial, source, downloads) as page:
            originals, answer = exercise(page, evidence)
            path = save_and_clear(page, downloads, originals, answer)
            # Leave an unsaved edit as well, so reopening tests profile disposal.
            page.locator("#source").fill("# unsaved synthetic edit")
        assert path.read_bytes() == answer.encode("utf-8")
        # Only the release ZIP is present. No server source or Next.js build.
        with observed_window(trial, stock_only, downloads) as page:
            code = page.locator("#source")
            expect(code).to_have_value(originals[0])
            page.locator("#replace").click()
            page.locator("#codeFile").set_input_files(path)
            expect(page.locator("#importPreview")).to_be_visible()
            expect(code).to_have_value(originals[0])
            page.locator("#applyImport").click()
            expect(code).to_have_value(answer)
            expect(page.locator("#count")).to_have_text("")
            expect(page.locator("#history")).to_be_disabled()
            execute(page, "3 / 3 통과")
        trial.docker_check.assert_not_called()
        trial.running_class.assert_not_called()
    assert not scratch.exists()
    summary = dict(passed=True, release="R" + plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"], synthetic=True, local=True, production_approved=False,
                   application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                   archive_sha256=ZIP_DIGEST, lab_sha256=HTML_DIGEST, external_requests=0,
                   lessons=len(LESSONS), public_examples_passed=[2, 3], export_cancelled=True,
                   no_overwrite=True, cleared=True, reopened=True, manual_import=True,
                   no_server_files_needed=True, corrupted_archive_rejected=True, temporary_directories_removed=True)
    (evidence / "offline.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified four offline lessons, explicit export, fresh reopen, import, cleanup and tamper refusal")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
