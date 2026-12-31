"""Verify filtered Next results → Python receipt → source → results in Chrome.

Start built Next on loopback, then run with PYTHONPATH=src, --next-port PORT
and --output NEW_DIR. Optional --missing-review-port PORT checks the separate
check_student_portal_fixture.py --scenario roles server without a review handler.
Only synthetic data and read-only browser requests are used.
"""
import argparse
import json
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import STUDENT_KEY, seed


BASE = '/courses/come2201/instructor/submissions/'
FILTERS = dict(assignment_id='qa_feedback', status='published', sort='student')
PARENT = '/app?' + urlencode(dict(course_key='come2201', **FILTERS))


def exercise(browser, origin, output, width, *, upstream=None):
    errors = []

    def local_only(route):
        request = route.request
        if not request.url.startswith(origin + '/') or request.method != 'GET':
            errors.append('unexpected request')
            route.abort()
            return
        path = urlsplit(request.url).path
        if upstream and (path == '/app' or path.startswith('/app/')):
            # Separate request context keeps credentials off the Next process.
            route.fulfill(response=upstream.get(request.url[len(origin):], max_redirects=0))
        else:
            route.continue_()

    with browser.new_context(viewport=dict(width=width, height=920), service_workers='block',
                             reduced_motion='reduce', color_scheme='dark' if width < 600 else 'light',
                             http_credentials=dict(origin=origin, username='reviewer', password=pilot.PASSWORD)) as client:
        client.route('**/*', local_only)
        page = client.new_page()
        page.set_default_timeout(8000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        get = page.get_by_test_id
        parent = page.locator('main [data-parent-link]')

        def capture(name):
            assert not errors, errors
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            page.screenshot(path=output / f'{name}-{width}.png', animations='disabled')

        def check_list(search):
            expect(get('assignment-select')).to_have_value('qa_feedback')
            expect(get('status-select')).to_have_value('published')
            expect(get('sort-select')).to_have_value('student')
            expect(get('student-search')).to_have_value(search)
            expect(get('result-row')).to_have_count(1)
            expect(get('current-score')).to_contain_text('35 / 100점')

        assert page.goto(origin + '/app?course_key=come2201&assignment_id=qa_feedback').ok
        expect(get('submission-guidance')).to_be_visible()
        get('status-select').select_option('published')
        get('sort-select').select_option('student')
        get('student-search').fill(STUDENT_KEY)
        get('apply-filters').click()
        expect(get('filter-scope')).to_contain_text(STUDENT_KEY)
        check_list(STUDENT_KEY)
        searched = page.url
        assert 'student=' + STUDENT_KEY in searched
        download = get('submission-download').get_attribute('href')
        assert re.fullmatch(BASE + r'bsub_[A-Za-z0-9_-]+/download\.zip', download)
        receipt = download.removesuffix('/download.zip')
        suffix = '?' + urlencode(FILTERS)
        review = receipt + suffix
        history = get('result-row').get_by_role('link', name=re.compile('이력·코드 확인'))
        expect(history).to_have_attribute('href', review)
        expect(get('submission-guidance')).to_have_attribute('href', review + '#submission-guidance')
        with page.expect_response(origin + review) as response:
            get('submission-guidance').click()
        expect(parent).to_have_attribute('href', PARENT)
        if upstream is None:
            # The lightweight roles server deliberately has no submission_review.
            assert response.value.status == 404
            capture('missing-review')
        else:
            assert response.value.ok
            expect(page.locator('#submission-guidance')).to_be_in_viewport()
            capture('feedback')
            page.go_back()
            expect(page).to_have_url(searched)
            check_list(STUDENT_KEY)
            history.click()
            expect(page).to_have_url(origin + review)
            source = page.locator('#review-files').get_by_role('link', name='main.cpp', exact=True)
            file = receipt + '/files/0' + suffix + '#review-source'
            expect(source).to_have_attribute('href', file)
            source.click()
            expect(page).to_have_url(origin + file)
            expect(page.locator('#review-source')).to_contain_text('return 0;')
            expect(parent).to_have_attribute('href', review)
            capture('source')
            parent.click()
            expect(page).to_have_url(origin + review)
            expect(parent).to_have_attribute('href', PARENT)
            capture('receipt')
        parent.click()
        expect(page).to_have_url(origin + PARENT)
        check_list('')
        capture('returned' if upstream else 'missing-returned')
        return dict(width=width, review_status=response.value.status, parent=PARENT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--next-port', type=int, required=True)
    parser.add_argument('--missing-review-port', type=int)
    args = parser.parse_args()
    if not __debug__ or any(p is not None and not 1024 <= p <= 65535 for p in (args.next_port, args.missing_review_port)):
        parser.error('Enable assertions and use loopback ports 1024..65535')
    args.output.mkdir(mode=0o700)
    with sync_playwright() as pw, TemporaryDirectory(prefix='ag-results-return-') as root:
        upstream = pw.request.new_context(base_url=f'http://127.0.0.1:{args.next_port}', timeout=10000)
        assert upstream.get('/app/healthz', max_redirects=0).json()['service'] == 'autograde-instructor-web'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f'http://127.0.0.1:{port}'
        pilot.STUDENTS = 2
        fixture = pilot.PilotFixture(Path(root), starter_files={'main.cpp': 'int main() { return 0; }\n'})
        seed(fixture, scenario='roles')
        fixture.instructor.submission_review = lambda key, auth, sid, index, **kw: (
            fixture.services[key].instructor_submission_page(auth, sid, index, fragment=True, **kw))
        with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel='chrome') as browser:
            checks = []
            if args.missing_review_port:
                checks.append(exercise(browser, f'http://127.0.0.1:{args.missing_review_port}', args.output, 1366))
            for width in (1366, 375):
                checks.append(exercise(browser, origin, args.output, width, upstream=upstream))
            result = dict(ok=True, synthetic=True, chrome=browser.version, checks=checks)
        upstream.dispose()
    (args.output / 'check.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(result)


if __name__ == '__main__':
    main()
