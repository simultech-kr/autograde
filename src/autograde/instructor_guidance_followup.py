"""Read-only instructor follow-up. Keep student identity and feedback out of filter URLs."""
from decimal import Decimal
from html import escape
import re
import sqlite3
from urllib.parse import quote, urlencode

from .course_labels import course_location_label
from .guidance_followup import read_followup
from .instructor_case_insights import FILTER_LABELS, parse_case_filter
from .instructor_navigation import results_url
from .instructor_page import InstructorPageFragment
from .instructor_submission_guidance import can_write_guidance
from .platform_state import PlatformAccessDenied, PlatformNotFound
from .submission_review import _time


_TITLE = '피드백 이후 변화'
_SIZE = 20
_FILTERS = {'all': '피드백 대상', 'waiting': '재제출 대기', 'unconfirmed': '확인 응답 없음',
            'pending': '결과 대기', 'review': '점검 필요', 'improved': '점수 상승'}
_BATCH_TITLE = '이번 피드백 이후 변화'
_HISTORY_TITLE = '내가 보낸 공통 피드백'
_HISTORY_SIZE = 10
_SUMMARY = {'all': '피드백 대상', 'confirmed': '학생 확인', 'resubmitted': '재제출',
            'passed': '해당 항목 통과', 'review': '다시 살펴보기'}
_MORE = {k: _FILTERS[k] for k in ('unconfirmed', 'waiting', 'pending', 'improved')}
_FOCUS = {'passed': '통과', 'failed': '실패', 'blocked': '미검사', 'unknown': '판정 확인 필요'}
_STATUS = {'waiting': '재제출 대기', 'pending': '결과 대기', 'attention': '제출 상태 점검',
           'improved': '점수 상승', 'same': '점수 유지', 'declined': '점수 하락'}
