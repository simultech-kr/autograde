"""Exercise both disclosures in the reviewed VSIX without loading an IDE profile."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated")]
from check_receipt85_home import BRIDGE, EXTENSION
from scripts.ide.check_macos_progress import VSIX_PIN
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read

WIDTHS = (320, 390, 768, 1280)
SCENARIOS = (("assignment", True, False), ("classroom", True, True),
             ("assignment", False, True), ("classroom", False, False))
RENDER = """
const {renderLearningHome} = require(process.argv[1]);
const tools = JSON.parse(process.argv[2]);
const state = {authenticated:true, trusted:true, hasWorkspace:true, hasAssignmentFolder:true, sharedSession:true,
  serviceBaseUrl:"https://grade.example.test", serverConnection:"connected", discoveryEnabled:false,
  assignment:{id:"exercise",title:"실습 3 · 평균 계산하기",courseLabel:"프로그래밍 기초 · 예시 수업",
              deliveryMode:"bundle"}};
process.stdout.write(renderLearningHome(state, "synthetic", { tools }));
"""


def _render(stage, page, width, index, assignment=False, classroom=False):
    fixture = stage / f"home-{width}-{index}.html"
    body = subprocess.check_output(
        ["node", "-e", RENDER, stage / "learningHome.js", json.dumps(dict(assignment=assignment, classroom=classroom))],
        cwd=stage, env={"PATH": os.environ["PATH"], "NODE_PATH": str(EXTENSION / "node_modules")}, timeout=20)
    with fixture.open("xb") as stream:
        stream.write(body)
    page.goto(fixture.as_uri())
    page.wait_for_function("window.messages.some(m=>m.type==='learningReady')")
    actual = page.evaluate('[document.querySelector("#assignment-tools").open,document.querySelector("#classroom-tools").open]')
    assert actual == [assignment, classroom]


def exercise(stage, vsix):
    # Never evaluate an arbitrary supplied VSIX. Verify the very bytes being read.
    raw = _read(vsix, 8 << 20)
    if sha256(raw).hexdigest() != VSIX_PIN:
        raise ValueError("검토한 VSIX의 지문과 다릅니다.")
    with ZipFile(BytesIO(raw)) as files:
        modules = [i for i in files.infolist() if re.fullmatch(r"extension/out/[A-Za-z0-9_-]+[.]js", i.filename)]
        assert len(modules) == 80
        for module in modules:
            with (stage / Path(module.filename).name).open("xb") as stream:
                stream.write(files.read(module))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR", accept_downloads=False)
        context.add_init_script(BRIDGE)
        page = context.new_page()
        page.set_default_timeout(3000)
        errors = []
        page.on("pageerror", lambda _: errors.append("script"))
        page.on("request", lambda req: errors.append("request") if not req.url.startswith("file:") else None)
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=760))
            _render(stage, page, width, 0)
            assert page.locator("button[data-action=checkpointSave]:enabled").is_visible()
            for i, (name, assignment, classroom) in enumerate(SCENARIOS, 1):
                page.evaluate("window.messages=[]")
                page.locator(f"#{name}-tools > summary").click()
                page.wait_for_function("""([a,b]) => window.messages.some(m => m.type === 'learningTools' &&
                    m.nonce === 'synthetic' && m.assignment === a && m.classroom === b && Object.keys(m).length === 4)""",
                    arg=[assignment, classroom])
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                _render(stage, page, width, i, assignment, classroom)
                for action in ("connection", "checkpointRestore"):
                    target = f"#assignment-tools[open] button[data-action={action}]:enabled"
                    assert page.locator(target).is_visible() == assignment
        assert not errors
        browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vsix", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    args = cli.parse_args()
    if not __debug__:
        cli.error("검증문을 활성화한 Python을 사용하세요.")
    os.umask(0o077)
    with qa_run.attempt(args.output, ROOT.parent / "output") as (stage, log):
        exercise(stage, args.vsix)
        log.update(passed=True, synthetic=True, production_approved=False, offline=True, simulated_webview=True,
                   vsix_sha256=VSIX_PIN, disclosures=len(WIDTHS) * len(SCENARIOS), widths=WIDTHS,
                   temporary_file_bytes=sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()))
    print(json.dumps(log))


if __name__ == "__main__":
    main()
