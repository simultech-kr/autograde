"""The classic student portal must reach old assignments and submissions without an IDE."""
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
import re
from urllib.parse import urlencode

import pytest

from autograde import student_records
from autograde.student_scores_view import page_links
from test_course_portal import claim, connect, portal, request
from test_student_portal_home import portal_login, submit
from test_student_workbench_api import make_result


RESULTS = '/courses/come3105/results'
TASK = 'asn_come3105'
ALL = RESULTS + '?kind=assignments&page=1'
HISTORY = RESULTS + '?kind=history&page=1'
TARGET = HISTORY + '&assignment=' + TASK


def _page(web, cookie, path, expected=200):
    status, headers, raw = request(web, path, cookie=cookie)
    assert status == expected
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Type'].startswith('text/html')
    text = raw.decode()
    assert 'NOT_PUBLIC' not in text and '/private/grader' not in text
    return text


def _follow(text, label):
    links = re.findall(r'<a [^>]*href="([^"]+)"[^>]*>' + re.escape(label) + '</a>', text)
    assert links and len(set(links)) == 1
    return unescape(links[0])


class _JumpForms(HTMLParser):
    """Read the actual form controls a browser submits, including encoded values."""
    def __init__(self, text):
        super().__init__()
        self.forms = []
        self.active = None
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        assert 'onfocus' not in attrs and 'onclick' not in attrs
        if tag == 'form' and attrs.get('class') == 'records-jump':
            self.active = {'form': attrs, 'fields': {}}
            self.forms.append(self.active)
        elif self.active is not None:
            if tag == 'input':
                name = attrs['name']
                assert name not in self.active['fields']
                self.active['fields'][name] = attrs['value']
                if name == 'page':
                    self.active['number'] = attrs
                else:
                    assert attrs['type'] == 'hidden'
            elif tag in ('label', 'button'):
                self.active[tag] = attrs

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = None


def _jump(text, target, pages, *, current=1):
    forms = _JumpForms(text).forms
    assert len(forms) == 2
    assert forms[0]['number']['id'] != forms[1]['number']['id']
    assert forms[0]['fields'] == forms[1]['fields']
    for values in forms:
        form, field = values['form'], values['number']
        assert form['method'] == 'get' and form['action'] == RESULTS
        assert values['label']['for'] == field['id'] and 'required' in field
        assert f'id="{field["aria-describedby"]}"' in text
        assert field['type'] == 'number' and field['inputmode'] == 'numeric'
        assert (field['min'], field['max'], field['step'], field['value']) == ('1', str(pages), '1', str(current))
        assert values['button']['type'] == 'submit'
    return RESULTS + '?' + urlencode(forms[0]['fields'] | {'page': str(target)})


def test_jump_escapes_form_fields_and_never_copies_unrelated_inputs():
    unsafe = 'x" onfocus="bad&<>'
    data = dict(page=1, total=21, page_size=20, kind='history', assignment_id=unsafe,
                version=unsafe, csrf='PRIVATE', student_key='PRIVATE')
    html = page_links('come3105', data)
    assert 'PRIVATE' not in html and ' onfocus="' not in html
    form, = _JumpForms(html).forms
    assert form['fields'] == {'kind': 'history', 'page': '1', 'assignment': unsafe, 'version': unsafe}


