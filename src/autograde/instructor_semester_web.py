"""Teacher review and download of one course's semester assignment results."""
import hashlib
import json
import re
from urllib.parse import quote, urlencode

from .instructor_download_web import _services, file_response
from .instructor_navigation import can_review_semester, student_results_url
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .instructor_submission_downloads import InstructorDownloadLimitError, InstructorDownloadUnavailable
from .instructor_web import _e, _select, _timestamp
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_bundle import BundleStorageError
from .platform_service import PlatformAPIError, PlatformBinaryResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from .privacy_file_guard import privacy_file_guard
from .semester_results import (SEMESTER_POLICIES, select_assignments, select_students, semester_csv,
                               semester_report, student_results_csv, student_snapshot)


PAGE_SIZE = 20
_TITLE = '학기 과제 정산'
_PURPOSE = 'semester-assignment-report'
_STUDENT_PURPOSE = 'student-assignment-results'
_SELECTION_PURPOSE = 'semester-assignment-selection'
_CSV_LIMIT = 25 * 1024 * 1024


def _url(base, **params):
    return base + '?' + urlencode(params)


def _link(url, label, *, download=False):
    # Success responses already set Content-Disposition: attachment. An HTML
    # download attribute also consumes the recovery page on 409/413/503.
    attributes = ' class="button secondary"' if download else ''
    return f'<a{attributes} href="{_e(url)}">{_e(label)}</a>'


def _number(value, label):
    if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 18 or int(value) < 1:
        raise ValueError(label + '을 다시 선택하세요.')
    return int(value)


def _page_of(items, query):
    page = _number(query.get('page', '1'), '페이지')
    last = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    if page > last:
        raise PlatformNotFound()
    return items[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], page, last


def _roster(report, query):
    search = query.get('q', '').strip().casefold()
    if len(search) > 100:
        raise ValueError('검색어는 100자 이내로 입력하세요.')
    return [student for student in report['students'] if search in student['student_key'].casefold()
            or search in (student['name'] or '').casefold()]


def _student(report, query):
    identifier = _number(query.get('student'), '학생')
    for student in report['students']:
        if student['student_id'] == identifier:
            return student
    raise PlatformNotFound()


def _pagination(base, page, last, params):
    if last == 1:
        return ''
    links = []
    if page > 1:
        links.append(_link(_url(base, **params, page=page - 1), '이전 페이지'))
    links.append(f'{page} / {last} 페이지')
    if page < last:
        links.append(_link(_url(base, **params, page=page + 1), '다음 페이지'))
    return '<nav class="material-pagination" aria-label="페이지 이동">' + ' '.join(links) + '</nav>'


def _actions(base, common, scope, label, **selector):
    query = {**common, 'scope': scope, **selector}
    return ('<div class="actions">' +
            _link(_url(base + '/grades.csv', **query), label + ' 점수 CSV', download=True) +
            _link(_url(base + '/submissions.zip', **query), label + ' 제출물 ZIP', download=True) +
            _link(_url(base + '/check.html', **query), label + ' 대조 도구', download=True) + '</div>' +
            '<p class="hint">같은 줄에서 세 파일을 받으세요. 개인 PC에서 대조 도구를 Chrome으로 열고 CSV와 ZIP을 선택하면 '
            '이 화면에서 선택한 정산 자료와 일치하는지 확인할 수 있습니다. 파일은 전송되지 않습니다.</p>')


def _score(value, maximum, *, missing='미확정'):
    def display(number):
        return _e(int(number) if isinstance(number, float) and number.is_integer() else number)
    score = missing if value is None else display(value)
    return score + (' / ' + display(maximum) if maximum is not None else '')


