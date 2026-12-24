"""Chrome checks for the Mac course ZIP picker, including delayed responses."""
import pytest

from autograde import instructor_term_import as transfer, instructor_web as web


def _page():
    course = dict(name="파이썬 실습", code="PY101", course_key="py101", section="01")
    fragment = transfer._page(web.InstructorWeb, course, {"csrf": "fake-csrf"})
    styles = (web._STYLE + web.THEME_CSS + web.RESPONSIVE_CSS + web.PORTAL_STYLE
              + web.DESIGN_STYLE + web.ASSIGNMENT_STYLE + fragment.styles)
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><style>' + styles + '</style>'
            '<body class="responsive-instructor"><main>' + fragment.body + '</main>'
            + transfer.SCRIPT_TAG + web.SCRIPT_TAG + '</body></html>')


# Do not honor the abort signal here. An old body can finish parsing even after
# a fresh preview is visible, and neither its data nor its error may replace it.
MOCK = """() => {
  Date.now = () => Date.parse('2031-01-01T15:00:00Z');
  window.requests = [];
  window.fetch = (url, options) => new Promise(resolve => {
    const body = options.body;
    requests.push({name:body.get('file').name, keys:[...body.keys()].sort(),
      csrf:body.get('csrf'), mode:body.get('preview'), signal:options.signal, resolve});
  });
  window.saved = [];
  document.querySelector('form').addEventListener('submit', event => {
    if (!event.defaultPrevented) saved.push(Object.fromEntries(new FormData(event.target)));
    event.preventDefault();
  });
}"""


def _response(available=2):
    sample = dict(index=0, title='주문 <b>수량</b>', lesson=None, blocked='', test_count=5, max_score=100,
                  scheduled=True, complete=True, template=False, requires_deadline=False)
    return dict(preview=dict(sha256='b' * 64, available=available, items=[
        sample, dict(sample, index=1, title='미완성', complete=False, test_count=0, max_score=0),
        dict(sample, index=2, title='중복', blocked='이미 가져온 과제입니다.'),
        dict(sample, index=3, title='반복문', lesson='02-signal', requires_deadline=True),
    ]))


def _reply(page, result, status=200, index=-1):
    page.evaluate("""async ([index, result, status]) => {
      requests.at(index).resolve(new Response(JSON.stringify(result), {status}));
      await new Promise(done => setTimeout(done, 0));
    }""", [index, result, status])


def _choose(page, name='course.zip', data=b"synthetic"):
    page.locator('[name=file]').set_input_files(dict(name=name, mimeType='application/zip', buffer=data))