def test_closed_assignments_beyond_the_home_window_remain_reachable(portal):
    web, _, services, _, _ = portal
    state = services['come3105'].state
    original = state.get_bundle_assignment(TASK)
    fields = ('course_key', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
              'assessment_digest', 'runner_image', 'rubric_version', 'max_score')
    due = datetime.now(timezone.utc) - timedelta(days=2)
    for index in range(100):
        key = f'old{index:03}'
        state.register_bundle_assignment_release(assignment_id=key, assignment_key=key, release_id='v1',
            title=f'마감 실습 <{index:03}>', result_policy='immediate', ready=True, due_at=due,
            **{field: getattr(original, field) for field in fields})
    token, (_, _, raw) = portal_login(web, 'results')
    home = raw.decode()
    assert '마감 실습 &lt;099&gt;' not in home
    assert _follow(home, '전체 과제 보기') == ALL
    assert _follow(home, '전체 제출 이력 보기') == HISTORY
    assert 'IDE에서 확인하세요' not in home
    assert _follow(_page(web, token, '/courses/come3105/portal'), '전체 과제 보기') == ALL
    path, seen = ALL, []
    for page in range(1, 7):
        body = _page(web, token, path)
        assert f'{page} / 6페이지' in body
        assert '내 점수로 돌아가기' in body
        seen.extend(re.findall(r'data-score-assignment="([^"]+)"', body))
        if page == 1:
            last = _page(web, token, _jump(body, 6, 6))
            assert '6 / 6페이지' in last and '마감 실습 &lt;099&gt;' in last
            assert '1 / 6페이지' in _page(web, token, _jump(last, 1, 6, current=6))
            _page(web, token, _jump(body, 7, 6), 400)
        if page < 6:
            path = _follow(body, '다음 페이지')
            assert f'page={page+1}&version=' in path
    assert len(seen) == len(set(seen)) == 101
    assert '마감됨 · 공식 제출 전' in body
    assert '마감 실습 &lt;099&gt;' in body and '마감 실습 <099>' not in body
    assert '다음 페이지' not in body
    assert '5 / 6페이지' in _page(web, token, _follow(body, '이전 페이지'))
    assert '아직 공식 제출한 기록이 없습니다' in _page(web, token, HISTORY + '&assignment=old099')
    assert not _JumpForms(_page(web, token, HISTORY)).forms


def test_past_receipt_detail_latest_best_and_changed_record_recovery(portal, tmp_path):
    web, ide, services, _, _ = portal
    first = make_result(portal, tmp_path)
    token = connect(ide, claim(web, 'come3105'))[1]['access_token']
    for number in range(2, 21):
        submit(portal, tmp_path, number=number, token=token, score=1, published=True)
    submit(portal, tmp_path, number=21, token=token)
    cookie, _ = portal_login(web, 'results')
    assignments = _page(web, cookie, ALL)
    assert '점수 미확정' in assignments and '3 / 10점' in assignments
    assert 'IDE 수락' in assignments and 'href="#current-' not in assignments
    assert _follow(assignments, '이 과제 제출 이력') == TARGET
    focused = _page(web, cookie, TARGET)
    assert first not in focused and 'come3105 실습' in focused
    older = _follow(focused, '다음 페이지')
    assert _jump(focused, 2, 2) == older
    assert 'page=2&assignment=asn_come3105&version=' in older
    all_history = _page(web, cookie, HISTORY)
    assert 'assignment=' not in _jump(all_history, 2, 2)
    assert first in _page(web, cookie, _jump(all_history, 2, 2))
    second = _page(web, cookie, older)
    assert first in second and '버전 1' in second and '3 / 10점' in second
    assert _follow(second, '채점 상세 보기') == RESULTS + '/' + first
    assert '출력 마지막 줄' in _page(web, cookie, _follow(second, '채점 상세 보기'))
    assert '1 / 2페이지' in _page(web, cookie, _follow(second, '이전 페이지'))
    submit(portal, tmp_path, number=22, token=token)
    changed = _page(web, cookie, older, 409)
    assert first not in changed and _follow(changed, '첫 페이지부터 다시 보기') == TARGET
    state = services['come3105'].state
    state.set_bundle_assignment_availability(TASK, course_key='come3105', ready=False)
    hidden = _page(web, cookie, older, 404)
    assert first not in hidden and 'come3105 실습' not in hidden and '3 / 10점' not in hidden


@pytest.mark.parametrize('query', ['?page=2', '?kind=history&page=2', '?kind=history&version=bad',
                                   '?kind=assignments&assignment=' + TASK, '?kind=history&student_id=2'])
def test_bad_record_request_never_falls_back_to_the_latest_page(portal, query):
    web = portal[0]
    cookie, _ = portal_login(web, 'results')
    status, _, raw = request(web, RESULTS + query, cookie=cookie)
    assert status == 400 and b'data-score-assignment' not in raw


def test_revocation_during_page_read_drops_the_whole_response(portal, monkeypatch):
    web, _, _, adapter, _ = portal
    cookie, _ = portal_login(web, 'results')
    read = student_records.read_records

    def revoke(*args):
        rows = read(*args)
        assert rows['assignments']
        members = adapter.members.store
        members.change_password(members.account('20260001'), 'student-pass-2026', 'changed-password')
        return rows

    monkeypatch.setattr(student_records, 'read_records', revoke)
    text = _page(web, cookie, ALL, 403)
    assert TASK not in text and '20260001' not in text and 'come3105 실습' not in text
