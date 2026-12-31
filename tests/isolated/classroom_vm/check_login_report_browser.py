"""Read-only comparison of the published Ubuntu report to two verified receipts, using offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_ubuntu_login import publish
from check_ubuntu_login_update import verify
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read

WIDTHS = (320, 390, 640, 768, 1024, 1366)


def check(args):
    pin = publish(args.media, args.standard, args.google, args.report, read_only=True)
    html = _read(args.report, 256 << 10)
    assert pin == sha256(html).hexdigest()
    metrics = {ed: verify(args.media, ed, getattr(args, ed))["overlap"] for ed in ("standard", "google")}
    assert args.output.parent.resolve(strict=True) == args.output.parent
    args.output.mkdir(mode=0o700)
    failures, pictures = [], {}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        ctx = browser.new_context(locale="ko-KR", java_script_enabled=False, offline=True, service_workers="block")
        ctx.on("request", lambda req: failures.append(req.resource_type))
        ctx.route("**/*", lambda route: route.abort())
        page = ctx.new_page()
        page.set_default_timeout(4000)
        page.set_content(html.decode())
        assert page.locator("main h1").count() == 1 and page.locator("article").count() == 2
        assert not page.locator("form,script,a,iframe,link,object,img,embed").count()
        for ed, values in metrics.items():
            card = page.locator(f'article[data-edition="{ed}"]')
            assert card.is_visible()
            for key in ("p95_ms", "max_ms"):
                assert card.locator(f'[data-metric="{key}"]').inner_text() == f"{values[key]:,} ms"
            for key in ("before", "after"):
                row = card.locator(f'[data-metric="{key}"] td')
                assert row.all_inner_texts() == [f"{values[key][kind]}건" for kind in ("pending", "running")]
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert page.locator("article,dd,td,th,section,#preservation,#field").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().right<=innerWidth+1&&"
                    "el.getBoundingClientRect().left>=-1&&el.scrollWidth<=el.clientWidth+1)")
                if (theme, width) in (("dark", 390), ("light", 1366)):
                    # Capture a single viewport. Full-page stitching can repeat the
                    # first tile and drop the institution checklist on long pages.
                    height = page.evaluate("document.documentElement.scrollHeight")
                    page.set_viewport_size({"width": width, "height": height})
                    assert page.evaluate("""document.documentElement.scrollHeight === innerHeight &&
                        document.querySelector('header').getBoundingClientRect().top === 0 &&
                        document.querySelector('footer').getBoundingClientRect().bottom <= innerHeight""")
                    raw = page.screenshot(animations="disabled")
                    filename = f"report-{width}.png"
                    _write(args.output / filename, raw)
                    pictures[filename] = sha256(raw).hexdigest()
        page.emulate_media(media="print")
        assert page.locator("#preservation").is_visible() and page.locator("#field").is_visible()
        assert not failures
        info = dict(passed=True, production_approved=False, widths=WIDTHS, themes=["light", "dark"],
                    javascript_enabled=False, external_requests=0, print_sections_visible=True,
                    images=pictures, chrome=browser.version, report_sha256=pin)
        ctx.close()
    _write(args.output / "summary.json", (json.dumps(info, indent=2, sort_keys=True) + "\n").encode())
    print("Checked", len(WIDTHS) * 2, "offline screen layouts, score and timing tables")


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("media", "report", "standard", "google", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and os.getuid() != 0):
        parser.error("Use python3.12 -IB as a regular user")
    os.umask(0o077)
    check(args)
