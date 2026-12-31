"""Self-contained Chrome check of the Ubuntu preflight reader. No real hosts or user reports."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import ubuntu_course_review as review, ubuntu_course_preflight as probe
from scripts.build_guided_delivery import SEAT_CATALOG_PIN
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _read, _cli_path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ubuntu_choice import WIDTHS, THEMES, STUBS


def fixture(arch="amd64", edition=None, failures=False, *, probe=probe):
    system = {"amd64": "x86_64", "arm64": "aarch64"}[arch]
    file = Path(f"Autograde-Classroom-{probe.RELEASE}-{edition}-{arch}.zip") if edition else None
    with (patch.object(probe, "_ubuntu", return_value=True), patch.object(probe.os, "getuid", return_value=1000),
          patch.object(probe.os, "geteuid", return_value=1000), patch.object(probe.platform, "machine", return_value=system),
          patch.object(probe, "_tools", return_value=dict.fromkeys(("git", "nginx", "openssl", "node"))),
          patch.object(probe, "_python", return_value=True), patch.object(probe, "_matches", return_value=True),
          patch.object(probe, "_probe", side_effect=["v24.18.0", "11.0.0"]),
          patch.object(probe, "_docker", return_value="private host" if failures else ""),
          patch.object(probe, "_space", side_effect=["private folder" if failures else "", ""]),
          patch.object(probe, "_occupied", return_value={18082} if failures else set())):
        return probe.check(file)


def fits(page):
    assert page.evaluate("""() => document.documentElement.scrollWidth<=innerWidth &&
      [...document.querySelectorAll('textarea,select,section,aside,button,.row')].every(el=>
      !el.clientWidth || el.scrollWidth<=el.clientWidth+1)""")


def load(page, report):
    data = report if isinstance(report, bytes) else json.dumps(report, ensure_ascii=False).encode()
    page.locator("#file").set_input_files(dict(name="data.json", mimeType="application/json", buffer=data))
    page.wait_for_function("""() => document.querySelector('#error').textContent || !document.querySelector('#report').hidden""")


def inspect(page, width, theme, output, scratch, tool, *, probe=probe):
    assert page.locator("#pin").text_content() == sha256(tool).hexdigest()
    assert page.locator("#release").inner_text() == probe.RELEASE
    guided = probe.RELEASE in (review.BOARD, review.SEAT)
    if guided:
        assert "설치 ZIP 미선택" in page.locator("#selection").inner_text()
        assert page.locator("#handover li").count() == 3
        text = page.locator("#review").inner_text()
        for token in ("RECEIVE.html", f"Autograde-Tools-{probe.RELEASE}.zip", "delivery.json.sig",
                      "publisher.pub", "Receive.pyz prepare", "autograde-new/START.html"):
            assert token in text
        if probe.RELEASE == review.SEAT:
            assert review.BOARD not in text
            assert f"Autograde-Ubuntu-Handover-{probe.RELEASE}.html" in text and "공용 좌석 교대" in text
            toggle = page.locator("#intake summary")
            toggle.click()
            assert SEAT_CATALOG_PIN in page.locator("#intake").inner_text()
            fits(page)
            toggle.click()
    assert page.locator("#kit").input_value() == "" and page.locator("#report").is_hidden()
    fits(page)
    if width == 1280 and theme == "light":
        with page.expect_download() as downloaded:
            page.locator("#download").click()
        file = downloaded.value
        assert file.suggested_filename == review.PROGRAM.name
        file.save_as(scratch / file.suggested_filename)
        assert _read(scratch / file.suggested_filename, 32768) == tool
        file.delete()
        page.screenshot(path=output / "prepare.png", full_page=True)
    page.locator('nav a[href="#review"]').click()
    page.locator('a[href="#review"][aria-current]').wait_for()
    page.locator('nav a[href="#prepare"]').click()
    page.locator('a[href="#prepare"][aria-current]').wait_for()
    load(page, fixture(probe=probe))
    assert "ZIP 미점검" in page.locator("#context").inner_text()
    if guided:
        assert "RECEIVE.html" in page.locator("#next").inner_text()
    for edition, arch in probe.KITS:
        name = f"Autograde-Classroom-{probe.RELEASE}-{edition}-{arch}.zip"
        page.locator("#kit").select_option(name)
        assert page.locator("#report").is_hidden() and not page.locator("#context").inner_text()
        assert page.locator("#command").evaluate("el=>el.scrollHeight<=el.clientHeight+1")
        command = page.locator("#command").input_value()
        assert command == ("(umask 077 && set -C && python3.12 -ISB ubuntu_course_preflight.py --archive delivery/"
                           + name + " --json > readiness.json)")
        page.locator("#copy").click()
        assert page.evaluate("probe.copied.at(-1)") == command
        load(page, fixture(arch, edition, probe=probe))
        if guided:
            label = "Google 연동판" if edition == "google" else "표준판"
            for field in ("#selection", "#context"):
                assert all(value in page.locator(field).inner_text() for value in (arch, label, probe.RELEASE))
            assert all(value in page.locator("#next").inner_text() for value in
                       ("RECEIVE.html", "Receive.pyz prepare", "START.html"))
        assert "점검 통과" in page.locator("#outcome").inner_text() and page.locator("#passed .row").count() == 16
        fits(page)
        load(page, fixture(arch, probe=probe))
        assert page.locator("#report").is_hidden() and "기록의 ZIP" in page.locator("#error").inner_text()
    page.evaluate("probe.denied=true")
    page.locator("#copy").click()
    assert page.locator("#command").evaluate("el=>el===document.activeElement && el.selectionEnd===el.value.length")
    page.locator("#kit").select_option("")
    r = fixture(failures=True, probe=probe)
    r["next_step"] = "<img src='https://invalid.test/'>"
    load(page, r)
    assert "필수 확인 2건" == page.locator("#outcome").inner_text()
    assert "권장 확인 1건" in page.locator("#context").inner_text()
    assert page.locator("#issues .row").count() == 3 and "private" not in page.content()
    assert "invalid.test" not in page.content()
    fits(page)
    if (width, theme) in ((375, "dark"), (1280, "light")):
        page.locator("#report").screenshot(path=output / f"issues-{width}.png")
    page.locator("#print").click()
    assert page.evaluate("probe.prints") == 1
    page.locator("#clear").click()
    assert page.locator("#report").is_hidden() and not page.locator("#passed").inner_text()
    good = fixture(probe=probe)
    other = review.BOARD if probe.RELEASE != review.BOARD else review.COURSE
    for bad in (b"not JSON", b" " * 32769, dict(good, release=other), dict(good, ok=False),
                dict(good, production_approved=True), dict(good, checks=[]), dict(good, arch=["amd64"]),
                dict(good, archive_matched=True), dict(good, checks=good["checks"][:-1]+good["checks"][:1])):
        load(page, good)
        assert page.locator("#report").is_visible()
        load(page, bad)
        assert page.locator("#report").is_hidden() and "읽을 수 없습니다" in page.locator("#error").inner_text()
    fits(page)


def check(page, catalog, output, *, release=review.COURSE):
    html = _read(page, 65536)
    assert html == review.render(catalog, release=release)
    # Only execute the locally pinned probe, never extract code from the supplied page.
    tool = review.probe_bytes(catalog, release=release)
    probe = ModuleType("trusted_preflight")
    probe.__file__ = str(review.PROGRAM)
    exec(compile(tool, probe.__file__, "exec", dont_inherit=True), probe.__dict__)
    assert probe.RELEASE == release and len(probe.KITS) == 4
    errors = []
    with qa_run.attempt(output, catalog.parent, preserve_busy=True) as (scratch, result):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=scratch)
            try:
                context = browser.new_context(offline=True, service_workers="block", reduced_motion="reduce")
                context.add_init_script(STUBS)
                context.on("request", lambda r: errors.append(r.resource_type) if r.url != page.as_uri() else None)
                for theme in THEMES:
                    for width in WIDTHS:
                        tab = context.new_page()
                        tab.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                        tab.set_default_timeout(5000)
                        tab.emulate_media(color_scheme=theme)
                        tab.set_viewport_size(dict(width=width, height=940))
                        tab.goto(page.as_uri())
                        inspect(tab, width, theme, output, scratch, tool, probe=probe)
                        tab.close()
                context.close()
                assert not errors, errors
            finally:
                browser.close()
        assert html == review.render(catalog, release=release) == _read(page, 65536)
        verified_builds.wait_idle(scratch)
        result.update(passed=True, production_approved=False, synthetic=True, external_requests=0, themes=THEMES,
                      widths=WIDTHS, options=5, invalid_cases_per_screen=9, download_checked=True, copy_mocked=True,
                      print_mocked=True, selection_fallback=True, release=probe.RELEASE,
                      page_sha256=sha256(html).hexdigest(), tool_sha256=sha256(tool).hexdigest())
        if release == review.SEAT:
            result.update(intake_sha256sums=SEAT_CATALOG_PIN, handover_named=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    for key in ("page", "catalog", "output"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--release", action="append", choices=review.RELEASES)
    if not __debug__:
        cli.error("Keep assertions on")
    args = vars(cli.parse_args())
    if args["release"] and len(args["release"]) != 1:
        cli.error("--release는 한 번만 지정하세요.")
    args["release"] = args["release"][0] if args["release"] else review.COURSE
    check(**args)
