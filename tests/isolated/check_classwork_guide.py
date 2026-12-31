"""Check offline update instructions without touching an operator's clipboard or install."""
from argparse import ArgumentParser
from html import unescape
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_classwork_update as builder
from scripts.qa_files import _cli_path, _read

EDITIONS = ("standard", "google")
WIDTHS = (320, 390, 620, 621, 820, 821, 1024, 1366)
PAGES = ("Mac.html", "START.html")


def commands(path, media, edition):
    text = _read(path, 131072).decode()
    blocks = [unescape(x) for x in re.findall("<pre><code>(.*?)</code></pre>", text, re.S)]
    assert len(blocks) == 12
    setup = blocks[EDITIONS.index(edition)]
    environment, plan, stop, backup, drill, upgrade, start, undo, rollback, recover = blocks[2:]
    assert plan == "classroom_update upgrade-plan" and undo == "classroom_update rollback-plan"
    assert recover == "classroom_update recover-upgrade"
    for snippet in blocks:
        subprocess.run(["/bin/bash", "-n", "-c", snippet], timeout=5, check=True)
    with TemporaryDirectory(prefix="update tests ") as temp:
        home = Path(temp)
        for folder in ("autograde-cache/wheels", "autograde-cache/npm/_cacache", "autograde-server/.venv/bin",
                       "Autograde/Autograde-Portal-Review-7e38d1d20d87/candidate/portal"):
            (home / folder).mkdir(parents=True)
        root = home / "autograde-server"
        for name in ("installation", "deployment"):
            (root / (name + ".json")).write_text("{}")
        (home / "Autograde" / builder.FOLDER).symlink_to(path.parent)
        package = "Autograde-Portal-Review-7e38d1d20d87/candidate/portal/Autograde-Portal-" + edition + ".zip"
        link = home / "Autograde" / package
        link.symlink_to(media / package)
        python = root / ".venv/bin/python"
        python.write_text('#!/bin/bash\n[[ "$4" = rehearse-restore && "$5" = "$HOME/new archive" '
                          '&& "$7" = good && "$9" = "$HOME/autograde-server/data" ]]\n')
        python.chmod(0o700)

        def shell(body, *, ok=True, inputs=""):
            proc = subprocess.run(["/bin/bash", "-c", "set -e\n" + setup + "\n" + environment + "\n" + body],
                                  env={"HOME": temp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"},
                                  input=inputs, text=True, capture_output=True, timeout=10)
            assert (proc.returncode == 0) == ok
            return proc.stdout

        assert "지문 확인 완료" in shell("check_files")
        # Exercise the read prompts and one-shot guard, intercepting the switch itself.
        for name, snippet in (("upgrade", upgrade), ("rollback", rollback)):
            stub = 'classroom_update() { echo "call $*"; }\n'
            inputs = str(home / "new archive") + "\ngood\n"
            result = shell(stub + drill + "\n" + snippet + "\n" + snippet, ok=False, inputs=inputs)
            assert result.count("call ") == 1 and f"call {name} --backup {home}/new archive --backup-sha256 good" in result
            for change in ("", "digest=changed", "zip=changed", "root=changed", "archive=changed"):
                out = shell(stub + drill + "\n" + change + "\n" + snippet, ok=False,
                            inputs=inputs if change else inputs.replace("good", "bad"))
                assert "call " not in out
        link.unlink()
        link.write_text("invalid")
        shell("check_files", ok=False)
    return len(blocks)


def browser_check(folder, screens):
    from playwright.sync_api import sync_playwright
    errors, requested = [], []
    if screens:
        screens.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            version = browser.version
            ctx = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value:{
                  async writeText(text){if(window.blocked) throw Error(); window.written=text;}
                }});""")
            page = ctx.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda item: errors.append(item.text) if item.type == "error" else None)
            page.on("request", lambda request: requested.append(request.url))
            page.set_default_timeout(3000)
            for name, other in (PAGES, PAGES[::-1]):
                page.goto((folder / name).as_uri())
                q = page.locator
                assert q(".platform").get_attribute("href") == other
                assert q("nav a").count() == 7
                for link in q("a[href^='#']").all():
                    assert q(link.get_attribute("href")).count() == 1
                assert q("button").count() == q("pre code").count() == 12
                assert q("#standard").is_checked()
                for edition, theme, width in product(EDITIONS, ("light", "dark"), WIDTHS):
                    page.emulate_media(media="screen", color_scheme=theme)
                    page.set_viewport_size(dict(width=width, height=900))
                    q("#" + edition).check()
                    assert q("." + edition).is_visible()
                    assert q(".standard:visible,.google:visible").count() == 1
                    assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll(
                        'main,nav,section,label,button,a,pre,.pin')].every(n=>n.scrollWidth<=n.clientWidth+1)""")
                    if screens and name == "Mac.html" and ((width, theme, edition) in (
                            (1366, "light", "standard"), (390, "dark", "google"))):
                        page.evaluate("scrollTo(0,0)")
                        page.screenshot(path=screens / (theme + ".png"))
                for action in ("upgrade", "rollback"):
                    assert q("#" + action + "-command").is_hidden()
                    q("#" + action + "-confirmed").focus()
                    page.keyboard.press("Space")
                    assert q("#" + action + "-command").is_visible()
                    button = q("#" + action + "-command button")
                    button.click()
                    assert "복사 완료" in button.inner_text()
                    assert page.evaluate("window.written") == q("#" + action + "-command code").text_content()
                q("#standard").check()
                assert q(".review input:checked").count() == 0
                assert q(".review button:visible").count() == 0
                page.evaluate("window.blocked=true")
                q(".standard button").click()
                assert page.evaluate("getSelection().toString()") == q(".standard pre code").text_content()
                page.emulate_media(media="print")
                assert q(".review pre:visible").count() == 2
                assert q("button:visible,.google:visible").count() == 0
                page.emulate_media(media="screen")
            assert not errors and requested == [(folder / f).as_uri() for f in PAGES], (errors, requested)
        finally:
            browser.close()
    return dict(chrome=version, widths=WIDTHS, layouts=len(WIDTHS)*8, themes=["light", "dark"],
                external_requests=0, copy_intercepted=True, fallback=True, print=True, keyboard=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--folder", required=True, type=_cli_path)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--screens", type=_cli_path)
    cli.add_argument("--browser", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode) or (args.screens and not args.browser):
        cli.error("Use -IB with assertions. Screenshots require --browser.")
    pin, name = builder.pack(args.folder, check=True)
    proof = dict(maintenance=name, maintenance_sha256=pin, updater_sha256=builder.PIN)
    if args.browser:
        proof["browser"] = browser_check(args.folder, args.screens)
    proof["bash"] = {path + "/" + ed: commands(args.folder/path, args.media, ed)
                     for path, ed in product(PAGES, EDITIONS)}
    print(json.dumps(proof, sort_keys=True))
