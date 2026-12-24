"""Mac-only, opt-in rehearsal of the offline bicycle answer → official Docker result.

Run with Python 3.12 and the repository's pytest + Playwright dependencies:
    python3.12 -IB tests/isolated/python_feedback_live_transfer.py \
        --kit /path/to/Autograde-Python-Class.zip --answer /path/to/main.py
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path
import platform
import runpy
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile


# Verified R10.27 classroom included unchanged in the R10.28 teacher release.
KIT_SHA256 = "976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a"


def _unpack(kit: Path, destination: Path) -> None:
    if kit.is_symlink() or not kit.is_file() or kit.stat().st_size > 64 * 1024**2:
        raise ValueError("Expected the original R10.28 instructor ZIP")
    data = kit.read_bytes()
    if hashlib.sha256(data).hexdigest() != KIT_SHA256:
        raise ValueError("This is not the reviewed Autograde-Python-Class.zip")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(destination)
        for entry in archive.infolist():
            (destination / entry.filename).chmod(stat.S_IMODE(entry.external_attr >> 16))


def _answer(path: Path) -> str:
    if (path.is_symlink() or path.suffix.lower() != ".py" or not path.is_file()
            or not 0 < path.stat().st_size <= 524288):
        raise ValueError("Expected one UTF-8 .py file up to 512 KiB")
    source = path.read_text(encoding="utf-8-sig")
    if not source.strip() or "\0" in source:
        raise ValueError("Expected a nonempty Python source file")
    return source


def _transfer(page, answer, source):
    from playwright.sync_api import expect

    expect(page.locator("#submitted")).to_have_text("2")
    page.locator('[data-next="1"]').click()
    page.locator("#first").click()
    expect(page.locator("#score")).to_contain_text("60점", timeout=150_000)
    expect(page.locator("#feedback")).to_contain_text("예상한 정수")
    first = page.locator("#receiptNumber").text_content()
    assert first.startswith("bsub_")
    print("990003 · guided submission graded 60/100", flush=True)
    page.locator("#editGuided").click()
    editor = page.locator("#code")
    expect(editor).to_be_visible(timeout=20_000)
    partial = editor.input_value()
    assert "blocks = extra_minutes // 10" in partial and source != partial
    expect(page.locator("#second")).to_be_hidden()

    def apply():
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Python 파일 가져오기").click()
        picker.value.set_files(answer)
        expect(page.locator("#importPreview")).to_be_visible()
        assert page.locator("#importSource").text_content() == source
        expect(page.locator("#importFile")).to_contain_text(answer.name)
        assert editor.input_value() == partial
        page.get_by_role("button", name="편집기에 적용").click()
        assert editor.input_value() == source
        expect(page.locator("#importStatus")).to_contain_text("아직 제출하지 않았습니다")
        expect(page.locator("#current")).to_have_text("1회 제출 · 이번 60점")
        assert page.locator("#receiptNumber").text_content() == first

    apply()
    page.get_by_role("button", name="가져오기 취소").click()
    assert editor.input_value() == partial
    apply()
    print("Local file preview, undo and reimport preserved the first receipt", flush=True)
    page.locator("#submitCode").click()
    expect(page.locator("#score")).to_contain_text("100점 · 이전 최고 60점", timeout=150_000)
    expect(page.locator("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점")
    expect(page.locator("#checks summary").filter(has_text="20/20점")).to_have_count(5)
    second = page.locator("#receiptNumber").text_content()
    assert second.startswith("bsub_") and second != first
    return second


def _exercise(tmp: Path, folder: Path, answer: Path, source: str, env: dict, browser, helpers) -> None:
    import termios
    from playwright.sync_api import expect

    master, slave = os.openpty()
    attrs = termios.tcgetattr(slave)
    attrs[3] &= ~termios.ECHO
    termios.tcsetattr(slave, termios.TCSANOW, attrs)
    with (os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave, "r") as terminal,
          subprocess.Popen([folder / "Start.command"], cwd=tmp, env=env, stdin=terminal,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                           start_new_session=True) as child):
        try:
            terminal.close()
            handoffs = helpers["_browser_handoffs"](child)
            page = browser.new_page(locale="ko-KR", service_workers="block")
            helpers["_start_page"](handoffs, page)
            second = _transfer(page, answer, source)
            page.close()
            keyboard.write(b"R\n")
            page = browser.new_page(locale="ko-KR", service_workers="block")
            helpers["_start_page"](handoffs, page, timeout=15)
            page.locator("#openWork").click()
            expect(page.locator("#code")).to_be_visible()
            assert page.locator("#code").input_value() == source
            assert page.locator("#receiptNumber").text_content() == second
            expect(page.locator("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점")
            print("New browser session restored imported code, latest 100, previous best 60", flush=True)
            helpers["_compare_student_attempts"](page, tmp)
            print("Student login, +40, both versions, hints and logout verified", flush=True)
            helpers["_review_remaining_student"](browser, page)
            print("Instructor review identified 990003 among the improved students", flush=True)
            page.locator("#end").click()
            page.locator("#confirm").click()
            expect(page.locator("#message")).to_contain_text("종료")
            assert child.wait(timeout=30) == 0
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=40)


def rehearse(kit: Path, answer: Path, channel="chrome") -> None:
    if not __debug__ or sys.platform != "darwin" or platform.machine() != "arm64":
        raise RuntimeError("Run on an Apple Silicon Mac with Python assertions enabled")
    source = _answer(answer)
    from playwright.sync_api import sync_playwright

    helpers = runpy.run_path(str(Path(__file__).with_name("test_python_offline_kit.py")))
    with TemporaryDirectory(prefix="ag-transfer-") as name:
        tmp = Path(name).resolve()
        folder = tmp / "교수자 수업 자료"
        _unpack(kit, folder)
        home, scratch = tmp / "home", tmp / "temp"
        home.mkdir(mode=0o700)
        scratch.mkdir(mode=0o700)
        proxy = "http://127.0.0.1:1"
        env = dict(os.environ, HOME=str(home), TMPDIR=str(scratch),
                   DOCKER_CONFIG=os.environ.get("DOCKER_CONFIG") or str(Path.home() / ".docker"),
                   BROWSER="/bin/echo %s", HTTP_PROXY=proxy, HTTPS_PROXY=proxy,
                   ALL_PROXY=proxy, NO_PROXY="localhost,127.0.0.1", PIP_INDEX_URL=proxy)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=channel, headless=True)
            try:
                _exercise(tmp, folder, answer.absolute(), source, env, browser, helpers)
            finally:
                browser.close()
        assert not list(scratch.glob("autograde-python-demo-*"))
    assert not tmp.exists()
    print("Classroom exited and disposable files removed", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--answer", type=Path, required=True)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    rehearse(args.kit, args.answer, args.channel)


if __name__ == "__main__":
    main()