_STYLE = """
.followup{overflow-wrap:anywhere;font-variant-numeric:tabular-nums;line-height:1.6}
.followup h3,.followup h4,.followup p{margin:0}
.followup .fu-head,.followup .fu-tools{display:flex;align-items:center;flex-wrap:wrap;gap:.6rem}
.followup .fu-head{justify-content:space-between;gap:1rem}
.followup .fu-head h3{font-size:1.2rem}
.followup .fu-head+p{margin-top:.65rem}
.followup .fu-help{color:var(--muted);font-size:.9rem}
.followup .fu-tabs{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:.5rem;margin:1.3rem 0 .7rem}
.followup .fu-tabs a{padding:.75rem;border:1px solid var(--border);display:flex;flex-direction:column;
 text-decoration:none;font-weight:600;color:inherit;line-height:1.4;min-height:44px;justify-content:space-between}
.followup .fu-tabs strong{font-size:1.5rem;margin-top:.2rem}
.followup .fu-tabs a:hover,.followup .fu-tabs [aria-current]{color:var(--accent);
 background:var(--secondary);border-color:var(--accent);box-shadow:inset 0 -3px var(--accent)}
.followup .fu-list{margin-top:1.2rem;border-top:1px solid var(--border)}
.followup .fu-entry{display:grid;grid-template-columns:minmax(7rem,1fr) minmax(15rem,1.55fr)
 minmax(16rem,2fr) minmax(8rem,.85fr);align-items:start;gap:1rem;padding:1.25rem 0;
 border-bottom:1px solid var(--border)}
.followup .fu-entry h4,.followup .fu-score{font-size:1.1rem;font-weight:700;line-height:1.6}
.followup .fu-tag{font-weight:650}
.followup .fu-delta{display:inline-block;background:var(--secondary);padding:0 .4rem;margin-left:.15rem}
.followup [data-state="improved"] .fu-delta{color:var(--accent)}
.followup .fu-tests{font-size:.92rem;margin-top:.35rem}
.followup .fu-links{display:flex;flex-direction:column;align-items:stretch;gap:.5rem}
.followup a.button{margin:0;white-space:normal;text-align:center;min-height:44px}
.followup .fu-empty{margin:1rem 0}
.followup .fu-pages{margin-top:1rem;justify-content:center}
.followup .fu-topic{border-left:.25rem solid var(--accent);padding:.4rem .9rem;margin:.95rem 0}
.followup .fu-topic p+p{margin-top:.25rem}
.followup .fu-explain{padding:0;margin:0;border:0}
.followup .fu-explain summary{width:fit-content;cursor:pointer;min-height:44px;padding:.55rem 0;color:var(--accent)}
.followup .fu-explain[open]{padding-bottom:.65rem}
.followup .fu-explain p{max-width:56rem;margin-bottom:.35rem}
.followup .fu-batch{grid-template-columns:repeat(5,minmax(0,1fr))}
.followup .fu-extra{display:flex;flex-wrap:wrap;gap:.4rem;margin:.6rem 0}
.followup .fu-extra a{display:inline-flex;align-items:center;gap:.45rem;min-height:44px;
 padding:.35rem .7rem;border:1px solid var(--border);text-decoration:none;color:inherit}
.followup .fu-extra a:hover,.followup .fu-extra [aria-current]{border-color:var(--accent);
 background:var(--secondary);color:var(--accent);box-shadow:inset 0 -3px var(--accent)}
.followup .fu-focus{font-weight:700}
.followup [data-focus="passed"] .fu-focus{color:var(--accent)}
.followup .fu-entry>*{min-width:0}
.followup .fu-history{list-style:none;padding:0;margin:1rem 0;border-top:1px solid var(--border)}
.followup .fu-history li{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;
 gap:.75rem;padding:1rem 0;border-bottom:1px solid var(--border)}
.followup .fu-history strong{font-size:1.05rem}
.followup .fu-history a{display:inline-flex;align-items:center;justify-content:center}
.followup .fu-history p{margin:.2rem 0 0}
@media(max-width:1160px){
 .followup .fu-tabs{grid-template-columns:repeat(3,minmax(0,1fr))}
 .followup .fu-entry{grid-template-columns:1fr 1fr}
 .followup .fu-links{flex-direction:row;flex-wrap:wrap}}
@media(max-width:680px){
 .followup .fu-tabs{grid-template-columns:repeat(2,minmax(0,1fr));gap:.4rem}
 .followup .fu-tabs a{font-size:.875rem;padding:.55rem}
 .followup .fu-tabs strong{font-size:1.2rem}
 .followup .fu-tabs.fu-batch{margin:.75rem 0 .5rem}
 .followup .fu-batch a{flex-direction:row;align-items:center;gap:.2rem;flex-wrap:wrap;padding:.45rem}
 .followup .fu-batch a:first-child{grid-column:1/-1}
 .followup .fu-batch strong{font-size:1.05rem;margin:0}
 .followup .fu-extra{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .followup .fu-extra a{justify-content:space-between;font-size:.875rem;padding:.4rem;flex-wrap:wrap;gap:.1rem}
 .followup .fu-topic{padding:.25rem .65rem;margin:.65rem 0}
 .followup .fu-list{margin-top:.25rem}
 .followup .fu-entry{grid-template-columns:minmax(0,1fr);gap:.55rem}
 .followup .fu-id{display:flex;gap:.75rem;align-items:baseline;flex-wrap:wrap}}
"""


def _url(base, assignment, view='all', page=1, *, token=None):
    params = {'assignment_id': assignment}
    if token:
        params['batch'] = token
    if view != 'all':
        params['view'] = view
    if page != 1:
        params['page'] = page
    return escape(base + '/submissions/guidance-followup?' + urlencode(params))


def link(base, assignment):
    return (f'<a class="button secondary" data-testid="guidance-followup" href="{_url(base, assignment)}" '
            f'target="_blank" rel="noopener noreferrer" aria-label="{_TITLE} (새 탭)">{_TITLE} ↗</a>')


def history_link(ui, course, assignment):
    if not ui.principal or ui.principal.user_id == 'shared-instructor':
        return ''
    url = _url(ui._base(course), assignment, 'groups')
    return (f'<a class="button secondary" data-testid="followup-history" href="{url}">'
            f'{_HISTORY_TITLE}</a>')


