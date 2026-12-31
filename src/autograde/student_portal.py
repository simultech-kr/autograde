"""Student course home and receipt history over the existing short web session."""
from html import escape
import re

from .assignment_choice import display_title
from .platform_auth import InvalidSignedValue
from .platform_grader import GradingError
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_attempt_view import actions as attempt_actions, render as render_attempt
from .student_portal_data import published_attempt, submission_overview, upcoming_claims
from .submission_presentation import SUBMISSION_LABELS as _STATES, score_pair, valid_score
from .student_portal_view import assignment_label, deadline
from .student_scores_view import page_links, records_navigation, records_url, render as score_summary
from .portal_runtime_view import STATES as RUNTIME_STATES, overview as runtime_overview, time_label

_COURSE = r'/courses/([A-Za-z0-9][A-Za-z0-9._~-]{0,127})/'
_PATH = re.compile(_COURSE + r'(portal|results)(/login)?')
_ATTEMPT = re.compile(_COURSE + r'results/(bsub_[A-Za-z0-9_-]{1,251})(/guidance/acknowledge)?')
# A receipt can be downloaded before the corresponding grade is public.
_SOURCE = re.compile(_COURSE + r'submissions/(bsub_[A-Za-z0-9_-]{1,251})/source')



def _score(score, maximum):
    if score is None:
        return '공개된 점수 없음'
    if not valid_score(score, maximum):
        return '점수 확인 필요'
    return score_pair(score, maximum) + '점'



def _logout(session):
    return ('<form method="post" action="/student/logout">'
            f'<input type="hidden" name="csrf" value="{escape(session.csrf, quote=True)}">'
            '<button class="secondary">로그아웃</button></form>')


def course_recovery_page(portal, course, cookies, key, session, *, section, status, title, message, retry, label):
    """Keep the course shell for a verified action. Retry only through a fresh GET."""
    body = (f'<p role="alert">{escape(message)}</p>'
            f'<p><a class="portal-action" href="{escape(retry, quote=True)}">{escape(label)}</a></p>')
    response = portal._page(title, body + _logout(session), status=status, wide=True,
                            navigation=portal._student_nav(course, section, session))
    return portal._checked_student_page(course, cookies, key, session, response)


def _password_link():
    return '<p><a class="portal-action" href="/student/password">비밀번호 변경</a></p>'


def _source_form(course, row, session):
    sid = escape(row['submission_id'], quote=True)
    return (f'<details class="portal-source"><summary>제출 코드 ZIP · 버전 {int(row["version"])}</summary>'
            '<p>공용 PC에 저장한 파일은 로그아웃해도 남습니다. 개인 저장소에 옮긴 뒤 PC에서 지워 주세요.</p>'
            f'<form method="post" action="/courses/{escape(course, quote=True)}/submissions/{sid}/source">'
            f'<input type="hidden" name="csrf" value="{escape(session.csrf, quote=True)}">'
            f'<input type="hidden" name="assignment_id" value="{escape(row["assignment_id"], quote=True)}">'
            f'<input type="hidden" name="code_version" value="{escape(row["code_version"], quote=True)}">'
            '<button type="submit" class="secondary">ZIP 저장</button></form></details>')


