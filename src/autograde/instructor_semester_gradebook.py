"""Instructor-only bridge from a signed semester snapshot to gradebook review."""
from urllib.parse import urlencode

from .instructor_page import InstructorPageFragment
from .instructor_web import _e
from .platform_auth import sign_browser_value
from .platform_state import PlatformConflict
from .semester_results import SEMESTER_POLICIES


def launcher(ui, base, report, common, session, mode):
    students = [s for s in report['students'] if s['active']]
    if not students or not report['assignments'] or not session or (ui.principal and ui.principal.read_only):
        return ''
    policy = report['policy']
    pending = sum(s['review_count'] + s['prior_pending_count'] for s in students)
    if any(c['score'] is not None and c['state'] != 'published' for s in students for c in s['cells']):
        action = ('<p class="notice warning">학생 공개 전 점수가 있어 반영을 보류합니다. 먼저 과제 결과를 공개하거나 '
                  '<strong>공개 최고점</strong>으로 조회하세요.</p>')
    else:
        fields = ''.join(f'<input type="hidden" name="{k}" value="{_e(v)}">' for k, v in common.items())
        selected = ' selected' if mode == 'total' else ''
        fields += ('<label for="semester-gradebook-mode">추가할 항목</label>'
                   '<select id="semester-gradebook-mode" name="mode">'
                   f'<option value="all">과제별 점수와 합계</option><option value="total"{selected}>합계만</option></select>'
                   '<button type="submit">성적표에 반영</button>')
        action = ui._form(base + '/gradebook', session, fields)
        if pending:
            action += f'<p class="notice warning">확인이 필요한 제출 {pending}건이 있습니다. 공개 전에 미확정 값을 확인하세요.</p>'
    return ('<section class="ui-task-launcher" aria-label="성적표에 반영"><div>'
            '<h3>기존 성적표에 실습 점수 추가</h3>'
            f'<p>수강 중 {len(students)}명 전체 · 과제 {len(report["assignments"])}개 · {SEMESTER_POLICIES[policy]}</p>'
            '<p>시험·출석 점수와 공개 범위를 유지한 비공개 초안을 만듭니다. 학생 검색과 관계없이 분반 전체에 적용합니다.</p>'
            '<p class="hint">합계만 추가해도 기존 실습 점수는 갱신됩니다. 공개본이 없으면 새 성적표로 시작합니다.</p>'
            '</div><div>' + action + '</div></section>')


def create_draft(ui, base, report, selection, mode):
    keys = (None if selection.mask == selection.full else
            [a['assignment_key'] for a in report['assignments']])
    try:
        entry = ui.gradebook.draft_semester(report['course_key'], policy=report['policy'],
            mode=mode, assignment_keys=keys, expected_snapshot=report['snapshot_id'])
    except (PlatformConflict, ValueError) as exc:
        return InstructorPageFragment('성적표 반영 보류',
            f'<p role="alert">{_e(exc)}</p><p>기존 공개본은 바뀌지 않았습니다.</p>' +
            retry_link(ui, base, dict(policy=report['policy'], mode=mode, catalog=selection.catalog,
                                     mask=format(selection.mask, 'x'), keys=keys)),
            status=409 if isinstance(exc, PlatformConflict) else 400)
    return ui._redirect(base.rsplit('/', 1)[0] + '/gradebook/' + entry['draft_id'])


def retry_link(ui, base, source):
    from .instructor_semester_web import _SELECTION_PURPOSE
    params = {'policy': source['policy']}
    if source['keys'] is not None or source['mode'] == 'total':
        # Only restore the user's controls. Never replay a score snapshot or CSRF.
        params['selection'] = sign_browser_value(ui.secret, _SELECTION_PURPOSE, {
            'catalog': source['catalog'], 'mask': source['mask'], 'mode': source['mode'], 'page': 1,
        }, lifetime_seconds=3600)
    return f'<a class="ui-action" href="{_e(base)}?{_e(urlencode(params))}">최신 정산에서 다시 반영</a>'


def review_notice(ui, entry, base):
    source = entry['semester_review']
    prior = (f'기준 공개본 {source["previous"]}' if source['previous'] else '첫 성적표')
    items = ''.join('<li>' + title + f' {len(group)}개 · ' + ', '.join(map(_e, group)) + '</li>'
                    for title, group in [('추가', source['added']), ('갱신', source['updated'])] if group)
    warning = (f'<p class="notice warning">확인이 필요한 제출 {source["pending"]}건 · '
               '미확정 결과는 이후 변경될 수 있습니다.</p>' if source['pending'] else '')
    if source['differences']:
        affected = ', '.join(f'{_e(title)} {count}명' for title, count in source['differences'])
        warning += ('<p role="alert" class="notice warning"><strong>배점·채점 기준 차이</strong> · ' +
                    affected + '<br>원점수를 그대로 합산했습니다. 정산 화면에서 비교 기준을 확인하세요.</p>')
    scope = (f'<details><summary>합산한 과제 {len(source["titles"])}개 확인</summary><ol>' +
             ''.join(f'<li>{_e(title)}</li>' for title in source['titles']) + '</ol></details>')
    return ('<section class="notice" data-semester-merge><h3>실습 점수 반영 내역</h3>'
            f'<p>{prior} · {SEMESTER_POLICIES[source["policy"]]} · 실습 합계 빈칸 {source["blank"]}명</p>'
            f'<ul>{items}</ul><p>미제출·미확정 점수가 있으면 합계는 빈칸입니다. '
            '0점은 합계에 포함합니다. 직접 입력한 시험·출석·총점은 다시 계산하지 않습니다.</p>' +
            scope + warning + '<p>공개 전 제출이나 점수가 바뀌면 다시 반영해야 합니다.</p>' +
            retry_link(ui, base, source) + '</section>')
