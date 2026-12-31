"""Test the offline operator page and two explicitly pinned trial ZIPs in a disposable folder."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright


def check(folder, pins):
    viewport_widths = (1366, 768, 375, 320)
    output = {"widths": viewport_widths, "synthetic": True, "production_approved": False}
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        root = Path(work).resolve()
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(offline=True, service_workers="block")
        page.goto((folder / "START.html").as_uri())
        for width in viewport_widths:
            page.set_viewport_size({"width": width, "height": 920})
            for edition in ("standard", "google"):
                page.check("#" + edition)
                name = f"Autograde-Portal-{edition}.zip"
                link = page.locator("a:visible")
                assert link.count() == 1 and link.get_attribute("href") == name
                assert page.locator("code.hash:visible").first.inner_text() == pins[edition]
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width != 375:
                    continue
                with page.expect_download(timeout=8000) as saved:
                    link.click()
                assert saved.value.suggested_filename == name
                bundle = root / name
                saved.value.save_as(bundle)
                assert sha256(bundle.read_bytes()).hexdigest() == pins[edition]
                base = [sys.executable, "-ISB", name]
                assert page.locator("section").nth(1).locator("code:visible").first.inner_text() == (
                    f"python3.12 -ISB {name} --prepare portal-{edition}")
                dest = root / ("portal-" + edition)
                subprocess.run(base, cwd=root, check=True, capture_output=True, timeout=15)
                assert not dest.exists()
                prepare = [*base, "--prepare", dest.name]
                subprocess.run(prepare, cwd=root, check=True, capture_output=True, timeout=15)
                kit = dest / "Autograde-Institution-Python"
                before = (kit / "START-HERE.md").read_bytes()
                assert subprocess.run(prepare, cwd=root, capture_output=True, timeout=15).returncode == 2
                assert before == (kit / "START-HERE.md").read_bytes()
                plans = []
                for system in ("ubuntu", "macos", "windows-wsl2"):
                    src = kit / "source"
                    profile = json.loads((src / f"config/deployment/institution-{system}.example.json").read_bytes())
                    profile["runner_image"] = "registry.example.edu/runner@sha256:" + "1" * 64
                    if edition == "google":
                        profile["google_client_enabled"] = True
                    settings = root / "example.json"
                    settings.write_text(json.dumps(profile))
                    data = subprocess.check_output([sys.executable, "-B", src / "scripts/deploy/deploy.py",
                                                    "plan", "--profile", settings], cwd=root, timeout=15)
                    result = json.loads(data)["result"]
                    assert result["will_change"] is False and result["target_platform"] == system
                    if edition == "google":
                        assert result["google_setup"]["plugins_enabled"] == []
                    plans.append(system)
                output[edition] = dict(sha256=pins[edition], download_verified=True, existing_folder_preserved=True,
                                       plans_only=plans, server_started=False)
        browser.close()
    return output


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 -IB")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--standard-sha256", required=True)
    parser.add_argument("--google-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.folder.resolve(strict=True), {
        "standard": args.standard_sha256, "google": args.google_sha256}), indent=2))