def _result_card(course, row, *, current, versions=None, session=None):
    state = _STATES.get(row['state'], '처리 상태 확인 필요')
    if row.get('grading_interrupted'):
        state = '채점 중단 · 접수 유지'
    # A published state without a public result is not evidence of a score.
    if row['state'] == 'published' and row['score'] is None:
        state = '결과 확인 대기'
    anchor = ('current-' if current else 'history-') + row['submission_id']
    body = (f'<article id="{escape(anchor, quote=True)}" class="portal-result" data-submission-id="{escape(row["submission_id"], quote=True)}">'
            f'<h3>{escape(assignment_label(row))}</h3><p>{"최신 공식 제출" if current else "공식 제출"} · 버전 {int(row["version"])} · {state}</p>'
            f'<dl><div><dt>제출 접수 시각</dt><dd>{escape(deadline(row["received_at"]))}</dd></div>'
            f'<div><dt>{"이번 제출 점수" if current else "공개 점수"}</dt><dd class="portal-score">{_score(row["score"], row["max_score"])}</dd></div>')
    if current:
        body += ('<div><dt>이전 제출 중 최고점</dt><dd>' +
                 _score(row['previous_best_score'], row['previous_best_max_score']) + '</dd></div>')
    body += (f'<div><dt>코드 버전 SHA256</dt><dd><code title="{escape(row["code_version"], quote=True)}">{escape(row["code_version"][:16])}</code></dd></div></dl>'
             f'<p class="progress-hint">접수번호: <code>{escape(row["submission_id"])}</code></p>')
    if current and row['previous_best_id']:
        body += f'<p class="progress-hint">이전 최고점 제출: {escape(deadline(row["previous_best_at"]))}</p>'
    if row.get('grading_interrupted'):
        body += ('<p class="portal-help">답안은 접수됐으며 0점으로 처리되지 않았습니다. 채점은 자동으로 재개되지 않습니다. '
                 '교수자에게 접수번호를 알려 같은 답안의 채점을 다시 시작할 수 있는지 문의하세요. '
                 '이후 내 점수를 새로고침해 확인하세요.</p>')
    elif row['state'] in {'infra_failed', 'assessment_failed', 'rejected'}:
        body += '<p class="portal-help">접수번호와 함께 교수자에게 처리 상태 확인을 요청하세요. 상세 피드백은 IDE에서 확인할 수 있습니다.</p>'
    prior = versions.get((row['assignment_id'], row['version'] - 1)) if versions else None
    download = _source_form(course, row, session) if session is not None else ''
    return body + attempt_actions(course, row, prior) + download + '</article>'


def _results(portal, course, session, overview, gradebook=None):
    body = (f'<p>{escape(portal._course_label(course))} · 학번 {escape(session.credential.student_key)}</p>'
            '<p class="portal-intro">서버가 공식 접수한 본인의 제출만 표시합니다. 작업 자동 저장은 공식 제출에 포함되지 않습니다. '
            '평가 항목과 수정 힌트는 채점 상세 보기에서 확인하세요. 제출 코드 ZIP을 열면 해당 버전의 파일을 받을 수 있습니다.</p>'
            '<p class="portal-help">이번 제출 점수와 이전 최고점은 서로 다른 값입니다. 새 제출의 채점이 끝나지 않았으면 이전 점수를 이번 점수로 표시하지 않습니다.</p>'
            f'<p><a class="portal-action" href="/courses/{escape(course, quote=True)}/results">내 점수 새로고침</a></p>')
    if getattr(session, 'member_provider', None) == 'password':
        body += _password_link()
    more_assignments = overview['assignments_truncated'] or overview['latest_truncated']
    if more_assignments or overview['history_truncated']:
        body += '<p class="progress-hint">일부 기록을 먼저 표시합니다. 마감된 과제와 이전 제출도 확인할 수 있습니다.</p>'
        body += records_navigation(course)
    from .student_gradebook_view import render as render_gradebook
    body += render_gradebook(gradebook)
    body += score_summary(overview, _score, _STATES, course=course)
    body += '<section class="portal-section"><h2>과제별 최신 제출</h2>'
    if not overview['latest']:
        body += '<p class="portal-empty" role="status">표시할 공식 제출이 없습니다. 과제를 수령하고 IDE에서 제출한 뒤 이 화면을 새로고침하세요.</p>'
    versions = {(r['assignment_id'], r['version']): r for r in overview['history']}
    body += ''.join(_result_card(course, row, current=True, versions=versions, session=session) for row in overview['latest']) + '</section>'
    if overview['latest_truncated']:
        body += f'<p class="progress-hint">최근 제출한 과제 {overview["limit"]}개를 표시합니다.</p>'
    if overview['history']:
        body += ('<section class="portal-section"><h2>제출 이력</h2><p class="progress-hint">최신 접수순입니다. '
                 f'최근 {overview["limit"]}건까지 표시합니다. 모든 시각은 한국 시간입니다.</p>')
        body += ''.join(_result_card(course, row, current=False, versions=versions, session=session) for row in overview['history']) + '</section>'
        if overview['history_truncated']:
            url = records_url(course, 'history')
            body += f'<a class="portal-action" href="{escape(url)}">전체 제출 이력 보기</a>'
    return body + _logout(session)


