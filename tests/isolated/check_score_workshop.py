"""Exercise the standalone faculty tool and its downloaded public files in offline Chrome."""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts.score_workshop.build import collect, render

DEFAULTS = {"count": 70, "streak": 70, "best": 3}


def download(page, selector, filename):
    with page.expect_download() as pending:
        page.locator("#" + selector).click()
    item = pending.value
    assert item.suggested_filename == filename
    contents = item.path().read_bytes()
    item.delete()
    return contents


def layout(page, width, theme):
    page.set_viewport_size({"width": width, "height": 900})
    page.emulate_media(color_scheme=theme)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("""() => [...document.querySelectorAll('button,select,textarea')].every(e =>
        !e.offsetWidth || (e.getBoundingClientRect().right <= innerWidth && e.getBoundingClientRect().left >= 0))""")


def student(ctx, url, row, folder):
    page = ctx.new_page()
    page.goto(url)
    source = page.locator("#source")
    lesson, = json.loads(row["studentJson"])
    expect(source).to_have_value(lesson["starter"])
    for key, count in (("negative", 2), ("solution", 3)):
        source.fill(row[key])
        expect(page.locator("#count")).to_be_empty()
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text(f"{count} / 3 통과", timeout=45000)
        if key == "negative" and row["kind"] == "streak":
            page.locator("#cases button").nth(2).click()
            page.screenshot(path=folder / "student.png")
    page.locator("#clear").click()
    page.get_by_role("button", name="전체 초기화").click()
    expect(source).to_have_value(lesson["starter"])
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    page.close()


def faculty(page, item, folder):
    kind = item["kind"]
    page.locator(f"button[data-kind={kind}]").click()
    source = page.locator("#code")
    expect(source).to_have_value(item["negative"])
    assert source.evaluate("editor => editor.scrollTop === 0 && editor.scrollLeft === 0")
    expect(page.locator("#score")).to_have_text("미실행")
    expect(page.locator("#best")).to_be_empty()
    page.locator("#readme").click()
    expect(page.locator("#body pre")).to_contain_text(item["tests"][2]["input"].strip())
    page.keyboard.press("Escape")
    page.locator("#run").click()
    expect(page.locator("#score")).to_have_text("60점", timeout=70000)
    expect(page.locator("#cases details[open]")).to_contain_text(item["tests"][2]["hint"])
    expect(page.locator("#cases details .pass")).to_have_count(3)
    expect(page.locator("#cases details:nth-child(5) pre")).to_have_count(0)
    expect(page.locator("#actual .fail")).to_be_visible()
    if kind == "streak":
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=folder / "faculty.png")
        page.locator("#editorHint a").click()
        expect(page.locator("#cases details[open]")).to_be_in_viewport()
        page.locator("#results").screenshot(path=folder / "feedback.png")
        page.evaluate("window.scrollTo(0,0)")
    if kind == "count":  # Fix the operator in place without loading the answer.
        corrected = item["negative"].replace(" > ", " >= ")
        assert corrected == item["solution"]
        source.fill(corrected)
    else:
        page.locator("[data-code=solution]").click()
    expect(page.locator("#score")).to_have_text("미실행")
    expect(page.locator("#actual")).to_be_empty()
    expect(page.locator("#best")).to_have_text("이전 최고 60점")
    page.locator("#run").click()
    expect(page.locator("#score")).to_have_text("100점", timeout=70000)
    expect(page.locator("#best")).to_have_text("이전 최고 60점")
    expect(page.locator("#actual .pass")).to_be_visible()
    expect(page.locator("#cases details .pass")).to_have_count(5)
    if kind == "count":
        assert download(page, "save", "main.py") == item["solution"].encode()
        expect(page.locator("#editorHint")).to_contain_text("100점")
        page.locator("#results").screenshot(path=folder / "improved.png")


