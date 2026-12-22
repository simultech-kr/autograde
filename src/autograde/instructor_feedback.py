"""Render a single receipt's student-visible assessment alongside its source.

Only the instructor review uses this view. Never derive hints or line numbers
from the assignment definition, another attempt or untrusted code.
"""
from html import escape
import re

from .submission_presentation import score_pair
from .instructor_responsive import result_table


_LABELS = {'failed': '실패', 'partial': '부분 통과', 'blocked': '미검사', 'passed': '통과'}
_MAX_MARKUP = 256 * 1024


def _transition(before, after):
    if 'blocked' in (before, after):
        return '미검사 포함'
    if before == 'passed':
        return '계속 통과' if after == 'passed' else '다시 확인'
    if after == 'passed':
        return '새로 통과'
    if before == after == 'failed':
        return '연속 실패'
    return '부분 통과 포함'


def _case_mark(item):
    label = escape(_LABELS[item['status']])
    if 'score' in item:
        label += ' <span>' + escape(score_pair(item['score'], item['max_score'])) + '점</span>'
    return label


def _objective(item):
    # The fixed-stdio grader includes a student-visible objective on its own
    # line. Ignore all other feedback, including even public I/O examples.
    lines = [s.removeprefix('평가 요소: ').strip() for s in item.get('feedback', '').splitlines()
             if s.startswith('평가 요소: ')]
    if len(lines) == 1 and len(lines[0]) <= 240:
        return lines[0]
    return ''


def render_case_changes(previous, current):
    """Compare validated case results within one immutable release, without any grading input."""
    unavailable = '<p>두 제출에서 학생에게 공개된 평가 항목이 일치할 때 결과 변화를 볼 수 있습니다.</p>'
    if any(row.get('feedback_state') != 'available' or not row.get('public_feedback')
           for row in (previous, current)) or previous['max_score'] != current['max_score']:
        return unavailable
    old, new = (r['public_feedback']['rubric'] for r in (previous, current))
    # A compile check is a prerequisite, not a scored example. Never infer
    # failures from missing or blocked cases, or match cases by title alone.
    keys = sorted((key for key in old if key.startswith('case_')), key=_order)
    if (not keys or len(keys) > 50 or set(keys) != {k for k in new if k.startswith('case_')}
            or keys != [f'case_{i+1}' for i in range(len(keys))]):
        return unavailable
    groups = {key: [] for key in ('다시 확인', '연속 실패', '부분 통과 포함', '미검사 포함', '새로 통과', '계속 통과')}
    for index, key in enumerate(keys, 1):
        before, after = old[key], new[key]
        if (any(before.get(field) != after.get(field) for field in ('title', 'max_score'))
                or any(item.get('status') not in _LABELS for item in (before, after))):
            return unavailable
        name = escape(after.get('title') or f'평가 항목 {index}')
        objective = _objective(after)
        if objective and objective == _objective(before):
            name += f'<div class="change-objective">{escape(objective)}</div>'
        change = _transition(before['status'], after['status'])
        tone = {'새로 통과': 'resolved', '다시 확인': 'check-again', '연속 실패': 'check-again'}.get(change, '')
        groups[change].append((name, _case_mark(before), _case_mark(after), f'<strong class="{tone}">{change}</strong>'))
    counts = ' · '.join(f'{k} {len(v)}개' for k, v in groups.items() if v)
    rows = [row for group in groups.values() for row in group]
    summary = ('<section class="case-changes" data-testid="submission-case-changes" aria-labelledby="case-change-title">'
               f'<h2 id="case-change-title">평가 항목 변화</h2><p>{counts}</p>')
    if groups['미검사 포함']:
        summary += '<p>한 번이라도 실행하지 못한 항목은 통과·실패 변화에서 제외했습니다.</p>'
    if len(rows) > 8:
        summary += '<details><summary>평가 항목 ' + str(len(rows)) + '개 모두 보기</summary>'
    summary += result_table(('평가 항목', '이전 제출', '현재 제출', '변화'), rows, '학생에게 공개된 평가 결과 비교')
    return summary + ('</details>' if len(rows) > 8 else '') + '</section>'


def _order(key):
    # Rubric JSON object order can put case_10 before case_2.
    case = re.fullmatch('case_([0-9]{1,5})', key)
    if key == 'compile':
        return 0, 0
    if case:
        return 1, int(case[1])
    return 2, 0


