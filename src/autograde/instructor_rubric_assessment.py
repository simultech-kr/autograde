"""Instructor-only connected assessment views; no student publication routes."""
import re
from decimal import Decimal
from urllib.parse import quote, urlencode

from .instructor_responsive import result_table
from .instructor_web import _e, _value, _button, _checkbox
from .platform_state import PlatformConflict, PlatformNotFound
from .rubric_assessment import AssessmentTicketError
from .rubric_authoring import case_label
from .rubric_engine import decimal_text, evaluate
from .submission_presentation import SUBMISSION_LABELS, score_pair
from .submission_review import _time


NOTICE = ('<p class="notice"><strong>교수자 전용 · 학생 미공개</strong><br>'
          '루브릭 평가는 해당 제출에만 기록되며 자동채점 점수는 유지됩니다.</p>')
STATES = {'evaluated': '평가 완료 · 미공개', 'review_required': '교수자 검토 필요',
          'pending': '검사 근거 연결 필요', 'blocked': '평가 불가 · 확인 필요'}
CASE_STATES = {'passed': '통과', 'failed': '실패', 'pending': '결과 미확인',
               'not_run': '미실행', 'infrastructure_error': '검사 미완료'}
CASE_GUIDANCE = {
    'pending': '채점 중이거나 검사 결과가 아직 공개되지 않았습니다. 공개 후 이 제출을 다시 열어 평가하세요.',
    'score_only': '점수만 공개하는 과제입니다. 개별 검사 결과를 확인할 수 없습니다.',
    'partially_verified': '이 과제에 없는 검사가 포함되어 있습니다. 과제와 루브릭의 검사 번호를 확인하세요.',
    'verified': '연결한 검사 중 결과가 없는 항목이 있습니다. 과제와 루브릭의 검사 번호를 확인하세요.',
    'unavailable': '이 제출에 연결된 검사 결과를 확인할 수 없습니다. 원본과 채점 기록을 확인하세요.',
    'not_run': '자동채점은 끝났지만 일부 검사를 실행하지 못했습니다. 이 제출의 자동채점 결과에서 문법 검사·컴파일, 실행 상태와 시간 제한을 확인하세요.',
    'execution_failed': '정상 실행 기준을 충족하지 못해 출력 비교를 건너뛰었습니다. 이 제출의 자동채점 결과에서 실행 오류를 확인하세요.',
    'infrastructure_error': '검사가 끝나지 않았습니다. 채점 작업 상태를 확인하고 결과가 공개되면 같은 제출을 다시 열어 평가하세요.',
    'not_connected': '이전 평가에는 검사별 결과가 기록되지 않았습니다.',
}


def _case_summary(tests, evidence_status):
    """Render only the bound identifiers and verdicts. Never include grader payloads."""
    # The v1 ledger uses the same non-scoring state for an interrupted job
    # and a blocked step in a published result. Preserve its signed evidence.
    published = evidence_status in ('verified', 'partially_verified')
    states = ['not_run' if published and test['status'] == 'infrastructure_error' else test['status']
              for test in tests]
    complete = bool(states) and all(state in ('passed', 'failed') for state in states)
    counts = ' · '.join(f'{label} {states.count(key)}개' for key, label in CASE_STATES.items() if key in states)
    body = f'<p>자동 검사 {len(tests)}개 · {counts}</p>' if tests else ''
    if not complete:
        if 'not_run' in states:
            by_case = {test['case_id']: state for test, state in zip(tests, states)}
            output_blocked = by_case.get('execution') == 'failed' and by_case.get('output') == 'not_run'
            message = CASE_GUIDANCE['execution_failed' if output_blocked else 'not_run']
            if 'pending' in states:
                message += ' ' + CASE_GUIDANCE[evidence_status]
        else:
            message = CASE_GUIDANCE.get(evidence_status, CASE_GUIDANCE['unavailable'])
        body += f'<p class="notice warning">{message} 미평가 항목은 합계에서 제외합니다.</p>'
    if tests:
        rows = ''.join(f'<li>{_e(case_label(test["case_id"]))} · {CASE_STATES[state]}</li>'
                       for test, state in zip(tests, states))
        body += (f'<ul>{rows}</ul>' if len(tests) <= 4 else
                 f'<details><summary>검사별 결과 보기</summary><ul>{rows}</ul></details>')
    return body


