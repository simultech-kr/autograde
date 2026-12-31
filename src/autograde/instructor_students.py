"""Course-scoped student status presentation; all mutations use existing forms."""
from html import escape
from urllib.parse import urlencode

from .course_labels import google_join_hint
from .instructor_navigation import can_view_student_results, student_results_url
from .instructor_responsive import result_table
from .institution_plugins import enabled_plugins
from .platform_state import utc_iso
from .portal_runtime_view import time_label
from .student_registration import StudentRegistration

FILTERS = (
    ('all', '전체'), ('needs_action', '확인 필요'), ('ready', '회원 수령 준비됨'),
    ('listed_waiting', '현재 명단 · 확인 필요'), ('outside_ready', '명단 외 · 이용 가능'),
    ('account_method', '계정 방식 확인 필요'),
    ('issue_needed', '활성화 코드 발급 대기'), ('awaiting_entry', '활성화 코드 입력 대기'),
    ('no_account', '회원 미가입'),
    ('unverified', '본인 확인 대기'), ('roster_missing', '허용 명단 없음'),
    ('inactive', '계정·수강 중지'), ('pending', '수강 신청 대기'),
)


def access_status(row, course_status='active'):
    """Explain readiness without changing grants or inferring unverified identity.

    Roster removal alone never revokes an existing enrollment. Readiness does not
    promise that an assignment is published or that its claim window is open.
    """
    active_enrollment = row['student_active'] == 1 and row['enrollment_active'] == 1
    locked = bool(row['locked_until'] and row['locked_until'] > utc_iso())
    credential_ready = course_status == 'active' and active_enrollment and row['has_password'] and not locked
    member_ready = bool(credential_ready and not row.get('login_disabled') and row['account_active'] == 1 and row['verified']
                        and row['account_student_id'] == row['student_id'])
    if course_status == 'preparation':
        label, reason, action = '수업 준비 중', '운영 시작 후 본인 확인과 수강 연결을 마쳐야 과제를 수령할 수 있습니다.', 'course'
    elif course_status != 'active':
        label, reason, action = '수업 보관됨', '보관된 수업에서는 과제를 수령할 수 없습니다.', 'course'
    elif row['student_active'] == 0:
        label, reason, action = '학생 이용 중지', '학생 공통 이용 상태가 중지되었습니다. 수강 재활성화만으로 해제되지 않습니다.', 'operator'
    elif row['enrollment_active'] == 0:
        label, reason, action = '수강 중지', '이 수업의 수강이 중지되었습니다. 허용 명단에 다시 넣어도 자동 재활성화되지 않습니다.', 'enrollment'
    elif locked:
        label, reason, action = '인증 잠금', '반복된 인증 실패로 잠겼습니다. 잠금 해제 시각을 확인한 뒤 재시도하세요.', 'credential'
    elif member_ready:
        label, reason, action = '회원 수령 준비됨', '회원 로그인 후 이 수업에서 과제를 선택할 수 있습니다.', 'enrollment'
    elif row['account_active'] == 0:
        label, reason, action = '회원 계정 중지', '회원 로그인이 중지되었습니다. 운영자에게 공통 계정 상태 확인을 요청하세요.', 'operator'
    elif row.get('login_disabled'):
        label, reason, action = 'Google 로그인 중지', '기관에서 Google 로그인을 껐습니다. 기존 수강 기록은 유지됩니다. 기관 관리자에게 문의하세요.', 'operator'
    elif row.get('roster_paused'):
        label, reason, action = '외부 명단 연결 중지', '기관에서 명단 연결을 다시 시작하면 수강 신청을 진행할 수 있습니다.', 'operator'
    elif row.get('admission') == 'account_method':
        label, reason, action = ('계정 방식 확인 필요',
            '이 학번은 현재 수업의 가입 방식으로 연결할 수 없습니다. 가입 안내나 코드 발급 전에 학번과 로그인 방식을 기관 관리자와 확인하세요.',
            'account_method')
    elif row.get('admission') == 'missing_classroom':
        label, reason, action = 'Classroom 명단 불일치', '등록한 이메일과 Classroom 수강 명단이 일치하는지 확인하세요.', 'external'
    elif row.get('admission') in ('conflict', 'blocked'):
        label, reason, action = '외부 명단 확인 필요', '학번과 이메일의 연결 상태 또는 중지된 계정을 확인하세요.', 'external'
    elif row.get('admission') in ('awaiting_login', 'ready'):
        label, reason, action = 'Google 로그인 대기', '학생이 명단에 등록된 Google 계정으로 다시 로그인하면 수강이 연결됩니다.', 'google'
    elif row['account_active'] is None and row['student_id'] is not None:
        label, reason, action = '기존 학생 계정 확인', '같은 학번의 학생 기록이 있습니다. 운영자에게 회원 계정 연결 확인을 요청하세요.', 'operator'
    elif row['account_active'] is None:
        label, reason, action = '회원 가입 필요', '학생이 먼저 학번으로 회원 가입한 뒤 수업을 선택해야 합니다.', 'signup'
    elif not row['verified']:
        label, reason, action = '본인 확인 필요', '학생 본인을 확인하고 활성화 코드를 발급하세요. 학생이 코드를 입력해야 완료됩니다.', 'verify'
        if not (row['eligible'] or active_enrollment):
            reason, action = '먼저 수강 허용 명단에 학번을 등록한 뒤, 본인 확인 코드를 발급하세요.', 'roster'
        elif row.get('activation_pending'):
            label = '활성화 코드 입력 대기'
            reason = '이 수업에서 발급한 코드가 유효합니다. 학생이 수강 신청 화면에서 입력하도록 안내하세요. 재발급하면 이전 코드는 무효가 됩니다.'
    elif row['enrollment_id'] is not None and not row['has_password']:
        label, reason, action = '수업 인증 미설정', '수강 기록과 회원 인증 연결을 운영자에게 확인 요청하세요.', 'operator'
    elif row['student_id'] is not None and row['account_student_id'] != row['student_id']:
        label, reason, action = '회원·학생 연결 확인', '회원 계정과 수강 기록이 일치하지 않습니다. 운영자에게 학생 정보 확인을 요청하세요.', 'operator'
    elif not row['eligible']:
        label, reason, action = '허용 명단 확인 필요', '가입·신청은 되었으나 교수자가 등록한 허용 명단에 없습니다.', 'roster'
    elif not row['request_status']:
        label, reason, action = '수업 선택 필요', '가입 학생이 학생 포털에서 이 수업을 선택해야 연결됩니다.', 'select'
    else:
        label, reason, action = '수강 연결 확인 필요', '명단과 본인 확인 상태를 확인하고 학생에게 수업을 다시 선택하도록 안내하세요.', 'roster'
    return {'label': label, 'reason': reason, 'action': action,
            'member_ready': member_ready,
            'needs_action': not member_ready, 'locked': locked}