@pytest.fixture
def page(request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip('Pass --python-editor-browser chrome with Playwright')
    from playwright.sync_api import sync_playwright

    with sync_playwright() as engine, engine.chromium.launch(channel=channel) as browser:
        tab = browser.new_page(timezone_id="America/Los_Angeles", viewport={"width": 320, "height": 680})
        tab.set_default_timeout(3000)
        errors = []
        tab.on("pageerror", lambda error: errors.append(str(error)))
        tab.route("**/*", lambda route: route.fulfill(content_type="text/html", body=_page()))
        tab.goto("https://portal.test/course")
        tab.evaluate(MOCK)
        yield tab
        assert not errors


def test_selection_capacity_and_korean_deadline(page):
    from playwright.sync_api import expect

    ui = page.locator
    key = ui('[name=creation_key]').input_value()
    _choose(page)
    ui('[data-term-preview]').press('Enter')
    assert page.evaluate('requests[0].keys') == ['csrf', 'file', 'preview']
    assert page.evaluate('[requests[0].name, requests[0].csrf, requests[0].mode]') == [
        'course.zip', 'fake-csrf', 'yes']
    _reply(page, _response())
    expect(ui('[name=selection]')).to_have_value('0,3')
    expect(ui('[data-term-item="2"]')).to_be_disabled()
    expect(ui('[data-term-item="1"]')).not_to_be_checked()
    expect(ui('[data-term-summary] b')).to_have_count(0)
    expect(ui('[data-term-summary]')).to_contain_text('<b>수량</b>')
    expect(ui('[data-term-summary]')).to_contain_text('미완성')
    expect(ui('[data-term-summary]')).to_contain_text('02회 실습')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    ui('[data-term-all]').press('Enter')
    expect(ui('[name=selection]')).to_have_value('0,1,3')
    expect(ui('[data-term-message]')).to_contain_text('부족')
    ui('[data-term-none]').click()
    expect(ui('[name=selection]')).to_have_value('')
    expect(ui('[name=due_at]')).to_be_disabled()
    ui('[data-term-item="3"]').press('Space')
    due, confirm, submit = ui('[name=due_at]'), ui('[name=confirmed]'), ui('[type=submit]')
    expect(due).to_be_visible()
    due.fill('2031-01-02T00:00')  # Exactly the current instant in Korea, still future in Los Angeles.
    expect(ui('[data-term-message]')).to_contain_text('현재보다 늦은')
    expect(submit).to_be_disabled()
    due.fill('2031-01-02T00:01')
    expect(submit).to_be_disabled()
    confirm.check()
    expect(submit).to_be_enabled()
    submit.click()
    assert page.evaluate("saved.map(x => [x.confirmed,x.selection,x.review_sha256,x.creation_key,x.due_at])") == [
        ["yes", "3", "b" * 64, key, "2031-01-02T00:01"]]
    ui('[data-term-item="3"]').uncheck()
    ui('[data-term-item="1"]').check()
    expect(confirm).not_to_be_checked()
    expect(due).to_be_disabled()
    expect(ui('[data-term-controls]')).to_contain_text("미완성 과제 1개")
    confirm.check()
    submit.click()
    assert page.evaluate("[saved[1].selection, 'due_at' in saved[1]]") == ["1", False]


def test_search_bulk_selection_cannot_confirm_hidden_rows(page):
    from playwright.sync_api import expect

    _choose(page)
    ui = page.locator
    ui('[data-term-preview]').click()
    result = _response(100)
    first = result['preview']['items'][0]
    result['preview']['items'] = [dict(first, index=i, title=f"Python 과제 {i:02}") for i in range(100)]
    _reply(page, result)
    search = page.get_by_label("과제명 검색")
    confirm = ui('[name=confirmed]')
    confirm.check()
    search.fill("python 과제 9")
    search.press("Enter")
    assert page.evaluate('saved.length') == 0
    expect(ui('[data-term-entry]:visible')).to_have_count(10)
    expect(confirm).not_to_be_checked()
    expect(confirm).to_be_disabled()
    expect(ui('[data-term-controls]')).to_contain_text('90개가 선택')
    ui('[data-term-none]').click()
    expect(ui('[name=selection]')).to_have_value(','.join(str(i) for i in range(90)))
    page.get_by_role('button', name='검색 지우기').click()
    ui('[data-term-none]').click()
    search.fill('없는 항목')
    expect(ui('[data-term-all]')).to_be_disabled()
    search.fill('과제 9')
    ui('[data-term-all]').click()
    confirm.check()
    ui('[type=submit]').click()
    assert page.evaluate('saved[0].selection') == ','.join(str(i) for i in range(90, 100))
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_file_change_drops_old_response_and_stale_confirmation(page):
    from playwright.sync_api import expect

    ui = page.locator
    _choose(page)
    ui('[data-term-preview]').click()
    _choose(page, data=b"replacement")
    assert page.evaluate('requests[0].signal.aborted')
    ui('[data-term-preview]').click()
    _reply(page, _response())
    ui('[data-term-item="3"]').uncheck()
    ui('[name=confirmed]').check()
    _reply(page, {'message': '늦은 응답'}, 400, 0)
    expect(ui('[data-term-status]')).to_contain_text('확인 완료')
    expect(ui('[name=selection]')).to_have_value('0')
    expect(ui('[type=submit]')).to_be_enabled()
    _choose(page, data=b'changed')
    expect(ui('[name=review_sha256]')).to_have_value('')
    expect(ui('[data-term-summary]')).to_be_hidden()
    expect(ui('[name=confirmed]')).not_to_be_checked()
    page.evaluate('document.querySelector("form").requestSubmit()')
    assert page.evaluate('saved.length') == 0


def test_errors_and_capacity_do_not_allow_submission(page, tmp_path):
    from playwright.sync_api import expect

    ui = page.locator
    for file, data in [('empty.zip', b''), ('bad.txt', b'bad')]:
        _choose(page, file, data)
        expect(ui('[data-term-preview]')).to_be_disabled()
        expect(ui('[data-term-status]')).to_contain_text('64 MiB')
    for extra in (1, 0):
        path = tmp_path / f'boundary-{extra}.zip'
        with path.open('xb') as stream:
            stream.truncate((64 << 20) + extra)
        ui('[name=file]').set_input_files(path)
        assert ui('[data-term-preview]').is_disabled() == bool(extra)
    assert page.evaluate('requests.length') == 0
    _choose(page)
    malformed = _response()
    malformed["preview"]["items"][2]["index"] = 0
    for code, payload, text in [(200, malformed, '확인 결과'), (413, {}, '413'), (503, {}, '잠시 후'),
                               (400, {'message': '<b>손상</b>'}, '<b>손상</b>'), (403, {}, '수업 권한')]:
        ui('[data-term-preview]').click()
        _reply(page, payload, code)
        expect(ui('[data-term-status]')).to_contain_text(text)
        expect(ui('[data-term-status] b')).to_have_count(0)
        expect(ui('[type=submit]')).to_be_disabled()
    ui('[data-term-preview]').click()
    _reply(page, _response(0))
    expect(ui('[data-term-item]:enabled')).to_have_count(0)
    expect(ui('[data-term-message]')).to_contain_text('자리가 없습니다')
    expect(ui('[type=submit]')).to_be_disabled()


def _weekly(page, data=None):
    ui = page.locator
    _choose(page)
    ui('[data-term-preview]').click()
    _reply(page, data or _response())
    ui('[data-week-toggle]').check()
    ui('#week-open').fill('2031-03-03T08:10')
    ui('#week-due').fill('2031-03-03T09:50')
    ui('[data-week-build]').click()
    return ui


def test_weekly_preview_uses_selected_order_kst_and_handles_a_holiday(page):
    from playwright.sync_api import expect

    ui = _weekly(page)
    # The browser is in Los Angeles and crosses the daylight-saving boundary.
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    expect(ui('[name=due_at]')).to_be_disabled()
    expect(ui('[data-week-row]')).to_have_count(2)
    expect(ui('[data-week-row="0"]')).to_contain_text('주문 <b>수량</b>')
    expect(ui('[data-week-row="0"] b')).to_have_count(0)
    expect(ui('#term-open-1-note')).to_have_text('2031-03-10 (월) 08:10 KST')
    ui('#term-close-0').fill('2031-03-11T13:25')
    expect(ui('[data-week-tip]')).to_contain_text('2031-03-11 13:25')
    ui('#term-close-0').fill('2031-03-03T09:50')
    confirm = ui('[name=confirmed]')
    confirm.check()
    row = ui('[data-week-row="3"]')
    row.get_by_role('button', name='여기부터 1주 앞당기기').click()
    expect(ui('[data-week-tip]')).to_contain_text('바뀌지 않았습니다')
    expect(ui('#term-open-1')).to_have_value('2031-03-10T08:10')
    row.get_by_role('button', name='여기부터 1주 미루기').click()
    expect(confirm).not_to_be_checked()
    expect(ui('#term-open-1')).to_have_value('2031-03-17T08:10')
    ui('#term-close-1').fill('2031-03-17T08:10')
    expect(confirm).to_be_disabled()
    expect(ui('[name=schedule]')).to_be_disabled()
    expect(row).to_contain_text('제출 마감은 수령 시작보다 늦어야')
    ui('#term-close-1').fill('2031-03-17T11:45')
    confirm.check()
    ui('[type=submit]').click()
    assert page.evaluate('saved.map(x => [x.selection, "due_at" in x, x.schedule])') == [[
        '0,3', False, '0@2031-03-03T08:10/2031-03-03T09:50,3@2031-03-17T08:10/2031-03-17T11:45']]


def test_edited_schedule_requires_review_after_file_date_or_selection_change(page):
    from playwright.sync_api import expect

    ui = _weekly(page)
    plan = ui('[name=schedule]')
    confirm = ui('[name=confirmed]')
    ui('#term-close-1').fill('2031-03-10T12:30')
    confirm.check()
    ui('[data-term-item="0"]').uncheck()
    expect(confirm).not_to_be_checked()
    expect(confirm).to_be_disabled()
    expect(plan).to_be_disabled()
    expect(plan).to_have_value('')
    expect(ui('[data-week-tip]')).to_contain_text('다시 배치')
    ui('[data-term-item="0"]').check()
    expect(ui('#term-close-1')).to_have_value('2031-03-10T12:30')
    ui('#week-open').fill('2031-01-02T00:00')
    expect(ui('[data-week-build]')).to_be_disabled()
    ui('#week-open').fill('2031-03-04T09:00')
    expect(ui('[data-week-tip]')).to_contain_text('마감')
    ui('#week-due').fill('2031-03-05T12:00')
    expect(plan).to_be_disabled()
    ui('[data-week-build]').click()
    expect(ui('#term-close-1')).to_have_value('2031-03-12T12:00')
    confirm.check()
    ui('[data-week-toggle]').uncheck()
    expect(confirm).not_to_be_checked()
    expect(plan).to_be_disabled()
    expect(ui('[name=due_at]')).to_be_visible()
    ui('[name=due_at]').fill('2031-05-31T18:00')
    confirm.check()
    ui('[type=submit]').click()
    assert page.evaluate('saved.map(x => ["schedule" in x, x.due_at])') == [[False, '2031-05-31T18:00']]
    _choose(page, data=b'changed')
    expect(plan).to_be_disabled()
    expect(ui('#week-open')).to_have_value('')
    expect(ui('[data-week-row]')).to_have_count(0)


def test_weekly_preview_bounds_and_last_date_for_a_full_class(page):
    from playwright.sync_api import expect

    data = _response(100)
    sample = data['preview']['items'][0]
    data['preview']['items'] = [dict(sample, index=i, title=f'파이썬 {i}') for i in range(100)]
    ui = _weekly(page, data)
    expect(ui('[data-week-row]')).to_have_count(100)
    expect(ui('#term-open-99')).to_have_value('2033-01-24T08:10')
    expect(ui('[name=confirmed]')).to_be_enabled()
    assert len(ui('[name=schedule]').input_value()) == 3689
    ui('#week-open').fill('9999-12-31T09:00')
    ui('#week-due').fill('9999-12-31T18:00')
    expect(ui('[data-week-build]')).to_be_disabled()
    expect(ui('[data-week-tip]')).to_contain_text('마지막 주')
    expect(ui('[name=schedule]')).to_be_disabled()
    expect(ui('[name=confirmed]')).to_be_disabled()
