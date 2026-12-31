"""Verify every institution ZIP independently, including fixed selectors and saved settings."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_compact_guide import hashes
from check_setup_page import PROFILE, TARGETS, EDITION, alignment, host, validate_profile
from check_operator_page import alignment as operator_alignment
from scripts.build_compact_portal import SUPPORTED_RELEASES, select_release


def digest(data):
    return sha256(data).hexdigest()


def inspect(directory, pin, edition, target, number=52):
    menu_release = select_release(number)
    path = directory / f"Autograde-Server-{menu_release.VERSION}-{edition}-{target}.zip"
    inner = f"Autograde-Compact-{edition}-{target}.zip"
    root = HERE.parents[1] / f"docs/testing/assets/compact{number}"
    inner_pins = hashes(root / "SHA256SUMS")
    assert digest((root / "SHA256SUMS").read_bytes()) == menu_release.SUMS_PIN
    assert digest(path.read_bytes()) == pin
    expected = {"README.md", "OPERATE.md", "SHA256SUMS", "START.html", "OPERATE.html", "NOTICES.txt",
                "review.json", "Autograde-Setup.pyz", "Autograde-Operate.pyz", inner}
    with ZipFile(path) as archive:
        assert sorted(archive.namelist()) == sorted(expected)
        with TemporaryDirectory() as tmp:
            for name in expected:
                (Path(tmp) / name).write_bytes(archive.read(name))
            entries = hashes(Path(tmp) / "SHA256SUMS")
            assert entries == {name: digest((Path(tmp) / name).read_bytes()) for name in expected - {"SHA256SUMS"}}
            assert entries["Autograde-Setup.pyz"] == menu_release.SETUP_PIN
            assert entries["Autograde-Operate.pyz"] == menu_release.OPERATIONS_PIN
            assert entries[inner] == inner_pins[inner]
            with ZipFile(Path(tmp) / inner) as kit:
                for name in ("NOTICES.txt", "review.json"):
                    assert digest(kit.read(name)) == entries[name]
            for manual in ("README.md", "OPERATE.md"):
                for link in re.findall(r"\]\(([^)]+)\)", archive.read(manual).decode("utf-8")):
                    assert link in expected, (manual, link)
            return {k: archive.read(k) for k in expected if k in ("START.html", "OPERATE.html")}, inner


def test_form(browser, files, output, edition, target, width):
    errors = []
    with TemporaryDirectory(dir=output) as tmp, browser.new_context(
            offline=True, locale="ko-KR", color_scheme="dark" if width == 320 else "light",
            viewport={"width": width, "height": 960}, accept_downloads=True) as context:
        context.set_default_timeout(4500)
        context.on("request", lambda req: errors.append("unexpected network request")
                   if urlsplit(req.url).scheme != "file" else None)
        context.on("weberror", lambda _: errors.append("script error"))
        pages, inner = files
        for name, data in pages.items():
            (Path(tmp) / name).write_bytes(data)
        view = context.new_page()
        view.goto((Path(tmp) / "START.html").as_uri())
        alignment(view, width)
        for key, value in (("target", target), ("edition", edition)):
            field = view.locator("#" + key)
            expect(field).to_be_disabled()
            expect(field).to_have_value(value)
            expect(field.locator("option")).to_have_count(1)
        expect(view.locator("#archive")).to_have_text(inner)
        controls = view.locator(".workflows")
        assert controls.bounding_box()["x"] == view.locator("main").bounding_box()["x"]
        if target == "ubuntu-amd64" and edition == "standard":
            view.screenshot(path=output / f"setting-{width}.png")
        for key, value in PROFILE.items():
            view.locator("#" + key).fill(value)
        with view.expect_popup() as popup:
            controls.locator("a[href='OPERATE.html']").click()
        op = popup.value
        op.wait_for_load_state()
        operator_alignment(op, width)
        expect(op.locator(".workflows a")).to_have_attribute("href", "START.html")
        expect(op.locator(".manual")).to_have_attribute("href", "OPERATE.md")
        assert op.locator(".workflows").bounding_box()["x"] == controls.bounding_box()["x"]
        op.get_by_role("button", name="문제 예시 보기").click()
        expect(op.locator("#remote")).to_have_text("7 / 8")
        op.close()
        expect(view.locator("#installation_id")).to_have_value(PROFILE["installation_id"])
        with view.expect_download() as transfer:
            view.locator("#save").click()
        download = transfer.value
        assert download.suggested_filename == "classroom.json"
        dest = Path(tmp) / "classroom.json"
        download.save_as(dest)
        settings = json.loads(dest.read_bytes())
        assert settings == dict(PROFILE, schema="autograde.deployment.v1", deployment="institution",
                                platform=target.split("-")[0], google_client_enabled=edition == "google",
                                allowed_cidrs=PROFILE["allowed_cidrs"].splitlines(), worker_count=4,
                                http_server="uvicorn-asgi", instructor_assignment_languages="python", course_keys=[])
        assert host.profile_from(dest, target) == validate_profile(settings)
        download.delete()
        assert not errors, errors[:1]
        return digest(dest.read_bytes())


def main():
    parser = ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=SUPPORTED_RELEASES[1:], default=52)
    o = parser.parse_args()
    menu_release = select_release(o.release)
    os.umask(0o077)
    root, output = o.folder.resolve(strict=True), o.output.absolute()
    if not __debug__ or output.parent.resolve(strict=True) != output.parent or output.is_relative_to(root):
        parser.error("Use assertions and a fresh output folder outside the media.")
    report = json.loads(o.receipt.read_bytes())
    assert report["checked"] and report["release"] == menu_release.VERSION and not report["production_approved"]
    assert digest((root / "SHA256SUMS").read_bytes()) == report["checksums_sha256"]
    pins = hashes(root / "SHA256SUMS")
    assert digest((root / "START.html").read_bytes()) == pins["START.html"] == report["start_sha256"]
    assert {p.name for p in root.iterdir()} == {*pins, "SHA256SUMS"} and len(pins) == 7
    output.mkdir(mode=0o700)
    results = {}
    with sync_playwright() as p:
        chrome = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        for edition in EDITION:
            for target in TARGETS:
                name = f"Autograde-Server-{menu_release.VERSION}-{edition}-{target}.zip"
                assert report["results"][name]["sha256"] == pins[name]
                files = inspect(root, pins[name], edition, target, o.release)
                samples = {test_form(chrome, files, output, edition, target, w) for w in (320, 1280)}
                assert len(samples) == 1
                results[name] = dict(sha256=pins[name], settings_sha256=samples.pop())
        version = chrome.version
        chrome.close()
    summary = dict(chrome=version, release=menu_release.VERSION, verified=results, widths=[320, 1280],
                   fixed_profiles=True, input_preserved=True, viewer_demo=True, external_requests=0,
                   synthetic=True, production_approved=False)
    with (output / "report.json").open("x") as f:
        f.write(json.dumps(summary, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
