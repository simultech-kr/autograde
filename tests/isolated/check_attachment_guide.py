"""Check the offline guide, shell guards and keyboard flow without starting an installed server."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import unescape
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

from check_classwork_guide import EDITIONS, PAGES, WIDTHS
from scripts import build_attachment_update as kit
from scripts.portal_update import attachment_guide as guide
from scripts.qa_files import _cli_path, _read

ASSETS = HERE.parents[1] / "docs/testing/assets/grade226/guide"
BUNDLE = "5927684b7dde509e65de8ad0691d4963cde5df69cfaf09ce3512d311725b24a2"
SUMMARY = "98ef666f60afb35ec2d900a9534442cd10c5900415e8b7d6f9f9957b7cc5130d"
BUILD = f"Autograde-Build-Check-{kit.LABEL}.pyz"
CHECK = "Autograde-Grading-Check-29-v3.zip"


def instructions(path, edition):
    doc = _read(path, 1 << 16).decode()
    assert [kit.release.COMMITS[n][:12] for n in (1, 2)] == re.findall(r"<b>([a-f0-9]{12})</b>", doc)
    assert not any(tag in doc for tag in ("e27cbae6b282", "7e38d1d20d87", "점검기 2판"))
    assert doc.index(BUILD) < doc.index("classroom_update upgrade-plan") < doc.index("check_grading.pyz")
    assert doc.index("check_grading.pyz") < doc.index('id="apply"') < doc.index("grading_at_switch")
    assert doc.index("grading_at_switch") < doc.index("classroom_server start") < doc.index('id="delivery"')
    assert doc.index("마지막 요청 ID") < doc.index("check_transfers.py") < doc.index('id="grading"')
    for term in ("중간 검토판", "스키마 28", "같은 판", "수업별 채점 중단 확인", "이 접수로 채점 복구",
                 "재시작을 보류", "서버 쓰기 완료가 1건", "이전 판에는 연습 ZIP 자동 재시도", CHECK,
                 guide.DIAGNOSTIC, guide.REHEARSAL, "interrupted", "waiting", "running", "other_failures"):
        assert term in doc, term
    hashes = []
    for tag in ("style", "script"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", doc, re.S)
        hashes.append(b64encode(sha256(source.encode()).digest()).decode())
    policy = (f"default-src 'none'; style-src 'sha256-{hashes[0]}'; script-src 'sha256-{hashes[1]}'; "
              "base-uri 'none'; form-action 'none'")
    assert f'http-equiv="Content-Security-Policy" content="{policy}"' in doc
    blocks = [unescape(x) for x in re.findall("<pre><code>(.*?)</code></pre>", doc, re.S)]
    assert len(blocks) == 14
    setup = blocks[EDITIONS.index(edition)]
    assert kit.release.INSTALLERS[edition, 2] in setup and kit.PIN in setup
    assert f"Autograde-Portal-{edition}.zip" in setup
    for code in (setup, blocks[2]):
        assert ("shasum -a 256" if path.name == "Mac.html" else "sha256sum") in code
    for block in blocks:
        subprocess.run(["/bin/bash", "-n", "-c", block], timeout=5, check=True)
    return setup, blocks[2:]


MOCK = r'''python3.12() {
    case "$2" in
      -c) echo file:///stub ;;
      "$tool")
        [[ "$1" = -ISB && "$3" = --root && "$4" = "$root" &&
           "$5" = --installer && "$6" = "$zip" ]] || return 1
        shift 6; echo "call $*" ;;
      "$media/Autograde-Build-Check-81c570880dc0.pyz")
        [[ "$1" = -ISB && "$3" = --installer && "$4" = "$zip" &&
           "$5" = --cache && "$6" = "$cache" ]] || return 1
        shift 6; echo "build $*" ;;
      "$root/source/scripts/deploy/deploy.py")
        [[ "$1" = -B && "${!#}" = "$root/deployment.json" ]] || return 1
        echo "server $3" ;;
      check_transfers.py)
        [[ "$1" = -ISB && "$(cat)" = fixture ]] || return 1; echo "diagnostics" ;;
      *) return 1 ;;
    esac
}
'''


def commands(path, media, edition):
    setup, actions = instructions(path, edition)
    rehearsal, env, plan, stop, backup, drill, upgrade, start, log, undo, rollback, recover = actions
    assert plan == "classroom_update upgrade-plan" and undo == "classroom_update rollback-plan"
    assert recover == "classroom_update recover-upgrade"
    assert 'classroom_server backup --destination "$vault"' in backup
    with TemporaryDirectory(prefix="transfers guide ") as temp:
        home = Path(temp)
        root = home / "autograde-server"
        cache = home / "autograde-cache"
        for d in (root / ".venv/bin", root / "logs"):
            d.mkdir(parents=True)
        for f in ("installation.json", "deployment.json"):
            (root / f).write_bytes(b"{}")
        (root / "logs/portal.log").write_text("fixture")
        relative = f"Autograde-Portal-Review-{kit.LABEL}/candidate/portal/Autograde-Portal-{edition}.zip"
        installer = home / "Autograde" / relative
        installer.parent.mkdir(parents=True)
        installer.symlink_to(media / relative)
        (home / "Autograde" / kit.FOLDER).symlink_to(path.parent)
        build = home / "Autograde" / BUILD
        build.symlink_to(media / BUILD)
        mock = root / ".venv/bin/python"
        mock.write_text('#!/bin/bash\n[[ "$4" == rehearse-restore && "$5" == "$HOME/new archive" '
                        '&& "$7" == good && "$9" == "$HOME/autograde-server/data" ]]\n')
        mock.chmod(0o700)
        inputs = str(home / "new archive") + "\ngood\n"

        def shell(script, *, ok=True, data=inputs):
            proc = subprocess.run(["/bin/bash", "-c", "set -e\n" + MOCK + setup + "\n" + script],
                                  env={"HOME": temp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"},
                                  input=data, text=True, capture_output=True, timeout=10)
            assert (proc.returncode == 0) == ok, (script, proc.returncode, proc.stdout, proc.stderr)
            return proc.stdout

        assert f"build --from-kit {home}/verified/classroom/ready/Portal-Offline.pyz" in shell(rehearsal)
        for d in (cache / "wheels", cache / "npm/_cacache"):
            d.mkdir(parents=True)
        assert shell(rehearsal).endswith("build \n")
        build.unlink()
        build.write_bytes(b"other version")
        assert "build " not in shell(rehearsal, ok=False)
        assert "지문 확인 완료" in shell("check_files")
        standard = env + "\n"
        for action in (plan, undo, recover):
            assert "call " + action.split()[-1] in shell(standard + action)
        assert "server stop\nserver status" in shell(standard + stop)
        assert "server start\nserver status\nserver check" in shell(standard + start)
        assert "server backup" in shell(standard + backup)
        assert "diagnostics" in shell(log)
        for name, block in (("upgrade", upgrade), ("rollback", rollback)):
            result = shell(standard + drill + "\n" + block + "\n" + block, ok=False)
            assert result.count("call ") == 1
            assert f"call {name} --backup {home}/new archive --backup-sha256 good" in result
            for change in ("", "digest=changed", "zip=changed", "root=changed", "archive=changed"):
                output = shell(standard + drill + "\n" + change + "\n" + block, ok=False,
                               data=inputs if change else inputs.replace("good", "bad"))
                assert "call " not in output
        installer.unlink()
        installer.write_bytes(b"different installer")
        assert "call " not in shell(standard + plan, ok=False)
    return len(actions) + len(EDITIONS)


def browser_check(folder, screens):
    from playwright.sync_api import sync_playwright
    errors, requested, images = [], [], {}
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
                assert q("button").count() == q("pre code").count() == 14
                assert q("#standard").is_checked()
                for edition, theme, width in product(EDITIONS, ("light", "dark"), WIDTHS):
                    page.emulate_media(media="screen", color_scheme=theme)
                    page.set_viewport_size(dict(width=width, height=900))
                    q("#" + edition).check()
                    assert q("." + edition).is_visible()
                    assert q(".standard:visible,.google:visible").count() == 1
                    assert kit.release.INSTALLERS[edition, 2] == q(f".{edition} .pin").text_content()
                    assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll(
                        'main,nav,section,label,button,a,pre,.pin')].every(n=>n.scrollWidth<=n.clientWidth+1)""")
                    if screens and (name, width, theme, edition) in (
                            ("Mac.html", 1366, "light", "standard"), ("START.html", 390, "dark", "google")):
                        page.evaluate("scrollTo(0,0)")
                        images[theme + ".png"] = page.screenshot()
                        if width == 1366:
                            page.evaluate("document.querySelector('#delivery').scrollIntoView()")
                            images["delivery.png"] = page.screenshot()
                for action in ("upgrade", "rollback"):
                    assert q("#" + action + "-command").is_hidden()
                    q("#" + action + "-confirmed").focus()
                    page.keyboard.press("Space")
                    assert q("#" + action + "-command").is_visible()
                for snippet in q(".snippet:visible").all():
                    button = snippet.locator("button")
                    button.click()
                    assert "복사 완료" in button.inner_text()
                    assert page.evaluate("window.written") == snippet.locator("code").text_content()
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
    if screens:
        screens.mkdir(mode=0o700)
        for filename, image in images.items():
            with (screens / filename).open("xb") as stream:
                stream.write(image)
    return dict(chrome=version, widths=WIDTHS, layouts=len(WIDTHS)*8, themes=["light", "dark"],
                external_requests=0, copy_intercepted=True, fallback=True, print=True, keyboard=True,
                images={k: sha256(v).hexdigest() for k, v in images.items()})


