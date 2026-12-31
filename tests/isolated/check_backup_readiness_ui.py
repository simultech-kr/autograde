"""Offline Chrome test for stale course-closure coverage on the full admin screen.

Uses the real readiness calculation, HTML and JSON endpoints. The external
probe replies and operational observations are synthetic, with no live server.
"""
from datetime import datetime, timedelta, timezone
from itertools import product
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from autograde import operations_web
from autograde.instructor_web import InstructorWeb
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness


PATH = "/instructor/operations"
ORIGIN = "https://portal.example"
NOW = datetime(2026, 12, 27, 1, 0, tzinfo=timezone.utc)
WIDTHS = (1366, 1101, 1100, 901, 900, 768, 375, 320)
MENU = ["/instructor", "/instructor/admin", PATH]
SENSITIVE = ("never-disclose.example", "/private/qa51", "unlisted-key", "a" * 64)
CLOSURE = re.compile(r"보관·삭제|파기 이력")


def instructor(now=NOW):
    service = ClassroomReadiness(
        now=lambda: now, clock=lambda: 1000., public_web_url=ORIGIN, public_api_url="https://api.example",
        probe=lambda *_args, **_kwargs: dict(state="ok", code="ok", http_status=200),
        portal_probe=lambda *_args: dict.fromkeys(CHECKS, "ok"))
    # All I/O adapters are replaced above. Finish a check before rendering.
    service._run()
    courses = [dict(course_key=f"class-{x}", status="active", code="LAB101", name="실습 수업",
                    section=x, year=2026, semester="2") for x in ("01", "02")]
    return SimpleNamespace(
        principal=SimpleNamespace(role="admin", username="demo", display_name="수업 관리자",
                                  allows=lambda _: True, read_only=False),
        identities=SimpleNamespace(browser_auth=True), assignments=SimpleNamespace(grading_runtime="docker"),
        courses=SimpleNamespace(list_courses=lambda: courses), operations=SimpleNamespace(readiness=service))


def observed(web, coverage, *, database=True, delta=None, backup=None):
    alerts = [] if coverage == "current" else ["backup_attention"]
    if not database:
        alerts.append("database_unavailable")
    recent = (NOW - timedelta(seconds=30)).isoformat()
    report = dict(
        schema="autograde-operations-v1", observed_at=NOW.isoformat(), seats=[], runtime="not-configured", alerts=alerts,
        workers=dict(registered=2, healthy=2), submission_pool=dict(configured=4, live=4),
        backup=dict(status="verified", last_success_at=recent, age_seconds=30, coverage=coverage,
                    path=SENSITIVE[1], key=SENSITIVE[2], sha256=SENSITIVE[3], endpoint=SENSITIVE[0]),
        storage=dict(free_bytes=40 * 1024**3, total_bytes=100 * 1024**3, free_percent=40.0),
        database="readable" if database else "unavailable",
        grading=dict(queued=0, running=0, received_24h=24, failed_24h=0, graded_unpublished_24h=0,
                     oldest_wait_seconds=None,
                     receipt_to_graded_24h=dict(samples=24, mean_seconds=15, p95_seconds=32, limit=500,
                                               unavailable=0)) if database else None)
    if delta is not None:
        report["backup"]["submission_delta"] = delta
    if backup is not None:
        report["backup"].update(backup)
    report["readiness"] = web.operations.readiness.snapshot(report)
    web.operations.snapshot = lambda: report
    title, contents = operations_web.request(web, "GET", PATH, {}, {"csrf": "synthetic"})
    page = InstructorWeb._page(web, title, contents, current_path=PATH).body
    status = operations_web.request(web, "GET", PATH + "/readiness/status", {}, {}).body
    assert all(marker not in str(page) and marker not in str(status) for marker in SENSITIVE)
    payload = json.loads(status)
    assert payload["state"] == ("attention" if alerts else "ready"), payload
    issues = [card["id"] for card in payload["checks"] if card["state"] != "ok"]
    assert set(issues) == ({"backup"} if coverage != "current" else set()) | (set() if database else {"workers"})
    board = json.loads(operations_web.request(web, "GET", PATH + "/status", {}, {}).body)
    assert all(marker not in str(board) for marker in SENSITIVE)
    return page, payload, board


