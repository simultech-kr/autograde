"""Authenticated, read-only Classroom import and course-scoped Google enrollment."""
from datetime import datetime
from urllib.parse import urlencode

from .course_labels import course_location_label
from .google_membership import GoogleMembership
from .institution_plugins import enabled_plugins
from .instructor_navigation import can_manage_courses
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .instructor_web import _button, _checkbox, _e, _value
from .platform_service import PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from .student_portal_view import KST, deadline
from .student_registration import RegistrationError


_HUB = '/instructor/google'
_ROSTER = 'registrations/google'
_CSV = 'registrations/google-roster'
_PAGE_SIZE = 50
_STATUS = {
    'matched': '수강 연결 완료',
    'awaiting_login': '학생의 Google 로그인 대기',
    'awaiting_account': '포털 회원 가입 대기',
    'awaiting_request': '포털 수강 신청 대기',
    'awaiting_activation': '교수자 본인 확인 코드 필요',
    'ready': '수업 시작 후 Google 로그인 대기',
    'missing_classroom': 'Classroom 수강 명단과 불일치',
    'blocked': '계정·수강 상태 확인 필요',
    'conflict': '기존 계정과 연결 정보 불일치',
}


def _available(web, *, classroom=True):
    if web.principal and web.principal.read_only:
        raise PlatformAccessDenied()
    flags = enabled_plugins(web)
    if not flags.classroom and (classroom or not flags.google_login) and getattr(web, 'plugins', None) is not None:
        message = ('기관에서 Classroom 연동을 사용하지 않습니다.' if classroom
                   else '기관에서 Google 수강 명단 기능을 사용하지 않습니다.')
        return InstructorPageFragment('기관 설정 확인', f'<p role="alert">{message}</p>', status=403)
    if web.google is None:
        return InstructorPageFragment('Google 연결 준비 필요',
            '<p class="notice" role="alert">Google 로그인이 설정되지 않았습니다. '
            '서버 관리자에게 Google 로그인과 Classroom API 설정을 요청하세요.</p>', status=503)


def _connect(web, session):
    return web._form(_HUB + '/connect', session, _button('교수자 Google 계정 연결'))


def _connection(web, session):
    access = web.google.classroom_connection(session)
    if access is None:
        return ''
    until = datetime.fromtimestamp(access['expires'], KST)
    day = '내일 ' if until.date() > datetime.now(KST).date() else ''
    return ('<section class="ui-panel" id="classroom-access" data-classroom-connection '
            'style="word-break:keep-all;overflow-wrap:anywhere"><h3>Classroom 조회 중</h3>'
            f'<p>조회 만료 예정 <strong><time datetime="{until.isoformat(timespec="seconds")}">'
            f'{day}{until:%H:%M:%S}</time></strong> · 한국 시간</p>'
            '<p>현재 로그인에서 모든 분반의 조회를 종료합니다. '
            '분반 연결과 명단은 유지되며 포털은 계속 사용할 수 있습니다.</p>'
            + web._form(_HUB + '/disconnect', session,
                f'<input type="hidden" name="connection" value="{_e(access["reference"])}">'
                '<button type="submit" class="secondary">Classroom 조회 종료</button>')
            + '</section>')


def _class_label(item):
    return ' · '.join(filter(None, (item['name'], item.get('section'))))


def _select_class(courses, classroom_id):
    # Never use a browser-supplied ID to fetch a roster without checking
    # membership in the current Google account's active teacher courses.
    if courses is None:
        raise ValueError('Google 연결이 만료되었습니다. 교수자 계정을 다시 연결하세요.')
    selected = next((item for item in courses if item['id'] == classroom_id), None)
    if not selected:
        raise ValueError('담당하는 운영 중인 Classroom 수업을 다시 선택하세요.')
    return selected


