"""Exercise the offline field checklist with actual live/stopped results and malformed inputs."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_connection_guide import WIDTHS, THEMES, EDITION
from check_gradebook_site_install import screen
from scripts import build_gradebook_site as site
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _read, _cli_path

PROOF = HERE.parents[1] / "docs/testing/assets/grade176"


def compact(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"))


def inspect(page, row, *, rejected=False):
    page.locator("#input").fill(row if type(row) is str else compact(row))
    page.locator("#inspect").click()
    expect(page.locator("#input")).to_have_value("")
    if rejected:
        expect(page.locator("#error")).not_to_be_empty()
        expect(page.locator("#fileStatus")).to_have_text("확인 전")
        expect(page.locator("#problems")).to_be_empty()
        expect(page.locator("#verdict")).not_to_contain_text("항목을 모두 확인했습니다")
        assert "not-a-field" not in page.content()
    else:
        expect(page.locator("#error")).to_be_empty()


def check(output):
    if output:
        output.mkdir(mode=0o700)
    images = {}
    with TemporaryDirectory(dir="/private/tmp", prefix="gradebook-check-") as temp:
        folder = Path(temp) / site.FOLDER
        kit = site.build(folder)
        reports = {edition: json.loads(_read(PROOF / ("site-" + edition + ".json"), 32 << 10)) for edition in EDITION}
        assert all(r["passed"] and r["kit"] == kit and r["scratch_removed"] for r in reports.values())
        with screen(folder) as page:
            print_version = page.context.browser.version
            assert page.locator("nav a").all_text_contents() == ["설치 확인", "진단 결과", "수업 검수", "기록"]
            for target in ["start", "result", "classroom", "finish"]:
                page.locator(f'nav a[href="#{target}"]').press("Enter")
                expect(page.locator("#" + target)).to_be_in_viewport()
            for edition, scope in product(EDITION, ("local", "live")):
                page.locator(f'input[value="{edition}"]').check()
                page.locator(f'input[value="{scope}"]').check()
                text = page.locator("#command").text_content()
                assert text.count("--expect " + edition) == (2 if scope == "live" else 1)
                subprocess.run(["/bin/bash", "-n"], input=text, text=True, check=True)
                page.locator("#reset").click()

            for edition, trial in reports.items():
                live, stopped = trial["report_live"], trial["report_stopped"]
                page.locator(f'input[value="{edition}"]').check()
                inspect(page, live, rejected=True)
                inspect(page, dict(live, routes="not_checked", internal=None, https=None))
                expect(page.locator("#httpsStatus")).to_have_text("미점검")
                expect(page.locator("#verdict")).to_contain_text("모두 통과해야")
                page.locator('input[value="live"]').check()
                inspect(page, stopped)
                expect(page.locator("#problems .issue")).to_have_count(8)
                expect(page.locator("#checks")).to_have_attribute("open", "")
                inspect(page, dict(live, ok=False, routes="failed", https=["api_route"]))
                expect(page.locator("#problems .issue")).to_have_count(1)
                expect(page.locator("#advice")).to_contain_text("인증서")
                expect(page.locator("#problems")).to_contain_text("/v1/")
                inspect(page, live)
                expect(page.locator("#internalStatus")).to_have_text("8건 통과")
                expect(page.locator("#httpsStatus")).to_have_text("8건 통과")
                expect(page.locator("#problems")).to_be_empty()
                boxes = page.locator("#tasks input")
                assert boxes.count() == (8 if edition == "google" else 7)
                for box in boxes.all():
                    box.check()
                expect(page.locator("#verdict")).to_contain_text("항목을 모두 확인했습니다")
                page.locator("#reset").click()
                page.keyboard.press("Escape")
                expect(page.locator("#verdict")).to_contain_text("항목을 모두 확인했습니다")
                other = "standard" if edition == "google" else "google"
                page.locator(f'input[value="{other}"]').click()
                page.locator("#cancel").click()
                expect(page.locator(f'input[value="{edition}"]')).to_be_checked()
                page.emulate_media(media="print")
                expect(page.locator("#input")).to_be_hidden()
                expect(page.locator("#command")).to_be_hidden()
                expect(page.locator("#tasks")).to_be_visible()
                expect(page.locator("#verdict")).to_be_visible()
                page.emulate_media(media="screen")
                for bad in (dict(live, edition=other), dict(live, production_approved=True), dict(live, internal=["api"]),
                            dict(live, extra="not-a-field"), dict(live, release="6927bcf50145"), dict(live, ok=1),
                            dict(stopped, internal=["web", "web"]), compact(live).replace("{", '{"ok":false,', 1),
                            "not-a-field"):
                    inspect(page, bad, rejected=True)
                page.locator("#reset").click()
                page.locator("#agree").click()
                expect(page.locator("#tasks input:checked")).to_have_count(0)
            for width, theme, edition, scope in product(WIDTHS, THEMES, EDITION, ("local", "live")):
                page.set_viewport_size({"width":width, "height":900})
                page.emulate_media(color_scheme=theme)
                page.locator(f'input[value="{edition}"]').check()
                page.locator(f'input[value="{scope}"]').check()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert page.locator("nav a, .choices label, button:visible, #tasks label, summary:visible").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44 && el.scrollWidth<=el.clientWidth+1)")
                assert page.locator("pre").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
                if width >= 801:
                    tops = page.locator("legend, .caption").evaluate_all("els=>els.map(e=>e.getBoundingClientRect().top)")
                    assert abs(tops[0]-tops[2]) <= 1
                if output and (width,theme,edition,scope) in (
                        (1366,"light","standard","local"), (390,"dark","google","live")):
                    name = f"site-{width}.png"
                    page.evaluate("scrollTo(0,0)")
                    photo = page.screenshot(animations="disabled")
                    _write(output / name, photo)
                    images[name] = sha256(photo).hexdigest()
            assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
            assert site.build(folder, check=True) == kit
    assert not os.path.lexists(temp)
    return dict(passed=True, production_approved=False, chrome=print_version, zip_sha256=kit["zip_sha256"],
                images=images, live_and_stopped=True, external_requests=0, temporary_removed=True, print_checked=True,
                keyboard_links=4, layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*2, rejected_cases_per_edition=10)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().output), sort_keys=True, indent=2))