def _history(ui, course, assignment, session, page, controls):
    from .guidance_followup import recent_batches
    from .instructor_batch_guidance import reopen_ticket

    if not session or not ui.principal or ui.principal.user_id == 'shared-instructor':
        raise PlatformAccessDenied()
    data = recent_batches(ui._guidance_state, course['course_key'], assignment, ui.principal.user_id,
                          offset=(page - 1) * _HISTORY_SIZE, limit=_HISTORY_SIZE + 1)
    base = ui._base(course)
    rows = []
    for number, item in enumerate(data['groups'][:_HISTORY_SIZE], start=1):
        kind, index = parse_case_filter(item['case_filter'])
        topic = '실행 전 점검 · 실패' if kind == 'precheck' else f'테스트 {index} · {FILTER_LABELS[kind]}'
        published = _time(item['at'])
        ticket = reopen_ticket(ui, course, assignment, session, item)
        dest = _url(base, assignment, token=ticket)
        rows.append(f'<li><div><strong>{topic}</strong><p class="fu-help" id="fu-date-{number}">{published} 공개</p></div>'
                    f'<a class="button" href="{dest}" data-testid="followup-reopen" '
                    f'aria-label="{topic} · {item["count"]}명 변화 보기" aria-describedby="fu-date-{number}">'
                    f'{item["count"]}명 변화 보기</a></li>')
    nav = []
    if page > 1:
        nav.append(f'<a class="button secondary" href="{_url(base, assignment, "groups", page-1)}">이전 기록</a>')
    if len(data['groups']) > _HISTORY_SIZE:
        nav.append(f'<a class="button secondary" href="{_url(base, assignment, "groups", page+1)}">다음 기록</a>')
    body = ('<ul class="fu-history" data-testid="followup-history-list">' + ''.join(rows) + '</ul>' if rows
            else '<p class="fu-empty" role="status">이 페이지에 다시 열 수 있는 공개 기록이 없습니다.</p>')
    return (f'<div class="fu-head"><div><p class="fu-help">{escape(course_location_label(course))}</p>'
            f'<h3>{escape(data["title"])}</h3></div>{controls}</div>'
            '<p>공개 시각과 항목을 선택하면 당시 피드백을 받은 학생의 최신 제출과 비교합니다.</p>'
            '<p class="fu-help">기능 도입 후 이 계정으로 보낸 공통 피드백만 표시합니다. 피드백을 수정하거나 '
            '철회한 경우, 수강생 또는 공개 상태가 달라진 경우에는 명단을 다시 열 수 없습니다.</p>'
            + body + '<div class="fu-tools">' + ''.join(nav) + '</div>')


def _matches(row, *, scoped=False):
    groups = {'all', row['status']}
    if not row['acknowledged_at']:
        groups.add('unconfirmed')
    if scoped:
        if row['acknowledged_at']:
            groups.add('confirmed')
        if row['latest_received_at']:
            groups.add('resubmitted')
        # A gain on other questions does not settle the condition that prompted this note.
        if row['delta'] is not None and row['focus'] == 'passed':
            groups.add('passed')
        elif row['delta'] is not None or row['status'] == 'attention':
            groups.add('review')
    elif row['status'] in ('declined', 'same', 'attention') or row['repeated'] or row['regressed']:
        groups.add('review')
    return groups


def _status(row):
    if row['status'] == 'waiting':
        return '피드백 공개 후 새 제출이 없습니다.'
    if row['status'] == 'pending':
        return '채점과 점수 공개가 끝나면 비교할 수 있습니다.'
    if row['status'] == 'attention':
        return '제출·채점 현황에서 최신 접수 상태를 확인하세요.'
    return ''


def _points(value):
    return str(int(value)) if int(value) == value else str(value)


def _entry(base, row, topic=None):
    status = row['status']
    ack, received = row['acknowledged_at'], row['latest_received_at']
    confirmation = '확인 응답 없음'
    if ack:
        confirmation = ('재제출 후 확인' if received and ack > received else '학생 확인') + ' · ' + _time(ack)
    sid = quote(row['submission_id'], safe='')
    review = escape(base + '/submissions/')
    actions = (f'<a class="button secondary" href="{review}{sid}#submission-guidance" '
               'target="_blank" rel="noopener noreferrer">피드백 답안</a>')
    score = f'#{row["version"]} · {_points(row["score"])}점'
    detail = f'<p class="fu-help">{_status(row)}</p>'
    if row['delta'] is not None:
        newer = quote(row['latest_id'], safe='')
        change = Decimal(str(row['latest_score'])) - Decimal(str(row['score']))
        delta = ('+' if change > 0 else '') + _points(change.normalize()) if change else '±0'
        score += (f' → #{row["latest_version"]} · {_points(row["latest_score"])}점 '
                  f'<span class="fu-delta">{delta}점</span>')
        actions = (f'<a class="button" data-testid="followup-compare" href="{review}{newer}/compare/{sid}" '
                   'target="_blank" rel="noopener noreferrer">코드 비교</a>' + actions)
        detail = ''.join(f'<p class="fu-tests"><b>{label}</b> · 테스트 '
                         + ', '.join(map(str, row[key])) + '</p>'
                         for key, label in (('repeated', '다시 실패'), ('regressed', '새로 실패'),
                                            ('resolved', '이번에 통과')) if row[key])
    timing = f'<p class="fu-help">공개 · {_time(row["updated_at"])}</p><p>{confirmation}</p>'
    if received:
        timing += f'<p class="fu-help">재제출 · {_time(received)}</p>'
    focus = marker = ''
    if topic:
        outcome = row['focus'] if row['delta'] is not None else status
        if row['delta'] is not None:
            outcome = outcome if outcome in _FOCUS else 'unknown'
            focus = (f'<p class="fu-focus" data-testid="followup-focus">'
                     f'{topic} · {_FOCUS[outcome]}</p>')
        marker = f' data-focus="{outcome}"'
    return (f'<article class="fu-entry" data-testid="followup-row" data-state="{status}"{marker}>'
            f'<div class="fu-id"><h4>{escape(row["student_key"])}</h4><p class="fu-tag">{_STATUS[status]}</p></div>'
            f'<div>{timing}</div><div>{focus}<p class="fu-score">{score}</p>{detail}</div>'
            f'<div class="fu-links">{actions}</div></article>')