def _verification_step(row, status):
    if status['action'] == 'verify':
        if row.get('activation_pending'):
            return 'awaiting_entry'
        if row['request_status'] == 'pending':
            return 'issue_needed'
    return None


def _matches(row, status, selected):
    if selected in ('issue_needed', 'awaiting_entry'):
        return _verification_step(row, status) == selected
    return {
        'all': True, 'needs_action': status['needs_action'], 'ready': status['member_ready'],
        'listed_waiting': bool(row['roster_listed'] and status['needs_action']),
        'outside_ready': bool(not row['roster_listed'] and status['member_ready']),
        'account_method': status['action'] == 'account_method',
        'no_account': row['account_active'] is None and status['action'] in ('signup', 'operator'),
        'unverified': row['account_active'] == 1 and not row['verified'],
        'roster_missing': not row['eligible'] and status['action'] != 'account_method',
        'inactive': row['account_active'] == 0 or row['student_active'] == 0 or row['enrollment_active'] == 0,
        'pending': row['request_status'] == 'pending',
    }[selected]


def _action(base, row, status, *, read_only=False):
    entry = base + '/students/entry/' + str(row['enrollment_id']) if row['enrollment_id'] else None
    code = base + '/registrations?' + urlencode({'student_key': row['student_key']}) + '#identity-code'
    action = status['action']
    if action == 'account_method':
        return '<span class="ui-muted roster-row-note">기관 관리자와 로그인 방식 확인</span>'
    if action == 'google':
        return '<span class="ui-muted roster-row-note">학생에게 Google 로그인 안내</span>'
    if action == 'external' and not read_only:
        return f'<a class="ui-action secondary roster-row-action" href="{base}/registrations/google">외부 명단 확인</a>'
    if entry and action in {'enrollment', 'credential', 'signup', 'operator'}:
        return f'<a class="ui-action secondary roster-row-action" href="{entry}">학생 관리<span aria-hidden="true"> →</span></a>'
    if action == 'verify' and not read_only:
        label = '코드 재발급' if row.get('activation_pending') else '본인 확인 코드 발급'
        return f'<a class="ui-action secondary roster-row-action" href="{escape(code, quote=True)}">{label}</a>'
    if action in {'roster', 'verify'}:
        return f'<a class="ui-action secondary roster-row-action" href="{base}/registrations#roster-management">명단 확인</a>'
    if action in {'signup', 'select'}:
        return '<span class="ui-muted roster-row-note">학생에게 ' + ('회원 가입' if action == 'signup' else '학생 포털에서 수업 선택') + ' 안내</span>'
    if action == 'course':
        return f'<a class="ui-action secondary roster-row-action" href="{base}/settings">수업 설정</a>'
    return '<span class="ui-muted roster-row-note">운영자에게 계정 상태 확인 요청</span>'


