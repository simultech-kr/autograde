"""Responsive and print checks for station receipts. Run with an isolated Playwright test environment."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.check_portal_classroom import fit, image_for, render_summary

WIDTHS = [320, 360, 390, 540, 640, 641, 680, 768, 1100, 1366]


def variant(ed, cpu):
    # ARM64 guest evidence supplies test content. An x86 label is only a UI fixture.
    data = fit._object(fit.base._read(ROOT / f"docs/testing/assets/portal54/ubuntu-new/{ed}.json"))
    fit.linux_install(data, ed, "ubuntu-arm64")
    if cpu == "amd64":
        data.update(target="ubuntu-amd64", grader=image_for(cpu),
                    kit_sha256=fit._catalog()[f"Autograde-Compact-{ed}-ubuntu-amd64.zip"])
    fit.linux_install(data, ed, "ubuntu-" + cpu)
    return render_summary(data)


def current_variant(ed, cpu):
    from scripts import station55_receipts as current

    data = current.base._read(ROOT / f"docs/testing/assets/portal55/ubuntu-install/{ed}.json")
    actual = json.loads(data)
    current.validate(actual, ed, "ubuntu-arm64")
    if cpu == "amd64":
        # Exercise the different label without creating a machine-readable pass report.
        target = current.expected(ed, "ubuntu-amd64")
        actual.update({key: target[key] for key in ("target", "grader", "kit_sha256")})
    return current.render(actual)


def run(output, channel=None, release=54):
    if release not in (54, 55):
        raise ValueError("Unsupported release")
    render = current_variant if release == 55 else variant
    output = output.absolute()
    output.mkdir(mode=0o700)
    screens = []
    pages = []
    problems = []
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, args=["--disable-background-networking"])
        ctx = browser.new_context(offline=True, reduced_motion="reduce", service_workers="block")
        page = ctx.new_page()
        page.on("request", lambda r: problems.append("remote") if not r.url.startswith("file:") else None)
        page.on("pageerror", lambda _: problems.append("pageerror"))
        page.on("console", lambda log: problems.append("console") if log.type == "error" else None)
        for ed in ("standard", "google"):
            for cpu in ("amd64", "arm64"):
                target = Path(tmp).resolve() / f"{ed}-{cpu}.html"
                target.write_bytes(render(ed, cpu))
                page.goto(target.as_uri())
                assert f"R10.49.{release}" in page.locator("header").inner_text()
                assert page.locator("dd").all_text_contents()[:2] == ["60점", "100점"]
                assert page.locator("script, img, link, a, iframe, form, [src]").count() == 0
                for theme in ("dark", "light"):
                    page.emulate_media(media="screen", color_scheme=theme)
                    for width in WIDTHS:
                        page.set_viewport_size({"width": width, "height": 800})
                        errors = page.evaluate("""() => {
                          const rect = el => el.getBoundingClientRect();
                          const elements = [...document.querySelectorAll("header,main,footer,h1,h2,li,dd,dt,td,th")];
                          const errors = elements.filter(el => el.scrollWidth > el.clientWidth + 1 ||
                            rect(el).left < -0.5 || rect(el).right > innerWidth + .5).map(el=>el.tagName);
                          const sections = ["header","main","footer"].map(k=>rect(document.querySelector(k)));
                          if (sections.some(s=>Math.abs(s.x-sections[0].x)>.5 ||
                              Math.abs(s.width-sections[0].width)>.5)) errors.push("edge");
                          if (document.documentElement.scrollWidth > innerWidth ||
                              getComputedStyle(document.querySelector("header")).display!=="flex") errors.push("css");
                          return errors;
                        }""")
                        if errors:
                            raise ValueError((ed, cpu, width, theme, errors))
                        if ed == "google" and cpu == "arm64" and (width, theme) in ((390, "dark"), (1100, "light")):
                            height = page.evaluate("document.documentElement.scrollHeight")
                            page.set_viewport_size({"width": width, "height": height})
                            page.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
                            page.screenshot(path=output / f"preview-{width}.png")
                        screens.append([ed, cpu, theme, width])
                page.emulate_media(media="print")
                pdf = page.pdf(prefer_css_page_size=True, print_background=True)
                assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1, (ed, cpu)
                pages.append([ed, cpu, 1])
        browser.close()
    assert not problems
    template = "station55_receipts.py" if release == 55 else "classroom_trial_summary.py"
    data = dict(release=f"R10.49.{release}", layout_only=True, field_rehearsal=False, themes=["light", "dark"],
                synthetic=True, network_requests=0, widths=WIDTHS, views=len(screens), a4_pages=pages,
                template_sha256=sha256((ROOT / "scripts" / template).read_bytes()).hexdigest(),
                previews=f"ARM64 VM .{release} synthetic receipts", production_approved=False)
    (output / "layout.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"{len(screens)} screens, {len(pages)} single-page A4 prints, no network")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--channel")
    parser.add_argument("--release", type=int, choices=(54, 55), default=54)
    args = parser.parse_args()
    run(args.output, args.channel, args.release)
