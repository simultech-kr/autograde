"""Walk the institution administrator's history view through the real HTTP boundary."""
from html import unescape
import re
from urllib.parse import parse_qs, urlsplit

from autograde.instructor_account_history import ACTIONS, GROUPS, HISTORY, PATH
from autograde.instructor_sessions import AUDIT_GROUPS
from test_course_portal import cookie, request
from test_instructor_browser_auth import PASSWORD, browser_http, login
from test_instructor_grant_picker import admin, post_choice
from test_instructor_stable_menu import Menus
from test_instructor_web import setup


def page(server, session, path=HISTORY, status=200):
    actual, head, data = request(server, path, cookie=session)
    assert actual == status
    assert head['Cache-Control'] == 'no-store'
    return data.decode()


def link(html, title):
    return unescape(re.search(r'href="([^"]+)">' + title + r'</a>', html)[1]).split('#', 1)[0]


def test_all_account_events_have_readable_names():
    assert set(GROUPS) == set(AUDIT_GROUPS)
    assert set(ACTIONS) == {a for actions in AUDIT_GROUPS.values() for a in actions}


def test_history_shows_roles_section_recovery_and_same_navigation(browser_http, admin):
    server, web, identities = browser_http
    key = web.courses.create_course(code='cs123', name='Python <실습>', year=2027,
                                    semester='1', section='02')['course_key']
    session, codes = admin
    original = page(server, session, PATH)
    assert link(original, '관리 이력') == HISTORY
    target = unescape(re.search('href="([^"]+)" aria-label="teacher 계정 이력 보기"', original)[1])
    assert target.endswith('#history-results') and 'teacher' not in target
    assert '담당 교수자 (teacher) · 모든 작업' in page(server, session, target.split('#')[0])
    assert post_choice(server, admin, original, 'grant', username='teacher', course_key=key)[0] == 303
    html = page(server, session)
    for menu in ('primary', 'utility', 'ids'):
        assert getattr(Menus(original), menu) == getattr(Menus(html), menu)
    assert 'data-parent-link href="/instructor/accounts"' in html
    assert 'href="/instructor/accounts#course-grants"' in html
    assert 'href="/instructor/accounts?view=history" aria-current="page"' in html
    assert 'name="current_password"' not in html
    assert 'Python &lt;실습&gt; · 2027학년도 1학기 · 02분반' in html
    table = html.split('<tbody role="rowgroup">')[1].split('</tbody>')[0]
    assert '담당 분반 추가' in table and '담당 교수자' in table
    assert '기관 관리자' in table and '복구 코드 사용' in table and '서버 운영자' in table
    assert 'mfa_recovery_used' not in html and 'local_operator' not in html
    assert key not in table and 'ins_' not in table
    assert not any(code in html for code in (*codes, PASSWORD, session))
    assert '한국 시간 기준' in html
    account = next(a for a in identities.list_accounts() if a['username'] == 'owner')
    restricted = page(server, session, HISTORY + '&group=grants&account=' + account['user_id'])
    assert 'Python &lt;실습&gt;' in restricted and '복구 코드 사용' not in restricted
    assert '서버 운영자' not in restricted
    assert 'value="grants" selected' in restricted
    assert 'value="' + account['user_id'] + '" selected' in restricted


def test_history_legacy_data_and_older_records_remain_readable(browser_http, admin):
    server, web, identities = browser_http
    session = admin[0]
    teacher = next(a['user_id'] for a in identities.list_accounts() if a['username'] == 'teacher')
    owner = next(a['user_id'] for a in identities.list_accounts() if a['username'] == 'owner')
    insert = 'INSERT INTO instructor_identity_audit(action,user_id,actor,course_key,occurred_at) VALUES(?,?,?,?,?)'
    with identities._connect() as db:
        db.execute(insert, ('mfa_recovery_used', teacher, 'local_operator', None, '2026-12-31T16:02:03+00:00'))
        db.execute(insert, ('course_revoked', teacher, owner, 'missing_unsafe_key', '2026-12-31T15:02:03+00:00'))
        db.execute(insert, ('<unknown>', 'missing_unsafe_key', 'missing_actor', None, 'bad date'))
        for _ in range(111):
            identities._audit(db, 'web_login', owner)
    legacy = page(server, session, HISTORY + '&group=mfa&account=' + teacher)
    assert '2027-01-01' in legacy and '01:02:03' in legacy and '이전 기록' in legacy
    assert '서버 운영자' not in legacy and legacy.count('<small>teacher</small>') == 2
    grants = page(server, session, HISTORY + '&group=grants')
    assert '현재 목록에 없는 분반' in grants and '담당 분반 회수' in grants
    assert 'missing_unsafe_key' not in grants
    assert '기타 계정 작업' not in grants
    with identities._connect(read_only=True) as db:
        assert db.execute("SELECT actor FROM instructor_identity_audit WHERE action='mfa_recovery_used'").fetchone()[0] == 'local_operator'
    latest = page(server, session)
    for _ in range(5):
        latest = page(server, session, link(latest, '더 이전 기록'))
    assert '기타 계정 작업' in latest and '시각 미상' in latest and '확인할 수 없는 계정' in latest
    assert 'missing_unsafe_key' not in latest and 'missing_actor' not in latest and '<unknown>' not in latest


