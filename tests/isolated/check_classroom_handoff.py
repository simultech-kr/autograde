"""Check the reviewed, offline faculty kit in a fresh directory. No server needed."""
from argparse import ArgumentParser
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


EVIDENCE = Path(__file__).resolve().parents[2] / "docs/operations/evidence/python-classroom-1049-41"
NAME = "Autograde-Python-Setup-R10.49.41"


def check_pages(folder, browser):
    for width, height, scheme in [(1280, 720, "light"), (375, 812, "dark"), (320, 660, "light")]:
        context = browser.new_context(offline=True, viewport={"width": width, "height": height},
                                      locale="ko-KR", color_scheme=scheme)
        errors = []
        context.on("weberror", lambda exc: errors.append(str(exc.error)))
        context.on("request", lambda req: errors.append(req.url)
                   if not req.url.startswith(("file:", "data:")) else None)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.goto((folder / "START.html").as_uri())
        expect(page.locator("#edition")).to_have_text("표준판")
        # Test the manual-copy fallback without touching the operator's clipboard.
        page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
        for edition, label in (("google", "Google 연동판"), ("standard", "표준판")):
            page.locator(f"input[value={edition}]").check()
            expect(page.locator("#edition")).to_have_text(label)
            command = "bash prepare.sh " + edition
            expect(page.locator("#command")).to_have_text(command)
            page.locator("#copy").click()
            assert page.evaluate("getSelection().toString()") == command
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_text("수강 연결부터 성적 공개까지 읽기").click()
        assert page.url.endswith("#course")
        expect(page.locator("#course details")).to_have_count(6)
        for step in page.locator("#course summary").all():
            step.click()
        expect(page.locator("#course")).to_contain_text("자동 저장 켜기")
        expect(page.locator("#course")).to_contain_text("installation/Autograde-Institution-Python/START-HERE.md")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("link", name="처음으로 ↑").first.click()
        page.get_by_role("link", name="시연 자료 열기 →").click()
        assert page.url == (folder / "Python-Class.html").as_uri()
        expect(page.locator("nav button")).to_have_count(6)
        for button in page.locator("nav button").all():
            button.click()
            page.wait_for_function("Array.from(document.images).some(i => i.src) && "
                                   "Array.from(document.images).every(i => !i.src || i.naturalWidth > 0)")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        context.close()
        print("PASS", width, scheme)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    args = parser.parse_args()
    expected = json.loads((EVIDENCE / "handoff.json").read_bytes())["files"][NAME + ".zip"]
    if not __debug__ or not args.kit.is_file() or args.kit.stat().st_size > 32 << 20:
        parser.error("Use the reviewed ZIP and enable Python assertions")
    data = args.kit.read_bytes()
    if sha256(data).hexdigest() != expected:
        parser.error("Rejected unreviewed ZIP before extraction")
    with TemporaryDirectory(prefix="첫 수업 ") as temp:
        work = Path(temp).resolve()
        with ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(work)
        folder = work / NAME
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            check_pages(folder, browser)
        for option in ("--output", "--check"):
            command = [sys.executable, "-ISB", "python_source_4930.py", "--target", "41", "--server",
                       str(folder / "server"), option, str(work / "재빌드 원본")]
            result = json.loads(subprocess.check_output(command, cwd=folder / "recovery", timeout=60))
            assert result["ok"] and result["restored_files_checked"] and result["source_files"] == 422
            print("PASS archive", option, result["source_files"])


if __name__ == "__main__":
    main()
