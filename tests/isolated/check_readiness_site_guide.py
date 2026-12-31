"""Exercise the delivered readiness checklist offline with synthetic route reports."""
from argparse import ArgumentParser
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_connection_guide import WIDTHS, THEMES, EDITION
from check_gradebook_site_guide import compact, inspect
from check_gradebook_site_install import screen
from scripts import build_readiness_site as site
from scripts.check_gradebook_site import ROUTES
from scripts.qa_files import _cli_path


def exercise(page, edition):
    other = "standard" if edition == "google" else "google"
    page.locator(f'input[value="{edition}"]').check()
    live = dict(edition=edition, release=site.VERSION, ok=True, installation="verified",
                production_approved=False, routes="passed", internal=[], https=[])
    inspect(page, live, rejected=True)
    inspect(page, dict(live, routes="not_checked", internal=None, https=None))
    expect(page.locator("#httpsStatus")).to_have_text("미점검")
    expect(page.locator("#verdict")).to_contain_text("모두 통과해야")
    page.locator('input[value="live"]').check()
    inspect(page, dict(live, ok=False, routes="failed", internal=list(ROUTES), https=list(ROUTES)))
    expect(page.locator("#problems .issue")).to_have_count(8)
    inspect(page, dict(live, ok=False, routes="failed", https=["api_route"]))
    expect(page.locator("#problems .issue")).to_have_count(1)
    expect(page.locator("#advice")).to_contain_text("인증서")
    expect(page.locator("#problems")).to_contain_text("/v1/")
    inspect(page, live)
    for key in ("#internalStatus", "#httpsStatus"):
        expect(page.locator(key)).to_have_text("8건 통과")
    expect(page.locator("#status")).to_have_text("설치 파일과 접속 경로가 정상입니다.")
    expect(page.locator("#advice")).to_contain_text("준비 상태")
    expect(page.locator("#classroom")).to_contain_text("5분")
    boxes = page.locator("#tasks input")
    assert boxes.count() == (10 if edition == "google" else 9)
    # Route health or installation state cannot auto-complete the two new checks.
    for label in page.locator("#tasks label").all():
        if label.locator("b").inner_text() not in ("관리자 준비 상태 점검", "담당 교수자 확인"):
            label.locator("input").check()
    expect(page.locator("#remaining")).to_have_text("남은 항목 2건")
    for title in ("관리자 준비 상태 점검", "담당 교수자 확인"):
        expect(page.locator("#verdict")).not_to_contain_text("항목을 모두 확인했습니다")
        page.get_by_role("checkbox", name=title).press("Space")
    expect(page.locator("#verdict")).to_contain_text("항목을 모두 확인했습니다")
    page.emulate_media(media="print")
    expect(page.locator("#input")).to_be_hidden()
    expect(page.locator("#command")).to_be_hidden()
    expect(page.locator("#tasks")).to_be_visible()
    expect(page.locator("#verdict")).to_be_visible()
    page.emulate_media(media="screen")
    page.locator("#reset").click()
    page.keyboard.press("Escape")
    expect(page.locator("#verdict")).to_contain_text("항목을 모두 확인했습니다")
    for bad in (dict(live, edition=other), dict(live, release="abc69d6ee0b9"),
                dict(live, production_approved=True), dict(live, internal=["api"]),
                dict(live, extra="not-a-field"), dict(live, ok=1),
                dict(live, ok=False, routes="failed", https=["web","web"]),
                compact(live).replace("{", '{"ok":false,', 1), "not-a-field"):
        inspect(page, bad, rejected=True)
    page.locator("#reset").click()
    page.locator("#agree").click()
    expect(page.locator("#tasks input:checked")).to_have_count(0)


def check(media):
    folder = media / site.FOLDER
    kit = site.build(folder, check=True)
    with screen(folder) as page:
        version = page.context.browser.version
        expect(page.locator("#pin")).to_have_text(site.PIN)
        assert page.locator("nav a").all_text_contents() == ["설치 확인", "진단 결과", "수업 검수", "기록"]
        for target in ("start", "result", "classroom", "finish"):
            page.locator(f'nav a[href="#{target}"]').press("Enter")
            expect(page.locator("#" + target)).to_be_in_viewport()
        for edition in EDITION:
            exercise(page, edition)
        for edition, scope in product(EDITION, ("local", "live")):
            page.locator(f'input[value="{edition}"]').check()
            page.locator(f'input[value="{scope}"]').check()
            command = page.locator("#command").text_content()
            assert command.count(site.COMMAND + ' --root "$root" --expect ' + edition) == (2 if scope == "live" else 1)
            assert ("--routes-stdin" in command) == (scope == "live")
            subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
        for width, theme, edition, scope in product(WIDTHS, THEMES, EDITION, ("local", "live")):
            page.set_viewport_size({"width": width, "height": 900})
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
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert site.build(folder, check=True) == kit
    return dict(kit, passed=True, chrome=version, synthetic_reports=True, external_requests=0,
                script_syntax_checked=4, print_checked=True, keyboard_links=4, rejected_cases_per_edition=10,
                classroom_items=dict(standard=9, google=10), manual_readiness_steps=2,
                layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*2, widths=WIDTHS)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
