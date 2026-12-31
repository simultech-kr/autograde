"""Check the issued offline ZIP and every navigation target without installing its code."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scripts import build_ubuntu_emergency as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require


WIDTHS = (320, 375, 768, 1024, 1366)


def extract(body, folder):
    with ZipFile(BytesIO(body)) as z:
        names = z.namelist()
        assert len(names) == len(set(names)) == 13
        for item in z.infolist():
            path = Path(item.filename)
            assert item.filename == kit.BUNDLE + "/" + path.name and item.external_attr >> 16 == 0o100600
            _write(folder / path.name, z.read(item))
    listing = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir())
                      if p.name != "SHA256SUMS")
    assert (folder / "SHA256SUMS").read_text() == listing


def browser(folder, screens):
    start = (folder / "START.html").as_uri()
    destinations = {kit.PAGE, "restore.html", "readiness.html", "receive.html", "handover.html"}
    allowed = {start} | {(folder / n).as_uri() for n in destinations}
    errors = []
    with sync_playwright() as pw:
        app = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for theme in ("light", "dark"):
                ctx = app.new_context(offline=True, color_scheme=theme, locale="ko-KR", service_workers="block")
                try:
                    tab = ctx.new_page()
                    tab.set_default_timeout(4000)
                    tab.on("request", lambda req: None if req.url.split("#")[0] in allowed else errors.append("request"))
                    tab.on("pageerror", lambda _: errors.append("error"))
                    tab.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                    tab.goto(start)
                    assert tab.locator("article").count() == 3
                    links = tab.eval_on_selector_all("a[href]", "links=>links.map(a=>a.getAttribute('href'))")
                    assert {k for k in links if not k.startswith("#")} == destinations
                    assert tab.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')].every(a =>
                        document.querySelectorAll(a.hash).length === 1)""")
                    assert tab.locator("pre > code").count() == 31
                    assert tab.locator("table").count() == 12
                    for width in WIDTHS:
                        tab.set_viewport_size(dict(width=width, height=830))
                        assert tab.evaluate("""() => document.documentElement.scrollWidth<=innerWidth &&
                            [...document.querySelectorAll("article,table,nav,pre,section")].every(
                                el=>el.scrollWidth <= el.clientWidth+1)"""), (width, theme)
                        if (width, theme) in ((1366, "light"), (375, "dark")):
                            _write(screens / f"manual-{width}.png", tab.screenshot())
                        tab.locator('nav.routes a[href="#recovery"]').click()
                        tab.locator('#recovery nav.toc a[href="#recovery-2"]').click()
                        assert tab.url == start + "#recovery-2"
                        tab.locator('#recovery a[href="#replacement-3"]').first.click()
                        assert tab.url == start + "#replacement-3"
                        tab.locator('#replacement a[href="#home"]').first.click()
                        assert tab.url == start + "#home"
                    tab.emulate_media(media="print")
                    assert tab.locator("nav.routes").is_hidden() and tab.locator("pre > code").first.is_visible()
                    tab.emulate_media(media="screen")
                    for target in sorted(destinations):
                        tab.locator(f'a[href="{target}"]').first.click()
                        assert tab.url == (folder / target).as_uri() and tab.title()
                        tab.goto(start)
                    assert not errors, errors
                finally:
                    ctx.close()
        finally:
            app.close()
    return len(links)


def run(media, file, output, screens):
    expected = kit.package(media)
    _require(__debug__ and file.name == kit.BUNDLE + ".zip" and _read(file, len(expected)) == expected
             and screens.resolve() == screens and screens.parent == output.parent
             and not screens.is_relative_to(media.resolve()), kit.ERROR)
    screens.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (scratch, proof):
        extract(expected, scratch)
        links = browser(scratch, screens)
        _require(_read(file, len(expected)) == expected and links > 20, kit.ERROR)
        proof.update(passed=True, production_approved=False, release=kit.BOARD, manual_views=2*len(WIDTHS),
                     anchors_checked=links, local_pages=5, shell_blocks=31, external_requests=0, members=13,
                     archive_sha256=sha256(expected).hexdigest(), manual_sha256=sha256((scratch/"START.html").read_bytes()).hexdigest())
    _require(json.loads(_read(output / "summary.json", 8192))["scratch_removed"] is True, kit.ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "file", "output", "screens"):
        cli.add_argument("--"+name, required=True, type=_cli_path)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
