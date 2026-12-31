"""Offline Chrome and Bash checks for the offline installation guide. No installer runs."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read

PAGE = ROOT / "docs/guide/portal-offline.html"
EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
STEPS = ("verify", "build-check", "preflight", "install")
WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")

# Only the exact approved form below may reach Bash. The two failure paths
# must stop before Python, even when the selected operation is installation.
SCRIPT = '''(
  set -eu
  kit="$PWD/Portal-Offline.pyz"
  prepared="$PWD/Autograde-Institution-Python"
  if [ ! -f "$kit" ] || [ -L "$kit" ]; then
    echo "Portal-Offline.pyz 위치를 확인하세요." >&2
    exit 1
  fi
  digest=$(@CHECK@ < "$kit")
  if [ "${digest%% *}" != "@PIN@" ]; then
    echo "SHA-256 불일치로 중단했습니다." >&2
    exit 1
  fi
  python3.12 -ISB "$kit" @ACTION@
)'''


def pins(raw):
    data = json.loads(raw, object_pairs_hook=_unique)
    assert data["release"] == "3405e7cc80d5" and data["passed"] is True and data["builds"] == 12
    assert data["production_approved"] is data["service_started"] is False and data["temporary_removed"] is True
    assert set(data["profiles"]) == {ed + "-" + target for ed, target in product(EDITIONS, TARGETS)}
    selected = {}
    for key, row in data["profiles"].items():
        assert row["release"] == data["release"] and key == row["edition"] + "-" + row["target"]
        assert row["npm"] == 68 and row["python"] == (12 if row["edition"] == "standard" else 20)
        assert re.fullmatch("[a-f0-9]{64}", row["sha256"])
        selected[key] = row["sha256"]
    assert len(set(selected.values())) == 6
    return selected


def shell(folder, text, pin, target, step):
    checksum = "shasum -a 256" if target == "macos-arm64" else "sha256sum"
    action = step + ('' if step == "verify" else ' --prepared "$prepared"')
    expected = SCRIPT.replace("@CHECK@", checksum).replace("@PIN@", pin).replace("@ACTION@", action)
    if text != expected or "--for-restore" in text:
        raise ValueError(f"Unreviewed guide command for {target} {step}")
    env = dict(PATH=str(folder) + ":/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(folder), LANG="en_US.UTF-8")
    bash = ["/bin/bash", "--noprofile", "--norc"]
    command = dict(cwd=folder, env=env, capture_output=True, timeout=10)
    subprocess.run([*bash, "-n"], input=text.encode(), check=True, **command)
    for fixture, diagnostic in (("missing", "Portal-Offline.pyz"), ("changed", "SHA-256"), ("link", "Portal-Offline.pyz")):
        path = folder / "Portal-Offline.pyz"
        if fixture == "changed":
            path.write_bytes(b"not an installer\n")
        elif fixture == "link":
            path.symlink_to(folder / "python3.12")
        result = subprocess.run([*bash, "-c", text], stdin=subprocess.DEVNULL, **command)
        assert result.returncode == 1 and not result.stdout and diagnostic.encode() in result.stderr, (
            target, step, fixture, result.stderr)
        assert not (folder / "invoked").exists()
        path.unlink(missing_ok=True)


def layout(page, state):
    themes = set()
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 910})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth) return false;
          for (const el of document.querySelectorAll("main,button,select,pre,#feedback,input")) {
            const r = el.getBoundingClientRect();
            if (!r.width) continue;
            if (r.left < -1 || r.right > innerWidth+1 || el.scrollWidth > el.clientWidth + 1) return false;
          }
          return true;
        }"""), (state, width, theme)
        themes.add(page.evaluate("getComputedStyle(document.body).color"))
    assert len(themes) == 2
    return len(WIDTHS) * len(THEMES)


