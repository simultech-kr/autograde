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
import json
import re
import secrets
from urllib.parse import quote, urlencode

from .course_labels import course_location_label, course_location_labels
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_service import PlatformAPIError, PlatformFileResponse, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .web_theme import THEME_CSS, NAVIGATION_CSS
from .maintenance_view import planned_check
from .instructor_responsive import RESPONSIVE_CSS, result_table
from .assignment_case_review import case_review
from .assignment_choice import display_title, due_label
from .assignment_admin import MAX_PRACTICE_EXAMPLES, MAX_PRACTICE_IO_BYTES, _source_filename, practice_examples
from .instructor_assignment_catalog import (InstructorAssignmentCatalog, assignment_catalog_context,
                                           assignment_catalog_url, assignment_context_url, has_results_view,
                                           python_submission_methods)
from .instructor_form_recovery import FormRecovery
from .instructor_page import InstructorPageFragment
from .instructor_browser import SCRIPT_TAG, OPERATIONS_TAG
from .instructor_course_start import (SERVICE_CHECK_STYLE, STYLE as COURSE_START_STYLE, course_service_check,
                                      open_lessons, start_panel)
from . import instructor_course_opening
from .instructor_python_readiness import STYLE as PYTHON_READINESS_STYLE, render as python_readiness
from .student_registration import RegistrationError
from . import instructor_case_batch
from .instructor_portal import STYLE as PORTAL_STYLE, navigation, portal_header, choose_course, portal_home, course_workflows, course_summary, environment_page
from .instructor_design import STYLE as DESIGN_STYLE
from .instructor_assignment_style import STYLE as ASSIGNMENT_STYLE
from .instructor_assignment_handoff import can_schedule_browser, can_share, opening_panel, opening_status, student_handoff
from .instructor_check_feedback import score_breakdown, validated_examples
from .instructor_student_preview import (
    needs_feedback_check, practice_draft_notice, prepare_publication, preview_link, publication_controls, student_preview,
)
from .instructor_material_style import STYLE as MATERIAL_STYLE
from .instructor_students_style import STYLE as STUDENTS_STYLE
from .operations_seats_view import STYLE as SEATS_STYLE


_COOKIE = "autograde_instructor_web"
_COURSE_PATH = re.compile(r"/courses/([a-z0-9_-]{1,96})/instructor(?:/(.*))?")
_LESSON_PATH = re.compile(r"/courses/([a-z0-9_-]{1,96})/instructor/assignments/([A-Za-z0-9_-]+)/(teach|practice)(?:/(.*))?")
_STATUS = {"preparation": "준비", "active": "운영", "archived": "보관",
           "queued": "검증 대기", "running": "검증 중", "succeeded": "검증 통과",
           "failed": "검증 실패", "interrupted": "검증 중단"}
_VISIBILITY = {'draft': '초안 · 비공개', 'inactive': '보관됨', 'deleted': '삭제됨 · 복원 가능', 'hidden': '숨김',
               'scheduled': '공개 · 시작 전', 'closed': '공개 · 마감', 'open': '공개 · 기간 중'}
_LANGUAGE_LABELS = {'c': 'C17', 'cpp': 'C++17', 'python': 'Python 3.12'}
_PRACTICE_DELETE_WARNING = ('<p class="notice warning"><strong>학생의 Python 실습 임시본은 삭제됩니다.</strong> '
                            '과제를 복원해도 학생이 서버에 따로 저장한 임시본은 되살릴 수 없습니다.</p>')
