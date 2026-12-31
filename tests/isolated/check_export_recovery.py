"""Chrome exercise for an unusable synthetic export store, followed by recovery.

PYTHONPATH=src python3.12 -B tests/isolated/check_export_recovery.py NEW_EVIDENCE_DIR
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from check_semester_basis import AUTH, ROOT, download, portal, read_zip, seed


def check(browser, origin, root, output, width, theme):
    cache = root / "admin-data/cache/instructor-submission-downloads"
    outside = root / "outside"
    outside.mkdir()
    cache.symlink_to(outside, target_is_directory=True)
    attempts, errors, saves = [], [], []

    def local_only(route):
        request = route.request
        if request.url.startswith(origin + "/") and request.method == "GET":
            route.continue_(headers={**request.headers, "Authorization": AUTH})
        else:
            attempts.append(request.method)
            route.abort()

    with browser.new_context(viewport=dict(width=width, height=820), color_scheme=theme,
                             locale="ko-KR", service_workers="block", accept_downloads=True) as context:
        context.route("**/*", local_only)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("download", lambda event: saves.append(event.suggested_filename))
        assert page.goto(origin + ROOT + "?policy=best").ok
        selector = 'a[href*="submissions.zip"][href*="scope=all"]'
        with page.expect_response(lambda response: "submissions.zip" in response.url) as failed:
            page.locator(selector).first.click()
        assert failed.value.status == 503 and "content-disposition" not in failed.value.headers
        expect(page.locator("main")).to_contain_text("export_cache_path")
        assert not saves and not list(outside.iterdir()) and str(root) not in page.content()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("main").screenshot(path=output / f"recovery-{width}.png", animations="disabled")
        page.get_by_role("link", name="정산 결과로 돌아가기", exact=True).click()
        expect(page.locator(selector).first).to_be_visible()
        assert parse_qs(urlsplit(page.url).query) == {"policy": ["best"]}
        grades = download(page, '[data-testid="semester-scores"]')
        assert len(saves) == 1 and saves[0].endswith(".csv") and not list(outside.iterdir())
        cache.unlink()
        archive = read_zip(download(page, selector))
        assert len(saves) == 2 and saves[1].endswith(".zip")
        assert archive["grades.csv"] == grades and {b"print(6)", b"print(2)"}.issubset(archive.values())
        assert not errors and not attempts
        return dict(width=width, theme=theme, error_status=503, incorrect_downloads=0,
                    retained_policy="best", csv_during_error=True, zip_after_repair=True,
                    source_verified=True, csv_sha256=sha256(grades).hexdigest())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    output = parser.parse_args().evidence.absolute()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    cases = []
    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome", headless=True) as browser:
        for width, theme in [(1366, "light"), (360, "dark")]:
            with ExitStack() as stack:
                root = Path(stack.enter_context(TemporaryDirectory())).resolve(strict=True)
                room = next(stack.enter_context(closing(portal.__wrapped__(root, None))))
                origin = f"http://127.0.0.1:{room[0].server_address[1]}"
                seed(room, root)
                cases.append(check(browser, origin, root, output, width, theme))
        result = dict(browser=browser.version, synthetic=True, cases=cases)
    (output / "verified.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Verified {len(cases)} recovery paths with CSV access during the incident and ZIP after repair.")


if __name__ == "__main__":
    main()
