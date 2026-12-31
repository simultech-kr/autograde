"""Render a real instructor overview over synthetic ledger data, with no live routes."""
from argparse import ArgumentParser
from datetime import timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs, parse_qsl

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests/integration')]

from playwright.sync_api import sync_playwright
from autograde import course_admin, instructor_assignment_catalog
from autograde.platform_state import utc_iso
from test_assignment_participation import NOW, participation
from test_instructor_ux import release
from test_instructor_web import AUTH, BASE, WEB, setup

WIDTHS = (320, 375, 600, 768, 1024, 1121, 1280, 1440)


def check(output, scratch):
    data = setup.__wrapped__(scratch)
    _, state, *_ = data
    names = dict(participation_a="01. 정수의 합과 조건문", participation_b="02. 문자열과 리스트",
                 lab0="파일 입출력과 예외 처리", lab1="파일 입출력과 예외 처리",
                 lab2="공공 자전거 대여 기록에서 출퇴근 시간대의 평균 이용 시간 계산하기")
    register = state.register_bundle_assignment_release
    def named_release(**kw):
        kw['title'] = names.get(kw['assignment_id'], kw['title'])
        return register(**kw)
    with patch.object(state, "register_bundle_assignment_release", named_release):
        browser, state, service, _, _, latest, _ = participation.__wrapped__(data)
        for index in range(21):
            release(state, assignment_id=f"lab{index}", due_at=NOW + timedelta(days=11 + index))
    browser.web.dashboard_service = lambda key: service
    browser.web.next_ui_policy = lambda: frozenset({'come2201'})
    state.transition_bundle_submission(latest.submission_id, "queued", at=NOW)
    state.transition_bundle_submission(latest.submission_id, "infra_failed", at=NOW,
                                       failure_code="synthetic", failure_message="test details")
    fixed = utc_iso(NOW + timedelta(minutes=30))
    with patch.object(instructor_assignment_catalog, 'utc_iso', return_value=fixed), \
            patch.object(course_admin, 'utc_iso', return_value=fixed):
        html = browser.get(BASE).body
    errors = []
    with sync_playwright() as driver:
        chrome = driver.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            page = chrome.new_page(reduced_motion="reduce", offline=True)
            page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
            def route(item):
                if item.request.url == WEB + BASE:
                    return item.fulfill(body=html, content_type="text/html;charset=utf-8")
                errors.append("unexpected request")
                item.abort()
            page.route("**/*", route)
            page.goto(WEB + BASE)
            section = page.get_by_test_id("course-lessons")
            rows = section.locator("li")
            assert rows.count() == 5 and "전체 23개 중 5개 표시" in section.inner_text()
            assert "처리 오류 1명" in rows.nth(0).inner_text() and "채점·공개 대기 1명" in rows.nth(1).inner_text()
            labels = rows.locator("h4").all_text_contents()
            assert len(set(labels)) == 5 and "과제" in labels[2] and "과제" in labels[3]
            for n, assignment in enumerate(("participation_a", "participation_b", "lab0", "lab1", "lab2")):
                row = rows.nth(n)
                link = row.get_by_role("link", name=labels[n] + " 제출·미제출 명단", exact=True)
                source = urlsplit(link.get_attribute("href"))
                response = browser.web.request("GET", source.path, dict(parse_qsl(source.query)),
                                               browser.cookies, authorization=AUTH)
                assert response.status == 303, response.status
                dest = urlsplit(response.headers["Location"])
                assert response.status == 303 and dest.path == "/app"
                assert parse_qs(dest.query) == {"assignment_id": [assignment], "course_key": ["come2201"]}
                manage = row.get_by_role("link", name=labels[n] + " 관리", exact=True)
                assert manage.get_attribute("href") == BASE + "/assignments/" + assignment
                assert browser.get(manage.get_attribute("href")).status == 200
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for width in WIDTHS:
                    page.set_viewport_size({"width":width, "height":900})
                    assert section.evaluate("""el => {
                        if (document.documentElement.scrollWidth > innerWidth || el.scrollWidth > el.clientWidth+1)
                          return false;
                        return [...el.querySelectorAll('li')].every(row=>{
                            const boxes=[...row.querySelectorAll('h4, p, a, strong')].map(n=>n.getBoundingClientRect());
                            return boxes.every((r,i)=>r.left>=0 && r.right<=innerWidth+1 &&
                              boxes.slice(i+1).every(q=>Math.min(r.right,q.right)-Math.max(r.left,q.left)<1 ||
                              Math.min(r.bottom,q.bottom)-Math.max(r.top,q.top)<1));
                        });
                    }"""), (width, theme)
                    if (width, theme) in ((1280, "light"), (375, "dark")):
                        section.screenshot(path=output / f"deadlines-{width}.png")
            assert not errors, errors
        finally:
            chrome.close()
    return {"passed": True, "synthetic": True, "widths": WIDTHS, "themes": ["light", "dark"],
            "visible": 5, "open": 23, "next_redirects": 5, "management_pages": 5,
            "external_requests": 0, "production_approved": False}


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if not __debug__:
        cli.error("Assertions required")
    args.output.mkdir(mode=0o700)
    with TemporaryDirectory() as folder:
        summary = check(args.output, Path(folder).resolve())
    (args.output / "summary.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
