"""Exercise the distribution checker in an offline Chrome profile with the actual six ZIPs."""
import argparse
from hashlib import file_digest, sha256
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_feedback_browser as approved
finally:
    sys.path.pop(0)

STUDENT = approved.STUDENT


def originals(root, release):
    manifest = (root / "SHA256SUMS").read_bytes()
    assert sha256(manifest).hexdigest() == approved.manifest_pin(release)
    files = {}
    for line in manifest.decode("ascii").splitlines():
        pin, name = line.split("  ")
        if not name.endswith(".zip"):
            continue
        path = root / name
        assert path.resolve(strict=True) == path
        with path.open("rb") as stream:
            assert file_digest(stream, "sha256").hexdigest() == pin
        files[name] = path
    assert len(files) == 6
    return files


def fits(page):
    width, limit = page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")
    assert width <= limit, f"Horizontal overflow {width} > {limit}"


def status(page, state, save=False):
    expect(page.locator("#verdict")).to_have_attribute("data-state", state, timeout=15000)
    button = page.locator("#save")
    if save:
        expect(button).to_be_visible()
        expect(button).to_be_enabled()
        expect(button).to_contain_text("학생용 ZIP 저장")
    else:
        expect(button).to_be_hidden()
    fits(page)


def download_student(page, student):
    with page.expect_download() as event:
        page.locator("#save").click()
    download = event.value
    assert download.suggested_filename == student.name
    assert download.path().read_bytes() == student.read_bytes()
    download.delete()


def layouts(page, screenshots):
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in (1366, 768, 375, 320):
            page.set_viewport_size({"width": width, "height": 768})
            page.evaluate("window.scrollTo(0, 0)")
            fits(page)
            if (theme, width) in (("light", 1366), ("dark", 375)):
                height = page.evaluate("document.documentElement.scrollHeight")
                page.set_viewport_size({"width": width, "height": height})
                page.screenshot(path=screenshots / f"audience-{width}.png")


def late_result(page, first, second):
    # Use the real digest. Hold its completion until a second user action
    # finishes, so a fast or slow machine exercises the same race.
    page.evaluate("""() => {
      const original = crypto.subtle.digest.bind(crypto.subtle);
      const gate = new Promise(resolve => { window.resumeDigest = resolve; });
      window.waitingForDigest = false;
      crypto.subtle.digest = async (...args) => {
        delete crypto.subtle.digest;
        const hash = await original(...args);
        document.documentElement.dataset.digest = 'paused';
        await gate;
        return hash;
      };
    }""")
    page.locator("#pick").set_input_files(first)
    expect(page.locator("html")).to_have_attribute("data-digest", "paused", timeout=10000)
    status(page, "busy")
    page.locator("#pick").set_input_files(second)
    status(page, "unknown")
    page.evaluate("""async () => {
      window.resumeDigest();
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""")
    status(page, "unknown")


def check(root, handoff, screenshots, release=approved.RELEASE):
    if not __debug__:
        raise ValueError("Run without -O")
    root, handoff = root.resolve(strict=True), handoff.resolve(strict=True)
    screenshots = screenshots.resolve()
    if any(screenshots.is_relative_to(d) for d in (root, handoff)):
        raise ValueError("Use a separate screenshot folder")
    screenshots.mkdir(mode=0o700, exist_ok=True, parents=True)
    files = originals(handoff, release)
    demo_name = approved.DEMO.replace(approved.RELEASE, release)
    student, demo = files[STUDENT], files[demo_name]
    errors = []
    with TemporaryDirectory() as stage, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome") as browser, browser.new_context(
                offline=True, accept_downloads=True, service_workers="block", locale="ko-KR") as ctx:
        ctx.on("request", lambda req: errors.append("external request") if not req.url.startswith(
            (root.as_uri() + "/", "blob:", "data:")) else None)
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
        page = ctx.new_page()
        page.goto((root / "check-files.html").as_uri())
        assert not page.evaluate("navigator.onLine")
        expect(page.locator("body")).to_contain_text(release)
        pick, clear = page.locator("#pick"), page.locator("#clear")
        status(page, "ready")
        for name, path in files.items():
            pick.set_input_files(path)
            status(page, "student" if name == STUDENT else "private", name in (STUDENT, demo_name))
            if name == demo_name:
                layouts(page, screenshots)
            clear.click()
            status(page, "ready")
            expect(pick).to_have_value("")

        # The public and private filenames are deliberately exchanged.
        for src, misleading, state in ((student, demo, "student"), (demo, student, "private")):
            renamed = Path(stage) / misleading.name
            renamed.write_bytes(src.read_bytes())
            pick.set_input_files(renamed)
            status(page, state, True)
            download_student(page, student)
            damaged = bytearray(src.read_bytes())
            damaged[len(damaged) // 2] ^= 1
            bad = Path(stage) / ("damaged-" + src.name)
            bad.write_bytes(damaged)
            pick.set_input_files(bad)
            status(page, "unknown")
        for body in (b"PK\x03\x04unknown", b""):
            pick.set_input_files(student)
            status(page, "student", True)
            pick.set_input_files({"name": student.name, "mimeType": "application/zip", "buffer": body})
            status(page, "unknown")
        clear.click()
        status(page, "ready")
        late_result(page, student, bad)
        assert not errors, errors
        return dict(chrome=browser.version, layouts=8, originals=len(files), renamed=2,
                    student_downloads=2, corrupt=2, unknown=2, late_result_ignored=True, offline=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=(approved.RELEASE, approved.FOLLOWUP, approved.GUIDED),
                        default=approved.RELEASE)
    for option in ("root", "handoff", "screenshots"):
        parser.add_argument("--" + option, type=Path, required=True)
    print(json.dumps(check(**vars(parser.parse_args())), sort_keys=True))
