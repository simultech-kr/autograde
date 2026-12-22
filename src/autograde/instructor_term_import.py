"""Instructor-only view for previewing a Python term ZIP and its import receipt."""
from __future__ import annotations

import base64
import hashlib
from html import escape
import re
import secrets

from . import python_term_import as term
from .course_labels import course_location_label
from .instructor_assignment_catalog import assignment_context_url
from .instructor_browser import SCRIPT_HASH as SHELL_HASH
from .instructor_page import InstructorPageFragment
from .instructor_term_import_browser import SCRIPT
from .platform_service import PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound

HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode('ascii')
SCRIPT_CSP = f"; script-src 'sha256-{SHELL_HASH}' 'sha256-{HASH}'; connect-src 'self'"
SCRIPT_TAG = '<script data-instructor-term-import>' + SCRIPT + '</script>'

STYLE = """
.term-transfer{max-width:880px;overflow-wrap:anywhere}
.term-transfer fieldset{min-width:0;margin:20px 0 0;border:0;padding:0}
.term-transfer legend,.term-transfer [data-term-count]{font-size:1.05rem;font-weight:700}
.term-transfer .case-tools,.term-transfer .term-upload,.term-transfer .term-filter{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.term-transfer .term-upload input,.term-transfer .term-filter input{flex:1 1 220px;min-width:0;max-width:100%}
.term-transfer .term-upload button,.term-transfer .case-tools button,.term-transfer .term-filter button{margin:0}
.term-transfer .term-rows{max-height:min(54vh,540px);overflow:auto;scroll-padding-block:10px}
.term-transfer .term-rows:focus-within{scrollbar-gutter:stable}
.term-transfer [data-term-summary] p:empty{display:none}
.term-transfer [data-term-summary] label,.term-transfer [data-term-controls] label{font-size:1rem}
.term-transfer [data-term-entry]{border-top:1px solid var(--border)}
.term-transfer [data-term-entry] label{display:flex;gap:12px;align-items:flex-start;padding:10px 4px;margin:0}
.term-transfer [data-term-entry] input{flex-shrink:0;margin:3px 0}
.term-transfer [data-term-entry] span{min-width:0}
.term-transfer small{display:block;font-weight:400;color:var(--muted);font-size:.93rem}
.term-transfer [data-term-entry] label:has(input:enabled){cursor:pointer}
.term-transfer [data-term-entry] label:has(input:enabled):hover{background:var(--soft)}
.term-transfer [data-term-status]:empty,.term-transfer [data-term-message]:empty{display:none}
.term-transfer [data-term-status],.term-transfer [data-term-message]{padding:10px 12px;background:var(--soft)}
.term-transfer .warning{border-left:4px solid #c2410c}
.term-transfer [data-term-entry]:last-child{border-bottom:1px solid var(--border)}
.term-transfer .download-item>span{flex:1 1 260px;min-width:0}
.term-transfer [data-week-plan]{padding:14px 0;border-bottom:1px solid var(--border)}
.term-transfer [data-week-plan] [hidden]{display:none!important}
.term-transfer .week-option{display:flex;gap:10px;align-items:center;min-height:44px;margin:0;font-weight:650}
.term-transfer .week-option input{flex-shrink:0;margin:0}
.term-transfer [data-week-tip]{margin:10px 0}
.term-transfer [data-week-tip].warning{padding:8px 12px}
.term-transfer [data-week-rows]{scroll-padding:16px;margin:0}
.term-transfer [data-week-rows]:has(section:nth-child(4)){max-height:min(64vh,660px);overflow:auto}
.term-transfer [data-week-rows] h4{margin:0 0 8px}
.term-transfer [data-week-rows] section{border-top:1px solid var(--border);padding:14px 4px}
.term-transfer [data-week-rows] .term-move{justify-content:flex-start}
.term-transfer [data-week-rows] input[aria-invalid=true]{border-color:#c2410c}
.term-transfer [data-week-error]{margin:8px 0 0;padding-left:10px}
.term-transfer [data-week-error]:empty{display:none}
.term-transfer [data-term-saved-dates]{font-variant-numeric:tabular-nums;margin-top:4px;text-wrap:balance}
.term-transfer .term-week small{display:inline;margin-left:.35rem}
"""


