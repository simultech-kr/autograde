"""Select local files through the offline .54 guide; never send QA files or invoke installers."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import check_portal_classroom as station

ASSETS = ROOT / "docs/testing/assets/x86-room54"


def choose(page, key, file, passes):
    with page.expect_file_chooser() as pending:
        page.click(f"#{key}-open")
    pending.value.set_files(file)
    block = page.locator(f"#{key}-status")
    page.wait_for_function("id=>['pass','fail'].includes(document.getElementById(id).dataset.state)",
                           arg=f"{key}-status")
    assert block.get_attribute("data-state") == ("pass" if passes else "fail"), block.inner_text()
    assert not page.input_value(f"#{key}-file")
    assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
    if passes:
        assert ("SHA-256" if key == "kit" else "최신 60점") in block.inner_text()
    else:
        assert "SYNTHETIC-ACTIVITY" not in page.inner_text("body")


def check(guide, out, vm):
    profiles = json.loads((guide.parent / "manifest.json").read_bytes())["files"]
    assert len(profiles) == 4 and len({r["file"] for r in profiles}) == 4
    example = ASSETS / "ubuntu-arm64-field.json"
    if vm:
        example = vm
        vetted = json.loads(example.read_bytes())
        assert vetted["rehearsal_passed"] is True and vetted["target"] == "ubuntu-arm64"
        for row in profiles:
            if row["cpu"] == "arm64":
                assert vetted["media_sha256"]["media54/" + row["file"]] == row["sha256"]
    reports = json.loads(example.read_bytes())["trials"]
    out.mkdir(mode=0o700)
    failures, remote = [], []
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        page = browser.new_page(offline=True, locale="ko-KR", viewport={"width": 1100, "height": 940})
        page.on("pageerror", lambda e: failures.append("page"))
        page.on("console", lambda msg: failures.append("console") if msg.type == "error" else None)
        page.on("request", lambda req: remote.append(1) if urlsplit(req.url).scheme != "file" else None)
        page.goto(guide.as_uri())
        for item in profiles:
            page.select_option("#cpu", item["cpu"])
            page.select_option("#edition", item["edition"])
            assert not page.inner_text("#kit-status")
            choose(page, "kit", guide.parent/item["file"], True)
            if item == profiles[0]:
                page.screenshot(path=out / "verified-file.png", full_page=True)
        sample = profiles[-1]
        copy = Path(tmp) / sample["file"]
        copy.write_bytes(b"short")
        choose(page, "kit", copy, False)
        with copy.open("wb") as f:
            f.truncate(sample["size"])
        choose(page, "kit", copy, False)
        choose(page, "kit", guide.parent/profiles[0]["file"], False)
        page.click('nav a[href="#result"]')
        file = Path(tmp) / "rehearsal.json"
        tests = 0
        for edition in ("standard", "google"):
            page.select_option("#edition", edition)
            page.select_option("#cpu", "arm64")
            row = reports[edition]["trial"]
            station.fit.linux_install(row, edition, "ubuntu-arm64")
            raw = (json.dumps(row, indent=2, sort_keys=True) + "\n").encode()
            if vm:
                assert sha256(raw).hexdigest() == reports[edition]["rehearsal_sha256"]
            file.write_bytes(raw)
            choose(page, "report", file, True)
            if edition == "standard":
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=out / "verified-report.png", full_page=True)
            page.select_option("#cpu", "amd64")
            assert not page.inner_text("#report-status")
            choose(page, "report", file, False)
            tests += 1
            page.select_option("#cpu", "arm64")
            page.set_viewport_size({"width": 320, "height": 750})
            for faulty in (
                raw.replace(b'"previous_best": 100', b'"previous_best": 60'),
                raw.replace(b'"restored": true', b'"restored": false'),
                raw.replace(b'"ok": true', b'"ok": false,\n  "ok": true'),
                raw.replace(b'"elapsed_seconds": ', b'"elapsed_seconds": -'),
                raw.replace(b'"installed": true', b'"installed": 1'),
                b'{"leak":"SYNTHETIC-ACTIVITY",'+raw[1:], raw+b" ", b"x"*65537, b"\xff",
            ):
                assert raw != faulty
                file.write_bytes(faulty)
                choose(page, "report", file, False)
                tests += 1
        # Positive UI contract fixtures only. The emulator marker is not in the native
        # station schema. These two comparisons do not represent native site visits.
        x86 = json.loads((ASSETS / "ubuntu-amd64-emulated.json").read_bytes())["trials"]
        page.select_option("#cpu", "amd64")
        for edition in ("standard", "google"):
            page.select_option("#edition", edition)
            fixture = x86[edition]["trial"]
            station.fit.linux_install(fixture, edition, "ubuntu-amd64", tcg=True)
            del fixture["tcg"]
            station.fit.linux_install(fixture, edition, "ubuntu-amd64")
            file.write_text(json.dumps(fixture, indent=2, sort_keys=True) + "\n")
            choose(page, "report", file, True)
            page.select_option("#run", "03" if edition == "standard" else "02")
            assert not page.inner_text("#report-status")
        page.reload()
        page.wait_for_selector("#report-open")
        assert not page.inner_text("#report-status")
        assert not page.evaluate("localStorage.length||sessionStorage.length")
        version = browser.version
        browser.close()
    assert not failures and not remote
    return dict(chrome=version, guide_sha256=sha256(guide.read_bytes()).hexdigest(), external_requests=0,
                errors=0, local_kits_matched=4, wrong_kit_inputs_rejected=3, arm64_reports_matched=2,
                current_arm64_trial=bool(vm), amd64_contract_examples=2,
                result_inputs_rejected=tests, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--arm-verified", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = check(args.guide.resolve(strict=True), args.output, args.arm_verified)
    text = json.dumps(summary, indent=2, sort_keys=True)
    (args.output / "file-checks.json").write_text(text + "\n", encoding="utf-8")
    print(text)
