"""Instructor JSON: read-only results and student-confirmed classroom requests."""
from __future__ import annotations

import logging
import hmac
import re
import secrets
import sqlite3
from urllib.parse import urlencode

from .instructor_results_query import CourseResultsQuery
from .classroom_state import ClassroomState
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformNotFound, PlatformConflict, utc_iso
from .instructor_navigation import can_view_student_results, course_groups, instructor_caption, portal_groups, task_groups


PREFIX = '/instructor/api/v1'
_COURSE = re.compile(r'[a-z0-9_-]{1,96}')
_RESULTS = re.compile(PREFIX + r'/courses/([a-z0-9_-]{1,96})/results')
_CLASSROOM = re.compile(PREFIX + r'/courses/([a-z0-9_-]{1,96})/classroom(?:/students/([^/]{1,128}))?')
_COMMANDS = re.compile(PREFIX + r'/courses/([a-z0-9_-]{1,96})/classroom/students/([^/]{1,128})/commands')
_LOG = logging.getLogger(__name__)


def matches(path):
    return path == PREFIX or path.startswith(PREFIX + '/')


def _principal(principal):
    if not principal:
        return {'id': 'shared', 'display_name': '공유 교수자', 'mode': 'shared'}
    return {'id': principal.user_id, 'display_name': principal.display_name, 'mode': 'personal',
            'caption': instructor_caption(principal)}


def _cookie(web, value):
    secure = '; Secure' if web.web_url.startswith('https://') else ''
    return f'autograde_instructor_web={value}; Path=/; Max-Age=3600; HttpOnly; SameSite=Strict{secure}'


def _courses(web, visible, enabled=None):
    fields = ('course_key', 'name', 'code', 'year', 'semester', 'section', 'status')
    return [{**{key: course[key] for key in fields}, 'navigation': course_groups(web, course)}
            for course in visible if enabled is None or course['course_key'] in enabled]


def _browser_deadline(session):
    # Only a personal, revocable browser login has these fields. The Basic
    # modes use independently signed CSRF state with no browser session.
    if 'scope' not in session:
        return {}
    return {'session_scope': session['scope'], 'session_remaining_seconds': session['remaining_seconds']}