def _case_preview(criterion, decision, statuses, evidence_status):
    tests = [{'case_id': key, 'status': statuses.get(key, 'pending')}
             for key in criterion['evidence']['case_ids']]
    body = '<p><strong>미평가 · 총점 미확정</strong></p>'
    if decision['earned'] is not None:
        level = next(item for item in criterion['levels'] if item['level_id'] == decision['level_id'])
        body = (f'<p><strong>루브릭 예상 점수 {_e(decision["earned"])} / {_e(decision["maximum_points"])}점</strong></p>'
                f'<p>판정 기준 · {_e(level["description"])}</p>')
    return body + _case_summary(tests, evidence_status)


def version_root(ui, course, rubric_id, version):
    return ui._base(course) + '/rubrics/versions/' + quote(rubric_id, safe='') + '/' + str(version)


def _from_page(form):
    # Only a bounded page number can cross the GET/POST boundary. Rebuild
    # destinations from the authorized course, rubric and submission.
    value = _value(form, 'from_page')
    return int(value) if re.fullmatch(r'[1-9][0-9]{0,3}|10000', value) else 1


def _list_path(root, page):
    return root + '/submissions' + (f'/page/{page}' if page > 1 else '')


def _history_query(row, page):
    return '?' + urlencode({'from_rubric': row['rubric_id'], 'from_version': row['version'], 'from_page': page})


def _submission_heading(submission):
    latest = '최신 제출' if submission['latest'] else '이전 제출'
    return f'{_e(submission["student_key"])} · 제출 버전 {submission["version"]} · {latest}'


def _submission_summary(submission):
    return (f'<h3>{_submission_heading(submission)}</h3>'
            f'<p>제출 시각 {_time(submission["received_at"])}</p>')


def _submission_details(submission, digest=None):
    body = f'<p>접수번호 <code>{_e(submission["submission_id"])}</code></p>'
    if digest:
        body += f'<p>원본 해시 <code>{_e(digest)}</code></p>'
    return '<details><summary>접수 정보 확인</summary>' + body + '</details>'


def approval_controls(ui, course, row, session):
    connected = ui.rubrics.assessments
    if not connected or not ui.principal:
        return '<p>실제 제출 평가를 사용하려면 개인 교수자 인증과 제출 근거 모듈을 활성화하세요.</p>'
    root = version_root(ui, course, row['rubric_id'], row['version'])
    approval = connected.approval(row)
    readonly = course['status'] == 'archived' or ui.principal.read_only
    if approval:
        label = '제출물·평가 이력 보기' if readonly else '제출물 선택·루브릭 평가'
        return (f'<p>웹 평가 사용 승인 · {_time(approval["approved_at"])}</p>'
                f'<details><summary>승인 기록</summary><p>승인 계정 <code>{_e(approval["actor"])}</code></p></details>'
                f'<p><a class="ui-action primary" href="{root}/submissions">{label}</a></p>')
    if readonly:
        return '<p>현재 조회만 가능해 평가 사용 승인을 추가할 수 없습니다.</p>'
    return ui._form(root + '/approve', session,
        f'<input type="hidden" name="digest" value="{_e(row["digest"])}">' +
        _checkbox('confirm', '이 버전의 기준을 교수자 전용 평가에 사용하며 학생 점수를 변경하지 않음을 확인했습니다.') +
        _button('평가 사용 승인'))


def _file_picker(name, files, value, reopen):
    # Keep the immutable file index as the POST value. It is resolved against
    # the signed submission snapshot, never against a path sent by the browser.
    disabled = ' disabled' if reopen else ''
    body = f'<label for="{name}">근거 파일</label><select id="{name}" name="{name}"{disabled}>'
    if len(files) > 1 or value not in ('', '0'):
        body += '<option value="">파일 선택</option>'
    for i, entry in enumerate(files):
        selected = ' selected' if value == str(i) else ''
        body += (f'<option value="{i}"{selected}>{_e(entry["path"])} · '
                 f'1~{entry["line_count"]}줄</option>')
    return body + '</select>'


