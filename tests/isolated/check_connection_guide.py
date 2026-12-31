"""Check the offline connection updater guide against the exact tool and both installers."""
import json
import os
import subprocess
import sys
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.institution_receiving.receive import _write
from scripts.portal_update import connection_guide, connection_release
from scripts.qa_files import _cli_path, _read, _require

WIDTHS = (320, 390, 640, 641, 760, 761, 1024, 1366)
THEMES = ("light", "dark")
EDITION = ("standard", "google")
TARGET = "6927bcf50145"
TOOL = f"Autograde-Update-{TARGET}.pyz"
KIT = f"Autograde-Portal-Update-{TARGET}"
PORTAL = f"Autograde-Portal-Review-{TARGET}/candidate/portal"


def check(path, pin, output):
    raw = _read(path, 128 << 10)
    assert raw == connection_guide.render(pin, connection_release).encode()
    errors, images = [], {}
    url = path.as_uri()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        context = chrome.new_context(offline=True, java_script_enabled=False, accept_downloads=False,
                                     service_workers="block", locale="ko-KR")
        context.route("**/*", lambda r: r.continue_() if r.request.url == url else r.abort())
        context.on("request", lambda r: errors.append(r.resource_type) if r.url != url else None)
        page = context.new_page()
        page.set_default_timeout(3500)
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
        page.goto(url)
        expect(page.locator("script,form,iframe,link,img,input:not([type=radio]):not([type=checkbox])")).to_have_count(0)
        links = page.locator("a")
        targets = links.evaluate_all("ls=>ls.map(a=>a.getAttribute('href'))")
        assert targets[:8] == ["#prepare", "#plan", "#backup", "#apply", "#proxy", "#verify", "#rollback", "#recover"]
        for target in set(targets):
            assert target.startswith("#")
            expect(page.locator(target)).to_have_count(1)
        commands = page.locator("pre code").all_text_contents()
        assert len(commands) == 12
        for snippet in commands:
            subprocess.run(["/bin/bash", "-n"], input=snippet, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
        assert 'python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"' in commands[2]
        assert 'rehearse-restore' in commands[5] and '--compare-data-root "$root/data"' in commands[5]
        for index, action in ((6, "upgrade"), (10, "rollback")):
            assert commands[index] == f'classroom_update {action} --backup "$archive" --backup-sha256 "$digest"'
        assert commands[9] == "classroom_update rollback-plan"
        assert commands[-1] == "classroom_update recover-upgrade && classroom_update upgrade-plan"
        assert not any("sudo" in cmd or "nginx" in cmd for cmd in commands)
        assert "7b9bba1fb0d4" in page.locator("#plan").inner_text()
        assert "갱신 전 백업은 재사용하지 마세요" in page.locator("#rollback").inner_text()
        for phrase in ("두 버전의 Nginx 예시는 동일합니다", "GET /student/api/session",
                       "POST /student/api/course/수업코드/ide-connection", "/auth/google/callback"):
            expect(page.locator("#proxy")).to_contain_text(phrase)
        for phrase in ("기존 IDE 연결은 유지됩니다", "이 수업의 IDE 연결 해제", "Classroom 조회 종료"):
            expect(page.locator("#verify")).to_contain_text(phrase)
        expect(page.locator("#rollback")).to_contain_text("이미 해제한 IDE 연결")
        upgrade, rollback = (page.locator(f"#{action}-confirmed") for action in ("upgrade", "rollback"))
        apply, undo = (page.locator(f"#{action}-command pre") for action in ("upgrade", "rollback"))
        expect(apply).to_be_hidden()
        expect(undo).to_be_hidden()
        upgrade.press("Space")
        expect(apply).to_be_visible()
        expect(undo).to_be_hidden()
        upgrade.press("Space")
        rollback.press("Space")
        expect(apply).to_be_hidden()
        expect(undo).to_be_visible()
        upgrade.press("Space")
        expect(apply).to_be_visible()
        expect(undo).to_be_visible()
        expect(page.locator("#standard")).to_be_checked()
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            for theme in THEMES:
                page.emulate_media(color_scheme=theme)
                for edition in EDITION:
                    page.locator("#" + edition).check()
                    active = page.locator("[data-edition]:visible")
                    expect(active).to_have_count(1)
                    expect(active).to_have_attribute("data-edition", edition)
                    expect(active.locator(".pin")).to_have_text([pin, connection_release.INSTALLERS[edition, 2]])
                    command = active.locator("pre").text_content()
                    assert f'tool="$media/{KIT}/{TOOL}"' in command
                    assert f'zip="$media/{PORTAL}/Autograde-Portal-{edition}.zip"' in command
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, edition)
                    assert page.locator("pre:visible,.pin:visible,nav a,label,.meter").evaluate_all(
                        """els=>els.every(el=>el.scrollWidth<=el.clientWidth+1 &&
                          el.getBoundingClientRect().right<=innerWidth+1 && el.getBoundingClientRect().left>=0)""")
                    assert page.locator("nav a,label").evaluate_all(
                        "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                    if output and (width, theme, edition) in {(390, "dark", "google"), (1366, "light", "standard")}:
                        page.evaluate("scrollTo(0,0)")
                        picture = page.screenshot(animations="disabled")
                        name = f"{theme}-{width}.png"
                        _write(output / name, picture)
                        assert picture == _read(output / name, 1 << 20)
                        images[name] = sha256(picture).hexdigest()
        page.locator("#standard").focus()
        page.keyboard.press("Space")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#google")).to_be_checked()
        for index, target in enumerate(targets):
            links.nth(index).press("Enter")
            page.wait_for_url(url + target)
            assert page.locator(target).evaluate("el=>el.getBoundingClientRect().top>=0 && el.getBoundingClientRect().top<innerHeight")
        upgrade.uncheck()
        rollback.uncheck()
        expect(apply).to_be_hidden()
        expect(undo).to_be_hidden()
        page.emulate_media(media="print")
        expect(apply).to_be_visible()
        expect(undo).to_be_visible()
        expect(page.locator("nav")).to_be_hidden()
        expect(page.locator("[data-edition]:visible")).to_have_count(1)
        expect(page.locator("[data-edition]:visible")).to_have_attribute("data-edition", "google")
        context.close()
        assert not errors, errors
        return {"passed": True, "production_approved": False, "chrome": chrome.version, "widths": WIDTHS,
                    "themes": THEMES, "editions": EDITION, "external_requests": 0, "javascript_enabled": False,
                    "independent_confirmations": True,
                    "layouts": len(WIDTHS) * len(THEMES) * len(EDITION), "print_checked": True, "images": images,
                    "bash_syntax_blocks": len(commands), "keyboard_links": len(targets),
                    "guide_sha256": sha256(raw).hexdigest(), "updater_sha256": pin}


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--guide", required=True, type=_cli_path)
    parser.add_argument("--tool", required=True, type=_cli_path)
    parser.add_argument("--updater-sha256", required=True)
    parser.add_argument("--output", type=_cli_path)
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Use an ordinary account and Python 3.12 -IB.")
    guide, tool = args.guide, args.tool
    assert guide == guide.resolve(strict=True) and guide.name == "START.html" and guide.parent.name == KIT
    assert tool == guide.with_name(TOOL) and tool.resolve(strict=True) == tool
    assert sha256(_read(tool, 2 << 20)).hexdigest() == args.updater_sha256
    media = guide.parent.parent
    for edition in EDITION:
        path = media / PORTAL / f"Autograde-Portal-{edition}.zip"
        assert path.resolve(strict=True) == path
        assert sha256(_read(path, 34 << 20)).hexdigest() == connection_release.INSTALLERS[edition, 2]
    if args.output:
        _require(args.output.parent.resolve(strict=True) == args.output.parent and not args.output.is_relative_to(media),
                 "Choose a new physical folder outside the distribution.")
        args.output.mkdir(mode=0o700)
    result = json.dumps(check(guide, args.updater_sha256, args.output), indent=2, sort_keys=True)
    if args.output:
        _write(args.output / "summary.json", (result + "\n").encode())
    print(result)


if __name__ == "__main__":
    os.umask(0o077)
    main()
