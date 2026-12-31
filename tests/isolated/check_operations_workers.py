"""Offline Chrome smoke test for the operator's submission pool and service counts.

Run with Python, this file and a new screenshot directory. No installed server,
credentials, Docker daemon or network access are needed.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from autograde import operations_readiness, operations_web
from autograde.instructor_web import InstructorWeb


PATH = "/instructor/operations"
URL = "https://portal.example" + PATH
WIDTHS = (1366, 375, 320)
THEMES = ("light", "dark")
CASES = {
    "four": (4, 4, 2),
    "eight": (8, 8, 2),
    "degraded": (7, 8, 1),
    "legacy": (None, None, 2),
}


def render(live, configured, healthy):
    now = datetime(2026, 12, 17, 1, 30, tzinfo=timezone.utc)
    report = dict(
        observed_at=now.isoformat(), seats=[], runtime="not-configured",
        workers=dict(registered=2, healthy=healthy), alerts=["workers_unavailable"] if healthy < 2 else [],
        backup=dict(status="verified", last_success_at=now.isoformat(), age_seconds=0),
        storage=dict(free_bytes=40 * 1024**3),
        grading=dict(queued=0, running=1, oldest_running_seconds=12, received_24h=120, failed_24h=0, graded_unpublished_24h=0,
                     receipt_to_graded_24h=dict(samples=119, mean_seconds=15, p95_seconds=32,
                                               limit=500, unavailable=0)))
    if configured is not None:
        report["submission_pool"] = dict(configured=configured, live=live)
    if configured == 8:
        report["grading_slots"] = dict(limit=4, in_use=4, waiting=3)
    check = operations_readiness.ClassroomReadiness(
        public_api_url="https://api.example", public_web_url="https://portal.example",
        now=lambda: now, grading_runtime="docker",
        probe=lambda *a, **kw: dict(state="ok", code="ok", http_status=200))
    validation = SimpleNamespace(healthy=True, grading_runtime="docker", python_enabled=True,
                                 runner_image="example/python@sha256:" + "a" * 64)
    check.register_validation_worker(validation, runner_image=validation.runner_image)
    # Both service groups are present. Only submission threads count toward capacity.
    with patch.object(operations_readiness, "check_grading_engine", return_value=dict(code="ok", summary="Docker 정상")), \
            patch.object(operations_readiness, "check_instructor_image", return_value=dict(code="ok", summary="검증 이미지 정상")):
        check._run()
    report["readiness"] = check.snapshot(report)
    web = SimpleNamespace(
        principal=SimpleNamespace(role="admin", username="demo", display_name="시연 관리자", read_only=False),
        identities=SimpleNamespace(browser_auth=True), assignments=SimpleNamespace(grading_runtime="docker"),
        courses=SimpleNamespace(list_courses=lambda: []), operations=SimpleNamespace(snapshot=lambda: report))
    title, body = operations_web.request(web, "GET", PATH, {}, {"csrf": "synthetic"})
    return InstructorWeb._page(web, title, body, current_path=PATH).body


def check_page(page, label, theme, width, shots):
    live, configured, healthy = CASES[label]
    bad = healthy < 2
    worker = page.locator('[data-readiness-card="workers"]')
    status = page.locator("#operations-health")
    # The instructor menu collapses on mobile, but the current page must remain marked.
    expect(page.locator('a[aria-current="page"][href="/instructor/operations"]')).to_have_count(1)
    expect(page.locator("[data-readiness-panel]")).to_have_attribute("data-readiness-state", "attention" if bad else "ready")
    expect(worker).to_have_attribute("data-readiness-state", "error" if bad else "ok")
    expect(worker.locator("[data-readiness-badge]")).to_have_text("문제 확인" if bad else "정상")
    cells = status.locator("dl > div")
    pool = cells.filter(has=page.locator("dt", has_text="제출물 채점 작업자")).locator("dd")
    services = cells.filter(has=page.locator("dt", has_text="정상 서비스")).locator("dd")
    expect(pool).to_be_visible()
    expect(services).to_be_visible()
    expect(pool).to_have_text(f"{live} / {configured}" if configured else "미확인")
    expect(services).to_have_text(f"{healthy} / 2")
    slots = cells.filter(has=page.locator("dt", has_text="동시 채점 (사용 중 / 상한)")).locator("dd")
    waiting = cells.filter(has=page.locator("dt", has_text="동시 채점 실행 대기")).locator("dd")
    if configured == 8:
        expect(slots).to_have_text("4 / 4")
        expect(waiting).to_have_text("3건")
    else:
        expect(slots).to_have_count(0)
        expect(waiting).to_have_count(0)
    summary = worker.locator("[data-readiness-summary]")
    expect(summary).to_be_visible()
    expect(summary).to_have_text(f"제출물 채점 작업자 {live} / {configured}개 가동" if configured else "정상 서비스 2 / 2")
    worker.locator("summary").press("Enter")
    details = worker.locator("[data-readiness-details]")
    expect(details).to_be_visible()
    if configured == 8:
        expect(details).to_contain_text("동시 채점 상한 4건 · 사용 중 4건 · 실행 대기 3건")
    if configured:
        expect(details).to_contain_text(f"정상 서비스 {healthy} / 2")
        expect(details).to_contain_text("과제 검증 서비스")
    else:
        expect(details).to_contain_text("제출물 채점 작업자 수를 확인할 수 없습니다.")
    if bad:
        expect(worker.locator("[data-readiness-actions]")).to_be_visible()
        expect(worker.locator("[data-readiness-actions]")).to_contain_text("채점 대기")
        expect(page.locator('.operations-alerts a[href="#operations-health"]')).to_be_visible()
    else:
        expect(worker.locator("[data-readiness-actions] li")).to_have_count(0)
    # Also catch clipped details when an ancestor hides horizontal overflow.
    overflow = page.evaluate("""() => {
      const selector = '[data-readiness-card="workers"], #operations-health';
      const nodes = [document.documentElement, ...document.querySelectorAll(
        selector + ', :is(' + selector + ') *')];
      return nodes.filter(e => e.clientWidth && e.scrollWidth > e.clientWidth + 1)
                  .map(e => [e.tagName, e.className, e.scrollWidth, e.clientWidth]);
    }""")
    assert not overflow, (label, theme, width, overflow)
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
    if label in ("eight", "degraded") and (width == 1366 or theme == "dark"):
        for name, region in (("workers", worker), ("health", status)):
            region.screenshot(path=shots / f"{label}-{theme}-{width}-{name}.png", animations="disabled")


def run(shots):
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    documents = {key: render(*case) for key, case in CASES.items()}
    shots.mkdir(mode=0o700, parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        for theme in THEMES:
            page = browser.new_page(offline=True, color_scheme=theme, service_workers="block", locale="ko-KR")
            page.on("pageerror", lambda error: errors.append(str(error)))
            for label, document in documents.items():
                page.route(URL, lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=document))
                page.goto(URL)
                for width in WIDTHS:
                    page.set_viewport_size(dict(width=width, height=900))
                    check_page(page, label, theme, width, shots)
                    page.locator('[data-readiness-card="workers"] summary').press("Enter")
                page.unroute(URL)
                assert not errors, (theme, label, errors)
            page.close()
        return dict(passed=True, synthetic=True, offline=True, chrome=browser.version,
                    cases=list(CASES), widths=WIDTHS, themes=THEMES, views=len(CASES) * len(WIDTHS) * len(THEMES))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: check_operations_workers.py NEW_SCREENSHOT_DIRECTORY")
    print(json.dumps(run(Path(sys.argv[1]))))