def _list(base, assignment, rows, view, page, *, token=None, topic=None):
    groups = [(r, _matches(r, scoped=bool(token))) for r in rows]

    def tabs(options):
        links = []
        for key, label in options.items():
            current = ' aria-current="page"' if key == view else ''
            url = _url(base, assignment, key, token=token)
            count = sum(key in tags for _, tags in groups)
            links.append(f'<a href="{url}" data-filter="{key}"{current}>{label}<strong>{count}명</strong></a>')
        return ''.join(links)

    if token:
        filters = (f'<div class="fu-tabs fu-batch" data-testid="batch-followup-summary" role="navigation" '
                   f'aria-label="이번 피드백 대상 필터">{tabs(_SUMMARY)}</div>'
                   f'<div class="fu-extra" role="navigation" aria-label="추가 필터">{tabs(_MORE)}</div>'
                   '<details class="fu-explain fu-help"><summary>집계 기준과 조회 기한</summary>'
                   '<p>학생 확인은 학생이 확인 버튼을 누른 기록입니다. 한 학생이 여러 조건에 해당할 수 있습니다.</p>'
                   '<p>‘다시 살펴보기’에는 해당 항목이 실패·미검사·판정 불가인 학생과 제출 상태 점검이 필요한 학생이 '
                   '표시됩니다. 점수 변화는 과제 전체 기준입니다.</p>'
                   '<p>이 링크는 발급 후 같은 로그인에서 최대 2시간 동안 조회할 수 있습니다.</p></details>')
    else:
        filters = (f'<div class="fu-tabs" role="navigation" aria-label="피드백 대상 필터">{tabs(_FILTERS)}</div>'
                   '<p class="fu-help">한 학생이 여러 조건에 해당할 수 있습니다. 점수가 오르지 않았거나 반복·신규 실패, '
                   '접수·채점 오류가 있는 학생을 ‘점검 필요’로 분류합니다.</p>')
    groups.sort(key=lambda pair: ('review' not in pair[1], pair[0]['status'] == 'improved', pair[0]['student_key']))
    selected = [row for row, tags in groups if view in tags]
    pages = max(1, (len(selected) + _SIZE - 1) // _SIZE)
    page = min(pages, page)
    start = (page - 1) * _SIZE
    content = ''.join(_entry(base, r, topic) for r in selected[start:start + _SIZE])
    if not rows:
        content = ('<p class="fu-empty">현재 수강생에게 공개한 피드백이 없습니다. 제출·채점 현황에서 '
                   '학생의 공개된 답안에 피드백을 남기면 여기에서 변화를 확인할 수 있습니다.</p>')
    elif not selected:
        content = '<p class="fu-empty">이 조건에 해당하는 학생이 없습니다. ‘피드백 대상’에서 전체를 확인하세요.</p>'
    if pages > 1:
        links = ''
        for index, text in ((page - 1, '이전'), (page, f'{page} / {pages}'), (page + 1, '다음')):
            if index == page:
                links += f'<span>{text}</span>'
            elif 1 <= index <= pages:
                url = _url(base, assignment, view, index, token=token)
                links += f'<a class="button secondary" href="{url}">{text}</a>'
        content += f'<div class="fu-tools fu-pages" role="navigation" aria-label="학생 목록 페이지">{links}</div>'
    return filters + f'<div class="fu-list">{content}</div>'


def _batch_intro(batch, data):
    kind, index = parse_case_filter(batch['case_filter'])
    topic = '실행 전 점검' if kind == 'precheck' else f'테스트 {index}'
    original = '실패' if kind == 'precheck' else FILTER_LABELS[kind]
    evaluation = f'<p>{escape(data["evaluation"])}</p>' if data.get('evaluation') else ''
    intro = (f'<div class="fu-topic" data-testid="followup-topic"><p><strong>피드백 당시 · {topic} · {original}</strong>'
             f' · {_time(batch["at"])} 공개</p>{evaluation}</div>'
             '<p>이번에 선택한 학생의 피드백 당시 답안과 최신 제출을 비교합니다.</p>')
    return topic, intro


def handle(ui, course, form, *, batch=None, session=None):
    if not can_write_guidance(ui, course):
        raise PlatformAccessDenied()
    assignment = form.get('assignment_id', '')
    view, page = form.get('view', 'all'), form.get('page', '1')
    scoped = batch is not None
    history = view == 'groups' and not scoped
    if (scoped != ('batch' in form) or form.keys() - {'assignment_id', 'view', 'page', 'batch'}
            or not all(isinstance(v, str) for v in form.values())
            or not re.fullmatch(r'[A-Za-z0-9_.~-]{1,128}', assignment)
            or (not history and view not in (_SUMMARY | _MORE if scoped else _FILTERS))
            or not re.fullmatch(r'[1-9][0-9]{0,5}', page)):
        raise ValueError('과제와 조회 조건을 확인하세요.')
    token = form.get('batch')
    base = ui._base(course)
    scope = {'assignment_id': assignment}
    target = results_url(ui, course, scope)
    if not target.startswith('/app'):
        target += '?' + urlencode(scope)
    back = (f'<a class="button secondary" data-testid="followup-back" '
            f'href="{escape(target)}">제출·채점 현황으로</a>')
    if scoped or history:
        back = (f'<a class="button secondary" data-testid="followup-all" href="{_url(base, assignment)}">'
                '과제 전체 피드백 보기</a>') + back
    if not history:
        back = history_link(ui, course, assignment) + back
    refresh = _url(base, assignment, view, int(page), token=token)
    controls = (f'<div class="fu-tools">{back}<a class="button secondary" data-testid="followup-refresh" '
                f'href="{refresh}">새로고침</a></div>')
    status = 200
    try:
        if history:
            content = _history(ui, course, assignment, session, int(page), controls)
        elif scoped:
            if not token or not batch:
                raise PlatformNotFound()
            data = read_followup(ui._guidance_state, course['course_key'], assignment, batch=batch)
        else:
            data = read_followup(ui._guidance_state, course['course_key'], assignment)
    except PlatformNotFound:
        status = 404
        if scoped:
            content = ('<p role="alert">이번 피드백 목록을 열 수 없습니다.</p>'
                       '<p>링크가 만료되었거나 수강 명단, 피드백 또는 결과 공개 상태가 달라졌을 수 있습니다.</p>'
                       '<p>발급 후 같은 로그인 세션에서 최대 2시간 동안만 제공됩니다. '
                       '과제 전체 피드백 보기에서 학생별 최신 피드백을 확인하세요.</p>'
                       f'<div class="fu-tools">{back}</div>')
        else:
            content = ('<p>이 과제에서 공개된 피드백을 조회할 수 없습니다. 과제와 결과 공개 설정을 확인하세요.</p>'
                       + controls)
    except sqlite3.Error:
        status = 503
        content = ('<p role="alert">피드백을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.</p>' + controls)
    else:
        if not history:
            topic, intro = _batch_intro(batch, data) if scoped else (
                None, '<p>학생별로 가장 최근에 공개한 피드백의 답안과 그 뒤의 최신 제출을 비교합니다.</p>'
                      '<p class="fu-help">학생 확인은 확인 버튼을 누른 시각입니다. 재제출과 별도로 기록됩니다.</p>')
            content = (f'<div class="fu-head"><div><p class="fu-help">{escape(course_location_label(course))}</p>'
                       f'<h3>{escape(data["title"])}</h3></div>{controls}</div>'
                       + intro + _list(base, assignment, data['rows'], view, int(page), token=token, topic=topic))
    return InstructorPageFragment(_BATCH_TITLE if scoped else _HISTORY_TITLE if history else _TITLE,
                                  '<section class="ui-panel followup">' + content + '</section>',
                                  status, _STYLE)