def _detail(key, item, location, *, expanded=False):
    case = re.fullmatch('case_([1-9]|[1-4][0-9]|50)', key)
    anchor = f' id="review-case-{case[1]}" tabindex="-1"' if case else ''
    status = item.get('status')
    label = _LABELS.get(status, '평가')
    title = escape(item.get('title') or '평가 항목')
    points = score_pair(item['score'], item['max_score']) + '점' if 'score' in item else ''
    summary = (f'<span class="review-tag {status or ""}">{label}</span><strong>{title}</strong>'
               f'<span class="review-points">{points}</span>')
    more = location(item)
    if item.get('feedback'):
        more += f'<p class="review-message">{escape(item["feedback"])}</p>'
    if item.get('hint'):
        more += f'<div class="review-guide"><b>수정 힌트</b><p>{escape(item["hint"])}</p></div>'
    if not more:
        return f'<div class="review-fact"{anchor}>{summary}</div>'
    return (f'<details class="review-item"{" open" if expanded else ""}><summary>{summary}</summary>'
            f'<div class="review-detail"{anchor}>{more}</div></details>')


def _diagnostics(feedback, location):
    # Python checks publish the same position and hint through the IDE's
    # diagnostic channel. Keep additional diagnostics, not duplicate advice.
    known = {(v.get('path'), v.get('line'), v.get('column'), v['hint'])
             for v in feedback['rubric'].values() if v.get('hint')}
    for item in feedback['diagnostics']:
        position = item.get('path'), item.get('line'), item.get('column')
        message = item['message']
        if (*position, message) in known or (*position, message.partition(' · ')[2]) in known:
            continue
        yield f'<div class="review-diagnostic">{location(item)}<p>{escape(message)}</p></div>'


def render_feedback(row, location):
    """Use only the validated public projection for this receipt."""
    feedback = row.get('public_feedback')
    state = row.get('feedback_state')
    if not feedback or state != 'available':
        message = {
            'pending': '이 접수의 결과는 아직 공개되지 않았습니다.',
            'score_only': '이 과제는 학생에게 점수만 공개합니다.',
        }.get(state, '이 접수에서 확인할 수 있는 학생 공개 피드백이 없습니다.')
        return f'<p class="review-note">{message}</p>'

    rubric = feedback['rubric']
    keys = sorted(rubric, key=_order)
    # Direct exercises include a non-scoring precheck. Do not count it as
    # an extra test or treat a blocked test as another failed assertion.
    precheck = ('compile' in rubric and 'max_score' not in rubric['compile'] and len(keys) > 1
                and all(_order(k)[0] == 1 for k in keys[1:]))
    if precheck:
        keys.remove('compile')
    by_status = {status: [k for k in keys if rubric[k].get('status') == status] for status in _LABELS}
    problems = by_status['failed'] + by_status['partial']
    remaining = [k for k in keys if rubric[k].get('status') not in _LABELS]
    body = ['<div class="review-panel" data-testid="submission-feedback" aria-labelledby="review-heading">',
            '<h3 id="review-heading">학생에게 공개된 피드백</h3>']
    # Group repeated messages, particularly when a syntax error blocks every test.
    summary = [f'{_LABELS[k]} {len(v)}' for k, v in by_status.items() if v]
    if precheck:
        summary.insert(0, f'테스트 {len(keys)}개')
    if summary:
        body.append('<p class="review-counts">' + ' · '.join(summary) + '</p>')

    size = 0
    truncated = False

    def append(markup):
        nonlocal size, truncated
        size += len(markup.encode('utf-8'))
        if size > _MAX_MARKUP:
            truncated = True
            return False
        body.append(markup)
        return True

    if precheck:
        check = rubric['compile']
        append(_detail('compile', check, location, expanded=check.get('status') != 'passed'))
    if by_status['blocked']:
        body.append('<p class="review-note">미검사는 실행하지 못한 항목입니다. 실패 건수에서 제외합니다.</p>')
    for i, key in enumerate(problems):
        if not append(_detail(key, rubric[key], location, expanded=i < 2)):
            break
    for html in _diagnostics(feedback, location):
        if not append(html):
            break
    for i, key in enumerate(remaining):
        if not append(_detail(key, rubric[key], location, expanded=not problems and i == 0)):
            break
    for status in ('blocked', 'passed'):
        group = by_status[status]
        if not group or truncated:
            continue
        expanded = len(group) == len(keys) <= 6 and status == 'passed'
        body.append(f'<details class="review-group"{" open" if expanded else ""}><summary>{_LABELS[status]} 항목 {len(group)}개</summary>')
        for key in group:
            if not append(_detail(key, rubric[key], location)):
                break
        body.append('</details>')
    if truncated:
        body.append('<p class="review-note">표시 한도에 도달해 일부 평가 항목을 생략했습니다.</p>')
    return ''.join(body) + '</div>'