def _records_page(portal, course, cookies, key, session, form):
    from .student_records import confirm_records, read_records
    try:
        records = read_records(portal.services[course].state, session.credential, form)
        response = _render_records(portal, course, session, records)
        confirm_records(portal.services[course].state, session.credential, records)
    except PlatformConflict:
        return course_recovery_page(portal, course, cookies, key, session, section='attempt', status=409,
            title='목록이 변경되었습니다', message='누락이나 중복을 피하려면 최신 목록에서 다시 확인하세요.',
            retry=records_url(course, form['kind'], assignment=form.get('assignment')), label='첫 페이지부터 다시 보기')
    except (PlatformNotFound, ValueError) as exc:
        hidden = isinstance(exc, PlatformNotFound)
        return course_recovery_page(portal, course, cookies, key, session, section='attempt',
            status=404 if hidden else 400, title='과제를 확인할 수 없습니다' if hidden else '목록 주소를 확인하세요',
            message='현재 볼 수 없는 과제입니다.' if hidden else '페이지 번호나 조회 조건이 올바르지 않습니다.',
            retry=f'/courses/{course}/results', label='내 점수로 돌아가기')

    return portal._checked_student_page(course, cookies, key, session, response)


def _render_records(portal, course, session, records):
    by_assignment = records['kind'] == 'assignments'
    scoped = records['assignment_id'] is not None
    title = '전체 과제' if by_assignment else '이 과제 제출 이력' if scoped else '전체 제출 이력'
    body = (f'<p>{escape(portal._course_label(course))} · 학번 {escape(session.credential.student_key)}</p>'
            + records_navigation(course, assignments=not by_assignment, history=by_assignment or scoped))
    if by_assignment:
        body += f'<p>마감된 과제를 포함해 공개된 과제는 총 {records["total"]}개입니다.</p>'
        body += page_links(course, records, above=True)
        body += score_summary(records, _score, _STATES, course=course, now=utc_iso())
    else:
        history = records['history']
        heading = assignment_label(history[0]) if scoped and history else '공식 제출'
        body += (f'<section class="portal-section"><h2>{escape(heading)}</h2>'
                 f'<p>총 {records["total"]}건 · 최신 접수순 · 한국 시간</p>')
        body += page_links(course, records, above=True)
        if history:
            versions = {(r['assignment_id'], r['version']): r for r in history}
            body += ''.join(_result_card(course, row, current=False, versions=versions, session=session) for row in history)
        else:
            body += '<p class="portal-empty" role="status">아직 공식 제출한 기록이 없습니다.</p>'
        body += '</section>'
    body += page_links(course, records) + _logout(session)
    return portal._page(title, body, wide=True, navigation=portal._student_nav(course, 'attempt', session))


def _home(portal, course, session, overview):
    now = utc_iso()
    claim_count, available = upcoming_claims(portal.services[course].state, session.credential, now)
    course_path = '/courses/' + escape(course, quote=True)
    body = (f'<p>{escape(portal._course_label(course))} · 학번 <strong>{escape(session.credential.student_key)}</strong></p>'
            '<p class="portal-intro">수락한 과제, 실습 환경, 제출 결과와 배포 자료를 한곳에서 확인하세요. 실습 작성과 공식 제출은 IDE에서 진행합니다.</p>'
            '<dl class="portal-kpis">'
            f'<div><dt>지금 수령 가능한 과제</dt><dd>{claim_count}개</dd></div>'
            f'<div><dt>표시 중인 제출 과제</dt><dd>{len(overview["latest"])}개</dd></div>'
            '</dl><div class="portal-grid">'
            f'<section class="portal-card"><h2>과제 받기</h2><p>마감순으로 실습을 선택하고 IDE 수령 코드를 발급합니다.</p><a href="{course_path}/assignments">과제 선택</a></section>'
            f'<section class="portal-card"><h2>내 점수</h2><p>과제별 이번 제출 점수와 이전 최고점, 채점 진행 상태를 확인합니다.</p><a href="{course_path}/results">내 점수·제출 이력 보기</a></section>')
    if portal.student_materials is not None:
        body += f'<section class="portal-card"><h2>내 자료</h2><p>학번별로 배정된 PDF·ZIP과 수정 배포본을 받습니다.</p><a href="{course_path}/materials">내 자료 받기</a></section>'
    if portal.exam_papers is not None:
        body += f'<section class="portal-card"><h2>시험지</h2><p>수업에 공개된 시험지를 배포 기간에 받습니다.</p><a href="{course_path}/exam-papers">시험지 받기</a></section>'
    body += ('<section class="portal-card"><h2>실습 공간</h2><p>수업의 실습 방식을 확인하고 IDE에서 과제를 실행합니다.</p>'
             '<a href="#learning-space">내 실습 공간 확인</a></section></div>')
    if getattr(session, 'member_provider', None) == 'password':
        body += _password_link()
    body += _accepted_assignments(course_path, overview, now)
    body += _learning_space(portal.services[course], session, overview)
    if overview['latest']:
        body += ('<section class="portal-section"><h2>최근 제출 확인</h2>'
                 '<p class="progress-hint">최신 제출이 채점 대기 중이면 이전 점수를 이번 점수로 표시하지 않습니다.</p>')
        body += ''.join(_result_card(course, row, current=True) for row in overview['latest'][:3])
        body += f'<a class="portal-action" href="{course_path}/results">모든 제출 현황과 이력 보기</a></section>'
    body += '<section class="portal-section"><h2>다가오는 마감</h2>'
    if available:
        body += '<ul>' + ''.join(
            f'<li>{escape(assignment_label(a))}</li>' if a.get('title_context') else
            f'<li>{escape(a["title"])} — {escape(deadline(a["due_at"]))}</li>'
            for a in available) + '</ul>'
    else:
        body += '<p class="portal-empty">지금 수령 가능한 과제가 없습니다. 교수자에게 공개 기간을 확인하세요.</p>'
    session_guidance = (
        '공통 회원 로그인은 수령 코드 발급 후에도 유지됩니다. 로그인한 시점부터 최대 10분 동안 이용할 수 있으며, '
        '공용 PC를 떠나기 전에 학생 웹에서도 로그아웃하세요.'
    )
    body += ('</section><section class="portal-section" id="ide-guide"><h2>IDE 연결 안내</h2><ol>'
             f'<li>Autograde IDE의 서버 주소를 <code>{escape(portal.api_url)}</code>로 설정합니다.</li>'
             '<li>과제 받기에서 실습을 선택하여 수령 코드를 발급합니다.</li>'
             '<li>IDE에서 코드를 입력하고 과제를 다운로드합니다. 제출 후 최신 결과를 확인합니다.</li></ol>'
             f'<p class="portal-help">{session_guidance}</p></section>')
    return body + _logout(session)