def render_form(ui, course, row, snapshot, ticket, session, values=None, *, page=1, reopen=False):
    from .instructor_rubric import assignment_summary

    values = values or {}
    document, submission = row['document'], snapshot['submission']
    root = version_root(ui, course, row['rubric_id'], row['version'])
    sid = submission['submission_id']
    action = root + '/submissions/' + quote(sid, safe='')
    source = ui._base(course) + '/submissions/' + quote(sid, safe='')
    body = NOTICE + assignment_summary(ui, course, document) + _submission_summary(submission)
    body += f'<p>{_e(document["title"])} · 루브릭 v{row["version"]}</p>'
    if not submission['latest']:
        body += ('<p class="notice warning">이 학생의 새 제출이 있습니다. 여기에 저장한 평가는 '
                 '선택한 이전 제출에만 연결됩니다.</p>')
    body += _submission_details(submission, snapshot['evidence']['source_digest'])
    history = ui._base(course) + '/rubrics/history/' + quote(sid, safe='') + _history_query(row, page)
    source_label = '제출 코드·줄 번호 확인'
    if snapshot['test_evidence_status'] in ('verified', 'partially_verified'):
        source_label = '제출 코드·줄 번호 및 자동채점 결과 확인'
    body += (f'<div class="actions"><a href="{_list_path(root, page)}">제출 목록으로 돌아가기</a>'
             f'<a href="{source}" target="_blank" rel="noopener">{source_label} (새 탭)</a>'
             f'<a href="{_e(history)}">이 제출의 평가 이력</a></div>')
    if course['status'] == 'archived' or ui.principal.read_only:
        return body + '<p>평가 이력만 조회할 수 있습니다.</p>'
    manual = sum(item['evaluator_kind'] == 'instructor' for item in document['criteria'])
    automatic = any(item['evaluator_kind'] == 'deterministic' for item in document['criteria'])
    if automatic:
        # Use the same calculator as save, without trusting posted fields or
        # deriving a case verdict from the aggregate automated grade.
        preview = evaluate(document, snapshot['evidence'])
        statuses = {test['case_id']: test['status'] for test in snapshot['evidence']['tests']}
    if reopen:
        body += '<p>이번 요청으로 추가 기록을 저장하지 않았습니다. 이력에서 기존 저장 여부를 확인하세요.</p>'
        if manual:
            body += '<p>아래 입력은 복사할 수 있습니다. 같은 제출을 열고 원본과 판정 내용을 다시 확인하세요.</p>'
        body += f'<a class="ui-action primary" href="{action}?from_page={page}" target="_blank" rel="noopener">같은 제출 다시 열기 (새 탭)</a>'
    elif not manual:
        body += '<p>검사별 결과와 루브릭 예상 점수를 확인한 뒤 평가 기록을 저장하세요. 화면은 30분간 유효합니다.</p>'
    else:
        body += ('<p>원본을 확인하고 교수자 검토 항목에 수준·파일·줄·사유를 입력한 뒤 평가 기록을 저장하세요. '
                 '미평가 항목은 입력한 근거가 저장되지 않으며 합계에서 제외됩니다. 화면은 30분간 유효합니다.</p>')
    fields = ''
    files = snapshot['evidence']['files']
    # For large submissions, share one directory across all review fields.
    compact = len(files) <= 30 and manual * sum(len(f['path']) for f in files) <= 100000
    if manual and not compact:
        fields = '<datalist id="rubric-source-files">' + ''.join(
            f'<option value="{i}" label="{_e(f["path"])} · {f["line_count"]}줄"></option>'
            for i, f in enumerate(snapshot['evidence']['files'])) + '</datalist>'
        body += '<details><summary>근거 파일 번호 확인</summary><ul>' + ''.join(
            f'<li>{i}: {_e(f["path"])} · 1~{f["line_count"]}줄</li>' for i, f in enumerate(snapshot['evidence']['files'])) + '</ul></details>'
    if manual and snapshot['omitted_files']:
        body += f'<p>근거에서 제외한 파일 {snapshot["omitted_files"]}개 · 빈 파일, 바이너리, 용량 초과 등</p>'
    for index, criterion in enumerate(document['criteria']):
        fields += f'<fieldset><legend>{_e(criterion["title"])} · {_e(criterion["maximum_points"])}점</legend><p>{_e(criterion["description"])}</p>'
        if criterion['evaluator_kind'] != 'instructor':
            fields += _case_preview(criterion, preview['decisions'][index], statuses, snapshot['test_evidence_status'])
            fields += '</fieldset>'
            continue
        fields += '<details><summary>수준별 기준과 배점 보기</summary><ul>' + ''.join(
            f'<li>{decimal_text(Decimal(criterion["maximum_points"]) * Decimal(level["ratio"]))}점 — {_e(level["description"])}</li>'
            for level in criterion['levels']) + '</ul></details>'
        prefix = f'review_{index}_'
        level_name = prefix + 'level'
        disabled = ' disabled' if reopen else ''
        readonly = ' readonly' if reopen else ''
        fields += f'<label for="{level_name}">평가 수준</label><select id="{level_name}" name="{level_name}"{disabled}><option value="">미평가 · 나중에 검토</option>'
        for level in criterion['levels']:
            selected = ' selected' if values.get(level_name) == level['level_id'] else ''
            points = decimal_text(Decimal(criterion['maximum_points']) * Decimal(level['ratio']))
            fields += f'<option value="{_e(level["level_id"])}"{selected}>{points}점 · {_e(level["description"])}</option>'
        fields += '</select>'
        if compact:
            fields += _file_picker(prefix + 'file', files, values.get(prefix + 'file', ''), reopen)
        else:
            name = prefix + 'file'
            fields += (f'<label for="{name}">근거 파일 번호 (목록에서 선택)</label>'
                       f'<input id="{name}" name="{name}" list="rubric-source-files" inputmode="numeric"'
                       f'{readonly} value="{_e(values.get(name, ""))}">')
        fields += '<div class="rubric-lines">'
        for key, label in [('start', '시작 줄'), ('end', '마지막 줄')]:
            name = prefix + key
            fields += (f'<div><label for="{name}">{label}</label><input id="{name}" name="{name}"'
                       f' type="number" min="1" step="1"{readonly} value="{_e(values.get(name, ""))}"></div>')
        fields += '</div>'
        name = prefix + 'reason'
        fields += f'<label for="{name}">판정 사유 (코드·설명 근거)</label><textarea id="{name}" name="{name}" maxlength="4000"{readonly}>{_e(values.get(name, ""))}</textarea></fieldset>'
    if reopen:
        # A fresh ticket would silently rebind a stale form to new evidence.
        # Show the entries without a form action or credentials to resubmit.
        label = '저장하지 않은 입력 내용' if manual else '현재 검사 결과'
        return body + f'<section><h3>{label}</h3>' + fields + '</section>'
    fields += (f'<input type="hidden" name="ticket" value="{_e(ticket)}">'
               f'<input type="hidden" name="from_page" value="{page}">')
    fields += _checkbox('confirm', '선택한 제출 버전의 평가를 별도 이력으로 저장하며 학생에게 공개하지 않음을 확인했습니다.') + _button('평가 기록 저장')
    return body + ui._form(action, session, fields)


