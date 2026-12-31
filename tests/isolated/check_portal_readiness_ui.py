"""Exercise the administrator readiness panel with intercepted, offline Chrome requests."""
from itertools import product
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from autograde import operations_web
from autograde.instructor_web import InstructorWeb
from autograde.operations_portal_view import summarize_portal

PATH = "/instructor/operations"
URL = "https://portal.example" + PATH
STATUS = URL + "/readiness/status"
TIME = "2026-12-26T01:30:00Z"
IDS = ("next", "external", "portal", "workers", "backup", "validation", "exports")
TITLES = ("Next.js 실행", "외부 주소 연결", "교수자·학생 포털", "채점 작업자", "백업 상태", "교수자 검증 환경", "제출물 내보내기")
NORMAL = ("Next.js 상태 응답을 확인했습니다.", "웹과 IDE API의 공개 경로 4개를 확인했습니다.",
          "교수자와 학생 포털의 화면 및 로그인 경로를 확인했습니다.", "제출물 채점 작업자 4 / 4개 가동",
          "최근 백업 검증에 성공했습니다.", "Python 3.12 정답·오답을 검증했습니다.", "임시 저장소를 확인했습니다.")


def snapshot(state, ids=IDS):
    checks = []
    for key, title, summary in zip(IDS, TITLES, NORMAL):
        if key not in ids:
            continue
        item = dict(id=key, title=title, state="ok", summary=summary, details=[], actions=[], checked_at=TIME)
        if state in ("checking", "not_checked"):
            item.update(state="checking" if state == "checking" else "unknown", checked_at=None,
                        summary="점검 중입니다." if state == "checking" else "아직 점검하지 않았습니다.")
        elif key == "portal":
            sample = dict(instructor_portal="ok", student_portal="ok", instructor_login="ok",
                          student_bootstrap="ok", javascript="ok", stylesheet="ok")
            if state == "attention":
                sample.update(student_portal="not_found", javascript="not_checked", stylesheet="not_checked")
            item.update(summarize_portal(sample))
        elif state == "attention" and key == "backup":
            item.update(state="warning", summary="최근 36시간 이내에 검증한 백업이 없습니다.",
                        details=["최근 백업 검증 기록이 없습니다."], actions=["예약 백업의 실행 결과를 확인하세요."])
        checks.append(item)
    return dict(schema="autograde-classroom-readiness-v1", state=state, checking=state == "checking", stale=False,
                checked_at=None if state in ("not_checked", "checking") else TIME, retry_after_seconds=0,
                fresh_for_seconds=300 if state in ("ready", "attention") else 0, python_available="validation" in ids,
                checks=checks)


def document(data, *, board=False):
    report = dict(
        observed_at=TIME, seats=[], runtime="not-configured", readiness=data,
        workers=dict(registered=2, healthy=2), alerts=[], submission_pool=dict(configured=4, live=4),
        backup=dict(status="verified", last_success_at=TIME, age_seconds=0),
        storage=dict(free_bytes=40 * 1024**3),
        grading=dict(queued=0, running=0, received_24h=24, failed_24h=0, graded_unpublished_24h=0,
                     receipt_to_graded_24h=dict(samples=24, mean_seconds=15, p95_seconds=32, limit=500, unavailable=0)))
    web = SimpleNamespace(
        principal=SimpleNamespace(role="admin", username="demo", display_name="수업 관리자", read_only=False),
        identities=SimpleNamespace(browser_auth=True), assignments=SimpleNamespace(grading_runtime="docker"),
        courses=SimpleNamespace(list_courses=lambda: []), operations=SimpleNamespace(snapshot=lambda: report))
    if board:
        return json.loads(operations_web.request(web, "GET", PATH + "/status", {}, {}).body)
    title, body = operations_web.request(web, "GET", PATH, {}, {"csrf": "synthetic"})
    return InstructorWeb._page(web, title, body, current_path=PATH).body