def _accepted_assignments(course_path, overview, now):
    accepted = [a for a in overview.get('assignments', []) if a.get('accepted_at')]
    latest = {row['assignment_id']: row for row in overview['latest']}
    body = '<section class="portal-section" id="accepted-assignments"><h2>내가 수락한 실습</h2>'
    body += '<p class="progress-hint">IDE에서 수령 코드 사용까지 완료한 과제입니다. 웹에서 코드를 발급하기만 한 과제는 포함하지 않습니다.</p>'
    if not accepted and overview.get('assignments_truncated'):
        body += '<p class="portal-empty">표시 중인 과제에는 수락한 실습이 없습니다.</p>'
    elif not accepted:
        body += (f'<p class="portal-empty">아직 IDE에서 수락한 실습이 없습니다. <a href="{course_path}/assignments">과제를 선택하고 수령 코드를 발급</a>한 뒤 IDE에서 입력하세요.</p>')
    else:
        body += '<div class="portal-grid">'
        for item in accepted:
            closed = bool(item.get('due_at') and item['due_at'] <= now)
            result = latest.get(item['assignment_id'])
            interrupted = result and result.get('grading_interrupted')
            status = (_STATES.get(result['state'], '제출 상태 확인 필요') if result else
                      '제출 기록 확인 필요' if item.get('has_submission') else '공식 제출 전')
            if interrupted:
                status = '채점 중단 · 접수 유지'
            body += (f'<article class="portal-card" data-accepted-assignment="{escape(item["assignment_id"], quote=True)}">'
                     f'<h3>{escape(display_title(item["title"], item.get("title_context"), include_due=False))}</h3>'
                     f'<p><strong>{status}</strong> · {"마감됨" if closed else "실습 진행 가능"}</p>'
                     f'<p>마감: {escape(deadline(item.get("due_at")))}</p>'
                     f'<p class="progress-hint">수락: {escape(deadline(item["accepted_at"]))}</p>')
            if interrupted:
                body += (f'<p><a href="{course_path}/results#current-{escape(result["submission_id"], quote=True)}">'
                         '접수번호와 채점 중단 안내 확인</a></p>')
            if closed and not interrupted:
                body += '<p class="progress-hint">기존 작업과 제출 이력을 확인하세요. 추가 제출 가능 여부는 교수자에게 문의하세요.</p>'
            elif not closed:
                body += f'<a href="{course_path}/assignments">수령 코드 다시 발급</a> · <a href="#ide-guide">IDE에서 이어하기 안내</a>'
            body += '</article>'
        body += '</div>'
    if overview.get('assignments_truncated'):
        body += ('<p class="progress-hint">일부 과제만 표시합니다. 전체 과제에서 IDE 수락 시각을 확인하세요.</p>'
                 f'<a class="portal-action" href="{course_path}/results?kind=assignments&amp;page=1">전체 과제 보기</a>')
    return body + '</section>'


