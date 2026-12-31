"""Exercise the delivered professor archive offline, including the actual download."""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

PROFESSOR = "b4003a8d753c5a116464d3444e23d5846c4d0489ec2ac6cd2803f7c9e79a84ad"
STUDENT = "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f"
SETUP = "95691670c6e49acbc5de074fdb7c139d602ab13151868538c954f6e2570ec353"
TOUR = "640aef5ef6abf5d718b5b7f8bd4ab61e021b91c649010cddefa077a0cd47b0a6"


def validate(archive, root):
    with archive.open("rb") as stream:
        assert sha256(stream.read()).hexdigest() == PROFESSOR
        stream.seek(0)
        with ZipFile(stream) as package:
            inventory = package.read("SHA256SUMS").decode().splitlines()
            names = {}
            for line in inventory:
                checksum, name = line.split("  ", 1)
                assert name not in names and (root / name).resolve().is_relative_to(root)
                assert sha256(package.read(name)).hexdigest() == checksum
                names[name] = checksum
            assert sorted(package.namelist()) == sorted([*names, "SHA256SUMS"])
            assert {k: pin for k, pin in names.items() if k.startswith("student/")} == {
                "student/Autograde-Python-Lab.zip": STUDENT}
            assert names["mac/Autograde-Python-Classroom-Setup-10.49.8-arm64.zip"] == SETUP
            assert names["Autograde-Python-Resume.html"] == TOUR
            package.extractall(root)


def exercise(browser, root, evidence, width, scheme):
    log = []
    ctx = browser.new_context(viewport={"width": width, "height": 860}, color_scheme=scheme, offline=True)
    ctx.on("weberror", lambda err: log.append(str(err.error)))
    ctx.on("request", lambda r: log.append("network") if r.url.startswith(("http:", "https:")) else None)
    ctx.on("console", lambda m: log.append(m.text) if m.type == "error" else None)
    page = ctx.new_page()
    page.goto((root / "START.html").as_uri())
    expect(page.locator("#walk")).to_be_visible()
    page.screenshot(path=evidence / f"home-{width}-{scheme}.png", full_page=True)
    page.click("#live")
    for idx in range(1, 6):
        expect(page.locator("article:visible")).to_have_count(1)
        expect(page.locator(f"#step{idx}")).to_be_visible()
        expect(page.locator("nav a[aria-current]")).to_have_attribute("href", f"#step{idx}")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#next")
    expect(page.locator("#prev")).to_be_disabled()
    page.locator("nav a").nth(3).click()
    page.click("#prev")
    expect(page.locator("#step3")).to_contain_text("서버 제출본으로 이어서 실습")
    page.click("summary")
    expect(page.locator("details")).to_contain_text("Autograde-Instructor-Python.zip")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with page.expect_download() as download:
        page.locator("a[download]").click()
    saved = download.value
    assert saved.suggested_filename == "Autograde-Python-Lab.zip"
    assert sha256(saved.path().read_bytes()).hexdigest() == STUDENT
    for target in ("compare", "demo"):
        with page.expect_popup() as opened:
            page.click("#" + target)
        child = opened.value
        if target == "compare":
            expect(child.locator("h1")).to_contain_text("정산 기준")
            for href in child.locator("a").evaluate_all("links => links.map(a=>a.getAttribute('href'))"):
                assert (root / "settlement" / href).is_file()
        else:
            expect(child.locator("#title")).to_contain_text("첫 제출")
            child.locator("nav button").nth(2).click()
            child.click("#run")
            expect(child.locator("#status")).to_have_text("2 / 3 통과", timeout=20000)
        child.close()
    page.emulate_media(media="print")
    expect(page.locator("article:visible")).to_have_count(5)
    pdf = page.pdf(prefer_css_page_size=True)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    if width == 1366 and scheme == "light":
        (evidence / "runbook.pdf").write_bytes(pdf)
    ctx.close()
    assert not log, str(log)[:256]
    print(f"OK {width}px {scheme} · five steps, both popups, 2/3, student ZIP and one A4 page", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("evidence", type=Path)
    args = cli.parse_args()
    args.evidence.mkdir(mode=0o700)
    sizes, themes = [1366, 768, 390, 320], ["light", "dark"]
    with TemporaryDirectory() as temp, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        folder = Path(temp).resolve()
        validate(args.archive, folder)
        for width in sizes:
            for mode in themes:
                exercise(browser, folder, args.evidence, width, mode)
        record = dict(release="10.49.8", browser=browser.version, zip_sha256=PROFESSOR, student_sha256=STUDENT,
                      setup_sha256=SETUP, sizes=sizes, themes=themes, offline=True, print_pages=1, passed=True,
                      synthetic=True, production_approved=False)
    (args.evidence / "start.json").write_text(json.dumps(record, indent=2) + "\n")
