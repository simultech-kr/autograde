"""Student-facing presentation of one public submission, without storage access."""
from decimal import Decimal
from html import escape

from .student_portal_view import assignment_label, deadline
from .submission_presentation import score_pair, valid_score


def _url(course, sid):
    return f'/courses/{escape(course, quote=True)}/results/{escape(sid, quote=True)}'


def _change(row, prior_score, prior_max):
    if (not valid_score(row['score'], row['max_score']) or not valid_score(prior_score, prior_max)
            or prior_max != row['max_score']):
        return ''
    delta = Decimal(str(row['score'])) - Decimal(str(prior_score))
    label = f'{delta.normalize():+f}점' if delta else '변동 없음'
    return f'<p class="attempt-change">직전 버전 {int(row["version"]) - 1} 대비 <strong>{label}</strong></p>'


def actions(course, row, prior=None):
    """Do not infer deltas across course, assignment, version or visibility gaps."""
    body = ''
    if (prior and prior['assignment_id'] == row['assignment_id'] and prior['version'] + 1 == row['version']):
        body = _change(row, prior['score'], prior['max_score'])
    links = []
    if row.get('feedback_policy') == 'score_only':
        body += '<p class="progress-hint">교수자가 총점만 공개한 과제입니다.</p>'
    elif row.get('feedback_policy') == 'details_allowed':
        label = escape(f'{assignment_label(row)} 버전 {row["version"]} 채점 상세 보기', quote=True)
        links.append(f'<a class="portal-action" href="{_url(course, row["submission_id"])}" '
                     f'aria-label="{label}">채점 상세 보기</a>')
    if row.get('previous_best_id'):
        links.append(f'<a class="portal-action" href="{_url(course, row["previous_best_id"])}">이전 최고점 제출 보기</a>')
    if note := row.get('instructor_guidance'):
        label = '확인한 교수자 피드백' if note['acknowledged_at'] else '새 교수자 피드백'
        links.append(f'<a class="portal-action" href="{_url(course, row["submission_id"])}#guidance">{label}</a>')
    if prior_note := row.get('previous_guidance_pending'):
        links.append(f'<a class="portal-action" href="{_url(course, prior_note["submission_id"])}#guidance">'
                     f'이전 제출의 미확인 피드백 {int(prior_note["count"])}건</a>')
    if links:
        body += '<div class="attempt-actions">' + ''.join(links) + '</div>'
    return body


def _location(item):
    if not item.get('path'):
        return ''
    label = escape(item['path'])
    if 'line' in item:
        label += f' · {item["line"]}행'
        if 'column' in item:
            label += f' {item["column"]}열'
    return f'<p><code>{label}</code></p>'


def _status(item):
    if item.get('status') == 'blocked':
        return '재검사 필요'
    if item.get('status') in ('partial', 'failed'):
        return '수정 필요'
    if 'score' in item:
        return '충족' if item['score'] == item['max_score'] else '수정 필요'
    return '충족' if item.get('status') == 'passed' else '안내'


def _inconsistent(item):
    if 'score' not in item:
        return False
    score, maximum = item['score'], item['max_score']
    return ((item.get('status') == 'passed' and score != maximum)
            or (item.get('status') in ('failed', 'blocked') and score != 0)
            or (item.get('status') == 'partial' and score in (0, maximum)))