def _chooser(web, session, courses, path, selected=''):
    if courses is None:
        return ('<p>수업을 담당하는 Google 계정으로 연결하세요. 운영 중인 수업과 학생 명단을 읽을 권한이 필요합니다.</p>'
                + _connect(web, session))
    if not courses:
        return ('<p role="status">이 계정에서 담당하는 운영 중인 Classroom 수업이 없습니다. '
                '수업 상태를 확인하거나 다른 계정을 연결하세요.</p>' + _connect(web, session))
    options = ''.join(f'<option value="{_e(item["id"])}"{" selected" if selected == item["id"] else ""}>'
                      f'{_e(_class_label(item))}</option>' for item in courses)
    return (f'<form method="get" action="{path}" class="portal-tools"><div>'
            '<label for="classroom_id">담당 Classroom 수업</label>'
            '<select name="classroom_id" id="classroom_id" required><option value="">수업 선택</option>'
            f'{options}</select></div><button>선택한 수업 확인</button></form>')


def _import_panel(web, session, selected, local, values=None):
    identifier = selected['id']
    body = f'<section class="ui-panel"><h3>선택한 수업 · {_e(_class_label(selected))}</h3>'
    if local:
        suffix = '?' + urlencode({'classroom_id': identifier})
        body += '<h4>기존 분반에 연결</h4><div class="ui-actions">'
        for course in local:
            url = web._base(course) + '/' + _ROSTER + suffix
            body += f'<a class="ui-action secondary" href="{_e(url)}">{_e(course_location_label(course))}</a>'
        body += '</div>'
    if can_manage_courses(web):
        defaults = {'name': selected['name'][:100], 'section': (selected.get('section') or '01')[:16]}
        fields = web._course_fields({**defaults, **(values or {}), 'status': 'preparation'})
        body += ('<h4>새 분반으로 가져오기</h4><p>먼저 Autograde에 준비 상태의 분반을 만듭니다. '
                 '다음 화면에서 수업과 분반을 확인한 뒤 학생 명단을 불러오세요.</p>')
        body += web._form(_HUB + '/import', session,
            f'<input type="hidden" name="classroom_id" value="{_e(identifier)}">' + fields
            + _button('분반 만들고 연결 확인하기'))
    else:
        body += '<p>새 분반이 필요하면 관리자에게 분반 등록과 담당 권한을 요청하세요.</p>'
    return body + '</section>'


def instructor_request(web, method, path, form, session, *, reauthorize):
    unavailable = _available(web)
    if unavailable:
        return unavailable
    if method == 'POST' and path == _HUB + '/connect' and set(form) == {'csrf'}:
        return web.google.connect(session)
    if method == 'POST' and path == _HUB + '/disconnect':
        if set(form) != {'csrf', 'connection'} or not _value(form, 'connection'):
            raise ValueError('현재 연결을 다시 확인하세요.')
        web = reauthorize()
        link = f'<a class="ui-action secondary" href="{_HUB}">Classroom 수업 연결로 돌아가기</a>'
        if not web.google.disconnect(session['sid'], reference=_value(form, 'connection')):
            return InstructorPageFragment('현재 연결 확인',
                '<p class="notice warning" role="alert">연결이 바뀌었거나 만료되어 종료하지 않았습니다. '
                '현재 연결을 다시 확인하세요.</p>' + link, status=409)
        return InstructorPageFragment('Classroom 조회를 종료했습니다',
            '<p role="status">분반 연결과 가져온 명단은 유지됩니다. '
            'Classroom을 다시 조회하려면 Google 계정을 연결하세요.</p>' + link)
    creating = method == 'POST' and path == _HUB + '/import'
    if creating:
        if not can_manage_courses(web):
            raise PlatformAccessDenied()
        if set(form) != {'csrf', 'classroom_id', 'code', 'name', 'year', 'semester', 'section', 'description'}:
            raise ValueError('교과목과 분반 정보를 확인하세요.')
    elif method != 'GET' or path != _HUB:
        raise PlatformNotFound()
    identifier = _value(form, 'classroom_id')
    try:
        courses = web.google.courses(session)
        selected = _select_class(courses, identifier) if identifier or creating else None
    except ValueError as exc:
        return InstructorPageFragment('Classroom 연결 확인',
            f'<p class="notice error" role="alert">{_e(exc)}</p>' + _connect(web, session)
            + _connection(reauthorize(), session), status=400)
    web = reauthorize()
    unavailable = _available(web)
    if unavailable:
        return unavailable
    if selected:
        local = {c['course_key']: c for c in web.courses.list_courses() if c['status'] != 'archived'}
        linked = GoogleMembership(web.students.state).linked_courses(local)
        if identifier in linked:
            course = local[linked[identifier]]
            path = web._base(course) + '/' + _ROSTER
            return InstructorPageFragment('이미 연결한 수업',
                f'<p>{_e(_class_label(selected))} · {_e(course_location_label(course))}에 연결되어 있습니다.</p>'
                f'<a class="ui-action primary" href="{path}">연결된 분반 명단 관리</a>'
                + _connection(web, session), status=409 if creating else 200)
        assigned = set(linked.values())
        available = [course for key, course in local.items() if key not in assigned]
    if creating:
        fields = {name: _value(form, name) for name in ('code', 'name', 'year', 'semester', 'section', 'description')}
        try:
            course = web.courses.create_course(**fields)
        except (ValueError, PlatformConflict) as exc:
            message = ('같은 교과목·학기·분반이 이미 있습니다. 기존 분반을 선택하거나 분반 정보를 변경하세요.'
                       if isinstance(exc, PlatformConflict) else '교과목 코드, 수업명, 학년도, 학기와 분반을 확인하세요.')
            return InstructorPageFragment('분반 등록 정보 확인',
                f'<p class="notice error" role="alert">{message}</p>' + _import_panel(web, session, selected, available, fields),
                status=409 if isinstance(exc, PlatformConflict) else 400)
        return web._redirect(web._base(course) + '/' + _ROSTER + '?' + urlencode({'classroom_id': identifier}))
    body = ('<section class="ui-panel"><h3>Google Classroom에서 수업 가져오기</h3>'
            '<p>Classroom의 수업과 학생 명단만 읽습니다. 과제·제출물·성적은 전송하지 않습니다.</p>')
    body += _chooser(web, session, courses, _HUB, identifier) + '</section>'
    if selected:
        body += _import_panel(web, session, selected, available)
    if courses:
        body += '<details><summary>다른 Google 계정 사용</summary>' + _connect(web, session) + '</details>'
    return 'Google Classroom 수업 연결', body + _connection(web, session)


