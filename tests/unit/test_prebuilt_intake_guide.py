"""Exercise the offline handoff with synthetic tools and a mocked clipboard."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer import prebuilt_intake_guide as guide
finally:
    sys.path.pop(0)


TOOL = sha256(b"intake").hexdigest()
PROBE = sha256(b"preflight").hexdigest()


def files(edition):
    return [f"Autograde-Classroom-7b9bba1fb0d4-{edition}-amd64.zip",
            f"Autograde-Web-Tools-7b9bba1fb0d4-{edition}-amd64.zip",
            "publisher.pub", "delivery.json.sig"]


def commands(page):
    return {name: unescape(body) for name, body in
            re.findall(r'<template id="cmd-([a-z]+)">(.*?)</template>', page, re.S)}


def test_offline_contract():
    page = guide.render(TOOL, PROBE).decode()
    assert page.encode() == guide.render(TOOL, PROBE)
    assert all(f"{key} 'none'" in page for key in ("default-src", "connect-src", "base-uri", "form-action"))
    for kind in ("script", "style"):
        body, = re.findall(fr"<{kind}>(.*?)</{kind}>", page, re.S)
        assert f"{kind}-src 'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'" in page
    assert not any(key in page for key in ("@@", "http:", "https:", "<form", "<textarea", "readText",
                                           "localStorage", "sessionStorage", "fetch(", "unsafe-inline", "innerHTML"))
    assert sorted(re.findall(r'<input type="([^"]+)"', page)) == ["checkbox", "checkbox", "radio", "radio"]
    assert all(x in page for x in ("Ubuntu 24.04 AMD64", "별도 경로", "일반 계정", "Python 3.12", "사전 빌드",
                                    "직접 빌드", "별도 전달 폴더", "발행자 SSH 공개키", "터미널에만", "출하 보류",
                                    "web/START.html", "kit/", "원본 파일 6개", "audit/START.html", "운영 승인"))
    assert page.index("sha256sum SHA256SUMS") < page.index("sha256sum --check --strict SHA256SUMS")
    options = commands(page)
    assert options.keys() == {"standard", "google"}
    for edition, cmd in options.items():
        body, = re.findall(fr'<template id="list-{edition}">(.*?)</template>', page, re.S)
        assert re.findall(r"<li><code>(.*?)</code></li>", body) == files(edition)
        assert cmd.startswith("(\n") and cmd.endswith("\n)")
        assert cmd.count("IFS= read -r -p") == cmd.count("python3.12 -ISB") == 3
        assert cmd.count(TOOL) == cmd.count(PROBE) == 1
        assert "sha256sum --check --strict" in cmd and cmd.count("verify_tools || exit 1") == 2
        assert not any(x in cmd for x in ("sudo ", "install ", "eval ", "curl ", "source ", "rm ", "unzip "))


@pytest.mark.parametrize("bad", [None, [], "A" * 64, "f" * 63, "0" * 64 + "\n", "</template>"])
def test_reject_invalid_digest(bad):
    with pytest.raises(ValueError):
        guide.render(bad, PROBE)
    with pytest.raises(ValueError):
        guide.render(TOOL, bad)


@pytest.mark.skipif(not all(shutil.which(name) for name in ("bash", "sha256sum", "python3.12")),
                    reason="Bash, sha256sum and Python 3.12 are required")
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_bash_sequence_and_failures(tmp_path, edition):
    folder = tmp_path.resolve()
    delivery = folder / '전달 $(touch injected) & "literal"'
    output = folder / "준비 '$(touch injected)'"
    delivery.mkdir()
    app = folder / "Web-Intake.pyz"
    probe = folder / "ubuntu_course_preflight.py"
    stub = b"""import json, os, sys
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
print(json.dumps(sys.argv[1:]))
if os.getenv("FAIL") == stage:
    sys.exit(3)
if stage == "probe" and os.getenv("SWAP"):
    with open("Web-Intake.pyz", "wb") as target:
        target.write(b'print("changed")')
