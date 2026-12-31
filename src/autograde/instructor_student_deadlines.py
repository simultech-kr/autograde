"""Manage one enrolled student's deadline without changing a section's schedule."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from .instructor_assignment_catalog import assignment_catalog_context, assignment_context_url
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .instructor_web import (_assignment_context_fields, _catalog_title, _display_time, _field, _new_deadline,
                             _value)
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound


_STYLE = """
.student-deadline{word-break:keep-all;overflow-wrap:anywhere}
.student-deadline .deadline-header{display:flex;align-items:baseline;gap:8px 16px;flex-wrap:wrap;justify-content:space-between}
.student-deadline .deadline-header h3{margin:0}
.student-deadline .deadline-header span{padding:5px 10px;background:var(--soft);border-radius:6px}
.student-deadline .pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:0 16px}
.student-deadline .pair>*{min-width:0}
.student-deadline .pair :is(input,select){height:48px;min-width:0;max-width:100%}
.student-deadline .confirm-one{display:flex;align-items:flex-start;gap:8px;min-height:44px;padding:9px 0;font-size:.93rem}
.student-deadline .confirm-one input{flex:none;margin:2px 0 0}
.student-deadline #reason-help{margin:6px 0 14px;font-size:.9rem}
.student-deadline .confirm-one+button{margin-top:0}
.deadline-log .cell-value{word-break:keep-all;overflow-wrap:anywhere}
@media(max-width:600px){.student-deadline button{width:100%}}
"""


def _allowed(ui, course):
    principal = ui.principal
    return course['status'] == 'active' and (
        principal is None or (not principal.read_only and getattr(principal, 'role', None) in {'instructor', 'admin'}
                              and principal.allows(course['course_key'])))


def link(ui, course, path, context):
    if not _allowed(ui, course):
        return ''
    target = assignment_context_url(path + '/student-deadlines', context)
    return f'<a class="ui-action secondary" href="{escape(target)}">학생별 마감 연장·이력</a>'


def extension_summary(impact):
    return (f'<strong>개인 마감 남음 · {impact["count"]}명</strong>'
            f'<div class="meta">마지막 개인 마감 {_display_time(impact["latest"])} KST</div>')


def archive_check():
    return ('<label><input type="checkbox" name="confirm_extensions" value="yes" required autocomplete="off">'
            ' 개인 마감이 남은 학생의 제출도 지금 중단합니다.</label>')


def archive_fields(ui, key, assignment, session, impact):
    ticket = sign_browser_value(ui.secret, 'instructor-archive-extensions', {
        'course': key, 'assignment': assignment, 'sid': session['sid'], 'revision': impact['revision'],
    }, lifetime_seconds=600)
    return (f'<input type="hidden" name="extension_review" value="{escape(ticket)}">'
            '<p>확인은 10분 동안 유효합니다. 연장 현황이 바뀌면 과제를 다시 열어 확인하세요.</p>'
            + archive_check())


def reviewed_archive(ui, key, assignment, session, form):
    if set(form) - {'csrf', 'confirm', 'extension_review', 'confirm_extensions', 'q', 'visibility', 'page'}:
        raise ValueError('과제 보관 화면에서 다시 확인하세요.')
    if 'extension_review' not in form and 'confirm_extensions' not in form:
        # The service still checks the active grants in the write transaction.
        return None
    if _value(form, 'confirm_extensions') != 'yes':
        raise ValueError('개인 마감이 남은 학생의 제출도 중단됨을 확인하세요.')
    token = _value(form, 'extension_review')
    if not token or len(token) > 4096 or not token.isascii():
        raise ValueError('과제 보관 화면에서 다시 확인하세요.')
    try:
        checked = verify_browser_value(ui.secret, 'instructor-archive-extensions', token)
    except InvalidSignedValue as exc:
        raise ValueError('확인 정보가 만료되었거나 올바르지 않습니다. 과제를 다시 열어 확인하세요.') from exc
    if checked.get('course') != key or checked.get('assignment') != assignment or checked.get('sid') != session['sid']:
        raise ValueError('현재 로그인과 과제에 대한 확인 정보가 필요합니다.')
    return checked['revision']


def _editor(ui, session, path, form, item, students, changes):
    effective = {}
    for row in changes:  # newest first, scoped to this release
        effective.setdefault(row['student_key'], max(item['due_at'], row['new_due_at']))
    options = ['<option value="">수강생 선택</option>']
    for key, name in students.items():
        label = key + (' · ' + name if name else '')
        current = effective.get(key, item['due_at'])
        # Without JS the option itself still shows any existing accommodation.
        detail = ' · 개인 마감 ' + _display_time(current) if current > item['due_at'] else ''
        options.append(f'<option value="{escape(key)}" data-current="{_display_time(current)}" '
                       f'data-student="{escape(label)}"{" selected" if form.get("student_key") == key else ""}>'
                       f'{escape(label + detail)}</option>')
    due = form.get('due_at', '')
    reason = form.get('reason', '')
    fields = (_assignment_context_fields(form) +
              '<div class="pair"><div><label for="student_key">학생 한 명 · 학번</label>'
              '<select id="student_key" name="student_key" autocomplete="off" required>'
              + ''.join(options) + '</select></div><div>')
    fields += _field('due_at', '새 개인 마감 · 한국 시간 (KST)', due if isinstance(due, str) and len(due) <= 16 else '',
                     kind='datetime-local', required=True, extra='autocomplete="off"') + '</div></div>'
    fields += _field('reason', '연장 사유 · 한 줄, 200자 이내', reason if isinstance(reason, str) and len(reason) <= 200 else '',
                     required=True, extra='autocomplete="off" maxlength="200" aria-describedby="reason-help"')
    fields += ('<p class="hint" id="reason-help">예시 · 실습 장비 장애로 보충 시간 부여. '
               '교수자와 관리자에게 기록이 남습니다. 진단명 등 민감한 개인정보는 적지 마세요.</p>'
               '<label class="confirm-one"><input type="checkbox" name="confirm" value="yes" required autocomplete="off"> '
               '<span data-deadline-confirm aria-live="polite">학번과 새 마감을 확인했습니다. 선택한 한 명에게만 적용합니다.</span></label>'
               '<button type="submit">이 학생만 마감 연장</button>')
    return ui._form(path, session, fields, form_kind='student-deadline')


def _history(ui, changes):
    heading = '<h3 id="deadline-history" tabindex="-1">이 과제의 학생별 연장 이력</h3>'
    if not changes:
        return heading + '<p>아직 학생별로 연장한 기록이 없습니다.</p>'
    names = {'shared-instructor': '공유 교수자 계정'}
    if ui.principal:
        names[ui.principal.user_id] = ui.principal.display_name + ' (나)'
        if ui.principal.role == 'admin':
            for account in ui.identities.list_accounts():
                names.setdefault(account['user_id'], account['display_name'])
    rows = [(escape(row['student_key']), _display_time(row['old_due_at']), _display_time(row['new_due_at']),
             escape(row['reason']), escape(names.get(row['actor'], '다른 담당자')), _display_time(row['created_at']))
            for row in changes]
    return heading + result_table(('학번', '변경 전', '변경 후', '사유', '처리자', '처리 시각'), rows,
                                  caption=f'최근 변경 순 · {len(rows)}건 · 한국 시간 (KST)')


def request(ui, method, course, assignment_id, form, session, authorization):
    if not _allowed(ui, course):
        raise PlatformAccessDenied()
    key = course['course_key']
    item = ui.catalog.get_release(key, assignment_id)
    if item['visibility'] == 'deleted':
        raise PlatformNotFound()
    path = ui._base(course) + '/assignments/' + quote(assignment_id, safe='') + '/student-deadlines'
    changes, disclosed, students = ui.assignments.student_deadline_overview(key, assignment_id)
    blocked = ''
    if not item['due_at']:
        blocked = '마감이 없는 과제는 학생별로 연장할 수 없습니다.'
    elif not item['active'] or not item['ready']:
        blocked = '공개 중인 과제만 학생별 마감을 연장할 수 있습니다.'
    elif disclosed:
        blocked = '마감 후 공개하는 채점 결과가 이미 공개되어 학생별 마감을 연장할 수 없습니다.'
    elif not students:
        blocked = '이 분반에 수강 중인 학생이 없습니다.'

    def reauthorize():
        current = ui._scoped(authorization, touch_session=False)
        if (ui.principal and (not current.principal or
                             current.principal.session_binding != ui.principal.session_binding)):
            raise PlatformAccessDenied()
        if not _allowed(current, current.courses.get_course(key)):
            raise PlatformAccessDenied()

    status, notice = 200, ''
    if method == 'POST':
        try:
            if blocked:
                raise PlatformConflict(blocked)
            if set(form) - {'csrf', 'student_key', 'due_at', 'reason', 'confirm', 'q', 'visibility', 'page'}:
                raise ValueError('학생별 마감 화면에서 다시 시도하세요.')
            student = _value(form, 'student_key')
            if student not in students:
                raise ValueError('이 분반에서 수강 중인 학생 한 명을 선택하세요.')
            if _value(form, 'confirm') != 'yes':
                raise ValueError('선택한 학번과 새 마감 시각을 확인하세요.')
            if not _value(form, 'due_at'):
                raise ValueError('새 개인 마감을 한국 시간으로 입력하세요.')
            due = _new_deadline(form)
            reason = _value(form, 'reason')
            reauthorize()
            ui.assignments.extend_student_deadline(
                key, assignment_id, student_key=student, due_at=due, reason=reason,
                actor=ui.principal.user_id if ui.principal else 'shared-instructor')
            return ui._redirect(assignment_context_url(path, form) + '#deadline-history')
        except (ValueError, PlatformConflict) as error:
            status = 409 if isinstance(error, PlatformConflict) else 400
            notice = ('<div class="notice error" role="alert"><strong>마감을 변경하지 않았습니다.</strong> '
                      + escape(str(error)) + '</div>')
    body = '<section class="student-deadline"><div class="deadline-header"><h3>' + escape(_catalog_title(item)) + '</h3>'
    if item['due_at']:
        body += f'<span>분반 전체 마감 <strong>{_display_time(item["due_at"])} KST</strong></span>'
    body += '</div>' + notice
    if blocked:
        if not notice:
            body += '<p class="notice">' + blocked + '</p>'
    else:
        body += ('<p>현재 시각과 학생의 기존 마감보다 늦은 시각을 입력하세요. '
                 '분반 전체와 개인 마감 중 늦은 쪽을 기준으로 서버에서 제출을 접수합니다.</p>')
        if item['result_policy'] == 'after_deadline':
            body += ('<p class="notice">학생마다 자신의 마감 이후에 점수를 확인합니다. '
                     '한 명이라도 결과가 공개된 뒤에는 이 과제를 연장할 수 없습니다.</p>')
        # A link must not preselect a student or prefill a reason.
        body += _editor(ui, session, path, form if method == 'POST' else assignment_catalog_context(form),
                        item, students, changes)
    body += '</section><section class="deadline-log">' + _history(ui, changes) + '</section>'
    reauthorize()
    return InstructorPageFragment('학생별 마감 연장·이력', body, status=status, styles=_STYLE)
