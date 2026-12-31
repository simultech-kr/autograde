"""Exercise real single and bulk review forms offline, including a stale review."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / d) for d in ("tests/integration", "tests/unit", "src", ".")]
from test_archive_extensions import (AID, APPLY, ARCHIVE, BASE, DETAIL, PATH, PREVIEW,
                                     extend, prepare, release, selections, setup)

WIDTHS = (1366, 1101, 1100, 901, 900, 768, 375, 320)
THEMES = ("light", "dark")
IDS = (AID, "unaffected")
LABEL = "개인 마감 남음 · 2명"


def examine(chrome, samples, shots, width, theme):
    errors = []
    context = chrome.new_context(offline=True, locale="ko-KR", service_workers="block",
                                 color_scheme=theme, viewport={"width": width, "height": 980})
    try:
        page = context.new_page()
        page.set_default_timeout(3000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        fields = {}
        for action, html in samples.items():
            page.set_content(html)
            body = page.locator("body").inner_text()
            assert all(key not in body for key in ("00123", "00456", "장비 <점검>"))
            expect(page.get_by_text(LABEL, exact=True).first).to_be_visible()
            if action:
                selector = f'form[action="{action}"]'
                for detail in page.locator(f"details:not([open]):has({selector})").all():
                    detail.locator(":scope > summary").click()
                form = page.locator(selector)
                extra = form.locator('[name="confirm_extensions"]')
                expect(extra).to_be_visible()
                expect(extra).not_to_be_checked()
                expect(form).to_contain_text("개인 마감이 남은 학생의 제출도 지금 중단합니다.")
                form.locator('[name="confirm"]').check()
                assert not form.evaluate("el => el.checkValidity()")
                extra.check()
                assert form.evaluate("el => el.checkValidity()")
                fields[action] = form.evaluate("el => Object.fromEntries(new FormData(el))")
                if shots and (action, width, theme) in ((ARCHIVE, 375, "dark"), (APPLY, 1366, "light")):
                    form.screenshot(path=shots / f"confirm-{width}.png", animations="disabled")
            else:
                expect(page.locator(f'a[href^="{PATH}"]').first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, action)
        assert not errors, errors
        return fields
    finally:
        context.close()


def run(site, chrome, shots):
    client, state, *_ = site
    prepare(site)
    release(state, assignment_id=IDS[1])
    extend(client, 9)
    extend(client, 4, "00456")

    def preview():
        return client.post(PREVIEW, action="archive", **selections(*IDS)).body

    def submit(action, data):
        assert data.pop("csrf") == client.csrf
        return client.post(action, **data).status

    samples = {"": client.get(BASE + "/assignments").body, ARCHIVE: client.get(DETAIL).body, APPLY: preview()}
    for theme in THEMES:
        for width in WIDTHS:
            fields = examine(chrome, samples, shots, width, theme)
    extend(client, 6, "00456")  # same count and latest deadline
    for action, data in fields.items():
        assert submit(action, data) == 409
        assert all(state.get_bundle_assignment(key).active for key in IDS)
    fresh = examine(chrome, {APPLY: preview()}, None, 375, "light")
    assert submit(APPLY, fresh[APPLY]) == 200
    assert all(not state.get_bundle_assignment(key).active for key in IDS)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    if args.screens:
        args.screens.mkdir(mode=0o700)
    with TemporaryDirectory() as work, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            run(setup.__wrapped__(Path(work).resolve()), browser, args.screens)
        finally:
            browser.close()
    print(json.dumps(dict(widths=WIDTHS, themes=THEMES, pages=["catalog", "archive", "bulk"],
                          stale_single=409, stale_bulk=409, unchanged=2, fresh_bulk=200,
                          checked_browser_fields=True, synthetic=True, offline=True,
                          private_folder_removed=True, production_approved=False), indent=2))