def geometry(page, width):
    assert page.evaluate("""() => {
      if (document.documentElement.scrollWidth > innerWidth) return false;
      const scope = document.querySelector('[data-readiness-panel]');
      const portal = scope.querySelector('[data-readiness-card=portal]').getBoundingClientRect();
      const cards = [...scope.querySelectorAll('[data-readiness-card]:not([data-readiness-card=portal])')];
      const columns = innerWidth > 900 ? 2 : 1;
      if (Math.abs(portal.left-cards[0].getBoundingClientRect().left)>=1 ||
          Math.abs(portal.right-cards[columns-1].getBoundingClientRect().right)>=1) return false;
      const alignment = cards.every((node, i) => {
        const box = node.getBoundingClientRect();
        const expected = cards[i%columns].getBoundingClientRect();
        const first = cards[i-i%columns];
        const row = first.getBoundingClientRect();
        for (const selector of ['.readiness-card-heading','[data-readiness-summary]',
                                 '[data-readiness-time]','summary']) {
          const aligned = card => card.querySelector(selector).getBoundingClientRect().top;
          if (Math.abs(aligned(node)-aligned(first))>=1) return false;
        }
        return Math.abs(box.left-expected.left)<1 && Math.abs(box.right-expected.right)<1 &&
          Math.abs(box.top-row.top)<1;
      });
      return alignment && [...document.querySelectorAll(
        'nav.ag-primary a,[data-readiness-panel] :is(article,summary,p,a,button,ol,ul,li,span,form),' +
        '#operations-health :is(dd,dt,li,summary,p),.operations-alerts :is(a,li),[aria-labelledby=operations-closure-history] a'
      )].every(el => {
        const b=el.getBoundingClientRect();
        return !b.width || (b.left>=-1 && b.right<=innerWidth+1 && (!el.clientWidth || el.scrollWidth<=el.clientWidth+1));
      });
    }"""), width


def navigation(page):
    expect(page.locator("nav.ag-primary [aria-current=page]")).to_have_attribute("href", PATH)
    assert page.locator("nav.ag-primary a").evaluate_all("xs=>xs.map(a=>a.getAttribute('href'))") == MENU
    items = page.locator("nav.portal-navigation a[data-task]").evaluate_all("xs=>xs.map(a=>a.dataset.task)")
    assert len(items) >= 8 and len(items) == len(set(items))
    return items


