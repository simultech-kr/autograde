"""Test each fixed service kit after one extraction into a temporary home, never an operator's server."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import unescape
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

from check_attachment_guide import BUNDLE, PAGES, WIDTHS
from scripts import build_service_kit as kit
from scripts.qa_files import _cli_path, _read

ASSETS = HERE.parents[1] / "docs/testing/assets/grade226/service-guide"
SUMMARY = "81f57e8cf061906a4fe4c5ee9b071810a0bec0aa6c4a036210dd3f9712bd3f26"
PINS = {
    "standard": "708d618060305c9888145328cacad1a8118066f47393e829b00906949241a6cd",
    "google": "38aa269ac09d00f15c45932388a82ae9f336832283f1ed523dd45a581d6403e8",
}

# Model just the documented argument shapes. No installer, diagnostic, server or build starts.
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
      "$media/Autograde-Grading-Check-29-v3/check_grading.pyz")
        [[ "$1" = -ISB && "$3" = --root && "$4" = "$root" ]] || return 1; echo "grading" ;;
      "$media/Autograde-Grading-Check-29-v3/check_transfers.py")
        [[ "$1" = -ISB && "$(cat)" = fixture ]] || return 1; echo "transfers" ;;
      *) return 1 ;;
    esac
}
'''


def inspect(page, edition):
    doc = _read(page, 1 << 16).decode()
    other, = (key for key in PINS if key != edition)
    assert kit.name(edition) in doc and kit.name(other) not in doc
    assert kit.EDITIONS[edition] in doc and kit.EDITIONS[other] not in doc
    assert 'type="radio"' not in doc and "별도 배포한" not in doc and "별도 전달된" not in doc
    assert [kit.release.COMMITS[n][:12] for n in (1, 2)] == re.findall(r"<b>([a-f0-9]{12})</b>", doc)
    for tag in ("style", "script"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", doc, re.S)
        digest = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in doc
    assert "default-src 'none'" in doc and "base-uri 'none'; form-action 'none'" in doc
    assert doc.index("한 번에 압축 풀기") < doc.index("설치판 확인") < doc.index("파일 검사")
    blocks = [unescape(x) for x in re.findall("<pre><code>(.*?)</code></pre>", doc, re.S)]
    setup = blocks[0]
    assert kit.release.INSTALLERS[edition, 2] in setup and kit.update.PIN in setup
    assert kit.release.INSTALLERS[other, 2] not in doc and f"Autograde-Portal-{other}.zip" not in doc
    assert ("shasum -a 256" if page.name == "Mac.html" else "sha256sum") + " -c SHA256SUMS" in setup
    for block in blocks:
        subprocess.run(["/bin/bash", "-n", "-c", block], timeout=5, check=True)
    return blocks


def commands(home, folder, page, edition):
    blocks = inspect(page, edition)
    setup, build, env, plan, stop, grade, backup, drill, upgrade, start, transfer, undo, rollback, recover = blocks
    inputs = str(home / "new archive") + "\ngood\n"

    def shell(script, *, ok=True, data=inputs):
        proc = subprocess.run(["/bin/bash", "-c", "set -e\n" + MOCK + setup + "\n" + script],
                              env={"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"},
                              input=data, text=True, capture_output=True, cwd=home, timeout=10)
        assert (proc.returncode == 0) == ok, (script, proc.returncode, proc.stdout, proc.stderr)
        return proc.stdout

    cache = home / "autograde-cache"
    assert f"전체 파일 검사 완료 · {kit.EDITIONS[edition]}" in shell("check_files")
    assert f"build --from-kit {home}/verified/classroom/ready/Portal-Offline.pyz" in shell(build)
    cache.mkdir()
    try:
        assert shell(build).endswith("build \n")
        assert shell(grade).endswith("grading\n") and shell(transfer).endswith("transfers\n")
        standard = env + "\n"
        for action in (plan, undo, recover):
            assert "call " + action.split()[-1] in shell(standard + action)
        assert "server stop\nserver status" in shell(standard + stop)
        assert "server start\nserver status\nserver check" in shell(standard + start)
        assert "server backup" in shell(standard + backup)
        for name, block in (("upgrade", upgrade), ("rollback", rollback)):
            result = shell(standard + drill + "\n" + block + "\n" + block, ok=False)
            assert result.count("call ") == 1
            assert f"call {name} --backup {home}/new archive --backup-sha256 good" in result
            for change in ("", "digest=changed", "zip=changed", "root=changed", "archive=changed"):
                output = shell(standard + drill + "\n" + change + "\n" + block, ok=False,
                               data=inputs if change else inputs.replace("good", "bad"))
                assert "call " not in output
        # Remove one fixture file after setup. Also exercise a change to a file other than
        # an executable, so checking the two program digests alone cannot pass this test.
        for relative, action, sentinel in (
                (kit.rehearsal.NAME, build, "build "),
                ("README.txt", standard + plan, "call "),
                (f"{kit.check.NAME}/check_grading.pyz", grade, "grading"),
                (f"{kit.check.NAME}/check_transfers.py", transfer, "transfers")):
            result = shell(f'mv "$media/{relative}" "$HOME/hidden"\n' + action, ok=False)
            assert sentinel not in result
            (home / "hidden").rename(folder / relative)
        assert "call " not in shell(standard + 'media="$HOME/missing"\n' + plan, ok=False)
        assert shell("check_files").strip().endswith(kit.EDITIONS[edition])
    finally:
        cache.rmdir()
    return len(blocks)


def browser_check(browser, folder, edition, images):
    errors, requested = [], []
    ctx = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
    try:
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
            assert q("nav a").count() == 7 and q(".steps li").count() == 3
            for link in q("a[href^='#']").all():
                assert q(link.get_attribute("href")).count() == 1
            assert q("button").count() == q("pre code").count() == 14
            assert q("input[type=radio]").count() == 0
            assert kit.EDITIONS[edition] in q(".mark").inner_text()
            for theme, width in product(("light", "dark"), WIDTHS):
                page.emulate_media(media="screen", color_scheme=theme)
                page.set_viewport_size(dict(width=width, height=900))
                assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll(
                    'main,nav,section,label,button,a,pre,.pin,.steps,li')].every(n=>n.scrollWidth<=n.clientWidth+1)""")
                if images is not None and (edition, name, width, theme) in (
                        ("standard", "Mac.html", 1366, "light"), ("google", "START.html", 390, "dark")):
                    page.evaluate("scrollTo(0,0)")
                    images[edition + ".png"] = page.screenshot()
            for action in ("upgrade", "rollback"):
                assert q("#" + action + "-command").is_hidden()
                q("#" + action + "-confirmed").focus()
                page.keyboard.press("Space")
                assert q("#" + action + "-command").is_visible()
            for snippet in q(".snippet").all():
                button = snippet.locator("button")
                button.click()
                assert "복사 완료" in button.inner_text()
                assert page.evaluate("window.written") == snippet.locator("code").text_content()
            page.evaluate("window.blocked=true")
            q("#prepare button").click()
            assert page.evaluate("getSelection().toString()") == q("#prepare pre code").text_content()
            page.emulate_media(media="print")
            assert q(".review pre:visible").count() == 2 and q("button:visible").count() == 0
            page.emulate_media(media="screen")
        assert not errors and requested == [(folder / f).as_uri() for f in PAGES], (errors, requested)
    finally:
        ctx.close()


