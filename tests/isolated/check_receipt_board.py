"""Check the packaged .62 operations UI in offline Chrome using synthetic HTTP counters."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_ide_update as update
from scripts.institution_receiving import receive
from scripts.maintenance.qa_run import attempt
from scripts.portal_followup import first_party
from scripts.portal_update import receipt_release as spec
from scripts.qa_files import _cli_path, _read, _require


def packaged_modules(media, work):
    wheels = []
    for _, data in update._archives(media, spec):
        wheel = update._read(data, first_party.WHEEL)
        wheels.append(sha256(wheel).hexdigest())
    _require(wheels == [spec.WHEEL, spec.WHEEL], "Different packaged servers")
    # Use the reviewed wheel and never fall back to the checkout's Python package.
    with ZipFile(BytesIO(wheel)) as archive:
        for item in archive.infolist():
            if not item.filename.startswith("autograde/"):
                continue
            dest = work / item.filename
            _require(dest.is_relative_to(work) and ".." not in dest.parts and not item.is_dir(), "Unexpected wheel path")
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            receive._write(dest, archive.read(item))
    sys.path[:0] = [str(work), str(HERE)]
    import autograde
    _require(Path(autograde.__file__).parent == work / "autograde", "Use a new process")
    import check_backup_readiness_ui as ui
    from autograde import operations, operations_web, platform_http
    for module in (operations, operations_web, platform_http, ui.InstructorWeb):
        imported = sys.modules[module.__module__] if isinstance(module, type) else module
        _require(Path(imported.__file__).parent == work / "autograde", "Wrong runtime")
    return ui, operations._http_overview, platform_http.HTTPActivity


def states(ui, overview, activity):
    web = ui.instructor()
    ui.observed(web, "current")
    state = web.operations.snapshot()
    app, api = activity(32, 32), activity(32, 32)
    for _ in range(32):
        api.finish(.1, False, False)
    answers = []

    def publish():
        state["http"] = overview(lambda: dict(transport="uvicorn-asgi", web=app.snapshot(), api=api.snapshot()))
        title, content = ui.operations_web.request(web, "GET", ui.PATH, {}, {"csrf": "synthetic"})
        html = ui.InstructorWeb._page(web, title, content, current_path=ui.PATH).body
        status = ui.operations_web.request(web, "GET", ui.PATH + "/status", {}, {}).body
        assert all(token not in str(html) and token not in str(status) for token in ui.SENSITIVE)
        answers.append((html, json.loads(status)))

    publish()
    for key, total in (("waited", 12), ("expired", 2), ("full", 1), ("busy", 3)):
        for _ in range(total):
            app.submission_event(key)
    app.admission(active=2, waiting=1, rejected=3)
    for i in range(80):
        app.finish(2.5 if i < 8 else .1, False, False)
    publish()
    app.submission_event("busy")
    app.finish(.1, False, False)
    publish()
    return answers


def browser(ui, samples, out):
    errors, calls, pictures = [], [], {}
    base = ui.ORIGIN + ui.PATH
    step = 0
    widths = (320, 375, 640, 768, 900, 1024, 1366)
    with sync_playwright() as p, p.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        ctx = chrome.new_context(offline=True, locale="ko-KR", service_workers="block")

        def serve(route):
            req = route.request
            if req.method == "GET" and req.url == base:
                return route.fulfill(body=samples[0][0], content_type="text/html; charset=utf-8")
            if req.method == "GET" and req.url == base + "/status":
                calls.append(step)
                return route.fulfill(json=samples[step][1])
            errors.append("unexpected request")
            route.abort()

        ctx.route("**/*", serve)
        ctx.add_init_script("Object.defineProperty(navigator,'onLine',{value:true})")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("websocket", lambda _: errors.append("socket"))
        page.set_default_timeout(5000)
        page.goto(base)
        panel = page.locator("[data-ops-submissions]")
        controls = page.locator("[data-ops-reload]")
        expect(panel).to_be_hidden()
        expect(controls).to_be_visible()
        for step in (1, 2):
            controls.click()
            expect(panel.locator("dd")).to_have_text(["12건", "2건", "1건", f"{step + 2}건"])
        expect(panel.locator("dt")).to_have_text(["대기한 요청", "그중 대기 시간 초과", "대기열이 가득 차 거절", "처리 중 503 응답"])
        for width in widths:
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                page.set_viewport_size(dict(width=width, height=880))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, theme)
                assert panel.locator("dt,dd,p").evaluate_all(
                    "els=>els.every(el=>el.scrollWidth <= el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth)")
                if (width, theme) in ((375, "dark"), (1366, "light")):
                    name = f"requests-{width}.png"
                    raw = page.locator("[data-ops-http]").screenshot(animations="disabled")
                    receive._write(out / name, raw)
                    assert _read(out / name, 1 << 20) == raw
                    pictures[name] = sha256(raw).hexdigest()
        step = 0
        controls.click()
        expect(panel).to_be_hidden()
        expect(panel.locator("dd")).to_have_count(0)
        expect(page.locator("[data-ops-http]")).to_be_visible()
        assert not errors and calls[:2] == [1, 2] and calls[-1] == 0
        ctx.close()
        return dict(images=pictures, chrome=chrome.version, widths=widths, themes=["light", "dark"],
                    views=len(widths)*2, errors=0, external_requests=0, refreshed=True, empty_hidden=True)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    args = cli.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
             and os.getuid() == os.geteuid() != 0, "Use python3.12 -IB")
    with attempt(args.output, args.media) as (work, report):
        ui, overview, activity = packaged_modules(args.media, work)
        samples = states(ui, overview, activity)
        summary = browser(ui, samples, args.output)
        size = sum(p.stat().st_size for p in work.rglob("*") if p.is_file() and not p.is_symlink())
        report.update(summary, release=spec.VERSION, wheel_sha256=spec.WHEEL, synthetic_counters=True,
                      passed=True, production_approved=False, temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    os.umask(0o077)
    main()