def _classroom_panel(web, course, session, path, summary, selected):
    body = '<section class="ui-panel"><h3>Classroom 수업 연결</h3>'
    if web.google.classroom_connection(session):
        body += f'<a class="ui-action secondary" href="{_HUB}#classroom-access">조회 시간 확인·종료</a>'
    if summary['classroom_id']:
        if selected and selected != summary['classroom_id']:
            body += '<p class="notice warning" role="alert">이미 다른 Classroom 수업이 연결된 분반입니다. 새 분반을 선택하세요.</p>'
        body += (f'<p><strong>{_e(summary["classroom_name"])}</strong> · 수강생 {summary["classroom_count"]}명 · '
                 f'CSV에 없는 학생 {summary["classroom_only"]}명</p>'
                 f'<p>마지막 동기화 · {_e(deadline(summary["synced_at"]))}</p>'
                 '<p>학생이 새로 참여하거나 수업에서 나가면 명단을 다시 불러오세요. '
                 '기존 수강 권한을 중지하려면 수강생 관리에서 처리하세요.</p>')
        body += web._form(path + '/sync', session,
            f'<input type="hidden" name="synced_at" value="{_e(summary["synced_at"])}">'
            + _button('Classroom 명단 동기화'))
        return body + '</section>'
    if enabled_plugins(web).google_login:
        body += ('<p>Classroom을 쓰는 수업은 먼저 분반을 연결하세요. 연결 후에는 CSV와 Classroom에서 '
                 '모두 확인한 학생만 새로 연결합니다. Classroom을 쓰지 않는 수업은 아래 CSV만 등록해도 됩니다.</p>'
                 '<p>수업 연결 또는 CSV 반영 후 새 학생은 Google 계정으로 참여합니다. 기존 수강 권한은 유지됩니다.</p>')
    else:
        body += ('<p>먼저 분반을 연결한 뒤 학번과 이메일 CSV를 등록하세요. '
                 '두 명단에서 확인한 학생은 포털에서 가입하고 수강 신청과 본인 확인을 마쳐야 합니다.</p>')
    try:
        courses = web.google.courses(session)
        body += _chooser(web, session, courses, path, selected)
        if selected and courses:
            item = _select_class(courses, selected)
            body += (f'<p>Classroom <strong>{_e(_class_label(item))}</strong> → '
                     f'Autograde <strong>{_e(course_location_label(course))}</strong></p>')
            body += web._form(path + '/link', session,
                f'<input type="hidden" name="classroom_id" value="{_e(item["id"])}">'
                + _checkbox('confirm', '두 수업이 같은 분반임을 확인했습니다. 연결한 수업은 다른 수업으로 변경할 수 없습니다.')
                + _button('분반 연결하고 명단 가져오기'))
    except ValueError as exc:
        body += f'<p class="notice error" role="alert">{_e(exc)}</p>' + _connect(web, session)
    return body + '</section>'


