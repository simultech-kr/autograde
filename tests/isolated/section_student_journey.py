"""Verify the transferred bicycle lesson using a disposable, signed-in student tab."""
from base64 import urlsafe_b64encode
from importlib.resources import files
from pathlib import Path
import re
from urllib.parse import parse_qs

from playwright.sync_api import expect

PARTIAL = files('autograde').joinpath('workshops/python_bicycle/instructor/partial.py')


def _capture(element, folder, name):
    if folder is not None:
        destination = Path(folder) / f'student-{name}.png'
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(destination)
        element.screenshot(path=destination, animations='disabled')


def _confirm_submission(page, article, endpoint, source, score, previous):
    get = page.get_by_test_id
    expect(get('practice-editor')).to_have_count(0)
    expect(get('web-submission-preview')).to_be_visible()
    assert get('web-submission-preview').text_content() == source
    send = get('web-submission-send')
    expect(send).to_be_disabled()
    confirm = get('web-submission-confirm')
    expect(confirm).not_to_be_checked()
    confirm.check()
    with page.expect_response(endpoint) as response:
        send.click()
    assert response.value.status == 202
    receipt = response.value.json()['result']
    assert not receipt['replayed']
    sid = receipt['submission_id']
    expect(get('web-submission-receipt')).to_have_attribute('data-submission-id', sid)
    expect(article.locator('dd').first).to_have_text(f'{score} / 100점', timeout=60_000)
    expect(article.locator('dd').nth(1)).to_have_text(previous)
    expect(article.locator(f'a[href="#history-{sid}"]')).not_to_have_count(0)
    return sid


def _autosave_and_restore(page, scope, source, evidence):
    """Prove the second edit survives a page reload before any receipt exists."""
    get = page.get_by_test_id
    code = get('practice-editor-code')
    starter = code.input_value()
    assert starter != source

    def action(verb, click):
        def matches(response):
            return (response.url == scope + '/practice-draft' and response.request.method == 'POST'
                    and parse_qs(response.request.post_data or '').get('action') == [verb])

        with page.expect_response(matches, timeout=15000) as exchange:
            click()
        response = exchange.value
        assert response.status == 200 and 'no-store' in response.headers['cache-control']
        result = response.json()['result']
        assert ('source' in result) == (verb == 'restore')
        return result

    code.fill(source + '\n# 31분의 대여료 확인\n')
    assert action('status', get('practice-draft-open').click)['practice_draft'] is None
    first = action('save', get('practice-autosave-enable').click)['practice_draft']
    expect(get('practice-draft-panel')).not_to_be_visible()
    latest = action('save', lambda: code.fill(source))['practice_draft']
    assert latest['version'] != first['version']
    expect(get('practice-autosave-status')).to_contain_text('저장됨')
    _capture(get('practice-editor'), evidence, 'autosaved')

    def dialog(prompt):
        prompt.accept() if prompt.type == 'beforeunload' else prompt.dismiss()

    page.on('dialog', dialog)
    try:
        assert page.reload().ok
    finally:
        page.remove_listener('dialog', dialog)
    expect(get('practice-draft-available')).to_be_visible()
    # Use Chrome's pinned local TLS session, including its origin restrictions.
    # Playwright's separate HTTP client does not share the classroom SPKI pin.
    overview = page.evaluate("""async url => {
        const response = await fetch(url, {mode:'same-origin', cache:'no-store', redirect:'error'});
        if (!response.ok) throw new Error('Could not check private draft metadata');
        return (await response.json()).result.overview;
    }""", scope)
    assert not overview['latest'] and not overview['history']
    item, = overview['assignments']
    assert item['practice_draft'] == latest
    encoded = urlsafe_b64encode(source.encode()).rstrip(b'=').decode()
    assert encoded not in str(overview) and source not in str(overview)
    assert page.evaluate('localStorage.length === 0 && sessionStorage.length === 0')
    get('practice-open').click()
    expect(code).to_have_value(starter)
    assert action('status', get('practice-draft-open').click)['practice_draft'] == latest
    get('practice-draft-restore').click()
    restored = action('restore', get('practice-draft-confirm').click)
    assert restored['source'] == encoded
    expect(code).to_have_value(source)
    get('practice-draft-close').click()


