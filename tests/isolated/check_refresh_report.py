"""Exercise the portable score timing chart with and without scripting, entirely offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refresh_report as report

WIDTHS = (320, 375, 480, 640, 720, 721, 768, 900, 925, 926, 1024, 1280, 1440)
THEMES = ("light", "dark")


def layout(page):
    return page.evaluate("""() => {
        const boxes = sel => Array.from(document.querySelectorAll(sel), n => {
            const b=n.getBoundingClientRect();
            if (b.right>innerWidth+.1 || b.left<-.1 || b.height<44) throw Error(sel);
            return [b.left,b.top+scrollY,b.width,b.height];
        });
        if (document.documentElement.scrollWidth > innerWidth) throw Error("horizontal overflow");
        return boxes('nav a,fieldset label').concat(boxes('.stat'));
    }""")


def run(out):
    raw = report.render()
    assert report.REPORT.read_bytes() == raw
    data = report.read_runs()
    out.mkdir(mode=0o700)
    events, tested = [], 0
    url = report.REPORT.as_uri()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for js in (True, False):
            ctx = browser.new_context(offline=True, locale="ko-KR", java_script_enabled=js)
            ctx.on("request", lambda r: events.append("request") if r.url.split("#")[0] != url else None)
            p = ctx.new_page()
            p.set_default_timeout(6000)
            p.on("pageerror", lambda exc: events.append(type(exc).__name__))
            p.goto(url)
            assert p.locator("#results tbody tr").count() == 4
            for w in WIDTHS:
                p.set_viewport_size({"width": w, "height": 940})
                for theme in THEMES:
                    p.emulate_media(color_scheme=theme)
                    if not js:
                        assert not p.locator("#interactive").is_visible()
                        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        continue
                    base = layout(p)
                    for edition, record in data.items():
                        p.locator("input[value=" + edition + "]").check()
                        for wave, source in record["waves"].items():
                            p.locator("input[value=" + wave + "]").check()
                            assert layout(p) == base, (w, edition, wave, base, layout(p))
                            assert p.locator("#measure tr:last-of-type td").first.inner_text() == (
                                f'{record["metrics"][wave + "_visible_seconds"]["p95"]:.3f}')
                            assert str(source["queue_peak"]) + "건" in p.locator("#peak").inner_text()
                            if (w, theme, edition, wave) in {(1280, "light", "standard", "final"),
                                                           (375, "dark", "google", "first")}:
                                p.evaluate("scrollTo(0,0)")
                                p.screenshot(path=out/f"queue-{w}.png", full_page=True)
                            slider = p.locator("#cursor")
                            slider.press("End")
                            assert "공개 40건" in slider.get_attribute("aria-valuetext")
                            slider.press("Home")
                            assert p.locator("#when").inner_text() == f'{source["timeline"][0][0]:.2f}초'
                            slider.press("ArrowRight")
                            assert p.locator("#when").inner_text() == f'{source["timeline"][1][0]:.2f}초'
                            tested += 1
            for section in ("timing", "results", "action", "top"):
                p.locator('a[href="#' + section + '"]').press("Enter")
                p.wait_for_url(url + '#' + section)
                assert p.locator('#' + section).is_visible()
            ctx.close()
        assert not events
        summary = dict(chrome=browser.version, widths=WIDTHS, themes=THEMES, series_checked=tested,
                       offline=True, external_requests=0, keyboard=True, no_script=True,
                       errors=0, menu_shifts=0, report_sha256=sha256(raw).hexdigest())
    (out / "report.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    run(cli.parse_args().output)
