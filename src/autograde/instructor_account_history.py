"""Administrator-only, read-only history within the faculty accounts workspace."""
from datetime import datetime, timedelta, timezone
from html import escape
import re
from urllib.parse import urlencode

from .course_labels import course_location_labels
from .instructor_responsive import result_table
from .instructor_sessions import AUDIT_PAGE_SIZE


PATH = '/instructor/accounts'
HISTORY = PATH + '?view=history'
KST = timezone(timedelta(hours=9))
GROUPS = {'access': '로그인·접속 회수', 'account': '계정·비밀번호', 'grants': '담당 분반',
          'mfa': '2단계 인증', 'settings': '결과 화면 설정'}
ACTIONS = {
    'web_login': '로그인', 'mfa_setup_login': '인증 앱 등록을 위한 로그인', 'sessions_revoked': '모든 접속 회수',
    'created': '계정 생성', 'password_changed': '비밀번호 변경', 'enabled': '계정 활성화', 'disabled': '계정 중지',
    'course_granted': '담당 분반 추가', 'course_revoked': '담당 분반 회수',
    'mfa_enrolled': '인증 앱 등록', 'mfa_recovery_used': '복구 코드 사용', 'mfa_reset': '인증 앱 초기화',
    'results_screen_enable': '새 결과 화면 연결', 'results_screen_disable': '새 결과 화면 연결 해제',
}


def navigation(*, history=False):
    # Preserve the same five destinations and their order on both screens.
    prefix = PATH if history else ''
    links = ''.join(f'<a href="{prefix}#{target}">{label}</a>' for target, label in (
        ('create-account', '계정 생성'), ('course-grants', '담당 분반 관리'),
        ('account-list', '계정별 담당 분반'), ('edit-account', '계정 변경')))
    current = ' aria-current="page"' if history else ''
    return (f'<nav class="ui-tabs account-tabs" aria-label="계정 관리 메뉴">{links}'
            f'<a href="{HISTORY}"{current}>관리 이력</a></nav>')


def _selection(name, label, values, selected):
    options = ''.join(f'<option value="{escape(value)}"{" selected" if value == selected else ""}>{escape(text)}</option>'
                      for value, text in values)
    return f'<label>{label}<select name="{name}">{options}</select></label>'


def _cursor(query, key):
    if key not in query:
        return None
    value = query[key]
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,18}', value):
        raise ValueError('페이지 위치를 다시 선택하세요.')
    return int(value)


def _filter(auth, accounts, query):
    # Use the opaque account key in links so names do not enter browser history or access logs.
    key, group = query.get('account', ''), query.get('group', '')
    if (query.get('view') != 'history' or set(query) - {'view', 'account', 'group', 'before', 'after'}
            or not isinstance(key, str) or key and key not in accounts):
        raise ValueError('관리 이력 조건을 확인하세요.')
    return auth.audit_page(account=accounts[key]['username'] if key else '', group=group,
                           before=_cursor(query, 'before'), after=_cursor(query, 'after'))


def _when(raw):
    try:
        stamp = datetime.fromisoformat(raw)
        if stamp.tzinfo is None:
            return '시각 미상'
        local = stamp.astimezone(KST)
    except (ValueError, TypeError, OverflowError):
        return '시각 미상'
    return (f'<time datetime="{local.isoformat(timespec="seconds")}">'
            f'{local:%Y-%m-%d} <span>{local:%H:%M:%S}</span></time>')


def _row(item, accounts, courses):
    def who(key):
        if key == 'local_operator':
            return '서버 운영자'
        person = accounts.get(key)
        if person is None:
            return '확인할 수 없는 계정'
        return f'{escape(person["display_name"])}<small>{escape(person["username"])}</small>'

    action = item['action']
    target = who(item['user_id'])
    actor = who(item['actor'])
    if action == 'mfa_recovery_used' and item['actor'] == 'local_operator':
        # Early versions omitted the actor of a self-service recovery. Never rewrite evidence.
        actor = target + '<small>이전 기록 · 사용 계정 기준</small>'
    course = item['course_key']
    location = escape(courses.get(course, '현재 목록에 없는 분반')) if course else '—'
    if action in ('results_screen_enable', 'results_screen_disable'):
        target = '—'  # This event targets a section, not an instructor.
    return (_when(item['occurred_at']), ACTIONS.get(action, '기타 계정 작업'), actor, target, location)