def _criteria(result):
    sections = {label: [] for label in ('수정 필요', '재검사 필요', '안내', '충족')}
    for index, item in enumerate(result['rubric'].values(), 1):
        label = _status(item)
        title = escape(item.get('title') or f'평가 항목 {index}')
        points = ' · ' + score_pair(item['score'], item['max_score']) + '점' if 'score' in item else ''
        content = _location(item)
        fields = (('feedback', '채점 의견'), ('hint', '수정 힌트'))
        if label == '수정 필요' and (item.get('hint') or '').strip():
            fields = fields[::-1]
        for field, heading in fields:
            if item.get(field):
                content += f'<p><strong>{heading}</strong> {escape(item[field])}</p>'
        if label == '재검사 필요' and not item.get('hint'):
            content += '<p>앞선 오류를 수정한 뒤 IDE에서 다시 실행해 보세요.</p>'
        if _inconsistent(item):
            points += ' · 점수·판정 확인 필요'
        heading = f'<strong>{label}</strong> · {title}{points}'
        opened = '' if label == '충족' else ' open'
        sections[label].append(f'<details{opened}><summary>{heading}</summary>{content}</details>'
                               if content else f'<p>{heading}</p>')
    body = ''
    if result['rubric']:
        summary = ' · '.join(f'{label} {len(items)}' for label, items in sections.items() if items)
        if (any(_inconsistent(item) for item in result['rubric'].values()) or
                (result['score'] == result['max_score'] and (sections['수정 필요'] or sections['재검사 필요']))):
            body += '<p class="portal-help">점수와 항목별 판정이 다릅니다. 접수번호를 교수자에게 알려 확인해 주세요.</p>'
        body += (f'<section class="attempt-feedback"><h2>항목별 피드백</h2><p>{summary}</p>'
                 + ''.join(''.join(items) for items in sections.values()) + '</section>')
    if result['diagnostics']:
        labels = {'error': '오류', 'warning': '주의', 'info': '안내'}
        body += '<section class="attempt-feedback"><h2>실행 및 채점 안내</h2>'
        for item in result['diagnostics']:
            label = labels.get(item.get('severity'), '안내')
            body += f'<p><strong>{label}</strong> {escape(item["message"])}</p>' + _location(item)
        body += '</section>'
    return body or '<p class="portal-help">이 버전에는 공개된 항목별 피드백이 없습니다.</p>'


def _guidance(course, sid, note, csrf):
    body = ('<section class="attempt-feedback" id="guidance"><h2>교수자 피드백</h2>'
            f'<p>버전 {int(note["version"])}에 대한 의견 · {escape(deadline(note["updated_at"]))}</p>'
            '<p>' + escape(note['message']).replace('\n', '<br>') + '</p>')
    if note['acknowledged_at']:
        body += f'<p>교수자에게 확인을 알렸습니다 · {escape(deadline(note["acknowledged_at"]))}</p>'
    elif csrf:
        body += (f'<form method="post" action="{_url(course, sid)}/guidance/acknowledge">'
                 f'<input type="hidden" name="csrf" value="{escape(csrf, quote=True)}">'
                 f'<input type="hidden" name="revision" value="{int(note["revision"])}">'
                 '<p>확인하면 교수자에게 확인 시각이 전달됩니다. 점수는 바뀌지 않습니다.</p>'
                 '<button type="submit">확인했어요</button></form>')
    return body + '</section>'


def render(course, row, payload, *, csrf=None):
    version = int(row['version'])
    current = row['newest_order'] == 1
    label = '최신 공식 제출' if current else '이전 공식 제출'
    anchor = ('current-' if current else 'history-') + row['submission_id']
    back = f'/courses/{escape(course, quote=True)}/results#{escape(anchor, quote=True)}'
    body = (f'<article class="attempt-overview"><h2>{escape(assignment_label(row))}</h2>'
            f'<p>{label} · 버전 {version} · {escape(deadline(row["received_at"]))}</p>'
            f'<strong class="attempt-total">{score_pair(row["score"], row["max_score"])}점</strong>'
            + _change(row, row['prior_score'], row['prior_max_score']) + '</article>')
    if payload['feedback_available']:
        if note := payload.get('instructor_guidance'):
            body += _guidance(course, row['submission_id'], note, csrf)
        body += _criteria(payload['result'])
    else:
        body += '<p class="portal-help">교수자가 총점만 공개한 과제입니다.</p>'
    body += '<nav class="attempt-actions" aria-label="같은 과제의 공개된 제출">'
    if row['prior_id']:
        body += f'<a class="portal-action" href="{_url(course, row["prior_id"])}">← 이전 버전 {version - 1}</a>'
    if row['following_id']:
        body += f'<a class="portal-action" href="{_url(course, row["following_id"])}">다음 버전 {version + 1} →</a>'
    body += f'<a class="portal-action" href="{back}">내 점수 목록</a></nav>'
    return body + f'<p class="progress-hint">접수번호: <code>{escape(row["submission_id"])}</code></p>'