def exercise(media, browser, screens):
    cases, images = {}, {}
    total = 0
    for edition, digest in PINS.items():
        with TemporaryDirectory(prefix="service guide ") as temp:
            home = Path(temp).resolve(strict=True)
            archive = _read(media / (kit.name(edition) + ".zip"), kit.MAX)
            assert sha256(archive).hexdigest() == digest
            with ZipFile(BytesIO(archive)) as source:
                total += sum(entry.file_size for entry in source.infolist())
                source.extractall(home)  # Only the two byte-pinned kits above.
            folder = home / kit.name(edition)
            assert list(home.iterdir()) == [folder]
            root = home / "autograde-server"
            for d in (root / ".venv/bin", root / "logs"):
                d.mkdir(parents=True)
            for f in ("installation.json", "deployment.json"):
                (root / f).write_bytes(b"{}")
            (root / "logs/portal.log").write_text("fixture")
            mock = root / ".venv/bin/python"
            mock.write_text('#!/bin/bash\n[[ "$4" == rehearse-restore && "$5" == "$HOME/new archive" '
                            '&& "$7" == good && "$9" == "$HOME/autograde-server/data" ]]\n')
            mock.chmod(0o700)
            for page in PAGES:
                cases[page + "/" + edition] = commands(home, folder, folder / page, edition)
            if browser:
                browser_check(browser, folder, edition, images if screens else None)
        assert not home.exists()
    result = dict(bash=cases, extracted_bytes=total, extracted_copies_removed=True)
    if browser:
        result["browser"] = dict(chrome=browser.version, widths=WIDTHS, layouts=len(WIDTHS)*8,
                                 themes=["light", "dark"], external_requests=0, copy_intercepted=True,
                                 fallback=True, print=True, keyboard=True,
                                 images={k: sha256(v).hexdigest() for k, v in images.items()})
    if screens:
        screens.mkdir(mode=0o700)
        for filename, image in images.items():
            with (screens / filename).open("xb") as stream:
                stream.write(image)
    return result


def archived(proof):
    raw = _read(ASSETS / "summary.json", 8192)
    assert sha256(raw).hexdigest() == SUMMARY
    data = json.loads(raw)
    assert all(data[k] == v for k, v in proof.items())
    for edition in PINS:
        name = edition + ".png"
        assert sha256(_read(ASSETS / name, 1 << 20)).hexdigest() == data["browser"]["images"][name]
    return data


def materials(media):
    assert kit.update.pack(media / kit.update.FOLDER, check=True)[0] == BUNDLE
    for edition, digest in PINS.items():
        path = media / (kit.name(edition) + ".zip")
        assert kit.build(media, edition, path, verify=True)["sha256"] == digest
    return dict(service_kits=PINS, separate_update=BUNDLE, simulated_shell=True, csp=True, production_approved=False)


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
    proof = materials(args.media)
    if args.verify:
        proof = archived(proof)
    elif args.browser:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
            try:
                proof.update(exercise(args.media, browser, args.screens))
            finally:
                browser.close()
    else:
        proof.update(exercise(args.media, None, None))
    print(json.dumps(proof, sort_keys=True))
