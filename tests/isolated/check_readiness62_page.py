"""Check the emitted offline HTML with synthetic route states, never with classroom data."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_readiness62 as build
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read

# Import the packaged modules after comparing every byte with a clean build.
FIXTURES = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from scripts.portal_setup import diagnose, readiness_page, stability

def execute(command):
    if command == "status":
        if case == "stopped" and current == 2:
            return {"ok": True, "result": {"running": False}}
        return {"ok": True, "result": {"running": True, "http_server": "uvicorn-asgi",
                                       "processes": {"portal": 90001, "web": 90002}}}
    state = {scope: dict.fromkeys(diagnose.ROUTES, True) for scope in diagnose.AREAS}
    if case == "https" and current == 2:
        state["https"]["student_portal"] = False
    if case == "internal":
        state = {scope: dict.fromkeys(diagnose.ROUTES, False) for scope in diagnose.AREAS}
    return {"ok": all(all(scope.values()) for scope in state.values()), "result": state}

def progress(i):
    global current
    current = i

for case in ("stable", "stopped", "https", "internal"):
    row = stability.run(Path("."), {}, execute, sleep=lambda _: None, progress=progress)
    assert row["code"] == case
    row.update(release="R10.49.62 · 모의 화면", checked_at="2026-12-28T03:30:00+00:00",
               elapsed_ms=(row["failed_at"] or 3)*1250 + (1 if case in ("https","stopped") else 2 if case=="stable" else 0)*10000)
    with open(case+".html", "x", encoding="utf-8") as output:
        output.write(readiness_page.render(row))
"""


def inspect(work, output):
    errors, requests, layouts = [], [], 0
    images, sheets = {}, {}
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append(1))
        page.on("request", lambda r: requests.append(r.url) if not r.url.startswith("file:") else None)
        for case, failed in (("stable", 0), ("stopped", 0), ("https", 1), ("internal", 16)):
            page.goto((work / f"{case}.html").as_uri())
            assert page.locator("td.bad:not([colspan])").count() == failed
            assert page.locator("tbody").count() == (0 if case == "stopped" else 8)
            assert page.locator("li.good").count() == dict(stable=3, stopped=1, https=1, internal=0)[case]
            assert page.locator("script, img, link, form").count() == 0
            assert "모의 화면" in page.locator("header").inner_text()
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for width in (320, 375, 768, 1366):
                    page.set_viewport_size(dict(width=width, height=800))
                    assert page.evaluate("""() => {
                        const list=Array.from(document.querySelectorAll('li'), el=>el.getBoundingClientRect());
                        return new Set(list.map(r=>r.top)).size===1 &&
                          [...document.querySelectorAll('html,main,header,li,table,td,th,aside,p,footer')]
                            .every(el=>el.scrollWidth<=el.clientWidth+1)
                    }"""), (case, theme, width)
                    layouts += 1
                    if (case, theme, width) in (("stable","light",1366),("https","dark",375),("stopped","light",375)):
                        name = case + ".png"
                        raw = page.screenshot(full_page=True)
                        receive._write(output / name, raw)
                        assert _read(output / name, 1 << 20) == raw
                        images[name] = sha256(raw).hexdigest()
            raw = page.pdf(format="A4", prefer_css_page_size=True, print_background=True)
            sheets[case] = len(re.findall(rb"/Type\s*/Page\b", raw))
            assert sheets[case] == 1, (case, sheets[case])
        version = browser.version
        browser.close()
    assert not errors and not requests and layouts == 32
    return dict(browser=version, synthetic=True, external_requests=0, layouts=layouts, printed_pages=sheets,
                browser_errors=0, screenshot_sha256=images, themes=["light","dark"], widths=[320,375,768,1366])


def main():
    cli = ArgumentParser(allow_abbrev=False)
    for name in ("media", "tool", "output"):
        cli.add_argument("--" + name, required=True, type=_cli_path)
    args = cli.parse_args()
    if not __debug__:
        cli.error("Run without -O")
    checked = build.build(args.media, args.tool, check=True)
    with qa_run.attempt(args.output, args.media) as (work, report):
        copy = work / build.NAME
        data = _read(args.tool, build.LIMIT)
        assert sha256(data).hexdigest() == checked["sha256"]
        receive._write(copy, data)
        subprocess.run([sys.executable, "-ISB", "-c", FIXTURES, copy], check=True, cwd=work, timeout=30)
        report.update(inspect(work, args.output))
        assert checked == build.build(args.media, args.tool, check=True)
        report.update(tool_sha256=checked["sha256"], temporary_file_bytes=sum(p.stat().st_size for p in work.iterdir()),
                      passed=True, production_approved=False)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
