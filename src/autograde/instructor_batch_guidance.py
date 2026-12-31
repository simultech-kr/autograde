"""Review a case-based selection, then send only individual receipt-bound notes."""
from hashlib import sha256
from html import escape
import json
import re
import sqlite3
from urllib.parse import quote, urlencode

from .batch_guidance import MAX_BATCH, audience, normalize_message, publish_with_receipt
from .course_labels import course_location_label
from .guidance_followup import batch_proof
from .instructor_case_insights import FILTER_LABELS, parse_case_filter
from .instructor_navigation import results_url
from .instructor_page import InstructorPageFragment
from .instructor_submission_guidance import can_write_guidance
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from .submission_review import _time


_STYLE = """
.batch-feedback{max-width:66rem;overflow-wrap:anywhere}
.batch-feedback h3,.batch-feedback h4{margin:0 0 .5rem}
.batch-feedback p{margin:.45rem 0}
.batch-feedback h4,.batch-feedback legend{font-weight:700;font-size:1.06rem}
.batch-feedback h4 label{display:block;margin:0;font:inherit}
.batch-feedback .batch-search{width:100%;font:inherit;margin:.65rem 0 0;padding:.56rem .7rem}
.batch-feedback .batch-list li.batch-person{padding:.65rem .5rem}
.batch-feedback .batch-list label{font-size:1rem}
.batch-feedback .batch-list strong{font-size:1rem}
.batch-feedback fieldset{margin:0;border:0;min-width:0;padding:0}
.batch-feedback legend{padding:0}
.batch-feedback .batch-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);
 gap:1.4rem;margin-top:1.25rem;border-top:1px solid var(--border);padding-top:1.2rem}
.batch-feedback .batch-controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:.6rem 0}
.batch-feedback [hidden]{display:none!important}
.batch-feedback .batch-controls button{margin:0;padding:6px 12px;min-height:40px}
.batch-feedback .batch-list{padding:0;list-style:none;max-height:26rem;overflow:auto;border-block:1px solid var(--border)}
.batch-feedback .batch-list li{margin:0;padding:0}
.batch-feedback .batch-list li+li{border-top:1px solid var(--border)}
.batch-feedback .batch-list label,.batch-feedback .batch-person{display:flex;align-items:center;
 margin:0;gap:12px;padding:.7rem .5rem;cursor:pointer;line-height:1.5}
.batch-feedback .batch-person{cursor:auto}
.batch-feedback .batch-choice{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap}
.batch-feedback .batch-choice label{flex:1 1 11rem;min-width:0}
.batch-feedback .batch-check{padding:.65rem .6rem;line-height:1.5;font-size:.92rem}
.batch-feedback .batch-focus{border-left:4px solid var(--accent);padding:.75rem 1rem;margin:1rem 0;background:var(--secondary)}
.batch-feedback .batch-list label:has(:checked){background:var(--secondary);box-shadow:inset 3px 0 var(--accent)}
.batch-feedback .batch-list input{flex:none;min-height:0;margin:0;width:20px;height:20px;accent-color:var(--accent)}
.batch-feedback .batch-list small{display:block;color:var(--muted);font-size:.875rem;font-weight:400}
.batch-feedback .batch-number{font-weight:700;color:var(--accent);font-variant-numeric:tabular-nums}
.batch-feedback textarea{display:block;width:100%;min-height:10rem;resize:vertical;margin:.6rem 0;
 padding:.8rem;font:inherit;line-height:1.6}
.batch-feedback .batch-copy{white-space:pre-wrap;background:var(--secondary);padding:1rem;border-left:3px solid var(--accent)}
.batch-feedback .actions{display:flex;flex-wrap:wrap;gap:.6rem;margin-top:1rem}
.batch-feedback .actions button{margin:0;white-space:normal}
@media(max-width:880px){.batch-feedback .batch-grid{grid-template-columns:minmax(0,1fr)}
.batch-feedback .batch-list{max-height:16rem}.batch-feedback .actions>*{flex:1 1 auto}}
"""


def _page(title, content, status=200):
    return InstructorPageFragment(title, '<section class="ui-panel batch-feedback">' + content + '</section>',
                                  status, _STYLE)


def _hidden(**values):
    return ''.join(f'<input type="hidden" name="{name}" value="{escape(value)}">' for name, value in values.items())