def _weekly():
    return """
    <div data-week-plan>
      <label class="week-option"><input type="checkbox" data-week-toggle aria-controls="term-planner">
        새 학기 주간 일정 설정</label>
      <input type="hidden" name="schedule" value="" disabled>
      <div id="term-planner" hidden>
        <div class="term-week">
          <h4>첫 주 일정 <small>한국 시간</small></h4>
          <p>선택한 과제를 목록 순서대로 매주 하나씩 배치합니다. 휴강일과 과제별 마감은 아래에서 조정하세요.</p>
          <div class="term-dates">
            <div><label for="week-open">첫 수령 시작</label>
              <input id="week-open" type="datetime-local" disabled aria-describedby="week-open-note">
              <span id="week-open-note" data-term-time></span></div>
            <div><label for="week-due">첫 제출 마감</label>
              <input id="week-due" type="datetime-local" disabled aria-describedby="week-due-note">
              <span id="week-due-note" data-term-time></span></div>
          </div>
          <button type="button" class="secondary" data-week-build>일정 미리보기</button>
        </div>
        <p data-week-tip role="status"></p>
        <fieldset data-week-rows aria-label="과제별 일정"></fieldset>
      </div>
    </div>"""


def _page(web, course, session, context=None, *, error='', status=200):
    from .instructor_web import _assignment_context_fields

    base = web._base(course)
    target = escape(course_location_label(course))
    fields = _assignment_context_fields(context or {}) + f"""
    <input type="hidden" name="creation_key" value="{secrets.token_urlsafe(32)}">
    <input type="hidden" name="review_sha256" value="">
    <input type="hidden" name="selection" value="">
    <label for="term-file">교수자용 학기 ZIP · 최대 64 MiB</label>
    <div class="term-upload"><input id="term-file" name="file" type="file"
      accept=".zip,application/zip" required aria-describedby="term-source">
    <button type="button" data-term-preview disabled hidden>과제 목록 확인</button></div>
    <noscript>과제를 선택하려면 브라우저의 JavaScript를 켠 뒤 화면을 새로고침하세요.</noscript>
    <p class="hint">목록 확인 단계에서는 파일을 저장하거나 코드를 실행하지 않습니다.</p>
    <p data-term-status role="status" aria-live="polite"></p>
    <div data-term-summary hidden></div>
    <fieldset data-term-controls hidden disabled>
      <legend>저장할 수업 확인</legend>
      {_weekly()}
      <div data-term-deadline hidden>
        <label for="term-due">마감 후 공개 과제의 새 제출 마감 · 한국 시간</label>
        <input type="datetime-local" id="term-due" name="due_at" disabled>
        <p class="hint">선택한 ‘마감 후 공개’ 과제에만 같은 마감을 설정합니다. 각 초안에서 변경할 수 있습니다.</p>
      </div>
      <label><input type="checkbox" name="confirmed" value="yes" required> {target}에 선택한 과제를 비공개 초안으로 저장합니다.</label>
      <button type="submit" disabled>선택한 과제 가져오기</button>
    </fieldset>"""
    notice = (f'<div role="alert" class="notice error"><strong>새로 저장한 초안이 없습니다.</strong> '
              f'{escape(error)} 파일을 다시 선택해 목록을 확인하세요.</div>') if error else ''
    body = (f'<section class="term-transfer">{notice}<h3>{target}</h3>'
            '<p id="term-source">Mac 시연 앱의 <strong>학기 수업 보관</strong>에서 저장한 ZIP을 선택하세요. '
            '정답과 비공개 테스트가 들어 있으니 학생에게 배포하지 마세요.</p>'
            + web._form(base + '/assignments/import-term', session, fields, multipart=True, form_kind='term-import')
            + '</section>'
            f'<p>과제 한 개의 등록 자료를 받으셨나요? <a href="{escape(assignment_context_url(base + "/assignments/import", context))}">단일 과제 가져오기</a></p>')
    return InstructorPageFragment('Python 학기 ZIP 가져오기', body, status=status, styles=STYLE)


