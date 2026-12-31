"""Exercise the real learning-home HTML with an offline, synthetic VS Code message sink."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read

EXTENSION = ROOT / "extensions/vscode"
WIDTHS = (320, 390, 420, 421, 768, 1024)
THEMES = {
    "light": ("#ffffff", "#242424", "#515151", "#d0d0d0", "#005fb8", "#e5e5e5"),
    "dark": ("#1f1f1f", "#cccccc", "#b6b6b6", "#454545", "#0072c6", "#3a3d41"),
}
FIXTURES = """
const {renderLearningHome} = require(process.argv[1]);
const receipt = {id:"OLD_RECEIPT", state:"published", score:95, maxScore:100,
  previousBest:{submissionId:"OLDER_RECEIPT",receivedAt:"2026-12-01T14:10:00Z",score:92,maxScore:100}};
const render = (receiptCheck, latestSubmission, folder=true) => renderLearningHome({
  authenticated:true, trusted:true, hasWorkspace:true, hasAssignmentFolder:folder, sharedSession:true,
  serviceBaseUrl:"https://grade.example.test", serverConnection:"connected", discoveryEnabled:false,
  assignment:{id:"exercise",title:"실습 3 · 평균 계산하기",courseLabel:"프로그래밍 기초 · 예시 수업",
    deliveryMode:"bundle",receiptCheck,latestSubmission}
}, "synthetic");
const result = state => render(undefined, {id:"NEW_RECEIPT", state, score:0, maxScore:100});
process.stdout.write(JSON.stringify({
  sending:render("sending", receipt), first:render("sending", undefined),
  uncertain:render("uncertain", receipt), first_check:render("uncertain", undefined),
  no_folder:render("uncertain", receipt, false), infra_failed:result("infra_failed"),
  assessment_failed:result("assessment_failed"), published:result("published")
}));
"""

# Only the standard theme variables and VS Code bridge are simulated. The page
# script, CSP, markup, routing and styles come directly from the new compilation.
BRIDGE = """
window.messages = [];
window.acquireVsCodeApi = () => ({ postMessage: m => window.messages.push(m) });
"""
THEME = """
([bg,fg,detail,border,primary,secondary]) => {
  const values = {"editor-background":bg,foreground:fg,descriptionForeground:detail,"widget-border":border,
    focusBorder:primary,"button-background":primary,"button-foreground":"#ffffff",
    "button-secondaryBackground":secondary,"button-secondaryForeground":fg,
    "font-family":"system-ui,sans-serif","font-size":"14px"};
  for (const [name,value] of Object.entries(values))
    document.documentElement.style.setProperty("--vscode-"+name,value);
}
"""
MEASURE = """
() => {
  const area = document.querySelector('.next').getBoundingClientRect();
  const buttons = Array.from(document.querySelectorAll('.next button'),e=>e.getBoundingClientRect());
  const fits = buttons.every((a,i)=> a.left>=area.left && a.right<=area.right && a.height>=32 &&
      buttons.slice(i+1).every(b=>a.right<=b.left || a.bottom<=b.top));
  const readable = [...document.querySelectorAll('.next, .next *, .context, .context *, .result, .result *')]
    .every(el=>el.clientWidth>=el.scrollWidth-1 && el.clientHeight>=el.scrollHeight-1);
  return {bottom:Math.ceil(area.bottom),fits,readable,overflow:document.documentElement.scrollWidth>innerWidth};
}
"""
# Some custom themes omit hover colors. Check the actual foreground / fill
# while hovered too, not only the button's dimensions.
CONTRAST = """
el => {
  const style = getComputedStyle(el), colors = [style.backgroundColor, style.color];
  const lum = colors.map(raw => {
    const rgb = raw.match(/[0-9.]+/g).map(Number);
    if ((rgb[3] ?? 1) !== 1) throw Error('No opaque button fill');
    return rgb.slice(0,3).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4)
      .reduce((total,x,i)=>total+x*[.2126,.7152,.0722][i],0);
  });
  return (Math.max(...lum)+.05)/(Math.min(...lum)+.05);
}
"""


def exercise(work, output):
    src = EXTENSION / "src/learningHome.ts"
    fingerprint = sha256(_read(src, 128 << 10)).hexdigest()
    out = work / "out"
    subprocess.run([EXTENSION / "node_modules/.bin/tsc", "--outDir", out, "--sourceMap", "false"],
                   check=True, cwd=EXTENSION, timeout=120)
    compiled = out / "learningHome.js"
    fixtures = json.loads(subprocess.check_output(["node", "-e", FIXTURES, compiled], timeout=20, cwd=EXTENSION))
    assert len(fixtures) == 8
    failures, requests, shots = [], [], {}
    layouts = checks = 0
    minimum = 21.0
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR", accept_downloads=False)
        context.add_init_script(BRIDGE)
        page = context.new_page()
        page.set_default_timeout(3000)
        page.on("pageerror", lambda _: failures.append(1))
        page.on("console", lambda message: failures.append(1) if message.type == "error" else None)
        page.on("request", lambda req: requests.append(1) if req.url != url else None)
        for name, html in fixtures.items():
            path = work / (name + ".html")
            receive._write(path, html.encode("utf-8"))
            url = path.as_uri()
            page.goto(url)
            assert page.evaluate("window.messages") == [dict(type="learningReady", nonce="synthetic")]
            assert "OLD_RECEIPT" not in html and "OLDER_RECEIPT" not in html and "공개 기록 없음" not in html
            assert ("/ 100점" in html) == (name == "published")
            assert page.locator('[data-action="history"]').count() == 1
            sending = name in ("sending", "first")
            uncertain = name in ("uncertain", "first_check", "no_folder")
            if sending or uncertain:
                assert not page.locator(".scores,.result").count()
                assert page.locator("#next-action").inner_text() == ("답안 전송 중" if sending else "접수 확인 필요")
            if sending:
                assert not page.locator('[data-action="result"],[data-action="submit"]').count()
            if uncertain:
                labels = ["접수 여부 확인"] + ([] if name == "no_folder" else ["다시 제출 검토"])
                assert page.locator(".next button").all_inner_texts() == labels
                assert page.locator(".next button.primary").inner_text() == labels[0]
            if name.endswith("_failed"):
                assert "접수번호를 교수자에게" in page.locator(".next").inner_text()
                assert not page.locator('.next [data-action="submit"]').count()
            if name == "published":
                assert page.locator(".scores dd").inner_text() == "0 / 100점"
            for theme, colors in THEMES.items():
                page.emulate_media(color_scheme=theme)
                page.evaluate(THEME, colors)
                for width in WIDTHS:
                    page.set_viewport_size(dict(width=width, height=1000))
                    metrics = page.evaluate(MEASURE)
                    assert metrics["fits"] and metrics["readable"] and not metrics["overflow"], (name, width, metrics)
                    layouts += 1
                    if uncertain:
                        button = page.locator(".next").get_by_role("button", name="접수 여부 확인", exact=True)
                        page.evaluate("window.messages.length = 0")
                        targets = page.locator(".next button")
                        for item in targets.all():
                            minimum = min(minimum, item.evaluate(CONTRAST))
                            item.hover()
                            minimum = min(minimum, item.evaluate(CONTRAST))
                            assert minimum >= 4.5
                        button.click()
                        page.mouse.move(0, 0)
                        assert page.evaluate("window.messages") == [dict(type="learningAction", nonce="synthetic",
                                                                         action="result")]
                        checks += 1
                    if (name, theme, width) in (("uncertain", "dark", 390), ("uncertain", "light", 1024),
                                                ("sending", "light", 390)):
                        image = page.screenshot(clip=dict(x=0, y=0, width=width, height=metrics["bottom"] + 8))
                        key = f"{name}-{theme}.png"
                        receive._write(output / key, image)
                        assert _read(output / key, 512 << 10) == image
                        shots[key] = sha256(image).hexdigest()
        version = browser.version
        context.close()
        browser.close()
    assert layouts == 96 and checks == 36 and not failures and not requests and len(shots) == 3
    assert fingerprint == sha256(_read(src, 128 << 10)).hexdigest()
    return dict(synthetic=True, simulated_webview=True, offline=True, errors=0, external_requests=0,
                version=version, scenarios=list(fixtures), themes=list(THEMES), widths=WIDTHS, layouts=layouts,
                minimum_receipt_button_contrast=round(minimum, 3), lookup_messages=checks, learning_home_sha256=fingerprint, images=shots,
                scratch_bytes=sum(p.stat().st_size for p in work.rglob("*") if p.is_file()),
                passed=True, production_approved=False)


def main():
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--output", type=_cli_path, required=True, help="New private output directory")
    args = cli.parse_args()
    if not __debug__:
        cli.error("Run without -O")
    with qa_run.attempt(args.output, ROOT.parent / "output") as (work, result):
        result.update(exercise(work, args.output))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