def _learning_space(service, session, overview):
    read = getattr(service, 'learning_runtime_student_overview', None)
    state = runtime_overview((lambda: read(session.credential)) if callable(read) else None)
    if state.get('remote_practice_enabled') is False:
        return ('<section class="portal-section" id="learning-space"><h2>내 실습 환경</h2>'
                '<p data-runtime-state="local">이 수업은 학생 PC에서 실습합니다. IDE에서 과제를 열어 실행하고, '
                '채점을 받으려면 공식 제출을 선택하세요.</p></section>')
    body = '<section class="portal-section" id="learning-space"><h2>내 원격 실습 공간</h2>'
    if state['status'] == 'disabled':
        return body + ('<p class="portal-empty" data-runtime-state="disabled">이 수업의 원격 실행공간은 아직 설정되지 않았습니다. '
                       '과제 파일과 제출 기능은 기존 IDE에서 이용하세요.</p></section>')
    if state['status'] == 'unavailable':
        return body + ('<p class="portal-help" data-runtime-state="unavailable" role="alert">현재 원격 실습 연결을 확인하지 못했습니다. '
                       '잠시 후 새로고침하고, 반복되면 교수자에게 실행 환경 확인을 요청하세요. 실행공간이 삭제되었다는 뜻은 아닙니다.</p></section>')
    body += ('<p class="portal-help" data-runtime-state="ready">원격 실행 관리자에 연결되어 있습니다. '
             'IDE에서 과제를 열고 원격 실습 환경을 준비하세요. 웹 방문만으로 실행공간을 만들지 않습니다.</p>')
    assignments = {row['assignment_id']: row for row in overview.get('assignments', []) if row.get('accepted_at')}
    spaces = [row for row in state['sessions'] if row.get('assignment_id') in assignments]
    if spaces:
        body += '<div class="portal-grid">'
        for item in spaces:
            body += (f'<article class="portal-card"><h3>{escape(assignment_label(assignments[item["assignment_id"]]))}</h3>'
                     f'<p><strong>{RUNTIME_STATES.get(item.get("status"), "상태 확인 필요")}</strong></p>'
                     f'<p>사용 기한: {escape(time_label(item.get("expires_at")))}</p>'
                     f'<p class="progress-hint">연결된 서버 작업 저장본: <code>{escape(str(item.get("checkpoint_id") or "확인 필요"))}</code></p></article>')
        body += '</div>'
    else:
        body += '<p class="portal-empty">표시할 실행공간이 없습니다. IDE의 원격 실습 화면에서 환경 준비를 선택하세요.</p>'
    body += ('<p class="progress-hint">작업 저장은 공식 제출과 별도입니다. 실습 종료 전 IDE에서 최신 작업의 서버 저장과 공간 삭제 결과를 확인하세요. '
             '이곳의 저장본 식별자는 마지막으로 연결한 버전이며, 아직 전송하지 않은 편집 내용의 저장을 보장하지 않습니다.</p></section>')
    return body


def _attempt_page(portal, course, cookies, key, session, sid):
    back = f'<p><a class="portal-action" href="/courses/{course}/results">내 점수로 돌아가기</a></p>'
    try:
        row, payload = published_attempt(portal.services[course].state, session.credential, sid)
        body = render_attempt(course, row, payload, csrf=session.csrf)
        title, status = '채점 상세', 200
    except PlatformNotFound:
        title, status = '결과를 확인할 수 없습니다', 404
        body = '<p>아직 공개되지 않았거나 현재 볼 수 없는 제출입니다. 내 점수에서 공개 상태를 확인하세요.</p>' + back
    except GradingError:
        title, status = '채점 상세를 불러오지 못했습니다', 503
        body = ('<p>잠시 후 다시 시도하세요. 같은 문제가 반복되면 접수번호를 교수자에게 알려 주세요.</p>'
                f'<p>접수번호: <code>{escape(sid)}</code></p>' + back)
    response = portal._page(title, body + _logout(session), wide=True, status=status,
                            navigation=portal._student_nav(course, 'attempt', session))
    portal._confirm_student_session(course, cookies, key, session)
    return response