def _reviews(document, snapshot, form):
    reviews = []
    for index, criterion in enumerate(document['criteria']):
        if criterion['evaluator_kind'] != 'instructor':
            continue
        prefix = f'review_{index}_'
        level = _value(form, prefix + 'level')
        if not level:
            continue
        try:
            number = int(_value(form, prefix + 'file'))
            if not 0 <= number < len(snapshot['evidence']['files']):
                raise ValueError()
            start, end = int(_value(form, prefix + 'start')), int(_value(form, prefix + 'end'))
        except ValueError:
            raise ValueError('평가 수준을 선택한 항목은 근거 파일을 고르고 시작·마지막 줄을 입력하세요.') from None
        reviews.append({'criterion_id': criterion['criterion_id'], 'level_id': level,
                        'reason': _value(form, prefix + 'reason'), 'path': snapshot['evidence']['files'][number]['path'],
                        'start_line': start, 'end_line': end})
    return reviews


def result_view(result, principal, *, published_score=None):
    body = (f'<h3>{_e(result.get("rubric_title", "루브릭"))} · v{result["rubric_version"]}</h3>'
            f'<dl class="ui-metrics rubric-scores"><div><dt>루브릭 점수 · {_e(STATES[result["status"]])}</dt>')
    if result['total'] is not None:
        body += f'<dd>{_e(result["display_total"])} / {_e(result["maximum_points"])}점</dd>'
    else:
        body += '<dd>총점 미확정</dd>'
        if result['partial_maximum'] != '0':
            body += (f'</div><div><dt>평가한 항목만 합산 · 전체 배점 {_e(result["maximum_points"])}점</dt>'
                     f'<dd>{_e(result["partial_earned"])} / {_e(result["partial_maximum"])}점</dd>')
    body += '</div>'
    if published_score is not None:
        body += ('<div><dt>이 제출의 자동채점 점수 · 학생 공개</dt>'
                 f'<dd>{_e(score_pair(*published_score))}점</dd></div>')
    body += '</dl>'
    if published_score is not None:
        body += '<p class="meta">자동채점은 과제 배점으로, 루브릭은 교수자가 정한 수준별 기준으로 계산합니다.</p>'
    who = _e(principal.display_name) if result['assessed_by'] == principal.user_id else '다른 교수자'
    body += (f'<p>{who} · 저장 시각 {_time(result["created_at"])}</p>'
             f'<details><summary>평가 기록 확인</summary><p>평가 계정 <code>{_e(result["assessed_by"])}</code></p></details>')
    body += _submission_details(result, result['source_digest'])
    for decision in result['decisions']:
        score = ('미평가 · 배점 ' if decision['earned'] is None else f'점수 {_e(decision["earned"])} / ')
        body += (f'<section><h3>{_e(decision.get("title", decision["criterion_id"]))}</h3>'
                 f'<p>{_e(STATES[decision["status"]])} · {score}{_e(decision["maximum_points"])}점</p>')
        if decision.get('level_description'):
            body += '<p>판정 기준 · ' + _e(decision['level_description']) + '</p>'
        if 'tests' in decision:
            body += _case_summary(decision['tests'], result['test_evidence_status'])
        elif decision['status'] == 'pending' and result.get('test_evidence_status') == 'not_connected':
            # Historical decisions keep their saved state, even after release of new results.
            body += _case_summary([], 'not_connected')
        if decision.get('reason'):
            body += '<p>' + _e(decision['reason']) + '</p>'
        for ref in decision.get('references', []):
            body += (f'<p>{_e(ref["path"])} · {ref["start_line"]}~{ref["end_line"]}줄</p>'
                     f'<details><summary>근거 파일 해시</summary><code>{_e(ref["sha256"])}</code></details>')
        body += '</section>'
    return body


