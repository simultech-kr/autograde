"""Check the institutional entry page, keyboard history, file download and all offline destinations."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import sys
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.build_evaluation_start import build, SUPPORTED
from scripts.qa_files import _cli_path

WIDTHS = (320, 375, 480, 481, 640, 768, 864, 865, 920, 1024, 1150, 1366, 1600)
THEMES = ("light", "dark")
PAGES = ("class", "install", "review")
ROOM_PAGES = ("install", "classroom", "operate")
ROOM_DOWNLOADS = {
    "Autograde-Classroom-R10.49.61-standard-ubuntu-amd64.zip": "e2d367a3ac569504a44e30c89c4b4a672d37f49f91b7a5bcb817a586a3deeb8c",
    "Autograde-Portal-Update-R10.49.61.zip": "e39865bde91041cf4c43ba6183154d20b68466dc70fcf21ccdabf5e80f4e0d46",
    "Autograde-CheckCopy-R10.49.61.zip": "571a1b6c06474b736d9b62fe6011c826bd24fb2554c08053e367d7f949627472",
}


def layout(page, url, width, theme, out, pages=PAGES):
    page.set_viewport_size(dict(width=width, height=900))
    page.emulate_media(color_scheme=theme)
    page.goto(url)
    links = page.locator("nav a")
    expect(links).to_have_count(3)
    baseline = None
    for step, name in enumerate(pages):
        links.nth(step).press("Enter")
        expect(page.locator("nav [aria-current]")).to_have_attribute("href", "#" + name)
        expect(page.locator("main section:visible")).to_have_attribute("id", name)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, name)
        page.wait_for_function("scrollY===0")
        links.nth(step).press("Enter")
        assert page.evaluate("scrollY===0"), (width, name)
        controls = links.evaluate_all("""nodes => nodes.map(node=>{
           const {x,y,width,height}=node.getBoundingClientRect(); return [x,y,width,height]})""")
        assert len({box[1] for box in controls}) == 1 and min(box[3] for box in controls) >= 44
        if baseline is None:
            baseline = controls
        assert baseline == controls
        assert page.locator("section:visible .more").evaluate_all("els=>els.every(el=>el.offsetHeight>=44)")
        cards = page.locator("section:visible article")
        assert cards.count() == (2 if pages == ROOM_PAGES else 3)
        if pages == ROOM_PAGES:
            expect(page.locator("section:visible .focus")).to_have_count(1)
            assert page.locator("section:visible a").evaluate_all("els=>els.every(el=>el.offsetHeight>=44)")
            if width > 890:
                controls_x = page.locator("section:visible > *").evaluate_all(
                    "els=>els.map(el=>el.lastElementChild.getBoundingClientRect().right)")
                assert max(controls_x) - min(controls_x) <= 1, (width, name, controls_x)
        elif width > 864:
            positions = [card.bounding_box() for card in cards.all()]
            assert len({(p["y"], p["height"]) for p in positions}) == 1
            assert max(p["width"] for p in positions)-min(p["width"] for p in positions) < 1
            rows = cards.evaluate_all("""cards=>cards.map(card=>Array.from(card.querySelectorAll('a'),
                a=>[a.getBoundingClientRect().y, a.offsetHeight]))""")
            assert rows[0] == rows[1] == rows[2], (width, name, rows)
            assert page.evaluate("""Math.abs(document.querySelector('nav').getBoundingClientRect().x
                + document.querySelector('nav').offsetWidth/2 - document.documentElement.clientWidth/2) <= 1""")
        if (width, theme) in ((1366, "light"), (375, "dark")):
            page.screenshot(path=out/f"{name}-{width}.png", full_page=True)
    page.locator(".skip").press("Enter")
    expect(page.locator("main")).to_be_focused()
    page.go_back()
    expect(page.locator("section:visible")).to_have_attribute("id", pages[1])
    page.go_forward()
    expect(page.locator("section:visible")).to_have_attribute("id", pages[2])
    page.reload()
    expect(page.locator("section:visible")).to_have_attribute("id", pages[2])


def follow(page, url, number):
    download_pin = {
        57: "6dd08eace73657a2afefcb8e840f43f95a1a2eee694b9c93c7e70f46db82439e",
        58: "089d5db770302c51708165373a3245cc3ed0da7079fab237441b7662ee9aaaec",
        59: "14acc9666735c080d8a7adb79d88cdbff1d84b14e4ba40fe8c084e719a55c394",
        60: "34fd06415a341aac91cb51d6b3feaf09428ad81cee478a0f1b09cd84d6ae1d01",
    }.get(number)
    seen = set()
    downloads = set()
    for name in (ROOM_PAGES if number == 61 else PAGES):
        start = url + "#" + name
        page.goto(start)
        page.locator("section:visible").wait_for()
        links = page.locator("section:visible a").all()
        for link in links:
            dest = link.get_attribute("href")
            if link.get_attribute("download") is not None:
                with page.expect_download() as pending:
                    link.click()
                filename = pending.value.suggested_filename
                assert filename == Path(dest).name and filename not in downloads
                with pending.value.path().open("rb") as stream:
                    assert file_digest(stream, "sha256").hexdigest() == (ROOM_DOWNLOADS[filename] if number == 61 else download_pin)
                pending.value.delete()
                downloads.add(filename)
                continue
            link.press("Enter")
            expect(page).to_have_url(urljoin(url, dest))
            anchor = dest.partition("#")[2]
            target = (page.locator(f"#{anchor}:visible,a[href='#{anchor}'][aria-current]:visible")
                      if anchor else page.locator("main:visible, h1:visible"))
            expect(target.first).to_be_visible()
            seen.add(dest)
            page.go_back()
            expect(page).to_have_url(start)
            expect(page.locator("section:visible")).to_have_attribute("id", name)
    if number == 61:
        assert downloads == set(ROOM_DOWNLOADS)
    else:
        assert len(downloads) == 1
    return len(seen)


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument("--media", type=_cli_path, required=True)
    args.add_argument("--output", type=_cli_path, required=True)
    args.add_argument("--release", type=int, choices=SUPPORTED, default=57)
    a = args.parse_args()
    report = build(a.media, check=True, number=a.release)
    url = (a.media / report["start"]).as_uri()
    a.output.mkdir(parents=True)
    errors, remote = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        ctx = browser.new_context(offline=True, locale="ko-KR", accept_downloads=True)
        ctx.on("request", lambda req: remote.append(req.url) if not req.url.startswith("file:") else None)
        page = ctx.new_page()
        page.set_default_timeout(3000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        for width in WIDTHS:
            for theme in THEMES:
                layout(page, url, width, theme, a.output, ROOM_PAGES if a.release == 61 else PAGES)
        traversed = follow(page, url, a.release)
        assert traversed == {57: 24, 58: 27, 59: 27, 60: 11, 61: 9}[a.release]
        ctx.close()
        ctx = browser.new_context(offline=True, java_script_enabled=False, viewport=dict(width=320, height=900))
        page = ctx.new_page()
        page.goto(url)
        expect(page.locator("main section:visible")).to_have_count(3)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        ctx.close()
        assert not errors and not remote, (errors[:3], len(remote))
        report.update(chrome=browser.version, widths=WIDTHS, themes=THEMES, views=len(WIDTHS)*len(THEMES)*3,
                      back_checks=traversed, keyboard=True, no_script=True, external_requests=0, errors=0,
                      menu_shifts=0, download_checked=True)
        if a.release == 61:
            report["downloads"] = ROOM_DOWNLOADS
    raw = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    (a.output/"report.json").write_text(raw+"\n")
    print(raw)


if __name__ == "__main__":
    main()