def test_history_links_keep_filters_when_another_login_arrives(browser_http, admin):
    server, _, identities = browser_http
    session = admin[0]
    teacher = next(a['user_id'] for a in identities.list_accounts() if a['username'] == 'teacher')
    with identities._connect() as db:
        for i in range(45):
            db.execute('INSERT INTO instructor_identity_audit(action,user_id,actor,occurred_at) VALUES(?,?,?,?)',
                       ('web_login', teacher, teacher, f'2027-01-01T00:00:{i:02d}+00:00'))
    url = HISTORY + '&account=' + teacher + '&group=access'
    first = page(server, session, url)
    assert '09:00:44' in first and '09:00:25' in first and '09:00:24' not in first
    older = link(first, '더 이전 기록')
    assert 'teacher' not in older and set(parse_qs(urlsplit(older).query)) == {'view', 'account', 'group', 'before'}
    assert login(server)[0] == 303
    second = page(server, session, older)
    assert '09:00:24' in second and '09:00:05' in second and '09:00:25' not in second
    back = page(server, session, link(second, '더 최근 기록'))
    assert '09:00:44' in back and '09:00:25' in back and '09:00:24' not in back
    assert '09:00:25' not in page(server, session, link(second, '최신 기록'))
    last = page(server, session, link(second, '더 이전 기록'))
    assert '09:00:04' in last and '09:00:00' in last and '더 이전 기록' not in last
    assert '기록이 없습니다' in page(server, session, HISTORY + '&group=settings&account=' + teacher)


def test_forbidden_and_invalid_history_never_leaks_events(browser_http, admin):
    server, _, _ = browser_http
    for role in ('reader', 'teacher'):
        other = cookie(login(server, role)[1])
        assert '계정 생성' not in page(server, other, HISTORY, 403)
    assert request(server, HISTORY)[0] == 303
    for q in ('account=abc', 'view=bad', 'view=history&account=teacher', 'view=history&group=bad',
              'view=history&before=', 'view=history&before=9223372036854775808',
              'view=history&after=-8', 'view=history&before=17&after=2'):
        html = page(server, admin[0], PATH + '?' + q, 400)
        assert '처음부터 다시 조회' in html and 'name="new_password"' not in html
        assert '작업자 또는 대상' not in html
    assert request(server, HISTORY + '&group=access&group=grants', cookie=admin[0])[0] == 400
    assert request(server, HISTORY + '&extra=1', cookie=admin[0])[0] == 400
    assert request(server, HISTORY, method='POST', cookie=admin[0], data={})[0] == 400


def test_manage_retry_keeps_navigation_and_only_nonsecret_inputs(browser_http, admin):
    server, web, identities = browser_http
    session, codes = admin
    original = page(server, session, PATH)
    used = codes[-1]
    status, _, data = post_choice(server, admin, original, 'create', username='teacher',
                                    display_name='검토 <script>"', role='evaluator',
                                    new_password='do-not-echo-new-password')
    assert status == 400
    html = data.decode()
    assert 'role="alert"' in html and 'href="#create-account"' in html
    assert 'value="검토 &lt;script&gt;&quot;"' in html and 'value="evaluator" selected' in html
    assert 'value="teacher"' in html.split('id="course-grants"')[0]
    assert not any(s in html for s in (PASSWORD, used, 'do-not-echo-new-password', session))
    assert Menus(original).primary == Menus(html).primary and Menus(original).ids == Menus(html).ids
    assert post_choice(server, admin, html, 'create', username='new_lecturer', role='evaluator',
                       display_name='새 계정', new_password='do-not-echo-new-password')[0] == 303
    key = web.courses.create_course(code='retry210', name='변경 실습', year=2027,
                                    semester='1', section='03')['course_key']
    status, _, data = post_choice(server, admin, original, 'grant', username='teacher', course_key=key,
                                  current_password='do-not-echo-wrong-password')
    assert status == 401
    html = data.decode()
    add = html.split('id="grant-course"')[1].split('id="revoke-course"')[0]
    assert f'value="{key}" selected' in add and 'value="teacher" selected' in add
    assert 'do-not-echo-wrong-password' not in html
    assert post_choice(server, admin, html, 'grant', username='teacher', course_key=key)[0] == 303
    status, _, data = post_choice(server, admin, original, 'revoke', grant='teacher:'+key, factor='wrong')
    assert status == 401 and f'value="teacher:{key}" selected' not in data.decode()
    assert key in next(a for a in identities.list_accounts() if a['username'] == 'teacher')['courses']


def test_manage_retry_rechecks_current_session_before_showing_accounts(browser_http, admin, monkeypatch):
    from autograde.platform_service import PlatformAPIError

    server, _, identities = browser_http
    html = page(server, admin[0], PATH)
    def invalidate(*args):
        identities.browser.revoke('owner')
        raise PlatformAPIError(401, 'instructor_login_required', '재인증 필요')
    monkeypatch.setattr(identities.browser, 'reauthenticate', invalidate)
    status, _, data = post_choice(server, admin, html, 'grant', username='teacher', course_key='come2201')
    assert status == 401
    assert b'account-list' not in data and b'teacher' not in data