def _submission_list(ui, course, row, submissions, page):
    from .instructor_rubric import _summary, _target

    base = ui._base(course)
    document = row['document']
    root = version_root(ui, course, row['rubric_id'], row['version'])
    assignment = _target(ui, course, document)
    body = NOTICE + _summary(ui, course, assignment)
    body += (f'<div class="actions"><h3>{_e(document["title"])} · 루브릭 v{row["version"]}</h3>'
             f'<a class="ui-action" href="{root}">평가 기준으로 돌아가기</a></div>')
    if not submissions:
        body += '<p>접수된 제출물이 없습니다.</p>' if page == 1 else '<p>이 페이지에 표시할 제출물이 없습니다.</p>'
    else:
        readonly = (course['status'] == 'archived' or ui.principal.read_only
                    or not assignment or assignment['visibility'] == 'deleted')
        cells = []
        query = _history_query(row, page)
        for submission in submissions[:50]:
            sid = quote(submission['submission_id'], safe='')
            student = _e(submission['student_key'])
            kind = '최신 제출' if submission['latest'] else '이전 제출'
            version = f'버전 {submission["version"]} · {kind}'
            stage = _e(SUBMISSION_LABELS.get(submission['state'], '상태 확인 필요'))
            target = f'{student} · {version}'
            actions = ''
            if not submission['eligible']:
                stage += '<br>접수 거절 · 평가 불가'
            elif not readonly:
                suffix = f'?from_page={page}' if page > 1 else ''
                actions = (f'<a class="ui-action" href="{root}/submissions/{sid}{suffix}" '
                           f'aria-label="이 제출 평가 · {target}">이 제출 평가</a>')
            actions += (f'<a class="ui-action" href="{base}/rubrics/history/{sid}{_e(query)}" '
                        f'aria-label="평가 이력 · {target}">평가 이력</a>')
            cells.append((f'<strong>{student}</strong>', f'{version}<br>{_time(submission["received_at"])}'
                          + _submission_details(submission), stage, '<div class="ui-actions">' + actions + '</div>'))
        body += result_table(('학번', '제출 버전·시각', '자동채점 상태', '루브릭 평가'), cells,
                             f'최근 접수 순 · {page}페이지 · 학생별 제출 버전을 확인한 뒤 평가하세요.')
    pagination = ''
    for number, label, show in [(page - 1, '이전 페이지', page > 1),
                                (page + 1, '다음 페이지', len(submissions) > 50 and page < 10000)]:
        if show:
            pagination += f'<a class="ui-action" href="{_list_path(root, number)}">{label}</a>'
    if pagination:
        body += f'<nav class="ui-actions" aria-label="제출 목록 페이지">{pagination}</nav>'
    return body


