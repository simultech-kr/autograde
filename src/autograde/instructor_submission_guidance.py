"""Individual student-visible feedback in the authenticated code review view."""
from dataclasses import replace
from html import escape
import re

from .instructor_navigation import review_filters, review_suffix
from .instructor_page import InstructorPageFragment
from .platform_state import PlatformAccessDenied, PlatformConflict
from .submission_guidance import instructor_guidance, save_guidance
from .submission_review import GUIDANCE_SLOT, _time


_STYLE = """
#submission-guidance{border:1px solid var(--border);border-left:4px solid var(--accent);
 padding:16px;margin:16px 0;overflow-wrap:anywhere;scroll-margin-top:16px}
#submission-guidance h3,#submission-guidance p{margin:0 0 8px}
#submission-guidance .guidance-message{white-space:pre-wrap;padding:12px;background:var(--secondary)}
#submission-guidance summary{cursor:pointer;padding:10px 0;font-weight:650;min-height:44px}
#submission-guidance textarea{display:block;width:100%;min-height:7rem;resize:vertical;font:inherit}
#submission-guidance form{margin:4px 0}
#submission-guidance .guidance-confirm{display:flex;align-items:center;gap:8px}
#submission-guidance button{white-space:normal;min-height:44px;margin-top:8px}
"""


def can_write_guidance(ui, course):
    return course['status'] == 'active' and (
        ui.principal is None or
        (ui.principal.role in {'admin', 'instructor'} and ui.principal.allows(course['course_key'])))


def _panel(ui, course, sid, session, note, *, filters, draft=None):
    detail = ui._base(course) + '/submissions/' + sid
    message = note['message']
    writer = can_write_guidance(ui, course)
    if not message and not writer:
        return ''
    body = ('<section id="submission-guidance" aria-labelledby="guidance-title">'
            '<h3 id="guidance-title">학생에게 피드백</h3>')
    if message:
        seen = ('학생 확인 ' + _time(note['acknowledged_at']) if note['acknowledged_at']
                else '학생의 확인 응답 없음')
        body += (f'<p role="status">학생에게 공개 중 · {_time(note["updated_at"])} · {seen}</p>'
                 f'<p class="guidance-message">{escape(message)}</p>')
        if writer:
            from .instructor_guidance_followup import link
            body += link(ui._base(course), note['assignment_id'])
    elif note['revision']:
        body += '<p role="status">피드백을 철회했습니다. 학생에게 보이는 내용이 없습니다.</p>'
    if not note['can_write']:
        body += '<p>이후 제출된 답안이 있습니다. 새 피드백은 최신 제출에서 작성하세요.</p>'
    if writer:
        fields = (f'<input type="hidden" name="submission_id" value="{escape(sid)}">'
                  f'<input type="hidden" name="revision" value="{int(note["revision"])}">')
        fields += ''.join(f'<input type="hidden" name="{key}" value="{escape(value)}">'
                          for key, value in filters.items())
        recipient = (f'{escape(note["student_key"])} · {escape(note["title"])} · '
                     f'#{int(note["version"])} 제출 · {_time(note["received_at"])}')
        if note['can_write']:
            label = '피드백 수정' if message else '피드백 작성'
            action = '수정한 피드백 공개' if message else '이 학생에게 공개'
            editor = (fields + '<input type="hidden" name="action" value="publish">'
                      f'<p><strong>{recipient}</strong></p>'
                      '<label for="guidance-message">피드백 내용</label>'
                      '<textarea id="guidance-message" name="message" rows="4" required maxlength="1000" '
                      'autocomplete="off" aria-describedby="guidance-help" '
                      'placeholder="예시) 반복문의 마지막 값이 포함되는지 확인해 보세요.">'
                      f'{escape(message if draft is None else draft)}</textarea>'
                      '<p id="guidance-help" class="hint">최대 1,000자 · 이 학생의 내 점수에서 바로 볼 수 있습니다. '
                      '점수는 그대로 유지됩니다. 다른 학생의 정보와 비공개 정답은 적지 마세요.'
                      + (' 수정하면 학생의 확인 상태가 초기화됩니다.' if message else '') + '</p>'
                      f'<button type="submit">{action}</button>')
            body += ('<details' + (' open' if draft is not None else '') + f'><summary>{label}</summary>'
                     + ui._form(detail + '/guidance', session, editor,
                                form_kind='guidance-recovered' if draft is not None else 'guidance') + '</details>')
        elif draft is not None:
            body += _unsent(draft)
        if message:
            body += '<details><summary>공개 철회</summary>' + ui._form(detail + '/guidance', session, fields +
                '<input type="hidden" name="action" value="withdraw">'
                f'<p>{recipient}</p><label class="guidance-confirm">'
                '<input type="checkbox" required name="confirm" value="yes">'
                '학생 포털에서 이 피드백을 내립니다. 이미 본 내용은 회수할 수 없습니다.</label>'
                '<button class="secondary" type="submit">피드백 철회</button>') + '</details>'
    return body + '</section>'


