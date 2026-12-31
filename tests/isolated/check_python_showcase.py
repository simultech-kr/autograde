"""Check the standalone Python presentation with real, offline Chrome WebAssembly."""
from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts.score_workshop.build import _row


STUDENT = "cd65dd721b422df8d01ba26d7867876a28983cd620bd304327e3be18e2a6418d"
RECORDS = {
    "first": "8c493ab62e8f1c9ea31a4ec24819fcf857f5859c9a3f89b8f2d2bc9e610282fd",
    "second": "96b31f0b7d228e5b5ab39a91a0fe3772d0d7f0ed9a19dec853f5238a00e4951b",
    "faculty": "eb80d9d02bc457d23a0b3e7f4cb161f4b39f63bd0c75211013979d9c36b2d6cf",
}
SIZES = [(1366, 850, "light"), (375, 812, "dark"), (320, 720, "light")]


def storage_empty(scope):
    # A sandbox without a storage origin raises SecurityError even on a read.
    return scope.evaluate("""async () => {
      // Asking for IndexedDB databases from a sandboxed opaque origin itself
      // emits an unhandled rejection in Chrome. The iframe has no same-origin
      // grant. Verify Web Storage access is denied instead of opening any DB.
      const opaque = location.href === 'about:srcdoc';
      const keys = ['localStorage', 'sessionStorage'];
      if (!opaque) keys.push('indexedDB', 'caches');
      for (const key of keys) {
        try {
          if (key === 'indexedDB' && window[key] && window[key].databases) {
            if ((await indexedDB.databases()).length) return false;
          } else if (key === 'caches' && window[key]) {
            if ((await caches.keys()).length) return false;
          } else if (window[key] && (opaque || window[key].length)) return false;
        } catch (e) {
          if (e.name !== 'SecurityError') throw e;
        }
      }
      return true;
    }""")


def expect_artifact(download, expected, name=None):
    try:
        assert download.failure() is None, download.failure()
        if name:
            assert download.suggested_filename == name
        assert sha256(download.path().read_bytes()).hexdigest() == expected
    finally:
        download.delete()


def no_overflow(scope):
    assert scope.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"