_PYTHON_DISABLED = ('Python 3.12 과제를 만들려면 격리 채점 설정이 필요합니다. '
                    '서버 관리자에게 Docker 또는 Podman과 Python 3.12용 fixed-stdio 채점 이미지'
                    '(instructor_runner_image) 설정을 요청하세요.')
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
.rubric-pair,.rubric-levels{display:grid;gap:8px 16px;grid-template-columns:minmax(0,3fr) minmax(125px,1fr)}
.rubric-levels{grid-template-columns:repeat(3,minmax(0,1fr))}
form[data-form-kind^=rubric] fieldset{border:1px solid var(--border);min-inline-size:0;min-width:0;margin:20px 0;padding:12px 16px;scroll-margin-top:8rem}
form[data-form-kind^=rubric] legend{font-weight:700;padding:0 8px}
form[data-form-kind^=rubric] textarea{min-height:72px}
form[data-form-kind^=rubric] .secondary{background:var(--surface);border:1px solid var(--border);color:var(--link)}
.rubric-lines{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
.rubric-target{overflow-wrap:anywhere}
.rubric-target .meta span{white-space:nowrap}
.ui-metrics.rubric-scores{grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr))}
.rubric-scores>div{display:flex;flex-direction:column;justify-content:space-between;word-break:keep-all;overflow-wrap:anywhere}
.rubric-target p{margin:6px 0}
@media(max-width:900px){.rubric-levels{grid-template-columns:1fr}}
@media(max-width:600px){.rubric-pair{grid-template-columns:1fr}}
.draft-navigation{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0;padding:0;list-style:none}
.draft-navigation a{display:block;padding:8px 12px;border:1px solid var(--border);border-radius:6px;text-decoration:none}
.draft-summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:12px;padding:16px;background:var(--soft);border-radius:8px}
.draft-summary p{margin:0}.draft-summary strong{display:block}section[id]{scroll-margin-top:16px}
#browser-setup{scroll-margin-top:6rem;overflow-wrap:anywhere}
#browser-setup form{flex:1 1 20rem;min-width:0;margin:0}
#browser-setup form label{display:flex;align-items:flex-start;gap:8px;font-size:.94rem;margin:0 0 8px}
#browser-setup form input[type=checkbox]{flex:none}
#browser-setup form button{margin:0}
[data-publication-choice]{border:1px solid var(--border);padding:12px 16px;margin:12px 0;min-width:0;border-radius:8px}
[data-publication-choice] legend{font-weight:700;font-size:1rem;max-width:100%}
[data-publication-choice] label,[data-publication-choice]+label{display:flex;align-items:flex-start;gap:10px;min-height:44px;line-height:1.55;margin:0;padding:10px 0;cursor:pointer;word-break:keep-all}
[data-publication-choice] input[type=radio],[data-publication-choice] input[type=checkbox],[data-publication-choice]+label input[type=checkbox]{margin:2px 0 0;width:18px;height:18px;min-height:0;padding:0;flex:none}
[data-publication-choice]>label{display:inline-flex;margin-right:20px}
[data-publication-choice]>label:has(input:checked){color:var(--link)}
[data-browser-consent]{padding:10px 12px;background:var(--soft);border-radius:6px}
[data-browser-consent] p{margin:0 0 6px}
#browser-setup .actions{margin-top:8px}
@media(max-width:760px){.course-switch{width:100%}.course-switch select{flex:1 1 180px}.shell nav{gap:4px}.catalog-tools button{width:100%}}
"""


def _e(value):
    return escape(str(value if value is not None else ""), quote=True)


def _catalog_title(item):
    return display_title(item['title'], item.get('title_context'), include_due=False)


def _value(form, name, default=""):
    value = form.get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"{name}: 입력 형식을 확인해 주세요.")
    return value


def _assignment_context_fields(context):
    return ''.join(f'<input type="hidden" name="{name}" value="{_e(value)}">'
                   for name, value in assignment_catalog_context(context).items())


def _term_import_link(base, context, *, button=False):
    target = assignment_context_url(base + '/assignments/import-term', context)
    style = 'button secondary' if button else 'ui-action'
    line = '<br>' if button else ' '
    return (f'<a class="{style}" data-term-import-link href="{_e(target)}" aria-describedby="term-support">'
            f'<span>Python 학기 ZIP 가져오기{line}<small id="term-support" aria-hidden="true">수업 묶음 지원</small></span></a>')


def _active_value(form):
    value = _value(form, 'active')
    if value not in {'true', 'false'}:
        raise ValueError('수강 상태를 다시 선택해 주세요.')
    return value == 'true'


def _field(name, label, value="", *, kind="text", required=False, extra=""):
    return (f'<label for="{_e(name)}">{_e(label)}</label><input id="{_e(name)}" name="{_e(name)}" '
            f'type="{kind}" value="{_e(value)}" {"required" if required else ""} {extra}>')


def _textarea(name, label, value=""):
    # HTML parsers consume one initial newline immediately after the opening tag.
    escaped = _e(value)
    if escaped.startswith(('\n', '\r')):
        escaped = '\n' + escaped
    return f'<label for="{_e(name)}">{_e(label)}</label><textarea id="{_e(name)}" name="{_e(name)}">{escaped}</textarea>'


def _practice_preview(draft):
    """Use exactly the approved student fields, including for saved ZIPs and retries."""
    if draft['language'] != 'python' or draft['mode'] != 'direct':
        return None
    examples = practice_examples(draft)
    lines = []
    for index, item in enumerate(examples, 1):
        lines.append(f'예제 {index} · {item["title"]}')
        for key, label in (('input', '입력'), ('output', '예상 출력')):
            value = item[key]
            if not value:
                lines.append(label + ' · 비어 있음')
                continue
            ending = '마지막 줄바꿈 포함' if value.endswith('\n') else '마지막 줄바꿈 없음'
            lines.extend([f'{label} · {ending}', value])
        lines.append('')
    summary = (f'제출 전 연습 예제 {len(examples)}개 · 과제를 받으면 학생용 README와 IDE에 '
               '선택한 테스트의 제목·입력·예상 출력이 공개됩니다.' if examples else
               '제출 전 연습 예제 0개 · 테스트를 공개해도 연습 예제로 따로 선택한 항목만 학생용 README와 IDE에 표시됩니다.')
    return {'summary': summary, 'text': '\n'.join(lines)}


def _case_notice(review):
    data = review or {}
    blocked = data.get("blocker")
    notes = data.get("notes", [])
    return (f'<div class="notice{" warning" if notes or blocked else ""}" data-saved-case-review{"" if review else " hidden"}>'
            '<strong>저장한 채점 기준</strong>'
            f'<p data-case-saved-summary>{_e(data.get("summary", ""))}</p>'
            f'<p id="case-review-blocker" data-case-blocker{"" if blocked else " hidden"}>{_e(blocked or "")}</p>'
            f'<div data-case-duplicates{"" if notes or blocked else " hidden"}>'
            f'<p>{"<br>".join(_e(n) for n in notes)}</p>'
            f'<span data-review-description{"" if data.get("description_mismatch") else " hidden"}>'
            '<a href="#draft-problem">문제 설명 수정</a> · </span>'
            '<a href="#case-review-heading">테스트·배점 직접 편집으로 이동</a></div></div>')


def _practice_notice(preview):
    text = preview['text'] if preview else ''
    summary = preview['summary'] if preview else ''
    return (f'<div class="notice" data-practice-saved{"" if preview else " hidden"}>'
            f'<strong data-practice-summary>{_e(summary)}</strong>'
            f'<details{"" if text else " hidden"}><summary>학생에게 공개될 연습 예제 미리보기</summary>'
            f'<pre>{_e(text)}</pre></details></div>')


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


def _starter_registration(existing, *, template):
    """Keep the first save and an intentional full replacement distinct, even without JS."""
    if template:
        name = 'template_confirm'
        register = '기본 템플릿을 서버에 저장'
        replace = '기본 템플릿으로 교체'
        review = '기본 템플릿에 정답과 비공개 입력이 없음을 확인했습니다.'
    else:
        name = 'starter_confirm'
        register = '자료 등록'
        replace = '선택한 ZIP으로 교체'
        review = '학생용 자료에 정답과 비공개 입력이 없으며 문제 설명을 README에 적용함을 확인했습니다.'
    return (f'<div data-starter-registration><label><input type="checkbox" name="{name}" '
            f'value="{"replace" if existing else "yes"}" required autocomplete="off"> {_e(review)}'
            f'<span{"" if existing else " hidden"}> 기존 학생용 파일 전체를 교체합니다.</span></label>'
            f'<button type="submit" data-register="{_e(register)}" data-replace="{_e(replace)}"'
            + (' class="danger"' if existing else '') + f'>{_e(replace if existing else register)}</button></div>')


def _draft_deadline_warning(draft):
    if not draft.get('published_assignment_id') and draft.get('due_at') and draft['due_at'] <= utc_iso():
        return '이미 지난 마감입니다. 초안은 유지되지만 학생에게 새로 공개할 수 없습니다. 일정을 수정한 뒤 다시 검증하세요.'
    return ''


def _participant_counts(item):
    return f'전체 제출 {item["submitted_students"]}명 · IDE 수락 {item["accepted_students"]}명'


def _timestamp(value):
    if not value:
        return ""
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%dT%H:%M")


def _display_time(value):
    """KST wall time for reading. Form datetime-local values retain the T separator."""
    return _timestamp(value).replace('T', ' ')


def _utc(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone(timedelta(hours=9)))
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _new_deadline(form):
    deadline = _value(form, 'due_at')
    if deadline and not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}', deadline):
        raise ValueError('새 마감 날짜와 시각을 한국 시간으로 입력하세요.')
    if bool(deadline) == (_value(form, 'no_deadline') == 'yes'):
        raise ValueError('새 마감 시각과 마감 없음 중 하나만 선택하세요.')
    try:
        return _utc(deadline)
    except (ValueError, OverflowError):
        raise ValueError('새 마감 날짜와 시각을 다시 확인하세요.') from None


_OPERATIONS_READS = frozenset({'/instructor/operations/status', '/instructor/operations/readiness/status',
                                '/instructor/operations/seats/status'})


class InstructorWeb:
    """Small MVC adapter. Authentication always precedes service reads/writes."""

    def __init__(self, course_admin, enrollment_admin, assignment_admin, *, authorize,
                 secret, web_url, submissions=None, submission_review=None, submission_updates=None, rubrics=None, identities=None,
                 next_ui_policy=None, exam_papers=None, student_materials=None, content_service=None,
                 extension_distribution=None, bundle_store=None, learning_runtime_overview=None, operations=None,
                 dashboard_service=None, google=None, plugins=None):
        self.courses = course_admin
        self.students = enrollment_admin
        self.assignments = assignment_admin
        self.authorize = authorize
        self.secret = secret
        self.web_url = web_url.rstrip("/")
        self.submissions = submissions
        self.dashboard_service = dashboard_service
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
        self.google = google
        self.plugins = plugins
        from .course_gradebook import CourseGradebook
        state = getattr(course_admin, 'state', None)
        self._guidance_state = state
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
        scoped = copy(self)
        if self.identities.browser_auth:
            # Capture exactly the login we authorized. Do not keep any of this
            # request's context on the shared InstructorWeb instance.
            context = self.identities.browser_session(authorization, touch_session=touch_session)
            scoped.browser_seat = {key: context[key] for key in ('csrf', 'scope', 'remaining_seconds')}
            principal = context['principal']
        else:
            principal = (self.identities.authenticate(authorization) if touch_session else
                         self.identities.authenticate(authorization, touch_session=False))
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
        scoped = self._scoped(authorization, touch_session=False)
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
        scoped._session(cookies, required=True, touch=False)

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
        lesson = _LESSON_PATH.fullmatch(path)
        try:
            scoped = self._scoped(authorization, touch_session=self._touch_on_open(method, path))
        except PlatformAPIError as exc:
            if lesson and method == 'GET' and instructor_account_web.enabled(self) and exc.status in {401, 403}:
                return self._lesson_unavailable(exc.status)
            background_status = (path in _OPERATIONS_READS or
                                 (path.endswith(('/opening', '/overview/live')) or '/submissions/interrupted/requests/' in path)
                                 and self._background_read(path))
            if not background_status and instructor_account_web.enabled(self) and method == 'GET' and exc.status == 401:
                return self._redirect('/instructor/login')
            if not background_status and instructor_account_web.enabled(self) and method == 'GET' and exc.code == 'instructor_mfa_enrollment_required':
                return self._redirect('/instructor/account')
            raise
        if lesson:
            if method != 'GET':
                raise PlatformAPIError(405, 'method_not_allowed', '수업 설명은 조회만 가능합니다.')
            return scoped._lesson_page(lesson, form, authorization)
        if method == 'POST' and scoped.principal and scoped.principal.read_only:
            raise PlatformAPIError(403, 'instructor_read_only', '조회 전용 계정은 변경 작업을 할 수 없습니다.')
        return scoped._authenticated_request(method, path, form, cookies, origin, authorization)

    @staticmethod
    def _lesson_unavailable(status=404):
        # A projected tab must not fall back to the instructor shell, even on
        # expiry, a bad URL, or a course/assignment hidden during the lesson.
        return PlatformResponse(status, (
            '<!doctype html><html lang="ko"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>수업 설명을 열 수 없습니다</title>'
            '<main style="max-width:36em;margin:10vh auto;padding:1em;font:1.25rem/1.6 sans-serif">'
            '<h1>수업 설명을 열 수 없습니다</h1>'
            '<p>화면 공유를 중지한 뒤 교수자 탭에서 로그인과 과제 공개 상태를 확인하세요. '
            '과제 상세에서 연습 예제 또는 테스트별 학습 현황을 다시 선택해 주세요.</p></main></html>'
        ), {'Content-Type': 'text/html; charset=utf-8'})

    def _lesson_page(self, match, form, authorization):
        from .instructor_case_insights import lesson_content, precheck_available
        from .instructor_assignment_handoff import practice_content
        from .instructor_teaching import render_lesson, render_practice, render_python_precheck

        course, assignment, mode, number = match.groups()
        precheck = mode == 'teach' and number == 'precheck'
        if (form or not (precheck or re.fullmatch(r'[1-9]|[1-4][0-9]|50', number or ''))
                or self.assignments is None or self.assignments.state is None):
            return self._lesson_unavailable()
        try:
            self.courses.get_course(course)
            if precheck:
                if not precheck_available(self.assignments.state, course, assignment):
                    return self._lesson_unavailable()
                document = render_python_precheck()
            elif mode == 'practice':
                index = int(number)
                content = practice_content(self.assignments.state, course, assignment)
                if content is None or index > len(content[1]):
                    return self._lesson_unavailable()
                document = render_practice(*content, index)
            else:
                index = int(number)
                content = lesson_content(self.assignments.state, course, assignment, index)
                if content is None:
                    return self._lesson_unavailable()
                document = render_lesson(*content, index)
            self._scoped(authorization, touch_session=False).courses.get_course(course)
        except (PlatformNotFound, PlatformAccessDenied):
            return self._lesson_unavailable()
        except PlatformAPIError as exc:
            if exc.status not in (401, 403, 404):
                raise
            return self._lesson_unavailable(exc.status)
        return PlatformResponse(200, document, {'Content-Type': 'text/html; charset=utf-8'})

    @staticmethod
    def _background_read(path):
        if '/submissions/interrupted/requests/' in path:
            from .grading_recovery import RECEIPT_TOKEN
            return bool(re.fullmatch(r'/courses/[a-z0-9_-]{1,96}/instructor/submissions/interrupted/requests/'
                                     + RECEIPT_TOKEN + '/status', path))
        return (path in _OPERATIONS_READS or
                bool(re.fullmatch(r'/courses/[a-z0-9_-]{1,96}/instructor/(?:checks/[a-zA-Z0-9_-]+/status|drafts/creation-status|drafts/[a-zA-Z0-9_-]+/save-state|assignments/[A-Za-z0-9_-]{1,256}/opening|submissions/live|overview/live)', path)))

    @classmethod
    def _touch_on_open(cls, method, path):
        # The semester editor also re-fetches its whole page while preparing
        # assignments. It supports real POSTs, unlike the polling-only routes.
        return method == 'GET' and not cls._background_read(path) and not path.endswith('/instructor/assignments/semester')

    def _authenticated_request(self, method, path, form, cookies, origin, authorization):
        polling = self._background_read(path)
        if polling and method != 'GET':
            raise PlatformAPIError(405, 'method_not_allowed', '조회만 가능한 경로입니다.')
        source_read = (method == 'GET' and '/instructor/drafts/' in path
                       and ('/python-code/' in path or path.endswith('/student-preview')))
        session, cookie = self._session(cookies, required=method == "POST" or polling or source_read,
                                        touch=False)
        if polling:
            cookie = None  # Error pages must not refresh a background reader's cookie either.
        if method == "POST":
            if origin != self.web_url:
                raise PlatformAPIError(403, "instructor_origin", "교수자 웹 주소에서 다시 시도해 주세요.")
            supplied = _value(form, "csrf")
            if not hmac.compare_digest(supplied.encode('utf-8'), session["csrf"].encode('ascii')):
                raise PlatformAPIError(403, "instructor_csrf", "화면을 새로 열고 다시 시도해 주세요.")
            # A stale form from the previous occupant cannot extend a new
            # login. Only touch after checking the current Origin and CSRF.
            if getattr(self, 'browser_seat', None):
                session, cookie = self._session(cookies, required=True)
                self.browser_seat['remaining_seconds'] = session['remaining_seconds']
        elif method != "GET":
            raise PlatformAPIError(405, "method_not_allowed", "지원하지 않는 요청입니다.")
        course = None
        if polling and path.endswith('/overview/live'):
            # Keep polling failures in the JSON API, without rendering a list of courses.
            from .instructor_course_board import live
            key = _COURSE_PATH.fullmatch(path)[1]
            try:
                return live(self, self.courses.get_course(key), session, form,
                            lambda: self._scoped(authorization, touch_session=False).courses.get_course(key))
            except (PlatformNotFound, PlatformAccessDenied):
                raise PlatformAPIError(404, 'board_unavailable', '수업 현황판을 다시 열어 주세요.') from None
        try:
            match = _COURSE_PATH.fullmatch(path)
            if match:
                course = self.courses.get_course(match[1])
                response = self._course_request(method, course, match[2] or "", form, session, authorization)
            else:
                response = self._root_request(method, path, form, session, authorization=authorization)
            if isinstance(response, InstructorPageFragment):
                return self._page(response.title, response.body, course=course, cookie=cookie,
                                  status=response.status, current_path=path, current_query=form, styles=response.styles)
            if isinstance(response, (PlatformResponse, PlatformFileResponse)):
                if isinstance(response, PlatformResponse) and cookie and match and match[2] in {'submissions', 'classroom'}:
                    # Direct dashboard visits must establish the same signed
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
            if (method == 'POST' and isinstance(exc, RegistrationError) and exc.status == 409 and
                    course and path.endswith('/instructor/registrations/roster/confirm')):
                retry = self._base(course) + '/registrations#roster-management'
                return self._page('수강 명단 재검토', '<div role="alert" class="notice warning">' + _e(exc)
                                  + '</div><p>이번 요청은 반영되지 않았습니다. 최신 수강 명단을 확인하고 변경을 다시 검토하세요.</p>'
                                  + f'<a class="ui-action primary" href="{_e(retry)}">명단 다시 확인</a>',
                                  course=course, status=409, cookie=cookie, current_path=path, current_query=form)
            # Domain errors are intended to be operator-facing. Values are HTML escaped.
            if method == 'POST' and (self._inline_draft_save(path, form) or
                                     (path.endswith('/instructor/assignments/import') and form.get('inline_import') == 'yes') or
                                     (path.endswith('/instructor/drafts') and form.get('inline_create') == 'yes')):
                return PlatformResponse(409 if isinstance(exc, PlatformConflict) else 400,
                    {'ok': False, 'error': {'code': 'draft_conflict' if isinstance(exc, PlatformConflict) else 'draft_input',
                                          'message': str(exc)}})
            if method == 'POST':
                recovered = self._recover_form(path, course, form, session, authorization)
                if recovered:
                    title, body = recovered
                    notice = '<div class="notice error" role="alert"><h3>입력 내용을 확인해 주세요</h3>'
                    notice += _e(exc) + '</div><p>일반 입력은 아래에 유지했습니다. 비밀번호·파일은 다시 입력하거나 선택하세요.</p>'
                    if not isinstance(exc, PlatformConflict) and self._inline_draft_save(path, {'inline_save': 'yes'}):
                        notice = '<div data-draft-input-error>' + notice + '</div>'
                    if path.endswith('/assignments/semester') and form.get('term_stage') == 'validate':
                        notice = ('<div class="notice error" role="alert"><h3>이 요청에서 추가한 검증이 없습니다</h3>'
                                  + _e(exc) + '</div>')
                    elif path.endswith('/assignments/semester'):
                        notice = ('<div class="notice error" role="alert"><h3>새로 저장한 초안이 없습니다</h3>'
                                  + _e(exc) + '</div>')
                    elif isinstance(exc, PlatformConflict) and '/rubrics/' not in path:
                        notice += '<p class="hint">다른 탭의 변경을 덮어쓰지 않도록 이전 버전 번호를 유지했습니다. 입력을 따로 보관한 뒤 최신 화면을 다시 열어 확인하세요.</p>'
                    return self._page(title, notice + body, course=course, cookie=cookie,
                                      status=409 if isinstance(exc, PlatformConflict) else 400, current_path=path, current_query=form)
            return self._page("입력 확인이 필요합니다", '<div class="notice error" role="alert">' + _e(exc) +
                              '</div><p>이전 화면으로 돌아가 입력을 수정해 주세요. 저장된 자료는 유지됩니다.</p>',
                              course=course, status=409 if isinstance(exc, PlatformConflict) else 400, cookie=cookie, current_path=path, current_query=form)

    def _page(self, title, body, *, course=None, cookie=None, status=200, current_path='', current_query=None, styles=''):
        from .instructor_navigation import page_location, task_destination
        visible_courses = self.courses.list_courses()
        labels = course_location_labels(visible_courses)
        task = (current_query or {}).get('task') if current_path == '/instructor' and status == 200 else None
        nav, active = navigation(self, course, current_path, visible_courses, task)
        options = ['<option value="">수업 선택</option>']
        for item in visible_courses:
            key = item['course_key']
            selected = ' selected' if course and key == course['course_key'] else ''
            unavailable = active and not task_destination(self, item, active['id'])
            disabled = ' disabled' if unavailable else ''
            label = labels[key] + (' · 이 메뉴 사용 불가' if unavailable else '')
            options.append(f'<option value="{_e(key)}"{selected}{disabled}>{_e(label)}</option>')
        target = f'<input type="hidden" name="task" value="{active["id"]}">' if active else ''
        switch = ('<form method="get" action="/instructor/switch" class="course-switch">'
                  f'{target}<label for="course_key">교과목·분반 전환</label><div class="actions">'
                  f'<select id="course_key" name="course_key" required>{"".join(options)}</select>'
                  '<button>이동</button></div></form>') if visible_courses else ''
        # Cache-Control and Referrer-Policy belong to the HTTP security boundary;
        # framework-neutral responses must not override those protected headers.
        headers = {"Content-Type": "text/html; charset=utf-8"}
        if cookie:
            secure = "; Secure" if self.web_url.startswith("https://") else ""
            headers["Set-Cookie"] = f"{_COOKIE}={cookie}; Path=/; Max-Age=3600; HttpOnly; SameSite=Strict{secure}"
        account_hint = ('개인 교수자 계정으로 인증되었습니다. 공용 기기에서는 사용 후 로그아웃하세요. '
                        if self.principal else '공유 교수자 계정은 개인별 권한을 제공하지 않습니다. 공용 학생 PC에서 사용하지 마세요. ')
        runtime = getattr(self.assignments, 'grading_runtime', None)
        if runtime == 'pilot-local':
            account_hint += 'pilot-local 실행은 보안 격리가 아닙니다.'
        elif runtime in ('docker', 'podman'):
            account_hint += '웹 과제 검증과 채점은 ' + {'docker': 'Docker', 'podman': 'Podman'}[runtime] + ' 격리 환경을 사용합니다.'
        # Course grants do not hide a reader's own password, MFA or logout forms.
        read_only = bool(self.principal and self.principal.read_only and current_path != '/instructor/account')
        if 'data-testid="course-start"' in body or 'data-testid="course-lessons"' in body or current_path.endswith('/settings'):
            styles += COURSE_START_STYLE + PYTHON_READINESS_STYLE
        scripts = SCRIPT_TAG
        if 'data-testid="course-service-check"' in body:
            styles += SERVICE_CHECK_STYLE
        if '<div class="course-board" data-course-board' in body:
            from .instructor_course_board_browser import SCRIPT_TAG as COURSE_TAG, STYLE as COURSE_STYLE
            scripts = COURSE_TAG
            styles += COURSE_STYLE
        if '/instructor/submissions/interrupted' in current_path:
            from .instructor_recovery_browser import SCRIPT_TAG as RECOVERY_TAG, STYLE as RECOVERY_STYLE
            styles += RECOVERY_STYLE
            if 'data-recovery-progress=' in body or 'data-recovery-tools hidden' in body:
                scripts = RECOVERY_TAG + SCRIPT_TAG
        if current_path == '/instructor/operations':
            from .operations_live_view import STYLE as BOARD_STYLE
            styles += SEATS_STYLE + BOARD_STYLE
            scripts = OPERATIONS_TAG
        if not read_only and current_path.endswith('/assignments/import-term'):
            from .instructor_term_import import SCRIPT_TAG as TERM_TAG
            scripts = TERM_TAG + SCRIPT_TAG
        if not read_only and '<details data-case-batch hidden>' in body:
            styles += instructor_case_batch.STYLE
            scripts = instructor_case_batch.SCRIPT_TAG + SCRIPT_TAG
        if read_only:
            body = '<p class="notice">조회 전용 계정입니다. 변경·평가 저장·학생 IDE 요청은 담당 교수자에게 요청하세요.</p>' + body
        header = portal_header(self, current_path, switch, choosing=task is not None)
        notice = planned_check(instructor=True, show_plan=current_path == '/instructor/operations')
        breadcrumb, back = page_location(self, course, current_path, title, query=current_query,
                                         course_label=labels.get(course['course_key']) if course else None)
        document = ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>{_e(title)} · Autograde</title><style>{_STYLE}{THEME_CSS}{RESPONSIVE_CSS}{PORTAL_STYLE}{DESIGN_STYLE}{STUDENTS_STYLE}{ASSIGNMENT_STYLE}{MATERIAL_STYLE}{styles}{NAVIGATION_CSS}</style></head><body class="responsive-instructor{" readonly-view" if read_only else ""}"><a class="skip-link" href="#main-content">본문으로 건너뛰기</a>{header}'
                    f'<div class="shell">{nav}<main id="main-content" tabindex="-1" data-audience="instructor"><div class="page-heading">{back}<nav class="page-breadcrumb" aria-label="현재 위치">{breadcrumb}</nav><h2>{_e(title)}</h2></div>{notice}{body}'
                    '<p class="hint account-notice">' + account_hint + '</p></main></div>' + scripts + '</body></html>')
        return PlatformResponse(status, document, headers)

    @staticmethod
    def _base(course):
        return '/courses/' + quote(course["course_key"], safe="") + '/instructor'

    def _google_managed(self, course):
        if (self.google is None and self.plugins is None) or course['status'] == 'archived':
            return False
        if self.plugins is not None:
            # A disabled plugin must not turn a previously protected section
            # into a local-ID-only roster. Reading the status needs no DDL.
            return self.plugins.protected_course(course['course_key'])
        from .google_membership import GoogleMembership
        return GoogleMembership(self.students.state).uses_google(course['course_key'])

    @staticmethod
    def _inline_draft_save(path, form):
        return form.get('inline_save') == 'yes' and bool(re.fullmatch(
            r'/courses/[a-z0-9_-]+/instructor/drafts/[a-zA-Z0-9_-]+(?:/(?:uploads/(?:starter|solution|negative)|python-code/(?:starter|grading)|starter-template|grading-template))?', path))

    @staticmethod
    def _form(action, session, content, *, multipart=False, form_kind=None):
        enctype = 'enctype="multipart/form-data"' if multipart else ''
        guarded = bool(re.search(r'/instructor/(?:drafts(?:/[a-zA-Z0-9_-]+(?:/(?:uploads/(?:starter|solution|negative)|starter-template|grading-template))?)?|assignments/[a-zA-Z0-9_-]+/(?:extend|document|reuse)|rubrics/preview)$', action))
        guarded = guarded or form_kind in {'python-code', 'guidance', 'guidance-recovered', 'rubric', 'rubric-recovered',
                                           'student-deadline'}
        guarded = guarded or bool(re.search(r'/rubrics/versions/[^/]+/[0-9]+/submissions/bsub_[A-Za-z0-9_-]+$', action))
        guarded = guarded or bool(re.search(r'/instructor/exam-papers(?:/[A-Za-z0-9_-]+(?:/upload)?)?$', action))
        guarded = guarded or bool(re.search(r'/instructor/materials(?:/mat_[A-Za-z0-9_-]+(?:/(?:upload(?:-batch)?|revise))?)?$', action))
        guarded = guarded or bool(re.search(r'/instructor/content(?:/cc_[0-9a-f]{32}/(?:upload|metadata))?$', action))
        guarded = guarded or action.endswith(('/instructor/gradebook/import', '/instructor/assignments/import'))
        # A preset has no editable fields. It must not look like an unsaved form.
        if form_kind == 'workshop':
            guarded = False
        guard = 'data-dirty-guard' if guarded else ''
        if guarded and '/instructor/rubrics/' in action:
            limit = 128 if '/rubrics/preview/' in action else 64
            guard += f' data-max-form-kib="{limit}"'
            if '/submissions/' in action:
                form_kind = 'rubric-assessment'
        notice = '<p data-save-status role="status" aria-live="polite">각 영역의 저장 버튼을 눌러야 보존됩니다.</p>' if guarded else ''
        if form_kind == 'student-deadline':
            notice = ''
        if form_kind in {'rubric', 'rubric-recovered'}:
            notice = '<p data-save-status role="status" aria-live="polite">미리보기 후 등록하면 저장됩니다.</p>'
            if form_kind == 'rubric-recovered':
                guard += ' data-recovered'
        if form_kind in {'guidance', 'guidance-recovered'}:
            # Keep the exit guard. The generic "save" prompt is misleading for
            # a form with no draft action that publishes directly to a student.
            notice = ''
            if form_kind == 'guidance-recovered':
                guard += ' data-recovered'
        identity = f'data-form-kind="{_e(form_kind)}"' if form_kind else ''
        inline = 'data-inline-draft-save' if InstructorWeb._inline_draft_save(action, {'inline_save': 'yes'}) else ''
        if form_kind == 'term-import':
            identity = 'data-term-import'
        return (f'<form method="post" action="{_e(action)}" {enctype} {guard} {identity} {inline}>' + notice +
                f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">{content}</form>')

    @staticmethod
    def _redirect(path):
        return PlatformResponse(303, None, {"Location": path})

    def _root_request(self, method, path, form, session, *, authorization=None):
        if method == 'GET' and path == '/instructor/trial-kit':
            from .instructor_trial_pack import download
            return download(self, form)
        if path == '/instructor/admin/plugins' and self.plugins is not None:
            from .instructor_plugins_web import request
            return request(self, method, form, session,
                           reauthorize=lambda: self._scoped(authorization, touch_session=False))
        if path in {'/instructor/google', '/instructor/google/connect', '/instructor/google/import',
                    '/instructor/google/disconnect'}:
            from .google_classroom_web import instructor_request
            return instructor_request(self, method, path, form, session,
                                      reauthorize=lambda: self._scoped(authorization))
        if self.operations is not None:
            from . import operations_web
            if operations_web.matches(path):
                return operations_web.request(self, method, path, form, session)
        if method == 'GET' and path == '/instructor/switch':
            from .instructor_navigation import task_destination
            course = self.courses.get_course(_value(form, 'course_key'))
            target = task_destination(self, course, form.get('task', 'home'))
            if not target:
                raise PlatformNotFound()
            return self._redirect(target['href'])
        if method == 'GET' and path == '/instructor':
            return choose_course(self, form['task']) if 'task' in form else portal_home(self, form)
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
                if self.rubrics and re.fullmatch(r'rubrics/(?:preview|register)(?:/[A-Za-z0-9_.-]{1,96})?', route):
                    from .instructor_rubric import recover_editor
                    self.rubrics._writable(course)
                    return recover_editor(self, course, session, route, form)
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
                elif route == 'assignments/import':
                    target = route
                elif route == 'assignments/semester' and self.assignments and self.assignments.python_enabled:
                    from .instructor_semester_picker import recover
                    if (self.principal and self.principal.read_only) or course['status'] == 'archived':
                        return None
                    fields = (f'<input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">'
                              + _assignment_context_fields(form))
                    return recover(self, course, session, fields, form)
                elif route == 'drafts':
                    if 'preset' in form:
                        from .python_tariff import PRESET
                        if form.get('preset') != PRESET or not self.assignments.python_enabled:
                            return None
                        title, body = self._course_request('GET', course, 'assignments/new',
                                                           assignment_catalog_context(form), session, authorization)
                        restored = FormRecovery.restore(body, path, form, kind='tariff')
                        return (title, restored.replace('<details class="tariff-workshop">',
                                                        '<details class="tariff-workshop" open>', 1)) if restored else None
                    if (self.assignments.python_enabled and form.get('mode') == 'template'
                            and 'title' not in form and 'description' not in form):
                        # Fixed example buttons have no editable fields. Never
                        # copy their creation keys into the custom problem form.
                        return None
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
                elif re.fullmatch(r'assignments/[a-zA-Z0-9_-]+/(extend|hide|archive|delete|restore|reuse)', route):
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
                '교수자의 최종 평가·수료 판정이 아닙니다. 수령 시작 전, 비공개·비활성 과제와 비활성 수강은 제외합니다. '
                '미제출은 아직 접수본이 없다는 뜻이며 마감 위반 판정이 아닙니다.</div></details>')
        if code is None:
            body += (f'<div class="ui-toolbar"><p>교과목 {len(groups)}개 · 분반/수업 {len(courses)}개</p><div class="ui-actions">'
                     '<a class="ui-action" href="/instructor/admin">현황 새로고침</a>')
            if not self.principal or self.principal.role == 'admin':
                body += '<a class="ui-action primary" href="#course-registration">새 교과목 등록</a>'
                if self.plugins is not None:
                    body += '<a class="ui-action secondary" href="/instructor/admin/plugins">기관 플러그인 설정</a>'
            from .institution_plugins import enabled_plugins
            if enabled_plugins(self).classroom and not (self.principal and self.principal.read_only):
                body += '<a class="ui-action secondary" href="/instructor/google">Google Classroom 수업 연결</a>'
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
            label = f'{year}학년도 · {semesters.get(semester, semester)}' if year else '학기·분반 정보 미등록'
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
            body += '<section id="section-registration"><h3>이 교과목에 분반 추가</h3><p>학년도·학기·분반을 확인하세요. 학생과 과제는 다른 분반에서 자동 복사하지 않습니다.</p>'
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
        if route == 'settings/results-screen':
            from .instructor_results_settings import request
            return request(self, method, course, form, session, authorization)
        if route == 'semester-results' or route.startswith('semester-results/'):
            from .instructor_navigation import can_review_semester
            from .instructor_semester_web import request
            def reauthorize_semester():
                current = self._scoped(authorization)
                if not can_review_semester(current):
                    raise PlatformAccessDenied()
                return current.courses.get_course(key)
            return request(self, method, course, route, form, reauthorize=reauthorize_semester, session=session)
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
        key_to_add = None
        if method == 'POST' and route == 'students':
            # A single addition goes through the same course-scoped preview and
            # confirmation as a CSV. Never enroll a student or set a password here.
            from .student_registration import student_key
            if set(form) != {'csrf', 'student_key'}:
                raise ValueError('수강 명단에는 학번만 입력하세요.')
            key_to_add = student_key(form['student_key'])
            route = 'registrations/roster'
            form = {'csrf': form['csrf'], 'file': f'student_key\n{key_to_add}\n'.encode(), 'mode': 'add'}
        if route == 'registrations' or route.startswith('registrations/'):
            from .student_registration_web import instructor_request
            def authorize_registration():
                current = self._scoped(authorization)
                if method == 'POST' and current.principal and current.principal.read_only:
                    raise PlatformAccessDenied()
                return current.courses.get_course(key)

            def authorize_member_recovery():
                current = self._scoped(authorization)
                if current.principal and current.principal.role != 'admin':
                    raise PlatformAccessDenied('공통 회원 비밀번호 복구는 관리자에게 요청하세요.')
                return current.courses.get_course(key)
            result = instructor_request(self, method, course, route, form, session,
                                         reauthorize=authorize_registration,
                                         reauthorize_reset=authorize_member_recovery)
            if key_to_add:
                title, body = result
                return title, f'<p>추가 대상 학번 <strong>{key_to_add}</strong></p>' + body
            return result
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
            # Keep the canonical route for bookmarks, course switching and the
            # authenticated menu contract. Only carry a single assignment ID.
            if (form.keys() - {'assignment_id', 'legacy'} or ('legacy' in form and form['legacy'] != '1')
                    or ('assignment_id' in form and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', _value(form, 'assignment_id')))):
                raise ValueError('실습 교실의 분반과 과제를 다시 선택하세요.')
            if 'legacy' not in form and key in self.next_ui_policy():
                params = {'course_key': key}
                if 'assignment_id' in form:
                    params['assignment_id'] = form['assignment_id']
                return self._redirect('/app/classroom?' + urlencode(params))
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
        if self.submission_review and self.assignments is not None:
            from . import instructor_grading_recovery as recovery

            def reauthorize_recovery():
                current = self._scoped(authorization, touch_session=False)
                if self.principal and (not current.principal or
                                       self.principal.session_binding != current.principal.session_binding):
                    raise PlatformAccessDenied()
                return current

            interrupted = re.fullmatch(r'submissions/interrupted(?:/page/([1-9][0-9]{0,5}))?', route)
            if interrupted and method == 'GET':
                return recovery.interrupted_page(self, course, int(interrupted[1] or '1'), session)
            if route == 'submissions/interrupted' and method == 'POST':
                return recovery.request_batch(self, course, form, reauthorize=reauthorize_recovery)
            if method == 'GET' and route.startswith('submissions/interrupted/requests/'):
                from .grading_recovery import RECEIPT_TOKEN
                from .instructor_recovery_progress import render
                progress = re.fullmatch(r'submissions/interrupted/requests/(' + RECEIPT_TOKEN + r')(/status)?', route)
                if not progress or form:
                    raise PlatformNotFound('복구 요청을 확인할 수 없습니다.')
                return render(self, course, progress[1], status=bool(progress[2]))
            retry = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/retry', route)
            if retry and method == 'POST':
                return recovery.request_retry(self, course, retry[1], form, reauthorize=reauthorize_recovery)
        if (route == 'submissions/guidance-followup' and method == 'GET'
                and self.submission_review and self._guidance_state is not None):
            from .instructor_batch_guidance import resolve_followup
            from .instructor_guidance_followup import handle
            return handle(self, course, form, session=session,
                          batch=resolve_followup(self, course, form, session))
        if route == 'submissions/guidance-batch' and self.submission_review and self._guidance_state is not None:
            from .instructor_batch_guidance import handle
            return handle(self, course, method, form, session)
        guidance = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]{1,123})/guidance', route)
        if guidance and method == 'POST' and self.submission_review and self._guidance_state is not None:
            from .instructor_submission_guidance import publish
            return publish(self, course, guidance[1], form, session)
        review_options = {}
        if method == 'GET' and route.startswith('submissions/bsub_') and form:
            from .instructor_navigation import review_filters, review_suffix
            filters = review_filters(form)
            if filters != form:
                raise ValueError('제출 목록의 과제와 검색 조건을 다시 확인하세요.')
            review_options['review_query'] = review_suffix(filters)
        comparison = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/compare/(bsub_[A-Za-z0-9_-]+)(?:/files/([0-9]{1,5}))?', route)
        if comparison and method == 'GET' and self.submission_review:
            return self.submission_review(key, authorization, comparison[1], int(comparison[3]) if comparison[3] else None,
                                          compare_id=comparison[2], **review_options)
        history = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/history/([0-9]{1,6})', route)
        if history and method == 'GET' and self.submission_review:
            return self.submission_review(key, authorization, history[1], None, history_offset=int(history[2]), **review_options)
        review = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)(?:/files/([0-9]{1,5}))?', route)
        if review and method == 'GET' and self.submission_review:
            result = self.submission_review(key, authorization, review[1], int(review[2]) if review[2] else None, **review_options)
            if self._guidance_state is not None:
                from .instructor_submission_guidance import review_panel
                result = review_panel(self, course, review[1], session, result, filters=form)
            if self.assignments is not None and not review[2]:
                return recovery.review_panel(self, course, review[1], session, result)
            return result
        guidance_access = None
        if method == 'GET' and route in {'submissions', 'submissions/live'} and self.submission_review and self._guidance_state is not None:
            from .instructor_submission_guidance import can_write_guidance
            guidance_access = can_write_guidance(self, course)
        if route == 'submissions' and method == 'GET':
            from .instructor_navigation import can_view_student_results, results_url
            if 'case_filter' in form:
                from .instructor_case_insights import parse_case_filter
                selected_test = parse_case_filter(form['case_filter'], results=True)
                if not selected_test or not form.get('assignment_id'):
                    raise ValueError('과제와 테스트 항목을 다시 선택하세요.')
            destination = results_url(self, course, form)
            if destination.startswith('/app'):
                return self._redirect(destination)
            if form.get('status') == 'guidance_pending' and (guidance_access is None or not self.dashboard_service):
                raise ValueError('이 화면에서는 피드백 확인 대기 목록을 조회할 수 없습니다.')
            show_student_results = can_view_student_results(self, course)
            if 'case_filter' in form:
                from .instructor_results import case_review_page
                if not (self.dashboard_service or self.submissions) or self.assignments is None or self.assignments.state is None:
                    raise PlatformNotFound('제출 명단을 확인할 수 없습니다.')
                return case_review_page(self.assignments.state, key, base, form, selected_test,
                                        include_semester_student=show_student_results, can_write_guidance=guidance_access)
            if self.dashboard_service or self.submissions:
                if self.dashboard_service:
                    response = self.dashboard_service(key).instructor_dashboard_page(
                        authorization, portal=True, fragment=True, include_semester_student=show_student_results,
                        can_write_guidance=guidance_access)
                else:
                    response = self.submissions(key, authorization)
                if form.get('legacy') == '1':
                    from .instructor_results import legacy_results_links
                    if isinstance(response, (InstructorPageFragment, PlatformResponse)) and isinstance(response.body, str):
                        response = replace(response, body=legacy_results_links(response.body, base, form))
                    elif isinstance(response, tuple) and len(response) == 2:
                        response = (response[0], legacy_results_links(response[1], base, form))
                return response
            return '제출·채점 현황', '<p>현재 서버에서 제출 현황 연결이 제공되지 않습니다.</p>'
        if route == 'submissions/live' and method == 'GET' and self.dashboard_service:
            from .instructor_navigation import can_view_student_results
            return self.dashboard_service(key).instructor_dashboard_updates(
                authorization, portal=True, include_semester_student=can_view_student_results(self, course),
                can_write_guidance=guidance_access)
        if route == 'submissions/live' and method == 'GET' and self.submission_updates:
            return self.submission_updates(key, authorization)
        if route.startswith('students'):
            response = self._student_request(method, course, route, form, session)
            self._scoped(authorization).courses.get_course(key)
            return response
        reports = re.fullmatch(r'assignments/([A-Za-z0-9_-]+)/reports(?:/([1-9][0-9]{0,18})(?:/([0-9a-f]{40}))?)?', route)
        if (route == 'reports' or reports) and self.assignments is not None:
            from .instructor_reports import authorize, request
            def reauthorize_reports():
                current = self._scoped(authorization, touch_session=False)
                authorize(current, current.courses.get_course(key))
            return request(self, method, course, reports, form, session, reauthorize=reauthorize_reports)
        if route.startswith(('assignments', 'assignment-templates', 'grading-templates', 'drafts', 'checks')):
            if self.assignments is None:
                raise PlatformNotFound()
            personal = re.fullmatch(r'assignments/([A-Za-z0-9_-]{1,256})/student-deadlines', route)
            if personal:
                from .instructor_student_deadlines import request
                return request(self, method, course, personal[1], form, session, authorization)
            if route == 'assignments/from-course':
                from .instructor_assignment_transfer import handle
                return handle(self, method, course, form, session, authorization)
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
            if _value(form, 'status') != 'active':
                raise ValueError('수업 운영 상태를 확인하세요.')
            return instructor_course_opening.activate(self, course, form, session, authorization)
        if method == 'GET' and not route:
            if form.get('view') == 'board':
                from .instructor_course_board import page
                return page(self, course, session, form,
                            lambda: self._scoped(authorization, touch_session=False).courses.get_course(key))
            if form:
                raise PlatformAPIError(400, 'invalid_query', '수업 개요에서 다시 선택하세요.')
            return self._course_overview(course)
        if method != 'GET' or route != 'settings':
            raise PlatformNotFound()
        body = f'<p>수업 상태: <strong>{_e(_STATUS.get(course["status"], course["status"]))}</strong></p>'
        editable = not (self.principal and self.principal.read_only)
        if course['status'] != 'archived':
            body += f'<div class="actions"><a class="button" href="{base}/students">학생 명단 관리</a>'
            if self.assignments is not None:
                body += f'<a class="button" href="{base}/assignments">과제 등록·검증</a>'
            body += '</div>'
        body += '<section class="ui-panel" id="course-status"><h3>운영 상태</h3>'
        if course['status'] == 'preparation':
            if editable:
                body += instructor_course_opening.panel(self, course, session)
            else:
                body += '<p>준비 중인 분반입니다. 담당 교수자가 운영을 시작하면 학생이 참여할 수 있습니다.</p>'
        elif course['status'] == 'active':
            student_url = _e(self.web_url.rstrip('/') + '/app/student?' + urlencode({'course_key': key}))
            body += (f'<p>운영 중입니다. <a href="{base}">수업 개요</a>에서 수강 명단과 진행 과제를 확인하세요.</p>'
                     f'<p>학생 접속 <a href="{student_url}">{student_url}</a></p>')
        else:
            body += '<p>보관한 수업입니다. 학생이 새로 참여할 수 없습니다.</p>'
        body += '</section>'
        from .instructor_results_settings import panel
        body += panel(self, course, session)
        if course['status'] != 'archived' and editable:
            body += '<section><h3>수업 정보 수정</h3>' + self._form(base + '/update', session, self._course_fields(course) + _button('수업 정보 저장')) + '</section>'
        elif course['status'] == 'archived':
            body += '<p>보관된 수업입니다. 개인정보 파기 결과를 확인하세요. 파기한 학생 기록은 복원할 수 없습니다.</p>'
        body += '<section><h3>수업 보관</h3>'
        body += ('<p>수업 보관은 개인별 학생 기록 파기를 포함합니다. 교수자 공용 과제·자료와 허용된 집계 통계만 남깁니다. 진행 중 작업이 있으면 보관할 수 없습니다.</p>'
                 f'<a class="button" href="{base}/privacy-archive">수업 보관·파기 {"결과 확인" if course["status"] == "archived" else "범위 확인"}</a></section>')
        if not self.principal or self.principal.role == 'admin':
            body += ('<section><h3>교과목 영구 삭제</h3><p>수강·과제·제출·자료와 이 수업의 기록을 함께 삭제합니다. '
                     '보관을 거치지 않고 삭제 범위를 먼저 확인할 수 있습니다.</p>'
                     f'<a class="button" href="{base}/delete">삭제 범위 확인</a></section>')
        return '수업 설정', body

    def _course_overview(self, course):
        base = self._base(course)
        body = (f'<div class="ui-toolbar" data-testid="overview-section"><strong>{_e(course_location_label(course))}</strong>'
                f'<span>수업 상태: <strong>{_e(_STATUS.get(course["status"], course["status"]))}</strong></span>')
        if self.catalog and course['status'] == 'active':
            body += f'<a class="ui-action secondary" href="{base}?view=board">수업 현황판 열기</a>'
        body += '</div>'
        show_progress = self.assignments is not None and not (self.principal and self.principal.read_only)
        catalog = (self.catalog.course_overview(course['course_key'], include_progress=show_progress)
                   if self.catalog and course['status'] == 'active' else None)
        body += course_service_check(self, course)
        body += start_panel(self, course, catalog)
        if catalog and catalog['count']:
            body += open_lessons(base, catalog, _display_time(catalog['generated_at']),
                                 results=bool(self.dashboard_service or self.submissions))
        body += python_readiness(self, course, catalog)
        if course['status'] != 'preparation':
            body += course_summary(self, course)
        if self.submission_review and self.assignments is not None:
            from .instructor_grading_recovery import course_notice
            body += course_notice(self, course)
        body += '<div class="portal-section-heading"><h3>수업 업무</h3>'
        if course['status'] == 'active':
            body += f'<a href="/app/student?course_key={_e(course["course_key"])}">학생용 수업 화면</a>'
        body += '</div>' + course_workflows(self, course)
        if catalog and not catalog['count']:
            body += open_lessons(base, catalog, _display_time(catalog['generated_at']), results=False)
        return '수업 개요', body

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
        entry_detail = re.fullmatch(r'students/entry/([0-9]+)(?:/(status|name))?', route)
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
            detail = re.fullmatch(r'students/([^/]+)(?:/(status|name))?', route)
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
                self.students.set_active(key, student_key, _active_value(form), reason=reason)
                return self._redirect(base + '/students/entry/' + str(student['enrollment_id']))
            if method != 'GET' or action:
                raise PlatformNotFound()
            link = base + '/students/entry/' + str(student['enrollment_id'])
            from .instructor_students import access_status, student_result_targets
            from .student_registration import StudentRegistration
            from .institution_plugins import enabled_plugins
            snapshot = next((row for row in StudentRegistration(self.students.state).roster_overview(
                                 key, google_login=enabled_plugins(self).google_login)
                             if row['enrollment_id'] == student['enrollment_id']), None)
            if snapshot is None:
                raise PlatformNotFound()
            status = access_status(snapshot, course['status'])
            body = f'<p><a href="{base}/students">수강생 관리로 돌아가기</a></p>'
            body += f'<p>학번: {_e(student_key)} · 이름: {_e(student.get("name"))} · {"수강 중" if student["active"] else "비활성"}</p>'
            body += f'<p role="status"><strong>{_e(status["label"])}</strong> · {_e(status["reason"])}</p>'
            if course['status'] == 'archived':
                return '학생 상세', body + '<p>보관된 수업에서는 학생 정보를 변경할 수 없습니다.</p>'
            results = student_result_targets(self, course, [snapshot]).get(snapshot['student_id'])
            if results:
                body += (f'<div class="actions"><a class="ui-action secondary" href="{_e(results)}">'
                         '전체 과제 결과 보기</a><span class="ui-muted">과제별 점수와 제출물을 한 번에 받습니다.</span></div>')
            if self.principal and self.principal.role != 'admin':
                body += '<p class="notice">학생 이름은 여러 수업이 공유하는 정보입니다. 이름 변경은 관리자에게 요청하세요.</p>'
            else:
                body += '<section><h3>학생 이름 수정</h3><p>이름은 이 학생이 수강하는 다른 수업에도 표시되는 공통 정보입니다. 비밀번호와 학번은 변경하지 않습니다.</p>'
                name_fields = f'<input type="hidden" name="expected_name" value="{_e(student.get("name"))}">'
                name_fields += _field('name', '학생 이름', student.get('name'), extra='maxlength="100"')
                name_fields += _field('reason', '이름 수정 사유', required=True).replace('id="reason"', 'id="name_reason"').replace('for="reason"', 'for="name_reason"')
                body += self._form(link + '/name', session, name_fields + _checkbox('confirm', '다른 수업의 학생 이름에도 반영됨을 확인했습니다.') + _button('학생 이름 저장')) + '</section>'
            body += '<div class="notice warning">수강을 중지하면 이 수업의 웹·IDE 연결과 미사용 수령 코드가 만료됩니다. 다른 수업과 개인 비밀번호는 유지됩니다.</div>'
            body += '<section><h3>수강 상태 변경</h3>' + self._form(link + '/status', session, f'<input type="hidden" name="active" value="{"false" if student["active"] else "true"}">' +
                    _field('reason', '변경 사유', required=True).replace('id="reason"', 'id="status_reason"').replace('for="reason"', 'for="status_reason"') + _checkbox('confirm', '기존 인증은 복원되지 않음을 확인했습니다.') + _button('수강 비활성화' if student['active'] else '수강 재활성화', danger=student['active'])) + '</section>'
            return '학생 상세', body
        if method != 'GET' or route != 'students':
            raise PlatformNotFound()
        from .instructor_students import overview
        google_managed = self._google_managed(course)
        body = overview(self, course, form, google_managed=google_managed)
        if course['status'] == 'archived':
            return '수강생 관리', body + '<p>보관된 수업입니다. 수업 설정에서 개인별 기록 파기 결과를 확인하세요. 등록·수정은 차단됩니다.</p>'
        if not google_managed and not (self.principal and self.principal.read_only):
            body += '<section class="ui-panel"><h3>수강 명단에 한 명 추가</h3>'
            body += ('<p>학번을 미리 등록합니다. 수업 운영을 시작한 뒤 학생이 가입·수업 선택·본인 확인을 마치면 연결됩니다.</p>'
                     if course['status'] == 'preparation' else
                     '<p>학번을 추가한 뒤 학생이 회원가입과 수업 선택, 본인 확인을 완료하면 수강할 수 있습니다.</p>')
            body += self._form(base + '/students', session,
                _field('student_key', '학번', required=True, extra='inputmode="numeric" pattern="[0-9]{4,20}" maxlength="20"') +
                _button('학번 추가 미리보기')) + '</section>'
        body += f'<p class="roster-reset"><a href="{base}/students/reset-guide">학생 전체 초기화 절차 안내</a></p>'
        return '수강생 관리', body

    @staticmethod
    def _draft_fields(form):
        fields = {name: _value(form, name) for name in ('title', 'description', 'language', 'mode', 'platform', 'result_policy') if name in form}
        if 'description' in fields:
            # Browser form POSTs send CRLF, whereas textarea.value uses LF.
            fields['description'] = fields['description'].replace('\r\n', '\n').replace('\r', '\n')
            if len(fields['description']) > 20000:
                raise ValueError('문제 설명은 줄바꿈을 포함하여 20,000자 이내로 작성하세요.')
        for name in ('opens_at', 'due_at'):
            if name in form:
                fields[name] = _utc(_value(form, name))
        no_deadline = _value(form, 'no_deadline') == 'yes'
        if no_deadline and fields.get('due_at'):
            raise ValueError('제출 마감과 마감 없음을 동시에 선택할 수 없습니다. 둘 중 하나만 선택하세요.')
        if 'due_at' in form and not fields.get('due_at') and not no_deadline:
            raise ValueError('마감 시간을 입력하거나 시험용 마감 없음을 명시적으로 선택해 주세요.')
        if no_deadline:
            fields['due_at'] = None
        if 'negative_score' in form:
            fields['negative_score'] = float(_value(form, 'negative_score'))
        if 'tests_present' in form:
            tests = []
            for index in range(50):
                title = _value(form, f'test_{index}_title')
                # Native forms send CRLF while inline saves use textarea LF.
                # Keep lone CRs and ZIP inputs intact. Visibility must not
                # change the stdin bytes or the duplicate-case review.
                incoming = _value(form, f'test_{index}_input').replace('\r\n', '\n')
                outgoing = _value(form, f'test_{index}_output').replace('\r\n', '\n')
                weight = _value(form, f'test_{index}_weight')
                hint = _value(form, f'test_{index}_hint').replace('\r\n', '\n')
                evaluation = _value(form, f'test_{index}_evaluation').replace('\r\n', '\n')
                practice = _value(form, f'test_{index}_practice')
                if practice not in ('', 'yes'):
                    raise ValueError('제출 전 연습 예제 선택을 확인하세요.')
                if not any((title, incoming, outgoing, weight, hint, evaluation, practice)):
                    continue
                tests.append({'title': title or f'케이스 {index + 1}', 'input': incoming, 'output': outgoing,
                              'weight': float(weight), 'public': _value(form, f'test_{index}_public') == 'yes',
                              **({'practice': True} if practice else {}),
                              **({'hint': hint} if hint else {}),
                              **({'evaluation': evaluation} if evaluation else {})})
            fields['tests'] = tests
        return fields

    def _authoring_languages(self):
        return tuple(key for key in self.assignments.languages
                     if key != 'python' or self.assignments.python_enabled)

    def _disabled_language_message(self, language):
        if language == 'python' and self.assignments.grading_runtime == 'pilot-local':
            return _PYTHON_DISABLED
        return (f'현재 채점 환경에서는 {_LANGUAGE_LABELS[language]} 과제를 작성할 수 없습니다. '
                '해당 언어를 지원하는 채점 환경을 관리자에게 요청하세요.')

    def _faculty_editor(self, course, session, context, *, importing=False):
        if (not self.assignments.python_enabled or course['status'] == 'archived'
                or (self.principal and self.principal.read_only)):
            return ''
        from . import python_faculty_studio, python_lab_browser
        try:
            studio = python_faculty_studio.available(self.assignments)
        except (OSError, ValueError, python_lab_browser.LabUnavailable):
            studio = False
        base = self._base(course)
        action = '#assignment-archive' if importing else assignment_context_url(base + '/assignments/import', context)
        if studio:
            guide = ('<p><strong>모의 채점 편집기</strong>에서 정답·예시 오답·시작 코드를 실행하고 '
                     '배점을 확인하세요. <strong>3 채점 기준 → 여러 테스트 추가</strong>에서 입력을 한꺼번에 넣고 '
                     '정답 코드의 출력이 맞는지 확인할 수 있습니다. 학생에게는 <strong>학생용 연습 ZIP</strong>만 전달하세요.</p>'
                     '<p><strong>Python 과제 편집기</strong>는 코드 실행 없이 문제와 테스트를 편집하는 경량판입니다.</p>')
            buttons = ('<div class="ui-actions">'
                       '<button type="submit" name="studio" value="yes">모의 채점 편집기 받기</button>'
                       '<button type="submit" class="secondary">Python 과제 편집기 받기</button></div>')
        else:
            guide = '<p>이 편집기에서는 코드를 실행하지 않습니다. 포털에서 검증하세요.</p>'
            buttons = _button('Python 과제 편집기 받기')
        control = self._form(base + '/assignments/tools/python-editor', session,
                             _checkbox('private_copy', '정답이 포함된 파일을 교수자 전용 기기에 저장하겠습니다.')
                             + buttons, form_kind='faculty-editor')
        return ('<details class="faculty-editor" data-faculty-editor>'
                '<summary>오프라인에서 Python 과제 만들기</summary>'
                '<p id="offline-author" tabindex="-1">Chrome에서 편집기 파일을 열고 예제 12개 중 하나를 수정하거나 새 문제를 만드세요.</p>'
                + guide +
                '<p class="hint">화면 공유를 멈추고 사용하세요. 편집기와 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다. '
                '로그아웃해도 다운로드한 파일은 기기에 남습니다.</p>'
                + control + '<p>학생용 미리보기를 확인한 후 <strong>교수자용 ZIP 받기</strong>로 저장하고 '
                f'<a href="{_e(action)}">교수자용 ZIP 가져오기</a>를 선택하세요. '
                '저장 전 확인 → 비공개 초안 → 검증 → 공개 순으로 진행합니다.</p></details>')

    def _download_faculty_editor(self, method, course, form):
        from . import python_faculty, python_faculty_studio, python_lab_browser
        from .platform_service import PlatformBinaryResponse
        if (course['status'] == 'archived' or not self.assignments.python_enabled
                or (self.principal and self.principal.read_only)):
            raise PlatformAccessDenied()
        if method != 'POST':
            raise PlatformAPIError(405, 'method_not_allowed', '교수자 화면에서 편집기 받기를 선택하세요.')
        if set(form) not in ({'csrf', 'private_copy'}, {'csrf', 'private_copy', 'studio'}) or _value(form, 'private_copy') != 'yes':
            raise ValueError('교수자 전용 기기에 저장하는지 확인하세요.')
        studio = 'studio' in form
        if studio and _value(form, 'studio') != 'yes':
            raise ValueError('다운로드할 편집기를 다시 선택하세요.')
        try:
            if studio:
                if not python_faculty_studio.available(self.assignments):
                    raise python_lab_browser.LabUnavailable()
                page = python_faculty_studio.render(self.assignments, bulk=True)
                filename = 'MAKE-LESSON.html'
            else:
                page = python_faculty.render(review_points=True)
                filename = 'Autograde-Python-Editor.html'
        except (OSError, ValueError, KeyError, python_lab_browser.LabUnavailable):
            raise PlatformAPIError(503, 'editor_unavailable',
                                   '편집기를 준비할 수 없습니다. 운영자에게 설치 파일 점검을 요청하세요.') from None
        return PlatformBinaryResponse(200, page, {
            'Content-Type': 'application/octet-stream',
            'Content-Disposition': f'attachment; filename="{filename}"',
        })

    def _import_assignment(self, method, course, form, session):
        from .assignment_admin import MAX_ASSIGNMENT_ARCHIVE_BYTES
        from .assignment_import_help import HINTS, VISIT_ASSIGNMENT

        base = self._base(course)
        if course['status'] == 'archived' or (self.principal and self.principal.read_only):
            raise PlatformAccessDenied()
        if method == 'POST':
            if 'preview' in form:
                if form.get('preview') != 'yes' or set(form) != {'csrf', 'file', 'preview'}:
                    return PlatformResponse(400, {'message': '확인할 파일 하나를 다시 선택하세요.'})
                try:
                    preview = self.assignments.preview_assignment_archive(course['course_key'], form.get('file'))
                except ValueError as error:
                    return PlatformResponse(400, {'message': str(error)})
                language = _LANGUAGE_LABELS[preview.pop('language')]
                platform = preview.pop('platform')
                if platform == 'windows':
                    language += ' · Visual Studio'
                policy = {'immediate': '채점 즉시 점수와 피드백 공개', 'score_only': '채점 즉시 점수만 공개',
                          'after_deadline': '마감 이후 점수와 피드백 공개'}
                preview.update(language_label=language, policy_label=policy[preview.pop('result_policy')])
                return PlatformResponse(200, {'preview': preview})
            if 'inline_import' in form:
                if form['inline_import'] != 'yes':
                    raise ValueError('가져오기 화면에서 다시 시도하세요.')
                if not re.fullmatch(r'[0-9a-f]{64}', _value(form, 'review_sha256')):
                    raise ValueError('선택한 과제의 ‘저장 전 확인’을 다시 진행하세요.')
            creation_key = _value(form, 'creation_key')
            draft = self.assignments.import_assignment_archive(
                course['course_key'], form.get('file'), creation_key=creation_key, due_at=_new_deadline(form),
                review_sha256=form.get('review_sha256'))
            if 'inline_import' in form:
                return PlatformResponse(200, {'ok': True, 'course_key': course['course_key'],
                                              'creation_key': creation_key, 'draft_id': draft['draft_id']})
            return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
        fields = (f'<input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">'
                  + _assignment_context_fields(form)
                  + '<h4>1. 과제 한 개 선택</h4>'
                    '<label for="assignment-archive">교수자용 ZIP · 최대 25 MiB</label>'
                    f'<input id="assignment-archive" name="file" type="file" accept=".zip,application/zip" '
                    f'data-assignment-archive="{MAX_ASSIGNMENT_ARCHIVE_BYTES}" aria-describedby="import-source" required>'
                    '<p id="import-source" class="hint">편집기에서 저장한 교수자용 ZIP 또는 기존 과제의 ‘등록 자료 전체 ZIP’을 압축 그대로 선택하세요.</p>'
                  + ('<div class="import-origin"><strong>Python 편집기로 만든 과제</strong>'
                     '<p>‘교수자용 ZIP 받기’로 저장한 <code>Autograde-Instructor-Python.zip</code>을 선택하세요.</p>'
                     '<details class="import-guide"><summary>시연 자료에서 과제 파일 찾기</summary>'
                     '<ul><li><strong>자전거 수업 시연</strong>　시연 ZIP을 풀고 <code>MAKE-LESSON.html</code>에서 '
                     '모의 채점과 학생용 문제 확인을 마친 뒤 ‘교수자용 ZIP 받기’를 누르세요.</li>'
                     '<li><strong>이전 시연 자료</strong>　압축을 푼 폴더에 '
                     f'<code>{_e(VISIT_ASSIGNMENT)}</code>이 있다면 그 파일을 선택하세요.</li>'
                     '<li><strong>자전거 120점 예제</strong>　통합 실습 ZIP만 풀고 '
                     '<code>bicycle-120 → instructor-only</code> 폴더에서 과제 ZIP을 선택하세요.</li>'
                     '<li><strong>이전 수업</strong>　‘보관 전용’이라면 ‘가져오기용 ZIP 받기’를 확인하세요.</li></ul>'
                     '학생용 연습 파일과 시연 자료 전체는 올리지 마세요.</details></div>'
                     if self.assignments.python_enabled else '')
                  + f'<div data-import-check data-archive-hints="{_e(json.dumps(HINTS, ensure_ascii=False))}" hidden>'
                    '<h4>2. 과제명과 채점 기준 확인</h4>'
                    '<p class="hint">‘저장 전 확인’을 누르면 서버에서 배점과 공개 범위를 확인합니다. 초안 저장과 코드 실행은 이후 단계입니다.</p>'
                    '<button type="button" data-import-preview>저장 전 확인</button>'
                    '<p data-import-status role="status" aria-live="polite" tabindex="-1"></p>'
                    '<button type="button" class="secondary" data-import-recover hidden>저장 여부 확인</button>'
                    '<a class="ui-action" data-import-open target="_blank" rel="noopener noreferrer" hidden>저장된 초안 열기</a>'
                    '<div data-import-summary hidden></div><h4>3. 마감 설정과 비공개 저장</h4></div>'
                    '<div data-draft-schedule>'
                  + _field('due_at', '새 제출 마감 · 한국 시간', kind='datetime-local')
                  + '<label><input type="checkbox" name="no_deadline" value="yes"> 마감 없음</label>'
                    '<p class="hint">마감 후 결과 공개로 설정된 과제는 마감 시각이 필요합니다.</p></div>'
                  + _button('비공개 초안으로 가져오기'))
        from .instructor_assignment_transfer import source_tabs
        body = (source_tabs(base, form, active="file")
                + '<section class="assignment-import"><div class="import-target"><div>'
                f'<h3>{_e(course_location_label(course))}</h3>'
                '<p>문제와 채점 기준, 결과 공개 방식을 복사합니다. 기존 수업의 일정·학생·성적은 가져오지 않습니다.</p></div>'
                + (_term_import_link(base, form) if self.assignments.python_enabled else '')
                + '</div><p class="import-privacy"><strong>비공개 초안으로 저장</strong>　정답과 비공개 테스트가 포함된 파일입니다. '
                  '출처를 확인하고 등록하세요. 검증 후 직접 공개해야 학생에게 보입니다.</p>'
                + self._form(base + '/assignments/import', session, fields, multipart=True) + '</section>'
                + self._faculty_editor(course, session, form, importing=True))
        return '이전 과제 가져오기', body

    def _cafe_workshops(self, base, session, creation_fields):
        from .python_workshop import cafe_catalog
        try:
            entries = cafe_catalog()
        except ValueError:
            return ('<p id="campus-cafe" class="notice warning">캠퍼스 카페 자료를 불러오지 못했습니다. '
                    '다른 예제와 직접 작성은 사용할 수 있습니다. 관리자에게 서버 설치본 확인을 요청하세요.</p>')
        cards = []
        for i, row in enumerate(entries, 1):
            title = _e(row["title"].partition(" · ")[2])
            preset = _e(row["preset"])
            create = self._form(base + '/drafts', session, creation_fields() +
                                f'<input type="hidden" name="preset" value="{preset}">' +
                                _button(f'{i:02d} 초안 만들기'), form_kind='workshop')
            cards.append(
                f'<article data-cafe-preset="{preset}" aria-labelledby="cafe-title-{i}">'
                f'<span>{i:02d} · {_e(row["topic"])}</span>'
                f'<h4 id="cafe-title-{i}" aria-label="{_e(row["title"])}">{title}</h4>'
                f'<p>{_e(row["introduction"])}</p>'
                '<details><summary>공개 예제 보기</summary><div class="workshop-example">'
                f'<div><span>입력</span><pre><code>{_e(row["example_input"])}</code></pre></div>'
                f'<div><span>출력</span><pre><code>{_e(row["example_output"])}</code></pre></div></div>'
                f'</details>{create}</article>')
        return ('<section id="campus-cafe" aria-labelledby="cafe-heading" tabindex="-1">'
                '<h3 id="cafe-heading">캠퍼스 카페 실습 3회</h3>'
                '<p>원하는 문제 하나를 비공개 초안으로 시작하세요. 시작 코드와 채점 자료가 함께 들어갑니다.</p>'
                '<div class="cafe-grid">' + ''.join(cards) + '</div>'
                '<p>문제당 100점 · 공개 예제 2개와 비공개 테스트 3개로 채점합니다. '
                '함수나 예외 처리 구문 사용 여부는 제출 코드에서 확인하세요.</p></section>')

    def _tariff_workshop(self, base, session, creation_fields):
        from .python_tariff import FIELDS, PRESET

        inputs = ''.join(
            f'<label>{label}<input type="number" name="{name}" value="{value}" min="{low}" max="{high}" '
            f'required step="1" inputmode="numeric" aria-describedby="tariff-preview"></label>'
            for name, label, low, high, value in FIELDS)
        form = self._form(base + '/drafts', session, creation_fields() +
                          f'<input type="hidden" name="preset" value="{PRESET}">'
                          f'<div class="tariff-fields">{inputs}</div>'
                          '<p>최대 요금은 단위 요금의 4~12배로 정하세요. 공개 연습 3개와 비공개 테스트 2개는 각 20점입니다.</p>'
                          '<div id="tariff-preview" role="status" aria-live="polite" hidden></div>' +
                          _button('이 조건으로 초안 만들기') + self._creation_status(), form_kind='tariff')
        return ('<details class="tariff-workshop"><summary>자전거 요금 조건 바꾸기</summary>'
                '<p>기존 예제는 유지하고 문제 설명, 시작 코드, 정답·오답과 채점 기준을 새 초안에 담습니다.</p>'
                + form + '</details>')

    @staticmethod
    def _creation_status():
        return ('<p data-creation-message role="status" aria-live="polite"></p>'
                '<button type="button" data-creation-recover class="secondary" hidden>저장 상태 다시 확인</button>'
                '<a data-created-draft class="button secondary" target="_blank" rel="noopener noreferrer" hidden>'
                '저장된 초안 새 탭에서 열기</a>')

    def _workshop_bank(self, course, session, creation_fields, context=None):
        """Render only the instructor's public exercise summaries, never the private ZIPs."""
        from .python_workshop import QUICK_START, bicycle_preview, topic_catalog
        from .instructor_trial import render as trial_guide
        from .instructor_semester_picker import picker
        base = self._base(course)

        quick = self._form(base + '/drafts', session, creation_fields() +
                           f'<input type="hidden" name="preset" value="{QUICK_START}">' +
                           _button('덧셈 초안 만들기'), form_kind='workshop')
        def unavailable(label):
            return (f'<p class="notice warning">{label} 자료를 불러오지 못했습니다. 다른 예제나 직접 작성으로 시작하세요. '
                    '관리자에게 서버 설치 파일 확인을 요청하세요.</p>')

        featured = topics = ''
        entries = []
        try:
            entries.append(bicycle_preview())
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            featured = unavailable('자전거 시연')
        try:
            entries.extend(topic_catalog())
        except (OSError, ValueError):
            topics = unavailable('주제별 실습')
        try:
            semester = picker(self, course, session, creation_fields())
        except (OSError, ValueError):
            semester = unavailable('학기 실습')
        items = []
        for entry in entries:
            bicycle = entry['preset'] == 'python-bicycle'
            cta = '예제 초안 만들기' if bicycle else '이 실습으로 초안 만들기'
            create = self._form(base + '/drafts', session, creation_fields() +
                                f'<input type="hidden" name="preset" value="{_e(entry["preset"])}">' +
                                _button(cta), form_kind='workshop')
            if bicycle:
                examples = ''.join(
                    f'<div><dt>입력 <code>{_e(row["input"].strip())}</code></dt>'
                    f'<dd>출력 <code>{_e(row["output"].strip())}</code></dd></div>'
                    for row in entry["examples"])
                featured = (
                    '<article data-workshop="python-bicycle" aria-labelledby="bicycle-title">'
                    '<div><span class="lesson-kind">수업 시연 · 조건문과 정수 연산</span>'
                    f'<h4 id="bicycle-title">{_e(entry["title"])}</h4>'
                    '<p>30분까지 무료입니다. 31분에는 얼마일까요? 한 줄을 고친 뒤 재제출 점수를 비교해 보세요.</p>'
                    f'<small>공개 연습 {entry["practice_count"]}개 · 채점 테스트 {entry["test_count"]}개 · {entry["max_score"]:g}점</small></div>'
                    f'<div class="lesson-tools">{create}<details><summary>공개 예제 보기</summary>'
                    f'<dl class="lesson-examples">{examples}</dl></details></div></article>')
                continue
            label = f'{len(items) + 1:02d}'
            items.append(
                f'<details class="workshop-item" name="lesson" data-workshop="{_e(entry["preset"])}">'
                f'<summary><span class="workshop-no">{label}</span><strong>{_e(entry["title"])}</strong>'
                f'<span class="workshop-topic">{_e(entry["topic"])}</span></summary>'
                f'<div class="workshop-preview"><p>{_e(entry["introduction"])}</p><div class="workshop-example">'
                f'<div><span>예제 입력</span><pre><code>{_e(entry["example_input"])}</code></pre></div>'
                f'<div><span>예상 출력</span><pre><code>{_e(entry["example_output"])}</code></pre></div></div>'
                '<div class="workshop-action">'
                f'<p>제출 전 연습 {entry["practice_count"]}개 · 채점 테스트 {entry["test_count"]}개'
                f' · {entry["max_score"]:g}점</p>{create}</div></div></details>')
        examples = assignment_context_url(base + '/assignments/import-term', context) + '#examples'
        return ('<section class="assignment-workshop" aria-labelledby="workshop-heading">'
                '<h3 id="workshop-heading">Python 실습 선택</h3>'
                '<p>학생용 코드와 정답·오답, 채점 기준을 초안에 담습니다. 검증 후 직접 공개해야 학생에게 보입니다.</p>'
                '<div class="lesson-starts">'
                '<article data-python-quick-start aria-labelledby="addition-title"><div>'
                '<span class="lesson-kind">첫 과제 · 입력과 출력</span>'
                '<h4 id="addition-title">두 정수의 합</h4>'
                '<p>정수 두 개를 읽고 합을 출력합니다. 공개 연습 60점과 비공개 테스트 40점으로 부분 점수를 확인하세요.</p>'
                '<small>비공개 초안 · 테스트 2개 · 100점</small></div>'
                f'<div class="lesson-tools">{quick}{trial_guide(base)}</div></article>{featured}'
                '<article aria-labelledby="score-exercises"><div>'
                '<span class="lesson-kind">조건문과 반복문 · 1~3문제</span>'
                '<h4 id="score-exercises">퀴즈 점수 분석</h4>'
                '<p>기준 점수 이상 횟수, 최장 연속 통과, 상위 점수 평균을 연습합니다. 기준과 문제 수를 직접 고르세요.</p>'
                '<small>문제당 공개 예제 3개 · 비공개 테스트 2개 · 100점</small></div>'
                f'<div class="lesson-tools"><a class="button" data-score-catalog-link href="{_e(examples)}">'
                '문제와 조건 선택</a></div></article></div>'
                + self._tariff_workshop(base, session, creation_fields)
                + semester
                + '<h3 class="workshop-more">주제별 실습</h3>'
                + (topics or ''.join(items)) + self._cafe_workshops(base, session, creation_fields) + '</section>')

    def _new_assignment(self, course, form, session):
        base = self._base(course)
        if course['status'] == 'archived':
            return f'<div class="notice warning">보관된 수업에는 새 과제를 등록할 수 없습니다.</div><p><a href="{base}/assignments">과제 목록으로</a></p>'
        allowed = self._authoring_languages()
        if not allowed:
            return f'<p class="notice warning">{_e(_PYTHON_DISABLED)}</p><a href="{base}/assignments">과제 목록으로</a>'

        def creation_fields():
            return (f'<input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">'
                    + _assignment_context_fields(form))

        body = ''
        if not (self.principal and self.principal.read_only):
            link = assignment_context_url(base + '/assignments/import', form)
            body += '<div class="actions assignment-start">'
            if self.assignments.python_enabled:
                body += '<a class="button" href="#assignment-author">직접 작성하기</a>'
            body += f'<a class="button secondary" href="{_e(link)}">이전 과제 가져오기</a>'
            if self.assignments.python_enabled:
                body += _term_import_link(base, form, button=True)
                body += '<a class="button secondary" href="#offline-author">오프라인 편집기</a>'
            body += '</div>'
        choices = [('c', 'linux', 'C · Linux/macOS/WSL2'), ('cpp', 'linux', 'C++ · Linux/macOS/WSL2'),
                   ('c', 'windows', 'C · Visual Studio'), ('cpp', 'windows', 'C++ · Visual Studio')]
        if self.assignments.python_enabled:
            choices.append(('python', 'linux', 'Python 3.12 · 모든 OS'))
            if not (self.principal and self.principal.read_only):
                body += self._workshop_bank(course, session, creation_fields, form)
                body += self._faculty_editor(course, session, form)
        elif self.assignments.grading_runtime == 'pilot-local':
            body += f'<p class="notice">{_e(_PYTHON_DISABLED)}</p>'

        python_only = allowed == ('python',)
        python_enabled = 'python' in allowed
        heading = '과제 기본 정보'
        hint = 'Hello World는 채점 기준이 정해져 있습니다. 직접 만들기에서는 학생용 파일과 채점 자료를 초안에 등록할 수 있습니다.'
        if python_enabled:
            heading = 'Python 과제 직접 만들기' if python_only else '과제 직접 만들기'
            hint = ('제목과 문제 설명, 일정을 먼저 저장하세요. 다음 화면에서 테스트와 배점을 설정합니다. '
                    'Python은 학생용 코드와 정답·오답을 직접 작성하거나 ZIP으로 등록할 수 있습니다.')
            if not python_only:
                hint += ' C와 C++은 코드를 ZIP으로 등록하세요.'
        body += (f'<section class="assignment-create" id="assignment-author" tabindex="-1"><h3>{heading}</h3><p class="hint">{hint}</p>'
                 + self._form(base + '/drafts', session, creation_fields() + self._basic_draft_fields({}) +
                              _button('초안 저장 후 코드·테스트 작성' if python_enabled else '통합 과제·채점 작성 시작')
                              + self._creation_status()) + '</section>')
        if python_enabled and not (self.principal and self.principal.read_only):
            # Fixed tests cannot be replaced later. Never attach them to the
            # instructor's own problem statement, even without JavaScript.
            body += ('<details class="assignment-hello"><summary>환경 점검용 Hello World 과제</summary>'
                     '<p>입력 없이 한 줄을 출력하는 10점 과제입니다. 채점 기준은 고정됩니다. '
                     '위에 입력한 내용은 사용하지 않습니다. 별도 초안을 열고 공개 전에 마감을 확인하세요.</p>'
                     '<div class="actions">')
            for language, platform, label in choices:
                if language in allowed:
                    body += self._form(base + '/drafts', session, creation_fields() +
                        '<input type="hidden" name="mode" value="template">'
                        f'<input type="hidden" name="language" value="{language}">'
                        f'<input type="hidden" name="platform" value="{platform}">' +
                        _button('Hello World 초안 만들기' if python_only else label + ' 초안 만들기'), form_kind='workshop')
            body += '</div></details>'
        body += '<div class="assignment-templates">'
        for route, title, audience, hint in (
            ('assignment-templates', '과제 기본 템플릿', '학생용', '미완성 코드와 README를 담은 starter ZIP입니다. 초안에서는 문제 설명을 반영해 다시 받을 수 있습니다.'),
            ('grading-templates', '채점 기본 템플릿', '교수자 전용', '정답·오답 코드와 tests.json이 들어 있는 ZIP입니다. 학생에게 배포하지 마세요.'),
        ):
            body += (f'<section class="ui-panel"><h3>{title} <span class="ui-badge">{audience}</span></h3>'
                     f'<p class="hint">{hint}</p><div class="actions">')
            body += ''.join(
                f'<a class="button secondary" href="{base}/{route}/{language}/{platform}.zip" '
                f'aria-label="{label} {title} ZIP 다운로드">{label}</a>'
                for language, platform, label in choices if language in allowed)
            body += '</div></section>'
        return body + '</div>'

    def _assignment_request(self, method, course, route, form, session):
        base = self._base(course)
        key = course['course_key']
        if not self.assignments:
            return '과제 관리', '<p>현재 서버에서 과제 등록 기능을 사용할 수 없습니다.</p>'
        if method == 'GET' and route == 'assignments':
            return self._assignment_list(course, form, session)
        if route == 'assignments/semester':
            from . import instructor_semester_picker as picker
            return picker.create(self, course, form, session) if method == 'POST' else picker.result(self, course, form, session)
        if route == 'assignments/import':
            return self._import_assignment(method, course, form, session)
        if route == 'assignments/import-term' or route.startswith('assignments/import-term/receipts/'):
            from .instructor_term_import import handle
            return handle(self, method, course, route, form, session)
        if route == 'assignments/tools/python-editor':
            return self._download_faculty_editor(method, course, form)
        if method == 'POST' and route == 'assignments/bulk/preview':
            return self._assignment_bulk_preview(course, form, session)
        if method == 'POST' and route == 'assignments/bulk/apply':
            return self._assignment_bulk_apply(course, form, session)
        opening_match = re.fullmatch(r'assignments/([A-Za-z0-9_-]{1,256})/opening', route)
        if method == 'GET' and opening_match:
            if form:
                raise PlatformAPIError(400, 'invalid_query', '시작 확인에는 조회 조건을 사용하지 않습니다.')
            item = self.catalog.get_release(key, opening_match[1])
            return PlatformResponse(200, opening_status(self.assignments, course, item))
        browser_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]{1,256})/browser-setup', route)
        if method == 'POST' and browser_match:
            from .python_web_policy import change_reservation, enable_browser
            release_path = base + '/assignments/' + browser_match[1]
            target = assignment_context_url(release_path, form) + '#browser-setup'
            try:
                save = change_reservation if 'reservation' in form else enable_browser
                save(self.assignments, self.bundle_store, key, browser_match[1], form)
            except (ValueError, PlatformConflict) as exc:
                # Never reinstate stale revisions or pre-check the two confirmations.
                return self._page('브라우저 실습 설정을 확인하세요',
                                  f'<p class="notice error" role="alert">{_e(exc)}</p>'
                                  f'<a class="ui-action primary" href="{_e(target)}">현재 설정 다시 확인</a>',
                                  course=course, status=409 if isinstance(exc, PlatformConflict) else 400,
                                  current_path=release_path, current_query=form)
            return self._redirect(target)
        sharing_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]{1,256})/practice-sharing', route)
        if method == 'POST' and sharing_match:
            from .python_lab_sharing import change
            change(self.assignments, self.bundle_store, key, sharing_match[1], form)
            return self._redirect(assignment_context_url(base + '/assignments/' + sharing_match[1], form) + '#practice-sharing')
        submit_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]{1,256})/web-submission', route)
        if method == 'POST' and submit_match:
            from .python_web_policy import change
            change(self.assignments, key, submit_match[1], form)
            return self._redirect(assignment_context_url(base + '/assignments/' + submit_match[1], form) + '#web-submission')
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
            return '새 과제 준비', self._new_assignment(course, form, session)
        template_match = re.fullmatch(r'(assignment|grading)-templates/(c|cpp|python)/(linux|windows)\.zip', route)
        if method == 'GET' and template_match:
            kind, language, platform = template_match.groups()
            if language not in self._authoring_languages() or (language == 'python' and platform != 'linux'):
                raise PlatformNotFound()
            if kind == 'assignment':
                return self._template_download(self.assignments.default_starter_template(language, platform),
                                               f'autograde-starter-{language}-{platform}.zip')
            return self._template_download(self.assignments.default_grading_template(language, platform),
                                           f'autograde-grading-{language}-{platform}.zip')
        if method == 'GET' and route == 'drafts/creation-status':
            if self.principal and self.principal.read_only:
                raise PlatformAccessDenied()
            creation_key = _value(form, 'creation_key')
            draft_id = self.assignments.created_draft_id(key, creation_key)
            return PlatformResponse(200, {'ok': True, 'course_key': key, 'creation_key': creation_key,
                                          'draft_id': draft_id})
        if method == 'POST' and route == 'drafts':
            creation_key = _value(form, 'creation_key') or None
            inline = form.get('inline_create') == 'yes'
            if 'preset' in form:
                from .python_workshop import DRAFT_PRESETS
                from .python_tariff import FIELDS, PRESET
                if not self.assignments.python_enabled:
                    raise ValueError(self._disabled_language_message('python'))
                preset = _value(form, 'preset')
                extras = set(form) - {'csrf', 'creation_key', 'preset', 'q', 'visibility', 'page'}
                if inline and preset == PRESET:
                    extras.discard('inline_create')
                if preset == PRESET and creation_key and extras == {f[0] for f in FIELDS}:
                    tariff = {name: _value(form, name) for name, *_ in FIELDS}
                    draft = self.assignments.create_python_workshop(key, creation_key=creation_key, tariff=tariff)
                elif preset in DRAFT_PRESETS and creation_key and not extras:
                    draft = self.assignments.create_python_workshop(key, creation_key=creation_key, preset=preset)
                else:
                    raise ValueError('새 과제 준비 화면을 다시 열고 수업 예제를 선택하세요.')
            else:
                if inline and not creation_key:
                    raise ValueError('새 과제 준비 화면에서 다시 시도하세요.')
                fields = self._draft_fields(form)
                if self.assignments.python_enabled and ('title' in fields or 'description' in fields):
                    # An older open tab may still post the old template selector.
                    # Recover the text, but require an explicit save as a direct draft.
                    if fields.get('mode') == 'template':
                        raise ValueError('직접 작성한 문제에는 Hello World 고정 채점을 적용할 수 없습니다. '
                                         '아래 직접 만들기에서 입력 내용을 확인하고 초안을 저장하세요.')
                    fields.setdefault('mode', 'direct')
                draft = self.assignments.create_draft(key, creation_key=creation_key, **fields)
            if inline:
                return PlatformResponse(200, {'ok': True, 'course_key': key, 'creation_key': creation_key,
                                              'draft_id': draft['draft_id']})
            return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
        status_match = re.fullmatch(r'checks/([a-zA-Z0-9_-]+)/status', route)
        if method == 'GET' and status_match:
            job = self.assignments.get_check(key, status_match[1])
            draft = self.assignments.get_draft(key, job['draft_id'], review_delivery=False)
            # Read-only, scoped, and deliberately excludes private grading material.
            data = {field: job.get(field) for field in ('job_id', 'status', 'revision')}
            data['draft_revision'] = draft['revision']
            return PlatformResponse(200, data)
        check_match = re.fullmatch(r'checks/([a-zA-Z0-9_-]+)', route)
        if method == 'GET' and check_match:
            job = self.assignments.get_check(key, check_match[1])
            draft = self.assignments.get_draft(key, job['draft_id'])
            return self._draft_page(course, draft, session, job=job, context=assignment_catalog_context(form))
        release_match = re.fullmatch(r'assignments/([a-zA-Z0-9_-]+)/(copy|reuse|hide|extend|archive|delete|restore)', route)
        if method == 'POST' and release_match:
            assignment_id, action = release_match.groups()
            if _value(form, 'confirm') != 'yes':
                raise ValueError('공개 과제 변경 내용을 확인해 주세요.')
            if action == 'reuse':
                if set(form) - {'csrf', 'confirm', 'creation_key', 'due_at', 'no_deadline', 'q', 'visibility', 'page'}:
                    raise ValueError('원본 과제에서 다시 복사해 주세요.')
                draft = self.assignments.reuse_release(key, assignment_id, creation_key=_value(form, 'creation_key'),
                                                      due_at=_new_deadline(form))
                return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
            if action == 'copy':
                draft = self.assignments.copy_release(key, assignment_id)
                return self._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], form))
            if action == 'hide':
                self.assignments.hide_release(key, assignment_id)
            elif action == 'archive':
                from .instructor_student_deadlines import reviewed_archive
                revision = reviewed_archive(self, key, assignment_id, session, form)
                self.assignments.archive_release(key, assignment_id, extension_revision=revision)
                return self._redirect(assignment_context_url(base + '/assignments/' + assignment_id, form))
            elif action == 'delete':
                self.assignments.delete_release(key, assignment_id)
                return self._redirect(assignment_catalog_url(base, form))
            elif action == 'restore':
                self.assignments.restore_release(key, assignment_id)
                return self._redirect(assignment_context_url(base + '/assignments/' + assignment_id, form))
            else:
                if set(form) - {'csrf', 'confirm', 'due_at', 'reason', 'q', 'visibility', 'page'}:
                    raise ValueError('분반 전체 마감과 학생별 마감을 구분해 다시 확인하세요.')
                self.assignments.extend_deadline(key, assignment_id, _utc(_value(form, 'due_at')), _value(form, 'reason'))
            return self._redirect(assignment_catalog_url(base, form))
        preview = re.fullmatch(r'drafts/([a-zA-Z0-9_-]+)/student-preview', route)
        if method == 'GET' and preview:
            return student_preview(self, course, preview[1], form)
        draft_match = re.fullmatch(r'drafts/([a-zA-Z0-9_-]+)(?:/(uploads/(?:starter|solution|negative)|python-code/(?:starter|grading)|starter-template(?:\.zip)?|grading-template(?:\.zip)?|save-state|checks|publish|delete))?', route)
        if not draft_match:
            raise PlatformNotFound()
        draft_id, action = draft_match.groups()
        draft = self.assignments.get_draft(key, draft_id, review_delivery=method == 'GET' and action is None)
        if draft['language'] not in self._authoring_languages():
            if action in {'starter-template.zip', 'grading-template.zip'} or (action or '').startswith('python-code/'):
                raise PlatformNotFound()
            if method == 'POST':
                raise ValueError(self._disabled_language_message(draft['language']))
        if action and action.startswith('python-code/'):
            if self.principal and self.principal.read_only:
                raise PlatformAccessDenied()
            if not self.assignments.python_enabled:
                raise PlatformNotFound()
            section = action.split('/')[1]
            revision = int(_value(form, 'revision'))
            if method == 'GET':
                try:
                    sources = self.assignments.python_sources(key, draft_id, revision, section)
                except (ValueError, PlatformConflict) as exc:
                    return PlatformResponse(409 if isinstance(exc, PlatformConflict) else 400,
                        {'ok': False, 'error': {'code': 'editor_unavailable', 'message': str(exc)}})
                # The HTTP layer enforces no-store for all private responses.
                return PlatformResponse(200, {'ok': True, 'section': section, 'revision': revision, 'sources': sources})
            if method != 'POST' or not self._inline_draft_save(base + '/' + route, form):
                raise PlatformNotFound()
            if section == 'starter' and _value(form, 'starter_confirm') != 'yes':
                raise ValueError('학생용 코드에 정답과 비공개 입력이 없는지 확인하세요.')
            sources = {name: _value(form, name) for name in ('starter','solution','negative') if name in form}
            saved = self.assignments.save_python_sources(key, draft_id, revision, section, sources,
                                                         save_request=_value(form, 'save_request'))
            return self._draft_save_response(base, saved, revision, form, action)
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
            approval = _value(form, 'template_confirm')
            if approval not in ('yes', 'replace'):
                raise ValueError('학생용 기본 템플릿의 등록 또는 교체를 확인해 주세요.')
            saved = self.assignments.save_starter_template(key, draft_id, revision, save_request=save_request,
                                                           replace_existing=approval == 'replace')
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
            approval = _value(form, 'starter_confirm')
            if role == 'starter' and approval not in ('yes', 'replace'):
                raise ValueError('학생용 자료에 정답과 비공개 입력이 없는지 확인해 주세요.')
            saved = self.assignments.upload_zip(key, draft_id, revision, role, content, save_request=save_request,
                                                create_only=role == 'starter' and approval != 'replace')
            return self._draft_save_response(base, saved, revision, form, action)
        if action == 'checks':
            if _value(form, 'trusted_code') != 'yes':
                raise ValueError('서버에서 실행할 정답·오답 코드를 검토했는지 확인해 주세요.')
            self.assignments.queue_check(key, draft_id, revision, trusted_code_confirmed=True, refresh_preview=True)
            return self._redirect(assignment_context_url(base + '/drafts/' + draft_id, form))
        if action == 'publish':
            if _value(form, 'confirm') != 'yes':
                raise ValueError('현재 검증된 과제의 학생 공개를 승인해 주세요.')
            try:
                choice = prepare_publication(self, key, draft_id, revision, form)
                if choice is not None:
                    release = self.assignments.publish(key, draft_id, revision, browser=choice)
                    destination = base + '/assignments/' + quote(release.assignment_id, safe='')
                    return self._redirect(assignment_context_url(destination, form) + '#student-handoff')
            except (ValueError, PlatformConflict) as exc:
                target = base + '/drafts/' + draft_id
                return self._page('과제 공개 상태를 확인하세요',
                    f'<p class="notice error" role="alert">{_e(exc)}</p>'
                    '<p>이번 요청으로 과제와 실습 설정을 변경하지 않았습니다.</p>'
                    f'<a class="ui-action primary" href="{_e(assignment_context_url(target, form))}#draft-publish">'
                    '최신 과제와 제출 방식 확인</a>', course=course, current_path=target, current_query=form,
                    status=409 if isinstance(exc, PlatformConflict) else 400)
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
        grading_missing = [item for item in missing if item != self.assignments.starter_requirement(draft)]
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
                for name in ('title', 'input', 'output', 'weight', 'evaluation', 'hint', 'public', 'practice'):
                    values[f'test_{index}_{name}'] = test.get(name, False if name in ('public', 'practice') else '')
        review = case_review(draft)
        return PlatformResponse(200, {'ok': True, 'path': path, 'previous_revision': previous_revision,
            'revision': draft['revision'], 'title': draft['title'], 'language': draft['language'], 'updated_at': _display_time(draft.get('updated_at')),
            'language_label': _LANGUAGE_LABELS[draft['language']], 'source_filename': _source_filename(draft['language']),
            'has_grading_zip': not template and not grading_missing, 'missing_materials': missing,
            'deadline_warning': _draft_deadline_warning(draft),
            'values': values, 'tests_replaced': action == 'grading-template',
            'case_review': review, 'can_check': not missing and not (review and review['blocker']),
            'practice_preview': _practice_preview(draft),
            'summary': [(_display_time(draft.get('due_at')) + ' KST') if draft.get('due_at') else '마감 없음',
                material(('starter',)), material(('solution', 'negative')) + f' · {draft.get("max_score", 0):g}점 만점',
                '예제 테스트 준비됨' if template else f'{len(draft.get("tests") or [])}개 서버 등록됨', '자료 변경 · 재검증 필요'],
            'uploads': {role: {'files': item.get('files', []), 'size_bytes': item.get('size_bytes', 0)} for role, item in uploads.items()},
            'grading_status': ('정답 코드 등록됨 · 오답 코드 등록됨 · 테스트 ' + str(len(draft.get('tests') or [])) +
                f'개 · {draft.get("max_score", 0):g}점 만점 · 자료 저장 확인이며 검증 통과나 학생 공개를 뜻하지 않습니다.')
                if not grading_missing else '채점 자료 미등록 · ' + ', '.join(grading_missing)})

    @staticmethod
    def _template_download(template, filename):
        return PlatformFileResponse(200, template['path'], 'application/zip', {
            'Content-Disposition': f'attachment; filename="{filename}"',
            'ETag': f'"{template["sha256"]}"',
            'X-Autograde-SHA256': template['sha256'],
        })

    def _assignment_bulk_preview(self, course, form, session):
        """Review exact server-validated targets without changing their state."""
        from .instructor_student_deadlines import archive_check, extension_summary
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
        affected = sum('extensions' in item for item in preview['items'])
        ticket = sign_browser_value(self.secret, 'instructor-assignment-bulk', {
            'course': course['course_key'], 'action': action,
            'assignment_ids': preview['assignment_ids'], 'fingerprint': preview['fingerprint'],
            'sid': session['sid'],
        }, lifetime_seconds=600)
        base = self._base(course)
        body = f'<div class="notice warning"><strong>아직 변경하지 않았습니다.</strong> 선택한 {preview["count"]}개 과제의 일괄 {label} 내용을 확인하세요.</div>'
        if action == 'archive':
            body += '<p>학생의 새 수령·다운로드·제출을 중단합니다. 이미 보관된 과제는 그대로 유지합니다.</p>'
            if affected:
                body += (f'<p class="notice warning"><strong>과제 {affected}개에 개인 마감이 남아 있습니다.</strong> '
                         '연장을 유지하려면 목록으로 돌아가 해당 과제를 선택에서 제외하세요.</p>')
        else:
            body += '<p>보관된 과제를 일반 관리 목록에서 제외하고 휴지통으로 옮깁니다. 완료 후에는 삭제한 과제가 빠진 관리 목록으로 돌아갑니다. 휴지통에서 보관 상태로 복원할 수 있습니다.</p>'
        body += '<p>기존 제출 코드·점수·이력과 이미 접수된 채점 작업은 유지합니다. 공식 제출 파일을 영구 삭제하거나 압축하지 않습니다.</p>'
        if action == 'delete' and preview['has_python']:
            body += _PRACTICE_DELETE_WARNING
        rows = []
        for item in preview['items']:
            archived = not item['active'] and not item['ready']
            status = '보관됨' if archived else '보관 전'
            if 'extensions' in item:
                status = '<div class="notice warning">' + extension_summary(item['extensions']) + '</div>'
            rows.append((f'과제 {item["display_number"]:02d} · {_e(item["title"])}<div class="meta">{_e(due_label(item["due_at"]))}</div>',
                         status,
                         f'{_participant_counts(item)} · 접수 {item["submission_count"]}건'))
        body += result_table(('선택한 과제', '현재 상태', '학생 현황'), rows, f'일괄 {label} 대상 {preview["count"]}건')
        body += '<p class="hint">확인은 10분 동안 유효합니다. 과제 상태나 수락·제출 현황이 바뀌면 전체 처리를 중단하므로 목록에서 다시 확인하세요. 표시된 현황은 확인 시점 기준입니다.</p>'
        fields = f'<input type="hidden" name="ticket" value="{_e(ticket)}">'
        fields += _assignment_context_fields(context)
        if affected:
            fields += archive_check()
        fields += _checkbox('confirm', f'위 {preview["count"]}개 과제를 일괄 {label}하며 기존 제출 이력을 보존함을 확인했습니다.')
        fields += '<div class="actions">' + _button(f'일괄 {label} 실행', danger=True)
        fields += f'<a class="button secondary" href="{_e(assignment_catalog_url(base, context))}">취소 · 과제 목록으로</a></div>'
        return f'일괄 {label} 확인', body + self._form(base + '/assignments/bulk/apply', session, fields)

    def _assignment_bulk_apply(self, course, form, session):
        """Only the reviewed, signed selection may enter the atomic operation."""
        if set(form) - {'csrf', 'ticket', 'confirm', 'confirm_extensions', 'q', 'visibility', 'page'} or _value(form, 'confirm') != 'yes':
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
            reviewed.get('assignment_ids'), reviewed.get('fingerprint'),
            confirm_extensions=_value(form, 'confirm_extensions') == 'yes')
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
                                    page=int(_value(form, 'page', '1')), include_extensions=not read_only and not trash)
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
            body += '<div class="catalog-creation">'
            if self.assignments.python_enabled:
                body += f'<a class="ui-action" href="{_e(assignment_context_url(base + "/assignments/semester", context))}">Python 학기 일정</a>'
                body += _term_import_link(base, context)
            body += f'<a class="ui-action" href="{_e(assignment_context_url(base + "/assignments/import", context))}">이전 과제 가져오기</a>'
            body += f'<a class="ui-action primary" href="{_e(assignment_context_url(base + "/assignments/new", context))}">새 과제 등록</a>'
            body += '</div>'
        body += '</div>'
        if course['status'] != 'active':
            body += '<div class="notice warning">수업이 운영 상태가 아니므로 학생 접근은 차단됩니다. 아래 공개 상태는 과제 자체의 일정·상태입니다.</div>'
        body += ('<button type="button" hidden data-catalog-filters aria-controls="catalog-filters" '
                 f'aria-expanded="{str(filtered).lower()}" class="secondary">'
                 + ('휴지통 검색' if trash else '과제 검색·필터') + '</button>')
        body += f'<form method="get" action="{base}/assignments" id="catalog-filters" class="catalog-tools{" catalog-trash-tools" if trash else ""}" role="search" aria-label="과제 검색"><div class="catalog-search-field">'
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
        from . import assignment_delivery_review as delivery
        findings = {}
        reviewing = not trash and not read_only and _value(form, "review") == "delivery"
        if reviewing:
            findings = delivery.review_page(self.assignments, course['course_key'], catalog['items'])
            unavailable = sum(value == delivery.INCOMPLETE for value in findings.values())
            issues = sum(value not in (delivery.INCOMPLETE, delivery.CLEAR) for value in findings.values())
            body += ('<section class="ui-panel" id="delivery-review" aria-label="Python 배포 점검">'
                     '<div class="ui-toolbar"><h3>Python 배포 점검</h3>'
                     f'<a class="ui-action quiet" href="{_e(assignment_catalog_url(base, context))}">점검 닫기</a></div>'
                     f'<p role="status">현재 페이지에서 {len(findings)}개 점검 · 검토 필요 {issues}개 · 확인 불가 {unavailable}개</p>'
                     '<p class="meta">웹으로 등록한 Python 공개본의 최초 배포 자료와 최신 설명을 비교합니다. '
                     '예약·마감·숨김 과제도 포함합니다. 초안은 편집 화면에서 확인하세요. '
                     '검사로 찾기 어려운 풀이도 있으니 학생이 보는 문제를 직접 읽어 보세요.</p>')
            if issues or unavailable:
                body += ('<p class="notice warning">해당 과제명을 눌러 공개 범위와 등록 파일을 확인하세요. '
                         '점검만으로 학생 접근이 중단되지는 않습니다. 노출이 확인되면 수령을 중단하고 '
                         '기존 제출 기록을 보존한 채 수정본을 새로 검증하세요.</p>')
            body += '</section>'
        elif not read_only and not trash and any(delivery.eligible(item) for item in catalog['items']):
            review_url = base + '/assignments?' + urlencode(dict(context, review='delivery'))
            body += (f'<p><a class="ui-action secondary" href="{_e(review_url)}#delivery-review">'
                     'Python 배포 점검</a> <span class="meta">이 페이지의 과제에서 정답과 비공개 입력 노출을 확인합니다.</span></p>')
        rows = []
        selectable = 0
        checkable = [item['draft_id'] for item in catalog['items']
                     if item['visibility'] == 'draft' and item['check_status'] == 'succeeded'
                     and item['checked_revision'] == item['revision']]
        outdated = self.assignments.outdated_validations(course['course_key'], checkable) if checkable else set()
        submission_methods = python_submission_methods(self.assignments, course, catalog['items'])
        for item in catalog['items']:
            title_context = item['title_context']
            display_name = display_title(item['title'], title_context)
            detail_name = f' aria-label="{_e(display_name)}"' if title_context else ''
            target = base + ('/assignments/' + item['assignment_id'] if item['assignment_id'] else '/drafts/' + item['draft_id'])
            detail_target = assignment_context_url(target, context)
            download_target = assignment_context_url(target + '/downloads', context)
            check = _STATUS.get(item['check_status'], '검증 통과' if item['check_status'] == 'passed' else '검증 기록 없음')
            if item['origin'] == 'web' and item['checked_revision'] != item['revision']:
                check = '현재 버전 재검증 필요' if item['checked_revision'] is not None else '미검증'
            if item['draft_id'] in outdated:
                check = '채점 환경 변경 · 재검증 필요'
            origin = '웹 등록 · ' + _LANGUAGE_LABELS.get(item['language'], '언어 확인 필요') if item['origin'] == 'web' else 'CLI 등록'
            counts = (f'<span class="catalog-counts">{_participant_counts(item)}</span>'
                      f'<span class="meta">접수 {item["submission_count"]}건 (재제출 포함)</span>'
                      if item['assignment_id'] else '아직 비공개')
            links = []
            if has_results_view(item):
                query = urlencode({'assignment_id': item['assignment_id']})
                links.append(f'<a href="{base}/submissions?{_e(query)}" aria-label="제출 현황 보기 · {_e(display_name)} · 제출·미제출 명단">제출 현황 보기</a>')
            elif item['visibility'] == 'scheduled':
                counts += '<span class="meta">수령 시작 후 집계</span>'
            if (course['status'] == 'active' and item['visibility'] == 'open' and item['active'] and item['ready']
                    and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}', item['assignment_id'] or '')):
                from .instructor_course_board import url as board_url
                links.append(f'<a href="{board_url(base, item["assignment_id"])}" '
                             f'aria-label="{_e(display_name)} 수업 현황판">수업 현황판</a>')
            if can_share(course, item) or can_schedule_browser(course, item):
                links.append(f'<a href="{_e(detail_target)}#student-handoff" '
                             f'aria-label="수령 안내 · {_e(display_name)}">수령 안내</a>')
            if links:
                counts += '<div class="catalog-links">' + ''.join(links) + '</div>'
            methods = submission_methods.get(item['assignment_id'])
            browser_link = ''
            if methods:
                label = '실습 상태 확인' if read_only else '실습 설정'
                browser_link = (f'<a class="catalog-submission-method" data-testid="catalog-browser-setup" '
                                f'href="{_e(detail_target)}#browser-setup" aria-label="{_e(display_name)} · {methods} · {label}">'
                                f'<strong>{methods}</strong><span>{label} →</span></a>')
            selection = ''
            if not read_only and course['status'] != 'archived' and item['assignment_id'] and item['visibility'] != 'deleted':
                selectable += 1
                archived = 'true' if not item['active'] and not item['ready'] else 'false'
                selection = (f'<label class="assignment-selection"><input type="checkbox" name="selected_{_e(item["assignment_id"])}" '
                             f'value="yes" data-assignment-select data-archived="{archived}" '
                             f'aria-label="{_e(display_name)} 선택"></label>')
            tone = {'open': 'success', 'scheduled': 'info', 'closed': 'neutral', 'draft': 'neutral',
                    'inactive': 'neutral', 'deleted': 'neutral', 'hidden': 'warning'}[item['visibility']]
            finding = findings.get(item["assignment_id"])
            if finding:
                if finding == delivery.CLEAR:
                    browser_link += f'<p class="meta">{_e(finding)}</p>'
                else:
                    browser_link += f'<p class="notice warning">{_e(finding)}</p>'
            # Only the trash replaces the deadline column with deletion time.
            context_line = due_label(item['due_at']) if trash and title_context else ''
            context_html = f'<div class="meta catalog-identity">{_e(context_line)}</div>' if context_line else ''
            identity = (f'<div class="catalog-item">{selection}<div class="catalog-name">'
                        f'<a class="catalog-title" href="{_e(detail_target)}"{detail_name}>{_e(_catalog_title(item))}</a>'
                        f'{context_html}<div class="catalog-origin"><span>{_e(origin)}</span>'
                        f'<a href="{_e(download_target)}" aria-label="자료 다운로드 · {_e(display_name)} · 등록 파일·제출물 다운로드">자료 다운로드</a>'
                        '</div></div></div>')
            instant = _timestamp(item['deleted_at'] if trash else item['due_at'])
            when = (f'<time datetime="{_e(instant)}+09:00">{_e(instant.replace("T", " "))}</time>'
                    if instant else ('시각 미확인' if trash else '마감 없음'))
            if item.get('extensions'):
                from .instructor_student_deadlines import extension_summary, link
                when = ('분반 ' + when + '<div class="notice warning">' + extension_summary(item['extensions'])
                        + link(self, course, target, context) + '</div>')
            status_label = ('공개 · 분반 마감' if item['visibility'] == 'closed' and item.get('extensions')
                            else _VISIBILITY[item["visibility"]])
            rows.append((identity,
                         f'<span class="ui-badge" data-tone="{tone}">{_e(status_label)}</span><div class="meta">{_e(check)}</div>' + browser_link,
                         when, counts))
        headers = ('삭제된 과제', '상태', '삭제 시각 (KST)', '보존된 학생 이력') if trash else ('과제', '공개·검증', '마감 (KST)', '학생 현황')
        caption = f'삭제된 과제 {catalog["count"]}건' if trash else f'과제·초안 {catalog["count"]}건'
        table = result_table(headers, rows, caption) if rows else ''
        summary = f'<p class="catalog-result-count">{"검색 결과" if filtered else "총"} <strong>{catalog["count"]}개</strong></p>'
        if selectable:
            body += f'<form method="post" action="{base}/assignments/bulk/preview" data-assignment-bulk>'
            body += f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
            body += _assignment_context_fields(context if filtered or catalog['page'] > 1 else {})
            body += '<div class="catalog-batch"><div class="catalog-result-summary">' + summary
            body += ('<div class="assignment-selection-tools">'
                     '<label data-assignment-selection-control hidden><input type="checkbox" data-assignment-select-all> 이 페이지 전체 선택</label>'
                     '<span data-assignment-selection-status role="status" aria-live="polite" hidden>0개 선택됨</span></div></div>')
            body += ('<details class="assignment-bulk-panel" data-assignment-bulk-controls><summary>선택 과제 관리</summary>'
                     '<div class="assignment-bulk-toolbar" role="group" aria-label="선택 과제 작업">'
                     '<button type="submit" class="secondary" name="action" value="archive" data-assignment-bulk-action>보관 검토</button>'
                     '<button type="submit" class="assignment-delete-action" name="action" value="delete" data-assignment-bulk-action aria-describedby="assignment-selection-hint">삭제 검토</button>'
                     '<button type="button" class="secondary" data-assignment-clear hidden>선택 해제</button></div>'
                     '<p class="meta" id="assignment-selection-hint" data-assignment-selection-hint>삭제 전에는 보관이 필요합니다.</p>'
                     '<p class="meta">다음 확인 화면에서 대상을 검토한 뒤 최종 실행합니다.</p></details></div>')
            body += table + ('<details class="assignment-bulk-help"><summary>일괄 보관·삭제 안내</summary>'
                            '<p>현재 페이지에서 최대 20개를 선택할 수 있습니다. 검색·페이지 이동 시 선택은 초기화됩니다. 초안은 개별 관리하며, 삭제 전에는 보관이 필요합니다.</p>'
                            '<p>검토를 누르면 대상과 영향을 먼저 확인합니다. 확인 화면에서 최종 실행하기 전에는 학생의 과제에 변화가 없습니다.</p></details></form>')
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
                query = urlencode(dict(q=search, visibility=visibility, page=number,
                                       **({"review": "delivery"} if reviewing else {})))
                body += f' <a class="ui-action secondary" href="{base}/assignments?{_e(query)}" aria-label="과제 목록 {label} 페이지">{label}</a>'
        body += f'</nav><p class="meta">{_e(_display_time(catalog["generated_at"]))} KST 기준. 학생 수는 해당 공개본 전체 이력 기준이며 현재 수강 중인 인원과 다를 수 있습니다. 초안·공개본 버전을 최종 성적 의무 과제 수로 해석하지 마세요.</p>'
        if trash:
            body += '<details class="assignment-bulk-help"><summary>휴지통 이용 안내</summary><p>휴지통 · 삭제된 과제만 표시합니다. 이 과제들은 기본 관리 목록에서 이미 제외되었고 학생 접근은 중단되어 있습니다.</p>'
            body += '<p>과제를 열면 보존된 자료를 조회하거나 보관 상태로 복원할 수 있습니다. 복원해도 학생에게 자동 공개되지 않습니다.</p>'
            body += '<p>제출 코드·점수·이력은 보존합니다. 삭제된 Python 실습 임시본은 복원할 수 없습니다.</p></details>'
        else:
            body += '<details class="ui-panel"><summary>보관·삭제와 검증 상태 안내</summary><p>검증 통과와 학생 공개는 별개입니다. 삭제한 과제는 기본 관리 목록에서 제외되며 제출·점수·코드 이력은 보존합니다. 휴지통에서 조회하거나 보관 상태로 복원할 수 있습니다.</p></details>'
        return '과제 휴지통' if trash else '과제 관리', '<div class="assignment-catalog">' + body + '</div>'

    def _release_lifecycle(self, course, assignment_id, visibility, session, deleted_at=None, *, needs_archive=False,
                           context=None, python=False, impact=None):
        """Assignment deletion retains official evidence but removes private Python drafts."""
        path = self._base(course) + '/assignments/' + quote(assignment_id, safe='')
        context_fields = _assignment_context_fields(context)
        if visibility == 'deleted':
            body = '<section><h3>삭제된 과제</h3><p>일반 관리 목록에서 제외했습니다. 제출·점수·코드·감사 기록은 보존됩니다.</p>'
            if deleted_at:
                body += f'<p>삭제 시각: {_e(_display_time(deleted_at))} KST</p>'
            if course['status'] == 'archived':
                return body + '<p>보관된 수업에서는 조회만 가능합니다.</p></section>'
            body += '<p>복원하면 보관 목록으로 돌아갑니다. 학생 수령·다운로드·신규 제출은 계속 중단되며 자동으로 다시 공개하지 않습니다.</p>'
            return body + self._form(path + '/restore', session,
                context_fields + _checkbox('confirm', '학생에게 공개하지 않고 보관 상태로 복원합니다.') + _button('보관 상태로 복원')) + '</section>'
        if course['status'] == 'archived':
            return ''
        if visibility == 'inactive' and not needs_archive:
            return ('<section><h3>보관된 과제 삭제</h3><p>이 과제는 보관되어 학생 접근이 중단된 상태입니다. 삭제하면 휴지통으로 옮기고, 이 과제가 빠진 기본 관리 목록으로 돌아갑니다.</p>'
                '<p>제출·점수·코드·감사 기록과 이미 접수된 채점 작업은 유지합니다.</p>' +
                (_PRACTICE_DELETE_WARNING if python else '') +
                self._form(path + '/delete', session,
                    context_fields + _checkbox('confirm', '제출 이력은 보존하고 이 과제를 휴지통으로 옮깁니다.') + _button('과제 삭제', danger=True)) + '</section>')
        notice = ''
        if impact:
            from .instructor_student_deadlines import archive_fields, extension_summary
            notice = ('<div class="notice warning">' + extension_summary(impact) +
                      '<p>지금 보관하면 개인 마감 전에 제출이 중단됩니다. 연장을 유지하려면 보관을 미루세요.</p></div>')
            context_fields += archive_fields(self, course['course_key'], assignment_id, session, impact)
        return (notice + '<details><summary>과제 보관</summary><p>학생 수령·다운로드·신규 제출을 중단합니다. 기존 접수의 채점은 계속되며 제출·점수·코드·감사 기록은 삭제하지 않습니다.</p>'
            '<p>보관 완료 후 이 화면에서 과제를 휴지통으로 옮길 수 있습니다.</p>' +
            self._form(path + '/archive', session,
                context_fields + _checkbox('confirm', '이 과제를 보관하고 학생의 새 접근을 중단합니다.') + _button('과제 보관', danger=True)) + '</details>')

    def _browser_schedule(self, path, session, context, plan, opening, warning, opens_at):
        """This is a future permission, not a live student download or an immediate submission."""
        reserved = plan.practice or plan.web
        complete = plan.practice and plan.web and plan.ready
        title = '브라우저 실습 예약 완료' if complete else '실습 예약 점검 필요' if reserved else '브라우저 실습 예약'
        body = ('<section id="browser-setup" class="practice-launch" aria-labelledby="browser-setup-heading">'
                f'<div><h3 id="browser-setup-heading">{title}</h3>'
                f'<p><strong>{_e(opening)}부터</strong> 이 분반의 학생이 과제를 수령할 수 있습니다.</p>')
        if complete:
            body += ('<p>연습 ZIP과 웹 공식 제출이 시작 시각에 열립니다. 시작 전에는 두 권한을 함께 취소할 수 있습니다. '
                     '시작 후에는 각각 변경할 수 있습니다.</p>')
        elif reserved:
            practice = '예약 안 함' if not plan.practice else '예약됨' if plan.availability == 'available' else '점검 필요'
            submit = '예약 안 함' if not plan.web else '예약됨' if plan.eligible else '점검 필요'
            body += (f'<p>연습 ZIP · {practice} / 웹 공식 제출 · {submit}</p>'
                     '<p>두 권한이 모두 준비돼야 브라우저에서 실습할 수 있습니다. '
                     '예약을 취소한 뒤 다시 설정할 수 있습니다.</p>')
        else:
            body += ('<p>예약하지 않으면 학생은 IDE에서 제출합니다. 지정 좌석이나 IDE 전용 시험에는 예약하지 마세요.</p>')
        if not plan.eligible:
            body += '<p class="notice warning">Python 3.12 격리 채점 환경과 학생용 main.py를 확인하세요.</p>'
        if plan.availability != 'available':
            body += '<p class="notice warning">연습 파일을 준비할 수 없습니다. <a href="#offline-practice">원인 확인</a></p>'
        if warning:
            body += f'<p class="notice warning">{_e(warning)}</p>'
        body += ('<p><a class="ui-action secondary" href="#student-handoff">수업 공지 확인</a></p>'
                 + opening_panel(path, assignment_context_url(path, context), opens_at, plan.revision) + '</div>')
        if self.principal and self.principal.read_only:
            body += '<p class="hint">조회 전용입니다. 변경은 편집 권한이 있는 교수자에게 요청하세요.</p>'
        elif reserved or plan.ready:
            action = 'cancel' if reserved else 'schedule'
            body += (f'<form method="post" data-testid="browser-reservation" action="{_e(path)}/browser-setup">'
                     f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
                     f'<input type="hidden" name="reservation" value="{action}">'
                     f'<input type="hidden" name="schedule_revision" value="{plan.revision}">'
                     + _assignment_context_fields(context))
            if reserved:
                body += (_checkbox('confirm_cancel', '연습 ZIP과 웹 제출 예약을 취소합니다. 과제 공개 일정은 유지됩니다.')
                         + _button('실습 예약 취소', danger=True))
            else:
                body += (_checkbox('confirm_practice', '수령 시작부터 시작 코드와 공개 예제를 연습 ZIP으로 공유합니다.')
                         + _checkbox('confirm_web', '수령 시작부터 이 과제의 웹 제출을 성적에 반영합니다.')
                         + _button('브라우저 실습 예약'))
            body += '</form>'
        return body + '</section>'

    def _browser_setup(self, path, session, context, submission, revision, shared, availability, size_warning, policy):
        """Use the same release evidence as both independent permission controls."""
        if not submission:
            return ''
        web_revision, granted, eligible = submission
        available = availability == 'available'
        practice_on, web_on = shared and available, granted and eligible
        count = int(practice_on) + int(web_on)
        read_only = bool(self.principal and self.principal.read_only)
        ready = count == 2
        title = '브라우저 실습 권한' if size_warning else '브라우저 실습 준비 완료' if ready else '브라우저 실습 준비'
        practice_label = '배포 중' if practice_on else '배포 안 함' if available else '준비 필요'
        web_label = '허용 중' if web_on else '허용 안 함' if eligible else '준비 필요'
        anchor = 'practice-sharing' if available or shared else 'offline-practice'
        body = ('<section id="browser-setup" class="practice-launch" aria-labelledby="browser-setup-heading">'
                f'<div><h3 id="browser-setup-heading">{title} · {count}/2</h3>')
        if size_warning:
            body += (f'<p class="notice warning"><strong>시작 코드 수정 필요</strong> · {_e(size_warning)}</p>'
                     '<p>학생에게 코드를 줄이도록 안내하거나 시작 코드를 줄인 새 과제를 공개하세요. 연습 ZIP은 그대로 배포할 수 있습니다.</p>')
        if ready:
            if not size_warning:
                body += '<p>학생은 과제 링크에서 ‘브라우저에서 실습’을 선택해 작성·실행하고 공식 제출할 수 있습니다.</p>'
            body += '<p><a class="ui-action primary" href="#student-handoff">학생 수령 안내 확인</a></p>'
        elif not available or not eligible:
            body += '<p>준비가 필요한 항목에서 원인과 해결 방법을 확인하세요. 가능한 기능은 개별 설정할 수 있습니다.</p>'
        elif read_only:
            body += '<p>두 항목이 모두 필요합니다. 변경은 편집 권한이 있는 교수자에게 요청하세요.</p>'
        else:
            if not size_warning:
                body += '<p>두 항목을 모두 허용하면 학생이 IDE 설치 없이 작성·실행하고 공식 제출할 수 있습니다.</p>'
            body += '<p class="hint">지정 좌석이나 IDE에서만 제출해야 하는 시험에는 웹 제출을 허용하지 마세요.</p>'
        if available and eligible and not size_warning:
            body += practice_draft_notice(policy)
        body += ('<div class="actions" role="group" aria-label="개별 설정">'
                 f'<a class="ui-action secondary" href="#{anchor}">연습 ZIP · {practice_label}</a>'
                 f'<a class="ui-action secondary" href="#web-submission">웹 공식 제출 · {web_label}</a></div></div>')
        if available and eligible and not ready and not read_only:
            body += (f'<form method="post" data-testid="browser-setup" action="{_e(path)}/browser-setup">'
                     f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
                     f'<input type="hidden" name="practice_revision" value="{_e(revision)}">'
                     f'<input type="hidden" name="web_revision" value="{_e(web_revision)}">'
                     + _assignment_context_fields(context)
                     + _checkbox('confirm_practice', '시작 코드와 공개 예제를 연습 ZIP으로 공유합니다. 이미 받은 파일은 회수할 수 없습니다.')
                     + _checkbox('confirm_web', '이 과제의 웹 제출을 성적에 반영합니다.')
                     + _button('브라우저 실습 허용') + '</form>')
        return body + '</section>'

    def _practice_sharing(self, path, session, context, revision, granted, enabled):
        status = '배포 중' if enabled else '허용됨 · 현재 수령 불가' if granted else '배포 안 함'
        body = ('<section id="practice-sharing" class="practice-launch" aria-label="학생 포털 배포">'
                f'<div><h3>학생 포털 연습 ZIP · {status}</h3>'
                '<p>수령 기간에 이 분반의 수강생이 과제 링크에서 바로 받습니다. '
                '설명을 수정하면 다음 다운로드부터 반영됩니다. 이미 받은 파일은 회수할 수 없습니다.</p></div>')
        if not (self.principal and self.principal.read_only):
            action = 'off' if granted else 'on'
            button = '연습 ZIP 배포 중단' if granted else '학생 포털에 배포'
            body += (f'<form method="post" data-testid="practice-sharing" action="{_e(path)}/practice-sharing">'
                     f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
                     f'<input type="hidden" name="revision" value="{_e(revision)}">'
                     f'<input type="hidden" name="state" value="{action}">' + _assignment_context_fields(context))
            if not granted:
                body += _checkbox('confirm', '시작 코드와 공개 예제를 공유합니다.')
            body += _button(button) + '</form>'
        return body + '</section>'

    def _web_submission(self, path, session, context, revision, granted, eligible, *, policy):
        status = '허용 중' if granted and eligible else '허용됨 · 현재 제출 불가' if granted else '허용 안 함'
        body = ('<section id="web-submission" class="practice-launch" aria-label="웹 공식 제출">'
                f'<div><h3>웹 공식 제출 · {status}</h3>'
                '<p>이 분반의 학생이 ‘웹에서 공식 제출’로 Python 파일 한 개(.py, BOM 없는 UTF-8, 최대 32 KiB)를 '
                '제출할 수 있습니다. 서버는 답안을 main.py로 저장합니다. '
                'IDE 제출과 같은 기준으로 채점하고 제출 이력에 남깁니다. 연습 ZIP 배포는 별도입니다.</p>'
                '<p class="hint">학생 포털 연습 ZIP과 웹 공식 제출을 모두 허용하면 학생이 ‘브라우저에서 실습’으로 '
                '코드를 작성하고 공개 예제를 실행한 뒤 파일을 옮기지 않고 제출할 수 있습니다.</p>'
                '<p class="hint">웹 제출은 실습실 좌석이나 IDE 사용 여부를 확인하지 않습니다. 지정 좌석에서만 제출하는 시험에는 허용하지 마세요.</p>')
        if granted:
            body += '<p class="hint">허용을 중단해도 이미 접수된 제출물과 점수는 유지됩니다.</p>'
            if policy == 'immediate':
                body += ('<p class="hint">웹 제출을 중단하면 다시 허용해도 학생이 이전 임시본을 열 수 없습니다. '
                         '중단 전에 학생에게 main.py를 따로 저장하도록 안내하세요.</p>')
        if not eligible:
            body += '<p class="hint">제출 기간과 Python 3.12 격리 채점 환경, 학생용 main.py를 확인하세요.</p>'
        body += '</div>'
        if (eligible or granted) and not (self.principal and self.principal.read_only):
            action = 'off' if granted else 'on'
            body += (f'<form method="post" data-testid="web-submission" action="{_e(path)}/web-submission">'
                     f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
                     f'<input type="hidden" name="revision" value="{_e(revision)}">'
                     f'<input type="hidden" name="state" value="{action}">' + _assignment_context_fields(context))
            if not granted:
                body += _checkbox('confirm', '이 과제의 웹 제출을 성적에 반영합니다.')
            body += _button('웹 제출 중단' if granted else '웹 제출 허용') + '</form>'
        return body + '</section>'

    def _semester_return(self, course, item, context):
        """Return to this lesson even after validation, publication or a revision."""
        if (course['status'] == 'archived' or (self.principal and self.principal.read_only)
                or item['language'] != 'python' or not self.assignments.python_enabled
                or not item.get('draft_id') or item.get('visibility') == 'deleted'):
            return ''
        from .python_semester import STEPS, semester_members
        with self.assignments.state._connection() as connection:
            members = semester_members(connection, course['course_key'], draft_id=item['draft_id'])
            lesson = next((row['lesson'] for row in members if not row['removed']), None)
        if lesson not in STEPS:
            return ''
        target = assignment_context_url(self._base(course) + '/assignments/semester', context)
        return f'<a class="ui-action secondary" href="{_e(target)}#term-{_e(lesson[:2])}">Python 학기 일정</a>'

    def _release_detail(self, course, assignment_id, session, *, context=None):
        item = self.catalog.get_release(course['course_key'], assignment_id)
        base = self._base(course)
        list_url = assignment_catalog_url(base, context)
        release_path = base + '/assignments/' + quote(assignment_id, safe='')
        download_url = assignment_context_url(release_path + '/downloads', context)
        document_url = assignment_context_url(release_path + '/document', context)
        origin = '웹 등록 · ' + _LANGUAGE_LABELS.get(item['language'], '언어 확인 필요') if item['origin'] == 'web' else 'CLI 등록'
        impact = (self.assignments.archive_impact(course['course_key'], assignment_id)
                  if course['status'] != 'archived' and item['due_at'] and item['active'] and item['ready']
                  and not (self.principal and self.principal.read_only) else None)
        status_label = ('공개 · 분반 마감' if impact and item['visibility'] == 'closed' else _VISIBILITY[item['visibility']])
        body = f'<p><span class="status-badge" data-release-visibility>{_e(status_label)}</span> · {origin}</p>'
        deadline = _display_time(item['due_at']) + ' KST (UTC+09:00)' if item['due_at'] else '마감 없음'
        if impact:
            from .instructor_student_deadlines import extension_summary
            body += f'<p>분반 전체 마감 <strong>{_e(deadline)}</strong></p>' + extension_summary(impact)
        else:
            body += f'<p>마감: <strong>{_e(deadline)}</strong></p>'
        body += f'<p>{_participant_counts(item)} · 접수 {item["submission_count"]}건 (재제출 포함)</p>'
        insights_table = ''
        if (item['origin'] == 'web' and item['ready'] and item['active'] and item['submission_count']
                and course['status'] == 'active' and self.assignments.state is not None):
            from .instructor_case_insights import assignment_insight_panels
            overview, insights_table = assignment_insight_panels(
                self.assignments.state, course['course_key'], assignment_id,
                results_path=base + '/submissions' if self.dashboard_service or self.submissions else None)
            body += overview
        body += '<p class="hint">전체 제출은 웹과 IDE에서 제출한 학생을 중복 없이 셉니다. 웹 제출에는 IDE 수락이 필요 없습니다.</p><p class="hint">마감은 서버 접수 시각 기준입니다. 업로드 중 마감을 넘으면 새 제출은 거절될 수 있습니다.</p>'
        body += '<div class="actions">'
        body += self._semester_return(course, item, context)
        if item['due_at'] and item['visibility'] != 'deleted':
            from .instructor_student_deadlines import link
            body += link(self, course, release_path, context)
        if item['language'] == 'python' or item['origin'] == 'cli':
            from .instructor_reports import settings_link
            body += settings_link(self, course, assignment_id, release_path, context)
        if has_results_view(item):
            query = urlencode({'assignment_id': assignment_id})
            body += f'<a class="button" href="{base}/submissions?{_e(query)}">이 과제의 제출·미제출 명단</a>'
        elif item['visibility'] == 'scheduled':
            body += f'<p>수령 시작 {_e(_display_time(item["opens_at"]))} KST부터 제출 현황을 집계합니다.</p>'
            if can_schedule_browser(course, item):
                body += '<a class="ui-action secondary" href="#browser-setup">시작 여부·제출 현황 확인</a>'
        body += (f'<a class="button secondary" href="{_e(download_url)}">등록 파일·제출물 다운로드</a>'
                 f'<a class="button secondary" href="{base}/submissions">수업의 학생 제출·결과 확인</a></div>')
        if item['visibility'] != 'deleted':
            web_submission = None
            if (item['language'] == 'python' and item['origin'] == 'web'
                    and item['visibility'] in {'open', 'closed'} and course['status'] == 'active'):
                from .python_web_policy import status
                web_submission = status(self.assignments, course['course_key'], assignment_id)
            body += student_handoff(course, item, self.web_url, state=self.assignments.state,
                                    admin=self.assignments, store=self.bundle_store,
                                    web_enabled=bool(web_submission and web_submission[1] and web_submission[2]),
                                    setup_url='#browser-setup' if web_submission or can_schedule_browser(course, item) else None,
                                    read_only=bool(self.principal and self.principal.read_only),
                                    schedule_form=lambda plan, opening, warning: self._browser_schedule(
                                        release_path, session, context, plan, opening, warning, item['opens_at']),
                                    browser_setup=lambda revision, shared, availability, warning: self._browser_setup(
                                        release_path, session, context, web_submission, revision, shared, availability,
                                        warning, item.get('result_policy')),
                                    sharing_form=lambda revision, granted, enabled: self._practice_sharing(
                                        release_path, session, context, revision, granted, enabled))
            if web_submission and (item['visibility'] == 'open' or web_submission[1]):
                body += self._web_submission(release_path, session, context, *web_submission,
                                             policy=item.get('result_policy'))
        body += insights_table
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
            return _catalog_title(item), body + f'<p><a href="{_e(list_url)}">휴지통으로</a> · <a href="{base}/assignments">관리 목록으로</a></p>'
        if self.rubrics and course['status'] != 'archived' and not (self.principal and self.principal.read_only):
            body += f'<p><a href="{base}/rubrics/new/{_e(item["assignment_id"])}">루브릭 작성 (학생 점수 미연결)</a></p>'
        if item['draft_id']:
            draft = self.assignments.get_draft(course['course_key'], item['draft_id'])
            path = base + '/drafts/' + draft['draft_id']
            body += f'<p><a href="{_e(assignment_context_url(path, context))}">과제·채점 자료와 검증 결과 확인</a></p>'
            if course['status'] != 'archived':
                body += self._publish_section(course, draft, draft.get('latest_check') or {}, session, '', path,
                                              False, context=context, include_handoff=False, impact=impact)
        else:
            body += '<div class="notice">CLI 등록 공개본입니다. 현재 웹 과제 편집·복제·별도 설명 수정은 지원하지 않습니다. 기존 배포 자료는 유지됩니다. 등록 자료와 전체 일정 변경은 기존 CLI 절차를 사용하세요.</div>'
            body += self._release_lifecycle(course, assignment_id, item['visibility'], session, needs_archive=bool(item['ready']),
                                            context=context, python=item['environment_package'] == 'python-3.12', impact=impact)
        if course['status'] == 'archived':
            body += '<p>보관된 수업이므로 과제 변경은 차단됩니다.</p>'
        body += f'<p><a href="{_e(list_url)}">과제 목록으로</a></p>'
        return _catalog_title(item), body

    def _assignment_document_page(self, course, assignment_id, session, document, *, previous=None, context=None):
        """Public guidance is editable without replacing immutable grading evidence."""
        item = self.catalog.get_release(course['course_key'], assignment_id)
        release_path = self._base(course) + '/assignments/' + quote(assignment_id, safe='')
        path = release_path + '/document'
        body = f'<p><a href="{_e(assignment_context_url(release_path, context))}">과제 운영 화면으로</a> · {_e(_catalog_title(item))}</p>'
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
        body += f'<section><h3>현재 학생 안내문 · 버전 {_e(document["revision"])}</h3><p class="meta">마지막 변경: {_e(_display_time(document.get("updated_at")) or "최초 공개본")} KST · SHA-256: <code>{_e(document.get("sha256"))}</code></p>'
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
                (entry['revision'], (_display_time(entry.get('updated_at')) or '최초 공개본') + ' KST', entry.get('change_note') or '최초 안내문', entry['sha256'])) + '</tr>'
                for entry in history)
            body += '<div class="table-scroll"><table><thead><tr><th scope="col">버전</th><th scope="col">변경 시각</th><th scope="col">변경 사유</th><th scope="col">SHA-256</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
        else:
            body += '<p>아직 별도 수정 이력이 없습니다. 현재 내용은 최초 공개본의 안내문입니다.</p>'
        return '설명 수정·이력', body + '</section>'

    def _basic_draft_fields(self, draft):
        allowed = self._authoring_languages()
        python_only = allowed == ('python',)
        direct_creation = not draft and 'python' in allowed
        language = draft.get('language', 'python' if direct_creation else 'cpp' if 'cpp' in allowed else allowed[0])
        languages = [(key, _LANGUAGE_LABELS[key]) for key in allowed]
        controls = [] if draft or direct_creation else [
            _select('mode', '만드는 방법', [('template', 'Hello World 예제에서 만들기'), ('direct', '직접 만들기')], 'template')]
        controls.append(_select('language', '언어', languages, language))
        if direct_creation:
            controls[-1] += '<input type="hidden" name="mode" value="direct">'
        if python_only:
            # The grader stores Python as linux regardless of the student's OS.
            controls[-1] += '<input type="hidden" name="platform" value="linux">'
        else:
            platforms = [('linux', 'VS Code · Linux / WSL2 / macOS'), ('windows', 'Visual Studio · Windows')]
            controls.append(_select('platform', '학생 개발 환경', platforms, draft.get('platform', 'linux')))
        fields = f'<div data-language-settings data-saved-language="{_e(language)}">' + _grid(*controls)
        if self.assignments.python_enabled:
            fields += (f'<p class="hint" data-python-hint role="status" {"" if language == "python" else "hidden"}>'
                       'Windows, Linux, macOS에서 Autograde IDE에 내장된 Python 3.12를 사용합니다. '
                       '학생은 <code>main.py</code> 한 파일에 표준 입출력으로 답안을 작성합니다. '
                       '브라우저 실습을 제공하려면 공개 연습 예제를 선택하고 과제 공개 후 ‘브라우저 실습 설정’을 확인하세요.</p>')
            if not python_only:
                fields += '<noscript><p>Python은 학생 개발 환경 선택과 관계없이 모든 운영체제에서 같은 파일을 사용합니다.</p></noscript>'
        if draft.get('mode') == 'direct' and len(allowed) > 1:
            fields += ('<p class="notice warning" role="alert" data-language-warning>'
                       '언어를 변경해 저장하면 등록한 학생용 파일과 정답·오답 파일이 삭제됩니다. 테스트는 유지됩니다.</p>')
        fields += '</div>'
        title = '' if direct_creation else draft.get('title') or 'Hello World'
        fields += _field('title', '과제 제목', title, required=True, extra='maxlength="200"')
        description = '' if direct_creation else draft.get('description', '요구사항: Hello, World! 한 줄과 줄바꿈을 출력하세요.\n입력: 없음\n출력: Hello, World!')
        fields += _textarea('description', '문제 설명 (요구사항 / 입력 / 출력 / 예제 / 제출 파일)', description)
        fields += '<p id="problem-length" class="hint" data-problem-count>줄바꿈 포함 최대 20,000자</p>'
        if not python_only:
            fields += '<p class="hint">한 파일로 실행되는 표준 입출력 문제를 작성하세요. Windows 전용 API와 다중 파일 빌드는 지원하지 않습니다.</p>'
        fields += '<details open><summary>일정·결과 공개 정책을 미리 설정 (KST)</summary>' + self._schedule_fields(draft) + '</details>'
        return fields

    def _schedule_fields(self, draft):
        fields = _grid(_field('opens_at', '수령 시작 (KST · 비우면 즉시)', _timestamp(draft.get('opens_at')), kind='datetime-local'),
                       _field('due_at', '제출 마감 (KST)', _timestamp(draft.get('due_at')), kind='datetime-local'))
        checked = 'checked' if draft.get('draft_id') and not draft.get('due_at') else ''
        fields += f'<label><input type="checkbox" name="no_deadline" value="yes" {checked}> 마감 없음</label>'
        fields += '<p class="hint">마감 없이 공개하면 나중에 마감을 추가할 수 없습니다. 마감 이후 공개를 선택하려면 제출 마감을 입력하세요.</p>'
        fields += _select('result_policy', '채점 결과 공개 방식', [
            ('immediate', '채점 완료 즉시 점수와 피드백 공개'),
            ('score_only', '채점 완료 즉시 점수만 공개'),
            ('after_deadline', '마감 이후 점수와 피드백 공개')], draft.get('result_policy', 'immediate'))
        return '<div data-draft-schedule>' + fields + '</div>'

    def _python_editor(self, path, session, revision_field, section):
        # The first render carries no source code, including in the private editor.
        starter = section == 'starter'
        label = '학생용 코드' if starter else '정답·오답 코드'
        note = ('학생에게 전달할 미완성 코드를 작성하세요. 문제 설명은 배포 시 README.md에 반영됩니다.'
                if starter else '교수자 전용입니다. 화면 공유를 중지한 뒤 여세요. 두 파일은 함께 저장하며 테스트와 배점은 유지됩니다.')
        controls = revision_field + '<div class="python-code-columns">'
        roles = [('starter', '학생용', '학생이 직접 채울 부분은 주석으로 표시하세요.')] if starter else [
            ('solution', '정답', '모든 테스트를 통과하는 코드입니다.'),
            ('negative', '오답', '정상 실행되지만 일부 테스트가 실패해야 합니다. 아무것도 출력하지 않으려면 pass를 입력하세요.')]
        for role, title, hint in roles:
            controls += (f'<div><label for="code-{role}">{title} · main.py</label>'
                         f'<p class="hint" id="code-{role}-hint">{hint}</p>'
                         f'<textarea id="code-{role}" name="{role}" data-python-source="{role}" rows="8" '
                         f'aria-describedby="code-{role}-hint code-{role}-size" required autocomplete="off" '
                         'spellcheck="false" autocapitalize="none" autocorrect="off" wrap="off"></textarea>'
                         f'<span class="meta" id="code-{role}-size" data-code-size="{role}"></span></div>')
        controls += '</div>'
        if starter:
            controls += _checkbox('starter_confirm', '학생용 코드에 정답·비공개 입력이 없는지 확인했습니다.')
        controls += _button(label + ' 저장')
        return (f'<div data-python-editor="{section}" hidden><p>{note}</p>'
                f'<button type="button" class="secondary" data-open-code aria-controls="edit-{section}" aria-expanded="false">'
                f'{label} 직접 편집</button><span role="status" data-editor-message></span>'
                f'<div id="edit-{section}" hidden>'
                '<p class="hint">파일당 UTF-8 32 KiB까지 작성할 수 있습니다. ZIP에 들어 있던 다른 파일은 유지됩니다.</p>'
                + self._form(f'{path}/python-code/{section}', session, controls, form_kind='python-code') +
                '</div></div>')

    def _draft_page(self, course, draft, session, *, job=None, context=None):
        base = self._base(course)
        path = base + '/drafts/' + draft['draft_id']
        revision_field = f'<input type="hidden" name="revision" value="{draft["revision"]}">' + _assignment_context_fields(context)
        latest_job = draft.get('latest_check') or {}
        job = job or latest_job
        unavailable = draft['language'] not in self._authoring_languages()
        locked = (latest_job.get('status') in {'queued', 'running'} or bool(draft.get('published_assignment_id'))
                  or course['status'] == 'archived' or unavailable)
        review = None if locked else case_review(draft)
        disclosure = draft.get('disclosure_blocker')
        blocked = bool(disclosure or (review and review['blocker']))
        current_check = (not blocked and latest_job.get('status') == 'succeeded' and latest_job.get('revision') == draft['revision']
                         and not draft.get('validation_outdated'))
        filename = _source_filename(draft["language"])
        source = f'<code data-source-filename>{filename}</code>'
        body = '<div class="draft-overview">'
        body += f'<p><strong data-draft-title>{_e(draft["title"])}</strong> · 저장 버전 <span data-draft-revision>{draft["revision"]}</span> · <span data-draft-language>{_e(_LANGUAGE_LABELS[draft["language"]])}</span> · {source} · {"예제" if draft["mode"] == "template" else "직접 만들기"}</p>'
        body += f'<p class="meta">마지막 저장: <span data-draft-updated>{_e(_display_time(draft.get("updated_at")))}</span> KST · 각 영역의 저장 버튼을 누른 내용만 보존됩니다.</p>'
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
        body += '<div class="ui-actions">' + self._semester_return(course, draft, context)
        if (draft.get('published_assignment_id') and draft['language'] == 'python'
                and course['status'] == 'active' and draft.get('visibility') in {'open', 'scheduled'} and draft.get('release_ready')):
            setup_url = assignment_context_url(download_path, context) + '#browser-setup'
            label = '브라우저 실습 상태 확인' if self.principal and self.principal.read_only else '브라우저 실습 설정'
            body += f'<a class="ui-action primary" data-testid="browser-setup-link" href="{_e(setup_url)}">{label}</a>'
        if draft.get('published_assignment_id') and draft['language'] == 'python':
            from .instructor_reports import settings_link
            body += settings_link(self, course, draft['published_assignment_id'], download_path, context)
        body += f'<a class="ui-action secondary" href="{_e(download_url)}">등록 파일·제출물 다운로드</a><a class="ui-action quiet" href="{_e(draft_url)}" target="_blank" rel="noopener">서버에 저장된 초안을 새 탭에서 확인</a></div>'
        body += '<details><summary>작성·저장 안내</summary><p><strong>통합 과제·채점 작성</strong> · 각 영역의 저장 버튼으로 서버에 저장합니다. 저장 중에도 다른 영역의 입력과 파일 선택을 유지합니다. 저장 완료를 확인한 뒤 검증·공개를 진행하세요.</p></details></div>'
        uploads = {item['role']: item for item in draft.get('uploads', [])}
        template = draft['mode'] == 'template'
        missing_materials = self.assignments.missing_materials(draft, uploads)
        starter_requirement = self.assignments.starter_requirement(draft)
        material_status = lambda roles: ('예제 템플릿 준비됨' if template else
            '서버 등록 완료' if all(role in uploads for role in roles) else
            '미등록: ' + ', '.join({'starter': '학생 코드', 'solution': '정답', 'negative': '오답'}[role] for role in roles if role not in uploads))
        deadline = draft.get('release_due_at') if draft.get('published_assignment_id') else draft.get('due_at')
        verification = ('채점 환경 변경 · 재검증 필요' if draft.get('validation_outdated') else
                        '학생 공개 보류 · 자료 수정 필요' if blocked else
                        '현재 버전 검증 통과' if current_check else
                        '자료 변경 · 재검증 필요' if latest_job and latest_job.get('revision') != draft['revision'] else
                        _STATUS.get(latest_job.get('status'), '아직 검증하지 않음'))
        body += '<div class="draft-summary" aria-label="과제 준비 현황">' + ''.join(
            f'<p><strong>{_e(label)}</strong><span data-draft-summary-value>{_e(value)}</span></p>' for label, value in (
                ('제출 마감 (한국 시간)', (_display_time(deadline) + ' KST') if deadline else '마감 없음'),
                ('학생 배포 자료', material_status(('starter',))),
                ('교수자 채점 자료', material_status(('solution', 'negative')) + f' · {draft.get("max_score", 0):g}점 만점'),
                ('채점 테스트', '예제 테스트 준비됨' if template else f'{len(draft.get("tests") or [])}개 서버 등록됨'),
                ('검증 상태', verification))) + '</div>'
        body += '<ul class="draft-navigation" aria-label="작성 영역 바로가기">' + ''.join(
            f'<li><a href="#draft-{key}">{_e(label)}</a></li>' for key, label in (
                ('problem', '1. 문제·일정'), ('starter', '2. 학생 자료'), ('grading', '3. 채점 자료'),
                ('validation', '4. 검증'), ('publish', '5. 공개'))) + '</ul>'
        if not draft.get('published_assignment_id'):
            warning = _draft_deadline_warning(draft)
            body += (f'<div class="notice warning" data-draft-deadline-warning role="alert"'
                     f'{"" if warning else " hidden"}>{_e(warning)}</div>')
            body += '<div class="notice">등록 중인 과제는 학생에게 보이지 않습니다. 자료를 변경하면 다시 검증해야 합니다.</div>'
            if draft.get('validation_outdated') and not unavailable:
                body += ('<div class="notice warning">검증 후 서버의 채점 환경이 바뀌었습니다. '
                         '저장된 자료는 그대로 사용할 수 있습니다. '
                         '<a href="#draft-validation">현재 저장 버전 검증 시작</a>을 눌러 새 환경에서 다시 검증하세요.</div>')
            if draft.get('blocking_version'):
                body += ('<div class="notice warning">같은 과제의 다른 버전이 공개 중입니다. '
                         '<a href="#draft-publish">새 버전 공개 조건 확인</a></div>')
        elif draft.get('visibility') == 'deleted':
            body += '<div class="notice warning">삭제된 과제입니다. 아래 자료는 이력 확인용이며 변경할 수 없습니다. 공개본 운영 영역에서 보관 상태로 복원할 수 있습니다.</div>'
        else:
            document_path = base + '/assignments/' + quote(draft['published_assignment_id'], safe='') + '/document'
            body += f'<div class="notice">채점 자료와 최초 공개본은 덮어쓰지 않습니다. 오탈자·안내 보완은 <a href="{document_path}">설명 수정·이력</a>에서 기존 학생 이력을 유지한 채 처리하세요. 별도 과제 버전은 초안 복제, 일정 변경은 마감 연장을 사용합니다.</div>'
        if course['status'] == 'archived':
            body += '<div class="notice warning">보관된 수업입니다. 자료와 검증 이력을 조회할 수 있으며 편집·검증·공개는 차단됩니다.</div>'
        elif unavailable:
            message = self._disabled_language_message(draft['language'])
            body += f'<div class="notice warning">{_e(message)} 기존 자료와 검증 이력은 계속 확인할 수 있습니다.</div>'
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

        has_editor = (not template and not locked and self.assignments.python_enabled
                      and not (self.principal and self.principal.read_only))
        body += f'<section id="draft-starter"><h3>2. 학생 배포 자료</h3><p>학생에게 배포할 미완성 코드 {source}와 문제 설명을 준비하세요.</p>'
        if not template:
            body += (f'<a class="ui-action secondary" download data-registered-starter {"" if "starter" in uploads else "hidden"} '
                     f'href="{download_path}/downloads/starter.zip">등록한 학생용 ZIP 다운로드</a>')
        if has_editor:
            body += self._python_editor(path, session, revision_field, 'starter')
            body += '<details open data-zip-options><summary>학생용 ZIP으로 등록하거나 기본 템플릿 사용</summary>'
        if not unavailable:
            body += f'<p><a class="button secondary" href="{path}/starter-template.zip">현재 설정의 기본 starter ZIP 다운로드</a></p>'
            if not template:
                body += '<p class="hint">기본 템플릿에는 미완성 예제와 저장한 문제 설명이 들어 있습니다. 다운로드 후 수정하거나 서버에 바로 등록하세요.</p>'
        if draft['mode'] == 'direct' and not locked:
            body += (f'<p class="notice warning" data-starter-replacement role="status"{"" if "starter" in uploads else " hidden"}>'
                     '기본 템플릿이나 새 ZIP을 저장하면 기존 학생용 코드와 추가 문서가 모두 교체됩니다. '
                     '이전 파일이 필요하면 위의 ‘등록한 학생용 ZIP 다운로드’로 먼저 보관하세요.</p>')
            body += self._form(path + '/starter-template', session, revision_field +
                _starter_registration('starter' in uploads, template=True))
        body += self._upload_section(path, draft, 'starter', session, revision_field, locked)
        body += ('</details>' if has_editor else '') + '</section>'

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
                grading_missing = [label for label in missing_materials if label != starter_requirement]
                body += ('<div class="notice warning" data-grading-receipt role="status"><strong>채점 자료 등록 미완료</strong>'
                         f'<p>미등록: {_e(", ".join(grading_missing))}</p></div>')
            body += (f'<p class="hint" data-starter-needed {"hidden" if "starter" in uploads or locked else ""}>'
                     '<span data-python-validation ' + ('' if draft['language'] == 'python' else 'hidden') +
                     '>정답·오답을 저장해도 학생용 코드는 별도로 작성해야 합니다. '
                     '<a href="#draft-starter">2. 학생 배포 자료</a>에서 직접 편집하거나 ZIP을 등록하세요.</span>'
                     '<span data-zip-validation ' + ('hidden' if draft['language'] == 'python' else '') +
                     '>grading-private.zip은 정답·오답·테스트를 함께 저장하는 파일입니다. '
                     '학생용 starter.zip은 <a href="#draft-starter">2. 학생 배포 자료</a>에 별도로 등록하세요.</span></p>')
            body += (f'<a class="ui-action secondary" download data-registered-grading {"" if roles_ready and tests_count else "hidden"} '
                     f'href="{download_path}/downloads/grading.zip">등록한 채점 ZIP 다운로드</a>')
        body += '<p>자동채점은 입력에 대한 출력 결과를 확인합니다. 코드 가독성이나 설계 패턴의 역할 분리와 구조는 제출 코드를 열어 별도로 평가하세요.</p>'
        body += '<p class="hint">학생에게 실패 단계와 수정 가이드를 제공하며, 작성한 평가 요소는 통과·실패·미검사 모두에 표시합니다. 학생 공개 평가 요소와 수정 가이드에는 정답·비공개 입력을 적지 마세요. 원시 로그나 실행 출력은 학생에게 전송하지 않습니다.</p>'
        if has_editor:
            body += self._python_editor(path, session, revision_field, 'grading')
            body += '<details open data-zip-options><summary>채점 ZIP으로 등록하거나 기본 템플릿 사용</summary>'
        if not unavailable:
            body += f'<p><a class="button secondary" href="{path}/grading-template.zip">현재 설정의 채점 템플릿 ZIP 다운로드</a></p>'
            body += '<p class="hint">템플릿에는 Hello World 예시와 현재 테스트 설정이 들어 있습니다. 업로드한 정답·오답 코드의 백업이 아닙니다.</p>'
        if draft['mode'] == 'direct' and not locked:
            body += ('<div class="grading-package"><strong>채점 ZIP 구성</strong><ul>'
                     f'<li>정답 <code data-source-filename="solution/">solution/{filename}</code></li>'
                     f'<li>오답 <code data-source-filename="negative/">negative/{filename}</code></li>'
                     '<li>테스트와 오답 기대 점수 <code>tests.json</code></li></ul>'
                     '<p>상위 폴더 없이 압축하세요. <code>README.md</code>는 선택 사항입니다. ZIP은 5 MiB까지 등록할 수 있습니다.</p></div>')
            body += ('<p>파일 선택만으로 등록되지 않습니다. 아래 검토 확인란을 체크한 뒤 '
                     '<strong>채점 템플릿 한 번에 저장</strong>을 누르세요. 저장 후 위의 등록 상태와 테스트 개수를 확인하세요.</p>')
            fields = revision_field + _field('file', '수정한 채점 템플릿 ZIP', kind='file', required=True, extra='accept=".zip,application/zip"')
            fields += _checkbox('grading_confirm', 'solution, negative, tests.json을 검토했으며 기존 채점 자료를 교체합니다.')
            body += self._form(path + '/grading-template', session, fields + _button('채점 템플릿 한 번에 저장'), multipart=True)
            body += '<details><summary>정답·오답 ZIP을 각각 등록</summary>'
            for role in ('solution', 'negative'):
                body += self._upload_section(path, draft, role, session, revision_field, locked)
            body += '</details>' + ('</details>' if has_editor else '')
            body += '<details' + (' open' if not draft.get('tests') else '') + '><summary>테스트·배점 직접 편집</summary>' + self._test_case_editor(path, draft, session, revision_field) + '</details>'
        elif template and unavailable:
            body += '<p>예제 모드의 정답·오답·테스트와 점수는 고정되어 있습니다.</p>'
        elif template:
            body += '<p>예제 모드는 정답·오답·테스트와 점수가 고정되어 있으며 현재 설정의 채점 템플릿을 검토용으로 받을 수 있습니다.</p>'
        else:
            body += '<p>저장된 교수자 채점 자료입니다. 현재 편집이 잠겨 있으므로 업로드와 테스트 변경은 제공하지 않습니다.</p>'
            for role in ('solution', 'negative'):
                body += self._upload_section(path, draft, role, session, revision_field, locked)
            body += f'<p>저장된 테스트 {len(draft.get("tests") or [])}개 · {_e(draft.get("max_score"))}점 만점</p>'
        body += '</section>'

        body += '<section id="draft-validation"><h3>4. 서버 검증</h3><p data-draft-check-status role="status"></p>'
        if draft['mode'] == 'direct' and (self.assignments.python_enabled or draft['language'] == 'python'):
            body += _practice_notice(_practice_preview(draft))
            if not locked:
                body += _case_notice(review)
        if self.assignments.python_enabled and not unavailable:
            body += (f'<p class="hint" data-python-validation {"" if draft["language"] == "python" else "hidden"}>'
                     '격리된 Python 3.12 환경에서 <code>main.py</code>의 문법을 확인하고 실행합니다. '
                     '정답은 만점, 오답은 설정한 기대 점수를 받아야 통과합니다. '
                     '입력 안내 문구나 추가 공백도 출력에 포함되므로 마지막 줄바꿈까지 확인하세요.</p>')
        if missing_materials and not locked:
            body += ('<div class="notice warning" id="missing-validation-materials"><strong>검증 전에 등록할 자료</strong><ul>'
                     + ''.join(f'<li><a href="#draft-{"starter" if label == starter_requirement else "grading"}">{_e(label)}</a></li>'
                               for label in missing_materials)
                     + '</ul><p>파일을 선택한 상태와 서버에 저장된 상태는 다릅니다. 각 영역의 저장 버튼을 누른 뒤 다시 확인하세요.</p></div>')
        body += '<div data-saved-check>'
        if disclosure:
            body += ('<div class="notice warning" id="draft-disclosure-blocker" role="alert">'
                     '<strong>학생 공개와 미리보기를 보류했습니다.</strong>'
                     f'<p>{_e(disclosure)}</p><p>해당 내용을 수정해 저장하고 다시 검증하세요. '
                     '이전 검증 기록은 그대로 보관됩니다.</p></div>')
        if job.get('job_id') != latest_job.get('job_id'):
            body += f'<div class="notice warning">이전 검증 작업을 보고 있습니다. 공개 여부는 최신 작업으로 판단합니다. <a href="{_e(draft_url)}#draft-validation">최신 검증 확인</a></div>'
        if job:
            body += self._check_result(job, draft, path, context=context, editable=not locked)
        else:
            body += '<p>아직 서버 검증을 실행하지 않았습니다.</p>'
        refresh_feedback = not locked and current_check and needs_feedback_check(draft)
        if refresh_feedback:
            body += ('<p class="hint">이전 검증 기록에 학생용 피드백이 없습니다. '
                     '미리보기에서 실제 오답 결과를 확인하려면 현재 버전을 다시 검증하세요.</p>')
        body += '</div>'
        if not locked:
            check_button = _button('현재 저장 버전 검증 시작')
            if missing_materials:
                check_button = check_button.replace('<button ', '<button disabled aria-describedby="missing-validation-materials" ')
            elif disclosure:
                check_button = check_button.replace('<button ', '<button disabled aria-describedby="draft-disclosure-blocker" ')
            elif blocked:
                check_button = check_button.replace('<button ', '<button disabled aria-describedby="case-review-blocker" ')
            if current_check and not refresh_feedback:
                body += '<div data-recheck hidden>'
            body += self._form(path + '/checks', session, revision_field +
                _checkbox('trusted_code', '정답·오답 코드를 직접 검토했으며 서버 실행을 승인합니다.') +
                check_button)
            if current_check and not refresh_feedback:
                body += '</div>'
        body += '</section><div id="draft-publish"><h3>5. 학생 공개</h3>'
        body += self._publish_section(course, draft, latest_job, session, revision_field, path, current_check, context=context)
        body += '</div>'
        if not draft.get('published_assignment_id') and not locked and course['status'] != 'archived':
            body += '<details><summary>미공개 초안 삭제</summary><div class="notice warning">과제 목록에서 제거합니다. 검증·감사 기록은 운영 확인을 위해 보존되며 이 작업은 화면에서 복원할 수 없습니다.</div>'
            delete_revision = f'<input type="hidden" name="delete_revision" value="{draft["revision"]}">' + _assignment_context_fields(context)
            body += self._form(path + '/delete', session, delete_revision +
                _checkbox('confirm', '이 미공개 초안을 삭제합니다.') + _button('초안 삭제', danger=True)) + '</details>'
        body += f'<div class="actions"><a class="button secondary" href="{_e(assignment_catalog_url(base, context))}">과제 목록으로</a></div>'
        if not locked:
            body += '<p class="hint">각 영역의 저장 완료를 확인한 뒤 검증을 시작하세요. 브라우저를 닫으면 미저장 입력은 사라집니다. 파일은 선택만으로 저장되지 않습니다.</p>'
        return '과제·채점 통합 작성', body

    def _test_case_editor(self, path, draft, session, revision_field):
        body = '<section><h3 id="case-review-heading" tabindex="-1">표준 입출력 테스트</h3><p>CRLF/LF만 동등 취급하며 추가 공백·출력은 오답입니다. 1~50개 케이스, 배점 합계가 만점입니다. 웹 입력 요청은 64 KiB 이하로 작성하세요.</p>'
        body += '<p class="hint">학생 공개 평가 요소는 선택 입력(2048자 이하)입니다. 비공개 케이스도 통과·실패·미검사 모두에서 이 문구는 학생에게 공개되므로 평가할 개념과 요구사항만 적고 정답·비공개 입력·예상 출력은 넣지 마세요.</p>'
        body += '<p class="hint">학생용 수정 가이드는 선택 입력(2048자 이하)입니다. 비공개 케이스도 실패 시 이 문구는 학생에게 공개되므로 점검할 개념만 적고 정답·비공개 데이터는 넣지 마세요.</p>'
        fields = revision_field + '<input type="hidden" name="tests_present" value="yes">'
        python = draft['language'] == 'python' and draft['mode'] == 'direct'
        fields += '<div data-case-editor>'
        fields += instructor_case_batch.PANEL
        if self.assignments.python_enabled:
            fields += (f'<div class="notice" data-practice-guide data-practice-limit="{MAX_PRACTICE_EXAMPLES}" '
                       f'data-practice-bytes="{MAX_PRACTICE_IO_BYTES}"{"" if python else " hidden"}>'
                       '<strong>제출 전 연습 예제</strong><p>학생에게 공개할 테스트에서만 별도로 선택하세요. '
                       '과제를 받는 즉시 학생용 README와 IDE에 제목·입력·예상 출력이 보입니다. '
                       '선택하지 않은 테스트의 입출력은 연습 예제에 포함되지 않습니다.</p>'
                       f'<p>최대 {MAX_PRACTICE_EXAMPLES}개 · 입력과 예상 출력은 각각 UTF-8 {MAX_PRACTICE_IO_BYTES:,}바이트 이내입니다. '
                       '빈 값도 허용합니다. 줄바꿈은 LF를 사용하고 NUL 문자는 제거하세요.</p>'
                       '<strong data-practice-total role="status" aria-live="polite"></strong></div>')
        if self.assignments.python_enabled:
            fields += ('<div class="notice warning" data-case-repeat hidden>'
                       '<strong>같은 입력을 쓰는 케이스</strong>'
                       '<p class="hint">입력 중인 내용을 기준으로 비교합니다. 번호를 눌러 해당 케이스를 수정하세요.</p>'
                       '<div data-case-repeat-list></div></div>')
        fields += ('<p data-case-total role="status" aria-live="polite">저장 전 각 케이스의 배점을 확인하세요.</p>'
                   '<div class="case-tools" data-case-tools hidden>'
                   '<button type="button" data-case-save>테스트·배점 저장</button>'
                   '<button type="button" class="secondary" data-case-collapse>모두 접기</button>'
                   '<button type="button" class="secondary" data-case-expand>모두 펼치기</button>'
                   '<a href="#negative_score">오답 기대 점수로 이동</a></div><div data-case-list>')
        tests = draft.get('tests') or []
        for index in range(50):
            test = tests[index] if index < len(tests) else {}
            fields += f'<details data-case {"open" if index < max(1, len(tests)) else ""}><summary>케이스 {index + 1}{" · 등록됨" if test else " · 미입력"}</summary>'
            fields += _field(f'test_{index}_title', '케이스 제목', test.get('title')) + _textarea(f'test_{index}_input', '입력', test.get('input'))
            fields += _textarea(f'test_{index}_output', '예상 출력', test.get('output'))
            fields += ('<div class="output-ending" data-output-ending hidden><span class="hint"></span>'
                       '<button type="button" class="secondary" data-append-newline>마지막 줄바꿈 추가</button></div>')
            fields += _field(f'test_{index}_weight', '배점', test.get('weight'), kind='number', extra='min="0" step="any"')
            fields += _textarea(f'test_{index}_evaluation', '학생 공개 평가 요소 (선택 · 항상 공개)', test.get('evaluation'))
            fields += _textarea(f'test_{index}_hint', '학생용 수정 가이드 (선택 · 실패 시 공개)', test.get('hint'))
            checked = 'checked' if test.get('public') else ''
            fields += f'<label><input type="checkbox" name="test_{index}_public" value="yes" {checked}> 학생에게 이 케이스 공개</label>'
            if self.assignments.python_enabled:
                selected = python and test.get('public') is True and test.get('practice') is True
                attrs = f'name="test_{index}_practice"' if python else 'disabled'
                fields += (f'<label data-practice-option{"" if python else " hidden"}>'
                           f'<input type="checkbox" data-case-practice {attrs} value="yes"{" checked" if selected else ""}> '
                           '제출 전 연습 예제로 제공 · 제목·입력·예상 출력 공개</label>')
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
            limit = '' if role == 'starter' and self._authoring_languages() == ('python',) else '소스 1 MiB, '
            body += (f'<p>ZIP 최상위에 <code data-source-filename>{_source_filename(draft["language"])}</code> '
                     f'파일을 두세요. {limit}ZIP 5 MiB, 해제 후 20 MiB·1000개 이하입니다.</p>')
            if role == 'starter' and self.assignments.python_enabled:
                body += (f'<p class="hint" data-python-validation {"" if draft["language"] == "python" else "hidden"}>'
                         'Python 학생용 ZIP에는 UTF-8로 저장한 main.py 한 개(512 KiB 이하)와 문서(.md, .txt)만 넣으세요.</p>')
            file_field = _field('file', titles[role], kind='file', required=True, extra='accept=".zip,application/zip"')
            fields = revision_field + file_field.replace('id="file"', f'id="{role}_file"').replace('for="file"', f'for="{role}_file"')
            if role == 'starter':
                fields += _starter_registration(bool(upload), template=False)
            else:
                fields += _button('자료 등록')
            body += self._form(path + '/uploads/' + role, session, fields, multipart=True)
        return body + '</section>'

    def _check_result(self, job, draft, path, *, context=None, editable=False):
        status = job.get('status')
        outdated = draft.get('validation_outdated') and job.get('job_id') == draft['latest_check']['job_id']
        label = '이전 채점 환경의 검증 기록' if outdated else _STATUS.get(status, '아직 검증하지 않았습니다')
        body = '<section><h3>' + _e(label) + '</h3>'
        if not status:
            return body + '<p>아직 서버 검증을 실행하지 않았습니다.</p></section>'
        body += f'<p>작업 {_e(job.get("job_id"))} · 검증 버전 {_e(job.get("revision"))} / 현재 {_e(draft["revision"])}</p>'
        body += '<p class="hint">' + ' · '.join(label + ': ' + _e(_display_time(job.get(field)) or '아직 없음') + ' (KST)'
            for label, field in [('접수', 'created_at'), ('시작', 'started_at'), ('종료', 'completed_at')]) + '</p>'
        if status in {'queued', 'running'}:
            status_url = path.split('/drafts/')[0] + '/checks/' + quote(job['job_id'], safe='') + '/status'
            body += (f'<div data-check-poll="{_e(status_url)}" data-job-id="{_e(job["job_id"])}" data-revision="{_e(job["revision"])}">'
                     '<p data-check-message role="status" aria-live="polite">5초 간격 자동 확인을 준비합니다. 사용할 수 없으면 아래 새로고침을 누르세요.</p>'
                     '<p data-check-time class="hint">아직 자동 확인하지 않았습니다.</p>'
                     '<button type="button" class="secondary" data-check-toggle hidden>자동 확인 일시 중지</button></div>'
                     '<p>탭을 닫아도 서버 검증은 계속됩니다. 완료 시 결과 화면을 다시 불러오며 자동 공개하지 않습니다. 세부 실행 단계는 아직 보고되지 않았습니다.</p>')
        if outdated:
            body += '<p>아래 점수는 이전 환경에서 확인한 결과입니다. 아래 확인란을 선택한 뒤 다시 검증하세요.</p>'
        elif status == 'succeeded' and job.get('revision') == draft['revision']:
            body += '<p>등록한 정답·오답 예제의 검증을 통과했습니다.</p>'
            if draft.get('published_assignment_id'):
                body += f'<p>공개본 등록 완료 · 현재 {_e(_VISIBILITY.get(draft.get("visibility"), "상태 확인 필요"))}. 실제 수령 가능 여부는 수업 상태와 일정에 따라 달라집니다.</p>'
            elif not draft.get('disclosure_blocker') and not (case_review(draft) or {}).get('blocker'):
                body += '<p>아직 학생에게 공개되지 않았습니다. 아래 학생 공개 영역에서 별도로 승인하세요.</p>'
        if job.get('revision') != draft['revision']:
            body += '<div class="notice warning">이 결과는 이전 자료의 결과입니다. 현재 자료를 다시 검증해야 합니다.</div>'
        details = job.get('details') or {}
        if details.get('cases'):
            body += '<table><thead><tr><th>검증 항목</th><th>기대 점수</th><th>실제 점수</th><th>결과</th></tr></thead><tbody>' + ''.join(
                '<tr>' + ''.join(f'<td>{_e(v)}</td>' for v in ({'solution': '정답', 'negative': '오답'}.get(case.get('case'), case.get('case')), case.get('expected_score'), case.get('score'), '통과' if case.get('passed') else '수정 필요')) + '</tr>' for case in details['cases']) + '</tbody></table>'
        if editable and status == 'succeeded':
            body += validated_examples(draft, job)
        if status in {'failed', 'interrupted'}:
            python_failures = {'python_runtime_error': '실행 중 오류가 발생했습니다',
                               'python_time_limit': '실행 시간 제한을 초과했습니다',
                               'python_output_limit': '출력량 제한을 초과했습니다'}
            for case in details.get('cases', ()):
                role = '오답' if case.get('case') == 'negative' else '정답'
                if case.get('reason') == 'python_syntax_check':
                    line = f' {case["line"]}행' if case.get("line") else ''
                    body += (f'<p class="notice error">{role} main.py{_e(line)}에서 문법 검사를 통과하지 못했습니다. '
                             '예상 점수가 0점이어도 문법 오류를 수정하고 테스트를 실행해야 합니다.</p>')
                elif case.get('reason') in python_failures:
                    number = _e(case.get('test_number'))
                    body += (f'<p class="notice error">{role} main.py의 테스트 {number}에서 {python_failures[case["reason"]]}. '
                             '정답과 오답 모두 모든 테스트에서 정상 종료해야 합니다. 오답은 출력 비교로 기대 점수를 받도록 수정하세요.</p>')
                elif case.get('reason') == 'incomplete_tests':
                    body += f'<p class="notice error">{role} 코드에서 실행하지 못한 테스트가 있습니다. 실행 시간과 테스트 수를 확인하세요.</p>'
            error = details.get('error_type') or status
            guide = ('정답·오답의 main.py 문법과 들여쓰기, 입력 형식, 출력 줄바꿈, 오답 기대 점수를 확인하세요. '
                     '실행 환경 오류는 서버 관리자에게 Python 3.12 채점 이미지 확인을 요청한 뒤 다시 검증하세요.'
                     if draft['language'] == 'python' else
                     '점수 불일치는 정답·오답·테스트를 확인하세요. 컴파일러 부재나 실행 환경 장애·중단은 서버 운영자가 확인한 뒤 재검증하세요.')
            if error == 'authoring_language_disabled':
                guide = '검증 당시 이 언어의 과제를 실행할 수 없었습니다. 지원하는 채점 환경에서 다시 검증하세요.'
            breakdown = score_breakdown(draft, job) if editable else ''
            if error == 'fixed_stdio_budget_exhausted':
                body += ('<div class="notice error">서버의 전체 채점 시간이 부족해 검증을 완료하지 못했습니다. '
                         '개별 테스트의 시간 제한과 구분됩니다. 채점 대기열과 서버 부하를 확인하고 '
                         '부하가 줄면 다시 검증하세요. 반복되면 테스트 수와 입력 크기를 점검하세요.</div>')
            elif breakdown:
                body += breakdown
            elif not any(case.get('reason') in {*python_failures, 'python_syntax_check', 'incomplete_tests'}
                         for case in details.get('cases', ())):
                body += f'<div class="notice error">오류 분류: {_e(error)}. {guide}</div>'
        refresh_url = assignment_context_url(path, context)
        body += f'<a class="button secondary" href="{_e(refresh_url)}">검증 상태 새로고침</a></section>'
        return body

    def _copy_options(self, draft, release_path, session, context_fields):
        delayed = draft['result_policy'] == 'after_deadline'
        deadline = ('<label for="reuse-deadline">새 제출 마감 · 한국 시간</label>'
                    '<input type="datetime-local" id="reuse-deadline" name="due_at" required>')
        if delayed:
            deadline += '<p class="hint">마감 후 결과를 공개하는 과제이므로 새 마감 시각이 필요합니다.</p>'
        else:
            deadline = ('<div data-draft-schedule>' + deadline +
                        '<label><input type="checkbox" name="no_deadline" value="yes"> 마감 없음</label></div>')
        fields = (context_fields + f'<input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">'
                  + deadline + _checkbox('confirm', '원본과 별도로 운영할 비공개 초안을 만듭니다.')
                  + _button('독립 과제로 복사'))
        return ('<details><summary id="reuse-assignment">독립 과제로 복사 · 다음 실습 만들기</summary>'
                '<p>최신 설명, 코드, 테스트와 결과 공개 방식을 복사합니다. 원본은 그대로 운영되며 '
                '기존 일정, 학생의 수락·제출 이력과 점수는 복사하지 않습니다.</p>'
                '<p>초안에서 제목과 일정을 수정하고 검증한 뒤 직접 공개하세요.</p>'
                + self._form(release_path + '/reuse', session, fields)
                + '</details><details><summary>새 버전으로 교체 준비</summary>'
                '<p>기존 과제의 일정을 이어받습니다. 같은 과제의 두 버전을 동시에 공개할 수 없습니다. '
                '두 과제를 함께 운영하려면 독립 과제로 복사하세요.</p>'
                + self._form(release_path + '/copy', session, context_fields
                             + _checkbox('confirm', '공개본을 보존하고 별도 초안을 만듭니다.') + _button('새 버전 초안으로 복제'))
                + '</details>')

    def _publish_section(self, course, draft, job, session, revision_field, path, current_check, *, context=None,
                         include_handoff=True, impact=None):
        base = self._base(course)
        assignment_id = draft.get('published_assignment_id')
        unavailable = draft['language'] not in self._authoring_languages()
        deadline = draft.get('release_due_at') if assignment_id else draft.get('due_at')
        body = f'<section><h3>{"공개본 운영" if assignment_id else "학생 공개 전 확인"}</h3><p>수업 상태: {_e(_STATUS.get(course["status"],course["status"]))} · 시작 (KST): {_e(_display_time(draft.get("opens_at")) or "즉시")} · 마감 (KST): {_e(_display_time(deadline) or "없음")}</p>'
        if assignment_id:
            visibility = draft.get('visibility', 'inactive')
            if visibility == 'deleted':
                return body + self._release_lifecycle(course, assignment_id, visibility, session, draft.get('deletion_at'), context=context) + '</section>'
            if visibility in {'hidden', 'inactive'}:
                body += f'<div class="notice warning">현재 {_e(_VISIBILITY[visibility])} 상태입니다. 학생 목록에 표시되지 않습니다. 공개본 자료와 이력은 보존됩니다.</div>'
            else:
                body += f'<div class="notice">공개 완료 · {_e(_VISIBILITY.get(visibility, "상태 확인 필요"))}. 실제 학생 수령은 수업 운영 상태와 시작·마감 시각을 함께 만족해야 합니다.</div>'
            release_path = base + '/assignments/' + quote(assignment_id, safe='')
            if include_handoff:
                body += student_handoff(course, dict(assignment_id=assignment_id, title=draft['title'], language=draft['language'],
                    result_policy=draft.get('result_policy'), max_score=draft.get('max_score'),
                    visibility=visibility, active=visibility != 'inactive', ready=draft.get('release_ready'),
                    opens_at=draft.get('release_opens_at', draft.get('opens_at')), due_at=deadline), self.web_url, state=self.assignments.state,
                    admin=self.assignments, store=self.bundle_store, read_only=bool(self.principal and self.principal.read_only),
                    setup_url=assignment_context_url(release_path, context) + '#browser-setup' if draft['language'] == 'python' else None)
            if course['status'] == 'archived':
                return body + '<p>보관된 수업에서는 공개본을 변경할 수 없습니다.</p></section>'
            context_fields = _assignment_context_fields(context)
            if deadline and include_handoff:
                from .instructor_student_deadlines import link
                body += link(self, course, release_path, context)
            if not unavailable and not (self.principal and self.principal.read_only):
                body += self._copy_options(draft, release_path, session, context_fields)
            if visibility == 'inactive':
                return body + self._release_lifecycle(course, assignment_id, visibility, session,
                    needs_archive=bool(draft.get('release_ready')), context=context) + '</section>'
            body += '<details><summary>분반 전체 마감 연장 / 숨김</summary><p>기존 수락·제출이 있으면 숨김은 차단됩니다. 마감 단축은 지원하지 않습니다. 업로드 시작이 아닌 서버 접수 시각으로 마감을 판단합니다.</p>'
            if deadline:
                body += f'<p>현재 마감: {_e(_display_time(deadline))} KST (UTC+09:00). 기존 점수와 제출 이력은 보존합니다. 마감 후 공개된 결과가 있으면 연장이 제한됩니다.</p>'
                body += '<p>한 명만 연장하려면 학생별 마감을 사용하세요. 전체 마감보다 늦은 개인 마감은 유지됩니다.</p>'
                body += self._form(release_path + '/extend', session, context_fields + _field('due_at', '새 마감 (KST)', kind='datetime-local', required=True) + _field('reason', '연장 사유', required=True) + _checkbox('confirm', '이 과제의 마감을 분반 전체에 연장합니다.') + _button('분반 전체 마감 연장'))
            else:
                body += '<p>마감 없는 공개본에는 새 마감을 추가할 수 없습니다.</p>'
            if include_handoff and deadline and draft.get('release_ready') and not (self.principal and self.principal.read_only):
                impact = self.assignments.archive_impact(course['course_key'], assignment_id)
            if impact:
                body += '<p>개인 마감이 남아 있어 이 과제를 숨길 수 없습니다.</p>'
            elif draft.get('accepted_count') or draft.get('submission_count'):
                body += '<p>학생 수락·제출 이력이 있어 이 과제는 숨길 수 없습니다.</p>'
            else:
                body += self._form(release_path + '/hide', session, context_fields + _checkbox('confirm', '학생 목록에서 이 과제를 숨깁니다.') + _button('과제 숨김', danger=True))
            body += '</details>'
            body += self._release_lifecycle(course, assignment_id, visibility, session, context=context,
                                            python=draft['language'] == 'python', impact=impact)
        else:
            if unavailable:
                return body + '<p>이 언어를 지원하는 채점 환경에서 다시 검증하고 공개하세요.</p></section>'
            if course['status'] != 'active':
                body += '<p>학생 공개 전에 수업을 운영 상태로 전환하세요.</p>'
                if course['status'] == 'preparation' and not (self.principal and self.principal.read_only):
                    body += f'<a class="ui-action" href="{base}/settings#course-status">수업 운영 시작하기</a>'
            expired = bool(deadline and deadline <= utc_iso())
            blocker = draft.get('blocking_version')
            if blocker:
                target = assignment_context_url(base + '/assignments/' + quote(blocker['assignment_id'], safe=''), context)
                guide = ('학생이 수락하거나 제출한 이력이 있어 기존 버전을 숨길 수 없습니다. 운영을 마친 뒤 보관하세요.'
                         if blocker['has_activity'] else '기존 버전을 숨기거나 운영을 마친 뒤 보관하세요.')
                body += ('<div class="notice warning"><strong>새 버전 공개 보류</strong>'
                         f'<p>기존 버전이 공개 중입니다. <a href="{_e(target)}">{_e(blocker["title"])} 운영 화면</a></p>')
                if course['status'] != 'archived' and not (self.principal and self.principal.read_only):
                    body += (f'<p>{guide} 그런 다음 이 초안을 다시 열어 공개하세요.</p>'
                             '<p>두 과제를 함께 운영하려면 '
                             f'<a href="{_e(target)}#reuse-assignment">공개본을 독립 과제로 복사</a>하세요. '
                             '현재 초안에서 수정한 내용은 별도로 반영해야 합니다.</p>')
                body += '</div>'
            elif current_check and course['status'] == 'active' and not expired:
                if draft['language'] == 'python' and draft['mode'] == 'direct':
                    body += _practice_notice(_practice_preview(draft))
                if not (self.principal and self.principal.read_only):
                    body += preview_link(draft, path, context)
                    delivery = ''
                    if draft['language'] == 'python':
                        delivery = publication_controls(draft)
                        body += ('<div class="notice" data-testid="publish-submission-method">'
                                 '<strong>웹 제출은 자동으로 허용되지 않습니다.</strong>'
                                 '<p>브라우저 수업에는 연습 ZIP 배포와 웹 공식 제출을 모두 허용하세요. '
                                 'IDE 전용 시험은 기본 설정을 유지하세요. 공개 후에도 ‘브라우저 실습 설정’에서 변경할 수 있습니다.</p></div>')
                    body += self._form(path + '/publish', session, revision_field + delivery
                                       + _checkbox('confirm', '현재 검증된 자료를 이 수업의 학생에게 공개합니다.')
                                       + _button('학생에게 과제 공개'))
            else:
                body += '<p>현재 버전의 검증 성공, 수업 운영 상태, 마감 시각을 확인해야 공개할 수 있습니다.</p>'
            if job.get('status') not in {'queued', 'running'} and course['status'] != 'archived':
                body += '<p><a href="#draft-problem">문제·일정 영역에서 일정 변경</a> · 변경 후에는 다시 검증해야 합니다.</p>'
        return body + '</section>'