def _result(web, course, token, context):
    from .instructor_web import _timestamp

    base = web._base(course)
    def url(suffix):
        return escape(assignment_context_url(base + suffix, context))

    records = term.receipt(web.assignments, course['course_key'], token)
    body = (f'<section class="term-transfer" data-transfer-receipt><h3>{escape(course_location_label(course))}</h3>'
            f'<h3>비공개 초안으로 가져온 과제 {len(records)}개</h3>'
            '<p>기존 수업의 일정과 학생 기록은 가져오지 않았습니다. 아래 목록은 현재 상태입니다. '
            '한국 시간 기준입니다. 과제별로 설명과 일정을 확인하고 검증을 통과한 뒤 공개하세요.</p>')
    for item in records:
        if item is None:
            body += '<div class="download-item">삭제된 과제</div>'
            continue
        public = item['published']
        target = '/assignments/' + public if public else '/drafts/' + item['draft_id']
        action = '등록 과제 열기' if public else '초안 열기'
        start = _timestamp(item['opens_at']).replace('T', ' ') or '미지정'
        due = _timestamp(item['due_at']).replace('T', ' ') or '미지정'
        body += (f'<div class="download-item"><span>{escape(item["title"])}'
                 f'<small data-term-saved-dates>수령 시작 {start} · 제출 마감 {due}</small></span>'
                 f'<a class="ui-action" href="{url(target)}">{action}</a></div>')
    body += (f'<div class="actions"><a class="button" href="{url("/assignments")}">과제 관리</a>'
             f'<a class="button secondary" href="{url("/assignments/semester")}">Python 학기 일정</a></div></section>')
    return InstructorPageFragment('학기 ZIP 가져오기 결과', body, styles=STYLE)


def handle(web, method, course, route, form, session):
    from .instructor_web import _new_deadline, _value

    if course['status'] == 'archived' or (web.principal and web.principal.read_only):
        raise PlatformAccessDenied()
    if not web.assignments.python_enabled:
        raise PlatformNotFound()
    if method == 'GET':
        if route == 'assignments/import-term':
            return _page(web, course, session, form)
        match = re.fullmatch(r'assignments/import-term/receipts/([0-9a-f]{64})', route)
        if not match:
            raise PlatformNotFound()
        return _result(web, course, match[1], form)

    if route != 'assignments/import-term':
        raise PlatformNotFound()
    key = course['course_key']
    if 'preview' in form:
        if form.get('preview') != 'yes' or set(form) != {'csrf', 'file', 'preview'}:
            return PlatformResponse(400, {'message': '확인할 학기 ZIP 하나를 선택하세요.'})
        try:
            return PlatformResponse(200, {'preview': term.preview(web.assignments, key, form.get('file'))})
        except (ValueError, PlatformConflict) as error:
            return PlatformResponse(400, {'message': str(error)})
    try:
        if 'schedule' in form and 'due_at' in form:
            raise ValueError('주간 일정과 공통 마감 중 하나만 지정하세요.')
        token = term.create(web.assignments, key, form.get('file'), creation_key=_value(form, 'creation_key'),
                            selection=_value(form, 'selection'), review_sha256=_value(form, 'review_sha256'),
                            confirmed=_value(form, 'confirmed') == 'yes', schedule=form.get('schedule'),
                            due_at=_new_deadline(form) if _value(form, 'due_at') else None)
    except (ValueError, PlatformConflict) as error:
        return _page(web, course, session, form, error=str(error), status=409 if isinstance(error, PlatformConflict) else 400)
    return web._redirect(assignment_context_url(web._base(course) + '/assignments/import-term/receipts/' + token, form))