def request(portal, method, path, form, cookies, origin):
    match, attempt = _PATH.fullmatch(path), _ATTEMPT.fullmatch(path)
    source = _SOURCE.fullmatch(path)
    if not (match or attempt or source):
        return None
    course, section, login_action = match.groups() if match else ((attempt or source)[1], 'results', None)
    if course not in portal.services:
        return portal._page('페이지 없음', '<p><a href="/student">교과목 선택으로 돌아가기</a></p>', status=404)
    if portal.courses is not None and not portal.courses.is_active(course):
        return portal._page('수업 이용 불가', '<p>현재 운영 중인 수업이 아닙니다.</p>', status=403)
    acknowledge = attempt and attempt[3] == '/guidance/acknowledge'
    if (method not in {'GET', 'POST'} or (method == 'POST' and not (login_action or acknowledge or source))
            or ((acknowledge or source) and method != 'POST')):
        return portal._page('요청 방식 확인', '<p>학생 포털의 안내와 버튼을 사용하세요.</p>', status=405)
    if method == 'POST' and origin != portal.web_url:
        return portal._origin_denied(course, destination=section)
    try:
        if method == 'POST' and login_action:
            raw, _session = portal._login_session(course, form, cookies, destination=section)
            return PlatformResponse(303, None, {'Location': f'/courses/{course}/{section}', **portal._login_headers(course, raw)})
        with portal.lock:
            try:
                key, session = portal._session(course, cookies)
            except PlatformAPIError:
                return portal._entry(course, destination=section)
            if acknowledge:
                from .student_workbench_api import acknowledge_form
                location = f'/courses/{course}/results/{attempt[2]}#guidance'
                try:
                    acknowledge_form(portal.services[course].state, session, attempt[2], form)
                except PlatformConflict:
                    # Only a verified owner can encounter a revision conflict.
                    return course_recovery_page(portal, course, cookies, key, session,
                        section='attempt', status=409, title='피드백을 다시 확인하세요',
                        message='피드백이 변경되어 확인 기록을 남기지 않았습니다. 최신 내용을 다시 열어 주세요.',
                        retry=location, label='이 제출의 피드백 다시 보기')
                except (PlatformNotFound, PlatformAPIError) as exc:
                    status = exc.status if isinstance(exc, PlatformAPIError) else 404
                    return portal._page('피드백을 다시 확인하세요',
                        '<p role="alert">확인 처리를 완료하지 못했습니다. 내 점수에서 다시 열어 주세요.</p>', status=status)
                return PlatformResponse(303, None, {'Location': location})
        if source:
            from .student_source import download
            try:
                response = download(portal, course, source[2], session, form)
            except PlatformAPIError as exc:
                return course_recovery_page(portal, course, cookies, key, session, section='attempt',
                    status=exc.status, title='제출 코드 다운로드 확인', message=exc.safe_message,
                    retry=f'/courses/{course}/results', label='내 점수로 돌아가기')
            return portal._checked_student_page(course, cookies, key, session, response)
        if attempt:
            return _attempt_page(portal, course, cookies, key, session, attempt[2])
        if section == 'results' and form:
            return _records_page(portal, course, cookies, key, session, form)
        # Reading a worker status must not hold the shared login/session lock.
        # Each projection authenticates its credential and we check again after
        # the potentially slower worker read so logout/revocation still wins.
        overview = submission_overview(portal.services[course].state, session.credential)
        gradebook = None
        if section == 'results' and portal.gradebook:
            _, member, _account = portal.members.session(cookies)
            member_verifier = member.member_verifier
            gradebook = portal.gradebook.student_view(course, session.credential, member_verifier=member_verifier)
        body = (_home(portal, course, session, overview) if section == 'portal'
                else _results(portal, course, session, overview, gradebook))
        from .student_privacy_web import prompt_html
        body += prompt_html(course, session, portal._course_label(course))
        response = portal._page('내 수업' if section == 'portal' else '내 점수 · 제출 현황', body, wide=True, enhanced=True,
                                navigation=portal._student_nav(course, section, session))
        portal._confirm_student_session(course, cookies, key, session)
        return response
    except (ValueError, InvalidSignedValue, PlatformAPIError, PlatformAccessDenied) as exc:
        status = exc.status if isinstance(exc, PlatformAPIError) else 403
        message = ('서버가 잠시 바쁩니다. 잠시 후 다시 시도하세요.' if status == 503 else
                   '학번·개인 비밀번호와 인증 상태를 확인하고 다시 로그인하세요.')
        return portal._entry(course, message, status, destination=section)
