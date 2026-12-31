"""Check the first-lesson steps in START.html without generating any installation media."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.portal_installer.publication_handout import render


RELEASE = "ac34029ae9c2"
WIDTHS = (320, 375, 560, 561, 780, 781, 1280)


def inspect(page, output, edition, arch):
    names = [f"Autograde-Portal-{edition}.zip", "Autograde-Install.pyz", f"Autograde-Runtime-{arch}.zip",
             f"Autograde-Ubuntu-Operations-{RELEASE}.zip"]
    pins = {k: sha256(k.encode()).hexdigest() for k in names}
    page.set_content(render(edition, arch, pins, release=RELEASE).decode())
    command = page.locator('code[data-step="prepare"]').text_content()
    assert command.endswith(f" --archive {names[0]} --runtime {names[2]} --directory classroom-setup")
    assert names[3] in page.locator("#backup").inner_text()
    assert page.locator("#lesson li > strong:first-child").all_text_contents() == ["수락", "공식 제출", "재제출"]
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.locator(".brand").click()
            page.locator('nav a[href="#lesson"]').click()
            assert page.evaluate("""() => {
                const header = document.querySelector('header').getBoundingClientRect();
                const top = document.querySelector('#lesson h2').getBoundingClientRect().top;
                const list = [...document.querySelectorAll('#lesson li')].map(item => item.getBoundingClientRect());
                return location.hash === '#lesson' && header.bottom <= top && top < innerHeight
                    && document.documentElement.scrollWidth <= innerWidth
                    && list.every((row, i) => row.left >= 0 && row.right <= innerWidth && row.height > 0
                            && (!i || row.top >= list[i - 1].bottom))
                    && [...document.querySelectorAll('#lesson *')].every(el => el.scrollWidth <= el.clientWidth);
            }"""), (edition, arch, width, theme)
            if (edition, arch) == ("standard", "amd64") and (width, theme) in ((375, "dark"), (1280, "light")):
                page.screenshot(path=output / f"lesson-{width}.png")


def check(output):
    output.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            page = browser.new_page(offline=True, reduced_motion="reduce")
            page.on("request", lambda req: errors.append(req.resource_type))
            page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
            for edition in ("standard", "google"):
                for arch in ("amd64", "arm64"):
                    inspect(page, output, edition, arch)
            assert not errors, errors
        finally:
            browser.close()
    receipt = dict(passed=True, synthetic=True, production_approved=False, release=RELEASE,
                   external_requests=0, widths=WIDTHS, themes=["light", "dark"], handouts=4)
    (output / "summary.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=Path, required=True)
    if not __debug__:
        cli.error("Run with assertions enabled")
    check(cli.parse_args().output)
