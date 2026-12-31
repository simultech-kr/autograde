"""Recent classroom checks for personal administrators. No persistent application records."""
from datetime import timezone
from html import escape
from typing import NamedTuple

from .operations_readiness_view import CHECK_IDS, CHECK_STATES, time_label
from .operations_reasons import selected, reason_labels
from .operations_support import _CHECKS
from .platform_events import _write_event


STAGES = {
    'next': 'Next.js', 'external': '외부 연결', 'portal': '포털', 'engine': '채점 엔진',
    'image': '검증 이미지', 'python': '예제 채점', 'exports': '임시 ZIP', 'local': '서버 집계',
}
LIMIT = 10
PATH = '/instructor/operations/readiness/history'
TITLE = '수업 준비 점검 이력'


class Check(NamedTuple):
    key: str
    state: str
    reasons: tuple[str, ...]


class Entry(NamedTuple):
    checked_at: str
    elapsed_ms: int
    python_requested: bool
    checks: tuple[Check, ...]
    timings: tuple[tuple[str, int], ...]


def completed(cards, *, finished, elapsed, with_python, durations):
    """Drop prose, URLs, identities, counts and unfamiliar fields before retention."""
    checks = []
    for key in CHECK_IDS:
        matches = [item for item in cards if isinstance(item, dict) and item.get('id') == key]
        if not matches:
            continue  # Some installations have no authoring or portal service.
        card = matches[0] if len(matches) == 1 else {}
        state = card.get('state')
        if type(state) is not str or state not in ('ok', 'warning', 'error', 'unknown'):
            state = 'unknown'
        codes = tuple(selected(key, state, card.get('reasons'))[:8])
        checks.append(Check(key, state, codes))
    stamp = finished.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    timings = tuple((key, durations[key]) for key in STAGES
                    if type(durations.get(key)) is int and 0 <= durations[key] < 2**63)
    return Entry(stamp, max(0, round(elapsed * 1000)), with_python is True, tuple(checks), timings)


def log_result(entry):
    # Only called with the immutable projection produced above, once per explicit
    # check. In particular no GET, JSON request or report can supply this payload.
    _write_event(dict(component='operations', event='readiness_completed',
                      level='warning' if any(c.state != 'ok' for c in entry.checks) else 'info',
                      checked_at=entry.checked_at, elapsed_ms=entry.elapsed_ms,
                      python_requested=entry.python_requested, stage_ms=dict(entry.timings),
                      checks={c.key: dict(state=c.state, reasons=c.reasons) for c in entry.checks}))


def _codes(check):
    return reason_labels(check.key, dict(state=check.state, reasons=check.reasons))


def _scope(entry):
    return 'Python 예제 채점 요청' if entry.python_requested else '기본 점검'


def _label(entry):
    return f'{time_label(entry.checked_at)} · {_scope(entry)} · {entry.elapsed_ms / 1000:,.1f}초'


def _timing(entry):
    return ' · '.join(f'{STAGES[key]} {value:,} ms' for key, value in entry.timings)


def text(entries):
    lines = [TITLE, '최근 완료 순서 · 과거 기록은 현재 상태를 보장하지 않습니다.']
    if not entries:
        lines.append('저장된 점검 이력이 없습니다.')
    for entry in entries:
        lines.extend(('', _label(entry), _timing(entry)))
        for item in entry.checks:
            lines.append(_CHECKS[item.key] + '  ' + CHECK_STATES[item.state][0])
            lines.extend(f"    {name}  {code}" for name, code in _codes(item))
    return '\n'.join(lines) + '\n'


def changes(current, previous):
    before = {item.key: item for item in previous.checks}
    for item in current.checks:
        old = before.get(item.key)
        if old is None:
            continue
        # An image lookup after a failed or busy execution is not proof of recovery.
        if item.key == 'validation' and current.python_requested != previous.python_requested:
            action = '점검 범위 변경'
        elif old == item:
            continue
        elif item.state == 'ok' and old.state in ('warning', 'error'):
            action = '정상으로 변경'
        elif item.state != 'ok' and old.state == 'ok':
            action = '새로 확인 필요'
        else:
            action = '결과 변경'
        yield f'{_CHECKS[item.key]} · {action}'


def render(entries, checking):
    body = ('<section class="ui-panel check-history"><h2>최근 점검 ' + str(len(entries)) + '건</h2>'
            f'<p>서버를 시작한 뒤 완료한 점검을 최근 {LIMIT}건까지 표시합니다. '
            '재시작하면 목록이 비워집니다. 현재 상태는 수업 준비 화면에서 확인하세요.</p>'
            '<div class="ui-actions"><a class="ui-action primary" href="/instructor/operations#classroom-readiness">'
            '수업 준비로 돌아가기</a><a class="ui-action secondary" href="' + PATH + '">이력 새로고침</a>')
    if entries:
        body += '<a class="ui-action secondary" href="' + PATH + '.txt">점검 이력 저장 (TXT)</a>'
    body += '</div>'
    if checking:
        body += '<p role="status">점검이 진행 중입니다. 완료 후 이력을 새로고침하세요.</p>'
    elif not entries:
        body += '<p class="ui-empty">저장된 점검 이력이 없습니다. 수업 준비 화면에서 준비 상태 점검을 실행하세요.</p>'
    if len(entries) >= 2:
        differences = list(changes(entries[0], entries[1]))
        body += '<h3>직전 점검과 비교</h3>'
        if differences:
            body += '<ul>' + ''.join('<li>' + escape(line) + '</li>' for line in differences) + '</ul>'
        else:
            body += '<p>공통 항목의 상태와 사유가 같습니다.</p>'
    body += '</section>'
    for index, entry in enumerate(entries):
        count = sum(item.state != 'ok' for item in entry.checks)
        state = f'{count}개 항목 확인 필요' if count else '점검 항목 정상'
        tone = 'error' if any(c.state == 'error' for c in entry.checks) else 'warning' if count else 'success'
        body += ('<details class="check-history"' + (' open' if index == 0 else '') + '><summary>'
                 + escape(time_label(entry.checked_at)) + ' <span class="check-scope">'
                 + _scope(entry) + f' · {entry.elapsed_ms / 1000:,.1f}초</span> '
                 + f'<span class="ui-badge" data-tone="{tone}">{state}</span></summary><dl>')
        for item in sorted(entry.checks, key=lambda item: item.state == 'ok'):
            name, tone = CHECK_STATES[item.state]
            body += ('<div><dt>' + _CHECKS[item.key] + '</dt><dd><span class="ui-badge" data-tone="'
                     + tone + '">' + name + '</span>')
            for description, code in _codes(item):
                body += '<p>' + escape(description) + ' <code>' + escape(code) + '</code></p>'
            body += '</dd></div>'
        body += '</dl><h3>단계별 소요 시간</h3><ul class="check-time">'
        for key, value in entry.timings:
            body += f'<li>{STAGES[key]} <span>{value:,} ms</span></li>'
        body += '</ul></details>'
    return body
