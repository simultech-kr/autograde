"""Exercise the actual instructor HTTP route and an extracted offline lesson in Chrome."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/integration")]
from autograde import instructor_trial_pack as bundle
from autograde.student_materials import StudentMaterialService
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import setup


WIDTHS = (320, 375, 768, 1024, 1366)
THEMES = ("light", "dark")


def inspect(page, destination, name):
    box = page.locator(".trial-kit")
    expect(box).to_be_visible()
    for theme in THEMES:
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 920})
            assert page.evaluate("""() => {
                const links = [...document.querySelectorAll('.trial-kit a')];
                const boxes = links.map(a => a.getBoundingClientRect());
                return document.documentElement.scrollWidth <= innerWidth + 1
                    && boxes.every(b => b.left >= -1 && b.right <= innerWidth + 1 && b.height >= 44)
                    && boxes.every((a,i) => boxes.slice(i+1).every(b =>
                        a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top));
            }"""), (name, theme, width)
            if (theme, width) in (("dark", 375), ("light", 1366)):
                if name == "portal":
                    box.locator("xpath=..").screenshot(path=destination / f"{name}-{width}.png")
                else:
                    # Capture the extracted guide in a single viewport; avoid repeated tiles.
                    height = page.evaluate("document.documentElement.scrollHeight")
                    page.set_viewport_size({"width": width, "height": height})
                    page.screenshot(path=destination / f"{name}-{width}.png")


def downloads(page, expected):
    controls = page.locator(".trial-kit a")
    expect(controls).to_have_count(len(expected))
    received = {}
    for index in range(len(expected)):
        with page.expect_download() as event:
            controls.nth(index).click()
        download = event.value
        name = download.suggested_filename
        assert name in expected and name not in received and not download.failure()
        received[name] = download.path().read_bytes()
        assert received[name] == expected[name]
        download.delete()
    assert expected == received
    return received


def exercise(browser, base, temporary, destination):
    collection = bundle.build_files()
    errors = []

    def restrict(route):
        if route.request.url.startswith(base + "/"):
            route.continue_()
        else:
            errors.append("off-host")
            route.abort()

    with browser.new_context(locale="ko-KR", service_workers="block") as ctx:
        ctx.route("**/*", restrict)
        page = ctx.new_page()
        page.on("pageerror", lambda _: errors.append("portal"))
        page.set_default_timeout(6000)
        page.goto(base + "/instructor/login")
        page.locator("[name=username]").fill("teacher")
        page.locator("[name=password]").fill(PASSWORD)
        page.get_by_role("button", name="로그인", exact=True).click()
        expect(page).to_have_url(base + "/instructor")
        panel = page.get_by_test_id("instructor-trial-kit")
        assert panel.get_attribute("open") is None
        panel.locator("summary").press("Enter")
        inspect(page, destination, "portal")
        online = downloads(page, {bundle.KIT: bundle.build_bundle(), **collection})
        # Chrome does not surface the headers of all attachments via page.on("response").
        for name, data in online.items():
            query = "" if name == bundle.KIT else "?file=" + name
            response = ctx.request.get(base + "/instructor/trial-kit" + query, max_redirects=0)
            assert response.status == 200 and response.body() == data
            headers = response.headers
            assert "no-store" in headers["cache-control"] and headers["x-content-type-options"] == "nosniff"
            assert headers["x-autograde-sha256"] == sha256(data).hexdigest()
            response.dispose()
        expect(page).to_have_url(base + "/instructor")

    offline = temporary / "모의 수업"
    offline.mkdir()
    with ZipFile(BytesIO(online[bundle.KIT])) as archive:
        names = {"START.html", *collection}
        assert len(archive.infolist()) == len(names) and set(archive.namelist()) == names
        for name in names:
            (offline / name).write_bytes(archive.read(name))

    with browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        page = ctx.new_page()
        page.set_default_timeout(6000)
        page.on("request", lambda request: None if request.url.startswith(offline.as_uri() + "/")
                else errors.append("external"))
        page.on("pageerror", lambda _: errors.append("offline"))
        page.goto((offline / "START.html").as_uri())
        inspect(page, destination, "offline")
        downloads(page, collection)
        expect(page).to_have_url((offline / "START.html").as_uri())
    assert not errors, errors
    return dict(chrome=browser.version, widths=WIDTHS, themes=THEMES, views=len(WIDTHS)*len(THEMES)*2,
                portal_downloads=len(online), offline_downloads=len(collection), headers_verified=True,
                sha256={name: sha256(raw).hexdigest() for name, raw in online.items()},
                external_requests=0, synthetic=True, production_approved=False, grader_executed=False)


def main():
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    destination = cli.parse_args().output.absolute()
    if not __debug__ or destination.resolve() != destination:
        cli.error("Use assertions and a fresh output directory without links")
    os.umask(0o077)
    destination.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-first-class-") as tmp:
        temporary = Path(tmp).resolve()
        fixture = setup.__wrapped__(temporary)
        with closing(browser_http.__wrapped__(fixture, temporary)) as running:
            server, web, _ = next(running)
            base = f"http://127.0.0.1:{server.server_port}"
            server.public_base_url = server.facade.web_url = web.web_url = base
            # Trigger the existing Python authoring capability in this display fixture only.
            # Never initialize a grading backend or process submissions during the trial.
            web.assignments.languages = ("python",)
            web.assignments.grading_runtime = "docker"
            web.assignments.runner_image = "synthetic"
            web.student_materials = StudentMaterialService(fixture[1], temporary / "materials")
            with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
                result = exercise(browser, base, temporary, destination)
    assert not temporary.exists()
    result.update(passed=True, scratch_removed=True)
    with (destination / "summary.json").open("x", encoding="utf-8") as report:
        print(json.dumps(result, indent=2, sort_keys=True), file=report)
    print(result)


if __name__ == "__main__":
    main()
