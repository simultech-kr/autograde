"""Time a real Next.js student result link with synthetic GET responses.

Serve built Next behind scripts/check_student_portal_fixture.py --scenario roles.
Run with --port matching the fixture and --output a new directory. This measures
the browser's visible-tab polling cadence, not grading or publication latency.
"""
import argparse
import json
from pathlib import Path
from time import monotonic

from playwright.sync_api import expect, sync_playwright


ASSIGNMENT = '/student/api/course/come2201/assignments/qa_queued'
LINK = '/app/student?course_key=come2201&view=scores&assignment=qa_queued'
STEPS = (
    ('queued', '채점 대기', 3),
    ('running', '채점 중', 1),
    ('published', '결과 공개', 15),
)


def measure(page, origin, output):
    page.goto(origin + '/app/student')
    form = page.locator('form:has(input[name=student_key])')
    form.locator('input[name=student_key]').fill('20260001')
    form.locator('input[name=password]').fill('synthetic portal password 1')
    form.locator('button').first.click()
    page.get_by_role('button', name='나중에 선택하고 닫기').click()

    reads = []
    received_at = published_at = None

    def snapshot(route):
        nonlocal received_at, published_at
        assert route.request.method == 'GET'
        state = STEPS[min(len(reads), len(STEPS) - 1)][0]
        reads.append(monotonic())
        response = route.fetch(max_redirects=0)
        assert response.ok, response.status
        payload = response.json()
        data = payload['result']
        latest, = data['overview']['latest']
        assert latest['assignment_id'] == 'qa_queued' and latest['state'] == 'queued'
        # The fixture may already have been up for more than one minute.
        # Anchor the receipt once. Refreshing the page must not reset its age.
        received_at = received_at or data['server_time']
        if state == 'published':
            published_at = published_at or data['server_time']
        for row in [latest, *data['overview']['history']]:
            if row['submission_id'] == latest['submission_id']:
                row.update(state=state, received_at=received_at, published_at=published_at)
                if published_at:
                    row.update(score=0, max_score=100)
        route.fulfill(response=response, json=payload)

    page.route(origin + ASSIGNMENT, snapshot)
    page.goto(origin + LINK)
    card = page.locator('[data-score-assignment=qa_queued]')
    for state, label, seconds in STEPS:
        expect(card.locator('span[role=status]')).to_have_text(label)
        expect(page.get_by_text(f'· {seconds}초마다 자동 갱신')).to_be_visible()
        expect(card.locator('dl dd').first).to_have_text('0 / 100점' if state == 'published' else '점수 미확정')
        expect(card.get_by_text('80 / 100점', exact=True)).to_be_visible()
        page.screenshot(path=output / f'{state}.png', animations='disabled', full_page=True)

    # Wait for a further published GET so even the idle interval is observed.
    with page.expect_response(origin + ASSIGNMENT, timeout=18_000):
        pass
    expect(card.locator('dl dd').first).to_have_text('0 / 100점')
    assert len(reads) == len(STEPS) + 1, len(reads)
    intervals = {}
    for i, (state, _, seconds) in enumerate(STEPS):
        elapsed = reads[i + 1] - reads[i]
        # Include local response, rendering and event-loop scheduling overhead.
        assert seconds - 0.15 <= elapsed <= seconds + 1, (state, seconds, elapsed)
        intervals[state] = round(elapsed, 3)
    return {'synthetic_assignment_gets': len(reads), 'interval_seconds': intervals,
            'published_score': 0, 'previous_best': 80, 'max_score': 100}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Invalid fixture port')
    args.output.mkdir()
    origin = f'http://127.0.0.1:{args.port}'
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome')
        page = browser.new_page(viewport={'width': 1366, 'height': 920}, service_workers='block')
        page.set_default_timeout(8000)
        page.route('**/*', lambda route: route.continue_()
                   if route.request.url.startswith(origin + '/') else route.abort())
        page.on('pageerror', lambda error: errors.append(str(error)))
        result = measure(page, origin, args.output)
        browser.close()
    assert not errors, errors
    report = json.dumps(result, indent=2)
    (args.output / 'timing.json').write_text(report + '\n', encoding='utf-8')
    print(report)


if __name__ == '__main__':
    main()
