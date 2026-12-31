"""Course opening checklist. Render only after instructor scope has been checked."""
from datetime import datetime, timedelta, timezone
from html import escape
import re
import time
from urllib.parse import quote, urlencode

from .assignment_choice import display_title, due_label
from .course_labels import course_location_label, google_join_hint
from .instructor_assignment_handoff import _local_only
from .instructor_navigation import can_manage_courses
from .institution_plugins import enabled_plugins
from .platform_state import utc_iso
from .student_registration import _classroom_only, course_roster_query


_KST = timezone(timedelta(hours=9))
_AREAS = {
    'portal': '포털 화면', 'external': '외부 접속·제출 경로', 'workers': '채점 작업자',
    'records': '제출 기록', 'storage': '저장 공간', 'delay': '채점 지연',
    'timing': '채점 시간 미확인', 'submission_unknown': '제출 상태 미확인',
}
_LABELS = {
    'not_checked': '점검 전', 'checking': '점검 중', 'stale': '다시 점검 필요',
    'unavailable': '점검 결과 확인 불가', 'attention': '확인 필요', 'observed': '점검 통과',
}

SERVICE_CHECK_STYLE = """
.lesson-service{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px;padding:12px 0;
 border-block:1px solid var(--border);margin:14px 0;overflow-wrap:anywhere;word-break:keep-all}
.lesson-service>div{flex:1 1 320px;min-width:0}
.lesson-service .check-label{display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap}
.lesson-service .check-label time,.lesson-service p{font-size:.875rem;color:var(--muted);line-height:1.5}
.lesson-service p{margin:5px 0 0}
"""