def exercise_student(page, origin, course, assignment, *, evidence=None, on_feedback=None,
                     checkpoint=lambda code: None):
    """Run the public examples, then submit, inspect hints, revise and submit again.

    Requires an empty synthetic second section's student history and immediate
    detailed grading. Only formal submissions carry scores. The Python exercise
    runs in the web editor, with no clipboard, download or local source upload.
    """
    if (not __debug__ or not re.fullmatch(r'https://127\.0\.0\.1:[1-9][0-9]{0,4}', origin)
            or not re.fullmatch(r'[a-z0-9_-]{1,96}', course)
            or not re.fullmatch(r'[a-zA-Z0-9_-]{1,256}', assignment)):
        raise ValueError('Expected a synthetic exercise on the local HTTPS classroom')
    url = f'{origin}/app/student?course_key={course}&assignment={assignment}'
    scope = f'{origin}/student/api/course/{course}/assignments/{assignment}'
    page.bring_to_front()
    close = page.get_by_role('button', name='나중에 선택하고 닫기')
    page.add_locator_handler(close, lambda: close.click())
    assert page.url == url
    expect(page.locator(f'article[data-assignment="{assignment}"]')).to_be_visible(timeout=20_000)
    article = page.locator(f'article[data-score-assignment="{assignment}"]')
    get = page.get_by_test_id
    source = PARTIAL.read_text(encoding='utf-8')
    assert source.count('extra_minutes // 10') == 1
    corrected = source.replace('extra_minutes // 10', '(extra_minutes + 9) // 10')
    opened, code = get('practice-open'), get('practice-editor-code')
    attempts, submissions = [], []

    def track(request):
        if request.method == 'POST' and request.url.endswith('/submissions'):
            attempts.append(request.url)

    page.on('request', track)
    try:
        for version, (answer, passed, score, previous) in enumerate(
                ((source, 2, 60, '—'), (corrected, 3, 100, '60 / 100점')), 1):
            with page.expect_response(scope + '/practice.zip') as package:
                opened.click()
            assert package.value.status == 200
            expect(code).to_be_visible()
            if version == 1:
                checkpoint('CHECKRESTORE')
                _autosave_and_restore(page, scope, source, evidence)
                assert not attempts
                checkpoint('CHECKRETRY')
            else:
                expect(code).to_have_value(source)
                code.fill(answer)
            get('practice-editor-run').click()
            expect(get('practice-editor-results')).to_have_text(f'{passed} / 3 통과', timeout=30_000)
            expect(get('practice-editor-case')).to_have_count(3)
            _capture(get('practice-editor'), evidence, f'practice-{passed}')
            get('practice-editor-use').click()
            assert len(attempts) == version - 1
            sid = _confirm_submission(page, article, scope + '/submissions', answer, score, previous)
            assert sid not in submissions and attempts == [scope + '/submissions'] * version
            submissions.append(sid)
            expect(article).to_contain_text(f'버전 {version}')
            if version == 1:
                first = article.get_by_test_id('first-correction')
                expect(first).to_contain_text('수정할 항목 2개')
                _capture(article, evidence, 'score-60')
                article.get_by_role('button', name=re.compile('^평가 항목')).first.click()
                failed = article.locator('details[data-status][open]')
                expect(failed).to_have_count(2)
                public = failed.filter(has_text='31분을 이용하면')
                expect(public).to_contain_text('입력: 31')
                expect(public).to_contain_text('예상 출력: 500')
                # The private case may give a learning hint, but no private IO.
                hidden = failed.filter(has_text='40분과 41분을 각각 입력')
                expect(hidden).to_be_visible()
                expect(hidden).not_to_contain_text('입력:')
                expect(hidden).not_to_contain_text('예상 출력:')
                expect(hidden).not_to_contain_text('세 구간을 채운 뒤 남은 시간')
                _capture(article, evidence, 'feedback')
                if on_feedback is not None:
                    on_feedback()
                    page.bring_to_front()
                article.get_by_text('과제로 돌아가기', exact=True).click()
                expect(opened).to_contain_text('이어서 실습')
            else:
                expect(article.get_by_text('+40점', exact=True)).to_be_visible()
                expect(article.get_by_test_id('first-correction')).to_have_count(0)
                _capture(article, evidence, 'score-100')
        assert page.evaluate('localStorage.length === 0 && sessionStorage.length === 0')
        return dict(scores=[60, 100], previous_best=60, submissions=len(submissions),
                    feedback=True, practice_passed=[2, 3], autosave_restored=True,
                    official_submissions_from_autosave=0)
    finally:
        page.remove_listener('request', track)
