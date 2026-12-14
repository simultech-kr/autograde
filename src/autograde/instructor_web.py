"""Authenticated server-rendered instructor controllers and views.

This layer deliberately delegates all persistence and grading to admin services.
Optional hash-authorized browser enhancements do not persist input locally.
Database queries and execution commands remain in the services.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from copy import copy
from dataclasses import replace
from difflib import unified_diff
from html import escape
import hmac
import re
import secrets
from urllib.parse import quote, urlencode

from .course_labels import course_location_labels
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_service import PlatformAPIError, PlatformFileResponse, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .web_theme import THEME_CSS
from .instructor_responsive import RESPONSIVE_CSS, result_table
from .assignment_choice import due_label
from .instructor_assignment_catalog import (InstructorAssignmentCatalog, assignment_catalog_context,
                                           assignment_catalog_url, assignment_context_url)
from .instructor_form_recovery import FormRecovery
from .instructor_page import InstructorPageFragment
from .instructor_browser import SCRIPT_TAG
from .instructor_portal import STYLE as PORTAL_STYLE, navigation, portal_home, course_workflows, course_summary, environment_page
from .instructor_design import STYLE as DESIGN_STYLE
from .instructor_assignment_style import STYLE as ASSIGNMENT_STYLE
from .instructor_material_style import STYLE as MATERIAL_STYLE
from .instructor_students_style import STYLE as STUDENTS_STYLE
from .operations_seats_view import STYLE as SEATS_STYLE


_COOKIE = "autograde_instructor_web"
_COURSE_PATH = re.compile(r"/courses/([a-z0-9_-]{1,96})/instructor(?:/(.*))?")
_STATUS = {"preparation": "준비", "active": "운영", "archived": "보관",
           "queued": "검증 대기", "running": "검증 중", "succeeded": "검증 통과",
           "failed": "검증 실패", "interrupted": "검증 중단"}
_VISIBILITY = {'draft': '초안 · 비공개', 'inactive': '보관됨', 'deleted': '삭제됨 · 복원 가능', 'hidden': '숨김',
               'scheduled': '공개 · 시작 전', 'closed': '공개 · 마감', 'open': '공개 · 기간 중'}
_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f8fafc;color:#0f172a;font:16px/1.6 system-ui,sans-serif}
[hidden]{display:none!important}
a{color:#1d4ed8}header{background:#fff;border-bottom:1px solid #cbd5e1;padding:20px 24px}
header h1{margin:0;font-size:24px}.shell{display:grid;grid-template-columns:200px minmax(0,1fr);max-width:1400px;margin:auto}
nav{padding:24px 16px}nav a{display:block;padding:12px 8px}main{min-width:0;padding:24px}
.card,section{background:#fff;border:1px solid #cbd5e1;border-radius:12px;padding:24px;margin-bottom:20px}
h2,h3{margin-top:0}label{display:block;margin:12px 0 4px;font-weight:600}input,select,textarea,button,.button{font:inherit}
input:not([type=checkbox]),select,textarea{width:100%;min-height:44px;padding:9px;border:1px solid #64748b;border-radius:6px}
input[type=checkbox]{width:20px;height:20px;vertical-align:middle}textarea{min-height:100px}
button,.button{display:inline-block;min-height:44px;padding:10px 16px;border:0;border-radius:6px;background:#2563eb;color:#fff;text-decoration:none;cursor:pointer;margin-top:12px}
.secondary{background:#e2e8f0;color:#0f172a}.danger{background:#b91c1c}.hint{color:#475569}.notice{padding:16px;background:#eff6ff;border-left:4px solid #2563eb;margin:16px 0}
.warning{background:#fff7ed;border-left-color:#c2410c}.error{background:#fef2f2;border-left-color:#b91c1c}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:12px;border-bottom:1px solid #cbd5e1;vertical-align:top;overflow-wrap:anywhere}
.table-scroll{overflow-x:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}code{font-size:1.05em}
:focus-visible{outline:3px solid #0f172a;outline-offset:3px}details{margin:12px 0}summary{cursor:pointer;min-height:44px;padding:8px}.actions{display:flex;gap:12px;flex-wrap:wrap}
@media(max-width:760px){.shell{display:block}nav{display:flex;flex-wrap:wrap;padding:8px}nav a{padding:8px}main{padding:12px}section,.card{padding:16px}}
.instructor-header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
.course-switch{max-width:100%;min-width:0}.course-switch label{margin:0}.course-switch .actions{align-items:center}
.course-switch select{width:auto;max-width:min(440px,100%);min-width:0}.course-switch button{margin:0}
.download-list{display:grid;gap:0}.download-item{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;border-top:1px solid var(--border,#cbd5e1);padding:16px 0}.download-item>div{flex:1 1 220px;min-width:0;overflow-wrap:anywhere}.download-item .button{margin:0}.download-item p{margin:4px 0 0}
.shell nav a[aria-current=page]{background:var(--soft);color:var(--link);border-radius:6px;font-weight:600}
.catalog-tools{display:flex;gap:12px;flex-wrap:wrap;align-items:end}.catalog-tools>div{flex:1 1 180px;min-width:0}
.catalog-tools button{margin:0}.status-badge{display:inline-block;background:var(--soft);color:var(--text);padding:3px 8px;border-radius:5px}
.shell main{background:var(--page)}.meta{color:var(--muted);font-size:.9rem}
.result-table tbody th{font-weight:500}.catalog-actions{margin:16px 0}.catalog-actions a{margin-right:16px}
.assignment-selection{display:flex;align-items:center;gap:8px;margin:0 0 8px;font-weight:500}
.assignment-selection input{flex:none}.assignment-bulk-tools{margin:16px 0;padding:12px;background:var(--soft);border:1px solid var(--border);border-radius:8px}
.assignment-bulk-tools .actions{align-items:center}.assignment-bulk-tools label,.assignment-bulk-tools button{margin:0}
button:disabled{opacity:.55;cursor:not-allowed}
.readonly-view form[method=post]{display:none}
.draft-navigation{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0;padding:0;list-style:none}
.draft-navigation a{display:block;padding:8px 12px;border:1px solid var(--border);border-radius:6px;text-decoration:none}
.draft-summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:12px;padding:16px;background:var(--soft);border-radius:8px}
.draft-summary p{margin:0}.draft-summary strong{display:block}section[id]{scroll-margin-top:16px}
@media(max-width:760px){.course-switch{width:100%}.course-switch select{flex:1 1 180px}.shell nav{gap:4px}.catalog-tools button{width:100%}}
"""


def _e(value):
    return escape(str(value if value is not None else ""), quote=True)


def _value(form, name, default=""):
    value = form.get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"{name}: 입력 형식을 확인해 주세요.")
    return value


def _assignment_context_fields(context):
    return ''.join(f'<input type="hidden" name="{name}" value="{_e(value)}">'
                   for name, value in assignment_catalog_context(context).items())


def _active_value(form, default='true'):
    value = _value(form, 'active', default)
    if value not in {'true', 'false'}:
        raise ValueError('수강 상태를 다시 선택해 주세요.')
    return value == 'true'


def _field(name, label, value="", *, kind="text", required=False, extra=""):
    return (f'<label for="{_e(name)}">{_e(label)}</label><input id="{_e(name)}" name="{_e(name)}" '
            f'type="{kind}" value="{_e(value)}" {"required" if required else ""} {extra}>')


def _textarea(name, label, value=""):
    return f'<label for="{_e(name)}">{_e(label)}</label><textarea id="{_e(name)}" name="{_e(name)}">{_e(value)}</textarea>'


def _grid(*fields):
    return '<div class="grid">' + ''.join('<div>' + field + '</div>' for field in fields) + '</div>'


def _select(name, label, options, selected=None):
    return (f'<label for="{_e(name)}">{_e(label)}</label><select id="{_e(name)}" name="{_e(name)}">' +
            "".join(f'<option value="{_e(key)}" {"selected" if str(selected) == str(key) else ""}>{_e(text)}</option>'
                    for key, text in options) + '</select>')


def _checkbox(name, label):
    return f'<label><input type="checkbox" name="{_e(name)}" value="yes" required> {_e(label)}</label>'


def _button(text, *, danger=False):
    style = 'class="danger"' if danger else ''
    return f'<button type="submit" {style}>{_e(text)}</button>'


def _timestamp(value):
    if not value:
        return ""
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%dT%H:%M")


