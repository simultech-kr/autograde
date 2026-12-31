"""Exercise the seat guide from the actual ZIP with no network and no campus account."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

PIN = "e8ff875163c7f1d1b87660c0d7cfff2357f480c3ea8defe008573001bebc481b"


def examine(browser, url, width, theme):
    context = browser.new_context(viewport=dict(width=width, height=950), color_scheme=theme,
                                  offline=True, service_workers="block", locale="ko-KR")
    errors = []
    try:
        # Prevent writes to the real clipboard while testing both success and fallback.
        context.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{writeText:async (s)=>{
          if(window.withoutClipboard) throw Error(); window.lastText=s;
        }}})""")
        page = context.new_page()
        page.set_default_timeout(3000)
        page.on("pageerror", lambda _: errors.append("script"))
        page.on("request", lambda r: errors.append("unexpected request") if r.url != url else None)
        page.goto(url)
        field = page.get_by_label("IDE에 설정한 채점 API 주소")
        copy = page.get_by_role("button", name="명령 복사")
        output = page.locator("#command")
        expect(copy).to_be_disabled()
        for bad in ("http://campus.invalid", "https://user:secret@campus.invalid", "https://campus.invalid:65536",
                    "https://campus.invalid/app/student", "https://campus.invalid/?token=secret",
                    "https://campus.invalid' other", "https://127.1", "https://campus.invalid:0"):
            field.fill(bad)
            expect(copy).to_be_disabled()
            expect(field).to_have_attribute("aria-invalid", "true")
            expect(output).not_to_contain_text("secret")
        origin = "https://grade.example.edu:20000"
        await_copy = " -I -B check-submission.pyz --api '" + origin + "'"
        field.fill(origin + "/")
        expect(output).to_have_text("python3" + await_copy)
        copy.click()
        assert page.evaluate("window.lastText") == "python3" + await_copy
        page.get_by_label("Windows PowerShell").check()
        expect(output).to_have_text("py -3" + await_copy)
        page.evaluate("window.withoutClipboard=true")
        copy.click()
        assert page.evaluate("window.getSelection().toString()") == "py -3" + await_copy
        page.locator("summary").press("Enter")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not errors
        field.fill("https://campus.invalid:443")
        expect(output).to_have_text("py -3 -I -B check-submission.pyz --api 'https://campus.invalid'")
        field.fill("")
        expect(copy).to_be_disabled()
        expect(output).not_to_contain_text("campus.invalid")
    finally:
        context.close()


def check(kit):
    with TemporaryDirectory(prefix="ag-seat-") as folder:
        root = Path(folder).resolve()
        with ZipFile(kit) as archive:
            names = ["START.html", "check-submission.pyz"]
            assert sorted(archive.namelist()) == ["SHA256SUMS", *names]
            assert all(item.file_size < 128 << 10 for item in archive.infolist())
            hashes = {name: sha256(archive.read(name)).hexdigest() for name in names}
            assert hashes["check-submission.pyz"] == PIN
            assert hashes["START.html"] == sha256((Path(__file__).resolve().parents[2] /
                                                     "scripts/submission_check_start.html").read_bytes()).hexdigest()
            assert archive.read("SHA256SUMS").decode().splitlines() == [f"{hashes[n]}  {n}" for n in names]
            for name in names:
                (root / name).write_bytes(archive.read(name))
        result = subprocess.run([sys.executable, "-ISB", "check-submission.pyz", "--help"], cwd=root,
                                capture_output=True, timeout=10, check=True)
        assert b"check-submission.pyz --api" in result.stdout and not result.stderr
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for width, theme in product((320, 390, 768, 1280), ("light", "dark")):
                examine(browser, (root / "START.html").as_uri(), width, theme)
            version = browser.version
    assert not root.exists()
    return dict(sha256=sha256(kit.read_bytes()).hexdigest(), files=hashes, layouts=8, chrome=version,
                scratch_removed=True, passed=True, clipboard_simulated=True, external_requests=0)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or len(sys.argv) != 2:
        raise SystemExit("Use python -IB and the new seat kit")
    print(json.dumps(check(Path(sys.argv[1])), indent=2))
