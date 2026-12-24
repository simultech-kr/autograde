from html import unescape
import re

import pytest

from autograde.instructor_assignment_handoff import can_share, student_handoff


COURSE = dict(course_key='py101-02', code='PY101', name='파이썬 & 자료구조',
              section='02', year=2026, semester='2', status='active')
RELEASE = dict(assignment_id='a_5-Y', visibility='open', active=True, ready=True, title='배열\n</textarea><img>',
               due_at='2026-12-18T15:30:00Z', opens_at='2026-12-14T18:10:00Z', solution='private-source',
               csrf='instructor-only', student_key='private-student', draft_id='instructor-draft')
ORIGIN = 'https://portal.example.edu:20010/'


def test_notice_is_plain_public_text_with_canonical_url_and_real_deadline():
    page = student_handoff(COURSE, RELEASE, ORIGIN)
    notice = unescape(re.search(r'<textarea[^>]+>(.*?)</textarea>', page, re.S)[1])
    assert not any(value in page for value in ('<img>', 'private-', 'instructor-', '현재 컴퓨터'))
    assert notice.splitlines()[:3] == [
        '[파이썬 & 자료구조 · 2026학년도 2학기 · 02분반 · PY101] 배열 </textarea><img>',
        '마감 2026-12-19 00:30 KST',
        ORIGIN + 'app/student?course_key=py101-02&assignment=a_5-Y']
    another = student_handoff(COURSE, dict(RELEASE, assignment_id='same-title', due_at=None), ORIGIN)
    assert '마감일 미설정' in another and 'assignment=same-title' in another and 'assignment=a_5-Y' not in another


@pytest.mark.parametrize('host', ['127.0.0.1', '127.0.1.1', 'localhost', '[::1]'])
def test_loopback_notice_warns_before_copying(host):
    assert '현재 컴퓨터에서만' in student_handoff(COURSE, RELEASE, 'http://' + host + ':18080')


@pytest.mark.parametrize(('status', 'change', 'reason'), [
    ('preparation', {}, '운영 상태'), ('archived', {}, '보관된 수업'),
    ('active', {'visibility': 'scheduled'}, '2026-12-15 03:10 KST'),
    ('active', {'visibility': 'closed'}, '마감된'), ('active', {'visibility': 'hidden'}, '숨긴'),
    ('active', {'visibility': 'inactive'}, '보관된'), ('active', {'visibility': 'deleted'}, '삭제된'),
    ('active', {'active': False}, '공개 상태'), ('active', {'ready': False}, '공개 상태'),
    ('active', {'assignment_id': 'bad&assignment=a'}, '공개 상태'),
])
def test_unavailable_releases_explain_without_copy_controls(status, change, reason):
    course, release = dict(COURSE, status=status), dict(RELEASE, **change)
    assert not can_share(course, release)
    page = student_handoff(course, release, ORIGIN)
    assert reason in page and '/app/student' not in page and 'data-copy-' not in page