def _unsent(draft):
    return ('<label>공개되지 않은 입력 내용 · 필요하면 복사해 두세요.'
            f'<textarea rows="5" readonly autocomplete="off">{escape(draft)}</textarea></label>')


def review_panel(ui, course, sid, session, response, *, filters):
    if not isinstance(response, InstructorPageFragment) or response.status != 200 or GUIDANCE_SLOT not in response.body:
        return response
    note = instructor_guidance(ui._guidance_state, course['course_key'], sid)
    panel = _panel(ui, course, sid, session, note, filters=filters) if note else ''
    return replace(response, body=response.body.replace(GUIDANCE_SLOT, panel, 1),
                   styles=response.styles + (_STYLE if panel else ''))


def publish(ui, course, sid, form, session):
    if not can_write_guidance(ui, course):
        raise PlatformAccessDenied()
    action = form.get('action')
    withdraw = action == 'withdraw'
    expected = {'csrf', 'submission_id', 'revision', 'action', 'confirm' if withdraw else 'message'}
    filters = review_filters(form)
    expected.update(filters)
    if (set(form) != expected or action not in ('publish', 'withdraw') or form['submission_id'] != sid
            or not isinstance(form['revision'], str) or not re.fullmatch(r'0|[1-9][0-9]{0,17}', form['revision'])
            or (withdraw and form['confirm'] != 'yes') or not isinstance(form.get('message', ''), str)):
        raise ValueError('피드백 대상과 내용을 확인하고 다시 시도하세요.')
    key = course['course_key']
    detail = ui._base(course) + '/submissions/' + sid + review_suffix(filters)
    draft = None if withdraw else form['message'].replace('\r\n', '\n').replace('\r', '\n')
    try:
        saved = save_guidance(ui._guidance_state, key, sid, revision=int(form['revision']), message=draft or '',
                              actor=ui.principal.user_id if ui.principal else 'shared-instructor', withdraw=withdraw)
    except (ValueError, PlatformConflict) as exc:
        current = instructor_guidance(ui._guidance_state, key, sid)
        status = 409 if isinstance(exc, PlatformConflict) else 400
        body = ('<div class="notice error" role="alert"><strong>피드백을 변경하지 않았습니다.</strong>'
                f'<p>{escape(str(exc))}</p></div>'
                f'<p><a class="ui-action" href="{escape(detail)}">제출 코드와 최신 이력 확인</a></p>')
        if current:
            body += _panel(ui, course, sid, session, current, filters=filters, draft=draft)
        elif draft is not None:
            body += _unsent(draft)
        return InstructorPageFragment('피드백 확인', body, status, _STYLE)
    # Withdrawing the final comment on an old receipt removes its editor.
    return ui._redirect(detail + ('#submission-guidance' if saved else '#review-history'))