def _fingerprint(*values):
    return sha256(json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def _verified(ui, purpose, ticket):
    if isinstance(ticket, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,1024}', ticket):
        try:
            return verify_browser_value(ui.secret, purpose, ticket)
        except InvalidSignedValue:
            pass
    return {}


def _back(ui, course, query):
    target = results_url(ui, course, query)
    if not target.startswith('/app'):
        target += '?' + urlencode(query)
    return f'<a class="button secondary" href="{escape(target)}">제출·채점 현황으로</a>'


def _summary(course, data, scope):
    kind, index = parse_case_filter(scope['case_filter'])
    topic = '실행 전 점검 실패' if kind == 'precheck' else f'테스트 {index} · {FILTER_LABELS[kind]}'
    body = (f'<p class="hint">{escape(course_location_label(course))}</p>'
            f'<h3>{escape(data["title"])}</h3><p><strong>{topic}</strong></p>')
    if data['evaluation']:
        body += f'<p>{escape(data["evaluation"])}</p>'
    if kind == 'blocked':
        body += '<p class="hint">이 테스트는 실행되지 않았습니다. 문법 오류나 앞선 항목의 시간 초과를 먼저 확인하세요.</p>'
    return body


def _person(row):
    return (f'<span><strong>{escape(row["student_key"])}</strong> · {int(row["version"])}차 제출'
            f'<small>{_time(row["received_at"])}</small></span>')


def _compose(ui, course, path, session, scope, data, *, message='', selected=(), alert='', status=200):
    choices = data['recipients']
    body = _summary(course, data, scope)
    if alert:
        body += f'<div role="alert" class="notice error">{escape(alert)}</div>'
    body += (f'<p>조건에 맞는 학생 {data["matched"]}명 · <strong>선택 가능 {len(choices)}명</strong>'
             f' · 제외 {data["excluded"]}명</p>'
             '<p class="hint">최신 제출의 공개된 상세 결과로 조건을 확인합니다. '
             '조건에 맞더라도 이미 피드백을 받았거나 피드백이 철회된 제출은 선택에서 제외합니다.</p>')
    if not choices:
        body += '<p>지금 새로 피드백을 받을 학생이 없습니다. 기존 내용은 제출 이력에서 개별 수정할 수 있습니다.</p>'
        if message:
            body += f'<p class="batch-copy">{escape(message)}</p>'
        return _page('공통 피드백', body + _back(ui, course, scope), status)

    rows = []
    for i, item in enumerate(choices):
        sid = item['submission_id']
        check = ' checked' if sid in selected else ''
        answer = ui._base(course) + '/submissions/' + quote(sid, safe='')
        rows.append(f'<li class="batch-choice"><label><input type="checkbox" data-testid="batch-recipient" '
                    f'name="pick_{i}" value="{escape(sid)}" autocomplete="off"{check}>{_person(item)}</label>'
                    f'<a class="batch-check" href="{escape(answer)}" target="_blank" rel="noopener noreferrer" '
                    f'data-testid="batch-answer" aria-label="{escape(item["student_key"])} 답안 확인 (새 탭)">'
                    '답안 확인 ↗</a></li>')
    fields = _hidden(**scope, action='preview')
    fields += (f'<div class="batch-grid" data-batch-guidance="{MAX_BATCH}">'
               '<fieldset><legend>1. 피드백을 받을 학생</legend>'
               f'<p class="hint">한 번에 {MAX_BATCH}명까지 선택할 수 있습니다.</p>'
               '<input type="search" class="batch-search" aria-label="학번으로 대상 찾기" autocomplete="off" '
               'placeholder="학번 검색" maxlength="128" hidden>'
               '<div class="batch-controls" hidden><button type="button" class="secondary" data-batch-all>'
               '전체 선택</button><button type="button" class="secondary" data-batch-clear>모두 해제</button>'
               '<span class="batch-number" role="status" data-batch-count></span></div>'
               '<ul class="batch-list">' + ''.join(rows) + '</ul></fieldset>'
               '<div><h4><label for="batch-message">2. 학생에게 보여 줄 내용</label></h4>'
               '<p class="hint" id="batch-help">각자 자신의 점수 화면에서 확인합니다. 다른 학생의 이름과 학번, '
               '비공개 입력과 정답은 넣지 마세요. 최대 1,000자입니다.</p>'
               '<textarea id="batch-message" name="message" rows="6" required maxlength="1000" autocomplete="off" '
               'aria-describedby="batch-help" placeholder="다시 확인할 조건과 스스로 검증할 방법을 적어 주세요.">'
               f'{escape(message)}</textarea>'
               '<p class="hint">미리보기에서 대상과 내용을 확인한 뒤 공개합니다. 점수는 바뀌지 않습니다.</p>'
               '<div class="actions"><button type="submit" data-testid="batch-preview">미리보기</button>'
               + _back(ui, course, scope) + '</div></div></div>')
    form = ui._form(path, session, fields, form_kind='guidance-recovered' if message or selected else 'guidance')
    return _page('공통 피드백 작성', body + form, status)


def _preview(ui, course, path, session, scope, data, message, selected, binding):
    recipients = [row for row in data['recipients'] if row['submission_id'] in selected]
    # Bind the exact normalized text, session, course, actor and immutable receipt ids.
    # A token contains no readable comment, student key, session id or submission id.
    ticket = sign_browser_value(ui.secret, _REVIEW, {'review': _fingerprint(binding, selected, message)},
                                lifetime_seconds=600)
    fields = _hidden(**scope, message=message, ticket=ticket,
                     **{f'pick_{i}': sid for i, sid in enumerate(selected)})
    fields += (f'<div class="batch-grid"><div><h4>공개 대상 {len(selected)}명</h4>'
               '<ul class="batch-list">' + ''.join(f'<li class="batch-person">{_person(row)}</li>'
                                                   for row in recipients) + '</ul></div>'
               '<div><h4>학생이 볼 피드백</h4>'
               f'<p class="batch-copy" data-testid="batch-text">{escape(message)}</p>'
               '<p>선택한 학생에게만 개별 공개합니다. 학생이 다른 수신자를 볼 수 없습니다.</p>'
               '<p class="hint">10분 안에 공개하세요. 누군가 다시 제출하거나 이미 피드백을 받으면 '
               '공개를 중단하고 명단을 다시 확인합니다.</p></div></div>'
               '<div class="actions"><button type="submit" name="action" value="edit" class="secondary">'
               '대상·내용 수정</button>'
               f'<button type="submit" name="action" value="publish" data-testid="batch-publish">'
               f'{len(selected)}명에게 공개</button></div>')
    body = ('<p role="status" class="notice">아직 공개하지 않았습니다. 분반과 학생, 내용을 확인하세요.</p>'
            + _summary(course, data, scope) + ui._form(path, session, fields))
    return _page('공통 피드백 미리보기', body)


def _success(ui, course, scope, done):
    from .instructor_guidance_followup import history_link, link
    count = done['count']
    query = {'assignment_id': scope['assignment_id'], 'status': 'guidance_pending'}
    pending = results_url(ui, course, query)
    if not pending.startswith('/app'):
        pending += '?' + urlencode(query)
    focused = ''
    # Refreshing the ten-minute confirmation cannot extend the class window.
    if 'at' in done and 'proof' in done:
        token = sign_browser_value(ui.secret, _FOLLOWUP,
                                   {**{k: done[k] for k in ('at', 'count', 'proof', 'scope')},
                                    'case_filter': scope['case_filter']},
                                   lifetime_seconds=7200, now=done['iat'])
        target = ui._base(course) + '/submissions/guidance-followup?' + urlencode(
            dict(assignment_id=scope['assignment_id'], batch=token))
        _, index = parse_case_filter(scope['case_filter'])
        label = f'테스트 {index}' if index is not None else '실행 전 점검'
        focused = ('<div class="batch-focus"><h4>이번 피드백 이후 변화</h4>'
                   f'<p>방금 공개한 {count}명의 확인 응답과 재제출, {label} 통과 여부를 확인합니다.</p>'
                   '<p class="hint">현재 로그인에서 공개 후 최대 2시간 동안 열 수 있습니다.</p>'
                   f'<div class="actions"><a class="button" data-testid="batch-followup" href="{escape(target)}">'
                   f'이번 대상 {count}명 확인</a>'
                   + history_link(ui, course, scope['assignment_id']) + '</div></div>')
    return _page('공통 피드백 공개 완료',
                 f'<h3 role="status" data-testid="batch-success">{count}명에게 개별 공개했습니다.</h3>'
                 + focused + '<h4>과제 전체</h4>'
                 '<p>학생의 확인 응답은 각 제출에 기록됩니다. 새로 제출하면 이전 피드백은 해당 답안에 남습니다.</p>'
                 '<p>피드백을 수정하거나 철회하려면 학생의 제출 이력을 여세요.</p>'
                 f'<div class="actions"><a class="button secondary" href="{escape(pending)}">이 과제의 피드백 확인 대기</a>'
                 + link(ui._base(course), scope['assignment_id'])
                 + _back(ui, course, scope) + '</div>')


_REVIEW = 'instructor-guidance-review'
_COMPLETE = 'instructor-guidance-complete'
_FOLLOWUP = 'instructor-guidance-cohort'
_CHANGED = '공개 전 확인한 명단이나 내용이 달라졌거나 확인 시간이 지났습니다. 다시 미리보기로 확인하세요.'


def reopen_ticket(ui, course, assignment, session, record):
    """Issue a new short-lived link only for a record loaded for this teacher."""
    if (not ui.principal or not session or ui.principal.user_id == 'shared-instructor'
            or not can_write_guidance(ui, course) or record['actor'] != ui.principal.user_id):
        raise PlatformAccessDenied()
    binding = _fingerprint(session['sid'], ui.principal.user_id, course['course_key'],
                           assignment, record['case_filter'])
    return sign_browser_value(ui.secret, _FOLLOWUP, dict(
        at=record['at'], count=record['count'], proof=record['proof'],
        scope=binding, case_filter=record['case_filter']), lifetime_seconds=7200)


def resolve_followup(ui, course, form, session):
    """Resolve an authorized follow-up reference. Never downgrade a bad reference to all students."""
    if 'batch' not in form:
        return None
    ticket = _verified(ui, _FOLLOWUP, form['batch'])
    case = ticket.get('case_filter')
    selected = parse_case_filter(case)
    actor = ui.principal.user_id if ui.principal else 'shared-instructor'
    if (not selected or selected[0] == 'resolved' or not isinstance(form.get('assignment_id'), str)
            or ticket.get('scope') != _fingerprint(session['sid'], actor, course['course_key'],
                                                    form['assignment_id'], case)):
        return {}
    return dict(actor=actor, case_filter=case, count=ticket.get('count'),
                proof=ticket.get('proof'), at=ticket.get('at'))


def _selection(form, action):
    expected = {'assignment_id', 'case_filter', 'csrf', 'action', 'message'}
    if action in ('publish', 'edit'):
        expected.add('ticket')
    picks = form.keys() - expected
    if (action not in ('preview', 'publish', 'edit') or not expected.issubset(form)
            or not all(isinstance(value, str) for value in form.values())
            or not all(re.fullmatch(r'pick_[0-9]{1,5}', key) and
                       re.fullmatch(r'bsub_[A-Za-z0-9_-]{1,123}', form[key]) for key in picks)):
        raise ValueError('피드백을 받을 학생과 내용을 다시 확인하세요.')
    return sorted(form[key] for key in picks)


def _recover(ui, course, path, session, scope, *, draft=None, selected=()):
    # A failed write can also make a fresh audience read unavailable. Never
    # reissue the publication ticket, even if the failure happened after commit.
    body = '<p role="alert" class="notice error">피드백 명단 또는 저장 상태를 확인하지 못했습니다.</p>'
    if draft is None:
        url = path + '?' + urlencode(scope)
        body += f'<a class="button" href="{escape(url)}">명단 다시 불러오기</a>'
    else:
        body += ('<p>자동으로 다시 보내지 않습니다. 잠시 후 명단을 다시 확인하세요. '
                 '이미 피드백을 받았거나 새로 제출한 학생은 기존 선택에서 제외됩니다.</p>')
        fields = _hidden(**scope, action='edit', ticket='recover',
                         **{f'pick_{i}': sid for i, sid in enumerate(selected)})
        fields += ('<label for="batch-message">작성한 피드백</label>'
                   f'<textarea id="batch-message" name="message" autocomplete="off">{escape(draft)}</textarea>'
                   '<button type="submit" data-testid="batch-recover">명단과 작성 내용 다시 확인</button>')
        body += ui._form(path, session, fields, form_kind='guidance-recovered')
    return _page('공통 피드백 확인', body + _back(ui, course, scope), 503)


def handle(ui, course, method, form, session):
    """InstructorWeb has authenticated, checked the course grant, origin and CSRF."""
    if not can_write_guidance(ui, course):
        raise PlatformAccessDenied()
    key, assignment, case = course['course_key'], form.get('assignment_id'), form.get('case_filter')
    parsed = parse_case_filter(case)
    if (not parsed or parsed[0] == 'resolved' or not isinstance(assignment, str)
            or not re.fullmatch(r'[A-Za-z0-9_.~-]{1,128}', assignment)):
        raise PlatformNotFound()
    scope = dict(assignment_id=assignment, case_filter=case)
    state = ui._guidance_state
    actor = ui.principal.user_id if ui.principal else 'shared-instructor'
    path = ui._base(course) + '/submissions/guidance-batch'
    binding = _fingerprint(session['sid'], actor, key, assignment, case)
    if method == 'GET':
        if set(form) == scope.keys() | {'done'}:
            done = _verified(ui, _COMPLETE, form['done'])
            count = done.get('count')
            if done.get('scope') != binding or type(count) is not int or not 1 <= count <= MAX_BATCH:
                return _page('피드백 확인', '<p>완료 화면이 만료됐습니다. 제출 이력에서 확인하세요.</p>'
                             + _back(ui, course, scope), 409)
            return _success(ui, course, scope, done)
        if set(form) != set(scope):
            raise ValueError('제출·채점 현황에서 테스트 조건을 다시 선택하세요.')
        try:
            data = audience(state, key, assignment, case)
        except sqlite3.Error:
            return _recover(ui, course, path, session, scope)
        except PlatformNotFound:
            return _page('공통 피드백 확인', '<p>조건에 맞는 공개 결과가 없습니다. 최신 제출을 확인하세요.</p>'
                         + _back(ui, course, scope), 404)
        return _compose(ui, course, path, session, scope, data)

    action = form.get('action')
    selected = _selection(form, action)
    draft = form['message'].replace('\r\n', '\n').replace('\r', '\n')
    error, status = '', 200
    try:
        if not 1 <= len(selected) <= MAX_BATCH or len(set(selected)) != len(selected):
            raise ValueError(f'피드백을 받을 학생을 1명 이상 {MAX_BATCH}명 이하로 선택하세요.')
        normalized = normalize_message(draft)
        if action == 'publish':
            ticket = _verified(ui, _REVIEW, form['ticket'])
            if ticket.get('review') != _fingerprint(binding, selected, normalized):
                raise PlatformConflict(_CHANGED)
            count, stamp = publish_with_receipt(state, key, assignment, case, submission_ids=selected,
                                                message=normalized, actor=actor)
            # A refresh of the confirmation page must never replay a write.
            done = sign_browser_value(ui.secret, _COMPLETE, {'count': count, 'scope': binding, 'at': stamp,
                                                             'proof': batch_proof(selected)},
                                      lifetime_seconds=600)
            return ui._redirect(path + '?' + urlencode(dict(scope, done=done)))
    except (ValueError, PlatformConflict) as exc:
        error, status = str(exc), 409 if isinstance(exc, PlatformConflict) else 400
    except sqlite3.Error:
        return _recover(ui, course, path, session, scope, draft=draft, selected=selected)

    try:
        data = audience(state, key, assignment, case)
    except sqlite3.Error:
        return _recover(ui, course, path, session, scope, draft=draft,
                        selected=selected if not error else ())
    except PlatformNotFound:
        return _page('공통 피드백 확인', '<p class="notice error" role="alert">'
                     '현재 이 조건에 맞는 제출이 없습니다. 작성한 내용을 복사해 두고 최신 결과를 확인하세요.</p>'
                     f'<p class="batch-copy">{escape(draft)}</p>' + _back(ui, course, scope), 409)
    available = {row['submission_id'] for row in data['recipients']}
    if not error and not set(selected) <= available:
        error, status = '대상 학생의 제출이나 피드백이 변경되었습니다. 새 명단에서 다시 선택하세요.', 409
    if error or action == 'edit':
        return _compose(ui, course, path, session, scope, data, message=draft,
                        selected=set() if status == 409 else set(selected), alert=error, status=status)
    return _preview(ui, course, path, session, scope, data, normalized, selected, binding)
