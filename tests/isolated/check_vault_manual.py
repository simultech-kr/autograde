"""Open the delivered ZIP in a disposable local browser profile. Never install the tools."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scripts import build_ubuntu_vault as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _require, _cli_path

WIDTHS = (320, 375, 768, 1024, 1366)


def inspect(raw, folder):
    with ZipFile(BytesIO(raw)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist())) == 17
        for entry in archive.infolist():
            name = Path(entry.filename).name
            assert entry.filename == kit.BUNDLE + "/" + name and entry.external_attr >> 16 == 0o100600
            _write(folder / name, archive.read(entry))
    hashes = "".join(f"{sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(folder.iterdir())
                     if f.name != "SHA256SUMS")
    assert (folder / "SHA256SUMS").read_text() == hashes
    commands = re.findall(r"^" + chr(96)*3 + r"bash\n(.*?)\n" + chr(96)*3, (folder / "SCHEDULE.md").read_text(), re.M | re.S)
    assert len(commands) == 10
    privileged = re.findall(r"sudo /bin/bash -euc '(.*?)' --", "\n".join(commands), re.S)
    assert len(privileged) == 2
    for source in commands + privileged:
        subprocess.run(["/bin/bash", "-n"], input=source.encode(), check=True)
    return commands


def browser(folder, commands, screens):
    start = (folder / "START.html").as_uri()
    guide = (folder / "GUIDE.html").as_uri()
    recovery = (folder / "RECOVERY.html").as_uri()
    checklist = (folder / kit.kit.PAGE).as_uri()
    allow = {start, guide, recovery, checklist}
    errors = []
    with sync_playwright() as playwright:
        app = playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for scheme in ("light", "dark"):
                context = app.new_context(color_scheme=scheme, offline=True, reduced_motion="reduce")
                try:
                    tab = context.new_page()
                    tab.set_default_timeout(5000)
                    tab.on("request", lambda req: None if req.url.split("#")[0] in allow else errors.append("request"))
                    tab.on("console", lambda msg: errors.append("error") if msg.type == "error" else None)
                    tab.on("pageerror", lambda _: errors.append("page"))
                    for width in WIDTHS:
                        tab.set_viewport_size(dict(width=width, height=820))
                        tab.goto(start)
                        tab.locator('a[href="GUIDE.html"]').first.click()
                        assert tab.url == guide
                        links = tab.locator("a[href]").evaluate_all("nodes=>nodes.map(n=>n.getAttribute('href'))")
                        assert {k for k in links if not k.startswith("#")} == {"START.html", "RECOVERY.html"}
                        assert tab.locator("pre > code").all_text_contents() == commands
                        assert tab.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
                            [...document.querySelectorAll('a[href^="#"]')].every(a => document.querySelectorAll(a.hash).length===1) &&
                            [...document.querySelectorAll('nav,article,table,pre')].every(el => el.scrollWidth<=el.clientWidth+1)""")
                        if (width, scheme) in ((1366, "light"), (375, "dark")):
                            _write(screens / f"guide-{width}.png", tab.screenshot())
                        tab.locator('a[href="#schedule-6"]').first.click()
                        assert tab.url == guide + "#schedule-6"
                        tab.locator('a[href="RECOVERY.html"]').last.click()
                        assert tab.url == recovery
                        tab.locator("#open-checklist").click()
                        assert tab.url == checklist
                        tab.goto(guide)
                        tab.locator("#open-checklist").click()
                        assert tab.url == start and not errors
                finally:
                    context.close()
        finally:
            app.close()
    return len(links)


def run(media, file, output, screens):
    raw = kit.package(media)
    _require(__debug__ and file.name == kit.BUNDLE + ".zip" and _read(file, len(raw)) == raw
             and screens.parent == output.parent and screens.resolve() == screens
             and not screens.is_relative_to(media.resolve()), kit.ERROR)
    screens.mkdir(mode=0o700)
    with stable_run.attempt(output, media) as (scratch, proof):
        blocks = inspect(raw, scratch)
        count = browser(scratch, blocks, screens)
        _require(_read(file, len(raw)) == raw, kit.ERROR)
        proof.update(passed=True, production_approved=False, release=kit.BOARD, archive_sha256=sha256(raw).hexdigest(),
                     members=17, shell_blocks=len(blocks), admin_shell_blocks=2, links=count, external_requests=0,
                     views=2*len(WIDTHS), guide_sha256=sha256((scratch/"GUIDE.html").read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "file", "output", "screens"):
        cli.add_argument("--"+name, required=True, type=_cli_path)
    os.umask(0o077)
    run(**vars(cli.parse_args()))
