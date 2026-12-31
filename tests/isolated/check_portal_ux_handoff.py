"""Check local links, delivered bytes, keyboard access and print layout for R10.49.50."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_portal_ux_handoff as delivery


ENTRIES = ("VERIFY.html", "index.html", "START.html", "START.html", "START.html")
TOKENS = ("VERIFY", "OPERATOR", "FIELD", "INVENTORY", "EVIDENCE")
TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/portal_ux_handoff.html"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_links(folder):
    start = folder / "START.html"
    body = start.read_text(encoding="utf-8")
    links = re.findall('href="([^"]+)"', body)
    sums, *files = links
    assert sums == "SHA256SUMS" and len(files) == len(set(files)) == 5
    source = TEMPLATE.read_text(encoding="utf-8").replace("@@SUMS@@", sums)
    pins = {}
    for row in (folder / sums).read_text(encoding="ascii").splitlines():
        pin, name = row.split("  ", 1)
        assert name not in pins and re.fullmatch("[a-f0-9]{64}", pin)
        pins[name] = pin
    if start.name in pins:
        assert pins[start.name] == digest(start)
    for token, name, entry in zip(TOKENS, files, ENTRIES, strict=True):
        assert token.lower() in name.lower()
        assert re.fullmatch(r"Autograde-[A-Za-z0-9.-]+\.zip", name) and "R10.49.50" in name
        target = folder / name
        assert target.is_file() and not target.is_symlink()
        assert digest(target) == pins[name]
        with ZipFile(target) as archive:
            assert any(Path(item).name == entry and len(Path(item).parts) <= 2 for item in archive.namelist())
        source = source.replace("@@" + token + "@@", name)
    assert body.strip() == source.strip()
    return files, pins


def browser_check(page, files, pins, output, width):
    page.set_default_timeout(5000)
    expect(page.locator("nav a[download]")).to_have_count(5)
    expect(page.locator("aside")).to_contain_text("실제 운영 미승인")
    expect(page.locator("aside")).to_contain_text("학생에게는 포털 링크만")
    expect(page.locator("footer")).to_contain_text("발행자 서명과 공개키가 없습니다")
    assert page.locator("script,form,button,iframe,[src]").count() == 0
    assert page.locator("nav code").all_text_contents() == list(ENTRIES)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("getComputedStyle(document.querySelector('nav')).display === 'grid'")
    for section in (".primary", ".review"):
        buttons = page.locator(section + " a").evaluate_all("""
            links => links.map(a => {
              const {x, y, width, height} = a.getBoundingClientRect();
              return {x, y, width, height};
            })
        """)
        for item in buttons:
            assert item["height"] >= 44 and item["x"] >= 0 and item["x"] + item["width"] <= width
        if width > 816:
            assert max(b["y"] for b in buttons) - min(b["y"] for b in buttons) <= 1
        else:
            assert max(b["x"] for b in buttons) - min(b["x"] for b in buttons) <= 1
            assert max(b["width"] for b in buttons) - min(b["width"] for b in buttons) <= 1
    if width in (1366, 375, 320):
        page.screenshot(path=output / f"handoff-{width}.png", full_page=True)
    for i, link in enumerate(page.locator("a").all()):
        page.keyboard.press("Tab")
        expect(link).to_be_focused()
        assert link.evaluate("el => getComputedStyle(el).outlineStyle !== 'none'")
        if i > 0 and width == 1366:
            with page.expect_download(timeout=30000) as event:
                page.keyboard.press("Enter")
            file = event.value
            assert file.suggested_filename == files[i - 1] and file.failure() is None
            assert digest(file.path()) == pins[files[i - 1]]
            file.delete()
    page.emulate_media(media="print")
    assert len(re.findall(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))) == 1


def check(folder, output):
    if not __debug__:
        raise ValueError("Keep assertions enabled.")
    if folder == output or folder in output.parents:
        raise ValueError("Save screenshots outside the verified folder.")
    manifest = delivery.check(folder)
    files, pins = verify_links(folder)
    output.mkdir(mode=0o700)
    widths = (1366, 1024, 961, 960, 817, 816, 768, 375, 320)
    errors = []
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=output)
        for width in widths:
            with chrome.new_context(offline=True, accept_downloads=True, java_script_enabled=False,
                                    service_workers="block", locale="ko-KR", viewport={"width": width, "height": 900},
                                    forced_colors="active" if width == 768 else "none",
                                    color_scheme="dark" if width in (320, 961, 816) else "light") as context:
                context.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
                page = context.new_page()
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.goto((folder / "START.html").as_uri())
                browser_check(page, files, pins, output, width)
                if width == 1366:
                    page.emulate_media(media="screen")
                    page.locator("header a").click()
                    sums = folder / "SHA256SUMS"
                    assert page.url == sums.as_uri()
                    assert page.locator("body").inner_text().strip() == sums.read_text(encoding="ascii").strip()
                assert not context.cookies() and not errors, errors
        report = dict(chrome=chrome.version, widths=widths, offline=True, javascript=False, keyboard=True,
                      print_pages=1, files={name: pins[name] for name in files}, external_requests=0,
                      start_sha256=digest(folder / "START.html"), manifest_sha256=manifest, production_approved=False)
        chrome.close()
    (output / "handoff.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.folder.resolve(strict=True), args.output.resolve())))