def check(browser, fixtures, dest, theme, width, *, scripting=True, ide=False):
    errors, requests = [], []
    state = "changed"
    context = browser.new_context(locale="ko-KR", color_scheme=theme, service_workers="block",
                                  offline=True, viewport=dict(width=width, height=900),
                                  java_script_enabled=scripting)
    try:
        def handler(route):
            req = route.request
            if req.method == "GET" and req.url == ORIGIN + PATH:
                return route.fulfill(body=fixtures[state][0], content_type="text/html; charset=utf-8")
            if req.method == "GET" and req.url == ORIGIN + PATH + "/readiness/status":
                requests.append(state)
                return route.fulfill(json=fixtures[state][1])
            if req.method == "GET" and req.url == ORIGIN + PATH + "/status":
                return route.fulfill(json=fixtures[state][2])
            if req.method == "GET" and req.url == ORIGIN + PATH + "/seats/status":
                return route.fulfill(json=dict(schema="autograde-seats-status-v1", available=True,
                                                observed_at=NOW.isoformat(), seats=[]))
            errors.append(("unexpected request", req.method))
            route.abort()

        context.route("**/*", handler)
        context.add_init_script("Object.defineProperty(navigator,'onLine',{value:true})")
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("websocket", lambda _: errors.append("socket"))
        page.goto(ORIGIN + PATH)
        if ide:
            skip = page.locator(".skip-link")
            expect(skip).to_have_css("clip-path", "inset(50%)")
            page.keyboard.press("Tab")
            expect(skip).to_be_focused()
            expect(skip).to_have_css("clip-path", "none")
            expect(skip).to_be_in_viewport()
            page.keyboard.press("Enter")
            expect(page.locator("#main-content")).to_be_focused()
            expect(skip).to_have_css("clip-path", "inset(50%)")
            page.goto(ORIGIN + PATH)
        original = navigation(page)
        panel = page.locator("[data-readiness-panel]")
        jump = panel.locator("[data-readiness-jump=backup]")
        shortcut = panel.locator("[data-readiness-jump]")
        card = panel.locator("[data-readiness-card=backup]")
        summary = card.locator("summary")
        expect(panel).to_have_attribute("data-readiness-state", "attention")
        expect(shortcut).to_have_count(1)
        expect(jump).to_have_attribute("href", "#readiness-backup")
        expect(card.locator("[data-readiness-summary]")).to_contain_text(CLOSURE)
        expect(page.locator(".operations-alerts li")).to_have_count(1)
        expect(page.locator("#operations-health")).to_contain_text(CLOSURE)
        expect(card.locator("[data-readiness-badge]")).to_have_attribute("data-tone", "error")
        move = page.locator(".operations-alerts li a")
        expect(move).to_have_attribute("href", "#operations-closure-history")
        move.press("Enter")
        expect(page.locator("#operations-closure-history")).to_be_in_viewport()
        expect(page.locator(f'a[href="{PATH}/closure-history.json"]')).to_be_visible()
        if scripting:
            jump.press("Enter")
            expect(summary).to_be_focused()
        else:
            summary.click()
        actions = card.locator("[data-readiness-actions]")
        expect(actions).to_be_visible()
        expect(actions).to_contain_text("백업")
        assert "docs/operations/" not in actions.inner_text()
        expect(card.locator(".readiness-info")).to_contain_text(CLOSURE)
        geometry(page, width)
        if scripting and (theme, width) in [("light", 1366), ("dark", 375)]:
            page.set_viewport_size(dict(width=width, height=3800))
            page.evaluate("window.scrollTo(0,0)")
            panel.screenshot(path=dest / f"readiness-{width}.png", animations="disabled")
            page.set_viewport_size(dict(width=width, height=900))
        assert not requests
        if scripting:
            for state, issues in (("current", 0), ("both", 2), ("changed", 1)):
                page.evaluate("window.dispatchEvent(new Event('online'))")
                expect(shortcut).to_have_count(issues)
                expect(panel).to_have_attribute("data-readiness-state", "attention" if issues else "ready")
                expect(card.locator("details")).to_have_attribute("open", "")
                expect(summary).to_be_focused()
                if issues:
                    expect(actions).to_contain_text("백업")
                    if issues == 2:
                        expect(page.locator("#readiness-workers [data-readiness-summary]")).to_contain_text("DB")
                else:
                    expect(actions.locator("li")).to_have_count(0)
                    expect(card.locator("[data-readiness-badge]")).to_have_text("정상")
                assert navigation(page) == original
                geometry(page, width)
            assert requests == ["current", "both", "changed"]
        state = "current"
        page.reload()
        expect(panel).to_have_attribute("data-readiness-state", "ready")
        expect(page.locator(".operations-alerts li")).to_have_count(0)
        health = page.locator("#operations-health")
        trial = health.locator("#operations-rehearsal")
        trial.locator("summary").press("Enter")
        expect(trial.locator("ol")).to_be_visible()
        expect(trial).to_contain_text("--compare-data-root")
        expect(trial).to_contain_text("--report")
        expect(trial.locator("li")).to_have_count(3)
        if ide:
            expect(trial).to_contain_text("공식 제출이 0건이어도")
            expect(trial).to_contain_text("IDE 작업 저장본")
            expect(trial).to_contain_text("IDE 확장 배포")
        geometry(page, width)
        if (theme, width) in [("light", 1366), ("dark", 375)] and scripting:
            health.screenshot(path=dest / f"rehearse-{width}.png", animations="disabled")
        trial.locator("summary").press("Enter")
        expect(health).to_contain_text("비교할 수 없음")
        expect(card).to_contain_text("비교할 수 없습니다")
        if scripting:
            guidance = health.locator("details").first
            guidance.locator("summary").press("Enter")
            expect(guidance).to_have_attribute("open", "")
            for state, expected in (("newer", "접수 40건 · 채점 38건 · 공개 20건"),
                                    ("same", "접수 0건 · 채점 0건 · 공개 0건"),
                                    ("released", "접수 0건 · 채점 0건 · 공개 1건")):
                page.locator("[data-ops-reload]").click()
                expect(health).to_contain_text(expected)
                expect(card).to_contain_text(expected)
                expect(panel).to_have_attribute("data-readiness-state", "ready")
                if state != "same":
                    expect(health).to_contain_text("채점 종료 후 새 백업 권장")
                else:
                    expect(health).to_contain_text("변화가 없습니다")
                expect(guidance).to_have_attribute("open", "")
                geometry(page, width)
                if state == "newer" and (theme, width) in [("light", 1366), ("dark", 375)]:
                    health.screenshot(path=dest / f"backup-delta-{width}.png", animations="disabled")
            if "withdrawn" in fixtures:
                guidance.locator("summary").press("Enter")
                labels = health.locator("dt").all_text_contents()
                assert labels[5:7] == ["백업 이후 IDE 작업 저장본", "백업 이후 IDE 확장 등록·승인·철회"]
                for state, work, extension in (
                        ("saved", "변경 있음", "변경 없음"),
                        ("withdrawn", "변경 있음", "변경 있음"),
                        ("unreadable", "비교 불가", "변경 있음"),
                        ("new_backup", "변경 없음", "변경 없음")):
                    page.locator("[data-ops-reload]").click()
                    expect(health.locator("dd").nth(5)).to_have_text(work)
                    expect(health.locator("dd").nth(6)).to_have_text(extension)
                    expect(health.locator("dd").nth(4)).to_have_text("접수 0건 · 채점 0건 · 공개 0건")
                    assert health.locator("dt").all_text_contents() == labels
                    for i, text in ((5, work), (6, extension)):
                        expect(card).to_contain_text(labels[i] + " · " + text)
                    active = state != "new_backup"
                    expect(panel).to_have_attribute("data-readiness-state", "attention" if active else "ready")
                    expect(page.locator(".operations-alerts li")).to_have_count(int(active))
                    if active:
                        expect(jump).to_have_attribute("href", "#readiness-backup")
                        expect(page.locator(".operations-alerts li a")).to_have_attribute("href", "#operations-health")
                        expect(health.locator("dd").nth(7)).to_contain_text("새 백업")
                    assert navigation(page) == original
                    geometry(page, width)
                    if (state, theme, width) in {("saved", "light", 1366), ("withdrawn", "dark", 375),
                                                 ("new_backup", "light", 1366)}:
                        health.screenshot(path=dest / f"{state}-{width}.png", animations="disabled")
        assert navigation(page) == original
        assert not errors, errors
        return len(original)
    finally:
        context.close()


