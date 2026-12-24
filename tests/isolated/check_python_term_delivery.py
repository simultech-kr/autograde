"""Test the complete pinned trial in offline Chrome using one ephemeral signature."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "scripts")]
import build_python_term_delivery as delivery
from test_delivery_signature_browser import _temporary_signatures, _file


def exercise(root, screens):
    verified = delivery.check(root)
    raw = (root / "verification/delivery.json").read_bytes()
    assert sha256(raw).hexdigest() == verified["manifest_sha256"]
    entries = json.loads(raw)["artifacts"]
    assert len(entries) == 17
    assert [a["name"] for a in entries if a["audience"] == "student"] == list(delivery.semester.STUDENTS)
    fingerprint, signatures = _temporary_signatures(raw)
    errors, remote = [], []
    home = (root / delivery.HOME).as_uri()
    screens.mkdir(mode=0o700)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(locale="ko-KR", offline=True)
        context.on("request", lambda req: remote.append(req.url) if req.url.startswith(("https:", "http:")) else None)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto(home)
        for link in page.locator("a").all():
            uri = urlsplit(link.evaluate("node => node.href"))
            target = Path(unquote(uri.path)).resolve()
            assert uri.scheme == "file" and target.is_relative_to(root) and target.is_file()
            if target.name == delivery.HOME:
                assert page.locator("#" + uri.fragment).count() == 1
        for width, scheme in ((320, "light"), (390, "dark"), (768, "light"), (1366, "light")):
            page.set_viewport_size({"width": width, "height": 880})
            page.emulate_media(color_scheme=scheme)
            for expanded in (True, False):
                page.locator("summary").press("Enter")
                assert page.locator("details").evaluate("node=>node.open") == expanded
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=screens / f"hub-{width}.png", full_page=True)
        with context.expect_page(timeout=6000) as opened:
            page.locator("#practice a.primary").press("Enter")
        demo = opened.value
        expect(demo.locator("#lesson")).to_have_value("02-signal")
        assert demo.evaluate("window.opener === null")
        editor = demo.locator("#code")
        original = editor.input_value()
        assert original.count("    return best") == 1 and "else:" not in original
        corrected = original.replace("    return best", "        else:\n            current = 0\n    return best")
        for score, best in ((60, ""), (100, "60")):
            if best:
                editor.fill(corrected)
            demo.locator("#run").click()
            expect(demo.locator("#score")).to_have_attribute("data-score", str(score), timeout=30000)
            expect(demo.locator("#best")).to_have_attribute("data-best", best)
        page.bring_to_front()
        expect(page).to_have_url(home)
        for link, name in zip(page.locator(".lessons a").all(), delivery.semester.STUDENTS, strict=True):
            with page.expect_download() as download:
                link.press("Enter")
            assert download.value.suggested_filename == name
            assert download.value.path().read_bytes() == (root / "student" / name).read_bytes()
        demo.bring_to_front()
        expect(editor).to_have_value(corrected)
        expect(demo.locator("#score")).to_have_attribute("data-score", "100")
        expect(demo.locator("#best")).to_have_attribute("data-best", "60")
        demo.close()
        page.locator("#class a.primary").press("Enter")
        expect(page.locator("body")).to_contain_text("R10.23")
        page.goto(home)
        page.locator("summary").press("Enter")
        page.locator('a[href$="VERIFY.html"]').press("Enter")
        result = page.locator("#result")

        def check(row, audience, signature, expected):
            page.locator("#audience").select_option(audience)
            page.locator("#fingerprint").fill(fingerprint)
            page.locator("#signature").set_input_files(_file("delivery.json.sig", signatures[signature]))
            page.locator("#artifact").set_input_files(root / row["audience"] / row["name"])
            page.locator("#verify").click()
            expect(result).to_have_attribute("data-state", expected, timeout=30000)

        check(entries[-1], "instructor", "evaluation", "failure")
        check(entries[-1], "student", "practice", "failure")
        for row in entries:
            check(row, row["audience"], "evaluation", "success")
        assert not errors and not remote, (errors, remote)
        print(json.dumps({**verified, "chrome": browser.version, "external_requests": 0, "student_downloads": 10,
                          "demo_scores": [60, 100], "test_key_only": True, "signed_by_publisher": False}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--screens", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    exercise(args.folder.resolve(strict=True), args.screens)
