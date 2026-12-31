"""Offline operator panel with a real report save, missing proof and fresh backup."""
from argparse import ArgumentParser
from datetime import timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright
from pytest import MonkeyPatch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE),str(ROOT / "tests/unit"),str(ROOT / "tests/integration"),str(ROOT)]
import check_backup_readiness_ui as view
import test_restore_lab_reports as saved
from autograde import backup_health
from autograde.operations import OperationsService


def recordings():
    with TemporaryDirectory() as temp, MonkeyPatch.context() as patch:
        path = Path(temp).resolve()
        original = saved._publish.__wrapped__(path, patch)
        publish = saved.publish.__wrapped__(original,path)
        classroom = saved.classroom.__wrapped__(publish, SimpleNamespace())
        lab = saved.lab.__wrapped__(saved.room.__wrapped__(classroom),path)
        paths = lab.admin.paths
        service = OperationsService(paths,read_only_seats=True)
        site = view.instructor()
        lab.backup()
        report = saved.draft(lab, "secret trial report")

        def response(code):
            record = service.snapshot(force=True)["backup"]
            assert record["coverage"] == code and record["submission_delta"]["receipts"] == 0
            record["last_success_at"] = (view.NOW - timedelta(seconds=15)).isoformat()
            html, data, board = view.observed(site, code, backup=record)
            raw = str(html) + json.dumps([data,board],ensure_ascii=False)
            for private in (str(path),"990001","secret trial report","private marker",report["commit"],"report_stamp"):
                assert private not in raw
            if code != "current":
                assert "[backup."+code+"]" in raw
            return html, data, board

        result = {"changed": response("report_changed")}
        marker = backup_health.read_marker(paths.root)
        marker.pop("report_stamp")
        (paths.root / ".operations/backup-status.json").write_text(json.dumps(marker))
        result["unknown"] = response("report_unknown")
        lab.backup()
        result["same"] = response("current")
        saved.configure(lab,enabled=False)
        result["disabled"] = response("report_changed")
    assert not path.exists()
    return result


def examine(browser, samples, shots, width, theme):
    stage = "changed"
    errors = []
    context = browser.new_context(offline=True,locale="ko-KR",service_workers="block",color_scheme=theme,
                                  viewport={"width":width,"height":980})
    try:
        def route(event):
            content = samples[stage]
            url = event.request.url
            base = view.ORIGIN + view.PATH
            if url == base:
                return event.fulfill(body=content[0], content_type="text/html; charset=utf-8")
            if url == base + "/readiness/status":
                return event.fulfill(json=content[1])
            if url == base + "/status":
                return event.fulfill(json=content[2])
            if url == base + "/seats/status":
                return event.fulfill(json=dict(schema="autograde-seats-status-v1", available=True, seats=[],
                                               observed_at=view.NOW.isoformat()))
            errors.append("unexpected request")
            event.abort()

        context.route("**/*",route)
        context.add_init_script("Object.defineProperty(navigator,'onLine',{value:true})")
        page = context.new_page()
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.goto(view.ORIGIN + view.PATH)
        menu = view.navigation(page)
        page.locator("[data-readiness-jump=backup]").press("Enter")
        card = page.locator("[data-readiness-card=backup]")
        alerts = page.locator(".operations-alerts li")
        detail = card.locator("summary")
        health = page.locator("#operations-health")
        for stage, label in (("changed","변경 있음"), ("unknown","비교 불가"), ("same","변경 없음"), ("disabled","변경 있음")):
            if stage != "changed":
                page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(alerts).to_have_count(0 if stage=="same" else 1)
            if stage != "same":
                expect(alerts).to_contain_text("실습 보고서")
                expect(card.locator("[data-readiness-actions]")).to_contain_text("새 백업")
            for section in (card, health):
                expect(section).to_contain_text("백업 이후 실습 보고서 양식·저장 이력 · "+label)
                expect(section).to_contain_text("접수 0건")
            expect(detail).to_be_focused()
            assert view.navigation(page)==menu
            view.geometry(page,width)
            if shots and stage=="changed" and (width,theme) in ((1366,"light"),(375,"dark")):
                card.screenshot(path=shots / f"backup-{width}.png",animations="disabled")
        assert not errors,errors
    finally:
        context.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screens",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    samples = recordings()
    if args.screens:
        args.screens.mkdir(mode=0o700)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for theme in ("light","dark"):
                for width in view.WIDTHS:
                    examine(browser,samples,args.screens,width,theme)
        finally:
            browser.close()
    print(json.dumps(dict(widths=view.WIDTHS, themes=["light","dark"], stages=list(samples),
                          real_report=True, real_backup=True, offline=True, synthetic=True,
                          private_folder_removed=True, production_approved=False),indent=2))