def archived(proof):
    """Compare the saved browser checks and images. Launch nothing and create no scratch."""
    raw = _read(ASSETS / "summary.json", 8192)
    assert sha256(raw).hexdigest() == SUMMARY
    data = json.loads(raw)
    images = {name: sha256(_read(ASSETS / name, 1 << 20)).hexdigest()
              for name in ("light.png", "dark.png", "delivery.png")}
    expected = dict(proof, bash={page + "/" + ed: 14 for page, ed in product(PAGES, EDITIONS)},
                    browser=dict(chrome="159.0.8154.113", widths=WIDTHS, layouts=64, themes=["light", "dark"],
                                 external_requests=0, copy_intercepted=True, fallback=True, print=True,
                                 keyboard=True, images=images))
    assert json.dumps(expected, sort_keys=True) == json.dumps(data, sort_keys=True)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--screens", type=_cli_path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--browser", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode) or (args.screens and not args.browser):
        cli.error("Use -IB with assertions. Screenshots require --browser.")
    folder = args.media / kit.FOLDER
    pin, name = kit.pack(folder, check=True)
    assert pin == BUNDLE
    proof = dict(maintenance=name, maintenance_sha256=pin, updater_sha256=kit.PIN,
                 rehearsal_sha256=guide.REHEARSAL, checker_sha256=guide.DIAGNOSTIC,
                 simulated_shell=True, csp=True, production_approved=False)
    for tool, expected in ((BUILD, guide.REHEARSAL), (CHECK, guide.DIAGNOSTIC)):
        assert sha256(_read(args.media / tool, 1 << 20)).hexdigest() == expected
    if args.verify:
        proof = archived(proof)
    else:
        proof["bash"] = {page + "/" + ed: commands(folder/page, args.media, ed)
                         for page, ed in product(PAGES, EDITIONS)}
        if args.browser:
            proof["browser"] = browser_check(folder, args.screens)
    assert kit.pack(folder, check=True) == (pin, name)
    print(json.dumps(proof, sort_keys=True))