def _roster_panel(path, summary, page):
    total = summary['total']
    body = '<section class="ui-panel"><h3>Google 수강 연결 현황</h3><dl class="portal-metrics">'
    for label, key in [('CSV 학생', 'total'), ('수강 연결', 'matched'), ('연결 대기', 'pending'), ('확인 필요', 'blocked')]:
        body += f'<div><dt>{label}</dt><dd>{summary[key]}명</dd></div>'
    body += '</dl>'
    if total:
        pages = (total + _PAGE_SIZE - 1) // _PAGE_SIZE
        page = min(page, pages)
        rows = [(_e(row['student_key']), _e(row['email']), _STATUS[row['status']]
                 + (' · 기존 수강 유지' if row['enrolled'] and row['status'] != 'matched' else ''))
                for row in summary['rows'][(page - 1) * _PAGE_SIZE:page * _PAGE_SIZE]]
        body += result_table(['학번', 'Google 이메일', '연결 상태'], rows, '학번과 이메일 대조 결과')
        if pages > 1:
            body += f'<div class="ui-actions"><span>{page} / {pages}페이지</span>'
            for target, label in [(page - 1, '이전'), (page + 1, '다음')]:
                if 1 <= target <= pages:
                    body += f'<a class="ui-action secondary" href="{path}?page={target}">{label}</a>'
            body += '</div>'
    return body + '</section>'


def roster_notice(web, course, flags, *, reviewing=False):
    """Explain the current section's admission rule without fetching a Google roster."""
    with web.students.state._connection() as db:
        link = db.execute('SELECT classroom_name FROM google_classrooms WHERE course_key=?',
                          (course['course_key'],)).fetchone()
    if link and not flags.classroom:
        return ('<p class="notice warning">이 분반의 Classroom 연동이 꺼져 있습니다. 기존 수강 권한은 유지됩니다. '
                '신규 연결과 CSV 변경은 기관 관리자가 연동을 다시 켠 뒤 진행하세요.</p>')
    if not link and not flags.google_login:
        return ('<p class="notice warning">이 분반의 Google 로그인이 중지되었습니다. '
                'Classroom 명단을 사용하려면 먼저 분반을 연결하고 학번·이메일 CSV를 확인하세요.</p>')
    body = ''
    if link:
        body = (f'<p><strong>Classroom · {_e(link["classroom_name"])}</strong><br>'
                'CSV와 마지막으로 동기화한 Classroom 명단에 이메일이 모두 있는 학생만 새로 연결합니다.</p>')
    elif flags.classroom:
        effect = '이 분반에서는'
        if course['status'] == 'preparation':
            effect = '이대로 수업 운영을 시작하면'
        elif reviewing:
            effect = '지금 반영하면'
        body = ('<p class="notice warning"><strong>Classroom 미연결</strong><br>'
                f'{effect} Classroom에 참여하지 않은 학생도 CSV만으로 수강이 승인될 수 있습니다. '
                '나중에 Classroom을 연결해도 이미 승인된 권한은 유지됩니다. '
                '두 명단을 대조하려면 먼저 Classroom 수업을 연결하세요.</p>')
    if flags.google_login:
        return body + ('<p>학생은 CSV에 등록한 Google 계정으로 로그인합니다. 명단과 계정이 일치하면 '
                       '별도 회원가입, 수강 신청, 활성화 코드 없이 자동으로 연결됩니다.</p>')
    return body + ('<p>학생은 학번과 비밀번호로 포털에 가입하고 수강 신청합니다. '
                   '처음 본인 확인을 하는 학생에게만 활성화 코드를 개별 전달하세요.</p>')