def _paging(query, page):
    keys = {k: query[k] for k in ('account', 'group') if query.get(k)}

    def link(label, **cursor):
        url = PATH + '?' + urlencode(dict(view='history', **keys, **cursor))
        return f'<a class="ui-action" href="{escape(url)}#history-results">{label}</a>'

    links = []
    if 'before' in query or 'after' in query:
        links.append(link('최신 기록'))
    if page['newer']:
        links.append(link('더 최근 기록', after=page['newer']))
    if page['older']:
        links.append(link('더 이전 기록', before=page['older']))
    return ('<nav class="ui-actions history-pages" aria-label="관리 이력 이동">' + ''.join(links) + '</nav>'
            if links else '')


def render(web, auth, query):
    accounts = {a['user_id']: a for a in web.identities.list_accounts()}
    nav = navigation(history=True)
    try:
        page = _filter(auth, accounts, query)
    except ValueError:
        return 400, (nav + '<section><p role="alert">관리 이력 조회 조건을 확인할 수 없습니다.</p>'
                     f'<a class="ui-action" href="{HISTORY}">처음부터 다시 조회</a></section>')
    options = [(k, f'{a["display_name"]} ({a["username"]})' + ('' if a['active'] else ' · 중지'))
               for k, a in accounts.items()]
    account = _selection('account', '작업자 또는 대상 계정', [('', '모든 계정'), *options], query.get('account'))
    group = _selection('group', '작업 종류', [('', '모든 작업'), *GROUPS.items()], query.get('group'))
    filters = (f'<form method="get" action="{PATH}#history-results"><input type="hidden" name="view" value="history">'
               f'{account}{group}<div class="ui-actions"><button type="submit">조회</button>'
               f'<a class="ui-action" href="{HISTORY}#account-history">초기화</a></div></form>')
    pager = _paging(query, page)
    key = query.get('account')
    selected = accounts[key] if key else None
    name = escape(f"{selected['display_name']} ({selected['username']})") if selected else '모든 계정'
    criteria = (f'<div class="history-criteria"><h3 id="history-results" tabindex="-1">'
                f'{name} · {GROUPS.get(query.get("group"), "모든 작업")}</h3>'
                '<a href="#account-history">조회 조건 변경</a></div>')
    if page['events']:
        courses = course_location_labels(web.courses.list_courses())
        rows = [_row(event, accounts, courses) for event in page['events']]
        body = result_table(('시각', '작업', '작업자', '대상 계정', '관련 분반'), rows,
                            f'한국 시간 기준 · 최신순 · {len(rows)}건 표시 · 최대 {AUDIT_PAGE_SIZE}건씩 조회')
    else:
        body = '<p role="status">이 조건에 해당하는 기록이 없습니다. 조회 조건을 바꾸거나 초기화하세요.</p>'
    return 200, (nav + '<section id="account-history" aria-label="관리 이력 조회" tabindex="-1">' + filters
                 + '<p class="hint">로그인에 성공한 기록과 계정·권한 변경 내역입니다. 계정명과 분반명은 현재 기준입니다.</p>'
                 + criteria + body + pager + '</section>')


STYLE = """
.account-tabs a{justify-content:center;white-space:nowrap}
#history-results{scroll-margin-top:24px}
@media(min-width:1101px) and (min-height:720px){
 #history-results{scroll-margin-top:min(64vh,580px)}
}
#account-history .history-criteria{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;
 gap:0 12px;border-top:1px solid var(--border);padding-top:10px}
#account-history .history-criteria h3{font-size:16px;line-height:1.6;margin:0;overflow-wrap:anywhere}
#history-results:focus-visible{outline-width:2px}
#account-history .history-criteria a{display:inline-flex;align-items:center;min-height:44px;font-size:14px}
#account-history .results-region{margin-top:4px}
#account-history form{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(0,1fr) auto;
 align-items:end;gap:12px;max-width:none;margin:0}
#account-history form label,#account-history form button{margin:0;min-width:0}
#account-history form :is(button,a,select){height:46px;font-size:14px}
#account-history form select{width:100%}
#account-history .ui-actions{padding:0}
#account-history .hint{margin:12px 0;color:var(--muted)}
#account-history small{display:block;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
#account-history time{font-variant-numeric:tabular-nums}
#account-history time span{white-space:nowrap}
#account-history .cell-value{word-break:keep-all;overflow-wrap:anywhere}
#account-history .history-pages{justify-content:flex-end;margin:16px 0 0}
@container (max-width:640px){
 #account-history form{grid-template-columns:minmax(0,1fr);gap:8px}
 #account-history form :is(button,a){flex:1}
}
@media(max-width:640px){
 .account-tabs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .account-tabs a{padding-inline:4px;white-space:normal;text-align:center;word-break:keep-all}
 .account-tabs a:last-child{grid-column:1/-1}
 #account-history .results-region{padding:0;border:0}
 #account-history .result-table :is(th,td),#account-list .result-table :is(th,td){grid-template-columns:4.5rem minmax(0,1fr);gap:8px}
}
"""
