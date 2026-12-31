"""Catalog filters and selection actions retain clear, accessible fallbacks."""
from copy import copy
from html import unescape
import re
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

from test_instructor_web import setup, BASE, Forms
from test_instructor_ux import filtered, release
from test_instructor_upload_http import http_setup, download


def links_with_class(body, class_name):
    return [unescape(url) for url in re.findall(r'class="' + class_name + r'" href="([^"]+)"', body)]


def test_filter_chips_remove_one_condition_and_reset_pagination(setup):
    browser, state, *_ = setup
    release(state)
    page = filtered(browser, q='CLI <Lab>', visibility='open', page='2')
    assert page.status == 200
    chips = links_with_class(page.body, 'catalog-filter-chip')
    assert [dict(parse_qsl(urlsplit(url).query)) for url in chips] == [
        {'visibility': 'open'}, {'q': 'CLI <Lab>'}]
    assert all(urlsplit(url).path == BASE + '/assignments' for url in chips)
    assert 'aria-label="검색어 CLI &lt;Lab&gt; 해제"' in page.body
    assert 'aria-label="공개 · 기간 중 상태 필터 해제"' in page.body
    assert '<input id="q" name="q" type="search"' in page.body
    # Switching catalog scope retains the search term but starts at page one.
    tab = unescape(re.search(r'href="([^"]+)"[^>]*>보관 과제</a>', page.body)[1])
    assert dict(parse_qsl(urlsplit(tab).query)) == {'q': 'CLI <Lab>', 'visibility': 'inactive'}


def test_empty_filtered_results_offer_scoped_reset_and_no_bulk_controls(http_setup):
    server, browser, state, *_ = http_setup
    release(state)
    for query, expected in [
        ('q=missing&visibility=open&page=2', BASE + '/assignments'),
        ('q=missing&visibility=deleted&page=2', BASE + '/assignments?visibility=deleted'),
    ]:
        status, _, body = download(server, BASE + '/assignments?' + query, browser=browser)
        assert status == 200
        html = body.decode()
        reset = unescape(re.search(r'href="([^"]+)">필터 초기화</a>', html)[1])
        assert reset == expected
        assert '<details class="assignment-bulk-panel"' not in html
        assert '<table class="result-table"' not in html
        assert not [form for form in Forms(html).forms if form.get('method') == 'post']
        assert download(server, reset, browser=browser)[0] == 200


def test_bulk_actions_have_a_collapsed_no_javascript_fallback(setup):
    browser, state, *_ = setup
    item = release(state)
    page = filtered(browser)
    controls = re.search(r'<details class="assignment-bulk-panel"([^>]*)>(.*?)</details>', page.body, re.S)
    assert controls and ' open' not in controls[1] and ' hidden' not in controls[1]
    assert '<summary>선택 과제 관리</summary>' in controls[2]
    assert 'value="archive"' in controls[2] and 'value="delete"' in controls[2]
    assert 'aria-describedby="assignment-selection-hint"' in controls[2]
    form = next(form for form in Forms(page.body).forms if 'data-assignment-bulk' in form)
    assert form['action'] == BASE + '/assignments/bulk/preview'
    # A normal checkbox POST still reaches review without running JavaScript.
    response = browser.post(form['action'], action='archive', **{'selected_' + item.assignment_id: 'yes'})
    assert response.status == 200 and '아직 변경하지 않았습니다.' in response.body
    assert state.get_bundle_assignment(item.assignment_id).active


def test_read_only_catalog_keeps_filters_but_omits_mutations(setup):
    browser, state, courses, *_ = setup
    release(state)
    scoped = copy(browser.web)
    scoped.principal = SimpleNamespace(read_only=True)
    _, body = scoped._assignment_list(courses.get_course('come2201'),
        {'q': 'CLI', 'visibility': 'open', 'page': '1'}, {'csrf': browser.csrf})
    assert 'catalog-filter-chip' in body and 'role="search"' in body
    assert 'CLI &lt;Lab&gt;' in body
    assert '새 과제 등록' not in body and 'data-assignment-select' not in body
    assert not [form for form in Forms(body).forms if form.get('method') == 'post']


def test_catalog_keeps_explicit_time_zone_and_duplicate_identity_for_selection(setup):
    browser, state, *_ = setup
    for identity in ('first', 'another'):
        release(state, assignment_id=identity, due_at='2099-01-01T16:10:00Z')
    raw = filtered(browser, q='CLI').body
    assert 'aria-controls="catalog-filters" aria-expanded="true"' in raw
    assert raw.count('<time datetime="2099-01-02T01:10+09:00">2099-01-02 01:10</time>') == 2
    assert raw.count('<div class="catalog-item">') == raw.count('<div class="catalog-name">') == 2
    for number, identity in enumerate(('first', 'another'), 1):
        title = f'과제 {number:02d} · CLI &lt;Lab&gt;'
        label = title + ' · 마감 2099-01-02 01:10 KST'
        assert f'aria-label="{label} 선택"' in raw
        assert f'aria-label="제출 현황 보기 · {label} · 제출·미제출 명단"' in raw
        assert f'aria-label="{label}">{title}</a>' in raw
        detail = browser.get(BASE + '/assignments/' + identity)
        assert detail.status == 200 and title in detail.body
    assert '과제 구분' not in raw and 'class="meta catalog-identity"' not in raw
    assert 'aria-controls="catalog-filters" aria-expanded="false"' in filtered(browser).body


def test_catalog_same_title_different_deadlines_do_not_repeat_the_date_in_the_title(setup):
    browser, state, *_ = setup
    release(state, assignment_id='untimed')
    release(state, assignment_id='timed', due_at='2099-01-01T16:10:00Z')
    html = filtered(browser).body
    assert '<div class="meta catalog-identity">' not in html
    assert '<div class="cell-value">마감 없음</div>' in html
    assert '과제 01 · CLI &lt;Lab&gt; · 마감일 미설정 선택' in html
    assert '과제 02 · CLI &lt;Lab&gt; · 마감 2099-01-02 01:10 KST 선택' in html