STYLE = """
.open-lessons .ui-toolbar{margin:0 0 8px;align-items:center}
.open-lessons .ui-toolbar h3{margin:0}
.open-lessons .lesson-asof{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 16px}
.open-lessons .lesson-asof time{font-variant-numeric:tabular-nums}
.open-lessons .ui-assignment-list{margin:12px 0}
.open-lessons .ui-assignment-list li{display:grid;grid-template-columns:minmax(0,1fr) minmax(192px,auto) auto;
 gap:12px 20px;align-items:center;padding:16px 0}
.open-lessons .ui-assignment-list li>div{min-width:0;overflow-wrap:anywhere}
.open-lessons .ui-assignment-list p{font-variant-numeric:tabular-nums;line-height:1.65}
.open-lessons .receipt-count strong{display:inline-block;margin-bottom:3px;font-size:15px}
.open-lessons [data-stage=open]{color:var(--link)}
.open-lessons [data-stage=quiet]{color:var(--muted)}
.open-lessons .receipt-errors{color:var(--error);font-weight:650}
.open-lessons .lesson-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:end}
.open-lessons .lesson-actions .ui-action{min-height:44px;margin:0}
@media(max-width:1120px){
 .open-lessons .ui-assignment-list li{grid-template-columns:minmax(0,1fr) minmax(175px,auto)}
 .open-lessons .lesson-actions{grid-column:1/-1;justify-content:start}
}
@media(max-width:640px){
 .open-lessons .ui-assignment-list li{grid-template-columns:minmax(0,1fr);gap:10px}
 .open-lessons .lesson-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .open-lessons .lesson-actions .ui-action{padding-inline:6px;justify-content:center;text-align:center;word-break:keep-all}
 .open-lessons .lesson-actions a:first-child:nth-last-child(odd){grid-column:1/-1}
}
.course-start{margin:16px 0 24px;padding:20px;border:1px solid var(--border);background:var(--surface);min-width:0}
.course-start h3,.course-start p{margin:0 0 8px}
.course-start ol{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:8px;list-style:none;margin:16px 0;padding:0}
.course-start li{display:grid;align-content:start;gap:4px;background:var(--soft);border-inline-start:3px solid var(--border);padding:12px;min-width:0}
.course-start li[data-current]{border-color:var(--accent,var(--text));color:var(--link)}
.course-start li span{font-size:.9rem;color:var(--muted)}
.course-start .current-task{font-size:.875rem;font-weight:650;color:var(--link)}
.course-start .next-assignment{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;overflow-wrap:anywhere}
.course-start .next-assignment span{font-size:.9rem;color:var(--muted)}
.course-start .next-assignment strong{min-width:0}
.course-start [data-course-invitation][open]{margin:12px 0;padding:12px;background:var(--soft)}
.course-start [data-handoff-status]:empty{display:none}
.course-start>[data-testid=course-actions]{margin:12px 0}
.course-start .connections{display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap;margin-top:16px;border-top:1px solid var(--border);padding-top:12px}
.course-start .connections a{font-weight:650}
.course-start .connections span{color:var(--muted)}
.course-start .activation-status{padding:12px;background:var(--soft);margin:12px 0}
.course-start .activation-status[data-empty]{background:transparent;margin:0;padding:0}
.course-start .activation-status[data-empty] .ui-actions>*{flex:none;padding-inline:0}
.course-start .activation-status[data-empty] .ui-actions{gap:0 12px}
.course-start .activation-status p{margin:6px 0 0}
.course-start .activation-status .empty{color:var(--muted);padding:6px}
.course-start .ui-actions,.course-start .handoff-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.course-start details{min-width:0;margin-top:12px}
.course-start summary{cursor:pointer;font-weight:650;overflow-wrap:anywhere;line-height:1.5;padding:10px 0;min-height:44px;box-sizing:border-box}
.course-start [data-course-invitation] details{margin-top:4px}
.course-start [data-course-invitation] details summary{font-size:.9rem}
.course-start .handoff-actions button{min-height:44px}
.course-start textarea,.course-start input{box-sizing:border-box;width:100%;max-width:100%;margin:8px 0}
.course-start [hidden]{display:none!important}
#course-status{scroll-margin-top:24px}
#course-status h4{margin:12px 0;font-size:1.125rem;overflow-wrap:anywhere}
#course-status .opening-heading{display:flex;align-items:center;gap:4px 12px;flex-wrap:wrap;justify-content:space-between}
#course-status [data-testid=course-opening-review] p{word-break:keep-all;overflow-wrap:anywhere}
#course-status .opening-facts{display:grid;grid-template-columns:1fr 1fr 1.3fr;gap:1px;padding:1px;background:var(--border);margin:12px 0}
#course-status .opening-facts div{background:var(--soft);padding:12px 16px}
#course-status .opening-facts dt{font-size:.875rem;color:var(--muted)}
#course-status .opening-facts dd{margin:6px 0 0;font-weight:650;word-break:keep-all;text-wrap:balance;overflow-wrap:anywhere}
#course-status form{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;border-top:1px solid var(--border);padding-top:12px}
#course-status form label{display:flex;align-items:center;gap:8px;min-height:44px;margin:0}
#course-status form input[type=checkbox]{flex:none;margin:0}
#course-status form button{margin:0}
@media(max-width:720px){
 #course-status .opening-facts{grid-template-columns:minmax(0,1fr)}
 #course-status .opening-facts div{display:flex;gap:16px;justify-content:space-between;align-items:baseline;padding:10px 12px}
 #course-status .opening-facts dt{flex:none}
 #course-status .opening-facts dd{margin:0;text-align:right}
 #course-status form button{width:100%}
}
@media(max-width:800px){
 .course-start ol{grid-auto-flow:row;gap:2px}
 .course-start li{display:flex;flex-wrap:wrap;gap:4px 12px;justify-content:space-between;align-items:baseline;padding:8px 12px}
}
@media(max-width:600px){.course-start{padding:14px}
 .course-start :is(.handoff-actions,.ui-actions)>*{flex:1 1 auto;text-align:center;justify-content:center}
 .course-start :is(.handoff-actions,.ui-actions)>.primary{flex-basis:100%}}
"""