def run(dest, *, ide=False, live=None):
    web = instructor()
    fixtures = dict(changed=observed(web, "closure_changed"), current=observed(web, "current"),
                    both=observed(web, "closure_changed", database=False))
    for key, receipts, results, published in (("newer", 40, 38, 20), ("same", 0, 0, 0), ("released", 0, 0, 1)):
        delta = dict(status="same" if key == "same" else "changed", receipts=receipts, results=results,
                     published=published, private_marker=SENSITIVE[2])
        fixtures[key] = observed(web, "current", delta=delta)
    if live:
        fixtures.update(live)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        menus = {check(browser, fixtures, dest, theme, width, ide=ide)
                 for theme, width in product(("light", "dark"), WIDTHS)}
        menus.add(check(browser, fixtures, dest, "light", 375, scripting=False, ide=ide))
        assert len(menus) == 1
        result = dict(offline=True, synthetic=True, chrome=browser.version, widths=WIDTHS,
                      themes=["light", "dark"], no_script=True, primary_links=len(MENU), task_links=menus.pop(),
                      states=["closure_changed", "legacy", "database_unavailable_and_closure_changed",
                              "newer", "same", "released"],
                      keyboard=True, disclosure_alignment=True, closure_history_jump=True, refresh_retains_focus=True,
                      checked_at_and_summary_aligned=True, unexpected_requests=0, production_approved=False)
        if ide:
            result["ide_recovery_guidance"] = True
            result["keyboard_skip_link"] = True
        if live:
            result["states"].extend(live)
            result["live_ide_backup_rows"] = True
        (dest / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
        return result


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--ide"]) or not __debug__:
        raise SystemExit("Usage: python check_backup_readiness_ui.py NEW_OUTPUT_DIRECTORY [--ide]")
    print(json.dumps(run(Path(sys.argv[1]), ide="--ide" in sys.argv[2:])))