def _preview(web, course, path, session, preview):
    rows = [(_e(row['student_key']), _e(row['email'])) for row in preview['sample']]
    body = ('<section class="ui-panel"><h3>Google 수강 명단 교체</h3>'
            f'<p><strong>대상 분반 · {_e(course_location_label(course))}</strong></p>'
            + roster_notice(web, course, enabled_plugins(web), reviewing=True)
            + '<p>아직 반영하지 않았습니다. 학번과 이메일이 올바르게 짝지어졌는지 확인하세요.</p>'
            f'<p>총 {preview["total"]}명 · 추가 {preview["added"]}명 · 기존 {preview["existing"]}명 · 제외 {preview["removed"]}명</p>'
            + result_table(['학번', 'Google 이메일'], rows, f'CSV 첫 {len(rows)}명')
            + '<p>이번 CSV는 이 분반의 Google 명단 전체를 교체합니다. 기존 수강 권한은 유지됩니다.</p>')
    body += web._form(path + '-roster/confirm', session,
        f'<input type="hidden" name="change_id" value="{_e(preview["change_id"])}">'
        + _checkbox('confirm', '대상 분반과 학번·이메일, 제외 인원을 확인했습니다.') + _button('Google 명단 반영'))
    return 'Google 수강 명단 검토', body + f'<a class="ui-action quiet" href="{path}">취소 · 명단으로 돌아가기</a></section>'


def _sync(web, session, route, form, store, key, *, actor, reauthorize):
    if route == _ROSTER + '/link':
        if set(form) != {'csrf', 'classroom_id', 'confirm'} or form['confirm'] != 'yes':
            raise ValueError('연결할 Classroom 수업과 분반을 확인하세요.')
        identifier, previous = _value(form, 'classroom_id'), ''
    else:
        if set(form) != {'csrf', 'synced_at'} or not _value(form, 'synced_at'):
            raise ValueError('현재 연결된 수업의 동기화 시점을 확인하세요.')
        previous = _value(form, 'synced_at')
        identifier = store.overview(key)['classroom_id']
        if not identifier:
            raise ValueError('먼저 Classroom 수업을 연결하세요.')
    revision = enabled_plugins(web).revision
    selected, students = web.google.classroom(session, identifier)
    return store.sync_classroom(key, identifier, _class_label(selected)[:750], students, actor=actor,
                                reauthorize=reauthorize, expected_synced_at=previous, expected_revision=revision)