def check(browser, dest, theme, width, *, javascript=True):
    errors, requests = [], []
    data, response = snapshot("attention"), None
    context = browser.new_context(color_scheme=theme, service_workers="block", locale="ko-KR", offline=True,
                                  viewport=dict(width=width, height=900), java_script_enabled=javascript)
    try:
        # No socket is opened. Exercise the online UI with deterministic cached replies.
        context.add_init_script("Object.defineProperty(navigator,'onLine',{value:true});")
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def route(request):
            req = request.request
            if req.method == "GET" and req.url == URL:
                return request.fulfill(content_type="text/html; charset=utf-8", body=document(data))
            if req.method == "GET" and req.url == STATUS and response is not None:
                requests.append(req.method)
                return request.fulfill(json=response)
            if req.method == "GET" and req.url == URL + "/status":
                return request.fulfill(json=document(response or data, board=True))
            if req.method == "GET" and req.url == URL + "/seats/status":
                return request.fulfill(json=dict(schema="autograde-seats-status-v1", available=True,
                                                 observed_at=TIME, seats=[]))
            errors.append("unexpected " + req.method + " " + req.url)
            request.abort()

        context.route("**/*", route)
        nav = page.locator("[data-readiness-issues]")
        jump = nav.locator('[data-readiness-jump="portal"]')
        panel = page.locator("[data-readiness-panel]")
        card = panel.locator('[data-readiness-card="portal"]')
        page.goto(URL)
        expect(nav.locator("a")).to_have_text(["교수자·학생 포털 · 문제 확인", "백업 상태 · 확인 필요"])
        if not javascript:
            expect(jump).to_have_attribute("href", "#readiness-portal")
            card.locator("summary").click()
            expect(card.locator("[data-readiness-actions]")).to_be_visible()
            assert not requests and not errors
            return
        jump.press("Enter")
        expect(card.locator("summary")).to_be_focused()
        expect(card.locator("[data-readiness-actions]")).to_be_visible()
        expect(card.locator("[data-readiness-details]")).to_contain_text("/app/student")
        expect(card.locator("[data-readiness-actions]")).to_contain_text("Nginx")
        expect(panel.locator(".readiness-heading")).to_contain_text("실습실 PC의 접속 상태는 별도로 확인")
        assert not requests
        assert panel.evaluate("""panel => {
          const all = Array.from(panel.querySelectorAll('article,summary,p,a,button,ol,ul,li,span,form,.readiness-card-heading'));
          const {left,right} = panel.getBoundingClientRect();
          return left >= -1 && right <= innerWidth+1 && panel.scrollWidth <= panel.clientWidth+1 &&
            all.every(node => {
              const box = node.getBoundingClientRect();
              return !box.width || (box.left >= left-1 && box.right <= right+1 &&
                (!node.clientWidth || node.scrollWidth <= node.clientWidth+1));
            });
        }"""), (width, theme)
        if width in (375, 1366):
            # Capture the complete panel in a single viewport. With a tall
            # element Chrome's off-viewport fixed skip link can otherwise
            # appear halfway down the screenshot after a keyboard jump.
            page.set_viewport_size(dict(width=width, height=3600))
            page.evaluate("window.scrollTo(0, 0)")
            panel.screenshot(path=dest / f"{theme}-{width}.png", animations="disabled")
            page.set_viewport_size(dict(width=width, height=900))
        if width == 1366:
            assert panel.evaluate("""panel => {
              const dy = id => panel.querySelector('[data-readiness-card="'+id+'"] summary').getBoundingClientRect().y;
              return Math.abs(dy('next')-dy('external')) < 1 && Math.abs(dy('workers')-dy('backup')) < 1;
            }""")
        # A checker can report results in any order. Never move cards, close
        # the operator's details or replace the operator's focused summary.
        response = snapshot("ready")
        response["checks"].reverse()
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(panel).to_have_attribute("data-readiness-state", "ready")
        expect(card.locator("summary")).to_be_focused()
        expect(card.locator("details")).to_have_attribute("open", "")
        expect(nav).to_be_hidden()
        assert len(requests) == 1
        if width != 1366 or theme != "light":
            assert not errors, errors
            return
        for flags in product((False, True), repeat=3):
            ids = [k for k in IDS if dict(zip(("portal", "validation", "exports"), flags)).get(k, True)]
            data = snapshot("not_checked", ids)
            page.goto(URL)
            expect(panel.locator("[data-readiness-card]")).to_have_count(len(ids))
            before = len(requests)
            response = snapshot("attention", ids)
            response["checks"].reverse()
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(panel).to_have_attribute("data-readiness-state", "attention")
            assert len(requests) == before + 1
            assert panel.locator("[data-readiness-card]").evaluate_all("xs=>xs.map(x=>x.dataset.readinessCard)") == ids
            expect(jump).to_have_count(int("portal" in ids))
        for broken in ("missing", "duplicate", "false-ready"):
            data = snapshot("checking")
            page.goto(URL)
            response = snapshot("ready")
            if broken == "missing":
                del response["checks"][2]
            elif broken == "duplicate":
                response["checks"][1] = response["checks"][2]
            else:
                response["checks"][2]["state"] = "error"
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(panel).to_have_attribute("data-readiness-current", "false")
            expect(panel.locator("[data-readiness-overall]")).to_contain_text("결과 형식")
            expect(card.locator("[data-readiness-summary]")).to_have_text("점검 중입니다.")
        assert not errors, errors
    finally:
        context.close()


def run(dest):
    dest.mkdir(parents=True, mode=0o700, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for theme, width in product(("light", "dark"), (1366, 375, 320)):
            check(browser, dest, theme, width)
        check(browser, dest, "light", 375, javascript=False)
        result = dict(offline=True, synthetic=True, chrome=browser.version, themes=["light", "dark"],
                      widths=[1366, 375, 320], optional_card_layouts=8, no_script=True,
                      invalid_responses=["missing", "duplicate", "false-ready"], probe_posts=0, ok=True)
        (dest / "check.json").write_text(json.dumps(result, indent=2) + "\n")
        return result


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: check_portal_readiness_ui.py NEW_SCREENSHOT_DIRECTORY")
    print(json.dumps(run(Path(sys.argv[1]))))