def request(ui, method, course, route, form, session):
    from .instructor_rubric import assignment_summary

    connected = ui.rubrics.assessments
    if connected is None:
        raise PlatformNotFound()
    connected.authorize(course, ui.principal, write=method == 'POST')
    base = ui._base(course)
    result = re.fullmatch(r'rubrics/assessments/(webasm_[a-f0-9]{32})', route)
    if result and method == 'GET':
        record = connected.get(course, ui.principal, result[1])
        submission = connected.source.submission_context(course['course_key'], record['submission_id'])
        if not submission or record['assignment_id'] != submission['assignment_id']:
            raise PlatformNotFound()
        row = ui.rubrics.get(course['course_key'], record['rubric_id'], record['rubric_version'])
        page = _from_page(form)
        root = version_root(ui, course, record['rubric_id'], record['rubric_version'])
        body = NOTICE + assignment_summary(ui, course, row['document']) + _submission_summary(submission)
        score = connected.source.published_score(submission, row['document'], record)
        body += result_view(record, ui.principal, published_score=score)
        history = base + '/rubrics/history/' + quote(record['submission_id'], safe='') + _history_query(row, page)
        body += '<div class="actions">'
        if score is not None and ui.submission_review:
            source = base + '/submissions/' + quote(record['submission_id'], safe='')
            body += (f'<a class="ui-action" href="{source}#review-heading" target="_blank" rel="noopener">'
                     '이 제출의 자동채점 결과 확인 (새 탭)</a>')
        body += (f'<a href="{_list_path(root, page)}">제출 목록으로 돌아가기</a>'
                 f'<a href="{_e(history)}">이 제출의 평가 이력</a><a href="{root}">평가 기준 확인</a></div>')
        return '제출별 루브릭 평가 결과', body
    history = re.fullmatch(r'rubrics/history/(bsub_[A-Za-z0-9_-]+)(?:/page/([0-9]{1,5}))?', route)
    if history and method == 'GET':
        page = int(history[2] or 1)
        submission = connected.source.submission_context(course['course_key'], history[1])
        if not submission:
            raise PlatformNotFound()
        records = connected.history(course, ui.principal, history[1], page=page)
        body = NOTICE + assignment_summary(ui, course, submission) + _submission_summary(submission)
        back = base + '/rubrics'
        label = '루브릭 목록으로 돌아가기'
        origin = _from_page(form)
        query = ''
        if (re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', _value(form, 'from_rubric')) and
                re.fullmatch(r'[1-9][0-9]{0,5}', _value(form, 'from_version'))):
            row = ui.rubrics.get(course['course_key'], form['from_rubric'], int(form['from_version']))
            if row['document']['assignment_id'] != submission['assignment_id'] or not connected.approval(row):
                raise PlatformNotFound()
            back = _list_path(version_root(ui, course, row['rubric_id'], row['version']), origin)
            label = '제출 목록으로 돌아가기'
            query = _history_query(row, origin)
        body += (f'<a class="ui-action" href="{back}">{label}</a>'
                 '<p>동일 제출의 평가를 최신 저장 순으로 표시합니다. 수정 평가는 새 기록으로 보존합니다.</p>')
        for record in records[:20]:
            title = _e(record.get('rubric_title', '루브릭'))
            points = (f'{_e(record["display_total"])} / {_e(record["maximum_points"])}점'
                      if record['total'] is not None else '총점 미확정')
            link = base + '/rubrics/assessments/' + quote(record['assessment_id'], safe='')
            body += (f'<section><a href="{link}?from_page={origin}">{title} · v{record["rubric_version"]} · {_time(record["created_at"])}</a>'
                     f'<p>{_e(STATES[record["status"]])} · {points}</p></section>')
        if not records:
            body += '<p>저장된 평가가 없습니다.</p>'
        for number, label, show in [(page - 1, '더 최근 평가', page > 1),
                                    (page + 1, '이전 평가', len(records) > 20 and page < 10000)]:
            if show:
                body += f'<a href="{base}/rubrics/history/{history[1]}/page/{number}{_e(query)}">{label}</a> '
        return '제출별 루브릭 평가 이력', body
    match = re.fullmatch(r'rubrics/versions/([A-Za-z0-9][A-Za-z0-9_.-]{0,95})/([0-9]{1,6})/(approve|submissions(?:/page/[0-9]{1,5}|/bsub_[A-Za-z0-9_-]+)?)', route)
    if not match:
        raise PlatformNotFound()
    rubric_id, version, action = match[1], int(match[2]), match[3]
    row = ui.rubrics.get(course['course_key'], rubric_id, version)
    root = version_root(ui, course, rubric_id, version)
    if action == 'approve' and method == 'POST':
        if _value(form, 'confirm') != 'yes':
            raise ValueError('평가 사용 승인을 확인하세요.')
        connected.approve(course, ui.principal, rubric_id, version, _value(form, 'digest'))
        return ui._redirect(root)
    listing = re.fullmatch(r'submissions(?:/page/([0-9]{1,5}))?', action)
    if listing and method == 'GET':
        if not connected.approval(row):
            raise ValueError('먼저 이 루브릭 버전의 평가 사용을 승인하세요.')
        page = int(listing[1] or 1)
        submissions = connected.source.list_submissions(course['course_key'], row['document']['assignment_id'], page=page)
        return '루브릭 평가할 제출 선택', _submission_list(ui, course, row, submissions, page)
    selected = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)', action)
    if selected and method in {'GET', 'POST'}:
        sid = selected[1]
        page = _from_page(form)
        row, snapshot, ticket = connected.prepare(course, ui.principal, rubric_id, version, sid, session)
        if method == 'POST':
            ticket = _value(form, 'ticket')
            try:
                if _value(form, 'confirm') != 'yes':
                    raise ValueError('평가 기록 저장을 확인하세요.')
                record = connected.save(course, ui.principal, rubric_id, version, sid, session, ticket,
                                        _reviews(row['document'], snapshot, form))
                suffix = f'?from_page={page}' if page > 1 else ''
                return ui._redirect(base + '/rubrics/assessments/' + record['assessment_id'] + suffix)
            except (ValueError, PlatformConflict) as exc:
                body = '<div class="notice error" role="alert">' + _e(exc) + '</div>'
                body += render_form(ui, course, row, snapshot, ticket, session, form,
                                    page=page, reopen=isinstance(exc, (AssessmentTicketError, PlatformConflict)))
                return ui._page('평가 입력 확인', body, course=course,
                                status=409 if isinstance(exc, PlatformConflict) else 400, current_path=root)
        return '제출 원본 루브릭 평가', render_form(ui, course, row, snapshot, ticket, session, page=page)
    raise PlatformNotFound()