def course_request(web, method, course, route, form, session, *, reauthorize):
    classroom_request = route in {_ROSTER + '/link', _ROSTER + '/sync'} or 'classroom_id' in form
    unavailable = _available(web, classroom=classroom_request)
    if unavailable:
        return unavailable
    flags = enabled_plugins(web)
    if course['status'] == 'archived':
        raise PlatformAccessDenied()
    base = web._base(course)
    path = base + '/' + _ROSTER
    key = course['course_key']
    actor = web.principal.username if web.principal else 'legacy-instructor'
    store = GoogleMembership(web.students.state)
    if method == 'GET' and route == _ROSTER + '/template.csv':
        return PlatformResponse(200, 'student_key,email\n20260001,student.example.20260001@gmail.com\n',
            {'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="google-roster.csv"'})
    if method == 'GET' and route == _ROSTER:
        page = _value(form, 'page', '1')
        if not page.isascii() or not page.isdigit() or len(page) > 6 or int(page) < 1:
            raise ValueError('페이지 번호를 확인하세요.')
        summary = store.overview(key)
        body = _preparation_notice(course, base)
        if flags.classroom:
            body += _classroom_panel(web, course, session, path, summary, _value(form, 'classroom_id'))
        reauthorize()
        if not flags.classroom and summary['classroom_id']:
            body += ('<p class="notice warning" role="status">이 분반의 Classroom 연동이 꺼져 있습니다. '
                     '기존 수강은 유지됩니다. 새 학생을 연결하거나 CSV를 변경하려면 기관 관리자가 연동을 다시 켜야 합니다.</p>')
            return 'Google 수강 명단 관리', body + _roster_panel(path, summary, int(page))
        if not flags.google_login and not summary['classroom_id']:
            return 'Classroom 수업 연결', body
        if flags.google_login:
            body += '<p>학생이 실제로 로그인할 Google 계정의 이메일을 적어 주세요.</p>'
        elif course['status'] == 'active':
            body += ('<p>Classroom 수강 명단의 이메일을 적어 주세요. 학생은 학번과 비밀번호로 포털에 가입하고 수강 신청합니다. '
                     '본인 확인을 마치려면 교수자가 신규 학생에게 코드를 발급하세요.</p>'
                     f'<a class="ui-action secondary" href="{base}/registrations#identity-code">본인 확인 코드 발급</a>')
        else:
            body += '<p>Classroom 수강 명단에서 사용하는 이메일과 학번을 등록하세요. 수업을 시작한 뒤 학생이 수강 신청과 본인 확인을 진행합니다.</p>'
        body += ('<section class="ui-panel"><h3>학번·Google 이메일 CSV 등록</h3>'
                 '<p>UTF-8 CSV의 열 이름은 <code>student_key,email</code> 또는 <code>학번,이메일</code>입니다. '
                 '최대 1 MiB, 10,000명까지 등록할 수 있습니다.</p>'
                 f'<a class="ui-action secondary" href="{path}/template.csv">Google 명단 양식 다운로드</a>')
        body += web._form(base + '/' + _CSV, session,
            '<label>분반 전체 CSV<input type="file" name="file" accept=".csv,text/csv" required></label>'
            + _button('명단 변경 미리보기'), multipart=True) + '</section>'
        body += _roster_panel(path, summary, int(page))
        body += f'<a class="ui-action secondary" href="{base}/students">수강생 관리로 돌아가기</a>'
        return 'Google 수강 명단 관리', body
    if method != 'POST':
        raise PlatformNotFound()
    try:
        if route == _CSV:
            if set(form) != {'csrf', 'file'}:
                raise ValueError('학번과 이메일이 있는 CSV 파일을 선택하세요.')
            preview = store.preview_csv(key, form['file'], actor=actor, reauthorize=reauthorize)
            return _preview(web, course, path, session, preview)
        if route == _CSV + '/confirm':
            if set(form) != {'csrf', 'change_id', 'confirm'} or form['confirm'] != 'yes':
                raise ValueError('Google 명단 교체 내용을 확인하세요.')
            summary = store.apply_csv(key, _value(form, 'change_id'), actor=actor, reauthorize=reauthorize)
            title = 'Google 수강 명단 반영 완료'
        elif route in {_ROSTER + '/link', _ROSTER + '/sync'}:
            summary = _sync(web, session, route, form, store, key, actor=actor, reauthorize=reauthorize)
            title = 'Classroom 명단 동기화 완료'
        else:
            raise PlatformNotFound()
    except (ValueError, PlatformConflict) as exc:
        body = (f'<p class="notice error" role="alert">{_e(exc)}</p>'
                f'<a class="ui-action secondary" href="{path}">Google 명단 관리로 돌아가기</a>')
        if route in {_ROSTER + '/link', _ROSTER + '/sync'} and enabled_plugins(web).classroom:
            body += _connect(web, session)
        status = exc.status if isinstance(exc, RegistrationError) else 409 if isinstance(exc, PlatformConflict) else 400
        return InstructorPageFragment('Google 명단 확인 필요', body, status=status)
    body = f'<p role="status">{_e(course_location_label(course))} · {_e(title)}</p>'
    if summary['classroom_id']:
        body += (f'<p>{_e(summary["classroom_name"])} · Classroom 학생 {summary["classroom_count"]}명 · '
                 f'CSV에 없는 학생 {summary["classroom_only"]}명</p>')
    if not summary['total']:
        body += '<p class="notice">학생의 학번을 연결하려면 학번과 Google 이메일이 있는 CSV를 등록하세요.</p>'
    body += (f'<div class="ui-actions"><a class="ui-action primary" href="{path}">Google 명단 관리 · CSV 등록</a>'
             f'<a class="ui-action secondary" href="{base}/students">수강생 관리</a></div>')
    return title, body + _preparation_notice(course, base) + _roster_panel(path, summary, 1)


def _preparation_notice(course, base):
    if course['status'] != 'preparation':
        return ''
    return ('<p class="notice">현재 준비 중인 분반입니다. 명단을 등록한 뒤 '
            f'<a href="{base}/settings#course-status">수업 설정</a>에서 운영을 시작하면 학생이 참여할 수 있습니다.</p>')