def _counts(state, key, google, flags, *, active):
    """Aggregate in SQLite without materializing student identities, credentials or code."""
    with state._connection() as db:
        db.execute('BEGIN')
        # Some standalone instructor installations have no membership portal.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_accounts'").fetchone():
            return None
        linked = google and bool(db.execute('SELECT 1 FROM google_classrooms WHERE course_key=?', (key,)).fetchone())
        classroom_only = linked and flags.classroom and not flags.google_login
        roster = course_roster_query(managed=google, classroom_only=classroom_only, include_external=True)
        manual = active and (not google or classroom_only)
        # A CSV replacement never revokes old grants. Count the intersection,
        # not just the two totals (which can match with no student in common).
        # Match instructor_students._verification_step. Only a pending application
        # or a valid code from this course enters the queue. Group codes once,
        # never scan the token history separately for each roster entry.
        listed, ready, attached, invitable, issue, entry = db.execute("""
            WITH roster AS (""" + roster + """), connected AS (
            SELECT s.student_key FROM platform_enrollments e
            JOIN platform_students s ON s.id=e.student_id
            JOIN student_accounts a ON a.student_key=s.student_key AND a.student_id=s.id
            JOIN platform_student_passwords pw ON pw.enrollment_id=e.id AND pw.password_hash=a.password_hash
            WHERE e.course_key=:course AND e.active=1 AND s.active=1 AND a.active=1 AND a.verified=1
              AND (pw.locked_until IS NULL OR pw.locked_until<=:now)
              AND (:login OR NOT EXISTS (SELECT 1 FROM google_student_links g WHERE g.student_key=a.student_key))
            ), outstanding AS (
                SELECT DISTINCT student_key FROM student_membership_tokens
                WHERE :manual AND course_key=:course AND purpose='activate'
                  AND used_at IS NULL AND expires_at>:clock
            ), candidates AS (
                SELECT student_key FROM student_course_registrations
                WHERE :manual AND course_key=:course AND status='pending'
                UNION SELECT student_key FROM outstanding
            ), verification AS (
                SELECT o.student_key IS NOT NULL AS issued
                FROM candidates q
                JOIN student_accounts a ON a.student_key=q.student_key AND a.active=1 AND a.verified=0
                LEFT JOIN outstanding o ON o.student_key=q.student_key
                LEFT JOIN roster r ON r.student_key=q.student_key
                LEFT JOIN platform_students s ON s.student_key=q.student_key
                LEFT JOIN platform_enrollments e ON e.student_id=s.id AND e.course_key=:course
                LEFT JOIN platform_student_passwords pw ON pw.enrollment_id=e.id
                WHERE (r.student_key IS NOT NULL OR e.id IS NOT NULL)
                  AND (r.admission IS NULL OR r.admission IN ('awaiting_activation','matched'))
                  AND (s.id IS NULL OR s.active=1) AND (e.id IS NULL OR e.active=1)
                  AND (pw.locked_until IS NULL OR pw.locked_until<=:now)
                  AND NOT EXISTS (SELECT 1 FROM google_student_links g WHERE g.student_key=q.student_key)
            )
            SELECT count(*), (SELECT count(*) FROM connected), count(c.student_key),
                   count(*) FILTER (WHERE admission IS NULL OR admission NOT IN ('blocked','conflict','missing_classroom','account_method')),
                   (SELECT count(*) FROM verification WHERE NOT issued),
                   (SELECT count(*) FROM verification WHERE issued)
            FROM roster r LEFT JOIN connected c ON c.student_key=r.student_key
        """, dict(course=key, now=utc_iso(), clock=time.time(), manual=manual,
                  login=flags.google_login, classroom_only=_classroom_only(db))).fetchone()
        matches = db.execute("""
            SELECT count(*) FROM google_roster_students r JOIN google_classroom_students m
            ON m.course_key=r.course_key AND m.email=r.email WHERE r.course_key=?
        """, (key,)).fetchone()[0] if linked else listed
    return listed, ready, linked, matches, attached, invitable, issue, entry


def _verification_panel(base, issue, entry):
    quiet = '' if issue or entry else ' data-empty'
    body = (f'<div class="activation-status" data-testid="course-verification" role="group"{quiet} '
            'aria-label="분반 본인 확인"><div class="ui-actions"><strong>학생 본인 확인</strong>')
    for name, label, count in (('issue_needed', '발급 대기', issue), ('awaiting_entry', '입력 대기', entry)):
        if count:
            kind = 'secondary' if issue and name == 'awaiting_entry' else 'primary'
            body += (f'<a class="ui-action {kind}" href="{base}/students?status={name}">'
                     f'{label} {count}명</a>')
        else:
            body += f'<span class="empty">{label} 0명</span>'
    body += f'<a class="ui-action quiet" href="{base}">수강 상태 새로고침</a></div>'
    if issue:
        body += '<p>발급 대기 명단에서 학생 본인을 확인하세요. 화면 공유를 멈추고 활성화 코드를 해당 학생에게만 전달하세요.</p>'
    if entry:
        body += '<p>학생에게 발급 후 15분 안에 학생 포털에서 코드를 입력하도록 안내하세요. 재발급하면 이전 코드는 만료됩니다.</p>'
    return body + '</div>'