def student_result_targets(web, course, visible, *, query=''):
    """Keep inactive students with past work, but skip applicants without an enrollment."""
    if not can_view_student_results(web, course):
        return {}
    from .semester_results import semester_student_ids
    ids = (row['student_id'] for row in visible if row['enrollment_id'] is not None)
    eligible = semester_student_ids(web.students.state, course['course_key'], ids)
    params = {'q': query} if len(query) <= 100 else None
    return {sid: student_results_url(web._base(course), params, student_id=sid) for sid in eligible}


def _page_links(base, page, count, query, selected):
    links = []
    for number, label in ((page - 1, '이전'), (page + 1, '다음')):
        if 1 <= number <= (count + 49) // 50:
            url = base + '/students?' + urlencode({'q': query, 'status': selected, 'page': number})
            links.append(f'<a class="ui-action secondary" href="{escape(url, quote=True)}">{label} 페이지</a>')
    return ('<nav class="roster-pagination" aria-label="학생 목록 페이지">' + ''.join(links) + '</nav>') if links else ''


def _prepare_roster(web, course, query, page_value, google_managed, selected):
    """Before opening a class show roster entries, not global account/claim states."""
    base, key = web._base(course), course['course_key']
    can_write = not (web.principal and web.principal.read_only)
    flags = enabled_plugins(web)
    external = flags.google_login or flags.classroom
    suspended = False
    body = '<section class="ui-panel roster-preparation" data-testid="roster-preparation">'
    if google_managed:
        from .google_membership import GoogleMembership
        summary = GoogleMembership(web.students.state).overview(key)
        total = summary['total']
        suspended = not (flags.classroom if summary['classroom_id'] else flags.google_login)
        body += f'<h3>학번·이메일 명단 {total}명</h3>'
        if not suspended:
            body += '<p>등록한 학번과 이메일은 외부 명단 관리 화면에서 확인할 수 있습니다.</p>'
        else:
            body += '<p>기관에서 외부 명단 연결을 중지했습니다. 연결을 다시 시작하려면 기관 관리자에게 문의하세요.</p>'
    else:
        rows = [row for row in StudentRegistration(web.students.state).roster_overview(key) if row['roster_listed']]
        total = len(rows)
        body += f'<h3>수강 명단에 등록한 학번 {total}명</h3>'
        if not total and can_write:
            body += '<p>수강 명단 등록에서 CSV를 올리거나 아래에 학번을 한 명씩 추가하세요.</p>'
    if google_managed and not suspended and not any(
            row['status'] not in ('conflict', 'blocked', 'missing_classroom') for row in summary['rows']):
        body += '<p class="notice warning">현재 명단으로 참여할 수 있는 학생이 없습니다. 명단과 계정 상태를 확인하세요.</p>'
    elif google_managed and not suspended and flags.google_login:
        body += f'<p class="ui-muted">현재 수업은 준비 중입니다. 운영 시작 후 {google_join_hint(summary["classroom_id"])}</p>'
    elif not suspended:
        body += '<p class="ui-muted">현재 수업은 준비 중입니다. 운영을 시작한 뒤 학생의 수강 신청과 본인 확인을 진행할 수 있습니다.</p>'
    if can_write:
        body += '<div class="ui-toolbar roster-primary-actions">'
        if not google_managed:
            body += f'<a class="ui-action {"secondary" if total else "primary"}" href="{base}/registrations#roster-management">수강 명단 등록</a>'
        if external:
            label = 'Google 수강 명단' if flags.google_login else 'Classroom 명단 대조'
            body += f'<a class="ui-action secondary" href="{base}/registrations/google">{label}</a>'
        body += f'<a class="ui-action {"primary" if total else "secondary"}" href="{base}/settings#course-status">수업 운영 설정</a></div>'
    body += '</section>'
    if google_managed or not total:
        return body
    check_method = selected == 'account_method'
    filtered = [row for row in rows if query in row['student_key']
                and (not check_method or row['admission'] == 'account_method')]
    if check_method:
        body += '<p class="notice warning">계정 방식 확인 필요 · 초대 전에 학번과 수업의 로그인 방식을 기관 관리자와 확인하세요.</p>'
    status_field = '<input type="hidden" name="status" value="account_method">' if check_method else ''
    page = min(int(page_value), max(1, (len(filtered) + 49) // 50))
    body += ('<div class="ui-panel roster-list-panel"><div class="roster-list-heading"><h3>등록 학번 확인</h3>'
             f'<p role="status">검색 결과 {len(filtered)}명 · {page}페이지</p></div>'
             f'<form method="get" action="{base}/students" class="ui-toolbar portal-tools roster-search" role="search" aria-label="등록 학번 검색">'
             f'{status_field}'
             f'<div><label>학번<input name="q" value="{escape(query, quote=True)}" maxlength="200" type="search"></label></div>'
             f'<button type="submit" class="secondary">검색</button><a class="ui-action quiet" href="{base}/students">초기화</a></form>')
    if filtered:
        body += '<ul class="roster-keys">'
        for row in filtered[(page-1)*50:page*50]:
            note = ' · 계정 방식 확인 필요' if row['admission'] == 'account_method' else ''
            body += '<li>' + escape(row['student_key']) + note + '</li>'
        body += '</ul>'
    else:
        body += '<p class="ui-empty">일치하는 학번이 없습니다. 검색한 학번과 명단을 확인하세요.</p>'
    return body + _page_links(base, page, len(filtered), query, 'account_method' if check_method else 'all') + '</div>'


def overview(web, course, values, *, google_managed=False):
    query, selected, page_value = values.get('q', ''), values.get('status', 'all'), values.get('page', '1')
    if (not isinstance(query, str) or len(query) > 200 or not isinstance(selected, str)
            or selected not in dict(FILTERS) or not isinstance(page_value, str)
            or not page_value.isascii() or not page_value.isdigit() or not 1 <= len(page_value) <= 6 or int(page_value) < 1):
        raise ValueError('학생 검색어·상태·페이지를 확인하세요.')
    query = query.strip()
    if course['status'] == 'preparation':
        return _prepare_roster(web, course, query, page_value, google_managed, selected)
    base = web._base(course)
    read_only = bool(web.principal and web.principal.read_only)
    editable = course['status'] != 'archived' and not read_only
    flags = enabled_plugins(web)
    google_enabled = flags.google_login or flags.classroom
    rows = StudentRegistration(web.students.state).roster_overview(
        course['course_key'], include_external=google_managed and editable and google_enabled,
        google_login=flags.google_login)
    statuses = [(row, access_status(row, course['status'])) for row in rows]
    filtered = [(row, status) for row, status in statuses
                if (not query or query.casefold() in row['student_key'].casefold() or query.casefold() in row['name'].casefold())
                and _matches(row, status, selected)]
    page = min(int(page_value), max(1, (len(filtered) + 49) // 50))
    show_results = can_view_student_results(web, course)
    ready = sum(status['member_ready'] for _, status in statuses)
    needs_action = sum(status['needs_action'] for _, status in statuses)
    body = '<div class="roster-intro"><div><p class="ui-muted">가입부터 수강 연결까지, 학생별 준비 상태를 확인하세요.</p></div>'
    body += '<div class="ui-toolbar roster-primary-actions" aria-label="수강생 관리 작업">'
    if google_managed and editable:
        if google_enabled:
            label = 'Google 수강 명단 · 로그인 대기 확인' if flags.google_login else 'Classroom 명단 대조'
            body += f'<a class="ui-action primary" href="{base}/registrations/google">{label}</a>'
        else:
            body += '<span class="ui-muted">기관 설정으로 외부 명단 연결이 중지되었습니다.</span>'
        if not flags.google_login:
            body += f'<a class="ui-action secondary" href="{base}/registrations#identity-code">본인 확인 관리</a>'
    else:
        body += (f'<a class="ui-action {"primary" if editable else "secondary"}" href="{base}/registrations#roster-management">'
                 f'{"수강 명단 등록" if editable else "등록 명단 보기"}</a>'
                 f'<a class="ui-action secondary" href="{base}/registrations#identity-code">본인 확인 관리</a>')
        if editable and google_enabled:
            body += f'<a class="ui-action secondary" href="{base}/registrations/google">Google 수강 명단</a>'
    if show_results:
        target = student_results_url(base, {'q': query} if len(query) <= 100 else None)
        body += f'<a class="ui-action secondary" href="{escape(target, quote=True)}">학생별 과제 결과</a>'
    body += '</div></div>'
    if selected in ('listed_waiting', 'outside_ready'):
        tip = ('현재 등록한 명단에서 수령 준비를 마치지 못한 학생입니다. 이용 상태와 다음 조치를 확인하세요.'
               if selected == 'listed_waiting' else
               '현재 명단에 없는 학생도 기존 수강 권한이 유지됩니다. 수강 중지가 필요하면 학생 관리에서 확인하세요.')
        body += f'<p class="notice">{tip}</p>'
    body += '<dl class="ui-metrics roster-metrics" aria-label="수강생 현황">'
    body += (f'<div><dt>전체 학생</dt><dd>{len(rows)}<span>명</span><small>명단·신청·수강 기록 기준</small></dd></div>'
             f'<div><dt>수령 준비 완료</dt><dd>{ready}<span>명</span><small>본인 확인과 수강 연결 완료</small></dd></div>'
             f'<div data-tone="warning"><dt>확인 필요</dt><dd>{needs_action}<span>명</span><small>가입·본인 확인·수강 상태 점검</small></dd></div></dl>')
    steps = [_verification_step(row, status) for row, status in statuses]
    queue = selected in ('issue_needed', 'awaiting_entry')
    if editable and (any(steps) or queue):
        body += ('<section class="ui-panel" data-verification-queue>'
                 f'<div class="verification-head"><h3>학생 본인 확인</h3><a href="{base}">수업 개요</a></div>'
                 '<p>학생 본인을 확인하고 코드를 개별로 전달하세요. 학생이 입력하면 수강이 연결됩니다.</p>'
                 '<div class="verification-actions">')
        for value, label in (('issue_needed', '발급 대기'), ('awaiting_entry', '입력 대기')):
            current = ' aria-current="page"' if selected == value and not query else ''
            style = 'primary' if current else 'secondary'
            body += (f'<a class="ui-action {style}" href="{base}/students?status={value}"{current}>'
                     f'{label} {steps.count(value)}명</a>')
        body += '</div><p class="ui-muted">분반 전체 기준 · 버튼을 다시 누르면 인원이 갱신됩니다.</p></section>'
    body += '<div class="ui-panel roster-list-panel"><div class="roster-list-heading"><h3>수강생 목록</h3>'
    body += f'<p role="status">검색 결과 {len(filtered)}명 · {page}페이지</p></div>'
    body += f'<form method="get" action="{base}/students" class="ui-toolbar portal-tools roster-search" role="search" aria-label="수강생 검색">'
    body += f'<div><label>학번 또는 이름<input name="q" value="{escape(query, quote=True)}" maxlength="200" type="search" placeholder="학번 또는 이름 검색"></label></div>'
    body += '<div><label>이용 상태<select name="status">' + ''.join(
        f'<option value="{value}"' + (' selected' if value == selected else '') + f'>{label}</option>' for value, label in FILTERS) + '</select></label></div>'
    body += f'<button type="submit" class="secondary">검색</button><a class="ui-action quiet" href="{base}/students">초기화</a></form>'
    display = []
    visible = filtered[(page - 1) * 50:page * 50]
    targets = student_result_targets(web, course, (row for row, _ in visible), query=query)
    for row, status in visible:
        identity = '<strong>' + escape(row['student_key']) + '</strong>'
        if row['name']:
            identity += '<span class="roster-student-name">' + escape(row['name']) + '</span>'
        if row['student_id'] in targets:
            target = targets[row['student_id']]
            identity += (f'<a href="{escape(target, quote=True)}" '
                         f'aria-label="{escape(row["student_key"], quote=True)} 전체 과제 보기">전체 과제 보기</a>')
        member = ('연결 보류' if status['action'] == 'account_method' else
                  '외부 명단' if status['action'] in ('external', 'google') else
                  '미가입' if row['account_active'] is None else '계정 중지' if not row['account_active']
                  else '본인 확인 완료' if row['verified'] else '본인 확인 대기')
        enrollment = ('미수강' if row['enrollment_id'] is None else '수강 중지' if not row['enrollment_active']
                      else '학생 이용 중지' if row['student_active'] == 0 else '수강 중')
        application = {'pending': '신청 대기', 'matched': '연결 처리됨', None: '신청 없음'}[row['request_status']]
        membership = '<span class="roster-enrollment">' + enrollment + '</span><span class="ui-muted roster-member">' + member + '</span>'
        tone = ('success' if status['member_ready'] else
                'error' if status['locked'] or row['student_active'] == 0 or row['enrollment_active'] == 0 or row['account_active'] == 0 else 'warning')
        info = '<span class="ui-badge" data-tone="' + tone + '">' + status['label'] + '</span>'
        info += '<details class="roster-state-details"><summary>상태 상세</summary><p>' + status['reason'] + '</p><dl>'
        roster_state = ('연결 중지' if row['roster_paused'] else '별도 관리' if google_managed and read_only else
                        '포함' if row['roster_listed'] else '없음')
        info += '<div><dt>현재 명단</dt><dd>' + roster_state + '</dd></div>'
        info += '<div><dt>수강 신청</dt><dd>' + application + '</dd></div></dl>'
        if row['account_active'] == 1 and row['student_id'] is not None and row['account_student_id'] != row['student_id']:
            info += '<p>학생 기록 연결 필요</p>'
        if row['enrollment_active'] == 1 and not row['eligible']:
            info += '<p class="ui-muted">허용 명단 제외 · 기존 수강 유지</p>'
        if status['locked']:
            info += '<p>잠금 해제: ' + escape(time_label(row['locked_until'])) + '</p>'
        info += '</details>'
        display.append([identity, membership, info, _action(base, row, status, read_only=read_only)])
    if display:
        body += '<div class="student-roster-product">' + result_table(
            ['학생', '회원·수강', '이용 상태', '다음 조치'],
            display, '수강생 통합 상태') + '</div>'
    elif queue and not query:
        label = '발급' if selected == 'issue_needed' else '입력'
        body += (f'<div class="ui-empty"><h4>코드 {label}을 기다리는 학생이 없습니다</h4>'
                 f'<a class="ui-action secondary" href="{base}/students">전체 수강생 확인</a></div>')
    else:
        body += '<div class="ui-empty"><h4>조건에 맞는 학생이 없습니다</h4><p>검색 조건을 초기화하거나 수강 명단을 등록하세요.</p></div>'
    return body + _page_links(base, page, len(filtered), query, selected) + '</div><p class="ui-muted roster-policy">허용 명단 제외는 수강 중지가 아닙니다. 과제 수령에는 과제 공개·마감 조건도 적용됩니다.</p>'
