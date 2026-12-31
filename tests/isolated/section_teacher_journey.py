"""Real HTTPS instructor journey for the disposable two-section Python classroom."""
from importlib.resources import files
from pathlib import Path
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect


TITLE = '캠퍼스 자전거 대여료 계산하기'


def _origin(page):
    url = urlsplit(page.url)
    if not __debug__ or url.scheme != 'https' or url.hostname != '127.0.0.1' or not url.port:
        raise ValueError('Use the disposable loopback HTTPS classroom with checks enabled.')
    return f'https://127.0.0.1:{url.port}'


def _capture(locator, evidence, name):
    if evidence:
        destination = Path(evidence) / f'teacher-{name}.png'
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(destination)
        locator.screenshot(path=destination, animations='disabled')


def publish_copy(page, admin, target, *, evidence=None):
    """Use the copied draft's actual form controls, including each publication consent."""
    origin = _origin(page)
    draft, = admin.list_drafts(target)
    assert draft['visibility'] == 'draft' and draft['result_policy'] == 'after_deadline'
    assert draft['title'] == TITLE and not draft['published_assignment_id']
    base = f'/courses/{target}/instructor'
    assert urlsplit(page.url).path == f'{base}/drafts/{draft["draft_id"]}'
    problem = page.locator('#draft-problem')
    policy = problem.locator('[name=result_policy]')
    expect(policy).to_have_value('after_deadline')
    policy.select_option('immediate')
    problem.get_by_role('button', name='문제·일정 저장', exact=True).click()
    expect(page.locator('[data-draft-revision]')).to_have_text(str(draft['revision'] + 1))
    expect(policy).to_have_value('immediate')
    updated = admin.get_draft(target, draft['draft_id'])
    assert updated['result_policy'] == 'immediate' and updated['due_at'] == draft['due_at']
    assert not updated['can_publish'] and not updated['published_assignment_id']
    # Only approve the reviewed fixture pair on the current revision.
    # The validator's negative.py scores 0. The learner later edits partial.py (60).
    materials = files('autograde').joinpath('workshops/python_bicycle/instructor')
    uploaded = admin.python_sources(target, draft['draft_id'], updated['revision'], 'grading')
    if uploaded != {role: materials.joinpath(role + '.py').read_text(encoding='utf-8')
                    for role in ('solution', 'negative')}:
        raise ValueError('The demonstration grading sources differ from the reviewed example.')
    trusted = page.locator('[name=trusted_code]')
    expect(trusted).not_to_be_checked()
    trusted.check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    preview = page.locator('[data-student-preview-link]')
    expect(preview).to_be_visible(timeout=120000)
    validated = admin.get_draft(target, draft['draft_id'])
    assert validated['can_publish'] and not validated['published_assignment_id']
    assert [(case['case'], case['score'], case['passed'])
            for case in validated['latest_check']['details']['cases']] == [
        ('solution', 100, True), ('negative', 0, True)]
    with page.context.expect_page() as tab:
        preview.click()
    student_view = tab.value
    try:
        expect(student_view.locator('[data-preview-readme]')).to_contain_text('# ' + TITLE)
        starter = files('autograde').joinpath('workshops/python_bicycle/starter/main.py').read_text(encoding='utf-8')
        assert student_view.locator('[data-preview-source]').text_content() == starter
        expect(student_view.locator('[data-browser-readiness]')).to_contain_text('3/3')
        expect(student_view.locator('.preview-heading')).to_contain_text('채점 직후 공개')
        expect(student_view.locator('[data-preview-result] .preview-score strong')).to_have_text('0 / 100점')
        assert '세 구간을 채운 뒤 남은 시간' not in student_view.content()
        _capture(student_view.locator('[data-browser-readiness]'), evidence, 'readiness')
    finally:
        student_view.close()
    page.bring_to_front()
    publish = page.locator('form[action$="/publish"]')
    expect(publish.locator('[name=delivery][value=ide]')).to_be_checked()
    publish.locator('[name=delivery][value=browser]').check()
    for name in ('confirm_practice', 'confirm_web', 'confirm'):
        box = publish.locator(f'[name={name}]')
        expect(box).not_to_be_checked()
        box.check()
    _capture(publish, evidence, 'publish')
    publish.get_by_role('button', name='과제와 브라우저 실습 함께 공개', exact=True).click()
    expect(page.locator('#browser-setup')).to_contain_text('2/2')
    page.get_by_role('link', name='학생 수령 안내 확인').click()
    expect(page.locator('#student-handoff')).to_contain_text(TITLE)
    link = page.locator('[data-handoff-url]').input_value()
    assignment_id = admin.get_draft(target, draft['draft_id'])['published_assignment_id']
    assert assignment_id and urlsplit(page.url).path == f'{base}/assignments/{assignment_id}'
    assert link == f'{origin}/app/student?course_key={target}&assignment={assignment_id}'
    return link, assignment_id


def check_results(page, target, assignment_id, student_key, *, evidence=None):
    """Verify the student roster, score history and submitted code comparison in the UI."""
    page.bring_to_front()
    details = f'{_origin(page)}/courses/{target}/instructor/assignments/{assignment_id}'
    assert page.goto(details).ok
    panel = page.locator('#case-insights')
    for label in ('집계 대상', '최신 제출 만점', '재제출로 만점 달성'):
        expect(panel.locator('dl > div').filter(has_text=label).locator('dd')).to_have_text('1명')
    _capture(panel, evidence, 'insights')
    page.get_by_role('link', name='이 과제의 제출·미제출 명단', exact=True).click()
    # The local presenter enables Next.js in both sections. The institution
    # fallback shows the previous high score inside the submission history.
    modern = urlsplit(page.url).path == '/app'
    rows = page.get_by_test_id('result-row') if modern else page.locator('tr[data-result-key]')
    expect(rows).to_have_count(1)
    row = rows.filter(has_text=student_key)
    if modern:
        expect(row.get_by_test_id('current-score')).to_contain_text('100 / 100점')
        expect(row.get_by_test_id('previous-best')).to_contain_text('60 / 100점')
        expect(row).to_contain_text('누적 제출 2회')
    else:
        expect(row).to_contain_text('100 / 100점')
        expect(row).to_contain_text('누적 제출 2건')
    _capture(row, evidence, 'scores')
    row.get_by_role('link', name=re.compile('이력·코드 확인|코드·제출 이력 확인')).click()
    if not modern:
        page.get_by_text('접수 정보와 점수 기준', exact=True).click()
        expect(page.get_by_text('선택한 제출 이전 최고점: 60 / 100')).to_be_visible()
    history = page.locator('#review-history')
    expect(history.locator('tbody tr')).to_have_count(2)
    history.get_by_role('link', name='직전 제출과 코드 비교').click()
    expect(page.locator('.comparison-head')).to_contain_text('+40')
    expect(page.locator('#compare-files .diff-removed').filter(has_text='extra_minutes // 10')).to_be_visible()
    expect(page.locator('#compare-files .diff-added').filter(has_text='(extra_minutes + 9) // 10')).to_be_visible()
    _capture(page.locator('.comparison-grid'), evidence, 'comparison')
    return modern
