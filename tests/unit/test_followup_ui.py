"""The selected feedback, its published results and its assignment are separate scopes."""
from html.parser import HTMLParser
import sqlite3
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from autograde import instructor_guidance_followup as page
from autograde.platform_state import PlatformAccessDenied, PlatformNotFound


COURSE = dict(course_key='python', code='PY', name='파이썬', section='2', status='active')
BASE = '/courses/python/instructor'
TOKEN = 'SIGNED_RECEIPT'
FORM = dict(assignment_id='cycle', batch=TOKEN)
AT = '2026-01-01T00:00:00.000000Z'
BATCH = dict(case_filter='failed:3', count=3, actor='PRIVATE_ACTOR', at=AT, proof='PRIVATE_PROOF')


class Links(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.items = []
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.items.append(dict(attrs))

    def get(self, **attrs):
        item, = [link for link in self.items if attrs.items() <= link.items()]
        return item['href']


def _row(student, focus=None, score=None, *, status='waiting', ack=False):
    return dict(student_key=student, focus=focus, status=status, delta=None if score is None else score-60,
                acknowledged_at=AT if ack else None, updated_at=AT, submission_id='bsub_'+student,
                version=1, score=60, latest_id='bsub_new_'+student if status != 'waiting' else None,
                latest_version=2, latest_score=score, latest_received_at=AT if status != 'waiting' else None,
                repeated=[], resolved=[], regressed=[])


@pytest.fixture
def ui():
    return SimpleNamespace(principal=None, _guidance_state=object(), _base=lambda course: BASE,
                           next_ui_policy=lambda: {'python'})


@pytest.fixture
def members(monkeypatch):
    rows = [_row('no_reply'), _row('alice', 'failed', 80, status='improved', ack=True),
            _row('bob', 'passed', 40, status='declined')]

    def fetch(state, course, assignment, *, batch):
        assert course == 'python' and assignment == 'cycle' and batch['proof'] == BATCH['proof']
        return dict(title='자전거 <과제>', evaluation='40 < 41 & 42', rows=rows)

    monkeypatch.setattr(page, 'read_followup', fetch)
    return rows


def test_target_outcome_independent_of_score_and_confirmation(ui, members):
    result = page.handle(ui, COURSE, FORM, batch=BATCH)
    assert result.status == 200 and result.title == '이번 피드백 이후 변화'
    assert '테스트 3 · 실패' in result.body and '40 &lt; 41 &amp; 42' in result.body
    assert '자전거 &lt;과제&gt;' in result.body and '최대 2시간' in result.body
    assert 'PRIVATE_ACTOR' not in result.body and 'PRIVATE_PROOF' not in result.body
    for label in ('피드백 대상<strong>3명', '학생 확인<strong>1명', '재제출<strong>2명',
                  '해당 항목 통과<strong>1명', '다시 살펴보기<strong>1명'):
        assert label in result.body
    for view, student in (('review', 'alice'), ('passed', 'bob'), ('waiting', 'no_reply'),
                          ('confirmed', 'alice'), ('improved', 'alice')):
        text = page.handle(ui, COURSE, dict(FORM, view=view), batch=BATCH).body
        assert [r['student_key'] for r in members if r['student_key'] in text] == [student]
        assert f'data-filter="{view}" aria-current="page"' in text


def test_only_scoped_filters_pages_and_refresh_carry_ticket(ui, members, monkeypatch):
    monkeypatch.setattr(page, '_SIZE', 1)
    body = page.handle(ui, COURSE, dict(FORM, view='resubmitted', page='2'), batch=BATCH).body
    links = Links(body)
    refresh = links.get(**{'data-testid': 'followup-refresh'})
    assert parse_qs(urlsplit(refresh).query) == {
        'assignment_id': ['cycle'], 'batch': [TOKEN], 'view': ['resubmitted'], 'page': ['2']}
    assert links.get(**{'data-testid': 'followup-all'}) == BASE + '/submissions/guidance-followup?assignment_id=cycle'
    assert body.count(TOKEN) == sum(TOKEN in a['href'] for a in links.items)
    for link in links.items:
        url = urlsplit(link['href'])
        scoped = url.path.endswith('guidance-followup') and link.get('data-testid') != 'followup-all'
        assert ('batch' in parse_qs(url.query)) is scoped
        assert not url.netloc and 'PRIVATE' not in url.query and 'bsub_' not in url.query
    assert any('view=resubmitted' in a['href'] and 'page=' not in a['href'] and 'data-filter' not in a
               for a in links.items)


@pytest.mark.parametrize(('focus', 'label'), [('unknown', '판정 확인 필요'), ('blocked', '미검사'),
                                              ('failed', '실패')])
def test_unresolved_precheck_is_not_a_score_success(ui, members, focus, label):
    members[1]['focus'] = focus
    body = page.handle(ui, COURSE, dict(FORM, view='review'), batch=dict(BATCH, case_filter='precheck')).body
    assert f'실행 전 점검 · {label}' in body and '점수 상승' in body and '+20점' in body


def test_pending_is_not_counted_as_failed_or_passed_and_does_not_expose_result(ui, members):
    members[1] = _row('alice', 'passed', status='pending')
    body = page.handle(ui, COURSE, dict(FORM, view='pending'), batch=BATCH).body
    assert '결과 대기<strong>1명' in body and '다시 살펴보기<strong>0명' in body
    assert '해당 항목 통과<strong>1명' in body and 'data-focus="pending"' in body
    assert 'data-testid="followup-focus"' not in body and '/compare/' not in body


@pytest.mark.parametrize(('exception', 'status'), [(PlatformNotFound, 404), (sqlite3.Error, 503)])
def test_failed_scope_does_not_disclose_student_or_fall_back(ui, monkeypatch, exception, status):
    def fail(state, course, assignment, *, batch):
        raise exception('PRIVATE_ACTOR')
    monkeypatch.setattr(page, 'read_followup', fail)
    result = page.handle(ui, COURSE, FORM, batch=BATCH)
    assert result.status == status and 'data-testid="followup-all"' in result.body
    assert 'PRIVATE_ACTOR' not in result.body and 'data-testid="followup-row"' not in result.body
    assert (TOKEN in result.body) is (status == 503)


def test_invalid_ticket_never_queries_and_batch_filters_require_scope(ui, monkeypatch):
    monkeypatch.setattr(page, 'read_followup', lambda *a, **kw: pytest.fail('must not fetch'))
    for token in ('', TOKEN):
        result = page.handle(ui, COURSE, dict(FORM, batch=token), batch={})
        assert result.status == 404 and TOKEN not in result.body
        assert '과제 전체 피드백 보기' in result.body
    for query, ticket in ((FORM, None), (dict(assignment_id='cycle'), BATCH),
                          (dict(assignment_id='cycle', view='passed'), None)):
        with pytest.raises(ValueError):
            page.handle(ui, COURSE, query, batch=ticket)
    with pytest.raises(PlatformAccessDenied):
        page.handle(ui, dict(COURSE, status='archived'), FORM, batch=BATCH)


def test_personal_history_paginates_batches_with_distinct_dates_and_links(ui, monkeypatch):
    from autograde import guidance_followup

    ui.principal = SimpleNamespace(role='instructor', user_id='PRIVATE_ACTOR', allows=lambda course: course == 'python')
    ui.secret = b'a' * 32
    form = dict(assignment_id='cycle', view='groups')
    calls = []

    def fetch(state, course, assignment, owner, *, offset, limit):
        assert (course, assignment, owner) == ('python', 'cycle', 'PRIVATE_ACTOR')
        calls.append((offset, limit))
        rows = [dict(BATCH, at=f'2026-01-{day:02d}T00:00:00.000000Z') for day in range(11, 0, -1)]
        return dict(title='자전거 <과제>', groups=rows[offset:offset+limit])

    monkeypatch.setattr(guidance_followup, 'recent_batches', fetch)
    session = dict(sid='SESSION_PRIVATE')
    body = page.handle(ui, COURSE, form, session=session).body
    links = [link for link in Links(body).items if link.get('data-testid') == 'followup-reopen']
    assert len(links) == len({a['href'] for a in links}) == 10
    for number, link in enumerate(links, start=1):
        assert link['aria-label'] == '테스트 3 · 실패 · 3명 변화 보기'
        assert link['aria-describedby'] == f'fu-date-{number}'
        assert f'id="fu-date-{number}"><time datetime="2026-01-{12-number:02d}T' in body
        assert set(parse_qs(urlsplit(link['href']).query)) == {'assignment_id', 'batch'}
    assert '자전거 &lt;과제&gt;' in body
    assert not any(value in body for value in ('SESSION_PRIVATE', 'PRIVATE_ACTOR', 'PRIVATE_PROOF'))
    assert '다음 기록' in body and '이전 기록' not in body
    assert page._url(BASE, 'cycle', 'groups', 2) in body
    last = page.handle(ui, COURSE, dict(form, page='2'), session=session).body
    assert last.count('data-testid="followup-reopen"') == 1 and '2026-01-01' in last
    assert '다음 기록' not in last and '이전 기록' in last
    empty = page.handle(ui, COURSE, dict(form, page='3'), session=session).body
    assert '다시 열 수 있는 공개 기록이 없습니다' in empty and 'followup-reopen' not in empty
    assert calls == [(0, 11), (10, 11), (20, 11)]
    with pytest.raises(ValueError):
        page.handle(ui, COURSE, dict(form, batch=TOKEN), batch=BATCH, session=session)