def _utc(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone(timedelta(hours=9)))
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class InstructorWeb:
    """Small MVC adapter. Authentication always precedes service reads/writes."""

    def __init__(self, course_admin, enrollment_admin, assignment_admin, *, authorize,
                 secret, web_url, submissions=None, submission_review=None, submission_updates=None, rubrics=None, identities=None,
                 next_ui_policy=None, exam_papers=None, student_materials=None, content_service=None,
                 extension_distribution=None, bundle_store=None, learning_runtime_overview=None, operations=None):
        self.courses = course_admin
        self.students = enrollment_admin
        self.assignments = assignment_admin
        self.authorize = authorize
        self.secret = secret
        self.web_url = web_url.rstrip("/")
        self.submissions = submissions
        self.submission_review = submission_review
        self.submission_updates = submission_updates
        self.rubrics = rubrics
        self.identities = identities
        self.exam_papers = exam_papers
        self.student_materials = student_materials
        self.content_service = content_service
        self.extension_distribution = extension_distribution
        self.bundle_store = bundle_store
        self.learning_runtime_overview = learning_runtime_overview
        self.operations = operations
        from .course_gradebook import CourseGradebook
        state = getattr(course_admin, 'state', None)
        self.gradebook = CourseGradebook(state) if state is not None else None
        self.principal = None
        self.next_ui_policy = next_ui_policy if next_ui_policy is not None else lambda: frozenset()
        self.catalog = InstructorAssignmentCatalog(assignment_admin.state) if assignment_admin else None

    @staticmethod
    def matches(path):
        return path == "/instructor" or path.startswith("/instructor/") or bool(_COURSE_PATH.fullmatch(path))

    def _session(self, cookies, *, required, touch=True):
        from .instructor_account_web import enabled
        if enabled(self):
            from .instructor_sessions import COOKIE
            session = self.identities.prepare_browser_auth().session(cookies.get(COOKIE, ''), touch=touch)
            if self.principal is None or session['principal'].session_binding != self.principal.session_binding:
                raise PlatformAPIError(403, 'instructor_csrf', '교수자 계정이 변경되었습니다. 다시 로그인하세요.')
            return session, None
        try:
            value = cookies.get(_COOKIE, "")
            if not isinstance(value, str) or len(value) > 2048:
                raise InvalidSignedValue("invalid cookie")
            session = verify_browser_value(self.secret, "instructor-web", value)
            binding = self.principal.session_binding if self.principal else None
            if session.get('identity') != binding:
                raise InvalidSignedValue('instructor identity changed')
            if not all(isinstance(session.get(key), str) and len(session[key]) == 43 for key in ("sid", "csrf")):
                raise InvalidSignedValue("invalid cookie")
            return session, value
        except (InvalidSignedValue, ValueError, TypeError):
            if required:
                raise PlatformAPIError(403, "instructor_csrf", "교수자 화면을 다시 열고 작업을 시도해 주세요.")
            session = {"sid": secrets.token_urlsafe(32), "csrf": secrets.token_urlsafe(32)}
            if self.principal:
                session['identity'] = self.principal.session_binding
            return session, sign_browser_value(self.secret, "instructor-web", session, lifetime_seconds=3600)

    def _scoped(self, authorization, *, touch_session=True):
        if self.identities is None:
            self.authorize(authorization)
            return self
        from .instructor_identity import ScopedCourses
        principal = (self.identities.authenticate(authorization) if touch_session else
                     self.identities.authenticate(authorization, touch_session=False))
        scoped = copy(self)
        scoped.principal = principal
        scoped.courses = ScopedCourses(self.courses, principal)
        scoped.students = self.students.for_instructor(principal)
        return scoped

    def authorize_upload(self, path, cookies, origin=None, authorization=None):
        """Called before reading an upload. Full form CSRF is checked afterward."""
        if not self.matches(path):
            raise PlatformAPIError(404, "not_found", "교수자 경로를 찾을 수 없습니다.")
        from . import instructor_account_web
        if instructor_account_web.enabled(self) and path in instructor_account_web.PATHS:
            instructor_account_web.preflight(self, path, cookies, origin)
            return
        authorization = instructor_account_web.authorization(self, cookies, authorization)
        scoped = self._scoped(authorization)
        if scoped.principal and scoped.principal.read_only:
            raise PlatformAPIError(403, 'instructor_read_only', '조회 전용 계정은 변경 작업을 할 수 없습니다.')
        match = _COURSE_PATH.fullmatch(path)
        if match:
            try:
                scoped.courses.get_course(match[1])
            except PlatformNotFound:
                raise PlatformAPIError(404, 'not_found', '현재 수업에 해당 항목이 없습니다.') from None
        if origin != self.web_url:
            raise PlatformAPIError(403, "instructor_origin", "교수자 웹 주소에서 다시 시도해 주세요.")
        scoped._session(cookies, required=True)

    def request(self, method, path, form, cookies, origin=None, authorization=None):
        if not self.matches(path):
            return None
        from . import instructor_account_web
        response = instructor_account_web.request(self, method, path, form, cookies, origin)
        if response is not None:
            return response
        authorization = instructor_account_web.authorization(self, cookies, authorization)
        from . import instructor_web_api
        if instructor_web_api.matches(path):
            response = instructor_web_api.request(self, method, path, form, cookies, authorization, origin=origin)
            if instructor_account_web.enabled(self) and method == 'GET' and path == '/instructor/api/v1/entry':
                if response.status == 401:
                    return self._redirect('/instructor/login')
                if response.status == 403 and response.body.get('error', {}).get('code') == 'instructor_mfa_enrollment_required':
                    return self._redirect('/instructor/account')
            return response
        try:
            scoped = self._scoped(authorization, touch_session=not self._background_read(path))
        except PlatformAPIError as exc:
            background_status = path in {'/instructor/operations/readiness/status', '/instructor/operations/seats/status'}
            if not background_status and instructor_account_web.enabled(self) and method == 'GET' and exc.status == 401:
                return self._redirect('/instructor/login')
            if not background_status and instructor_account_web.enabled(self) and method == 'GET' and exc.code == 'instructor_mfa_enrollment_required':
                return self._redirect('/instructor/account')
            raise
        if method == 'POST' and scoped.principal and scoped.principal.read_only:
            raise PlatformAPIError(403, 'instructor_read_only', '조회 전용 계정은 변경 작업을 할 수 없습니다.')
        return scoped._authenticated_request(method, path, form, cookies, origin, authorization)

    @staticmethod
    def _background_read(path):
        return (path in {'/instructor/operations/readiness/status', '/instructor/operations/seats/status'} or
                bool(re.fullmatch(r'/courses/[a-z0-9_-]{1,96}/instructor/(?:checks/[a-zA-Z0-9_-]+/status|drafts/[a-zA-Z0-9_-]+/save-state|submissions/live)', path)))

    def _authenticated_request(self, method, path, form, cookies, origin, authorization):
        polling = self._background_read(path)
        if polling and method != 'GET':
            raise PlatformAPIError(405, 'method_not_allowed', '조회만 가능한 경로입니다.')
        session, cookie = self._session(cookies, required=method == "POST" or polling, touch=not polling)
        if polling:
            cookie = None  # Error pages must not refresh a background reader's cookie either.
        if method == "POST":
            if origin != self.web_url:
                raise PlatformAPIError(403, "instructor_origin", "교수자 웹 주소에서 다시 시도해 주세요.")
            supplied = _value(form, "csrf")
            if not hmac.compare_digest(supplied.encode('utf-8'), session["csrf"].encode('ascii')):
                raise PlatformAPIError(403, "instructor_csrf", "화면을 새로 열고 다시 시도해 주세요.")
        elif method != "GET":
            raise PlatformAPIError(405, "method_not_allowed", "지원하지 않는 요청입니다.")
        course = None
        try:
            match = _COURSE_PATH.fullmatch(path)
            if match:
                course = self.courses.get_course(match[1])
                response = self._course_request(method, course, match[2] or "", form, session, authorization)
            else:
                response = self._root_request(method, path, form, session)
            if isinstance(response, InstructorPageFragment):
                return self._page(response.title, response.body, course=course, cookie=cookie,
                                  status=response.status, current_path=path, current_query=form, styles=response.styles)
            if isinstance(response, (PlatformResponse, PlatformFileResponse)):
                if isinstance(response, PlatformResponse) and cookie and match and match[2] == 'submissions':
                    # A direct results-page visit must establish the same signed
                    # browser session required by background reads, without
                    # renewing it on each AJAX request.
                    secure = '; Secure' if self.web_url.startswith('https://') else ''
                    headers = dict(response.headers)
                    headers['Set-Cookie'] = f'{_COOKIE}={cookie}; Path=/; Max-Age=3600; HttpOnly; SameSite=Strict{secure}'
                    return PlatformResponse(response.status, response.body, headers)
                return response
            title, body = response
            return self._page(title, body, course=course, cookie=cookie, current_path=path, current_query=form)
        except PlatformNotFound:
            return self._page("찾을 수 없습니다", '<p>현재 수업에 해당 항목이 없습니다.</p>', course=course, status=404, cookie=cookie, current_path=path, current_query=form)
        except PlatformAccessDenied:
            return self._page("접근할 수 없습니다", '<p>현재 수업에서 이 작업을 수행할 수 없습니다.</p>', course=course, status=403, cookie=cookie, current_path=path, current_query=form)
        except (ValueError, PlatformConflict) as exc:
            # Domain errors are intended to be operator-facing. Values are HTML escaped.
            if method == 'POST' and self._inline_draft_save(path, form):
                return PlatformResponse(409 if isinstance(exc, PlatformConflict) else 400,
                    {'ok': False, 'error': {'code': 'draft_conflict' if isinstance(exc, PlatformConflict) else 'draft_input',
                                          'message': str(exc)}})
            if method == 'POST':
                recovered = self._recover_form(path, course, form, session, authorization)
                if recovered:
                    title, body = recovered
                    notice = '<div class="notice error" role="alert"><h3>입력 내용을 확인해 주세요</h3>'
                    notice += _e(exc) + '</div><p>일반 입력은 아래에 유지했습니다. 비밀번호·파일은 다시 입력하거나 선택하세요.</p>'
                    if isinstance(exc, PlatformConflict) and '/rubrics/' not in path:
                        notice += '<p class="hint">다른 탭의 변경을 덮어쓰지 않도록 이전 버전 번호를 유지했습니다. 입력을 따로 보관한 뒤 최신 화면을 다시 열어 확인하세요.</p>'
                    return self._page(title, notice + body, course=course, cookie=cookie,
                                      status=409 if isinstance(exc, PlatformConflict) else 400, current_path=path, current_query=form)
            return self._page("입력 확인이 필요합니다", '<div class="notice error" role="alert">' + _e(exc) +
                              '</div><p>이전 화면으로 돌아가 입력을 수정해 주세요. 저장된 자료는 유지됩니다.</p>',
                              course=course, status=409 if isinstance(exc, PlatformConflict) else 400, cookie=cookie, current_path=path, current_query=form)

    def _page(self, title, body, *, course=None, cookie=None, status=200, current_path='', current_query=None, styles=''):
        if self.principal:
            identity = f'{self.principal.display_name} ({self.principal.username}) · ' + {'admin': '관리자', 'instructor': '담당 교수자', 'assistant': '조교 · 조회 전용', 'evaluator': '평가자 · 조회 전용'}[self.principal.role]
        from .instructor_navigation import page_location
        nav = navigation(self, course, current_path)
        visible_courses = self.courses.list_courses()
        labels = course_location_labels(visible_courses)
        options = '<option value="">수업 선택</option>' + ''.join(
            f'<option value="{_e(c["course_key"])}" {"selected" if course and c["course_key"] == course["course_key"] else ""}>'
            f'{_e(labels[c["course_key"]])}</option>' for c in visible_courses)
        switch = '<form method="get" action="/instructor/switch" class="course-switch"><label for="course_key">교과목·분반 전환</label><div class="actions"><select id="course_key" name="course_key" required>' + options + '</select><button>이동</button></div></form>'
        # Cache-Control and Referrer-Policy belong to the HTTP security boundary;
        # framework-neutral responses must not override those protected headers.
        headers = {"Content-Type": "text/html; charset=utf-8"}
        if cookie:
            secure = "; Secure" if self.web_url.startswith("https://") else ""
            headers["Set-Cookie"] = f"{_COOKIE}={cookie}; Path=/; Max-Age=3600; HttpOnly; SameSite=Strict{secure}"
        account_hint = ('개인 교수자 계정으로 인증되었습니다. 공용 기기에서는 사용 후 로그아웃하세요. '
                        if self.principal else '공유 교수자 계정은 개인별 권한을 제공하지 않습니다. 공용 학생 PC에서 사용하지 마세요. ')
        read_only = bool(self.principal and self.principal.read_only)
        if read_only:
            body = '<p class="notice">조회 전용 계정입니다. 변경·평가 저장·학생 IDE 요청은 담당 교수자에게 요청하세요.</p>' + body
        identity_caption = identity if self.principal else '공유 운영자 계정'
        breadcrumb, back = page_location(self, course, current_path, title, query=current_query,
                                         course_label=labels.get(course['course_key']) if course else None)
        document = ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>{_e(title)} · Autograde</title><style>{_STYLE}{THEME_CSS}{RESPONSIVE_CSS}{PORTAL_STYLE}{DESIGN_STYLE}{STUDENTS_STYLE}{SEATS_STYLE}{ASSIGNMENT_STYLE}{MATERIAL_STYLE}{styles}</style></head><body class="responsive-instructor{" readonly-view" if read_only else ""}"><a class="skip-link" href="#main-content">본문으로 건너뛰기</a><header class="instructor-header"><a class="instructor-brand" href="/instructor"><span class="instructor-brand-mark" aria-hidden="true">A</span><div><h1>Autograde 교수자 포털</h1><small>{_e(identity_caption)}</small></div></a>{switch}</header>'
                    f'<div class="shell"><details class="portal-menu" open><summary>교수자 메뉴 · {_e(title)}</summary><nav class="portal-navigation" aria-label="교수자 메뉴">{nav}</nav></details><main id="main-content" tabindex="-1" data-audience="instructor"><div class="page-heading">{back}<nav class="page-breadcrumb" aria-label="현재 위치">{breadcrumb}</nav><h2>{_e(title)}</h2></div>{body}'
                    '<p class="hint account-notice">' + account_hint +
                    'pilot-local 실행은 보안 격리가 아닙니다.</p></main></div>' + SCRIPT_TAG + '</body></html>')
        return PlatformResponse(status, document, headers)

    @staticmethod
    def _base(course):
        return '/courses/' + quote(course["course_key"], safe="") + '/instructor'

    @staticmethod
    def _inline_draft_save(path, form):
        return form.get('inline_save') == 'yes' and bool(re.fullmatch(
            r'/courses/[a-z0-9_-]+/instructor/drafts/[a-zA-Z0-9_-]+(?:/(?:uploads/(?:starter|solution|negative)|starter-template|grading-template))?', path))

    @staticmethod
    def _form(action, session, content, *, multipart=False, form_kind=None):
        enctype = 'enctype="multipart/form-data"' if multipart else ''
        guarded = bool(re.search(r'/instructor/(?:drafts(?:/[a-zA-Z0-9_-]+(?:/(?:uploads/(?:starter|solution|negative)|starter-template|grading-template))?)?|assignments/[a-zA-Z0-9_-]+/(?:extend|document)|rubrics/preview)$', action))
        guarded = guarded or bool(re.search(r'/rubrics/versions/[^/]+/[0-9]+/submissions/bsub_[A-Za-z0-9_-]+$', action))
        guarded = guarded or bool(re.search(r'/instructor/exam-papers(?:/[A-Za-z0-9_-]+(?:/upload)?)?$', action))
        guarded = guarded or bool(re.search(r'/instructor/materials(?:/mat_[A-Za-z0-9_-]+(?:/(?:upload(?:-batch)?|revise))?)?$', action))
        guarded = guarded or bool(re.search(r'/instructor/content(?:/cc_[0-9a-f]{32}/(?:upload|metadata))?$', action))
        guarded = guarded or action.endswith('/instructor/gradebook/import')
        guard = 'data-dirty-guard' if guarded else ''
        notice = '<p data-save-status role="status" aria-live="polite">각 영역의 저장 버튼을 눌러야 보존됩니다.</p>' if guarded else ''
        identity = f'data-form-kind="{_e(form_kind)}"' if form_kind else ''
        inline = 'data-inline-draft-save' if InstructorWeb._inline_draft_save(action, {'inline_save': 'yes'}) else ''
        return (f'<form method="post" action="{_e(action)}" {enctype} {guard} {identity} {inline}>' + notice +
                f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">{content}</form>')

    @staticmethod
    def _redirect(path):
        return PlatformResponse(303, None, {"Location": path})

    def _root_request(self, method, path, form, session):
        if self.operations is not None:
            from . import operations_web
            if operations_web.matches(path):
                return operations_web.request(self, method, path, form, session)
        if method == 'GET' and path == '/instructor/switch':
            return self._redirect(self._base(self.courses.get_course(_value(form, 'course_key'))))
        if method == 'GET' and path == '/instructor':
            return portal_home(self, form)
        if method == 'GET' and (path == '/instructor/admin' or path.startswith('/instructor/admin/subjects/')):
            return self._admin_page(path, session)
        if method == "POST" and path == "/instructor/courses":
            course = self.courses.create_course(code=_value(form, "code"), name=_value(form, "name"),
                                                year=int(_value(form, "year")), semester=_value(form, "semester"),
                                                section=_value(form, "section"), description=_value(form, "description"))
            return self._redirect(self._base(course))
        raise PlatformNotFound()

    def _recover_form(self, path, course, form, session, authorization):
        """Re-render the failed POST's form. All GETs below are read-only.

        Keep the original revision fence and never restore a credential/file.
        Unknown actions and inaccessible/locked forms use the generic error.
        """
        try:
            if path == '/instructor/courses':
                title, body = self._admin_page('/instructor/admin', session)
            elif course:
                base = self._base(course)
                route = path[len(base) + 1:]
                if route == 'delete':
                    # Refresh deletion counts and require a new typed code;
                    # never restore the previous destructive confirmation.
                    return self._course_request('GET', course, route, {}, session, authorization)
                if route in {'rubrics/preview', 'rubrics/register'} and self.rubrics:
                    from .instructor_rubric import editor
                    self.rubrics._writable(course)
                    title, body = editor(self, course, session, _value(form, 'document'))
                    return title, FormRecovery.restore(body, base + '/rubrics/preview', form)
                if route == 'content' and self.content_service is not None:
                    target = route
                elif self.content_service is not None and re.fullmatch(r'content/cc_[0-9a-f]{32}/(?:upload|metadata|remove|publish|withdraw)', route):
                    target = '/'.join(route.split('/')[:2])
                elif route == 'materials' and self.student_materials:
                    target = route
                elif self.student_materials and re.fullmatch(r'materials/mat_[A-Za-z0-9_-]+/batch-review/mbatch_[0-9a-f]{32}/(?:apply|cancel|refresh)', route):
                    target = route.rsplit('/', 1)[0]
                elif self.student_materials and re.fullmatch(r'materials/mat_[A-Za-z0-9_-]+(?:/(?:upload|upload-batch|publish|archive|revise|remove/[0-9]+))?', route):
                    target = '/'.join(route.split('/')[:2])
                elif route == 'exam-papers' and self.exam_papers:
                    target = route
                elif self.exam_papers and re.fullmatch(r'exam-papers/[A-Za-z0-9_-]+(?:/(?:upload|publish|archive))?', route):
                    target = '/'.join(route.split('/')[:2])
                elif route == 'drafts':
                    target = 'assignments/new'
                elif route in {'update', 'status'}:
                    target = 'settings'
                elif route == 'students':
                    target = 'students'
                elif re.fullmatch(r'drafts/[a-zA-Z0-9_-]+', route):
                    target = route
                elif re.fullmatch(r'drafts/[a-zA-Z0-9_-]+/uploads/(starter|solution|negative)', route):
                    target = route.split('/uploads/')[0]
                elif re.fullmatch(r'drafts/[a-zA-Z0-9_-]+/starter-template', route):
                    target = route.rsplit('/', 1)[0]
                elif re.fullmatch(r'drafts/[a-zA-Z0-9_-]+/grading-template', route):
                    target = route.rsplit('/', 1)[0]
                elif re.fullmatch(r'drafts/[a-zA-Z0-9_-]+/delete', route):
                    target = route.rsplit('/', 1)[0]
                elif re.fullmatch(r'assignments/[a-zA-Z0-9_-]+/(extend|hide|archive|delete|restore)', route):
                    target = route.rsplit('/', 1)[0]
                elif re.fullmatch(r'assignments/[a-zA-Z0-9_-]+/document', route):
                    target = route
                else:
                    return None
                recovery_values = {}
                if target.startswith('materials/'):
                    from .instructor_material_filters import MaterialFilters
                    recovery_values = MaterialFilters.from_values(form).query()
                    recovery_values['_material_recovery_action'] = route
                elif target.startswith(('assignments/', 'drafts/')):
                    recovery_values = assignment_catalog_context(form)
                response = self._course_request('GET', course, target, recovery_values, session, authorization)
                if isinstance(response, PlatformResponse):
                    return None
                title, body = response
            else:
                return None
            restored = FormRecovery.restore(body, path, form)
            return (title, restored) if restored else None
        except (ValueError, PlatformNotFound, PlatformAccessDenied, PlatformConflict):
            return None

    def _admin_page(self, path, session):
        courses = self.courses.management_overview()
        match = re.fullmatch(r'/instructor/admin/subjects/([a-z0-9_-]{1,32})', path)
        if path != '/instructor/admin' and not match:
            raise PlatformNotFound()
        code = match[1] if match else None
        groups = {}
        for course in courses:
            groups.setdefault(course['code'], []).append(course)
        if code is not None and code not in groups:
            raise PlatformNotFound()
        body = ('<p>교과목을 선택한 뒤 학년도·학기·분반 단위로 학생, 과제, 제출을 관리합니다. '
                '같은 학번도 분반마다 별도 수강·인증 범위가 적용됩니다.</p>'
                '<details><summary>현황 집계 기준과 완료 판정 안내</summary><div class="notice">현황은 활성 학생 × 활성 과제 릴리스의 최신 제출 기준입니다. '
                '재제출 횟수를 합산하지 않습니다. <strong>기준 충족은 공개된 총점이 만점인 제출</strong>이며 '
                '교수자의 최종 평가·수료 판정이 아닙니다. 비활성 수강과 비활성 과제는 집계에서 제외합니다. '
                '미제출은 아직 접수본이 없다는 뜻이며 마감 위반 판정이 아닙니다.</div></details>')
        if code is None:
            body += (f'<div class="ui-toolbar"><p>교과목 {len(groups)}개 · 분반/수업 {len(courses)}개</p><div class="ui-actions">'
                     '<a class="ui-action" href="/instructor/admin">현황 새로고침</a>')
            if not self.principal or self.principal.role == 'admin':
                body += '<a class="ui-action primary" href="#course-registration">새 교과목 등록</a>'
            body += '</div></div><div class="grid">'
            for subject, offerings in groups.items():
                title = next((c['name'] for c in offerings if c['name']), subject)
                body += (f'<section class="ui-subject-card"><span class="ui-subject-code">{_e(subject)}</span><h3>{_e(title)}</h3>'
                         '<dl class="ui-subject-metrics">'
                         f'<div><dt>분반·수업</dt><dd>{len(offerings)}</dd></div>'
                         f'<div><dt>수강 중</dt><dd>{sum(c["active_students"] for c in offerings)}</dd></div>'
                         f'<div><dt>미제출</dt><dd>{sum(c["not_submitted"] for c in offerings)}</dd></div></dl>'
                         f'<p>기준 충족 {sum(c["completed"] for c in offerings)} · 수정 필요 {sum(c["needs_work"] for c in offerings)}</p>'
                         f'<a class="ui-action" href="/instructor/admin/subjects/{_e(subject)}">분반 관리하기 <span aria-hidden="true">→</span></a></section>')
            body += '</div>'
            if not self.principal or self.principal.role == 'admin':
                body += '<section id="course-registration"><h3>교과목·첫 분반 등록</h3>'
                body += self._form('/instructor/courses', session, self._course_fields({}) + _button('교과목·분반 등록')) + '</section>'
            elif not courses:
                body += '<p>할당된 교과목·분반이 없습니다. 관리자에게 담당 수업 권한을 요청하세요.</p>'
            from .instructor_course_deletion import history as deletion_history
            body += deletion_history(self)
            title = '담당 수업 · 교과목별 현황' if self.principal and self.principal.role == 'instructor' else '관리자 · 교과목별 현황'
            return title, body
        offerings = groups[code]
        body += ('<div class="ui-toolbar"><div class="ui-actions"><a class="ui-action" href="/instructor/admin">전체 교과목</a>'
                 '<a class="ui-action" href="' + _e(path) + '">현황 새로고침</a></div>')
        if not self.principal or self.principal.role == 'admin':
            body += '<a class="ui-action primary" href="#section-registration">새 분반 등록</a>'
        body += '</div>'
        periods = {}
        for course in offerings:
            periods.setdefault((course['year'], course['semester']), []).append(course)
        semesters = {'1': '1학기', '2': '2학기', 'summer': '여름학기', 'winter': '겨울학기'}
        for (year, semester), sections in periods.items():
            label = f'{year}학년도 · {semesters.get(semester, semester)}' if year else '기존 수업 · 학기·분반 정보 보완 필요'
            body += f'<section><h3>{_e(label)}</h3>'
            offering_rows = []
            for course in sections:
                base = self._base(course)
                offering_rows.append((f'<a href="{base}">{_e(course["section"] or "분반 미설정")} · {_e(course["name"] or course["code"])}</a>',
                         _e(_STATUS[course['status']]), f'{course["active_students"]} / {course["enrolled_students"]}',
                         str(course['active_assignments']),
                         f'기준 충족 <strong>{course["completed"]}</strong> · 수정 필요 <strong>{course["needs_work"]}</strong><br>'
                         f'미제출 {course["not_submitted"]} · 채점·공개 대기 {course["waiting"]}<br>처리 오류 {course["errors"]} · 확인 필요 {course["unknown"]}',
                         f'<div class="ui-course-actions"><a class="ui-action" href="{base}/students">학생 명단</a>'
                         + (f'<a class="ui-action" href="{base}/assignments">과제 관리</a>' if self.assignments is not None else '') +
                         f'<a class="ui-action" href="{base}/submissions">결과·코드 확인</a><a class="ui-action" href="{base}/settings">분반 설정</a></div>'))
            body += result_table(('분반 / 수업명', '운영 상태', '수강 중 / 등록', '활성 과제', '제출 현황 (학생 × 과제)', '관리'),
                                 offering_rows, code + ' 분반별 최신 현황') + '</section>'
        template = next((c for c in offerings if c['year']), offerings[0])
        defaults = dict(code=code, name=template['name'], year=template['year'] or datetime.now().year,
                        semester=template['semester'] or '1', section='', status='preparation')
        fields = self._course_fields(defaults)
        if not self.principal or self.principal.role == 'admin':
            body += '<section id="section-registration"><h3>이 교과목에 분반 추가</h3><p>학년도·학기·분반을 확인하세요. 학생·과제·비밀번호는 다른 분반에서 자동 복사하지 않습니다.</p>'
            body += self._form('/instructor/courses', session, fields + _button('새 분반 등록')) + '</section>'
        return code + ' · 학기·분반 관리', body

    def _course_fields(self, course):
        fields = _field('name', '수업명', course.get('name'), required=True, extra='maxlength="100"')
        if not course or course.get('status') == 'preparation' or course.get('legacy'):
            fields += _grid(_field('code', '교과목 코드', course.get('code'), required=True, extra='pattern="[a-z0-9_-]{1,32}" maxlength="32"'),
                            _field('year', '학년도', course.get('year') or datetime.now().year, kind='number', required=True),
                            _select('semester', '학기', [('1', '1학기'), ('2', '2학기'), ('summer', '여름'), ('winter', '겨울')], course.get('semester')),
                            _field('section', '분반', course.get('section', '01'), required=True, extra='maxlength="16"'))
        fields += _textarea('description', '수업 설명', course.get('description'))
        if 'revision' in course:
            fields += f'<input type="hidden" name="revision" value="{course["revision"]}">'
        return fields

    def _course_request(self, method, course, route, form, session, authorization):
        base = self._base(course)
        key = course['course_key']
        if route == 'semester-results' or route.startswith('semester-results/'):
            from .instructor_navigation import can_review_semester
            from .instructor_semester_web import request
            def reauthorize_semester():
                current = self._scoped(authorization)
                if not can_review_semester(current):
                    raise PlatformAccessDenied()
                return current.courses.get_course(key)
            return request(self, method, course, route, form, reauthorize=reauthorize_semester)
        if route == 'gradebook' or route.startswith('gradebook/'):
            from .instructor_gradebook import request
            return request(self, method, course, route, form, session)
        if route == 'privacy-archive':
            from .instructor_course_privacy import request
            def authorize_archive():
                current = self._scoped(authorization)
                if current.principal and current.principal.read_only:
                    raise PlatformAccessDenied()
                return current.courses.get_course(key)
            return request(self, method, course, form, session, reauthorize=authorize_archive)
        if route == 'registrations' or route.startswith('registrations/'):
            from .student_registration_web import instructor_request
            def authorize_member_recovery():
                current = self._scoped(authorization)
                if current.principal and current.principal.role != 'admin':
                    raise PlatformAccessDenied('공통 회원 비밀번호 복구는 관리자에게 요청하세요.')
                return current.courses.get_course(key)
            return instructor_request(self, method, course, route, form, session,
                                      reauthorize=lambda: self._scoped(authorization).courses.get_course(key),
                                      reauthorize_reset=authorize_member_recovery)
        if route == 'delete':
            from .instructor_course_deletion import request
            def authorize_deletion():
                current = self._scoped(authorization)
                if current.principal and current.principal.role != 'admin':
                    raise PlatformAccessDenied()
                return current.courses.get_course(key)
            return request(self, method, course, form, session, reauthorize=authorize_deletion)
        if route == 'environments':
            if method == 'POST':
                mode = _value(form, 'practice_mode')
                if set(form) != {'csrf', 'revision', 'practice_mode'} or mode not in {'local', 'remote'}:
                    raise ValueError('실습 실행 위치를 선택하세요.')
                self.courses.set_remote_practice(key, mode == 'remote', revision=int(_value(form, 'revision')))
                return self._redirect(base + '/environments')
            response = environment_page(self, course, session)
            # A worker status read may block briefly. Recheck revocations before
            # returning any student session details obtained during that read.
            self._scoped(authorization).courses.get_course(key)
            return response
        if route == 'classroom' and method == 'GET':
            from .instructor_classroom import page
            return page(self, course, session)
        if route == 'extensions' or route.startswith('extensions/'):
            from .extension_distribution import ExtensionStorageError
            from .instructor_extensions import request
            try:
                return request(self, method, course, route, form, session,
                               reauthorize=lambda: self._scoped(authorization).courses.get_course(course['course_key']))
            except ExtensionStorageError:
                return self._page('확장 저장소 확인 필요',
                                  '<div class="notice error" role="alert">확장 파일 저장소를 사용할 수 없습니다. '
                                  '서버 저장 공간·권한·파일 무결성을 운영자에게 확인해 주세요.</div>'
                                  '<p>원본 VSIX를 보관하고 목록에서 등록·배포 상태를 확인한 뒤 다시 시도하세요.</p>'
                                  f'<p><a href="{_e(base)}/extensions">IDE 확장 배포 다시 확인</a></p>',
                                  course=course, status=503, current_path=base + '/extensions')
        if route == 'content' or route.startswith('content/'):
            from .content_store import ContentStorageError
            from .instructor_content import request
            try:
                return request(self, method, course, route, form, session,
                               reauthorize=lambda: self._scoped(authorization).courses.get_course(course['course_key']))
            except ContentStorageError:
                return self._page('콘텐츠 저장소 확인 필요',
                                  '<div class="notice error" role="alert"><p>콘텐츠 저장소를 사용할 수 없습니다. '
                                  '서버의 Git 설치·저장 공간·파일 상태를 운영자에게 확인해 주세요.</p></div>'
                                  '<p>이전 공개본은 유지됩니다. 목록에서 저장 상태를 확인한 뒤 다시 시도하세요. '
                                  '입력 원본은 따로 보관해 주세요.</p>'
                                  f'<p><a href="{_e(base)}/content">콘텐츠 목록 다시 확인</a></p>',
                                  course=course, status=503, current_path=base + '/content')
        if route == 'materials' or route.startswith('materials/'):
            from .instructor_student_materials import request
            return request(self, method, course, route, form, session)
        if route == 'exam-papers' or route.startswith('exam-papers/'):
            from .instructor_exam_papers import request
            return request(self, method, course, route, form, session)
        if route == 'rubrics' or route.startswith('rubrics/'):
            from .instructor_rubric import request
            import sqlite3
            try:
                return request(self, method, course, route, form, session)
            except sqlite3.Error:
                return self._page('루브릭 저장소 확인 필요', '<p>저장소를 사용할 수 없습니다. 입력 원본을 보관하고 잠시 후 목록에서 등록 여부를 확인하세요. 반복되면 서버 운영자에게 문의하세요.</p>',
                                  course=course, status=503, current_path=base + '/rubrics')
        from .instructor_download_web import request as download_request
        download = download_request(self, method, course, route,
            reauthorize=lambda: self._scoped(authorization).courses.get_course(key))
        if download is not None:
            return download
        comparison = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/compare/(bsub_[A-Za-z0-9_-]+)(?:/files/([0-9]{1,5}))?', route)
        if comparison and method == 'GET' and self.submission_review:
            return self.submission_review(key, authorization, comparison[1], int(comparison[3]) if comparison[3] else None, compare_id=comparison[2])
        history = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/history/([0-9]{1,6})', route)
        if history and method == 'GET' and self.submission_review:
            return self.submission_review(key, authorization, history[1], None, history_offset=int(history[2]))
        review = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)(?:/files/([0-9]{1,5}))?', route)
        if review and method == 'GET' and self.submission_review:
            return self.submission_review(key, authorization, review[1], int(review[2]) if review[2] else None)
        if route == 'submissions' and method == 'GET':
            from .instructor_navigation import results_url
            destination = results_url(self, course, form)
            if destination.startswith('/app'):
                return self._redirect(destination)
            if self.submissions:
                response = self.submissions(key, authorization)
                if form.get('legacy') == '1':
                    from .instructor_results import legacy_results_links
                    if isinstance(response, (InstructorPageFragment, PlatformResponse)) and isinstance(response.body, str):
                        response = replace(response, body=legacy_results_links(response.body, base, form))
                    elif isinstance(response, tuple) and len(response) == 2:
                        response = (response[0], legacy_results_links(response[1], base, form))
                return response
            return '제출·채점 현황', '<p>현재 서버에서 제출 현황 연결이 제공되지 않습니다.</p>'
        if route == 'submissions/live' and method == 'GET' and self.submission_updates:
            return self.submission_updates(key, authorization)
        if route.startswith('students'):
            response = self._student_request(method, course, route, form, session)
            self._scoped(authorization).courses.get_course(key)
            return response
        if route.startswith(('assignments', 'assignment-templates', 'grading-templates', 'drafts', 'checks')):
            if self.assignments is None:
                raise PlatformNotFound()
            return self._assignment_request(method, course, route, form, session)
        if method == 'POST' and route == 'update':
            fields = {name: _value(form, name) for name in ('code', 'name', 'semester', 'section', 'description') if name in form}
            if 'year' in form:
                fields['year'] = int(_value(form, 'year'))
            fields['revision'] = int(_value(form, 'revision'))
            self.courses.update_course(key, **fields)
            return self._redirect(base + '/settings')
        if method == 'POST' and route == 'status':
            if _value(form, 'confirm') != 'yes':
                raise ValueError('수업 상태 변경의 영향을 확인해 주세요.')
            if _value(form, 'status') == 'archived':
                # Legacy forms cannot silently become destructive after an
                # upgrade. Always review the new privacy closure explicitly.
                return self._redirect(base + '/privacy-archive')
            self.courses.set_status(key, _value(form, 'status'))
            return self._redirect(base)
        if method == 'GET' and not route:
            return self._course_overview(course)
        if method != 'GET' or route != 'settings':
            raise PlatformNotFound()
        body = f'<p>수업 상태: <strong>{_e(_STATUS.get(course["status"], course["status"]))}</strong></p>'
        body += f'<div class="actions"><a class="button" href="{base}/students">학생 등록</a><a class="button" href="{base}/assignments">과제 등록·검증</a></div>'
        body += f'<p>학생 접속: <a href="/courses/{_e(key)}/login">{_e(self.web_url)}/courses/{_e(key)}/login</a></p>'
        if course['status'] != 'archived':
            body += '<section><h3>수업 정보 수정</h3>' + self._form(base + '/update', session, self._course_fields(course) + _button('수업 정보 저장')) + '</section>'
        else:
            body += '<p>보관된 수업입니다. 개인정보 파기 결과를 확인하세요. 파기한 학생 기록은 복원할 수 없습니다.</p>'
        body += '<section><h3>운영 상태</h3>'
        if course['status'] != 'archived':
            body += self._form(base + '/status', session, _select('status', '변경할 상태', [('preparation', '준비'), ('active', '운영')], course['status']) +
                               _checkbox('confirm', '학생 접근에 미치는 영향을 확인했습니다.') + _button('수업 상태 변경'))
        body += ('<p>수업 보관은 개인별 학생 기록 파기를 포함합니다. 교수자 공용 과제·자료와 허용된 집계 통계만 남깁니다. 진행 중 작업이 있으면 보관할 수 없습니다.</p>'
                 f'<a class="button" href="{base}/privacy-archive">수업 보관·파기 {"결과 확인" if course["status"] == "archived" else "범위 확인"}</a></section>')
        if not self.principal or self.principal.role == 'admin':
            body += ('<section><h3>교과목 영구 삭제</h3><p>수강·과제·제출·자료와 이 수업의 기록을 함께 삭제합니다. '
                     '보관을 거치지 않고 삭제 범위를 먼저 확인할 수 있습니다.</p>'
                     f'<a class="button" href="{base}/delete">삭제 범위 확인</a></section>')
        return '수업 설정', body

    def _course_overview(self, course):
        base = self._base(course)
        body = f'<p>수업 상태: <strong>{_e(_STATUS.get(course["status"], course["status"]))}</strong></p>'
        body += course_summary(self, course)
        if course['status'] != 'archived' and not (self.principal and self.principal.read_only):
            body += ('<div class="ui-task-launcher"><div><h3>다음 실습을 준비하세요</h3>'
                     '<p>학생 명단을 확인하고 문제·채점 자료를 함께 등록하면 수업 준비를 시작할 수 있습니다.</p></div><div class="ui-actions">')
            if self.assignments is not None:
                body += f'<a class="ui-action primary" href="{base}/assignments/new">새 과제 만들기</a>'
            body += f'<a class="ui-action" href="{base}/students">학생 명단 관리</a></div></div>'
        body += '<div class="portal-section-heading"><h3>수업 업무</h3>'
        body += f'<a href="/courses/{_e(course["course_key"])}">학생용 수업 화면</a></div>'
        body += course_workflows(self, course)
        if self.catalog:
            catalog = self.catalog.list(course['course_key'], visibility='open')
            body += f'<section><div class="ui-toolbar"><h3>진행 중인 과제 {catalog["count"]}개</h3><a class="ui-action" href="{base}/assignments?visibility=open">진행 과제 전체 보기</a></div><p class="meta">{_e(_timestamp(catalog["generated_at"]))} KST 기준 · 수락·제출 학생 수는 해당 공개본 전체 이력 기준입니다.</p>'
            if not catalog['items']:
                body += '<p>진행 중인 과제가 없습니다. 초안·공개 예약·마감 과제는 과제 관리에서 확인하세요.</p>'
            body += '<ul class="ui-assignment-list">'
            for item in catalog['items'][:5]:
                body += (f'<li><div><h4>{_e(item["title"])}</h4><p>마감: {_e(_timestamp(item["due_at"]) or "마감 없음")} · '
                         f'수락 {item["accepted_students"]}명 · 제출 {item["submitted_students"]}명</p></div>'
                         f'<a class="ui-action" href="{base}/assignments/{_e(item["assignment_id"])}" aria-label="{_e(item["title"])} 관리">과제 확인·관리 <span aria-hidden="true">→</span></a></li>')
            body += '</ul></section>'
        return '수업 개요', body

    def _password_result(self, result, base, title='학생 등록 완료'):
        password = result.get('password')
        body = '<p>요청한 학생 정보가 저장되었습니다.</p>'
        if password:
            body += f'<div class="notice"><p>학생에게 개별 전달할 비밀번호: <strong><code>{_e(password)}</code></strong></p><p>이 응답에서만 표시됩니다. 목록에서 조회할 수 없으며 응답 유실 시 다시 초기화하세요.</p></div>'
        return title, body + f'<a class="button" href="{base}/students">수강생 관리로</a>'

    def _student_request(self, method, course, route, form, session):
        base = self._base(course)
        key = course['course_key']
        if method == 'GET' and route == 'students/reset-guide':
            return '학생 전체 초기화 안내', ('<div class="notice warning">학생 전체 초기화는 복구가 필요한 위험 작업입니다. '
                '현재 웹에서는 실행할 수 없으며 온라인 초기화 버튼을 제공하지 않습니다.</div>'
                '<ol><li>수업 코드와 보존할 다른 수업을 확인합니다.</li><li>서버와 채점 작업을 정상 종료합니다.</li>'
                '<li>운영자가 오프라인 초기화 명령으로 미리보기를 확인합니다.</li>'
                '<li>백업과 수업 코드·상태 지문 재확인 후 적용합니다.</li>'
                '<li>학생을 다시 등록하고 학생 로그인·수령을 시험합니다.</li></ol>'
                '<p>과제 정의는 보존하지만 선택 수업의 학생 수강·인증·제출·점수는 초기화 대상입니다. '
                '세부 명령은 저장소의 docs/operations/course-student-reset.md 운영 안내를 따르세요.</p>'
                f'<a href="{base}/students">수강생 관리로 돌아가기</a>')
        if method == 'POST' and route == 'students':
            result = self.students.add_student(key, student_key=_value(form, 'student_key'), name=_value(form, 'name'),
                                               active=_active_value(form), password=_value(form, 'password') or None)
            return self._password_result(result, base)
        if method == 'GET' and route == 'students/import/template':
            return PlatformResponse(200, 'student_key,active,password,name\n', {'Content-Type': 'text/csv; charset=utf-8',
                'Content-Disposition': 'attachment; filename="course-students-template.csv"'})
        if method == 'POST' and route == 'students/import/preview':
            content = form.get('file')
            if not isinstance(content, bytes):
                raise ValueError('학생 CSV 파일을 선택해 주세요.')
            preview = self.students.preview_csv(key, content, session_id=session['sid'], auto_generate=_value(form, 'auto_generate') == 'yes')
            labels = {'new': '신규', 'unchanged': '동일', 'changed': '상태 변경', 'error': '오류'}
            password_labels = {'none': '없음', 'keep': '유지', 'specified': '직접 지정', 'generate': '신규 발급'}
            rows = ''.join('<tr>' + ''.join(f'<td>{_e(v)}</td>' for v in (row['row'], row['student_key'], row.get('name'), labels.get(row['status'], row['status']), password_labels.get(row.get('password_action'), '확인 필요'),
                          '; '.join(str(error.get('field', '')) + ': ' + str(error.get('message', '')) for error in row.get('errors', [])))) + '</tr>' for row in preview['rows'])
            body = '<p>아래 수업에만 적용됩니다. 파일에 없는 기존 학생은 유지합니다. 비밀번호 원문은 표시하지 않습니다.</p><div class="table-scroll"><table><thead><tr><th>행</th><th>학번</th><th>이름</th><th>구분</th><th>비밀번호</th><th>확인 사항</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
            if preview['valid']:
                body += self._form(base + '/students/import/apply', session, f'<input type="hidden" name="preview_id" value="{_e(preview["preview_id"])}">' +
                                   _checkbox('confirm', '신규 등록 및 수강 상태 변경 내용을 확인했습니다.') + _button('미리보기 내용 적용'))
            else:
                body += '<div class="notice error">오류가 있어 전체 미적용 상태입니다. CSV를 수정하여 다시 올려 주세요.</div>'
            return '학생 CSV 미리보기', body + f'<p><a href="{base}/students">수강생 관리로</a></p>'
        if method == 'POST' and route == 'students/import/apply':
            if _value(form, 'confirm') != 'yes':
                raise ValueError('미리보기의 변경 내용을 확인해 주세요.')
            result = self.students.apply_csv(key, _value(form, 'preview_id'), session_id=session['sid'])
            body = f'<p>{_e(result["count"])}명의 등록 내용을 적용했습니다.</p>'
            if result.get('replayed'):
                body += '<p>이미 처리한 요청입니다. 비밀번호는 다시 표시하지 않습니다.</p>'
            if result.get('passwords'):
                body += '<div class="notice"><p>일회 발급 비밀번호입니다. 학생에게 개별 전달하세요.</p><table><tr><th>학번</th><th>비밀번호</th></tr>' + ''.join(
                    f'<tr><td>{_e(p["student_key"])}</td><td><code>{_e(p["password"])}</code></td></tr>' for p in result['passwords']) + '</table></div>'
            return '학생 일괄 등록 완료', body + f'<a href="{base}/students">수강생 관리로</a>'
        entry_detail = re.fullmatch(r'students/entry/([0-9]+)(?:/(reset|status|name))?', route)
        if entry_detail:
            # Enrollment IDs are safe URL segments even when a legacy student key
            # contains a slash or non-ASCII text. Resolve inside this course only.
            found = next((item for item in self.students.list_students(key)
                          if str(item['enrollment_id']) == entry_detail[1]), None)
            if found is None:
                raise PlatformNotFound()
            student_key, action = found['student_key'], entry_detail[2]
            detail = True
        else:
            detail = re.fullmatch(r'students/([^/]+)(?:/(reset|status|name))?', route)
            if detail:
                student_key, action = detail.groups()
        if detail:
            student = self.students.get_student(key, student_key)
            if method == 'POST' and action:
                if _value(form, 'confirm') != 'yes':
                    raise ValueError('학생 인증 폐기 영향을 확인해 주세요.')
                reason = _value(form, 'reason')
                if not reason.strip():
                    raise ValueError('변경 사유를 입력해 주세요.')
                if action == 'name':
                    self.students.update_name(key, student_key, name=_value(form, 'name'),
                                              expected_name=_value(form, 'expected_name'), reason=reason)
                    return self._redirect(base + '/students/entry/' + str(student['enrollment_id']))
                if action == 'reset':
                    result = self.students.reset_password(key, student_key, password=_value(form, 'password') or None, reason=reason)
                else:
                    result = self.students.set_active(key, student_key, _active_value(form, ''), reason=reason)
                return self._password_result(result, base, '학생 정보 변경 완료')
            if method != 'GET' or action:
                raise PlatformNotFound()
            link = base + '/students/entry/' + str(student['enrollment_id'])
            from .instructor_students import access_status
            from .student_registration import StudentRegistration
            snapshot = next((row for row in StudentRegistration(self.students.state).roster_overview(key)
                             if row['enrollment_id'] == student['enrollment_id']), None)
            if snapshot is None:
                raise PlatformNotFound()
            status = access_status(snapshot, course['status'])
            body = f'<p><a href="{base}/students">수강생 관리로 돌아가기</a></p>'
            body += f'<p>학번: {_e(student_key)} · 이름: {_e(student.get("name"))} · {"수강 중" if student["active"] else "비활성"}</p>'
            body += f'<p role="status"><strong>{_e(status["label"])}</strong> · {_e(status["reason"])}</p>'
            if course['status'] == 'archived':
                return '학생 상세', body + '<p>보관된 수업에서는 학생 정보를 변경할 수 없습니다.</p>'
            if self.principal and self.principal.role != 'admin':
                body += '<p class="notice">학생 이름은 여러 수업이 공유하는 정보입니다. 이름 변경은 관리자에게 요청하세요.</p>'
            else:
                body += '<section><h3>학생 이름 수정</h3><p>이름은 이 학생이 수강하는 다른 수업에도 표시되는 공통 정보입니다. 비밀번호와 학번은 변경하지 않습니다.</p>'
                name_fields = f'<input type="hidden" name="expected_name" value="{_e(student.get("name"))}">'
                name_fields += _field('name', '학생 이름', student.get('name'), extra='maxlength="100"')
                name_fields += _field('reason', '이름 수정 사유', required=True).replace('id="reason"', 'id="name_reason"').replace('for="reason"', 'for="name_reason"')
                body += self._form(link + '/name', session, name_fields + _checkbox('confirm', '다른 수업의 학생 이름에도 반영됨을 확인했습니다.') + _button('학생 이름 저장')) + '</section>'
            body += '<div class="notice warning">비밀번호 초기화·수강 변경 시 해당 수업의 웹/확장 연결과 미사용 수령 코드를 폐기합니다. 다른 수업은 유지합니다. 재활성화하면 새 비밀번호가 필요합니다.</div>'
            if student['active']:
                body += '<section><h3>비밀번호 초기화</h3>' + self._form(link + '/reset', session, _field('password', '새 비밀번호 (비우면 자동 발급)', kind='password', extra='pattern="[0-9]{6}" maxlength="6" autocomplete="new-password"') +
                    _field('reason', '초기화 사유', required=True) + _checkbox('confirm', '이 수업의 기존 인증이 폐기됨을 확인했습니다.') + _button('비밀번호 초기화', danger=True)) + '</section>'
            body += '<section><h3>수강 상태 변경</h3>' + self._form(link + '/status', session, f'<input type="hidden" name="active" value="{"false" if student["active"] else "true"}">' +
                    _field('reason', '변경 사유', required=True).replace('id="reason"', 'id="status_reason"').replace('for="reason"', 'for="status_reason"') + _checkbox('confirm', '기존 인증은 복원되지 않음을 확인했습니다.') + _button('수강 비활성화' if student['active'] else '새 비밀번호로 재활성화', danger=student['active'])) + '</section>'
            return '학생 상세', body
        if method != 'GET' or route != 'students':
            raise PlatformNotFound()
        from .instructor_students import overview
        body = overview(self, course, form)
        if course['status'] == 'archived':
            return '수강생 관리', body + '<p>보관된 수업입니다. 수업 설정에서 개인별 기록 파기 결과를 확인하세요. 등록·수정은 차단됩니다.</p>'
        body += '<details id="legacy-registration" class="roster-legacy roster-write-only"><summary>전용 비밀번호로 학생 등록 <small>회원 가입 없이 사용하는 기존 방식</small></summary><div class="roster-legacy-content"><p>회원 가입 없이 수업 전용 비밀번호를 발급합니다. 회원 가입 방식으로 운영하려면 상단의 수강 명단 등록을 사용하세요.</p>' + self._form(base + '/students', session, _field('student_key', '학번 (앞자리 0 포함)', required=True) +
                _field('name', '이름 (선택)') + _select('active', '수강 상태', [('true', '수강 중'), ('false', '비활성')], 'true') +
                _field('password', '숫자 6자리 비밀번호 (비우면 자동 발급)', kind='password', extra='pattern="[0-9]{6}" maxlength="6" autocomplete="new-password"') + _button('학생 등록')) + '</div></details>'
        body += f'<details id="legacy-import" class="roster-legacy roster-write-only"><summary>전용 비밀번호 명단 가져오기 <small>기존 방식의 CSV 일괄 등록</small></summary><div class="roster-legacy-content"><p>UTF-8 CSV, 1 MiB·1000행 이하. 기존 학생 비밀번호 변경은 상세 화면에서 별도로 진행합니다. 회원 가입용 수강 명단 CSV와 형식이 다릅니다.</p><a class="ui-action secondary" href="{base}/students/import/template">CSV 양식 다운로드</a>'
        body += self._form(base + '/students/import/preview', session, _field('file', '학생 CSV 파일', kind='file', required=True, extra='accept=".csv,text/csv"') +
                           '<label><input type="checkbox" name="auto_generate" value="yes"> 신규 학생의 빈 비밀번호를 자동 발급</label>' + _button('CSV 검증·미리보기'), multipart=True) + '</div></details>'
        body += f'<p class="roster-reset"><a href="{base}/students/reset-guide">학생 전체 초기화 절차 안내</a></p>'
        return '수강생 관리', body

    @staticmethod
    def _draft_fields(form):
        fields = {name: _value(form, name) for name in ('title', 'description', 'language', 'mode', 'platform', 'result_policy') if name in form}
        for name in ('opens_at', 'due_at'):
            if name in form:
                fields[name] = _utc(_value(form, name))
        if 'due_at' in form and not fields.get('due_at') and _value(form, 'no_deadline') != 'yes':
            raise ValueError('마감 시간을 입력하거나 시험용 마감 없음을 명시적으로 선택해 주세요.')
        if 'negative_score' in form:
            fields['negative_score'] = float(_value(form, 'negative_score'))
        if 'tests_present' in form:
            tests = []
            for index in range(50):
                title = _value(form, f'test_{index}_title')
                incoming = _value(form, f'test_{index}_input')
                outgoing = _value(form, f'test_{index}_output')
                weight = _value(form, f'test_{index}_weight')
                hint = _value(form, f'test_{index}_hint')
                evaluation = _value(form, f'test_{index}_evaluation')
                if not any((title, incoming, outgoing, weight, hint, evaluation)):
                    continue
                tests.append({'title': title or f'케이스 {index + 1}', 'input': incoming, 'output': outgoing,
                              'weight': float(weight), 'public': _value(form, f'test_{index}_public') == 'yes',
                              **({'hint': hint} if hint else {}),
                              **({'evaluation': evaluation} if evaluation else {})})
            fields['tests'] = tests
        return fields

    def _assignment_request(self, method, course, route, form, session):
        base = self._base(course)
        key = course['course_key']
        if not self.assignments:
            return '과제 관리', '<p>현재 서버에서 과제 등록 기능을 사용할 수 없습니다.</p>'
        if method == 'GET' and route == 'assignments':
            return self._assignment_list(course, form, session)
        if method == 'POST' and route == 'assignments/bulk/preview':
            return self._assignment_bulk_preview(course, form, session)
        if method == 'POST' and route == 'assignments/bulk/apply':
            return self._assignment_bulk_apply(course, form, session)
        document_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]+)/document', route)
        if document_match:
            assignment_id = document_match[1]
            document = self.assignments.get_assignment_document(key, assignment_id)
            if method == 'POST':
                if document is None:
                    raise ValueError('현재는 웹에서 등록한 과제의 설명만 수정할 수 있습니다. 기존 배포 자료는 유지됩니다.')
                if course['status'] == 'archived':
                    raise PlatformConflict('보관된 수업에서는 설명을 변경할 수 없습니다.')
                if _value(form, 'confirm') != 'yes':
                    raise ValueError('채점 기준을 변경하지 않는 설명 보완이며 학생 공개 자료임을 확인해 주세요.')
                revision = int(_value(form, 'revision'))
                content = _value(form, 'content')
                change_note = _value(form, 'change_note').strip()
                if revision < 0:
                    raise ValueError('설명 버전을 확인하고 최신 화면을 다시 여세요.')
                if not content.strip() or len(content) > 20000:
                    raise ValueError('문제 설명은 비어 있지 않은 20,000자 이하의 내용이어야 합니다.')
                if not change_note or len(change_note) > 500:
                    raise ValueError('변경 사유는 비어 있지 않은 500자 이하의 내용이어야 합니다.')
                updated = self.assignments.update_assignment_document(key, assignment_id, revision, content, change_note)
                return self._assignment_document_page(course, assignment_id, session, updated, previous=document,
                                                      context=assignment_catalog_context(form))
            return self._assignment_document_page(course, assignment_id, session, document,
                                                  context=assignment_catalog_context(form))
        release_detail = re.fullmatch(r'assignments/([a-zA-Z0-9_-]+)', route)
        if method == 'GET' and release_detail and release_detail[1] != 'new':
            return self._release_detail(course, release_detail[1], session, context=assignment_catalog_context(form))
        if method == 'GET' and route == 'assignments/new':
            if course['status'] == 'archived':
                return '새 과제 준비', f'<div class="notice warning">보관된 수업에는 새 과제를 등록할 수 없습니다.</div><p><a href="{base}/assignments">과제 목록으로</a></p>'
            templates = '<section><h3>과제 기본 템플릿</h3><p>먼저 구조를 확인하거나 직접 수정하려면 학생용 starter ZIP을 내려받으세요. 정답과 비공개 채점 자료는 포함하지 않습니다.</p><div class="actions">' + ''.join(
                f'<a class="button secondary" href="{base}/assignment-templates/{language}/{platform}.zip">{label}</a>'
                for language, platform, label in (('c', 'linux', 'C · Linux/macOS/WSL2'), ('cpp', 'linux', 'C++ · Linux/macOS/WSL2'),
                                                  ('c', 'windows', 'C · Visual Studio'), ('cpp', 'windows', 'C++ · Visual Studio'))) + '</div><p class="hint">초안을 만든 뒤 문제 설명을 반영한 템플릿을 다시 다운로드하거나 서버에 바로 저장할 수 있습니다.</p></section>'
            grading = '<section><h3>채점 기본 템플릿</h3><p>정답·오답 코드와 tests.json을 함께 작성할 교수자 전용 ZIP입니다. 학생에게 배포하지 마세요.</p><div class="actions">' + ''.join(
                f'<a class="button secondary" href="{base}/grading-templates/{language}/{platform}.zip">{label}</a>'
                for language, platform, label in (('c', 'linux', 'C 채점 · Linux'), ('cpp', 'linux', 'C++ 채점 · Linux'),
                                                  ('c', 'windows', 'C 채점 · Windows'), ('cpp', 'windows', 'C++ 채점 · Windows'))) + '</div></section>'
            return '새 과제 준비', templates + grading + '<section><p>기본 정보를 저장하면 과제와 채점 자료를 한 화면에서 계속 작성합니다.</p>' + self._form(base + '/drafts', session,
                f'<input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">' + _assignment_context_fields(form) +
                _select('mode', '만드는 방법', [('template', 'Hello World 예제에서 만들기'), ('direct', '직접 만들기')], 'template') +
                self._basic_draft_fields({}) + _button('통합 과제·채점 작성 시작')) + '</section>'
        template_match = re.fullmatch(r'assignment-templates/(c|cpp)/(linux|windows)\.zip', route)
        if method == 'GET' and template_match:
            language, platform = template_match.groups()
            return self._template_download(self.assignments.default_starter_template(language, platform),
                                           f'autograde-starter-{language}-{platform}.zip')
        grading_template_match = re.fullmatch(r'grading-templates/(c|cpp)/(linux|windows)\.zip', route)
        if method == 'GET' and grading_template_match:
            language, platform = grading_template_match.groups()
            return self._template_download(self.assignments.default_grading_template(language, platform),
                                           f'autograde-grading-{language}-{platform}.zip')
        if method == 'POST' and route == 'drafts':
            draft = self.assignments.create_draft(key, creation_key=_value(form, 'creation_key') or None, **self._draft_fields(form))
            return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
        status_match = re.fullmatch(r'checks/([a-zA-Z0-9_-]+)/status', route)
        if method == 'GET' and status_match:
            job = self.assignments.get_check(key, status_match[1])
            draft = self.assignments.get_draft(key, job['draft_id'])
            # Read-only, scoped, and deliberately excludes private grading material.
            data = {field: job.get(field) for field in ('job_id', 'status', 'revision')}
            data['draft_revision'] = draft['revision']
            return PlatformResponse(200, data)
        check_match = re.fullmatch(r'checks/([a-zA-Z0-9_-]+)', route)
        if method == 'GET' and check_match:
            job = self.assignments.get_check(key, check_match[1])
            draft = self.assignments.get_draft(key, job['draft_id'])
            return self._draft_page(course, draft, session, job=job, context=assignment_catalog_context(form))
        release_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]+)/(copy|hide|extend|archive|delete|restore)', route)
        if method == 'POST' and release_match:
            assignment_id, action = release_match.groups()
            if _value(form, 'confirm') != 'yes':
                raise ValueError('공개 과제 변경 내용을 확인해 주세요.')
            if action == 'copy':
                draft = self.assignments.copy_release(key, assignment_id)
                return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
            if action == 'hide':
                self.assignments.hide_release(key, assignment_id)
            elif action == 'archive':
                self.assignments.archive_release(key, assignment_id)
                return self._redirect(assignment_context_url(base + '/assignments/' + assignment_id, form))
            elif action == 'delete':
                self.assignments.delete_release(key, assignment_id)
                return self._redirect(assignment_catalog_url(base, form))
            elif action == 'restore':
                self.assignments.restore_release(key, assignment_id)
                return self._redirect(assignment_context_url(base + '/assignments/' + assignment_id, form))
            else:
                self.assignments.extend_deadline(key, assignment_id, _utc(_value(form, 'due_at')), _value(form, 'reason'))
            return self._redirect(assignment_catalog_url(base, form))
        draft_match = re.fullmatch(r'drafts/([a-zA-Z0-9_-]+)(?:/(uploads/(?:starter|solution|negative)|starter-template(?:\.zip)?|grading-template(?:\.zip)?|save-state|checks|publish|delete))?', route)
        if not draft_match:
            raise PlatformNotFound()
        draft_id, action = draft_match.groups()
        draft = self.assignments.get_draft(key, draft_id)
        if method == 'GET' and action == 'save-state':
            previous = int(_value(form, 'revision'))
            request_key = _value(form, 'save_request')
            kind = _value(form, 'save_kind')
            recovered = self.assignments.recover_save(key, draft_id, previous, request_key, kind)
            current = recovered['draft']
            receipt_form = {'inline_save': 'yes', **({'tests_present': 'yes'} if kind == 'tests' else {})}
            receipt_action = None if kind in {'problem', 'tests'} else kind
            receipt = self._draft_save_response(base, current, current['revision'] - 1, receipt_form, receipt_action).body
            return PlatformResponse(200, {'ok': True, 'path': base + '/drafts/' + draft_id,
                'save_request': request_key, 'previous_revision': previous, 'save_kind': kind,
                'status': recovered['status'], 'request_saved': recovered['request_saved'], 'receipt': receipt})
        if method == 'GET' and action == 'starter-template.zip':
            filename = f'autograde-{draft["language"]}-{draft["platform"]}-starter.zip'
            return self._template_download(self.assignments.draft_starter_template(key, draft_id), filename)
        if method == 'GET' and action == 'grading-template.zip':
            filename = f'autograde-{draft["language"]}-{draft["platform"]}-grading.zip'
            return self._template_download(self.assignments.draft_grading_template(key, draft_id), filename)
        if method == 'GET' and action is None:
            return self._draft_page(course, draft, session, context=assignment_catalog_context(form))
        if method != 'POST':
            raise PlatformNotFound()
        revision = int(_value(form, 'delete_revision' if action == 'delete' else 'revision'))
        save_request = _value(form, 'save_request') if self._inline_draft_save(path=base + '/drafts/' + draft_id, form=form) and 'save_request' in form else None
        if action == 'delete':
            if _value(form, 'confirm') != 'yes':
                raise ValueError('삭제할 미공개 초안을 확인해 주세요.')
            self.assignments.delete_draft(key, draft_id, revision)
            return self._redirect(assignment_catalog_url(base, form))
        if action == 'starter-template':
            if _value(form, 'template_confirm') != 'yes':
                raise ValueError('기존 학생용 파일을 기본 템플릿으로 교체하는 데 동의해 주세요.')
            saved = self.assignments.save_starter_template(key, draft_id, revision, save_request=save_request)
            return self._draft_save_response(base, saved, revision, form, action)
        if action == 'grading-template':
            content = form.get('file')
            if not isinstance(content, bytes):
                raise ValueError('채점 템플릿 ZIP 파일을 선택해 주세요.')
            if _value(form, 'grading_confirm') != 'yes':
                raise ValueError('채점 템플릿의 정답·오답·테스트 내용을 검토했는지 확인해 주세요.')
            saved = self.assignments.import_grading_template(key, draft_id, revision, content, save_request=save_request)
            return self._draft_save_response(base, saved, revision, form, action)
        if action and action.startswith('uploads/'):
            content = form.get('file')
            if not isinstance(content, bytes):
                raise ValueError('ZIP 파일을 선택해 주세요.')
            role = action.split('/')[1]
            if role == 'starter' and _value(form, 'starter_confirm') != 'yes':
                raise ValueError('학생용 자료에 정답과 비공개 입력이 없는지 확인해 주세요.')
            saved = self.assignments.upload_zip(key, draft_id, revision, role, content, save_request=save_request)
            return self._draft_save_response(base, saved, revision, form, action)
        if action == 'checks':
            if _value(form, 'trusted_code') != 'yes':
                raise ValueError('서버에서 실행할 정답·오답 코드를 검토했는지 확인해 주세요.')
            job = self.assignments.queue_check(key, draft_id, revision, trusted_code_confirmed=True)
            return self._redirect(assignment_context_url(base + '/drafts/' + draft_id, form))
        if action == 'publish':
            if _value(form, 'confirm') != 'yes':
                raise ValueError('현재 검증된 과제의 학생 공개를 승인해 주세요.')
            self.assignments.publish(key, draft_id, revision)
            return self._redirect(assignment_context_url(base + '/drafts/' + draft_id, form))
        if action is None:
            fields = self._draft_fields(form)
            saved = self.assignments.update_draft(key, draft_id, revision, save_request=save_request, **fields)
            return self._draft_save_response(base, saved, revision, form, action)
        raise PlatformNotFound()

    def _draft_save_response(self, base, draft, previous_revision, form, action):
        path = base + '/drafts/' + draft['draft_id']
        if not self._inline_draft_save(path, form):
            return self._redirect(assignment_context_url(path, form))
        # Service reads follow the write transaction. Never advance the browser
        # past another writer that committed between this save and that read.
        if draft['revision'] != previous_revision + 1:
            raise PlatformConflict('저장 직후 다른 창에서 변경되었습니다. 입력은 유지됩니다. 최신 초안을 새 탭에서 확인하세요.')
        uploads = {item['role']: item for item in draft.get('uploads', [])}
        missing = self.assignments.missing_materials(draft, uploads)
        template = draft['mode'] == 'template'
        material = lambda roles: ('예제 템플릿 준비됨' if template else '서버 등록 완료' if all(role in uploads for role in roles)
            else '미등록: ' + ', '.join({'starter': '학생 코드', 'solution': '정답', 'negative': '오답'}[role] for role in roles if role not in uploads))
        values = {}
        if action is None and 'tests_present' not in form:
            values = {name: draft.get(name, '') for name in ('title', 'description', 'language', 'platform', 'result_policy')}
            values.update({name: _timestamp(draft.get(name)) for name in ('opens_at', 'due_at')})
            values['no_deadline'] = not bool(draft.get('due_at'))
        if action == 'grading-template' or (action is None and 'tests_present' in form):
            values['negative_score'] = draft.get('negative_score', 0)
            for index in range(50):
                test = draft['tests'][index] if index < len(draft['tests']) else {}
                for name in ('title', 'input', 'output', 'weight', 'evaluation', 'hint', 'public'):
                    values[f'test_{index}_{name}'] = test.get(name, False if name == 'public' else '')
        return PlatformResponse(200, {'ok': True, 'path': path, 'previous_revision': previous_revision,
            'revision': draft['revision'], 'title': draft['title'], 'language': draft['language'], 'updated_at': _timestamp(draft.get('updated_at')),
            'values': values, 'tests_replaced': action == 'grading-template', 'can_check': not missing,
            'summary': [(_timestamp(draft.get('due_at')).replace('T', ' ') + ' KST') if draft.get('due_at') else '마감 없음',
                material(('starter',)), material(('solution', 'negative')) + f' · {draft.get("max_score", 0):g}점 만점',
                '예제 테스트 준비됨' if template else f'{len(draft.get("tests") or [])}개 서버 등록됨', '자료 변경 · 재검증 필요'],
            'uploads': {role: {'files': item.get('files', []), 'size_bytes': item.get('size_bytes', 0)} for role, item in uploads.items()},
            'grading_status': ('정답 코드 등록됨 · 오답 코드 등록됨 · 테스트 ' + str(len(draft.get('tests') or [])) +
                f'개 · {draft.get("max_score", 0):g}점 만점 · 자료 저장 확인이며 검증 통과나 학생 공개를 뜻하지 않습니다.')
                if not missing else '검증 전에 등록할 자료: ' + ', '.join(missing)})

    @staticmethod
    def _template_download(template, filename):
        return PlatformFileResponse(200, template['path'], 'application/zip', {
            'Content-Disposition': f'attachment; filename="{filename}"',
            'ETag': f'"{template["sha256"]}"',
            'X-Autograde-SHA256': template['sha256'],
        })

    def _assignment_bulk_preview(self, course, form, session):
        """Review exact server-validated targets without changing their state."""
        context = assignment_catalog_context(form)
        ids = []
        for name in form:
            if name in {'csrf', 'action', 'q', 'visibility', 'page'}:
                continue
            if (not isinstance(name, str) or not name.startswith('selected_') or
                    _value(form, name) != 'yes'):
                raise ValueError('과제 목록에서 대상을 다시 선택해 주세요.')
            ids.append(name[len('selected_'):])
        preview = self.assignments.preview_release_batch(course['course_key'], _value(form, 'action'), ids)
        action = preview['action']
        label = '보관' if action == 'archive' else '삭제'
        ticket = sign_browser_value(self.secret, 'instructor-assignment-bulk', {
            'course': course['course_key'], 'action': action,
            'assignment_ids': preview['assignment_ids'], 'fingerprint': preview['fingerprint'],
            'sid': session['sid'],
        }, lifetime_seconds=600)
        base = self._base(course)
        body = f'<div class="notice warning"><strong>아직 변경하지 않았습니다.</strong> 선택한 {preview["count"]}개 과제의 일괄 {label} 내용을 확인하세요.</div>'
        if action == 'archive':
            body += '<p>학생의 새 수령·다운로드·제출을 중단합니다. 이미 보관된 과제는 그대로 유지합니다.</p>'
        else:
            body += '<p>보관된 과제를 일반 관리 목록에서 제외하고 휴지통으로 옮깁니다. 완료 후에는 삭제한 과제가 빠진 관리 목록으로 돌아갑니다. 휴지통에서 보관 상태로 복원할 수 있습니다.</p>'
        body += '<p>기존 제출 코드·점수·이력과 이미 접수된 채점 작업은 유지합니다. 파일을 영구 삭제하거나 압축하지 않습니다.</p>'
        rows = []
        for item in preview['items']:
            archived = not item['active'] and not item['ready']
            rows.append((f'{_e(item["title"])}<div class="meta">{_e(due_label(item["due_at"]))} · 과제 구분 {_e(item["assignment_id"])}</div>',
                         '보관됨' if archived else '보관 전',
                         f'수락 {item["accepted_students"]}명 · 제출 {item["submitted_students"]}명 · 접수 {item["submission_count"]}건'))
        body += result_table(('선택한 과제', '현재 상태', '학생 현황'), rows, f'일괄 {label} 대상 {preview["count"]}건')
        body += '<p class="hint">확인은 10분 동안 유효합니다. 과제 상태나 수락·제출 현황이 바뀌면 전체 처리를 중단하므로 목록에서 다시 확인하세요. 표시된 현황은 확인 시점 기준입니다.</p>'
        fields = f'<input type="hidden" name="ticket" value="{_e(ticket)}">'
        fields += _assignment_context_fields(context)
        fields += _checkbox('confirm', f'위 {preview["count"]}개 과제를 일괄 {label}하며 기존 제출 이력을 보존함을 확인했습니다.')
        fields += '<div class="actions">' + _button(f'일괄 {label} 실행', danger=True)
        fields += f'<a class="button secondary" href="{_e(assignment_catalog_url(base, context))}">취소 · 과제 목록으로</a></div>'
        return f'일괄 {label} 확인', body + self._form(base + '/assignments/bulk/apply', session, fields)

    def _assignment_bulk_apply(self, course, form, session):
        """Only the reviewed, signed selection may enter the atomic operation."""
        if set(form) - {'csrf', 'ticket', 'confirm', 'q', 'visibility', 'page'} or _value(form, 'confirm') != 'yes':
            raise ValueError('선택한 과제와 변경 내용을 확인한 뒤 실행해 주세요.')
        ticket = _value(form, 'ticket')
        if not ticket or len(ticket) > 16384 or not ticket.isascii():
            raise ValueError('과제 목록에서 대상을 다시 선택하고 확인해 주세요.')
        try:
            reviewed = verify_browser_value(self.secret, 'instructor-assignment-bulk', ticket)
        except InvalidSignedValue as exc:
            raise ValueError('확인 정보가 만료되었거나 올바르지 않습니다. 과제 목록에서 다시 선택해 주세요.') from exc
        if reviewed.get('course') != course['course_key'] or reviewed.get('sid') != session['sid']:
            raise ValueError('다른 수업 또는 로그인에서 만든 확인 정보입니다. 현재 목록에서 다시 선택해 주세요.')
        result = self.assignments.apply_release_batch(course['course_key'], reviewed.get('action'),
            reviewed.get('assignment_ids'), reviewed.get('fingerprint'))
        base = self._base(course)
        context = assignment_catalog_context(form)
        list_url = assignment_catalog_url(base, context)
        if result['action'] == 'delete':
            # Refresh the ordinary catalog with a GET, never reopen deleted
            # rows or leave a destructive POST to be replayed on refresh.
            return self._redirect(list_url if context.get('visibility') != 'deleted' else base + '/assignments')
        body = (f'<div class="notice" role="status"><strong>일괄 보관 완료</strong> · 선택 {result["count"]}개 중 '
                f'{result["changed_count"]}개 변경, {result["unchanged_count"]}개는 기존 상태 유지.</div>'
                '<p>제출 코드·점수·이력은 보존했습니다. 이미 접수된 채점 작업은 계속됩니다.</p>'
                f'<div class="actions"><a class="button" href="{base}/assignments?visibility=inactive">보관 목록 확인</a>'
                f'<a class="button secondary" href="{_e(list_url)}">과제 관리로</a></div>')
        return '일괄 보관 완료', body

    def _assignment_list(self, course, form, session):
        base = self._base(course)
        read_only = bool(self.principal and self.principal.read_only)
        search, visibility = _value(form, 'q'), _value(form, 'visibility', 'all')
        trash = visibility == 'deleted'
        catalog = self.catalog.list(course['course_key'], search=search, visibility=visibility,
                                    page=int(_value(form, 'page', '1')))
        context = dict(q=search, visibility=visibility, page=str(catalog['page']))
        filtered = bool(search or visibility not in {'all', 'deleted'})
        reset_url = assignment_catalog_url(base, {'visibility': 'deleted'} if trash else {})
        body = '<div class="catalog-heading"><nav class="ui-tabs" aria-label="과제 목록 구분">'
        for state, label, current in (
                ('all', '관리 목록', visibility not in {'inactive', 'deleted'}),
                ('inactive', '보관 과제', visibility == 'inactive'),
                ('deleted', '휴지통', trash)):
            selected = ' aria-current="page"' if current else ''
            tab_context = ({'q': search} if search else {}) | ({'visibility': state} if state != 'all' else {})
            body += f'<a href="{_e(assignment_catalog_url(base, tab_context))}"{selected}>{label}</a>'
        body += '</nav>'
        if course['status'] != 'archived' and not trash and not read_only:
            body += f'<a class="ui-action primary" href="{_e(assignment_context_url(base + "/assignments/new", context))}">새 과제 등록</a>'
        body += '</div>'
        if course['status'] != 'active':
            body += '<div class="notice warning">수업이 운영 상태가 아니므로 학생 접근은 차단됩니다. 아래 공개 상태는 과제 자체의 일정·상태입니다.</div>'
        body += f'<form method="get" action="{base}/assignments" class="catalog-tools{" catalog-trash-tools" if trash else ""}" role="search" aria-label="과제 검색"><div class="catalog-search-field">'
        body += _field('q', '휴지통에서 검색' if trash else '과제 검색', search, kind='search',
                       extra='maxlength="200" placeholder="과제 제목으로 검색"') + '</div>'
        if trash:
            body += '<input type="hidden" name="visibility" value="deleted">'
        else:
            states = [('all', '전체 (삭제 제외)'), *((key, text) for key, text in _VISIBILITY.items() if key != 'deleted')]
            body += '<div class="catalog-state-field">' + _select('visibility', '공개 상태', states, visibility) + '</div>'
        body += '<div class="catalog-search-actions"><button class="secondary" type="submit">검색</button>'
        if filtered:
            body += f'<a class="ui-action quiet" href="{_e(reset_url)}">초기화</a>'
        body += '</div></form>'
        filter_chips = []
        if search:
            without_search = {'visibility': visibility} if visibility != 'all' else {}
            filter_chips.append(f'<a class="catalog-filter-chip" href="{_e(assignment_catalog_url(base, without_search))}" '
                f'aria-label="검색어 {_e(search)} 해제">검색: {_e(search)} <span aria-hidden="true">×</span></a>')
        if visibility not in {'all', 'deleted'}:
            without_state = {'q': search} if search else {}
            filter_chips.append(f'<a class="catalog-filter-chip" href="{_e(assignment_catalog_url(base, without_state))}" '
                f'aria-label="{_e(_VISIBILITY[visibility])} 상태 필터 해제">{_e(_VISIBILITY[visibility])} <span aria-hidden="true">×</span></a>')
        if filter_chips:
            body += '<div class="catalog-active-filters" aria-label="현재 검색 조건">' + ''.join(filter_chips) + '</div>'
        rows = []
        selectable = 0
        for item in catalog['items']:
            title_context = item['title_context']
            display_name = item['title'] + (' · ' + title_context if title_context else '')
            detail_name = f' aria-label="{_e(display_name)}"' if title_context else ''
            target = base + ('/assignments/' + item['assignment_id'] if item['assignment_id'] else '/drafts/' + item['draft_id'])
            detail_target = assignment_context_url(target, context)
            download_target = assignment_context_url(target + '/downloads', context)
            check = _STATUS.get(item['check_status'], '검증 통과' if item['check_status'] == 'passed' else '검증 기록 없음')
            if item['origin'] == 'web' and item['checked_revision'] != item['revision']:
                check = '현재 버전 재검증 필요' if item['checked_revision'] is not None else '미검증'
            origin = '웹 등록 · ' + {'c': 'C17', 'cpp': 'C++17'}.get(item['language'], '언어 확인 필요') if item['origin'] == 'web' else 'CLI 등록'
            counts = (f'수락 {item["accepted_students"]}명 · 제출 {item["submitted_students"]}명<br><span class="meta">접수 {item["submission_count"]}건 (재제출 포함)</span>'
                      if item['assignment_id'] else '아직 비공개')
            if item['assignment_id'] and item['active'] and (item['ready'] or item['submission_count']):
                query = urlencode({'assignment_id': item['assignment_id']})
                counts += f'<br><a class="ui-action quiet" href="{base}/submissions?{_e(query)}" aria-label="{_e(display_name)} · 제출·미제출 명단">제출 현황 보기</a>'
            selection = ''
            if not read_only and course['status'] != 'archived' and item['assignment_id'] and item['visibility'] != 'deleted':
                selectable += 1
                archived = 'true' if not item['active'] and not item['ready'] else 'false'
                selection = (f'<label class="assignment-selection"><input type="checkbox" name="selected_{_e(item["assignment_id"])}" '
                             f'value="yes" data-assignment-select data-archived="{archived}" '
                             f'aria-label="{_e(display_name)} 선택"> 선택</label>')
            tone = {'open': 'success', 'scheduled': 'info', 'closed': 'neutral', 'draft': 'neutral',
                    'inactive': 'neutral', 'deleted': 'neutral', 'hidden': 'warning'}[item['visibility']]
            rows.append((selection + f'<a class="catalog-title" href="{_e(detail_target)}"{detail_name}>{_e(item["title"])}</a><div class="meta">{_e(title_context + " · " if title_context else "")}{_e(origin)}</div>'
                         + f'<a class="ui-action quiet" href="{_e(download_target)}" aria-label="{_e(display_name)} · 등록 파일·제출물 다운로드">자료 다운로드</a>',
                         f'<span class="ui-badge" data-tone="{tone}">{_e(_VISIBILITY[item["visibility"]])}</span><div class="meta">{_e(check)}</div>',
                         _e(_timestamp(item['deleted_at']) if trash else _timestamp(item['due_at']) or '마감 없음'), counts))
        headers = ('삭제된 과제', '상태', '삭제 시각 (KST)', '보존된 학생 이력') if trash else ('과제', '공개·검증', '마감 (KST)', '학생 현황')
        caption = f'삭제된 과제 {catalog["count"]}건' if trash else f'과제·초안 {catalog["count"]}건'
        table = result_table(headers, rows, caption) if rows else ''
        summary = f'<p class="catalog-result-count">검색 결과 <strong>{catalog["count"]}개</strong></p>'
        if selectable:
            body += f'<form method="post" action="{base}/assignments/bulk/preview" data-assignment-bulk>'
            body += f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
            body += _assignment_context_fields(context if filtered or catalog['page'] > 1 else {})
            body += '<div class="catalog-result-summary">' + summary
            body += ('<div class="assignment-selection-tools">'
                     '<label data-assignment-selection-control hidden><input type="checkbox" data-assignment-select-all> 현재 페이지 전체 선택</label>'
                     '<span data-assignment-selection-status role="status" aria-live="polite" hidden>0개 선택됨</span></div></div>')
            body += ('<details class="assignment-bulk-panel" data-assignment-bulk-controls><summary>선택 과제 관리</summary>'
                     '<div class="assignment-bulk-toolbar" role="group" aria-label="선택 과제 작업">'
                     '<button type="submit" class="secondary" name="action" value="archive" data-assignment-bulk-action>보관 검토</button>'
                     '<button type="submit" class="assignment-delete-action" name="action" value="delete" data-assignment-bulk-action aria-describedby="assignment-selection-hint">삭제 검토</button>'
                     '<button type="button" class="secondary" data-assignment-clear hidden>선택 해제</button></div>'
                     '<p class="meta" id="assignment-selection-hint" data-assignment-selection-hint>삭제 전에는 보관이 필요합니다.</p>'
                     '<p class="meta">다음 확인 화면에서 대상을 검토한 뒤 최종 실행합니다.</p></details>')
            body += table + ('<details class="assignment-bulk-help"><summary>일괄 보관·삭제 안내</summary>'
                            '<p>현재 페이지에서 최대 20개를 선택할 수 있습니다. 검색·페이지 이동 시 선택은 초기화됩니다. 초안은 개별 관리하며, 삭제 전에는 보관이 필요합니다.</p></details></form>')
        else:
            body += '<div class="catalog-result-summary">' + summary + '</div>' + table
        if not rows:
            empty = ('검색 조건에 맞는 삭제된 과제가 없습니다.' if search else '휴지통이 비어 있습니다.') if trash else (
                '검색 조건에 맞는 과제가 없습니다.' if filtered else '아직 등록된 과제가 없습니다.')
            body += f'<div class="ui-empty" role="status"><strong>{empty}</strong>'
            if filtered:
                body += '<p>검색어나 공개 상태를 변경해 다시 확인하세요.</p>'
                body += f'<a class="ui-action secondary" href="{_e(reset_url)}">필터 초기화</a>'
            elif not trash and not read_only and course['status'] != 'archived':
                body += '<p>새 과제를 등록하면 이곳에서 준비와 공개 상태를 확인할 수 있습니다.</p>'
            body += '</div>'
        body += f'<nav class="catalog-actions ui-toolbar" aria-label="과제 목록 페이지"><span>{catalog["page"]} / {catalog["pages"]} 페이지</span>'
        for number, label in ((catalog['page'] - 1, '이전'), (catalog['page'] + 1, '다음')):
            if 1 <= number <= catalog['pages']:
                query = urlencode(dict(q=search, visibility=visibility, page=number))
                body += f' <a class="ui-action secondary" href="{base}/assignments?{_e(query)}" aria-label="과제 목록 {label} 페이지">{label}</a>'
        body += f'</nav><p class="meta">{_e(_timestamp(catalog["generated_at"]))} KST 기준. 학생 수는 해당 공개본 전체 이력 기준이며 현재 수강 중인 인원과 다를 수 있습니다. 초안·공개본 버전을 최종 성적 의무 과제 수로 해석하지 마세요.</p>'
        if trash:
            body += '<details class="assignment-bulk-help"><summary>휴지통 이용 안내</summary><p>휴지통 · 삭제된 과제만 표시합니다. 이 과제들은 기본 관리 목록에서 이미 제외되었고 학생 접근은 중단되어 있습니다.</p>'
            body += '<p>과제를 열면 보존된 자료를 조회하거나 보관 상태로 복원할 수 있습니다. 복원해도 학생에게 자동 공개되지 않습니다.</p>'
            body += '<p>제출 코드·점수·이력은 보존하며 파일을 영구 삭제하거나 압축한 상태는 아닙니다.</p></details>'
        else:
            body += '<details class="ui-panel"><summary>보관·삭제와 검증 상태 안내</summary><p>검증 통과와 학생 공개는 별개입니다. 삭제한 과제는 기본 관리 목록에서 제외되며 제출·점수·코드 이력은 보존합니다. 휴지통에서 조회하거나 보관 상태로 복원할 수 있습니다.</p></details>'
        return '과제 휴지통' if trash else '과제 관리', '<div class="assignment-catalog">' + body + '</div>'

    def _release_lifecycle(self, course, assignment_id, visibility, session, deleted_at=None, *, needs_archive=False, context=None):
        """Only reversible lifecycle operations; never expose a physical purge."""
        path = self._base(course) + '/assignments/' + quote(assignment_id, safe='')
        context_fields = _assignment_context_fields(context)
        if visibility == 'deleted':
            body = '<section><h3>삭제된 과제</h3><p>일반 관리 목록에서 제외했습니다. 제출·점수·코드·감사 기록은 보존됩니다.</p>'
            if deleted_at:
                body += f'<p>삭제 시각: {_e(_timestamp(deleted_at))} KST</p>'
            if course['status'] == 'archived':
                return body + '<p>보관된 수업에서는 조회만 가능합니다.</p></section>'
            body += '<p>복원하면 보관 목록으로 돌아갑니다. 학생 수령·다운로드·신규 제출은 계속 중단되며 자동으로 다시 공개하지 않습니다.</p>'
            return body + self._form(path + '/restore', session,
                context_fields + _checkbox('confirm', '학생에게 공개하지 않고 보관 상태로 복원합니다.') + _button('보관 상태로 복원')) + '</section>'
        if course['status'] == 'archived':
            return ''
        if visibility == 'inactive' and not needs_archive:
            return ('<section><h3>보관된 과제 삭제</h3><p>이 과제는 보관되어 학생 접근이 중단된 상태입니다. 삭제하면 휴지통으로 옮기고, 이 과제가 빠진 기본 관리 목록으로 돌아갑니다.</p>'
                '<p>제출·점수·코드·감사 기록과 이미 접수된 채점 작업은 유지합니다. 파일 영구 삭제나 저장 공간 정리는 수행하지 않습니다.</p>' +
                self._form(path + '/delete', session,
                    context_fields + _checkbox('confirm', '제출 이력은 보존하고 이 과제를 휴지통으로 옮깁니다. 복원할 수 있음을 확인했습니다.') + _button('과제 삭제', danger=True)) + '</section>')
        return ('<details><summary>과제 보관</summary><p>학생 수령·다운로드·신규 제출을 중단합니다. 기존 접수의 채점은 계속되며 제출·점수·코드·감사 기록은 삭제하지 않습니다.</p>'
            '<p>보관 완료 후 이 화면에서 과제를 휴지통으로 옮길 수 있습니다.</p>' +
            self._form(path + '/archive', session,
                context_fields + _checkbox('confirm', '이 과제를 보관하고 학생의 새 접근을 중단합니다.') + _button('과제 보관', danger=True)) + '</details>')

    def _release_detail(self, course, assignment_id, session, *, context=None):
        item = self.catalog.get_release(course['course_key'], assignment_id)
        base = self._base(course)
        list_url = assignment_catalog_url(base, context)
        release_path = base + '/assignments/' + quote(assignment_id, safe='')
        download_url = assignment_context_url(release_path + '/downloads', context)
        document_url = assignment_context_url(release_path + '/document', context)
        body = f'<p><span class="status-badge">{_e(_VISIBILITY[item["visibility"]])}</span> · {"웹 등록" if item["origin"] == "web" else "CLI 등록"}</p>'
        deadline = _timestamp(item['due_at']) + ' KST (UTC+09:00)' if item['due_at'] else '마감 없음'
        body += f'<p>마감: <strong>{_e(deadline)}</strong></p>'
        body += f'<p>수락 {item["accepted_students"]}명 · 제출 {item["submitted_students"]}명 · 접수 {item["submission_count"]}건 (재제출 포함)</p>'
        body += f'<p><a class="button" href="{_e(download_url)}">등록 파일·제출물 다운로드</a></p>'
        body += '<p class="hint">마감은 서버 접수 시각 기준입니다. 업로드 중 마감을 넘으면 새 제출은 거절될 수 있습니다.</p>'
        body += f'<a class="button" href="{base}/submissions">수업의 학생 제출·결과 확인</a>'
        if item['active'] and (item['ready'] or item['submission_count']):
            query = urlencode({'assignment_id': assignment_id})
            body += f'<p><a class="button" href="{base}/submissions?{_e(query)}">이 과제의 제출·미제출 명단</a></p>'
        document_label = '설명·이력 조회' if item['visibility'] == 'deleted' else '설명 수정·이력'
        document_hint = '보존된 안내문을 조회합니다. 수정은 복원 후 가능합니다.' if item['visibility'] == 'deleted' else '기존 수락·제출·점수를 유지한 안내문 보완'
        body += f'<p><a href="{_e(document_url)}">{document_label}</a> · {document_hint}</p>'
        if item['visibility'] == 'deleted':
            body += self._release_lifecycle(course, assignment_id, 'deleted', session, item.get('deleted_at'), context=context)
            if item['draft_id']:
                draft_url = assignment_context_url(base + '/drafts/' + item['draft_id'], context)
                body += f'<p><a href="{_e(draft_url)}">보존된 과제·채점 자료 조회</a></p>'
            if not context:
                list_url = base + '/assignments?visibility=deleted'
            return item['title'], body + f'<p><a href="{_e(list_url)}">휴지통으로</a> · <a href="{base}/assignments">관리 목록으로</a></p>'
        if self.rubrics and course['status'] != 'archived':
            body += f'<p><a href="{base}/rubrics/new/{_e(item["assignment_id"])}">루브릭 작성 (학생 점수 미연결)</a></p>'
        if item['draft_id']:
            draft = self.assignments.get_draft(course['course_key'], item['draft_id'])
            path = base + '/drafts/' + draft['draft_id']
            body += f'<p><a href="{_e(assignment_context_url(path, context))}">과제·채점 자료와 검증 결과 확인</a></p>'
            if course['status'] != 'archived':
                body += self._publish_section(course, draft, draft.get('latest_check') or {}, session, '', path, False, context=context)
        else:
            body += '<div class="notice">CLI 등록 공개본입니다. 현재 웹 과제 편집·복제·별도 설명 수정은 지원하지 않습니다. 기존 배포 자료는 유지됩니다. 등록 자료와 운영 변경은 기존 CLI 절차를 사용하세요.</div>'
            body += self._release_lifecycle(course, assignment_id, item['visibility'], session, needs_archive=bool(item['ready']), context=context)
        if course['status'] == 'archived':
            body += '<p>보관된 수업이므로 과제 변경은 차단됩니다.</p>'
        body += f'<p><a href="{_e(list_url)}">과제 목록으로</a></p>'
        return item['title'], body

    def _assignment_document_page(self, course, assignment_id, session, document, *, previous=None, context=None):
        """Public guidance is editable without replacing immutable grading evidence."""
        item = self.catalog.get_release(course['course_key'], assignment_id)
        release_path = self._base(course) + '/assignments/' + quote(assignment_id, safe='')
        path = release_path + '/document'
        body = f'<p><a href="{_e(assignment_context_url(release_path, context))}">과제 운영 화면으로</a> · {_e(item["title"])}</p>'
        if item['visibility'] == 'deleted':
            body += '<div class="notice warning"><strong>삭제된 과제의 설명·이력 조회</strong> · 보존된 안내문을 확인하는 화면입니다. 수정하려면 과제를 보관 상태로 복원하세요.</div>'
        else:
            body += '<div class="notice"><strong>설명만 수정합니다.</strong> 같은 과제의 수락·제출·점수·채점 기준은 유지됩니다. 기존 제출을 다시 채점하거나 별도 과제를 만들지 않습니다.</div>'
        body += '<p>오탈자, 풀이 안내, 기존 계약을 설명하는 예제를 보완하세요. 입출력 계약·배점·정답·테스트·마감은 이 화면에서 바뀌지 않습니다. 채점 기준을 바꿔야 한다면 별도 검증·재채점 정책을 먼저 결정하세요.</p>'
        body += '<div class="notice warning">학생에게 공개되는 안내문입니다. 정답 코드·비공개 테스트·개인정보·비밀번호를 넣지 마세요. 학생의 로컬 코드나 이미 내려받은 README를 자동으로 덮어쓰지 않습니다.</div>'
        if document is None:
            return '설명 수정·이력', body + '<section><h3>별도 설명 편집 미지원</h3><p>현재는 웹에서 등록한 과제만 지원합니다. 이 과제의 기존 배포 자료는 변경하지 않습니다. 빈 안내문을 새로 만들거나 기존 자료를 대체하지 않습니다.</p></section>'
        if previous is not None:
            body += f'<div class="notice" role="status"><strong>설명 버전 {_e(document["revision"])} 저장 완료</strong> · 기존 수락·제출·점수는 그대로 유지됩니다.</div>'
            difference = '\n'.join(unified_diff(previous['content'].splitlines(), document['content'].splitlines(),
                fromfile=f'저장 전 · 버전 {previous["revision"]}', tofile=f'저장 후 · 버전 {document["revision"]}', lineterm=''))
            body += '<details><summary>방금 저장한 변경 전후 비교</summary><p class="hint">-는 삭제한 줄, +는 추가한 줄입니다. 이 비교는 이번 저장 직전과 직후의 설명입니다.</p><pre>' + _e(difference or '설명 본문은 동일합니다.') + '</pre></details>'
        body += f'<section><h3>현재 학생 안내문 · 버전 {_e(document["revision"])}</h3><p class="meta">마지막 변경: {_e(_timestamp(document.get("updated_at")) or "최초 공개본")} KST · SHA-256: <code>{_e(document.get("sha256"))}</code></p>'
        if document.get('change_note'):
            body += '<p>변경 사유: ' + _e(document['change_note']) + '</p>'
        body += '<details><summary>현재 저장된 안내문 원문 보기</summary><pre>' + _e(document['content']) + '</pre></details>'
        if course['status'] == 'archived' or item['visibility'] == 'deleted':
            body += '<p>보관된 수업 또는 삭제된 과제이므로 설명과 이력만 조회할 수 있습니다.</p>'
        else:
            fields = f'<input type="hidden" name="revision" value="{_e(document["revision"])}">' + _assignment_context_fields(context)
            fields += '<label for="content">문제 설명 전체 (Markdown 원문 · 20,000자 이하)</label>'
            fields += '<textarea id="content" name="content" rows="24" maxlength="20000" required aria-describedby="document-help">' + _e(document['content']) + '</textarea>'
            fields += '<p id="document-help" class="hint">부분 추가가 아니라 안내문 전체를 저장합니다. 마감·입출력 계약·제출 파일 범위를 임의로 바꾸지 마세요. Markdown은 이 편집 화면에서 원문으로 표시합니다.</p>'
            fields += _field('change_note', '변경 사유 (500자 이하 · 학생에게도 공개)', required=True, extra='maxlength="500"')
            fields += _checkbox('confirm', '채점 기준 변경이 아닌 설명 보완이며 정답·비공개 자료가 없음을 확인했습니다.')
            fields += _button('설명 새 버전 저장')
            body += self._form(path, session, fields)
        body += '</section><section><h3>설명 변경 이력</h3><p class="hint">버전·시각·변경 사유·해시를 보존합니다. 여기서는 과거 본문 복원이나 삭제를 제공하지 않습니다.</p>'
        history = document.get('history') or []
        if document.get('history_total', len(history)) > len(history):
            body += f'<p class="hint">전체 {_e(document["history_total"])}건 중 최근 {len(history)}건을 표시합니다. 이전 기록도 서버에 보존되어 있습니다.</p>'
        if history:
            rows = ''.join('<tr>' + ''.join('<td>' + _e(value) + '</td>' for value in
                (entry['revision'], (_timestamp(entry.get('updated_at')) or '최초 공개본') + ' KST', entry.get('change_note') or '최초 안내문', entry['sha256'])) + '</tr>'
                for entry in history)
            body += '<div class="table-scroll"><table><thead><tr><th scope="col">버전</th><th scope="col">변경 시각</th><th scope="col">변경 사유</th><th scope="col">SHA-256</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
        else:
            body += '<p>아직 별도 수정 이력이 없습니다. 현재 내용은 최초 공개본의 안내문입니다.</p>'
        return '설명 수정·이력', body + '</section>'

    def _basic_draft_fields(self, draft):
        fields = _field('title', '과제 제목', draft.get('title') or 'Hello World', required=True, extra='maxlength="200"')
        description = draft.get('description', '요구사항: Hello, World! 한 줄과 줄바꿈을 출력하세요.\n입력: 없음\n출력: Hello, World!\n제출 파일: 선택 언어의 main.c 또는 main.cpp')
        fields += _textarea('description', '문제 설명 (요구사항 / 입력 / 출력 / 예제 / 제출 파일)', description)
        fields += _grid(_select('language', '언어', [('c', 'C17'), ('cpp', 'C++17')], draft.get('language', 'cpp')),
                        _select('platform', '학생 개발 환경', [('linux', 'VS Code · Linux / WSL2 / macOS'), ('windows', 'Visual Studio · Windows')], draft.get('platform', 'linux')))
        fields += '<p class="hint">직접 만들기는 단일 main.c/main.cpp의 표준 입출력 문제입니다. Windows 전용 API, 다중 파일 빌드, Java, 설계 패턴 구조 자동 평가는 지원하지 않습니다.</p>'
        fields += '<details open><summary>일정·결과 공개 정책을 미리 설정 (KST)</summary>' + self._schedule_fields(draft) + '</details>'
        return fields

    def _schedule_fields(self, draft):
        fields = _grid(_field('opens_at', '수령 시작 (KST · 비우면 즉시)', _timestamp(draft.get('opens_at')), kind='datetime-local'),
                       _field('due_at', '제출 마감 (KST)', _timestamp(draft.get('due_at')), kind='datetime-local'))
        checked = 'checked' if draft.get('draft_id') and not draft.get('due_at') else ''
        fields += f'<label><input type="checkbox" name="no_deadline" value="yes" {checked}> 시험용 마감 없음 (명시적으로 선택)</label>'
        fields += _select('result_policy', '점수 공개 시점', [('immediate', '채점 완료 즉시'), ('after_deadline', '마감 이후')], draft.get('result_policy', 'immediate'))
        return fields

    def _draft_page(self, course, draft, session, *, job=None, context=None):
        base = self._base(course)
        path = base + '/drafts/' + draft['draft_id']
        revision_field = f'<input type="hidden" name="revision" value="{draft["revision"]}">' + _assignment_context_fields(context)
        latest_job = draft.get('latest_check') or {}
        job = job or latest_job
        locked = latest_job.get('status') in {'queued', 'running'} or bool(draft.get('published_assignment_id')) or course['status'] == 'archived'
        current_check = latest_job.get('status') == 'succeeded' and latest_job.get('revision') == draft['revision']
        body = '<div class="draft-overview">'
        body += f'<p><strong data-draft-title>{_e(draft["title"])}</strong> · 저장 버전 <span data-draft-revision>{draft["revision"]}</span> · <span data-draft-language>{_e(draft["language"])}</span> · {"예제" if draft["mode"] == "template" else "직접 만들기"}</p>'
        body += f'<p class="meta">마지막 저장: <span data-draft-updated>{_e(_timestamp(draft.get("updated_at")))}</span> KST · 각 영역의 저장 버튼을 누른 내용만 보존됩니다.</p>'
        body += '<p data-draft-save-overview role="status" aria-live="polite">서버 저장 상태는 각 영역에서 확인하세요.</p>'
        body += ('<div data-draft-recovery hidden><button type="button" class="secondary" data-draft-recover>저장 상태 다시 확인</button>'
                 '<p class="hint">서버 기록만 확인하며 입력을 다시 보내거나 페이지를 이동하지 않습니다. 현재 입력·파일 선택은 유지됩니다.</p>'
                 '<details data-draft-conflict hidden><summary>현재 서버 내용과 비교</summary>'
                 '<p>아래는 서버에 저장된 내용입니다. 이 화면의 입력은 변경하지 않았습니다. 다른 영역의 미저장 입력도 그대로 유지됩니다.</p>'
                 '<pre data-draft-server-values></pre></details></div>')
        body += '<noscript><p>JavaScript가 꺼져 있어 저장 후 화면이 이동합니다. 한 영역씩 작성하고 저장하세요.</p></noscript>'
        download_path = base + ('/assignments/' + draft['published_assignment_id'] if draft.get('published_assignment_id') else '/drafts/' + draft['draft_id'])
        download_url = assignment_context_url(download_path + '/downloads', context)
        draft_url = assignment_context_url(path, context)
        body += f'<div class="ui-actions"><a class="ui-action secondary" href="{_e(download_url)}">등록 파일·제출물 다운로드</a><a class="ui-action quiet" href="{_e(draft_url)}" target="_blank" rel="noopener">서버에 저장된 초안을 새 탭에서 확인</a></div>'
        body += '<details><summary>작성·저장 안내</summary><p><strong>통합 과제·채점 작성</strong> · 각 영역의 저장 버튼으로 서버에 저장합니다. 저장 중에도 다른 영역의 입력과 파일 선택을 유지합니다. 저장 완료를 확인한 뒤 검증·공개를 진행하세요.</p></details></div>'
        uploads = {item['role']: item for item in draft.get('uploads', [])}
        template = draft['mode'] == 'template'
        missing_materials = self.assignments.missing_materials(draft, uploads)
        material_status = lambda roles: ('예제 템플릿 준비됨' if template else
            '서버 등록 완료' if all(role in uploads for role in roles) else
            '미등록: ' + ', '.join({'starter': '학생 코드', 'solution': '정답', 'negative': '오답'}[role] for role in roles if role not in uploads))
        deadline = draft.get('release_due_at') if draft.get('published_assignment_id') else draft.get('due_at')
        verification = ('현재 버전 검증 통과' if current_check else '자료 변경 · 재검증 필요' if latest_job and latest_job.get('revision') != draft['revision'] else _STATUS.get(latest_job.get('status'), '아직 검증하지 않음'))
        body += '<div class="draft-summary" aria-label="과제 준비 현황">' + ''.join(
            f'<p><strong>{_e(label)}</strong><span data-draft-summary-value>{_e(value)}</span></p>' for label, value in (
                ('제출 마감 (한국 시간)', (_timestamp(deadline).replace('T', ' ') + ' KST') if deadline else '마감 없음'),
                ('학생 배포 자료', material_status(('starter',))),
                ('교수자 채점 자료', material_status(('solution', 'negative')) + f' · {draft.get("max_score", 0):g}점 만점'),
                ('채점 테스트', '예제 테스트 준비됨' if template else f'{len(draft.get("tests") or [])}개 서버 등록됨'),
                ('검증 상태', verification))) + '</div>'
        body += '<ul class="draft-navigation" aria-label="작성 영역 바로가기">' + ''.join(
            f'<li><a href="#draft-{key}">{_e(label)}</a></li>' for key, label in (
                ('problem', '1. 문제·일정'), ('starter', '2. 학생 자료'), ('grading', '3. 채점 자료'),
                ('validation', '4. 검증'), ('publish', '5. 공개'))) + '</ul>'
        if not draft.get('published_assignment_id') and draft.get('due_at') and draft['due_at'] <= utc_iso():
            body += '<div class="notice warning">이미 지난 마감입니다. 초안은 유지되지만 학생에게 새로 공개할 수 없습니다. 일정을 수정한 뒤 다시 검증하세요.</div>'
        if not draft.get('published_assignment_id'):
            body += '<div class="notice">등록 중인 과제는 학생에게 보이지 않습니다. 자료를 변경하면 다시 검증해야 합니다.</div>'
        elif draft.get('visibility') == 'deleted':
            body += '<div class="notice warning">삭제된 과제입니다. 아래 자료는 이력 확인용이며 변경할 수 없습니다. 공개본 운영 영역에서 보관 상태로 복원할 수 있습니다.</div>'
        else:
            document_path = base + '/assignments/' + quote(draft['published_assignment_id'], safe='') + '/document'
            body += f'<div class="notice">채점 자료와 최초 공개본은 덮어쓰지 않습니다. 오탈자·안내 보완은 <a href="{document_path}">설명 수정·이력</a>에서 기존 학생 이력을 유지한 채 처리하세요. 별도 과제 버전은 초안 복제, 일정 변경은 마감 연장을 사용합니다.</div>'
        if course['status'] == 'archived':
            body += '<div class="notice warning">보관된 수업입니다. 자료와 검증 이력을 조회할 수 있으며 편집·검증·공개는 차단됩니다.</div>'
        elif locked and not draft.get('published_assignment_id'):
            body += '<div class="notice warning">검증 대기·실행 중에는 편집할 수 없습니다. 아래 검증 상태를 확인하세요.</div>'

        if not locked:
            body += '<section id="draft-problem"><h3>1. 문제·일정</h3>' + self._form(
                path, session, revision_field + self._basic_draft_fields(draft) + _button('문제·일정 저장'),
                form_kind='problem',
            ) + '</section>'
        else:
            label = '아래는 최초 공개 시 저장한 설명입니다. 최신 학생 안내문은 설명 수정·이력에서 확인하세요.' if draft.get('published_assignment_id') else '편집이 잠겨 있습니다.'
            body += '<section id="draft-problem"><h3>1. 문제·일정</h3><p>' + label + '</p><pre>' + _e(draft.get('description')) + '</pre></section>'

        body += '<section id="draft-starter"><h3>2. 학생 배포 자료</h3><p>학생에게 내려줄 미완성 코드만 등록하세요.</p>'
        body += f'<p><a class="button secondary" href="{path}/starter-template.zip">현재 설정의 기본 starter ZIP 다운로드</a></p>'
        body += '<p class="hint">이 다운로드는 작성용 기본 템플릿입니다. 업로드한 학생 코드의 백업이 아니며, 다운로드만으로 서버에 등록되지 않습니다.</p>'
        if draft['mode'] == 'direct' and not locked:
            replacement = '현재 등록된 학생용 ZIP을 교체합니다.' if any(item['role'] == 'starter' for item in draft.get('uploads', [])) else '생성한 ZIP을 학생용 파일로 등록합니다.'
            body += self._form(path + '/starter-template', session, revision_field +
                f'<p>{replacement} 문제 설명은 README.md에 저장됩니다.</p>' +
                _checkbox('template_confirm', '기본 템플릿에는 정답·비공개 입력이 없음을 확인했으며 학생용 파일로 저장합니다.') +
                _button('기본 템플릿을 서버에 저장'))
        body += self._upload_section(path, draft, 'starter', session, revision_field, locked) + '</section>'

        body += '<section id="draft-grading"><h3>3. 교수자 채점 자료</h3><div class="notice warning">정답·오답·비공개 테스트는 교수자 전용이며 학생용 starter에 포함되지 않습니다.</div>'
        if not template:
            roles_ready = all(role in uploads for role in ('solution', 'negative'))
            tests_count = len(draft.get('tests') or [])
            if roles_ready and tests_count:
                body += ('<div class="notice" data-grading-receipt role="status"><strong>채점 자료 서버 저장 확인</strong>'
                         f'<p>정답 코드 등록됨 · 오답 코드 등록됨 · 테스트 {tests_count}개 · {draft.get("max_score", 0):g}점 만점</p>'
                         f'<p>현재 저장 버전 {draft["revision"]} 기준입니다. 아래 파일 선택란이 비어 있어도 서버에 저장된 자료는 유지됩니다. '
                         '이 표시는 자료 저장 확인이며 검증 통과나 학생 공개를 뜻하지 않습니다.</p></div>')
            else:
                grading_missing = [label for label in missing_materials if label != '학생용 starter ZIP']
                body += ('<div class="notice warning" data-grading-receipt role="status"><strong>채점 자료 등록 미완료</strong>'
                         f'<p>미등록: {_e(", ".join(grading_missing))}</p></div>')
            body += ('<p class="hint">grading-private.zip은 정답·오답·테스트를 함께 저장하는 파일입니다. '
                     '학생용 starter.zip은 <a href="#draft-starter">2. 학생 배포 자료</a>에 별도로 등록하세요.</p>')
        body += '<p>자동채점은 입력에 대한 출력 결과를 확인합니다. Observer·Decorator 등 설계 패턴의 역할 분리와 구조는 제출 코드를 열어 별도로 평가하세요.</p>'
        body += '<p class="hint">학생에게 실패 단계와 수정 가이드를 제공하며, 작성한 평가 요소는 통과·실패·미검사 모두에 표시합니다. 학생 공개 평가 요소와 수정 가이드에는 정답·비공개 입력을 적지 마세요. 원시 컴파일 로그나 실행 출력은 학생에게 전송하지 않습니다.</p>'
        body += f'<p><a class="button secondary" href="{path}/grading-template.zip">현재 설정의 채점 템플릿 ZIP 다운로드</a></p>'
        body += '<p class="hint">작성용 정답·오답 예제와 현재 테스트 설정을 담은 템플릿입니다. 업로드한 정답·오답 코드의 백업이 아닙니다.</p>'
        if draft['mode'] == 'direct' and not locked:
            body += ('<p>파일 선택만으로 등록되지 않습니다. 아래 검토 확인란을 체크한 뒤 '
                     '<strong>채점 템플릿 한 번에 저장</strong>을 누르세요. 저장 후 위의 등록 상태와 테스트 개수를 확인하세요.</p>')
            fields = revision_field + _field('file', '수정한 채점 템플릿 ZIP', kind='file', required=True, extra='accept=".zip,application/zip"')
            fields += _checkbox('grading_confirm', 'solution, negative, tests.json을 검토했으며 기존 채점 자료를 교체합니다.')
            body += self._form(path + '/grading-template', session, fields + _button('채점 템플릿 한 번에 저장'), multipart=True)
            body += '<details><summary>정답·오답 ZIP을 각각 등록</summary>'
            for role in ('solution', 'negative'):
                body += self._upload_section(path, draft, role, session, revision_field, locked)
            body += '</details><details' + (' open' if not draft.get('tests') else '') + '><summary>테스트·배점 직접 편집</summary>' + self._test_case_editor(path, draft, session, revision_field) + '</details>'
        elif template:
            body += '<p>예제 모드는 정답·오답·테스트와 점수가 고정되어 있으며 현재 설정의 채점 템플릿을 검토용으로 받을 수 있습니다.</p>'
        else:
            body += '<p>저장된 교수자 채점 자료입니다. 현재 편집이 잠겨 있으므로 업로드와 테스트 변경은 제공하지 않습니다.</p>'
            for role in ('solution', 'negative'):
                body += self._upload_section(path, draft, role, session, revision_field, locked)
            body += f'<p>저장된 테스트 {len(draft.get("tests") or [])}개 · {_e(draft.get("max_score"))}점 만점</p>'
        body += '</section>'

        body += '<section id="draft-validation"><h3>4. 서버 검증</h3><p data-draft-check-status role="status"></p>'
        if missing_materials and not locked:
            body += ('<div class="notice warning" id="missing-validation-materials"><strong>검증 전에 등록할 자료</strong><ul>'
                     + ''.join(f'<li><a href="#draft-{"starter" if label == "학생용 starter ZIP" else "grading"}">{_e(label)}</a></li>'
                               for label in missing_materials)
                     + '</ul><p>파일을 선택한 상태와 서버에 저장된 상태는 다릅니다. 각 영역의 저장 버튼을 누른 뒤 다시 확인하세요.</p></div>')
        if job.get('job_id') != latest_job.get('job_id'):
            body += f'<div class="notice warning">이전 검증 작업을 보고 있습니다. 공개 여부는 최신 작업으로 판단합니다. <a href="{_e(draft_url)}#draft-validation">최신 검증 확인</a></div>'
        if job:
            body += self._check_result(job, draft, path, context=context)
        else:
            body += '<p>아직 서버 검증을 실행하지 않았습니다.</p>'
        if not locked:
            check_button = _button('현재 저장 버전 검증 시작')
            if missing_materials:
                check_button = check_button.replace('<button ', '<button disabled aria-describedby="missing-validation-materials" ')
            elif current_check:
                check_button = check_button.replace('<button ', '<button disabled ')
            body += self._form(path + '/checks', session, revision_field +
                _checkbox('trusted_code', '정답·오답 코드를 직접 검토했으며 서버 실행을 승인합니다.') +
                check_button)
        body += '</section><div id="draft-publish"><h3>5. 학생 공개</h3>'
        body += self._publish_section(course, draft, latest_job, session, revision_field, path, current_check, context=context)
        body += '</div>'
        if not draft.get('published_assignment_id') and not locked and course['status'] != 'archived':
            body += '<details><summary>미공개 초안 삭제</summary><div class="notice warning">과제 목록에서 제거합니다. 검증·감사 기록은 운영 확인을 위해 보존되며 이 작업은 화면에서 복원할 수 없습니다.</div>'
            delete_revision = f'<input type="hidden" name="delete_revision" value="{draft["revision"]}">' + _assignment_context_fields(context)
            body += self._form(path + '/delete', session, delete_revision +
                _checkbox('confirm', '이 미공개 초안을 삭제합니다.') + _button('초안 삭제', danger=True)) + '</details>'
        body += f'<div class="actions"><a class="button secondary" href="{_e(assignment_catalog_url(base, context))}">과제 목록으로</a></div><p class="hint">각 영역의 저장 완료를 확인한 뒤 검증을 시작하세요. 브라우저를 닫으면 미저장 입력은 사라집니다. 파일은 선택만으로 저장되지 않습니다.</p>'
        return '과제·채점 통합 작성', body

    def _test_case_editor(self, path, draft, session, revision_field):
        body = '<section><h3>표준 입출력 테스트</h3><p>CRLF/LF만 동등 취급하며 추가 공백·출력은 오답입니다. 1~50개 케이스, 배점 합계가 만점입니다. 웹 입력 요청은 64 KiB 이하로 작성하세요.</p>'
        body += '<p class="hint">학생 공개 평가 요소는 선택 입력(2048자 이하)입니다. 비공개 케이스도 통과·실패·미검사 모두에서 이 문구는 학생에게 공개되므로 평가할 개념과 요구사항만 적고 정답·비공개 입력·예상 출력은 넣지 마세요.</p>'
        body += '<p class="hint">학생용 수정 가이드는 선택 입력(2048자 이하)입니다. 비공개 케이스도 실패 시 이 문구는 학생에게 공개되므로 점검할 개념만 적고 정답·비공개 데이터는 넣지 마세요.</p>'
        fields = revision_field + '<input type="hidden" name="tests_present" value="yes">'
        fields += '<div data-case-editor><p data-case-total role="status" aria-live="polite">저장 전 각 케이스의 배점을 확인하세요.</p><div data-case-list>'
        tests = draft.get('tests') or []
        for index in range(50):
            test = tests[index] if index < len(tests) else {}
            fields += f'<details data-case {"open" if index < max(1, len(tests)) else ""}><summary>케이스 {index + 1}{" · 등록됨" if test else " · 미입력"}</summary>'
            fields += _field(f'test_{index}_title', '케이스 제목', test.get('title')) + _textarea(f'test_{index}_input', '입력', test.get('input'))
            fields += _textarea(f'test_{index}_output', '예상 출력', test.get('output')) + _field(f'test_{index}_weight', '배점', test.get('weight'), kind='number', extra='min="0" step="any"')
            fields += _textarea(f'test_{index}_evaluation', '학생 공개 평가 요소 (선택 · 항상 공개)', test.get('evaluation'))
            fields += _textarea(f'test_{index}_hint', '학생용 수정 가이드 (선택 · 실패 시 공개)', test.get('hint'))
            checked = 'checked' if test.get('public') else ''
            fields += f'<label><input type="checkbox" name="test_{index}_public" value="yes" {checked}> 학생에게 이 케이스 공개</label>'
            fields += '<div class="actions"><button type="button" class="secondary" data-case-control data-case-copy hidden>복제</button><button type="button" class="secondary" data-case-control data-case-remove hidden>삭제</button></div></details>'
        fields += '</div><button type="button" class="secondary" data-case-control data-case-add hidden>케이스 추가</button></div>'
        fields += _field('negative_score', '오답 기대 점수 (만점보다 낮게)', draft.get('negative_score', 0), kind='number', required=True, extra='min="0" step="any"') + _button('테스트·배점 저장')
        return body + self._form(path, session, fields, form_kind='tests') + '</section>'

    def _upload_section(self, path, draft, role, session, revision_field, locked):
        titles = {'starter': '학생용 starter ZIP', 'solution': '정답 ZIP · 만점을 받아야 하는 코드', 'negative': '오답 ZIP · 일부 기준을 만족하지 않는 코드'}
        upload = next((item for item in draft.get('uploads', []) if item['role'] == role), None)
        body = '<section><h3>' + titles[role] + '</h3>'
        body += f'<div data-upload-state="{role}">'
        if upload:
            status = '템플릿 파일 미리보기' if upload.get('virtual') else '서버 등록됨'
            body += f'<p>{status} · {_e(upload.get("size_bytes"))} bytes</p><ul>' + ''.join('<li>' + _e(file) + '</li>' for file in upload.get('files', [])) + '</ul>'
        else:
            body += '<p>아직 등록된 파일이 없습니다.</p>'
        body += '</div>'
        if draft['mode'] == 'template':
            body += '<p>예제 자료는 서버 템플릿에서 준비합니다. 위 목록과 같은 생성 규칙으로 검증·공개 자료를 만듭니다. 학생에게는 학생용 starter 파일만 배포합니다.</p>'
        elif not locked:
            body += '<p>ZIP 5 MiB 이하, 해제 후 20 MiB·1000개 이하. main.c 또는 main.cpp는 ZIP 최상위에 두세요.</p>'
            file_field = _field('file', titles[role], kind='file', required=True, extra='accept=".zip,application/zip"')
            fields = revision_field + file_field.replace('id="file"', f'id="{role}_file"').replace('for="file"', f'for="{role}_file"')
            if role == 'starter':
                fields += _checkbox('starter_confirm', '학생용 자료에 정답·비공개 입력이 없으며 문제 설명 README 적용을 확인했습니다.')
            body += self._form(path + '/uploads/' + role, session, fields + _button('자료 등록'), multipart=True)
        return body + '</section>'

    def _check_result(self, job, draft, path, *, context=None):
        status = job.get('status')
        body = '<section><h3>' + _e(_STATUS.get(status, '아직 검증하지 않았습니다')) + '</h3>'
        if not status:
            return body + '<p>아직 서버 검증을 실행하지 않았습니다.</p></section>'
        body += f'<p>작업 {_e(job.get("job_id"))} · 검증 버전 {_e(job.get("revision"))} / 현재 {_e(draft["revision"])}</p>'
        body += '<p class="hint">' + ' · '.join(label + ': ' + _e(_timestamp(job.get(field)) or '아직 없음') + ' (KST)'
            for label, field in [('접수', 'created_at'), ('시작', 'started_at'), ('종료', 'completed_at')]) + '</p>'
        if status in {'queued', 'running'}:
            status_url = path.split('/drafts/')[0] + '/checks/' + quote(job['job_id'], safe='') + '/status'
            body += (f'<div data-check-poll="{_e(status_url)}" data-job-id="{_e(job["job_id"])}" data-revision="{_e(job["revision"])}">'
                     '<p data-check-message role="status" aria-live="polite">5초 간격 자동 확인을 준비합니다. 사용할 수 없으면 아래 새로고침을 누르세요.</p>'
                     '<p data-check-time class="hint">아직 자동 확인하지 않았습니다.</p>'
                     '<button type="button" class="secondary" data-check-toggle hidden>자동 확인 일시 중지</button></div>'
                     '<p>탭을 닫아도 서버 검증은 계속됩니다. 완료 시 결과 화면을 다시 불러오며 자동 공개하지 않습니다. 세부 실행 단계는 아직 보고되지 않았습니다.</p>')
        if status == 'succeeded' and job.get('revision') == draft['revision']:
            body += '<p>등록한 정답·오답 예제의 검증을 통과했습니다.</p>'
            if draft.get('published_assignment_id'):
                body += f'<p>공개본 등록 완료 · 현재 {_e(_VISIBILITY.get(draft.get("visibility"), "상태 확인 필요"))}. 실제 수령 가능 여부는 수업 상태와 일정에 따라 달라집니다.</p>'
            else:
                body += '<p>아직 학생에게 공개되지 않았습니다. 아래 학생 공개 영역에서 별도로 승인하세요.</p>'
        if job.get('revision') != draft['revision']:
            body += '<div class="notice warning">이 결과는 이전 자료의 결과입니다. 현재 자료를 다시 검증해야 합니다.</div>'
        details = job.get('details') or {}
        if details.get('cases'):
            body += '<table><thead><tr><th>검증 항목</th><th>기대 점수</th><th>실제 점수</th><th>결과</th></tr></thead><tbody>' + ''.join(
                '<tr>' + ''.join(f'<td>{_e(v)}</td>' for v in ({'solution': '정답', 'negative': '오답'}.get(case.get('case'), case.get('case')), case.get('expected_score'), case.get('score'), '통과' if case.get('passed') else '수정 필요')) + '</tr>' for case in details['cases']) + '</tbody></table>'
        if status in {'failed', 'interrupted'}:
            error = details.get('error_type') or status
            body += f'<div class="notice error">오류 분류: {_e(error)}. 점수 불일치는 정답·오답·테스트를 확인하세요. 컴파일러 부재나 실행 환경 장애·중단은 서버 운영자가 확인한 뒤 재검증하세요.</div>'
        refresh_url = assignment_context_url(path, context)
        body += f'<a class="button secondary" href="{_e(refresh_url)}">검증 상태 새로고침</a></section>'
        return body

    def _publish_section(self, course, draft, job, session, revision_field, path, current_check, *, context=None):
        base = self._base(course)
        assignment_id = draft.get('published_assignment_id')
        deadline = draft.get('release_due_at') if assignment_id else draft.get('due_at')
        body = f'<section><h3>{"공개본 운영" if assignment_id else "학생 공개 전 확인"}</h3><p>수업 상태: {_e(_STATUS.get(course["status"],course["status"]))} · 시작 (KST): {_e(_timestamp(draft.get("opens_at")) or "즉시")} · 마감 (KST): {_e(_timestamp(deadline) or "없음")}</p>'
        if assignment_id:
            visibility = draft.get('visibility', 'open')
            if visibility == 'deleted':
                return body + self._release_lifecycle(course, assignment_id, visibility, session, draft.get('deletion_at'), context=context) + '</section>'
            if visibility in {'hidden', 'inactive'}:
                body += f'<div class="notice warning">현재 {_e(_VISIBILITY[visibility])} 상태입니다. 학생 목록에 표시되지 않습니다. 공개본 자료와 이력은 보존됩니다.</div>'
            else:
                body += f'<div class="notice">공개 완료 · {_e(_VISIBILITY.get(visibility, "상태 확인 필요"))}. 실제 학생 수령은 수업 운영 상태와 시작·마감 시각을 함께 만족해야 합니다.</div>'
            if visibility != 'inactive':
                body += f'<p><a href="/app/student?course_key={_e(quote(course["course_key"], safe=""))}">학생용 과제 화면</a> (학생 인증 필요)</p>'
            if course['status'] == 'archived':
                return body + '<p>보관된 수업에서는 공개본을 변경할 수 없습니다.</p></section>'
            release_path = base + '/assignments/' + quote(assignment_id, safe='')
            context_fields = _assignment_context_fields(context)
            body += self._form(release_path + '/copy', session, context_fields + _checkbox('confirm', '공개본을 보존하고 별도 초안을 만듭니다.') + _button('새 버전 초안으로 복제'))
            if visibility == 'inactive':
                return body + self._release_lifecycle(course, assignment_id, visibility, session,
                    needs_archive=bool(draft.get('release_ready')), context=context) + '</section>'
            body += '<details><summary>마감 연장 / 숨김</summary><p>기존 수락·제출이 있으면 숨김은 차단됩니다. 마감 단축·학생별 유예는 지원하지 않습니다. 업로드 시작이 아닌 서버 접수 시각으로 마감을 판단합니다.</p>'
            if deadline:
                body += f'<p>현재 마감: {_e(_timestamp(deadline))} KST (UTC+09:00). 기존 점수와 제출 이력은 보존합니다. 마감 후 공개된 결과가 있으면 연장이 제한됩니다.</p>'
                body += self._form(release_path + '/extend', session, context_fields + _field('due_at', '새 마감 (KST)', kind='datetime-local', required=True) + _field('reason', '연장 사유', required=True) + _checkbox('confirm', '이 수업·과제의 기존 마감을 연장합니다.') + _button('마감 연장'))
            else:
                body += '<p>마감 없는 공개본에는 새 마감을 추가할 수 없습니다.</p>'
            if draft.get('accepted_count') or draft.get('submission_count'):
                body += '<p>학생 수락·제출 이력이 있어 이 과제는 숨길 수 없습니다.</p>'
            else:
                body += self._form(release_path + '/hide', session, context_fields + _checkbox('confirm', '학생 목록에서 이 과제를 숨깁니다.') + _button('과제 숨김', danger=True))
            body += '</details>'
            body += self._release_lifecycle(course, assignment_id, visibility, session, context=context)
        else:
            if course['status'] != 'active':
                body += '<p>학생 공개 전에 수업을 운영 상태로 전환하세요.</p>'
            expired = bool(deadline and deadline <= utc_iso())
            if current_check and course['status'] == 'active' and not expired:
                body += self._form(path + '/publish', session, revision_field + _checkbox('confirm', '현재 검증된 자료를 이 수업의 학생에게 공개합니다.') + _button('학생에게 과제 공개'))
            else:
                body += '<p>현재 버전의 검증 성공, 수업 운영 상태, 마감 시각을 확인해야 공개할 수 있습니다.</p>'
            if job.get('status') not in {'queued', 'running'} and course['status'] != 'archived':
                body += '<p><a href="#draft-problem">문제·일정 영역에서 일정 변경</a> · 변경 후에는 다시 검증해야 합니다.</p>'
        return body + '</section>'