def request(web, method, path, query, cookies, authorization, *, origin=None):
    """Authenticate every request, including existing open tabs after rollback.

    Personal browser mode uses a revocable server-side session. Legacy shared
    mode retains its existing Basic authorization plus signed CSRF state.
    """
    request_id = secrets.token_hex(16)
    metadata = {'contract_version': '1', 'request_id': request_id, 'server_time': utc_iso()}
    # The HTTP transport owns immutable security headers, including no-store.
    # Repeating them in a facade response is rejected by its header validator.
    headers = {'Content-Type': 'application/json; charset=utf-8', 'X-Request-ID': request_id}
    try:
        from .instructor_account_web import authorization as browser_authorization
        authorization = browser_authorization(web, cookies, authorization)
        # Results refresh, re-bootstrap, classroom snapshots and every SSE
        # iteration are reads, not evidence that the instructor is present.
        # Check the same deadline again without touching it in _session below.
        scoped = web._scoped(authorization, touch_session=False)
        command_match = _COMMANDS.fullmatch(path)
        if command_match:
            if scoped.principal and scoped.principal.read_only:
                raise PlatformAccessDenied()
            if method != 'POST':
                raise PlatformAPIError(405, 'method_not_allowed', 'IDE 요청은 POST만 허용합니다.', headers={'Allow': 'POST'})
            session, _ = scoped._session(cookies, required=True, touch=False)
            if origin != scoped.web_url:
                raise PlatformAPIError(403, 'instructor_origin', '교수자 웹 주소에서 다시 시도해 주세요.')
            supplied = query.get('csrf')
            if not isinstance(supplied, str) or len(supplied) != 43 or not hmac.compare_digest(supplied.encode('utf-8'), session['csrf'].encode('ascii')):
                raise PlatformAPIError(403, 'instructor_csrf', '화면을 다시 열고 요청해 주세요.')
            course_key, student_key = command_match.groups()
            course = scoped.courses.get_course(course_key)
            if course['status'] != 'active':
                raise PlatformAccessDenied('course is not active')
            scoped._session(cookies, required=True)
            from .classroom_commands import ClassroomCommands
            payload = {key: value for key, value in query.items() if key != 'csrf'}
            result = ClassroomCommands(web.courses.state).create(course_key, student_key, payload,
                actor=scoped.principal.user_id if scoped.principal else 'shared')
            return PlatformResponse(200 if result['duplicate'] else 201, {**metadata, **result}, headers)
        enabled = scoped.next_ui_policy()
        classroom_match = _CLASSROOM.fullmatch(path)
        classroom_bootstrap = path == PREFIX + '/classroom/bootstrap'
        classroom_entry = path == PREFIX + '/entry' and query.get('screen') == 'classroom'
        classroom = bool(classroom_match or classroom_bootstrap or classroom_entry)
        if not enabled and not classroom:
            raise PlatformAPIError(404, 'next_ui_disabled', '새 결과 화면을 현재 사용할 수 없습니다. 기존 교수자 화면을 이용해 주세요.')
        if method != 'GET':
            raise PlatformAPIError(405, 'method_not_allowed', '조회만 가능한 경로입니다.', headers={'Allow': 'GET'})
        if path == PREFIX + '/entry':
            if set(query) - {'screen', 'course_key', 'assignment_id', 'case_filter'} or query.get('screen', 'results') not in {'results', 'classroom'}:
                raise PlatformAPIError(400, 'invalid_return_target', '이동할 화면을 확인해 주세요.')
            course_key = query.get('course_key', '')
            if not isinstance(course_key, str) or (course_key and not _COURSE.fullmatch(course_key)):
                raise PlatformAPIError(400, 'invalid_return_target', '이동할 수업을 확인해 주세요.')
            if course_key:
                scoped.courses.get_course(course_key)
                if not classroom_entry and course_key not in enabled:
                    raise PlatformAPIError(404, 'next_ui_disabled', '이 수업은 기존 교수자 화면을 이용해 주세요.')
            target = {'course_key': course_key} if course_key else {}
            if 'assignment_id' in query:
                assignment = query['assignment_id']
                if (not course_key or not isinstance(assignment, str)
                        or not re.fullmatch(r'[a-zA-Z0-9_.~-]{1,128}', assignment)
                        or (classroom_entry and not ClassroomState(web.courses.state).offers_assignment(course_key, assignment))):
                    raise PlatformAPIError(400, 'invalid_return_target', '이동할 과제를 확인해 주세요.')
                target['assignment_id'] = assignment
            if 'case_filter' in query:
                from .instructor_case_insights import parse_case_filter
                if classroom_entry or 'assignment_id' not in target or not parse_case_filter(query['case_filter'], results=True):
                    raise PlatformAPIError(400, 'invalid_return_target', '이동할 과제와 테스트를 확인해 주세요.')
                target['case_filter'] = query['case_filter']
            _, signed = scoped._session(cookies, required=False, touch=False)
            headers['Location'] = ('/app/classroom' if classroom_entry else '/app') + ('?' + urlencode(target) if target else '')
            if signed:
                headers['Set-Cookie'] = _cookie(scoped, signed)
            return PlatformResponse(303, None, headers)
        if classroom_bootstrap:
            if query:
                raise PlatformAPIError(400, 'invalid_query', '조회 조건을 확인해 주세요.')
            session, signed = scoped._session(cookies, required=False, touch=False)
            principal = scoped.principal
            visible = scoped.courses.list_courses()
            payload = dict(courses=_courses(scoped, visible), task_navigation=task_groups(scoped, visible),
                portal_navigation=portal_groups(scoped),
                **_browser_deadline(session),
                principal=_principal(principal), csrf=session['csrf'],
                capabilities=['classroom.read'] + ([] if principal and principal.read_only else ['classroom.control']))
            sharing = getattr(web, 'screen_sharing', None)
            if sharing and principal and not principal.read_only:
                for course in payload['courses']:
                    if course['status'] == 'active' and course['course_key'] in sharing.policy.courses and principal.allows(course['course_key']):
                        course['screen_share'] = True
                if any(course.get('screen_share') for course in payload['courses']):
                    payload['capabilities'].append('classroom.screen_share')
            if signed:
                headers['Set-Cookie'] = _cookie(scoped, signed)
            return PlatformResponse(200, {**metadata, **payload}, headers)
        if classroom_match:
            scoped._session(cookies, required=True, touch=False)
            course_key, student_key = classroom_match.groups()
            scoped.courses.get_course(course_key)
            payload = ClassroomState(web.courses.state).snapshot(course_key, query, student_key=student_key)
            return PlatformResponse(200, {**metadata, **payload}, headers)
        if path in {PREFIX + '/bootstrap', PREFIX + '/courses'}:
            if query:
                raise PlatformAPIError(400, 'invalid_query', '조회 조건을 확인해 주세요.')
            visible = scoped.courses.list_courses()
            payload = {'courses': _courses(scoped, visible, enabled)}
            if path.endswith('/bootstrap'):
                session, signed = scoped._session(cookies, required=False, touch=False)
                principal = scoped.principal
                payload.update(principal=_principal(principal),
                               csrf=session['csrf'], capabilities=['results.read', 'results.guidance', 'results.activity'],
                               **_browser_deadline(session),
                               portal_navigation=portal_groups(scoped), task_navigation=task_groups(scoped, visible))
                if (scoped.submission_review and scoped._guidance_state is not None
                        and (principal is None or principal.role in {'admin', 'instructor'})):
                    payload['capabilities'].append('results.guidance.batch')
                    payload['capabilities'].append('results.guidance.followup')
                if signed:
                    headers['Set-Cookie'] = _cookie(scoped, signed)
            return PlatformResponse(200, {**metadata, **payload}, headers)
        match = _RESULTS.fullmatch(path)
        if match:
            course_key = match[1]
            course = scoped.courses.get_course(course_key)
            if course_key not in enabled:
                raise PlatformAPIError(404, 'next_ui_disabled', '이 수업은 기존 교수자 화면을 이용해 주세요.')
            # Use the original service's store only after request-local ACL checks.
            from .instructor_submission_guidance import can_write_guidance
            reader = CourseResultsQuery(web.courses.state,
                                        include_semester_student=can_view_student_results(scoped, course),
                                        can_write_guidance=can_write_guidance(scoped, course))
            payload = reader.read(course_key, query)
            return PlatformResponse(200, {**metadata, **payload}, headers)
        raise PlatformAPIError(404, 'not_found', '조회 경로를 찾을 수 없습니다.')
    except PlatformNotFound:
        error = PlatformAPIError(404, 'not_found', '현재 수업에 해당 항목이 없습니다.')
    except PlatformAccessDenied:
        error = PlatformAPIError(403, 'access_denied', '현재 수업에서 이 작업을 수행할 수 없습니다.')
    except PlatformAPIError as exc:
        error = exc
    except PlatformConflict:
        error = PlatformAPIError(409, 'classroom_request_conflict', '동일한 요청 식별자로 다른 작업을 보낼 수 없습니다.')
    except ValueError:
        error = PlatformAPIError(400, 'invalid_request', 'IDE 요청 종류·과제·안내 내용을 확인해 주세요.')
    except sqlite3.Error:
        error = PlatformAPIError(503, 'results_unavailable', '결과를 잠시 조회할 수 없습니다. 다시 시도해 주세요.',
                                 headers={'Retry-After': '5'})
    except Exception as exc:
        _LOG.error('Instructor API request failed; request_id=%s error_type=%s', request_id, type(exc).__name__)
        error = PlatformAPIError(500, 'internal_error', '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.')
    headers.update(error.headers)
    return PlatformResponse(error.status, {**metadata, 'error': {'code': error.code, 'message': error.safe_message}}, headers)