class _Selection:
    """A compact signed bit set bound to this course and ordered catalogue.

    A new release must never move an earlier check mark to another column.
    Grades may change independently: a separate snapshot binds each download.
    """
    def __init__(self, ui, report, query):
        self.secret = ui.secret
        self.columns = report['assignments']
        self.catalog = hashlib.sha256(json.dumps([report['course_key'], self.columns],
            sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        self.full = self.mask = (1 << len(self.columns)) - 1
        self.page = 1
        self.report = report
        if 'selection' not in query:
            return
        try:
            ticket = verify_browser_value(ui.secret, _SELECTION_PURPOSE, query['selection'])
        except (InvalidSignedValue, TypeError, UnicodeError):
            ticket = {}
        if (ticket.get('catalog') != self.catalog or type(ticket.get('page')) is not int
                or not isinstance(ticket.get('mask'), str) or not re.fullmatch('[0-9a-f]{1,250}', ticket['mask'])):
            raise PlatformConflict('과제 목록이 변경되었거나 선택이 만료되었습니다. 정산 범위를 다시 선택하세요.')
        self.mask = int(ticket['mask'], 16)
        self.page = ticket['page']
        if not 0 < self.mask <= self.full or not 0 <= (self.page - 1) * PAGE_SIZE < len(self.columns):
            raise ValueError('정산할 과제를 다시 선택하세요.')
        self.report = select_assignments(report, [c['assignment_key'] for i, c in enumerate(self.columns)
                                                   if self.mask & (1 << i)])

    def controls(self, base, query):
        if len(self.columns) < 2:
            return ''
        params = {'policy': self.report['policy']}
        if query.get('q'):
            params['q'] = query['q']

        def action(label, mask, page):
            selection = sign_browser_value(self.secret, _SELECTION_PURPOSE, {
                'catalog': self.catalog, 'mask': format(mask, 'x'), 'page': page,
            }, lifetime_seconds=3600)
            return _link(_url(base, **params, selection=selection) + '#semester-selection', label)

        start = (self.page - 1) * PAGE_SIZE
        rows = []
        for i, column in enumerate(self.columns[start:start + PAGE_SIZE], start):
            bit = 1 << i
            selected = self.mask & bit
            actions = []
            if self.mask != bit:
                actions = [action('제외' if selected else '추가', self.mask ^ bit, self.page),
                           action('이 과제만', bit, self.page)]
            rows.append((f'{i + 1}. {_e(column["title"])}', _e(column['max_score']),
                         '반영' if selected else '제외됨', ' · '.join(actions) or '최소 1개 필요'))
        count = len(self.report['assignments'])
        expanded = ' open' if 'selection' in query else ''
        body = (f'<details id="semester-selection"{expanded}><summary>정산 범위 · 과제 {count} / {len(self.columns)}개</summary>'
                '<p>보충 실습이나 연습 문제를 제외할 수 있습니다. 선택한 과제만 합계와 CSV·ZIP에 반영됩니다. '
                '원본 과제와 성적은 그대로 유지됩니다.</p>')
        if self.mask != self.full:
            body += _link(_url(base, **params), '전체 과제 다시 반영')
        body += result_table(('과제', '배점', '반영 여부', '범위 변경'), rows, '정산 과제 선택')
        if self.page > 1:
            body += action('이전 과제 목록', self.mask, self.page - 1)
        if start + PAGE_SIZE < len(self.columns):
            body += ' ' + action('다음 과제 목록', self.mask, self.page + 1)
        return body + '</details>'


def _review_notice(count):
    return f'<strong> · 점검 {count}건</strong>' if count else ''


def _student_detail(base, report, student, common, query):
    cells, page, last = _page_of(student['cells'], query)
    params = {**common, 'student': student['student_id']}
    body = '<p>' + _link(_url(base, **common), '분반 학생 목록') + '</p>'
    body += '<section><h3>' + _e(student['student_key']) + ' ' + _e(student['name']) + '</h3>'
    body += '<p>과제 합계 ' + _score(student['total'], student['total_max']) + _review_notice(student['review_count']) + '</p>'
    body += _actions(base, common, 'student', '이 학생', student=student['student_id'])
    return body + _assignment_rows(base, cells, page, last, params) + '</section>'


def _assignment_rows(base, cells, page, last, params):
    body = ''
    rows = []
    course_base = base.rsplit('/', 1)[0]
    for cell in cells:
        source = '—'
        if cell['has_receipt'] and cell['submission_id']:
            receipt = course_base + '/submissions/' + quote(cell['submission_id'], safe='')
            source = _link(receipt, '접수 이력') + ' · ' + _link(receipt + '/download.zip', '이 제출 ZIP', download=True)
        status = _e(cell['status'])
        if cell['submission_count']:
            status += f'<div class="meta">총 {cell["submission_count"]}회 제출'
            if cell['selected_attempt']:
                status += f' · {cell["selected_attempt"]}차 반영'
            status += '</div>'
        latest = cell['latest']
        if latest and latest['submission_id'] != cell['submission_id']:
            status += '<div>최신 접수 · ' + _e(latest['status'])
            if cell['latest_score'] is not None:
                status += ' · ' + _score(cell['latest_score'], cell['latest_max_score'])
            status += '</div>'
            if latest['has_receipt']:
                url = course_base + '/submissions/' + quote(latest['submission_id'], safe='')
                status += _link(url, '최신 접수 확인')
        if cell['needs_review']:
            status += '<strong> · 점검 필요</strong>'
        rows.append((_e(cell['title']), status, _score(cell['score'], cell['max_score'], missing='—'),
                     _e(_timestamp(cell['received_at']).replace('T', ' ')) or '—', source))
    if rows:
        body += result_table(('과제', '상태', '점수 / 배점', '접수 시각 (KST)', '제출 원본'), rows, '선택한 산정 기준의 과제별 결과')
        body += _pagination(base, page, last, params)
    else:
        body += '<p>이 학생의 정산 대상 과제가 없습니다.</p>'
    return body


def _view_link(url, label, active):
    attrs = ' class="primary" aria-current="true"' if active else ''
    return f'<a href="{_e(url)}"{attrs}>{_e(label)}</a>'


def _switch_view(base, policy, *, students):
    return ('<div class="actions" role="group" aria-label="결과 조회 방식">' +
            _view_link(_url(base, view='students', policy=policy), '학생별 과제 결과', students) +
            _view_link(_url(base, policy=policy), '분반 전체 정산', not students) + '</div>')


def _student_files(ui, base, report, student):
    if not student['cells']:
        return ''
    # A classmate's new submission must not invalidate this student's links.
    scoped = report if len(report['students']) == 1 else student_snapshot(report, student)
    ticket = sign_browser_value(ui.secret, _STUDENT_PURPOSE,
        {key: scoped[key] for key in ('course_key', 'policy', 'snapshot_id', 'as_of')}, lifetime_seconds=3600)
    params = dict(view='students', scope='student', student=student['student_id'],
                  policy=report['policy'], snapshot=ticket)
    def file(route, label):
        url = _url(base + '/' + route, **params)
        return f'<a class="ui-action" href="{_e(url)}" aria-label="{_e(student["student_key"])} {label}">{label}</a>'
    links = file('grades.csv', '결과 CSV')
    if any(cell['has_receipt'] for cell in student['cells']):
        links += file('submissions.zip', '제출물 ZIP')
    return '<div class="student-result-files">' + links + '</div>'


def _student_summary(student):
    cells = student['cells']
    submitted = sum(bool(cell['submission_count']) for cell in cells)
    scored = sum(cell['score'] is not None for cell in cells)
    return submitted, len(cells) - submitted, scored


def _students_view(ui, base, report, query):
    policy = report['policy']
    q = query.get('q', '').strip()
    if len(q) > 100:
        raise ValueError('검색어는 100자 이내로 입력하세요.')
    params = dict(view='students', policy=policy)
    if q:
        params['q'] = q
    course_base = base.rsplit('/', 1)[0]
    count = len(report['assignments'])
    tip = ('마지막으로 접수한 제출본을 반영합니다. 채점 중이면 이전 점수로 대체하지 않습니다.' if policy == 'latest'
           else '같은 채점 기준으로 공개된 점수 중 가장 높은 점수와 해당 제출본을 선택합니다. 동점이면 최근 제출을 반영합니다.')
    hint = (f'<p class="hint">{tip} 미제출이나 미확정 점수가 있으면 합계는 미확정으로 표시합니다.</p>')
    if 'student' in query:
        student = report['students'][0]
        params['student'] = student['student_id']
        if 'list_page' in query:
            params['list_page'] = _number(query['list_page'], '학생 목록 페이지')
        cells, page, last = _page_of(student['cells'], query)
        submitted, missing, scored = _student_summary(student)
        name = _e(student['student_key']) + ' ' + _e(student['name'])
        body = (f'<section class="student-overview"><div class="portal-section-heading"><h3>{name}</h3>' +
                _student_files(ui, base, report, student) + '</div>')
        if not count:
            return '개인 과제 결과', body + '<p>수령이 시작된 과제가 없습니다.</p></section>'
        metrics = (('제출 과제', f'{submitted} / {count}'), ('미제출', f'{missing}개'),
                   ('점수 반영', f'{scored}개'), ('과제 합계', _score(student['total'], student['total_max'])))
        body += '<dl class="portal-metrics">' + ''.join(
            f'<div><dt>{label}</dt><dd>{value}</dd></div>' for label, value in metrics) + '</dl>'
        body += '<div class="actions" role="group" aria-label="점수 산정 기준">'
        for key, label in SEMESTER_POLICIES.items():
            url = _url(base, **{**params, 'policy': key})
            body += _view_link(url, label, key == policy)
        body += '</div>' + hint
        body += f'<p>전체 {count}개 과제를 CSV에 한 행씩 기록합니다. ZIP에는 반영한 제출 원본과 정산표가 들어갑니다.</p>'
        if not any(cell['has_receipt'] for cell in student['cells']):
            body += '<p class="hint">현재 기준으로 내려받을 제출 원본이 없습니다.</p>'
        return '개인 과제 결과', body + _assignment_rows(base, cells, page, last, params) + '</section>'

    title = '학생별 과제 결과'
    body = _switch_view(base, policy, students=True)
    if not count:
        return title, body + '<p class="portal-empty">수령이 시작된 과제가 없습니다. 과제의 공개 상태와 수령 시작일을 확인하세요.</p>'
    matches = _roster(report, query)
    visible, page, last = _page_of(matches, query)
    reset = _link(_url(base, view='students', policy=policy), '검색 초기화') if q else ''
    body += (f'<p>수령이 시작된 과제 {count}개를 학생별로 모았습니다. 결과 CSV에는 미제출 과제도 한 행씩 표시합니다.</p>'
             f'<form class="portal-tools" method="get" role="search" action="{_e(base)}">'
             '<input type="hidden" name="view" value="students">'
             '<div><label for="student-result-q">학생 검색</label><input type="search" name="q" id="student-result-q" '
             f'maxlength="100" placeholder="학번 또는 이름" value="{_e(q)}"></div><div>' +
             _select('policy', '점수 산정 기준', SEMESTER_POLICIES.items(), policy) +
             '</div><button type="submit">조회</button>' + reset + '</form>' + hint)
    if not visible:
        return title, body + '<p class="portal-empty">조건에 맞는 학생이 없습니다. 학번이나 이름을 확인하세요.</p>'
    rows = []
    for student in visible:
        detail = student_results_url(course_base, dict(params, list_page=page), student_id=student['student_id'])
        submitted, missing, scored = _student_summary(student)
        label = _e(student['student_key']) + ' ' + _e(student['name'])
        inactive = '' if student['active'] else '<div class="meta">수강 중지</div>'
        rows.append((f'<a href="{_e(detail)}">{label}</a>' + inactive,
                     f'{submitted} / {count}<div class="meta">미제출 {missing}개</div>',
                     _score(student['total'], student['total_max']) + f'<div class="meta">점수 반영 {scored}개</div>',
                     f'<a href="{_e(detail)}" aria-label="{label} 전체 과제 보기">전체 과제 보기</a>',
                     _student_files(ui, base, report, student)))
    stamp = _timestamp(report['as_of']).replace('T', ' ')
    body += result_table(('학번 · 이름', '제출 / 과제', '합계 / 배점', '상세 결과', '학생별 다운로드'),
                         rows, f'{len(matches)}명 · {SEMESTER_POLICIES[policy]} · {stamp} KST')
    return title, body + _pagination(base, page, last, params)


def _preview(ui, base, report, query, selection):
    policy = report['policy']
    ticket = query.get('snapshot') or sign_browser_value(ui.secret, _PURPOSE,
        {key: report[key] for key in ('course_key', 'policy', 'snapshot_id', 'as_of')}, lifetime_seconds=3600)
    common = {'policy': policy, 'snapshot': ticket}
    if 'selection' in query:
        common['selection'] = query['selection']
    body = _switch_view(base, policy, students=False)
    body += ('<p>기준 시각 ' + _e(_timestamp(report['as_of'])) + ' (KST) · 학생 ' + str(len(report['students'])) +
            '명 · 과제 ' + str(len(report['assignments'])) + '개 · ' + SEMESTER_POLICIES[policy] + '</p>')
    body += ('<p>IDE와 학생 포털에서 접수한 공식 제출을 집계합니다. 예제 실행, 직접 입력 연습과 자동 저장은 제외합니다. '
             '미제출·채점 대기 등 점수가 없는 항목이 있으면 과제 합계는 미확정입니다. '
             '개인별 면제와 시험·출석을 반영한 학기 최종 성적은 별도로 관리합니다. '
             'ZIP에는 학생별 제출 원본, 점수 CSV, 선택한 접수본을 기록한 manifest.json이 들어 있습니다.</p>')
    if 'student' in query:
        return _TITLE, body + _student_detail(base, report, _student(report, query), common, query)
    if report['review_count']:
        reminder = '기존 최고점이 표시돼도 새 결과에 따라 합계가 달라질 수 있습니다.' if policy == 'best' else ''
        body += (f'<p class="notice warning" role="status">점검 필요 · 학생 {report["review_students"]}명 · '
                 f'{report["review_count"]}건. 과제별 점수·제출본에서 최신 접수의 채점·공개 상태와 비교 기준을 확인하세요. '
                 f'{reminder}</p>')
    query_text = query.get('q', '').strip()
    matches = _roster(report, query)
    visible, page, last = _page_of(matches, query)
    body += selection.controls(base, query)
    hidden = f'<input type="hidden" name="selection" value="{_e(query["selection"])}">' if 'selection' in query else ''
    body += ('<form method="get" action="' + _e(base) + '">' + hidden + '<div class="grid"><div>' +
             _select('policy', '점수 산정 기준', SEMESTER_POLICIES.items(), policy) + '</div><div>'
             '<label for="semester-search">학생 검색</label><input type="search" id="semester-search" name="q" '
             f'maxlength="100" value="{_e(query_text)}" placeholder="학번 또는 이름"></div></div>'
             '<button type="submit">기준 적용 · 조회</button></form>'
             '<p class="hint">최신 제출은 마지막 접수본을 사용합니다. 공개 최고점은 비교 가능한 공개 점수 중 가장 높은 점수를 받은 제출본을 사용합니다.</p>')
    body += ('<section><h3>분반 전체 다운로드</h3>'
             f'<p>정산 범위에 포함한 {len(report["assignments"])}개 과제를 받습니다. '
             '검색어와 목록 페이지에 관계없이 전체 학생을 포함합니다.</p>')
    body += _actions(base, common, 'all', '전체 학생') + '</section>'
    body += f'<section><h3>학생별 과제 결과</h3><p>검색 결과 {len(matches)}명 · 이 페이지 {len(visible)}명</p>'
    if not visible:
        return _TITLE, body + '<p>표시할 학생이 없습니다.</p></section>'
    if len(visible) < len(report['students']):
        body += _actions(base, common, 'page', '이 페이지', q=query_text, page=page)
    rows = []
    for student in visible:
        sid = student['student_id']
        detail = _url(base, **common, student=sid)
        zip_url = _url(base + '/submissions.zip', **common, scope='student', student=sid)
        rows.append((_e(student['student_key']), _e(student['name']), '수강 중' if student['active'] else '수강 중지',
                     _score(student['total'], student['total_max']) + _review_notice(student['review_count']), _link(detail, '과제별 점수·제출본'),
                     _link(zip_url, '학생 ZIP', download=True)))
    body += result_table(('학번', '이름', '수강 상태', '과제 합계 / 배점', '과제별 결과', '제출물'), rows, '학생별 학기 과제 정산')
    return _TITLE, body + _pagination(base, page, last, {**common, 'q': query_text}) + '</section>'


def _download_scope(report, query):
    scope = query.get('scope')
    if query.get('view') == 'students':
        if scope != 'student' or len(report['students']) != 1:
            raise ValueError('학생 한 명을 선택하세요.')
        return report
    shared = {'policy', 'snapshot', 'scope', 'selection'}
    fields = {'all': set(), 'page': {'q', 'page'}, 'student': {'student'}}
    if scope not in fields or set(query) - shared - fields[scope]:
        raise ValueError('다운로드 범위를 다시 선택하세요.')
    if scope == 'all':
        return report
    if scope == 'student':
        students = [_student(report, query)]
    else:
        students, _, _ = _page_of(_roster(report, query), query)
        if not students:
            raise PlatformNotFound()
    return select_students(report, [student['student_key'] for student in students])


def _preview_snapshot(ui, report, query):
    try:
        purpose = _STUDENT_PURPOSE if query.get('view') == 'students' else _PURPOSE
        ticket = verify_browser_value(ui.secret, purpose, query.get('snapshot', ''))
    except (InvalidSignedValue, TypeError, UnicodeError):
        ticket = {}
    if not all(ticket.get(key) == report[key] for key in ('course_key', 'policy', 'snapshot_id')):
        return None
    return {**report, 'as_of': ticket['as_of']}


def _filename_stem(scoped, query):
    course_key = scoped['course_key']
    scope = query['scope']
    if scope == 'student':
        student = scoped['students'][0]
        key = student['student_key']
        label = key + '-' if re.fullmatch(r'[a-zA-Z0-9_-]{1,32}', key) else ''
        scope = 'student-' + label + str(student['student_id'])
    elif scope == 'page':
        ids = ','.join(str(student['student_id']) for student in scoped['students'])
        group = hashlib.sha256(ids.encode('ascii')).hexdigest()[:12]
        scope = f'page-{int(query.get("page", "1"))}-{group}'
    # The snapshot also identifies the full course key. Reserve room for the
    # selected student, policy, and extension in the 180-character file header.
    return f'{course_key[:76]}-semester-{scoped["policy"]}-{scope}-{scoped["snapshot_id"][:8]}'


def _download(ui, base, course, route, report, query):
    scoped = _download_scope(report, query)
    filename = _filename_stem(scoped, query)
    individual = query.get('view') == 'students'
    try:
        check = route.endswith('/check.html')
        if check or route.endswith('.csv'):
            data = student_results_csv(scoped) if individual else semester_csv(scoped)
            if individual:
                filename += '-detail'
            if len(data) > _CSV_LIMIT:
                raise InstructorDownloadLimitError('점수 CSV가 다운로드 한도를 초과했습니다.')
        if route.endswith('.csv'):
            return PlatformBinaryResponse(200, data, {'Content-Type': 'text/csv; charset=utf-8',
                'Content-Disposition': f'attachment; filename="{filename}.csv"'})
        try:
            _, submissions = _services(ui)
        except (OSError, BundleStorageError):
            raise InstructorDownloadUnavailable(
                '제출 원본 저장소를 열 수 없습니다. 운영자에게 저장소 권한과 상태 확인을 요청하세요.') from None
        artifact = submissions.semester(course['course_key'], scoped)
        if check:
            # Rebuild under the same authorized snapshot. The deterministic ZIP
            # digest also covers changes to the manifest, not just to the CSV.
            from . import semester_check
            try:
                page = semester_check.render(csv_digest='sha256:' + hashlib.sha256(data).hexdigest(),
                    archive_digest=artifact['sha256'], scope=query['scope'], policy=scoped['policy'])
            except (OSError, ValueError, KeyError):
                raise PlatformAPIError(503, 'checker_unavailable',
                                       '정산 대조 도구를 불러올 수 없습니다. 운영자에게 설치 확인을 요청하세요.') from None
            return PlatformBinaryResponse(200, page, {'Content-Type': 'application/octet-stream',
                'Content-Disposition': f'attachment; filename="Autograde-Check-{artifact["sha256"][7:19]}.html"'})
        return file_response({**artifact, 'filename': filename + '.zip'})
    except (InstructorDownloadLimitError, InstructorDownloadUnavailable) as exc:
        limit = isinstance(exc, InstructorDownloadLimitError)
        if individual:
            url = _url(base, view='students', student=query['student'], policy=report['policy'])
            return InstructorPageFragment('다운로드 범위 확인' if limit else '제출 원본 확인 필요',
                f'<p role="alert">{_e(exc)}</p><p>개인 과제 결과에서 과제별 제출 원본을 확인하세요.</p>' +
                _link(url, '개인 과제 결과로 돌아가기'), status=413 if limit else 503)
        target = {'policy': report['policy'], 'snapshot': query['snapshot']}
        if 'selection' in query:
            target['selection'] = query['selection']
        if query['scope'] == 'student':
            target['student'] = query['student']
        return InstructorPageFragment('다운로드 범위 확인' if limit else '제출 원본 확인 필요',
            f'<p role="alert">{_e(exc)}</p><p>목록에서 페이지나 학생 단위로 받거나, 학생의 과제별 결과에서 개별 제출 ZIP을 받을 수 있습니다.</p>' +
            _link(_url(base, **target), '정산 결과로 돌아가기'), status=413 if limit else 503)


def _student_request(ui, base, course, route, query, policy):
    if query['view'] != 'students':
        raise ValueError('조회 방식을 다시 선택하세요.')
    download = route != 'semester-results'
    allowed = {'view', 'policy', 'student'}
    if download:
        if (route.endswith('/check.html') or query.get('scope') != 'student'
                or 'student' not in query):
            raise ValueError('학생 한 명의 결과 CSV 또는 제출물 ZIP을 선택하세요.')
        allowed.update(('scope', 'snapshot'))
    else:
        allowed.update(('q', 'page'))
        if 'student' in query:
            allowed.add('list_page')
    if set(query) - allowed:
        raise ValueError('조회 조건을 다시 선택하세요.')
    student_id = _number(query['student'], '학생') if 'student' in query else None
    report = semester_report(ui.assignments.state, course['course_key'], policy=policy, student_id=student_id)
    if not download:
        return _students_view(ui, base, report, query)
    scoped = _preview_snapshot(ui, report, query)
    if scoped is None:
        target = _url(base, view='students', policy=policy, student=student_id)
        return InstructorPageFragment('학생 결과를 다시 확인하세요',
            '<p role="alert">링크가 만료되었거나 선택한 학생의 결과 또는 과제 목록이 변경되었습니다.</p>' +
            _link(target, '최신 개인 과제 결과 열기'), status=409)
    return _download(ui, base, course, route, scoped, query)


def request(ui, method, course, route, query, *, reauthorize):
    if route not in {'semester-results', 'semester-results/grades.csv', 'semester-results/submissions.zip',
                     'semester-results/check.html'} or ui.assignments is None:
        raise PlatformNotFound()
    if method != 'GET':
        raise PlatformAPIError(405, 'method_not_allowed', '학기 과제 정산은 조회 요청만 허용합니다.')
    if not can_review_semester(ui):
        raise PlatformAccessDenied()
    policy = query.get('policy', 'latest')
    if policy not in SEMESTER_POLICIES:
        raise ValueError('점수 산정 기준을 다시 선택하세요.')
    state = ui.assignments.state
    base = ui._base(course) + '/semester-results'
    with privacy_file_guard(state.database.parent):
        if course['status'] == 'archived':
            raise PlatformConflict('보관된 수업의 개별 정산 자료는 조회할 수 없습니다.')
        if 'view' in query:
            result = _student_request(ui, base, course, route, query, policy)
            if reauthorize()['status'] == 'archived':
                raise PlatformConflict('보관된 수업의 개별 정산 자료는 조회할 수 없습니다.')
            return result
        report = semester_report(state, course['course_key'], policy=policy)
        try:
            selection = _Selection(ui, report, query)
        except PlatformConflict:
            return InstructorPageFragment('정산 범위를 다시 선택하세요',
                '<p role="alert">과제 목록이 변경되었거나 선택한 범위를 확인할 수 없습니다.</p>' +
                _link(_url(base, policy=policy), '전체 과제에서 다시 선택'), status=409)
        report = selection.report
        if 'snapshot' in query or route != 'semester-results':
            report = _preview_snapshot(ui, report, query)
        if report is None:
            target = {'policy': policy}
            if 'selection' in query:
                target['selection'] = query['selection']
            result = InstructorPageFragment('정산 결과를 다시 확인하세요',
                '<p role="alert">링크가 만료되었거나 명단·제출·점수가 변경되었습니다.</p>' +
                _link(_url(base, **target), '최신 정산 결과 열기'), status=409)
        elif route == 'semester-results':
            permitted = {'policy', 'page', 'snapshot', 'selection', 'student' if 'student' in query else 'q'}
            if set(query) - permitted:
                raise ValueError('조회 조건을 다시 선택하세요.')
            result = _preview(ui, base, report, query, selection)
        else:
            result = _download(ui, base, course, route, report, query)
        if reauthorize()['status'] == 'archived':
            raise PlatformConflict('보관된 수업의 개별 정산 자료는 조회할 수 없습니다.')
        return result