def exercise(browser, path, output, size, row):
    width, height, theme = size
    faults = []
    with browser.new_context(viewport=dict(width=width, height=height), color_scheme=theme,
                             locale="ko-KR", offline=True, service_workers="block", accept_downloads=True) as ctx:
        url = path.as_uri()

        def monitor(request):
            if request.url.split("#")[0] != url and not request.url.startswith(("blob:", "data:", "about:")):
                faults.append("unexpected " + request.url.split(":")[0] + " request")

        ctx.on("request", monitor)
        page = ctx.new_page()
        page.set_default_timeout(9000)
        page.on("pageerror", lambda exc: faults.append("page: " + str(exc)[:240] + " " + str(exc.stack)[:240]))
        page.on("console", lambda msg: faults.append("console: " + msg.text[:180] + " " + str(msg.location)[:260]) if msg.type == "error" else None)
        page.goto(url)
        at = page.locator

        def shot(label, *, practice=False):
            no_overflow(page)
            masks = []
            if practice:
                child = page.frames[1]
                assert child and child.url == "about:srcdoc" and child.evaluate("self.origin === 'null'")
                assert storage_empty(child)
                no_overflow(child)
                # Never distribute test answers, even as a screenshot.
                masks = [page.frames[1].locator("#source:visible")]
            page.mouse.move(0, 0)
            if width != 320 or label in ("intro", "hint", "faculty"):
                page.screenshot(path=output / f"{label}-{width}.png", mask=masks,
                                mask_color="#64748b", animations="disabled")
            assert not faults, faults

        def launch():
            at("#launch").click()
            expect(at("#sandbox")).to_be_visible()
            frame = page.frames[1]
            expect(frame.locator("#journey")).to_be_visible()
            assert frame.evaluate("self.origin === 'null'")
            return frame

        def click(frame, key):
            frame.locator("#" + key).click()

        def lesson(frame):
            if not frame.locator("#source").is_visible():
                click(frame, "practice")
            expect(frame.locator("#source")).to_be_visible()
            return frame.locator("#source")

        try:
            expect(at("#launch")).to_be_visible()
            shot("intro")
            assert set(at("#sandbox").get_attribute("sandbox").split()) == {"allow-scripts", "allow-downloads"}
            expect(at("#boundary")).to_have_text("69")
            at("#flip").click()
            expect(at("#boundary")).to_have_text("70")
            at("#flip").click()
            expect(at("#boundary")).to_have_text("69")
            with page.expect_download(timeout=18000) as event:
                at("#download").click()
            expect_artifact(event.value, STUDENT, "Autograde-Python-Streak.html")
            pages = None
            if width == 1366:
                data = page.pdf(prefer_css_page_size=True, format="A4")
                pages = len(re.findall(rb"/Type */Page\b", data))
                assert pages == 1, ("intro PDF pages", pages)
                (output / "intro.pdf").write_bytes(data)
            frame = launch()
            expect(frame.locator("#progress")).to_have_text("0 / 6")
            click(frame, "skip")
            click(frame, "forward")
            click(frame, "forward")
            expect(frame.locator("#now")).to_have_text("0")
            expect(frame.locator("#best")).to_have_text("2")
            shot("trace", practice=True)
            starter = json.loads(row["studentJson"])[0]["starter"]
            code = lesson(frame)
            expect(code).to_have_value(starter)
            code.fill(row["negative"])
            click(frame, "run")
            expect(frame.locator("#count")).to_have_text("2 / 3 통과", timeout=45000)
            expect(frame.locator("#feedback")).to_contain_text("69점 앞의 2회와 뒤의 3회")
            frame.locator("#feedback").scroll_into_view_if_needed()
            shot("hint", practice=True)
            at("#leave").click()
            expect(at("#launch")).to_be_visible()
            frame = launch()
            code = lesson(frame)
            expect(code).to_have_value(row["negative"])
            expect(frame.locator("#count")).to_have_text("2 / 3 통과")
            code.fill(row["solution"])
            expect(frame.locator("#count")).to_be_empty()
            click(frame, "run")
            expect(frame.locator("#count")).to_have_text("3 / 3 통과", timeout=45000)
            expect(frame.locator("#status")).to_contain_text("이전 최고 2 / 3")
            expect(frame.locator("#feedback")).to_contain_text("아직 제출되지 않았습니다")
            frame.locator("#feedback").scroll_into_view_if_needed()
            shot("passed", practice=True)
            click(frame, "export")
            expect(frame.locator("#body")).to_contain_text("공용 PC")
            with page.expect_download(timeout=18000) as event:
                frame.get_by_role("button", name="파일 저장", exact=True).click()
            expect_artifact(event.value, sha256(row["solution"].encode()).hexdigest(), "main.py")
            if not at("#reset").is_visible():
                at("#leave").click()
            at("#reset").click()
            expect(at("#confirm-reset")).to_be_visible()
            at("#cancel").click()
            expect(code).to_have_value(row["solution"])
            at("#reset").click()
            at("#confirm-reset").click()
            expect(at("#confirm-reset")).to_be_hidden()
            if at("#launch").is_visible():
                frame = launch()
            else:
                frame = page.frames[1]
            expect(lesson(frame)).to_have_value(starter)
            expect(frame.locator("#history")).to_be_disabled()
            expect(frame.locator("#count")).to_be_empty()
            at("#leave").click()
            at("#story").click()
            expect(at("#records")).to_be_in_viewport()
            for i, (key, pin) in enumerate(RECORDS.items()):
                at("#" + key).click()
                expect(at("#" + key)).to_have_attribute("aria-pressed", "true")
                expect(at(".choices [aria-pressed=true]")).to_have_count(1)
                expect(at("#caption div").nth(i)).to_be_visible()
                expect(at("#zoom img:visible")).to_have_count(1)
                src = at("#zoom img:visible").get_attribute("src")
                assert src.startswith("data:image/png;base64,")
                assert sha256(b64decode(src.split(",", 1)[1], validate=True)).hexdigest() == pin
                page.wait_for_function("""() => [...document.images].filter(img => img.offsetWidth)
                                           .every(img => img.complete && img.naturalWidth > 0)""")
                shot(key)
                at("#zoom").click()
                expect(at("#full")).to_be_visible()
                assert at("#full img").get_attribute("src") == src
                at("#close").click()
                expect(at("#full")).to_be_hidden()
            assert storage_empty(page) and not ctx.cookies() and not faults, faults
            return dict(viewport=size, real_python_hits=[2, 3], total_examples=3, previous_best=2,
                        resume_preserved=True, cancelled_reset_preserved=True, reset_cleared=True,
                        exported_main_py=True, sandbox_opaque=True, grade_images_matched=True,
                        score_boundary_changed=True, enlarged_all_charts=True,
                        download_sha256=STUDENT, record_views=["first", "second", "faculty"],
                        print_pages=pages, external_requests=0, persistent_storage=False)
        except Exception:
            if faults:
                print("Browser errors", faults[:4], file=sys.stderr)
            raise


def check(html, output, pin):
    raw = html.read_bytes()
    digest = sha256(raw).hexdigest()
    if pin and digest != pin:
        raise ValueError("Showcase digest mismatch")
    row = _row("streak", 70)
    assert row["solution"].encode() not in raw
    output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="독립 시연 ") as work:
        # No sibling files, license files, images, local server or package cache.
        source = Path(work).resolve() / "Python 수업 시연.html"
        source.write_bytes(raw)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            checks = [exercise(browser, source, output, size, row) for size in SIZES]
            report = dict(chrome=browser.version, sha256=digest, bytes=len(raw), synthetic=True,
                          server_submission=False, offline=True, test_code_masked=True, checks=checks)
    body = json.dumps(report, ensure_ascii=False, indent=2)
    (output / "showcase.json").write_text(body + "\n", encoding="utf-8")
    print(body)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Use python3.12 -IB")
    os.umask(0o077)
    check(args.html, args.output, args.sha256)