def _invitation(web, course, google_login, *, expanded):
    url = web.web_url.rstrip('/') + '/app/student?' + urlencode({'course_key': course['course_key']})
    title = course_location_label(course)
    instructions = ('명단에 등록한 이메일의 Google 계정으로 로그인하세요. 다른 계정이 보이면 계정을 바꿔 주세요.'
                    if google_login else
                    '처음 이용하면 학번과 개인 비밀번호로 회원가입하세요. 이미 가입했다면 로그인하세요.\n'
                    '수업명과 분반을 확인한 뒤 수강 신청하세요. 본인 확인이 필요하면 교수자에게 개별적으로 요청하고 '
                    '받은 활성화 코드를 학생 포털에 입력하세요.')
    notice = f'{title}\n{url}\n{instructions}\n비밀번호와 개인 코드를 다른 사람에게 보내지 마세요.'
    local = ('<p class="notice warning">이 주소는 현재 컴퓨터에서만 열립니다. '
             '다른 기기에 공지하려면 학생이 접속할 수 있는 포털 주소를 먼저 설정하세요.</p>'
             if _local_only(web.web_url) else '')
    return f"""<details data-course-invitation{' open' if expanded else ''}>
<summary>학생 초대 링크와 수강 안내</summary>
<p>{escape(title)}</p>{local}
<input data-handoff-url aria-label="학생용 수업 링크" readonly dir="ltr" value="{escape(url)}">
<div class="handoff-actions"><button type="button" class="ui-action {'primary' if expanded else 'secondary'}" data-copy-notice hidden>수강 안내 복사</button>
<button type="button" class="ui-action secondary" data-copy-url hidden>링크만 복사</button>
<a class="ui-action quiet" href="{escape(url)}" target="_blank" rel="noopener noreferrer">학생 화면 열기 (새 탭)</a></div>
<p data-handoff-status role="status"></p>
<details><summary>안내문 미리보기 · 직접 복사</summary>
<textarea readonly rows="6" data-handoff-notice aria-label="학생에게 보낼 수강 안내">{escape(notice)}</textarea></details>
</details>"""


def _submission_action(base, progress):
    """The scoped results gateway keeps the release filter for both dashboard implementations."""
    assignment = progress['assignment_id']
    title = escape(display_title(progress['title'], progress['title_context'], include_due=False))
    context = escape(due_label(progress['due_at']))
    received = progress['received']
    caption = '최근 제출이 있는 과제' if received else '먼저 안내할 과제'
    body = (f'<p class="next-assignment" data-testid="next-assignment"><span>{caption}</span>'
            f'<strong>{title}</strong><span>{context}</span></p>')
    results = (base + '/submissions?' + urlencode({'assignment_id': assignment}),
               '최근 제출 결과 확인' if received else '제출·미제출 명단 보기')
    if re.fullmatch(r'[A-Za-z0-9_-]{1,256}', assignment):
        notice = (base + '/assignments/' + quote(assignment, safe='') + '#student-handoff', '과제 수령 안내 열기')
        return body, [results, notice] if received else [notice, results]
    return body, [results]