def controls(page, folder, selected):
    edition, target = page.locator("select#edition"), page.locator("select#target")
    assert set(edition.locator("option").evaluate_all("els => els.map(e => e.value)")) == set(EDITIONS)
    assert set(target.locator("option").evaluate_all("els => els.map(e => e.value)")) == set(TARGETS)
    buttons = page.locator("button[data-step]")
    assert buttons.evaluate_all("els => els.map(e => e.dataset.step)") == list(STEPS)
    command, copy = page.locator("pre#command"), page.locator("button#copy")
    agree, feedback = page.locator("#agree"), page.locator("#feedback")
    page.evaluate("""() => {
        window.copies = [];
        Object.defineProperty(navigator, 'clipboard', {value:{writeText: async text => {
          if (window.refuse) throw Error('denied');
          window.copies.push(text);
        }}});
    }""")

    def gated():
        expect(agree).to_be_visible()
        expect(agree).not_to_be_checked()
        expect(command).to_be_hidden()
        expect(copy).to_be_disabled()

    def step(name):
        page.locator(f'button[data-step="{name}"]').press("Enter")

    def reset():
        expect(agree).not_to_be_checked()
        expect(command).to_be_visible()
        expect(copy).to_be_enabled()
        expect(command).to_contain_text('python3.12 -ISB "$kit" verify')
        expect(command).to_contain_text(selected[edition.input_value() + "-" + target.input_value()])

    total = 0
    snippets = []
    for ed, machine in product(EDITIONS, TARGETS):
        edition.select_option(ed)
        target.select_option(machine)
        reset()
        key = ed + "-" + machine
        for action in STEPS:
            step(action)
            if action == "install":
                gated()
                total += layout(page, (key, "locked"))
                agree.press("Space")
                expect(agree).to_be_checked()
            expect(command).to_be_visible()
            expect(copy).to_be_enabled()
            text = command.text_content()
            shell(folder, text, selected[key], machine, action)
            total += layout(page, (key, action))
            snippets.append(text)
            copy.press("Enter")
            expect(feedback).to_have_text("명령을 복사했습니다.")
            assert page.evaluate("window.copies") == snippets
        agree.press("Space")
        gated()
        agree.press("Space")
        step("preflight")
        expect(agree).not_to_be_checked()
        step("install")
        gated()
        agree.press("Space")
        edition.select_option("google" if ed == "standard" else "standard")
        reset()
        step("install")
        gated()
        agree.press("Space")
        target.select_option(TARGETS[(TARGETS.index(machine) + 1) % len(TARGETS)])
        reset()
    page.evaluate("window.refuse = true")
    copy.press("Enter")
    expect(feedback).to_have_text("선택한 명령을 직접 복사하세요.")
    assert page.evaluate("window.copies") == snippets
    assert page.evaluate("window.getSelection().toString()") == command.text_content()
    return total, len(snippets)


def check(records, screenshot):
    original, raw = _read(PAGE, 1 << 20), _read(records, 128 << 10)
    selected = pins(raw)
    events, image = [], None
    with TemporaryDirectory(prefix="guide 196 ") as tmp:
        folder = Path(tmp).resolve(strict=True)
        stub = folder / "python3.12"
        stub.write_text('#!/bin/sh\n: > "$PWD/invoked"\nexit 99\n')
        stub.chmod(0o700)
        guide = folder / PAGE.name
        guide.write_bytes(original)
        url = guide.as_uri()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                          reduced_motion="reduce", locale="ko-KR", color_scheme="light",
                                          viewport={"width": 1280, "height": 910})
            context.set_default_timeout(4000)
            context.on("request", lambda r: events.append("resource") if r.url != url else None)
            context.on("weberror", lambda _: events.append("web_error"))
            context.on("console", lambda m: events.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            page.on("download", lambda _: events.append("download"))
            page.goto(url)
            if screenshot:
                page.select_option("select#edition", "standard")
                page.select_option("select#target", "macos-arm64")
                page.locator("select#target").blur()
                image = page.screenshot(full_page=True, animations="disabled")
            layouts, snippets = controls(page, folder, selected)
            assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                !(await indexedDB.databases()).length && !(await caches.keys()).length""")
            assert not context.cookies() and len(context.pages) == 1 and not events, events
            context.close()
    assert not folder.exists() and _read(PAGE, 1 << 20) == original and _read(records, 128 << 10) == raw
    if screenshot:
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(passed=True, release="3405e7cc80d5", page_sha256=sha256(original).hexdigest(),
                profiles_sha256=sha256(raw).hexdigest(), profiles=len(selected), chrome=version,
                layouts=layouts, widths=WIDTHS, themes=THEMES, steps=STEPS, bash_syntax=snippets,
                missing_refusals=snippets, changed_refusals=snippets, symlink_refusals=snippets,
                mocked_clipboard_copies=snippets, denied_clipboard_fallback=True, consent_reset=True,
                screenshot_sha256=sha256(image).hexdigest() if image else None, offline=True, external_requests=0,
                client_storage_empty=True, installer_invocations=0, temporary_removed=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--records", type=_cli_path, required=True)
    cli.add_argument("--screenshot", type=_cli_path)
    args = cli.parse_args()
    if not __debug__ or os.geteuid() == 0:
        cli.error("Use a regular developer account with assertions enabled.")
    path = args.screenshot
    if path and (path.suffix != ".png" or os.path.lexists(path) or path.parent.resolve(strict=True) != path.parent):
        cli.error("Choose a new .png in an existing unlinked folder.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.records, path), sort_keys=True, separators=(",", ":")))
