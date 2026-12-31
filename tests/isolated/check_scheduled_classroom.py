"""Check the three R10.49.5 handoffs and exercise the public practice offline."""
from io import BytesIO
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_scheduled_classroom as kit
finally:
    sys.path.pop(0)


def inspect_archive(path, files):
    with ZipFile(path) as bundle:
        assert sorted(bundle.namelist()) == sorted([*files, "SHA256SUMS"])
        assert bundle.read("SHA256SUMS") == kit.checksums(files)
        for name, expected in files.items():
            assert bundle.read(name) == expected, name
            if name.endswith(".md"):
                for link in re.findall(r"\]\(([^)]+)\)", expected.decode()):
                    if not link.startswith(("https://", "#")):
                        assert (Path(name).parent / link.split("#")[0]).as_posix() in files, link


def exercise(page):
    source = page.locator("#source")
    start = source.input_value()
    assert start.endswith("x, y = map(int, input().split())\n")
    for statement, output in [("print(abs(x + y))", "3"), ("print(x + y)", "-3")]:
        source.fill(start + statement + "\n")
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text("1 / 1 통과", timeout=25000)
        page.locator("#custom").click()
        page.get_by_label("직접 입력할 데이터").fill("-4 1")
        page.get_by_role("button", name="입력 실행").click()
        expect(page.locator("pre.output:visible").last).to_have_text(output, timeout=25000)
        page.locator("#close").click()
    assert page.evaluate("!sessionStorage.length && !localStorage.length")


def browse(home, files):
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        ctx = chrome.new_context(offline=True)
        external, failures = [], []
        ctx.on("request", lambda req: external.append(req.url) if req.url.startswith("http") else None)
        ctx.on("weberror", lambda event: failures.append(str(event.error)))
        page = ctx.new_page()
        page.goto(home.as_uri())
        for mode in ("light", "dark"):
            page.emulate_media(color_scheme=mode)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 860})
                for stage in ("first", "before", "again"):
                    page.locator(f"label[for={stage}]").click()
                    expect(page.locator("article:visible")).to_have_count(1)
                    expect(page.locator("article." + stage)).to_be_visible()
                    page.locator("article:visible img").evaluate("im=>im.decode()")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("summary").click()
        with page.expect_download() as download:
            page.locator("a[download]").click()
        assert download.value.path().read_bytes() == files["instructor-only/Autograde-Instructor-Python.zip"]
        for text in ("과제 직접 만들기", "덧셈 실습 열기"):
            with ctx.expect_page() as opened:
                page.get_by_role("link", name=text).click()
            tab = opened.value
            tab.wait_for_load_state()
            assert tab.evaluate("window.opener === null")
            if "덧셈" in text:
                exercise(tab)
            else:
                expect(tab.get_by_role("link", name="과제 편집기 열기")).to_be_visible()
            tab.close()
        assert not failures and not external, (failures, external)
        print(f"Chrome {chrome.version} · 24 화면 · 공개 예제 1/1 · 직접 입력 3 → -3 · 외부 요청 0")
        chrome.close()


def check(args):
    folder = args.output
    public = kit.read(folder / kit.PRACTICE, kit.PUBLIC, 8)
    with ZipFile(BytesIO(public)) as archive:
        assert archive.namelist() == [kit.LAB]
    files = kit.teaching(args, public)
    inspect_archive(folder / kit.TEACHING, files)
    inspect_archive(folder / kit.SERVER, kit.server(args))
    for name, expected in files.items():
        assert (folder / "teaching" / name).read_bytes() == expected
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        for name, data in files.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        browse(root / "START.html", files)


if __name__ == "__main__":
    check(kit.parse_args())
