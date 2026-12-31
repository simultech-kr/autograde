"""Reassemble and check a minimal archived .62 synthetic diagnosis on the Mac, offline."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_classroom62 as room, build_station_diagnose as build, web_trial_report as report
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read
from scripts.station_diagnose import write

WIDTHS = [320, 390, 768, 1366]
THEMES = ["light", "dark"]


def preview(work, output, row):
    modes = {
        "passed": row,
        "signal": dict(row, ok=False, code="web_signal", stage="rehearsal",
                       runs=[row["runs"][0], dict(phase="restored", result="signal", value=11, stop_requested=False)]),
        "incomplete": dict(row, ok=False, code="incomplete", stage="diagnosis", runs=row["runs"][:1]),
        "missing": dict(row, ok=False, code="needs_grader", stage="preflight", node_version=None, runs=[]),
    }
    errors, requests, layouts, images, sheets = [], [], 0, {}, {}
    with sync_playwright() as api:
        chrome = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = chrome.new_context(offline=True)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append(1))
        page.on("request", lambda r: requests.append(1) if not r.url.startswith("file:") else None)
        for name, model in modes.items():
            file = work / "trial/INDEX.html" if name == "passed" else work / f"{name}.html"
            if not model["ok"]:
                write(file, report.render(model, build.HINTS))
            page.goto(file.as_uri())
            assert page.locator("dt").all_text_contents() == list(report.PHASES.values())
            assert page.get_by_role("link").count() == int(model["ok"])
            if model["ok"]:
                assert page.locator("b").all_text_contents() == ["60점", "100점"]
            else:
                assert "점검이 필요합니다" in page.title() and "60점" not in page.locator("body").inner_text()
            if name == "signal":
                assert "신호 11" in page.locator("dd").last.inner_text()
            for width in WIDTHS:
                page.set_viewport_size(dict(width=width, height=840))
                for theme in THEMES:
                    page.emulate_media(color_scheme=theme)
                    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
                        [...document.querySelectorAll('dd,dt,h1,h2,a,p,footer')].every(e => {
                            const r = e.getBoundingClientRect()
                            return r.width > 0 && r.left >= 0 && r.right <= innerWidth && r.height > 0
                        })""")
                    layouts += 1
                    if (name, width, theme) in (("passed", 768, "light"), ("signal", 390, "dark")):
                        raw = page.screenshot(full_page=True)
                        write(output / f"{name}.png", raw)
                        images[name] = sha256(raw).hexdigest()
            pdf = page.pdf(format="A4")
            sheets[name] = len(re.findall(rb"/Type\s*/Page\b", pdf))
            assert sheets[name] == 1
            if model["ok"]:
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement.tagName") == "A"
                page.keyboard.press("Enter")
                page.wait_for_url((work / "trial/rehearsal/RESULT.html").as_uri(), timeout=5000)
        chrome.close()
        assert not requests and not errors
        return dict(browser=chrome.version, layouts=layouts, widths=WIDTHS, themes=THEMES, screenshot_sha256=images,
                    pdf_sheets=sheets, browser_errors=0, external_requests=0, simulated_failures=list(modes)[1:])


def check(args):
    tool = build.bundle()
    assert _read(args.tool, 65536) == tool
    media = args.media
    station = media / "Autograde-Station-R10.49.62/arm64/Autograde-Station-R10.49.62-ubuntu-arm64.pyz"
    with qa_run.attempt(args.output, media) as (work, record):
        program = work / build.NAME
        write(program, tool)
        room.build(media, work / "kit", "ubuntu-arm64", "standard")
        server = work / "kit" / room.filename("ubuntu-arm64", "standard")
        folder = work / "trial"
        (folder / "rehearsal").mkdir(parents=True)
        for file in ("receipt.json", "verified.json", "RESULT.html", "summary.json"):
            part = Path("rehearsal") / file
            write(folder / part, _read(args.result / part, 1 << 20))
        row = json.loads(_read(args.result / "diagnosis.json", 8192))
        report_file = folder / "diagnosis.json"
        write(report_file, report.encode(row))
        write(folder / "INDEX.html", report.render(row, build.HINTS))

        def recheck(positive):
            run = subprocess.run([sys.executable, "-ISB", program, "--station", station, "--server", server,
                                  "--recheck", folder, "--json"], capture_output=True, timeout=45)
            assert run.returncode == (0 if positive else 1) and not run.stderr
            body = json.loads(run.stdout)
            if positive:
                assert body == row and body["ok"] and not body["production_approved"]
            else:
                assert body["code"] == "receipt" and not body["ok"] and not body["scores"]

        recheck(True)
        record.update(preview(work, args.output, row))
        for part, raw in [
            ("diagnosis.json", report.encode(dict(row, scores=[60, 100, 100]))),
            ("diagnosis.json", report.encode(dict(row, runs=row["runs"][:1]))),
            ("diagnosis.json", report.encode(dict(row, production_approved=True))),
            ("INDEX.html", b"changed"), ("rehearsal/receipt.json", b"{}"),
        ]:
            file = folder / part
            saved = _read(file, 1 << 20)
            file.write_bytes(raw)
            recheck(False)
            assert _read(file, 1 << 20) == raw
            file.write_bytes(saved)
        # A different, independently valid receipt for the same build must not be mixed in.
        other = ROOT / "docs/testing/assets/station80-arm/standard"
        assert sha256(_read(other / "receipt.json", 1 << 20)).hexdigest() != row["receipt_sha256"]
        prior = work / "prior"
        (folder / "rehearsal").rename(prior)
        (folder / "rehearsal").mkdir()
        for file in ("receipt.json", "verified.json", "RESULT.html", "summary.json"):
            write(folder / "rehearsal" / file, _read(other / file, 1 << 20))
        check = subprocess.run([sys.executable, "-ISB", station, "--verify-result", folder / "rehearsal",
                                "--json"], capture_output=True, check=True, timeout=45)
        assert json.loads(check.stdout)["code"] == "rechecked"
        recheck(False)
        (folder / "rehearsal").rename(work / "alternate")
        prior.rename(folder / "rehearsal")
        recheck(True)
        assert _read(args.tool, 65536) == tool == build.bundle()
        for key, pin in record["screenshot_sha256"].items():
            assert sha256(_read(args.output / f"{key}.png", 1 << 20)).hexdigest() == pin
        record.update(temporary_file_bytes=sum(s.st_size for path in work.rglob("*")
                                               if stat.S_ISREG((s := path.lstat()).st_mode)),
                      rejected_changes=6, mixed_receipt_rejected=True, tool_sha256=sha256(tool).hexdigest(),
                      passed=True, production_approved=False, synthetic=True)
    return json.loads(_read(args.output / "summary.json", 4096))


if __name__ == "__main__":
    if not __debug__ or os.getuid() == 0:
        raise SystemExit("Use an unprivileged Python without optimization.")
    parser = ArgumentParser()
    for argument in ("media", "tool", "result", "output"):
        parser.add_argument("--" + argument, required=True, type=_cli_path)
    print(json.dumps(check(parser.parse_args()), sort_keys=True))
