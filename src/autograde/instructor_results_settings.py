"""Connect one section to the Next.js instructor results UI, without granting access."""
from __future__ import annotations

from html import escape
import hmac
import json
import sqlite3
from urllib.parse import urlencode

from .course_admin import _course
from .course_labels import course_location_label
from .instructor_page import InstructorPageFragment
from .pilot_config import NextResultsPolicy
from .platform_state import PlatformAccessDenied, PlatformNotFound
from .portal_ui_config import configure, snapshot
from .settings import AppPaths


def _can_edit(web, session):
    return (web.principal is not None and web.principal.role == 'admin'
            and web.identities is not None and web.identities.browser_auth
            and session.get('level') == 'full' and isinstance(web.next_ui_policy, NextResultsPolicy))


def _review(web, course, session):
    """Bind the operation to the actual installation, section, session and CSV."""
    policy = web.next_ui_policy
    config, revision = snapshot(policy.source)
    values = config.values
    if (not policy.matches(config) or values.get('instructor_auth_mode') != 'personal'
            or not values['instructor_assignment_web_enabled']
            or values.get('web_public_base_url') != web.web_url
            or AppPaths.from_value(values['data_root']).database != web.courses.service.state.database):
        raise ValueError('Installation changed')
    keys = values['instructor_next_course_keys'] if values['instructor_next_results_enabled'] else ()
    if course['course_key'] in keys:
        action = 'disable'
    elif course['status'] != 'active' or len(keys) >= 100:
        action = None
    else:
        action = 'enable'
    message = json.dumps(['results-screen-v1', session['sid'], course, action, revision], sort_keys=True)
    token = hmac.digest(web.secret, message.encode(), 'sha256').hex()
    return action, token, revision


def panel(web, course, session):
    if not _can_edit(web, session):
        return ''
    base = escape(web._base(course))
    title = '<section id="results-screen"><h3>교수자 결과 화면</h3>'
    name = escape(course_location_label(course))
    legacy = (f'<a class="ui-action" href="{base}/submissions?legacy=1">기본 결과 화면 열기</a>'
              f'<a class="ui-action" href="{base}/classroom?legacy=1">기본 실습 교실 열기</a>')
    try:
        action, token, _ = _review(web, course, session)
    except (ValueError, OSError):
        return (title + '<p class="notice">이 서버의 연결 설정을 확인할 수 없습니다. '
                '서버 관리자가 실행 중인 설정 파일과 수업 저장 위치를 확인해 주세요.</p>' + legacy + '</section>')

    active = action == 'disable'
    status = '새 결과 화면에 연결됨' if active else '기본 화면 사용 중'
    body = title + f'<p><strong>{status}</strong> · {name}</p>'
    links = []
    if active:
        url = escape('/app?' + urlencode({'course_key': course['course_key']}))
        links.append(f'<a class="button" href="{url}">새 결과 화면 열기</a>')
        links.append(f'<a class="ui-action" href="{base}/classroom">새 실습 교실 열기</a>')
    links.append(legacy)
    if web.operations is not None:
        links.append('<a class="ui-action" href="/instructor/operations">서버·실습실 운영</a>')
    body += '<div class="actions">' + ''.join(links) + '</div>'
    if action is None:
        if course['status'] == 'preparation':
            body += (
                '<p>준비 중인 분반은 수업 운영을 시작한 뒤 연결할 수 있습니다. '
                '운영을 시작하면 학생이 수강 신청할 수 있으며 준비 중으로 되돌릴 수 없습니다.</p>'
                f'<div class="actions"><a class="ui-action" href="{base}/students">학생 명단 확인</a>'
                '<a class="ui-action" href="#course-status">수업 운영 시작 전 확인</a></div>'
            )
        elif course['status'] == 'active':
            body += '<p>새 결과 화면에 100개 분반이 연결되어 있습니다. 사용하지 않는 분반을 먼저 해제하세요.</p>'
        else:
            body += '<p>보관된 분반은 새로 연결할 수 없습니다.</p>'
        return body + '</section>'

    if active:
        help_text = '연결을 해제하면 이 분반의 ‘실습 교실’과 ‘제출·채점 현황’이 기본 화면으로 열립니다.'
        label, button = '이 분반을 기본 화면으로 되돌립니다.', '연결 해제'
    else:
        help_text = ('연결하면 담당 교수자가 ‘실습 교실’과 ‘제출·채점 현황’에서 새 화면을 사용합니다. '
                     '먼저 수업 시작 준비 점검에서 Next.js 실행과 외부 접속을 확인하세요.')
        label, button = '이 분반만 새 결과 화면에 연결합니다.', '이 분반 연결'
    body += f'<p>{help_text} 담당 권한, 학생 점수와 공개 상태는 그대로 유지됩니다.</p>'
    fields = (f'<input type="hidden" name="action" value="{action}">'
              f'<input type="hidden" name="revision" value="{token}">'
              f'<label><input type="checkbox" name="confirm" value="yes" required> {label}</label>'
              f'<button type="submit">{button}</button>')
    return body + web._form(web._base(course) + '/settings/results-screen', session, fields) + '</section>'


def _problem(web, course, status, message):
    target = escape(web._base(course)) + '/settings#results-screen'
    return InstructorPageFragment('결과 화면 연결 확인',
                                  f'<p role="alert" class="notice error">{message}</p>'
                                  f'<a class="button" href="{target}">분반 설정 다시 확인</a>', status)


def request(web, method, course, form, session, authorization):
    if method != 'POST':
        raise PlatformNotFound()
    if not _can_edit(web, session):
        raise PlatformAccessDenied()
    if (set(form) != {'csrf', 'action', 'confirm', 'revision'} or form['confirm'] != 'yes'
            or form['action'] not in ('enable', 'disable') or not isinstance(form['revision'], str)):
        return _problem(web, course, 400, '대상 분반과 변경 내용을 확인하고 확인란을 선택하세요.')

    key = course['course_key']
    try:
        # Hold the course and identity locks through the short, nonblocking
        # config update. A deletion, role change or logout must not race it.
        with web.courses.service.state._write() as db, web.identities._connect() as accounts:
            accounts.execute('BEGIN IMMEDIATE')
            auth = web.identities.prepare_browser_auth()
            actor = auth._session(accounts, authorization.removeprefix('InstructorSession '), touch=False)['principal']
            if actor.role != 'admin' or actor.session_binding != web.principal.session_binding:
                raise PlatformAccessDenied()
            current = _course(db, key)
            action, token, revision = _review(web, current, session)
            if action != form['action'] or not hmac.compare_digest(token.encode(), form['revision'].encode()):
                raise ValueError('Stale review')
            web.identities._audit(accounts, 'results_screen_' + action, actor.user_id, key, actor)
            configure(web.next_ui_policy.source, [key], action=action, apply=True,
                      expected_revision=revision, catalog_reader=lambda _: {key: current})
    except ValueError:
        return _problem(web, course, 409, '분반이나 서버 설정이 변경되었거나 확인할 수 없습니다. 최신 상태를 확인한 뒤 다시 시도하세요.')
    except (sqlite3.Error, OSError):
        return _problem(web, course, 503, '연결 상태를 확인해 주세요. 문제가 반복되면 서버의 설정 파일 쓰기 권한과 저장 공간을 확인하세요.')
    return web._redirect(web._base(course) + '/settings#results-screen')