def changes(page):
    page.locator("button[data-kind=count]").click()
    source = page.locator("#code")
    expect(page.locator("#score")).to_have_text("100점")
    manual = "print('edit')"
    source.fill(manual)
    page.locator("#parameter").select_option("75")
    expect(page.locator("#score")).to_have_text("미실행")
    expect(page.locator("#best")).to_be_empty()
    page.locator("#parameter").select_option("70")
    expect(source).to_have_value(manual)
    expect(page.locator("#best")).to_have_text("이전 최고 100점")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("[data-code=negative]").click()
    expect(source).to_have_value(manual)
    assert download(page, "save", "main.py") == manual.encode()
    page.locator("[data-code=negative]").click()
    source.fill("while True:\n    pass")
    page.locator("#run").click()
    expect(page.locator("#parameter")).to_be_disabled()
    page.locator("#stop").click()
    expect(page.locator("#score")).to_have_text("중지됨")
    expect(page.locator("#best")).to_have_text("이전 최고 100점")
    expect(page.locator("iframe")).to_have_count(0)
    source.fill("print('<em>synthetic output</em>')")
    page.locator("#run").click()
    expect(page.locator("#score")).to_have_text("0점", timeout=70000)
    expect(page.locator("#best")).to_have_text("이전 최고 100점")
    expect(page.locator("#cases em")).to_have_count(0)
    expect(page.locator("#cases pre").first).to_contain_text("<em>synthetic output</em>")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("[data-code=starter]").click()
    assert "return -1" in source.input_value()
    page.locator("#notices").click()
    expect(page.locator("#body details")).to_have_count(14)
    page.keyboard.press("Escape")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def exercise(html, lab, folder):
    folder.mkdir(mode=0o700, parents=True)
    data = collect(lab)
    assert html.read_bytes() == render(data).encode()
    urls = {html.as_uri()}
    errors, digests = [], {}
    with sync_playwright() as pw, pw.chromium.launch(
        channel="chrome", headless=True, chromium_sandbox=True
    ) as chrome, chrome.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
        ctx.on("request", lambda req: errors.append("unexpected request " + urlsplit(req.url).scheme)
               if req.url not in urls and not req.url.startswith("blob:null/") else None)
        ctx.on("weberror", lambda err: errors.append(str(err.error)[:120]))
        ctx.on("console", lambda msg: errors.append(msg.text[:120]) if msg.type == "error" else None)
        page = ctx.new_page()
        page.goto(html.as_uri())
        for row in data["rows"]:
            if DEFAULTS[row["kind"]] == row["value"]:
                print("faculty", row["kind"], flush=True)
                layout(page, 1366, "light")
                faculty(page, row, folder)
        changes(page)
        for width, theme in ((320, "light"), (375, "dark"), (981, "light"), (1366, "dark")):
            layout(page, width, theme)
            page.locator("#export").click()
            layout(page, width, theme)
            page.keyboard.press("Escape")
        layout(page, 1366, "light")
        for row in data["rows"]:
            key = f"{row['kind']}-{row['value']}"
            print("downloads", key, flush=True)
            prefix = f"Autograde-Python-{key}-"
            page.locator("button[data-kind=" + row["kind"] + "]").click()
            page.locator("#parameter").select_option(str(row["value"]))
            expect(page.locator("#expected")).to_have_text(row["tests"][2]["output"].strip())
            page.locator("#export").click()
            expect(page.locator("#selected")).to_have_text(json.loads(row["studentJson"])[0]["title"])
            if key == "count-70":
                page.screenshot(path=folder / "downloads.png")
            digests[key] = {}
            for kind in ("instructor", "starter"):
                raw = download(page, kind, prefix + kind + ".zip")
                assert raw == b64decode(row[kind])
                digests[key][kind] = sha256(raw).hexdigest()
            raw = download(page, "practice", prefix + "practice.html")
            assert raw == (data["before"] + row["studentJson"] + data["tail"] + data["footer"]).encode()
            digests[key]["practice"] = sha256(raw).hexdigest()
            page.keyboard.press("Escape")
            if DEFAULTS[row["kind"]] == row["value"]:
                print("student", key, flush=True)
                with TemporaryDirectory() as tmp:
                    handout = Path(tmp).resolve() / (prefix + "practice.html")
                    handout.write_bytes(raw)
                    urls.add(handout.as_uri())
                    student(ctx, handout.as_uri(), row, folder)
        assert not errors, errors[:3]
        assert len(digests) == 22
        return dict(check="PASSED", sha256=sha256(html.read_bytes()).hexdigest(),
                    offline=True, chrome=chrome.version, variants=digests,
                    graded_defaults=DEFAULTS, faculty_scores=[60, 100], student_practice=[2, 3],
                    stop=True, save_code=True, previous_best=True, isolated_edits=True,
                    unexpected_requests=0, widths=[320,375,981,1366])


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("html", "lab", "folder"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = exercise(args.html.resolve(), args.lab.resolve(), args.folder)
    (args.folder / "check.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASSED")
