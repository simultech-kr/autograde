"""Offline source setup → profile → plan → actual startup CSV, without installing."""
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest


def test_source_rubric_setup(request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Specify the installed Chrome or Chromium channel")
    from playwright.sync_api import expect, sync_playwright
    from check_setup_page import PROFILE, TARGETS, EDITION, WIDTHS, alignment
    from scripts.deploy.installation_profile import RUBRIC, load_profile, render_installation
    from scripts.portal_setup.page import render_source
    from autograde.pilot_config import load_pilot_config

    root = Path(__file__).resolve().parents[2]
    wizard = tmp_path / "START.html"
    wizard.write_bytes(render_source())
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", offline=True, accept_downloads=True)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
            page.goto(wizard.as_uri())
            selector = page.locator("#" + RUBRIC)
            expect(selector).to_have_value("off")
            for key, value in PROFILE.items():
                page.locator("#" + key).fill(value)
            page.locator("#target").select_option(TARGETS[0])
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 900})
                alignment(page, width)
            next_download = 0
            for target in TARGETS:
                page.locator("#target").select_option(target)
                for edition in EDITION:
                    page.locator("#edition").select_option(edition)
                    for enabled in (True, False):
                        selector.select_option("on" if enabled else "off")
                        assert page.locator("#archive").inner_text().endswith("루브릭 사용" + ("" if enabled else " 안 함"))
                        # Space synthetic clicks so a burst of 12 files does not
                        # trigger the browser's multiple-download throttle.
                        time.sleep(max(0, next_download - time.monotonic()))
                        with page.expect_download(timeout=8000) as pending:
                            page.locator("#save").click()
                        next_download = time.monotonic() + .2
                        download = pending.value
                        assert download.suggested_filename == "classroom.json"
                        folder = tmp_path / f"{target}-{edition}-{enabled}"
                        folder.mkdir()
                        path = folder / "classroom.json"
                        download.save_as(path)
                        raw = json.loads(path.read_bytes())
                        assert (RUBRIC in raw) is enabled and raw.get(RUBRIC, False) is enabled
                        assert raw["google_client_enabled"] is (edition == "google")
                        profile = load_profile(path)
                        files = render_installation(profile, root, Path(profile["install_dir"]))
                        csv = folder / "pilot.csv"
                        csv.write_text(files["pilot.csv"], encoding="utf-8")
                        assert load_pilot_config(csv).values[RUBRIC] is enabled
                        if edition == "standard":
                            plan = json.loads(subprocess.check_output([sys.executable, "-B",
                                root / "scripts/deploy/deploy.py", "plan", "--profile", path], cwd=root))
                            assert plan["ok"] and plan["result"]["will_change"] is False
                            assert plan["result"].get(RUBRIC, False) is enabled
            assert not errors
        finally:
            browser.close()