def lesson_room_id(assignment, enrolled):
    """The classroom and results gateways accept different sets of legacy CLI keys."""
    if (type(enrolled) is int and enrolled > 0 and isinstance(assignment, str)
            and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', assignment)):
        return assignment
    return None


def open_lessons(base, catalog, stamp, *, results):
    """One section's nearest open releases. Link to the exact roster, never a student or a score."""
    count = catalog['count']
    body = ('<section class="open-lessons" data-testid="course-lessons" aria-labelledby="open-lessons-title">'
            '<div class="ui-toolbar">'
            f'<h3 id="open-lessons-title">진행 중인 과제 {count}개</h3>'
            f'<a class="ui-action" href="{base}/assignments?visibility=open">진행 과제 전체 보기</a></div>'
            '<p class="meta">분반 전체 마감 기준입니다. 마감 후 개인 연장은 과제 관리에서 확인하세요.</p>')
    if not count:
        return body + '<p>진행 중인 과제가 없습니다. 초안·공개 예약·마감 과제는 과제 관리에서 확인하세요.</p></section>'
    order = '마감이 가까운 순' + (f' · 전체 {count}개 중 5개 표시' if count > 5 else '')
    body += (f'<p class="meta lesson-asof"><span>{order}</span>'
             f'<time datetime="{escape(catalog["generated_at"])}">{escape(stamp)} KST 기준</time></p>'
             '<ul class="ui-assignment-list">')
    for row in catalog['items']:
        title = escape(display_title(row['title'], row['title_context'], include_due=False))
        assignment = row['assignment_id']
        sent = row['submitted_students']
        total = row['enrolled']
        pending = total - sent
        if not total:
            summary, tone = '수강생 없음', 'quiet'
        elif pending:
            summary, tone = f'미제출 {pending}명', 'open'
        else:
            summary, tone = '전원 제출', 'all'
        body += (f'<li><div><h4>{title}</h4><p>{escape(due_label(row["due_at"]))}</p></div>'
                 f'<div class="receipt-count"><strong data-stage="{tone}">{summary}</strong>'
                 f'<p>전체 제출 {sent}명 · IDE 수락 {row["accepted_students"]}명</p>')
        if row.get('resubmitted_students') or row.get('published_students'):
            body += (f'<p>재제출 {row["resubmitted_students"]}명 · '
                     f'최신 결과 공개 {row["published_students"]}명</p>')
        if row['waiting'] or row['errors']:
            states = []
            if row['errors']:
                states.append(f'<span class="receipt-errors">처리 오류 {row["errors"]}명</span>')
            if row['waiting']:
                states.append(f'채점·공개 대기 {row["waiting"]}명')
            body += '<p>' + ' · '.join(states) + '</p>'
        body += '</div><div class="lesson-actions">'
        query = escape(urlencode({'assignment_id': assignment}))
        if lesson_room_id(assignment, total):
            body += (f'<a class="ui-action secondary" href="{base}/classroom?{query}" '
                     f'aria-label="{title} 실습 교실 열기">실습 교실 열기</a>')
        if results:
            body += (f'<a class="ui-action secondary" href="{base}/submissions?{query}" '
                     f'aria-label="{title} 제출·미제출 명단">제출 현황</a>')
        if re.fullmatch(r'[A-Za-z0-9_-]{1,256}', assignment):
            body += (f'<a class="ui-action" href="{base}/assignments/{assignment}" '
                     f'aria-label="{title} 관리">과제 확인·관리</a>')
        body += '</div></li>'
    return (body + '</ul><p class="meta">현재 수강생의 최신 공식 제출만 한 번씩 셉니다. '
            '웹 제출에는 IDE 수락이 필요 없습니다. 접수 후에도 채점·공개 상태를 확인하세요.</p></section>')


def start_panel(web, course, catalog):
    if course['status'] == 'archived' or (web.principal and web.principal.read_only):
        return ''
    key, base = course['course_key'], web._base(course)
    active = course['status'] == 'active'
    protected = web._google_managed(course)
    flags = enabled_plugins(web)
    counts = _counts(web.students.state, key, protected, flags, active=active)
    listed, ready, linked, matches, attached, invitable, issue, entry = counts or (0, 0, False, 0, 0, 0, 0, 0)
    account_checks = 0 if protected else listed - invitable
    is_google = protected and flags.google_login
    # A linked Classroom must never silently fall back to the CSV alone.
    suspended = protected and not (flags.classroom if linked else flags.google_login)
    opened = catalog['count'] if active and catalog else 0
    progress = catalog.get('progress') if opened and web.assignments is not None else None
    received = progress['received'] if progress else None
    target = base + ('/registrations/google' if protected else '/registrations#roster-management')
    if suspended:
        target = base + '/students'
    if not counts or suspended:
        next_step, tip = 0, ('외부 명단 연동이 중지되었습니다. 신규 등록은 기관 관리자에게 문의하세요.'
                             if suspended else '수강생 관리에서 명단과 계정 상태를 확인하세요.')
    elif not listed:
        next_step, tip = 0, ('Google 수강 명단에 학번과 이메일을 등록하세요.' if protected else
                             '학번을 한 줄에 하나씩 적은 CSV를 등록하세요. 학생이 수강 신청과 본인 확인을 마치면 연결됩니다.')
    elif linked and not matches:
        next_step, tip = 0, '학번·이메일 명단과 Classroom에 일치하는 이메일이 없습니다. 명단과 동기화 상태를 확인하세요.'
    elif account_checks and not invitable:
        next_step, tip = 0, '현재 명단에서는 학번으로 참여할 학생이 없습니다. 학생 초대 전에 계정 방식을 확인하세요.'
    elif not invitable:
        next_step, tip = (2 if active else 0), '현재 명단으로 참여할 수 있는 계정이 없습니다. 외부 명단의 계정 충돌과 기관 로그인 설정을 확인하세요.'
    elif not active:
        next_step, tip = 1, ('수업 운영을 시작하세요. ' + google_join_hint(linked)
                             if is_google else '학생이 이 분반을 찾고 수강 신청을 할 수 있도록 수업 운영을 시작하세요.')
    elif issue or entry:
        next_step, tip = 2, ''
    elif not attached:
        next_step, tip = 2, '수강 안내를 복사해 이 분반 학생에게 전달하세요.'
    elif not opened and web.assignments is not None:
        next_step, tip = 3, '과제를 검증하고 공개하세요. 예약·마감 과제는 진행 중인 과제 수에 포함되지 않습니다.'
    elif progress and not received:
        next_step, tip = 4, '학생에게 과제 수령 안내를 전달하세요. 과제 수령이나 예제 실행만으로는 공식 제출되지 않습니다.'
    elif progress:
        next_step, tip = None, '진행 중인 과제에서 학생별로 마지막에 제출한 답안만 집계합니다. 채점 중이거나 공개 전인 제출도 포함됩니다.'
    else:
        next_step, tip = None, ('아직 연결되지 않은 학생의 이용 상태를 확인하세요.' if attached < listed
                                else '현재 명단의 모든 학생이 수강을 연결했습니다.')
    if linked and not suspended and 0 < matches < listed:
        tip += f' 등록한 {listed}명 중 {matches}명의 이메일이 Classroom 명단과 일치합니다.'
    steps = [
        ('수강 명단', f'등록 {listed}명' if counts else '명단 확인'),
        ('수업 운영', '운영 중' if active else '준비 중'),
        ('수강 연결', f'이용 가능 {ready}명' if active and counts else '운영 후 확인' if not active else '학생별 확인'),
    ]
    if web.assignments is not None:
        steps.append(('과제 공개', f'진행 중 {opened}개' if active else '운영 후 공개'))
        steps.append(('공식 제출', f'접수 {received}건' if received is not None else
                      '현황 확인' if opened else '과제 공개 후 확인'))
    heading = '수업 시작 준비' if next_step is not None else '수업 운영 현황'
    body = f'<section class="course-start" data-testid="course-start"><h3>{heading}</h3><ol aria-label="수업 진행 단계">'
    for index, (name, value) in enumerate(steps):
        attr = ' data-current aria-current="step"' if next_step == index else ''
        body += f'<li{attr}><strong>{index+1}. {name}</strong><span>{value}</span></li>'
    body += '</ol>'
    if account_checks:
        body += (f'<p class="notice warning"><a href="{base}/students?status=account_method">'
                 f'계정 방식 확인 필요 {account_checks}명 보기</a> · 해당 학생에게 가입을 안내하기 전에 '
                 '학번과 수업의 로그인 방식을 기관 관리자와 확인하세요.</p>')
    invite = active and invitable and not suspended
    expand_invitation = invite and next_step == 2 and not (issue or entry)
    if next_step is not None:
        body += f'<p class="current-task">다음 할 일 · {steps[next_step][0]}</p>'
    if (issue or entry) and not suspended and not is_google:
        body += _verification_panel(base, issue, entry)
    if next_step == 0 and counts and not protected and not listed and (flags.classroom or flags.google_login):
        tip = '학번·비밀번호로 참여하는 일반 수업은 학번 CSV를 등록하세요. '
        if flags.classroom:
            tip += 'Classroom 명단과 대조하려면 먼저 분반을 연결한 뒤 학번·이메일 CSV를 등록하세요.'
        else:
            tip += 'Google 로그인 수업은 학번·이메일 CSV를 등록하세요.'
    if tip:
        body += f'<p>{tip}</p>'
    actions = []
    if expand_invitation:
        body += _invitation(web, course, is_google, expanded=True)
    if progress and next_step in (4, None):
        assignment, actions = _submission_action(base, progress)
        body += assignment
    body += '<div class="ui-actions" data-testid="course-actions">'
    if next_step == 0 and counts and not suspended:
        actions.append((target, '수강 명단 등록'))
        if not protected and (flags.google_login or flags.classroom):
            label = 'Google 명단·Classroom 연결' if flags.classroom else 'Google 명단 등록'
            actions.append((base + '/registrations/google', label))
    if not active:
        actions.append((base + '/settings#course-status', '수업 운영 시작하기'))
    if protected and not suspended and next_step != 0:
        actions.append((target, 'Google 명단·연결 상태'))
    if next_step != 0 or not counts or suspended:
        actions.append((base + '/students', '학생 명단 관리'))
    if web.assignments is not None:
        actions += [(base + '/assignments/new', '새 과제 만들기'), (base + '/assignments/import', '이전 과제 가져오기')]
    if next_step == 3:
        actions.insert(0, (base + '/assignments', '과제 관리'))
    if web.principal and web.principal.role == 'admin' and web.identities and web.identities.browser_auth:
        actions.append(('/instructor/accounts?' + urlencode({'course_key': key}) + '#course-grants', '담당 교수자 배정'))
    for index, (url, label) in enumerate(actions):
        kind = 'primary' if index == 0 and not (issue or entry or expand_invitation) else 'secondary'
        body += f'<a class="ui-action {kind}" href="{escape(url)}">{label}</a>'
    body += '</div>'
    if active and counts and (listed or ready):
        body += '<div class="connections" data-testid="course-connections">'
        body += f'<strong>현재 명단 {listed}명 중 {attached}명 이용 가능</strong>'
        if listed > attached and not suspended:
            body += f'<a class="ui-action secondary" href="{base}/students?status=listed_waiting">명단 확인 필요 {listed-attached}명 보기</a>'
        if ready > attached:
            if suspended:
                body += f'<span>명단 외 이용 가능 {ready-attached}명</span>'
            else:
                body += f'<a class="ui-action secondary" href="{base}/students?status=outside_ready">명단 외 이용 가능 {ready-attached}명 보기</a>'
        body += '</div>'
    if invite and not is_google and listed > attached and not (issue or entry):
        body += _verification_panel(base, 0, 0)
    if invite and not expand_invitation:
        body += _invitation(web, course, is_google, expanded=False)
    return body + '</section>'


def course_service_check(web, course):
    """Only called inside an authorized active course. No new HTTP endpoint."""
    if course['status'] != 'active' or web.operations is None:
        return ''
    try:
        state, checked_at, issues, lifetime = web.operations.course_signal()
        if state not in _LABELS or bool(issues) != (state == 'attention'):
            raise ValueError
        fields = ' · '.join(_AREAS[key] for key in issues)
        expiry = ''
        if state in ('observed', 'attention'):
            from .operations_readiness import FRESH_SECONDS
            if type(lifetime) is not int or not 0 < lifetime <= FRESH_SECONDS * 1000:
                raise ValueError
            expiry = f' data-lesson-fresh-ms="{lifetime}"'
        stamp = ''
        if state in ('attention', 'stale', 'observed'):
            instant = datetime.fromisoformat(checked_at)
            if instant.tzinfo is None:
                raise ValueError
            stamp = instant.astimezone(_KST).strftime('<time>%m/%d %H:%M KST 기준</time>')
    except Exception:
        # Optional telemetry must never prevent a teacher opening a lesson.
        state, stamp, fields, expiry = 'unavailable', '', '', ''

    admin = can_manage_courses(web)
    if state == 'observed':
        note = '포털과 제출 경로, 제출 기록, 저장 공간, 채점 대기·실행 상태와 작업자를 확인했습니다. 학생 PC에서 실제 제출도 시험하세요.'
    elif state == 'checking':
        note = '점검이 끝난 뒤 이 페이지를 새로고침하세요.'
    else:
        note = (f'{fields} 항목을 확인하세요. ' if fields else '')
        if state == 'attention' and {'records', 'storage', 'delay', 'timing', 'workers'} & set(issues):
            note += '재제출을 요청하기 전에 접수 이력을 확인하세요. '
        note += ('운영 화면에서 준비 상태를 다시 점검하세요.' if admin else
                 '수업 전 기관 관리자에게 서버 점검을 요청하세요.')
    action = ('<a class="ui-action secondary" href="/instructor/operations#classroom-readiness">'
              '서버 점검 열기</a>' if admin else '')
    tone = 'success' if state == 'observed' else 'warning' if state in ('attention', 'unavailable') else 'info'
    return (f'<aside class="lesson-service" data-testid="course-service-check" aria-label="최근 서버 점검"{expiry}>'
            f'<div><div class="check-label"><strong>수업 서버</strong><span role="status" class="ui-badge" data-tone="{tone}">'
            f'{_LABELS[state]}</span>{stamp}</div><p>{note}</p></div>{action}</aside>')
