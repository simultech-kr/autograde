"""Check the local trial setup interface in offline Chrome. Never execute the installer."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.deploy.deployment_config import validate_profile
from scripts.portal_setup import host

WIDTHS = (320, 375, 670, 671, 780, 781, 940, 941, 1280)
TOP = ("machine", "network", "grading", "export")
SIDE = ("settings", "service", "runner", "download")
TARGETS = ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
EDITION = ("standard", "google")
PROFILE = {
    "installation_id": "python-lab", "install_dir": "/srv/autograde/python-lab",
    "web_url": "https://classroom.test", "api_url": "https://api.classroom.test:20000",
    "allowed_cidrs": "192.168.30.0/24\n192.168.31.7/32",
    "tls_certificate": "/private/tls/classroom.pem", "tls_key": "/private/tls/classroom.key",
    "runner_image": "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
                    "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
    "worker_count": "4",
}
BAD = {
    "installation_id": ["INVALID", "-trial", "a" * 49],
    "install_dir": ["relative/path", "/tmp/../other", "/srv/" + "한" * 31],
    "web_url": ["http://classroom.test", "https://portal.example.edu", "https://classroom.test:443",
                "https://classroom.test/", "https://192.168.1.256"],
    "api_url": [PROFILE["web_url"], "https://api.test:18082", "https://api.test:70000"],
    "allowed_cidrs": ["0.0.0.0/0", "192.168.3.7/24", "127.0.0.1/32\n127.0.0.1/32",
                      "239.1.1.0/24", "10.0.0.1/33", "\n".join(f"10.0.0.{i}/32" for i in range(65))],
    "tls_key": [PROFILE["tls_certificate"], "private.pem"],
    "runner_image": ["docker.io/library/python:latest", PROFILE["runner_image"][:-1],
                     PROFILE["runner_image"].replace("docker.io", "registry.example.edu")],
    "worker_count": ["0", "2.5", "17"],
}


def alignment(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.locator("aside").is_visible() == (width > 940)
    for menu, anchors in (("header", TOP), ("aside", SIDE)):
        links = page.locator(menu + " nav a")
        assert links.evaluate_all("list=>list.map(a=>a.hash.slice(1))") == list(anchors)
        if menu == "aside" and width <= 940:
            continue
        boxes = links.evaluate_all("""list=>list.map(a=>{
            const {x,y,width,height}=a.getBoundingClientRect();
            return {x,y,width,height};
        })""")
        axis, advance, size = ("y", "x", "width") if menu == "header" else ("x", "y", "height")
        assert len({row[axis] for row in boxes}) == 1
        assert all(row["width"] >= 44 and row["height"] >= 44 for row in boxes)
        assert all(a[advance]+a[size] <= b[advance]+.5 for a,b in zip(boxes, boxes[1:]))
        if menu == "header" and width > 940:
            assert boxes[0]["x"] == page.locator("main").bounding_box()["x"]


def navigate(page, url, width, js):
    alignment(page, width)
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("main")).to_be_focused()
    for menu in (["header", "aside"] if width > 940 else ["header"]):
        for i in (1, 2, 3, 0):
            link = page.locator(f"{menu} nav a").nth(i)
            link.focus()
            page.keyboard.press("Enter")
            anchor = link.get_attribute("href")
            expect(page).to_have_url(url + anchor)
            expect(page.locator(anchor)).to_be_in_viewport()
            if js:
                for panel, names in (("header", TOP), ("aside", SIDE)):
                    expect(page.locator(f'{panel} nav a[aria-current="location"]')).to_have_attribute(
                        "href", "#" + names[i])


def invalid(page, width, output):
    page.locator("#save").click()
    expect(page.locator("#target")).to_be_focused()
    expect(page.locator("#target_error")).to_be_visible()
    page.locator("#target").select_option("ubuntu-amd64")
    for key, value in PROFILE.items():
        page.locator("#" + key).fill(value)
    expect(page.locator('[aria-invalid="true"]')).to_have_count(0)
    for key, samples in BAD.items():
        control = page.locator("#" + key)
        for value in samples if width == 1280 else samples[:1]:
            control.fill(value)
            page.locator("#save").click()
            expect(control).to_be_focused()
            expect(control).to_have_attribute("aria-invalid", "true")
            expect(page.locator("#" + key + "_error")).to_be_visible()
            expect(page.locator("#status")).not_to_be_empty()
            assert page.evaluate("""()=>Object.fromEntries([...document.querySelectorAll('input,textarea')]
                .map(c=>[c.id,c.value]))""") == {**PROFILE, key: value}
            if width == 320 and key == "api_url":
                page.screenshot(path=output / "error-320.png")
            control.fill(PROFILE[key])
            expect(page.locator("#" + key + "_error")).to_be_hidden()
    alignment(page, width)


def downloads(page, output):
    profiles = []
    for target in TARGETS:
        page.locator("#target").select_option(target)
        for edition in EDITION:
            page.locator("#edition").select_option(edition)
            name = f"Autograde-Compact-{edition}-{target}.zip"
            expect(page.locator("#archive")).to_have_text(name)
            alignment(page, 1280)
            if target == TARGETS[0] and edition == EDITION[0]:
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=output / "setup-1280.png")
            workers = 1 if edition == "standard" else 16
            page.locator("#worker_count").fill(str(workers))
            with page.expect_download() as transfer:
                page.locator("#save").click()
            download = transfer.value
            assert download.suggested_filename == "classroom.json"
            with TemporaryDirectory(dir=output) as folder:
                path = Path(folder) / "classroom.json"
                download.save_as(path)
                raw = path.read_bytes()
                settings = json.loads(raw)
                assert settings == dict(PROFILE, schema="autograde.deployment.v1", deployment="institution",
                                        platform=target.split("-")[0], google_client_enabled=edition=="google",
                                        allowed_cidrs=PROFILE["allowed_cidrs"].splitlines(), worker_count=workers,
                                        http_server="uvicorn-asgi", instructor_assignment_languages="python",
                                        course_keys=[])
                assert host.profile_from(path, target) == validate_profile(settings)
                profiles.append(dict(kit=name, sha256=sha256(raw).hexdigest()))
            download.delete()
    return profiles


def check(browser, folder, width, theme, js, output):
    errors, transfers = [], []
    url = (folder / "START.html").as_uri()
    with browser.new_context(locale="ko-KR", offline=True, java_script_enabled=js, color_scheme=theme,
                             viewport={"width": width, "height": 880}, accept_downloads=True) as ctx:
        page = ctx.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda event: errors.append(event.text) if event.type == "error" else None)
        page.on("request", lambda req: errors.append("unexpected request") if req.url.split("#")[0] != url else None)
        page.on("download", lambda obj: transfers.append(obj.suggested_filename))
        page.goto(url)
        for link in page.locator("a").evaluate_all("links=>links.map(a=>a.getAttribute('href'))"):
            if link.startswith("#"):
                assert page.locator(link).count() == 1
            else:
                assert link in ("README.md", "SHA256SUMS") and (folder / link).is_file()
        navigate(page, url, width, js)
        profiles = []
        if not js:
            expect(page.locator("#save")).to_be_disabled()
            expect(page.locator("noscript p")).to_be_visible()
        elif (width, theme) in ((1280,"light"), (320,"dark")):
            invalid(page, width, output)
            assert not transfers
            if width == 1280:
                profiles = downloads(page, output)
                assert len(transfers) == 6
        elif js:
            page.locator("#target").select_option("macos-arm64")
            page.locator("#edition").select_option("google")
            expect(page.locator("#archive")).to_have_text("Autograde-Compact-google-macos-arm64.zip")
            alignment(page, width)
        assert not errors, errors[:2]
        return profiles


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    folder, output = args.folder.resolve(strict=True), args.output.absolute()
    if not __debug__ or output.parent.resolve(strict=True) != output.parent or output.is_relative_to(folder):
        p.error("Enable assertions and use a new output folder outside the kit.")
    os.umask(0o077)
    start = (folder / "START.html").read_bytes()
    pin = sha256(start).hexdigest()
    assert [s for s in (folder / "SHA256SUMS").read_text().splitlines()
            if s.endswith("  START.html")] == [pin + "  START.html"]
    output.mkdir(mode=0o700)
    profiles = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        version = browser.version
        for width in WIDTHS:
            for theme in ["light", "dark"]:
                for js in (True, False):
                    profiles.extend(check(browser, folder, width, theme, js, output))
        browser.close()
    assert len(profiles) == 6
    result = dict(chrome=version, start_sha256=pin, widths=WIDTHS, themes=["light","dark"], javascript=[True,False],
                  checks=len(WIDTHS)*4, downloads=profiles, profile_validators=["validate_profile","profile_from"],
                  invalid_cases=sum(map(len, BAD.values())), retained_input=True, first_error_focus=True,
                  keyboard=True, synchronized_navigation=True, external_requests=0, synthetic=True,
                  installed=False, production_approved=False)
    (output / "report.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
