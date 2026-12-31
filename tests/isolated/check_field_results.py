"""Recheck exported Ubuntu evidence and render the exact operator result files offline in Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE)]
import check_field_trial as arm
from check_field_guide import _capture, _inputs
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read
from tests.isolated.field_profiles import profile, select_release

WIDTHS = (320, 390, 640, 768, 1024, 1366)


def check(args):
    kit = profile(args.release)
    originals = _inputs(args.delivery, args.media, kit=kit)
    receipt = arm.verify(args.media, args.delivery, args.reports, kit=kit)
    blocked, images = [], {}
    assert not os.path.lexists(args.output) and args.output.parent.resolve(strict=True) == args.output.parent
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        ctx = browser.new_context(locale="ko-KR", offline=True, java_script_enabled=False, service_workers="block")
        ctx.on("request", lambda request: blocked.append(request.resource_type))
        ctx.route("**/*", lambda route: route.abort())
        page = ctx.new_page()
        page.set_default_timeout(4000)
        for ed in ("standard", "google"):
            folder = args.reports / ed
            html = _read(folder / "RESULT.html", 256 << 10)
            summary = _read(folder / "summary.json", 128 << 10)
            assert sha256(html).hexdigest() == receipt["files"][ed]["RESULT.html"]
            assert sha256(summary).hexdigest() == receipt["files"][ed]["summary.json"]
            page.set_content(html.decode())
            assert kit.RELEASE in page.locator("body").inner_text()
            assert not page.locator("a,script,iframe,form,object,img,embed,link").count()
            assert page.locator("main h1").count() == 1 and "80건" in page.locator("h1").inner_text()
            assert page.locator("dd").all_inner_texts() == ["80 / 80건", "80 / 80건", "81건"]
            trial = json.loads(summary)["trial"]
            values = (trial["setup_seconds"], trial["first"]["receipt_seconds"],
                      trial["second"]["receipt_seconds"], *(trial["timing"][k] for k in (
                          "receipt_to_running_seconds", "running_to_graded_seconds",
                          "graded_to_publication_seconds", "receipt_to_publication_seconds")))
            assert page.locator("td").all_inner_texts() == [f"{p[k]:.3f}초" for p in values for k in ("p95", "max")]
            assert ("Classroom" in page.locator("aside").inner_text()) == (ed == "google")
            for theme in ("light", "dark"):
                page.emulate_media(media="screen", color_scheme=theme)
                for width in WIDTHS:
                    page.set_viewport_size(dict(width=width, height=850))
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("header,footer,th,td,dt,dd,aside,section").evaluate_all(
                        "els=>els.every(e=>e.getBoundingClientRect().left>=-1 && "
                        "e.getBoundingClientRect().right<=innerWidth+1 && e.scrollWidth<=e.clientWidth+1)")
                    if (ed, theme, width) in (("standard", "light", 1366), ("google", "dark", 390)):
                        images[f"{ed}-{width}.png"] = _capture(page, width)
            page.emulate_media(media="print")
            assert page.locator("aside").is_visible() and page.locator("footer").is_visible()
        ctx.close()
        assert not blocked
    assert _inputs(args.delivery, args.media, kit=kit) == originals
    assert arm.verify(args.media, args.delivery, args.reports, kit=kit) == receipt
    args.output.mkdir(mode=0o700)
    for name, raw in images.items():
        _write(args.output / name, raw)
    result = dict(passed=True, production_approved=False, release=kit.RELEASE, external_requests=0, javascript_enabled=False,
                  chrome=version, screen_checks=4 * len(WIDTHS), widths=WIDTHS, themes=["light", "dark"],
                  prints=2, images={name: sha256(raw).hexdigest() for name, raw in images.items()},
                  reports={ed: files["RESULT.html"] for ed, files in receipt["files"].items()})
    _write(args.output / "summary.json", (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    print("Both operator reports, receipt counts, timing tables and 24 layouts checked offline.")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    select_release(cli)
    for arg in ("media", "delivery", "reports", "output"):
        cli.add_argument("--" + arg, type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -IB with Chrome and Playwright")
    check(cli.parse_args())
