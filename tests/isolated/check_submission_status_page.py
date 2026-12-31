"""Validate the faculty course notice against a synthetic portal and a local Chrome tab."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import parse_qsl

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_course_entry as course
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_bundle_worker import BundleSubmissionWorker


def scenario(browser, env):
    server, session, web, *_ = env
    ops = web.operations
    pool = object.__new__(BundleSubmissionWorker)
    pool.pool_status = lambda: (True, 2, 2)
    ops.workers = [pool]
    clock = [10]
    calls, errors, visits = [], [], []

    def probe(*args, **kwargs):
        calls.append(True)
        return dict(state='ok', code='ok', http_status=200)

    ops.readiness = ClassroomReadiness(public_web_url=course.WEB, public_api_url='https://' + course.PRIVATE,
                                       probe=probe, clock=lambda: clock[0],
                                       portal_probe=lambda *_: dict.fromkeys(CHECKS, 'ok'))
    original = ops._read
    measurement = {}

    def read():
        report = original()
        report.update(alerts=[], storage=dict(total_bytes=2**34, free_bytes=2**32),
                      database='readable', grading=dict(queued=0, running=0))
        report.update(measurement)
        return report
    ops._read = read

    def local(route):
        req = route.request
        if req.url == course.WEB + course.BASE and req.method == 'GET':
            path = course.BASE
            visits.append(1)
        elif req.url == course.WEB + '/instructor/session/status' and req.method in ('GET', 'POST'):
            path = '/instructor/session/status'
        else:
            errors.append('unexpected request')
            return route.abort()
        data = dict(parse_qsl(req.post_data)) if req.method == 'POST' else None
        status, headers, body = course.request(server, path, cookie=session, method=req.method, data=data,
                                                origin=course.WEB)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        allowed = {k: v for k, v in headers.items() if k.lower() in
                   ('content-type', 'content-security-policy', 'cache-control', 'x-content-type-options')}
        return route.fulfill(status=status, headers=allowed, body=body)

    with browser.new_context(service_workers='block', reduced_motion='reduce', locale='ko-KR') as context:
        context.route('**/*', local)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on('pageerror', lambda _: errors.append('script'))
        panel = page.locator(course.SERVICE)
        badge = panel.get_by_role('status')
        page.goto(course.WEB + course.BASE)
        expect(badge).to_have_text('점검 전')
        assert not calls and ops.check_readiness()
        deadline = time.monotonic() + 5
        while ops.readiness.snapshot({})['checking']:
            assert time.monotonic() < deadline
            time.sleep(.01)
        probes = len(calls)
        assert probes > 0
        measurement.update(database='unavailable', storage=None,
                           grading=dict(queued=9, oldest_wait_seconds=430, running=1, running_time_unavailable=1))
        ops.snapshot(force=True)
        page.reload()
        expect(badge).to_have_text('확인 필요')
        for label in ('제출 기록', '저장 공간', '채점 지연', '채점 시간', '접수 이력', '기관 관리자'):
            expect(panel).to_contain_text(label)
        for text in (course.PRIVATE, '430', '작업자 2', 'GiB', '/instructor/operations'):
            assert text not in panel.inner_text()
        assert not panel.locator('a').count()
        for theme in ('light', 'dark'):
            for width in course.WIDTHS:
                course.layout(page, course.SERVICE, width, theme)
        measurement.clear()
        ops.snapshot(force=True)
        clock[0] += 298
        page.reload()
        expect(badge).to_have_text('점검 통과')
        expect(badge).to_have_attribute('data-tone', 'success')
        expect(panel).to_have_attribute('data-lesson-fresh-ms', '2000')
        expect(badge).to_have_text('다시 점검 필요')
        expect(badge).to_have_attribute('data-tone', 'info')
        expect(panel).not_to_contain_text('점검 통과')
        expect(panel).to_contain_text('만료')
        assert not errors and len(calls) == probes and len(visits) == 3
    return dict(views=len(course.WIDTHS) * 2, teacher_page_reads=len(visits), timer_reloads=0,
                extra_probes=0, recovered=True, expired_in_tab=True, external_requests=0)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Use Python with assertions enabled.')
    with TemporaryDirectory() as tmp:
        with course.portal(Path(tmp).resolve()) as env, sync_playwright() as driver:
            with driver.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
                result = scenario(browser, env)
                result['chrome'] = browser.version
    assert not Path(tmp).exists()
    print(json.dumps(dict(result, synthetic=True, passed=True, temporary_removed=True,
                          production_approved=False), sort_keys=True))
