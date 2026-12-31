"""Offline file:// acceptance checks. Test only the issued evidence folder or its verified extraction."""
from argparse import ArgumentParser
from copy import deepcopy
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def bounds(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.viewport_size
    for el in page.locator("nav a:visible, #topics button:visible, #list button:visible").all()[:9]:
        assert el.evaluate("el=>el.scrollWidth<=el.clientWidth+1"), el.inner_text()


def record(page, row):
    page.locator("#load").set_input_files(dict(name="input.json", mimeType="application/json",
                                                buffer=json.dumps(row).encode()))


def download(page, id):
    with page.expect_download() as info:
        page.locator(id).click()
    return info.value.path().read_bytes()


def exercise(page, source, dest, w, scheme):
    page.set_default_timeout(4000)
    page.on("dialog", lambda d: d.accept())
    page.goto(source.as_uri())
    nav = page.locator("nav a")
    assert nav.all_text_contents() == ["검토 목록", "배포 자료", "인계 기록"]
    original = [x.bounding_box() for x in nav.all()]
    assert len({b["y"] for b in original}) == 1 and len({b["height"] for b in original}) == 1
    small = w <= 820
    listing = page.locator("#list button")
    expect(listing).to_have_count(50)
    bounds(page)
    if not small:
        first_y = page.locator("label[for=find]").bounding_box()["y"]
        caption_y = page.locator(".caption").bounding_box()["y"]
        assert abs(first_y - caption_y) < 2, (first_y, caption_y)
    if (w, scheme) in {(1280, "light"), (320, "dark")}:
        page.screenshot(path=dest/f"board-{w}.png")
    for i, number in enumerate((50, 6, 8, 24, 12)):
        page.locator("#topics button").nth(i).click()
        expect(listing).to_have_count(number)
    page.locator("#find").fill("swc-linux-arm64")
    expect(listing).to_have_count(1)
    listing.first.click()
    expect(page.locator("#item-title")).to_have_text("@next/swc-linux-arm64-gnu")
    page.locator("#item-info details:not(.related) summary").click()
    expect(page.locator("#item-info")).to_contain_text("x86-64 비교용")
    bounds(page)
    page.locator("#item-info details:not(.related) summary").click()
    page.locator(".related summary").click()
    expect(page.locator(".related strong")).to_have_count(259)
    page.locator(".related input").fill("원문 미확인")
    expect(page.locator(".related strong")).to_have_count(2)
    expect(page.locator(".related a")).to_have_count(2)
    bounds(page)
    if (w, scheme) in {(1280, "dark"), (375, "light")}:
        page.screenshot(path=dest/f"arm-{w}.png", full_page=True)
    page.locator("input[value=followup]").check()
    if small:
        page.keyboard.press("Escape")
        expect(page.locator("#find")).to_have_value("swc-linux-arm64")
    assert [x.bounding_box()["x"] for x in nav.all()] == [b["x"] for b in original]
    page.locator("#find").fill("not_a_real_package")
    page.locator("#reset").click()
    expect(listing).to_have_count(50)
    page.locator("#find").fill("client-only")
    expect(listing).to_have_count(2)
    listing.first.click()
    if small:
        expect(page.locator("#list")).to_be_hidden()
    page.locator("input[value=compared]").check()
    page.locator("#next").click()
    expect(page.locator(".caption")).to_contain_text("웹 내장 코드")
    if small:
        page.locator("#back").click()
        expect(page.locator("#find")).to_have_value("client-only")
        expect(listing.nth(1)).to_be_focused()
    nav.nth(1).click()
    expect(page.locator("#archive-list details")).to_have_count(6)
    page.locator("#archive-list summary").first.click()
    bounds(page)
    nav.nth(2).click()
    expect(page.locator("#requests a")).to_have_count(4)
    expect(page.locator("#rust-requests a")).to_have_count(2)
    bounds(page)
    if w == 1280 and scheme == "light":
        page.screenshot(path=dest/"records.png", full_page=True)
        with page.expect_popup() as popup:
            page.locator("#requests a").first.click()
        tab = popup.value
        tab.wait_for_load_state()
        assert tab.url.startswith("file:") and "SHA-256" in tab.locator("body").inner_text()
        tab.close()
    text = download(page, "#csv").decode("utf-8-sig")
    table = list(csv.reader(StringIO(text)))
    assert len(table) == 51 and all(len(row) == 9 for row in table)
    assert not any(field.startswith(("=", "+", "-", "@")) for row in table for field in row)
    assert any(row[3] == "'@next/font" for row in table)
    data = json.loads(download(page, "#download"))
    assert data["production_approved"] is False
    counts = list(data["states"].values())
    assert len(counts) == 50 and counts.count("followup") == counts.count("compared") == 1
    nav.first.click()
    expect(listing).to_have_count(2)
    page.reload()
    expect(listing).to_have_count(50)
    nav.nth(2).click()
    record(page, data)
    expect(page.locator("#changes")).to_contain_text("2개 항목")
    page.locator("#cancel").click()
    assert set(json.loads(download(page, "#save"))["states"].values()) == {"open"}
    record(page, data)
    page.locator("#apply").click()
    assert json.loads(download(page, "#save")) == data
    for bad in ("release", "fingerprint", "approval", "missing", "invalid", "extra"):
        changed = deepcopy(data)
        if bad in ("release", "fingerprint"):
            changed[bad] = "unrelated"
        elif bad == "missing":
            changed["states"].pop(next(iter(changed["states"])))
        elif bad == "invalid":
            changed["states"][next(iter(changed["states"]))] = "approved"
        elif bad == "approval":
            changed["production_approved"] = True
        else:
            changed["__proto__"] = {"unexpected": 1}
        record(page, changed)
        expect(page.locator("#status.error")).to_be_visible()
        expect(page.locator("#preview")).to_be_hidden()
    assert json.loads(download(page, "#save")) == data
    nav.first.click()
    page.locator("#filter").select_option("followup")
    expect(listing).to_have_count(1)
    listing.first.click()
    expect(page.locator("#item-title")).to_have_text("@next/swc-linux-arm64-gnu")
    assert page.evaluate("localStorage.length===0 && sessionStorage.length===0 && document.cookie===''")
    assert nav.all_text_contents() == ["검토 목록", "배포 자료", "인계 기록"]
    if small:
        page.locator("#back").click()
    page.locator("#filter").select_option("")
    page.locator("#find").fill("babel-packages")
    expect(listing).to_have_count(1)
    listing.first.click()
    page.locator(".related summary").click()
    expect(page.locator(".related strong")).to_have_count(129)
    page.locator(".related input").fill("@babel/code-frame")
    expect(page.locator(".related a")).to_have_count(1)
    bounds(page)


def main(folder, output):
    folder = folder.resolve(strict=True)
    output.mkdir()
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        path, = folder.glob("*.zip")
        fresh = Path(temp).resolve(strict=True)
        with ZipFile(path) as archive:
            for name in archive.namelist():
                dest = fresh / name
                assert dest.resolve().is_relative_to(fresh)
                data = archive.read(name)
                assert data == (folder/name).read_bytes()
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(data)
        browser = pw.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        failed, external, runs = [], [], []
        for width in (1280, 860, 768, 375, 320):
            for scheme in ("light", "dark"):
                ctx = browser.new_context(viewport=dict(width=width, height=940), color_scheme=scheme,
                                          offline=True, accept_downloads=True)
                ctx.on("request", lambda r: external.append(r.url) if not r.url.startswith(("file:", "blob:")) else None)
                page = ctx.new_page()
                page.on("pageerror", lambda err: failed.append(str(err)))
                page.on("console", lambda msg: failed.append(msg.text) if msg.type == "error" else None)
                root = fresh if scheme == "dark" else folder
                exercise(page, root/"START.html", output, width, scheme)
                assert not failed and not external, (failed, external)
                runs.append(dict(width=width, scheme=scheme, extracted=root==fresh))
                ctx.close()
        record = dict(chrome=browser.version, offline=True, trials=runs, cases=50, formats=["json","csv"],
                      invalid_imports_per_trial=6, network_requests=len(external), production_approved=False,
                      archive_sha256=sha256(path.read_bytes()).hexdigest())
        browser.close()
        (output/"check.json").write_text(json.dumps(record, indent=2)+"\n")
        print(f"{len(runs)} views checked with no external requests")


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.folder, args.output)
