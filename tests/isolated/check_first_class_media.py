"""Inspect one offline classroom ZIP at a time. Keep the receipts, never a second delivery set."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_publication_handoff as delivery
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import FIRST_CLASS

ERROR = "설치용 ZIP 내용과 첫 수업 안내 화면을 확인하세요."
SIZES = (375, 1366)
THEMES = ("light", "dark")


def inspect(browser, guide):
    for width in SIZES:
        for scheme in THEMES:
            page = browser.new_page(viewport={"width": width, "height": 820}, color_scheme=scheme,
                                    offline=True, service_workers="block")
            try:
                page.set_content(guide.decode())
                _require(page.locator("h1").inner_text() == "Python 수업 서버 설치와 점검", ERROR)
                text = page.locator("body").inner_text()
                _require("setup-status" in text and "모의 수업 준비" in text and "모두 받기" in text, ERROR)
                _require(page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth
                    && [...document.links].every(a => a.hash && document.getElementById(a.hash.slice(1)))"""), ERROR)
                for anchor in ("lesson", "backup"):
                    page.locator(f'a[href="#{anchor}"]:visible').first.click(timeout=3000)
                    _require(page.evaluate("location.hash") == "#" + anchor, ERROR)
            finally:
                page.close()


def run(media, output):
    from playwright.sync_api import sync_playwright
    catalog = media / ("Autograde-Ubuntu-Delivery-" + FIRST_CLASS)
    digest = delivery.catalog(media, catalog, check=True, release=FIRST_CLASS)
    rows = json.loads(_read(catalog / "delivery.json", 65536))["artifacts"]
    output.mkdir(mode=0o700, exist_ok=True)
    _require(output.resolve() == output and output.stat().st_uid == os.getuid()
             and not output.stat().st_mode & 0o077, ERROR)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        try:
            for edition in delivery.EDITIONS:
                for arch in delivery.ARCHES:
                    name = delivery.filename(edition, arch, release=FIRST_CLASS)
                    item, = (a for a in rows if a["name"] == name)
                    folder = output / f"{edition}-{arch}"
                    key = sha256((digest + name).encode()).hexdigest()
                    expected = dict(passed=True, production_approved=False, edition=edition, arch=arch,
                                    release=FIRST_CLASS, catalog=digest, archive=item["sha256"], size=item["size"],
                                    widths=list(SIZES), themes=list(THEMES), browser=browser.version)
                    if not (folder / "summary.json").exists() or list(folder.glob("pending-*.json")):
                        with stable_run.attempt(folder, media, retry_key=key) as (work, proof):
                            if work is not None:
                                for check in (False, True):
                                    delivery.pack(media, catalog, work / "kit", edition, arch,
                                                  release=FIRST_CLASS, check=check)
                                with ZipFile(work / "kit" / name) as archive:
                                    _require(len(archive.namelist()) == 6 and archive.testzip() is None, ERROR)
                                    inspect(browser, archive.read("START.html"))
                                proof.update(expected)
                    _require(json.loads(_read(folder / "verified.json", 8192)) == expected
                             and json.loads(_read(folder / "summary.json", 8192)) == dict(expected, scratch_removed=True)
                             and {p.name for p in folder.iterdir()} == {"verified.json", "summary.json"}, ERROR)
                    print(name, item["size"], "checked and removed", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
