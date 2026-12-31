"""Offline Chrome acceptance with synthetic .40 guest records and .39 references only."""
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_performance_briefing import field_briefing, sample, ubuntu_arm_field, verify_ui
from check_publication_briefing import field


def fixture(arch, edition, workers):
    row = sample(edition, workers, target=40, arch=arch)
    row["runs"][0]["web_capacity"]["final_visible_seconds"] = {"p95": 1, "max": 2}
    return row


def verify_series(page, path, arch):
    pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    current = [sample(target=40, arch=arch, longest=35), sample(target=40, arch=arch, minute=1, longest=17),
               sample("google", target=40, arch=arch, longest=31), sample(target=40, workers=8, arch=arch, longest=22)]
    prior = [sample(arch=arch, longest=31), sample(arch=arch, minute=1, longest=29),
             sample("google", arch=arch, longest=31), sample(workers=8, arch=arch, longest=31)]
    path.write_bytes(field_briefing.render(current, target=40, baseline=prior, ubuntu_arm_bundles=pins))
    page.goto(path.as_uri())
    expect(page.locator("#mode")).to_contain_text("개발팀 측정")
    expect(page.locator("#intake")).to_be_hidden()
    expect(page.locator("#trial")).to_have_value("1")
    expect(page.locator("#trialRows tr")).to_have_count(4)
    expect(page.locator("#trialRows tr").nth(1)).to_have_text("R10.49.39 · 2회2.000초29.000초")
    expect(page.locator("#trialRows .active")).to_have_text("R10.49.40 · 2회2.000초17.000초")
    expect(page.locator("#alternatives tr")).to_have_count(2)
    page.locator("#limit").select_option("30")
    expect(page.locator("#range")).to_contain_text("R10.49.40을 2회")
    expect(page.locator("#range")).to_contain_text("R10.49.39의 2회")
    expect(page.locator("#range")).to_contain_text("4.000초 길었습니다.")
    expect(page.locator("#range")).to_contain_text("30초 목표 충족 1 / 2회")
    page.locator("#observations input").first.check()
    page.locator("#trial").select_option("0")
    expect(page.locator("#trialRows .active")).to_contain_text("35.000초")
    expect(page.locator("#finalMax")).to_have_text("35.000초")
    expect(page.locator("#observations input:checked")).to_have_count(0)
    expect(page.locator("#advice")).to_have_attribute("data-stage", "delay")
    page.locator("#workers").select_option("8")
    expect(page.locator("#trial")).to_be_hidden()
    expect(page.locator("#range")).to_contain_text("9.000초 짧았습니다.")
    page.locator("#edition").select_option("google")
    expect(page.locator("#trialRows tr")).to_have_count(2)
    expect(page.locator("#range")).to_contain_text("이전 버전과 같습니다.")
    expect(page.locator("#workers")).to_have_value("4")
    expect(page.locator("#workers")).to_be_disabled()
    expect(page.locator("#compare")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check():
    if not __debug__:
        raise RuntimeError("Run without Python optimization.")
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        with p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for arch in ("amd64", "arm64"):
                root = Path(tmp).resolve() / arch
                root.mkdir()
                start = root / "START.html"
                guest = root / "RESULT.html"
                with ZipFile(BytesIO(field.preparation(40, arch=arch))) as bundle:
                    html = bundle.read("START.html")
                    renderer = {}
                    exec(compile(bundle.read("field_result.py"), "field_result.py", "exec"), renderer)
                start.write_bytes(html)
                guest.write_bytes(renderer["page"](html, fixture(arch, "google", 8)))
                for width, theme in ((1366, "light"), (768, "dark"), (375, "light"), (320, "dark")):
                    errors = []
                    with browser.new_context(viewport={"width": width, "height": 870}, color_scheme=theme,
                                             offline=True, locale="ko-KR", service_workers="block") as ctx:
                        ctx.on("request", lambda r: errors.append("network") if not r.url.startswith("file:") else None)
                        ctx.on("weberror", lambda e: errors.append(str(e.error)))
                        page = ctx.new_page()
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        verify_ui(page, start, html, arch, width, fixture=fixture, previous=39)
                        page.goto(guest.as_uri())
                        expect(page.locator("#mode")).to_contain_text("Ubuntu 모의 수업 기록")
                        expect(page.locator("#results")).to_be_visible()
                        expect(page.locator("#edition")).to_have_value("google")
                        expect(page.locator("#workers")).to_have_value("8")
                        expect(page.locator("#finalMax")).to_have_text("2.000초")
                        expect(page.locator("#trial")).to_have_count(0)
                        expect(page.locator("body")).not_to_contain_text("R10.49.39")
                        expect(page.locator("#intake")).to_be_hidden()
                        verify_series(page, root / f"COMPARISON-{width}.html", arch)
                        assert not errors and not ctx.cookies(), errors
                        print("PASS offline Chrome", browser.version, arch, width, theme,
                              "synthetic R10.49.40 guest and faculty comparison", flush=True)


if __name__ == "__main__":
    check()