"""
    app.write_bytes(b"import sys\nstage = sys.argv[1]\n" + stub)
    probe.write_bytes(b'stage = "probe"\n' + stub)
    page = guide.render(sha256(app.read_bytes()).hexdigest(), sha256(probe.read_bytes()).hexdigest())
    cmd = commands(page.decode())[edition]
    fingerprint = "SHA256:" + "A" * 43
    common = ["--expect", edition + "-amd64", "--delivery", str(delivery), "--fingerprint", fingerprint]
    calls = [["check", *common], ["--archive", str(delivery / files(edition)[0])],
             ["prepare", *common, "--output", str(output)]]

    def run(source=delivery, key=fingerprint, target=output, *, fail="", swap="", count=0, ok=False):
        data = f"{source}\n{key}\n" + ("" if target is None else f"{target}\n")
        result = subprocess.run(["bash", "--noprofile", "--norc", "-c", cmd], cwd=folder, text=True,
                                env={"PATH": os.environ["PATH"], "FAIL": fail, "SWAP": swap},
                                input=data, capture_output=True, timeout=10)
        assert (result.returncode == 0) == ok, result.stderr
        assert [json.loads(line) for line in result.stdout.splitlines()] == calls[:count]
        assert not (folder / "injected").exists() and not output.exists() and not list(delivery.iterdir())

    run(count=3, ok=True)
    for invalid in ("", ".", folder, delivery.name, app, output):
        run(source=invalid)
    for invalid in ("", "A" * 43, fingerprint + "$(touch injected)"):
        run(key=invalid)
    for invalid in (None, "", delivery, "relative"):
        run(target=invalid, count=2)
    for count, stage in enumerate(("check", "probe", "prepare"), 1):
        run(fail=stage, count=count)
    for path in (app, probe):
        original = path.read_bytes()
        path.write_bytes(b'print("tampered")')
        run()
        path.write_bytes(original)
    run(swap="yes", count=2)


def _exercise(html, width, theme):
    from playwright.sync_api import sync_playwright

    start = html.as_uri()
    options = commands(html.read_text(encoding="utf-8"))
    denied = width < 600
    chosen, other = ("google", "standard") if denied else ("standard", "google")
    errors = []
    with sync_playwright() as runner:
        with runner.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            with browser.new_context(viewport={"width": width, "height": 970}, color_scheme=theme,
                                     locale="ko-KR", offline=True) as context:
                page = context.new_page()
                page.set_default_timeout(3000)
                page.on("pageerror", lambda _: errors.append("script"))
                page.on("request", lambda r: errors.append("request") if r.url != start else None)
                page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                mock = "throw Error('denied')" if denied else ""
                page.add_init_script("window.writes=[];Object.defineProperty(navigator,'clipboard',{value:{"
                                     "writeText:async text=>{window.writes.push(text);" + mock + "}}});")
                page.goto(start)
                trust, confirm, cmd, copy, preview = (page.locator("#" + key) for key in
                                                      ("trust", "confirm", "command", "copy", "preview"))
                standard, google = (page.locator(f"input[value={key}]") for key in ("standard", "google"))
                listing = page.locator("#files li")
                press = page.keyboard.press

                def locked():
                    assert not confirm.is_checked() and cmd.is_hidden() and not cmd.text_content()
                    assert copy.is_disabled() and preview.is_hidden()

                def initial():
                    locked()
                    assert not trust.is_checked() and confirm.is_disabled() and listing.count() == 0
                    assert all(item.is_disabled() and not item.is_checked() for item in (standard, google))

                def tab_to(item):
                    press("Tab")
                    assert item.evaluate('el=>el.matches(":focus-visible")')

                initial()
                nav = page.get_by_role("navigation", name="전산 담당자 안내")
                for target in ("delivery", "inspect", "result", "verify"):
                    nav.locator(f'a[href="#{target}"]').focus()
                    press("Enter")
                    assert page.evaluate("document.activeElement.id") == target
                tab_to(trust)
                press("Space")
                locked()
                assert not standard.is_checked() and not google.is_checked() and confirm.is_disabled()
                tab_to(standard)
                press("Space")
                if denied:
                    press("ArrowRight")
                locked()
                radio = google if denied else standard
                assert radio.is_checked() and listing.all_text_contents() == files(chosen)
                tab_to(confirm)
                press("Space")
                assert cmd.text_content() == options[chosen] and preview.is_visible() and copy.is_enabled()
                assert not page.evaluate("window.writes")
                tab_to(copy)
                tab_to(page.locator("summary"))
                press("Enter")
                assert cmd.is_visible() and copy.bounding_box()["height"] >= 44
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("""() => [...document.querySelectorAll('section,nav,button,label,code,pre')]
                    .every(el => el.scrollWidth <= el.clientWidth + 1)""")
                press("Enter")
                assert cmd.is_hidden()
                press("Shift+Tab")
                press("Enter")
                page.wait_for_function("()=> /복사했습니다|선택한 명령/.test(document.getElementById('status').textContent)")
                assert page.evaluate("window.writes") == [options[chosen]]
                if denied:
                    assert cmd.is_visible() and page.evaluate("window.getSelection().toString()") == options[chosen]
                page.evaluate("window.getSelection().removeAllRanges()")
                confirm.focus()
                press("Space")
                locked()
                press("Space")
                page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
                snapshot = page.screenshot(full_page=True)
                radio.focus()
                press("ArrowLeft" if denied else "ArrowRight")
                locked()
                assert not radio.is_checked() and listing.all_text_contents() == files(other)
                tab_to(confirm)
                press("Space")
                assert cmd.text_content() == options[other] and page.evaluate("window.writes") == [options[chosen]]
                trust.uncheck()
                initial()
                trust.check()
                google.check()
                confirm.check()
                page.reload()
                initial()
                assert not page.evaluate("window.writes") and not errors
                return snapshot


def capture(html: Path, target: Path, width=1366):
    """Capture a matching operator handout without invoking either executable."""
    assert __debug__ and html.name == "START.html" and html.resolve(strict=True) == html
    assert target.suffix == ".png" and target.resolve() == target and not target.exists()
    digests = []
    for name in ("Web-Intake.pyz", "ubuntu_course_preflight.py"):
        app = html.parent / name
        assert app.resolve(strict=True) == app and app.is_file() and 0 < app.stat().st_size <= 1 << 20
        digests.append(sha256(app.read_bytes()).hexdigest())
    assert html.is_file() and html.stat().st_size <= 65536 and html.read_bytes() == guide.render(*digests)
    raw = _exercise(html, width, "dark" if width < 600 else "light")
    with target.open("xb") as image:
        image.write(raw)


@pytest.mark.parametrize("width,theme", [(320, "light"), (390, "dark"), (768, "dark"), (1366, "light")])
def test_local_browser(tmp_path, width, theme):
    pytest.importorskip("playwright.sync_api")
    html = tmp_path.resolve() / "START.html"
    html.write_bytes(guide.render(TOOL, PROBE))
    assert _exercise(html, width, theme).startswith(b"\x89PNG")
