"""Verify the four real R10.49.25 ZIPs on an offline browser and CLI, without keys or signatures."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_receiving as build, studio_receiving as studio
finally:
    sys.path.pop(0)


PIN = "0faa17c9f51c5b6a7eca8655ad250bbb02cd0370c29a4f5816cda1a336207968"


def _tools(folder, independent, home):
    hashes = build.prepare(folder, independent, bulk=True, check=True)
    assert hashes[studio.TOOL] == PIN
    raw = build._read(independent / studio.TOOL, 1 << 20)
    assert sha256(raw).hexdigest() == PIN
    with ZipFile(BytesIO(raw)) as archive:
        assert sorted(archive.namelist()) == sorted(set(hashes) - {studio.TOOL})
        for name in archive.namelist():
            data = archive.read(name)
            assert sha256(data).hexdigest() == hashes[name]
            (home / name).write_bytes(data)
    return build._snapshot(folder, bulk=True)


def _cases(home, audience, packages):
    folder = home / audience
    folder.mkdir()
    paths, changed, foreign = [], [], []
    for name, raw in packages.items():
        if studio.PACKAGES[name][0] != audience:
            foreign.append(home / "other" / name)
            continue
        target = folder / name
        target.write_bytes(raw)
        paths.append(target)
        alternate = home / "changed" / name
        alternate.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        changed.append(alternate)
    return paths, changed, foreign[0]


def _cli(home, audience, paths, changed, foreign):
    cmd = [sys.executable, "-ISB", home / "Autograde-Verify.pyz", "--audience", audience, "--directory", home / audience]

    def check(code, *flags):
        output = subprocess.run([*cmd, *flags], cwd=home, timeout=15, capture_output=True)
        assert output.returncode == code and b"Traceback" not in output.stderr, output
        assert not (home / "receipt.json").exists()
        if code == 0:
            assert "발행자 미확인" in output.stdout.decode() and not output.stderr

    check(2)
    check(1, "--receipt", "receipt.json", "--signature", "missing.sig", "--public-key", "missing.pub",
          "--fingerprint", "invalid")
    mode = "--contents-only"
    check(2, mode, "--receipt", "receipt.json")
    check(0, mode)
    for path, bad in zip(paths, changed, strict=True):
        saved = path.rename(home / "aside")
        check(1, mode)
        bad.rename(path)
        check(1, mode)
        path.rename(bad)
        saved.rename(path)
    extra = foreign.rename(paths[0].parent / foreign.name)
    check(1, mode)
    extra.rename(foreign)
    check(0, mode)


def _browser(page, home, audience, paths, changed, foreign):
    # Exercise each audience's entry link as a fresh navigation from the
    # landing page, not as an edit to the fragment of an already open file.
    page.goto("about:blank")
    page.goto((home / "VERIFY.html").as_uri() + "#" + audience)
    ui = page.locator
    expect(ui("#" + audience)).to_have_attribute("aria-pressed", "true")
    expect(ui("#needed li")).to_have_count(len(paths))
    expect(ui("#needed li").first).to_contain_text("교수자용 편집기" if audience == "instructor" else "수업 서버 설치")

    def run(items, state):
        ui("#files").set_input_files(items)
        ui("#run").click()
        expect(ui("#result")).to_have_attribute("data-state", state, timeout=15000)
        expect(ui("#receipt")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    expect(ui("#mode")).to_have_value("signature")
    run(paths, "failure")
    ui("#mode").select_option("contents")
    run([foreign], "failure")
    run(paths[:-1], "failure")
    for i, bad in enumerate(changed):
        run([*paths[:i], bad, *paths[i + 1:]], "failure")
        expect(ui('#needed li[data-state="fail"]')).to_contain_text(bad.name)
    run(paths[::-1], "partial")
    expect(ui("#headline")).to_contain_text("발행자 미확인")
    ui("#reset").click()
    expect(ui("#result")).to_have_attribute("data-state", "idle")
    expect(ui("#mode")).to_have_value("signature")
    other = "institution" if audience == "instructor" else "instructor"
    ui("#" + other).click()
    expect(ui("#" + other)).to_have_attribute("aria-pressed", "true")
    expect(ui("#needed li")).to_have_count(3 if other == "institution" else 1)


def check(folder, independent):
    if not __debug__:
        raise RuntimeError("Run without -O")
    with TemporaryDirectory(prefix="autograde-studio-receiving-") as tmp:
        home = Path(tmp).resolve()
        packages = _tools(folder, independent, home)
        (home / "changed").mkdir()
        (home / "other").mkdir()
        for name, raw in packages.items():
            (home / "other" / name).write_bytes(raw)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
            try:
                page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
                for role, width, theme in (("instructor", 1280, "light"), ("institution", 320, "dark")):
                    cases = _cases(home, role, packages)
                    _cli(home, role, *cases)
                    page.set_viewport_size(dict(width=width, height=840))
                    page.emulate_media(color_scheme=theme)
                    _browser(page, home, role, *cases)
                    print(f"PASS · {role}, {len(cases[0])} ZIP(s), offline, CLI + {width}px {theme}")
                assert not errors, errors
            finally:
                browser.close()
    assert not home.exists()
    print("PASS · unsigned contents only, changed/mixed/missing rejected, no receipts")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--tools", required=True, type=Path)
    args = parser.parse_args()
    check(args.folder.absolute(), args.tools.absolute())
