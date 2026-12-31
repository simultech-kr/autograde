"""Synthetic, loopback-only lesson run by the instructor's '수업 점검' button."""
from urllib.parse import urlsplit


def run(trial, notify, *, customize=None):
    from playwright.sync_api import expect

    if not trial.check or urlsplit(trial.origin).hostname != '127.0.0.1' or trial.admin.list_drafts(trial.course):
        raise RuntimeError("Disposable class required")
    trial.smoke()
    teacher, a, b = (trial.views[k] for k in ('teacher', 'a', 'b'))
    notify('AUTHOR')
    teacher.bring_to_front()
    teacher.get_by_role('link', name='새 과제 등록', exact=True).click()
    entry = teacher.locator('[data-workshop="python-bicycle"]')
    if customize is None:
        partial, solution = [(trial.materials / f).read_text(encoding='utf-8') for f in ('1-60.py', '2-100.py')]
        unit = 10
        entry.get_by_role('button', name='예제 초안 만들기').click()
    else:
        partial, solution, unit = customize(teacher)
    teacher.locator('[name=trusted_code]').check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    expect(teacher.locator('[data-student-preview-link]')).to_be_visible(timeout=120_000)
    publish = teacher.locator('form[action$="/publish"]')
    for selector in ('[name=delivery][value=browser]', '[name=confirm_practice]', '[name=confirm_web]', '[name=confirm]'):
        publish.locator(selector).check()
    publish.locator('button[type=submit]').click()
    expect(teacher.locator('#browser-setup')).to_contain_text('2/2')
    assignment = urlsplit(teacher.url).path.split('/')[-1]
    card = f'article[data-assignment="{assignment}"]'

    def open_course(page):
        page.bring_to_front()
        postpone = page.get_by_role('button', name='나중에 선택하고 닫기')
        page.add_locator_handler(postpone, lambda: postpone.click())
        page.reload()
        expect(page.locator(card)).to_be_visible(timeout=20_000)

    notify('SAVE')
    open_course(a)
    get = a.get_by_test_id
    get('practice-open').click()
    get('practice-editor-code').fill(partial)
    get('practice-draft-open').click()
    get('practice-draft-save').click()
    expect(get('practice-draft-status')).to_contain_text('저장 시각')
    a.close()
    open_course(b)
    expect(b.get_by_test_id('practice-draft-available')).to_have_count(0)
    trial.control.bring_to_front()
    trial.control.locator('#a').click()
    expect(trial.control.locator('#status')).to_contain_text('학생 A')
    a = trial.views['a']
    open_course(a)
    get = a.get_by_test_id
    expect(get('practice-draft-available')).to_be_visible()
    get('practice-open').click()
    get('practice-draft-open').click()
    get('practice-draft-restore').click()
    get('practice-draft-confirm').click()
    expect(get('practice-editor-code')).to_have_value(partial)
    get('practice-draft-close').click()
    for score, examples in ((60, 2), (100, 3)):
        notify('FIRST' if score == 60 else 'RETRY')
        if score == 100:
            a.get_by_text('과제로 돌아가기', exact=True).click()
            get('practice-open').click()
            get('practice-editor-code').fill(solution)
        get('practice-editor-run').click()
        expect(get('practice-editor-results')).to_have_text(f'{examples} / 3 통과', timeout=30_000)
        get('practice-editor-use').click()
        get('web-submission-confirm').check()
        with a.expect_response('**/assignments/*/submissions') as response:
            get('web-submission-send').click()
        if response.value.status != 202:
            raise RuntimeError("Receipt not issued")
        article = a.locator('article[data-score-assignment]')
        expect(article.locator('dd').first).to_have_text(f'{score} / 100점', timeout=60_000)
        if score == 60:
            expect(article.get_by_test_id('first-correction')).to_contain_text(f'1 // {unit}')
        else:
            expect(article.locator('dd').nth(1)).to_have_text('60 / 100점')
    teacher.bring_to_front()
    teacher.get_by_role('link', name='이 과제의 제출·미제출 명단', exact=True).click()
    rows = teacher.get_by_test_id('result-row')
    expect(rows).to_have_count(2)
    submitted = rows.filter(has_text='990001')
    expect(submitted.get_by_test_id('current-score')).to_contain_text('100 / 100점')
    expect(submitted.get_by_test_id('previous-best')).to_contain_text('60 / 100점')
    expect(submitted).to_contain_text('누적 제출 2회')
    expect(rows.filter(has_text='990002')).to_contain_text('미제출')
    if not trial.active() or trial.errors:
        raise RuntimeError("Class check failed")