REVIEW_CSS = """
.review-head,.review-panel,.review-note,.review-files{overflow-wrap:anywhere;word-break:keep-all}
.review-head,.review-panel,.review-files{padding:20px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-md)}
.review-head{display:flex;align-items:center;flex-wrap:wrap;gap:16px;justify-content:space-between}
.review-head h2,.review-panel h3,.review-files h3{font-size:1.05rem;line-height:1.5;margin:0}
.review-head p,.review-panel p,.review-files p{margin:6px 0 0}
.review-head time,.review-score span,.review-note,.review-counts,.review-files p,.review-source .hint{font-size:.875rem;color:var(--muted);line-height:1.6}
.review-score{display:flex;align-items:stretch;flex-wrap:wrap;gap:20px;font-variant-numeric:tabular-nums}
.review-score strong{display:block;font-size:1.25rem;line-height:1.4}
.review-score>div:first-child strong{color:var(--link)}
.review-workbench{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.12fr);gap:16px;align-items:start;margin:16px 0}
.review-panel{min-width:0}
.review-panel .review-counts{margin:6px 0 12px;font-weight:600}
.review-panel details{border:0;border-top:1px solid var(--border);background:none;margin:0;padding:0}
.review-panel summary,.review-fact{display:flex;align-items:center;gap:8px;list-style:none;min-height:var(--control-target);padding:12px 0;font-size:.9375rem}
.review-panel summary::-webkit-details-marker{display:none}
.review-panel summary:after{content:'+';font-size:1.25rem;line-height:1;margin-left:auto;color:var(--link)}
.review-panel details[open]>summary:after{content:'−'}
.review-panel summary:hover,.review-panel summary:focus-visible{background:var(--soft)}
.review-panel .review-note{margin:8px 0 16px}
.review-tag{padding:3px 8px;border-radius:var(--radius-sm);font-size:.8rem;background:var(--surface-raised);color:var(--muted);flex:none;font-weight:650}
.review-tag.failed{color:var(--error);background:var(--error-bg)}
.review-tag.partial{color:var(--warning);background:var(--warning-bg)}
.review-tag.passed{color:var(--success);background:var(--success-bg)}
.review-points{margin-left:auto;color:var(--muted);font-size:.875rem;font-variant-numeric:tabular-nums}
.review-item summary:after{margin-left:2px}
.review-message,.review-guide p,.review-diagnostic p{white-space:pre-wrap;unicode-bidi:plaintext}
.review-detail,.review-diagnostic{padding-bottom:16px;font-size:.9375rem;line-height:1.6}
.review-detail[id],.review-fact[id]{scroll-margin-block:10rem}
.review-item:has(>.review-detail:target),.review-fact:target{box-shadow:inset 3px 0 var(--accent);padding-inline-start:12px}
.review-detail:target:focus{outline:2px solid var(--focus);outline-offset:3px}
.review-guide{margin-top:12px;background:var(--soft);padding:12px 16px;border-inline-start:3px solid var(--accent)}
.review-guide b{font-size:.8125rem;color:var(--link)}
.review-panel a,.review-head a{display:inline-flex;align-items:center;min-height:var(--control-target);font-size:.9rem}
.review-location{font:600 .875rem var(--font-mono);color:var(--link)}
.review-panel .source-code{max-height:60vh;padding:12px;margin:12px 0;background:var(--surface-raised)}
.review-hit{display:inline-block;min-width:100%;scroll-margin-block:5rem;background:var(--warning-bg);color:var(--warning);box-shadow:inset 3px 0 var(--warning)}
.review-hit:target,.review-hit:focus{outline:2px solid var(--focus);outline-offset:1px}
.review-source{scroll-margin-top:5rem}
@media(min-width:1081px) and (min-height:740px){.review-source{position:sticky;top:5rem}}
.review-file-title{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.review-file-title code{font:600 .95rem var(--font-mono);color:var(--text)}
.review-files{margin-top:16px}
@media(max-width:1080px){.review-workbench{grid-template-columns:minmax(0,1fr)}}
@media(max-width:600px){.review-panel,.review-head,.review-files{padding:14px}.review-score{gap:16px}
 .review-head h2,.review-panel h3{font-size:1rem}.review-panel .source-code{padding:8px}.review-panel .source-code code{font-size:.8125rem}}
"""
