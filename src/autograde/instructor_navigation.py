"""Capability-aware information architecture shared by HTML and Next.js.

Destinations are local, course-scoped GET pages. Parent links never depend on
browser history or a caller-supplied return URL (including failed POST pages).
"""
from __future__ import annotations

from html import escape
import re
from urllib.parse import urlencode

from .course_labels import course_location_label


_RESULT_OPTIONS = {
    'status': {'all', 'submitted', 'unsubmitted', 'pending', 'completed', 'awaiting_publication',
               'published', 'attention', 'guidance_pending'},
    'sort': {'recent', 'student', 'assignment'},
}


def review_filters(query):
    """Display options only. The path supplies the course, receipt and permissions."""
    selected = {}
    assignment = query.get('assignment_id')
    if isinstance(assignment, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}', assignment):
        selected['assignment_id'] = assignment
        if 'case_filter' in query:
            from .instructor_case_insights import parse_case_filter
            if parse_case_filter(query['case_filter'], results=True):
                selected['case_filter'] = query['case_filter']
    for field, choices in _RESULT_OPTIONS.items():
        value = query.get(field)
        if isinstance(value, str) and value in choices:
            selected[field] = value
    page = query.get('page')
    if not query.get('student') and isinstance(page, str) and re.fullmatch(r'[1-9][0-9]{0,5}|1000000', page):
        selected['page'] = page
    if query.get('legacy') == '1':
        selected['legacy'] = '1'
    return selected


def review_suffix(query):
    selected = review_filters(query)
    return '?' + urlencode(selected) if selected else ''


def results_url(web, course, query=None):
    """Choose the reviewed results UI without changing any course permission.

    The canonical HTML route also uses this as a gateway for existing bookmarks.
    A fixed legacy=1 switch provides an escape hatch if the Next process is down.
    Only known display filters cross the boundary; never accept a return URL.
    """
    query = query or {}
    base = web._base(course) + '/submissions'
    if query.get('legacy') == '1' or course['course_key'] not in web.next_ui_policy():
        return base
    params = {'course_key': course['course_key']}
    for key, limit in (('assignment_id', 200), ('student', 100)):
        value = query.get(key, '')
        if isinstance(value, str) and 0 < len(value) <= limit and not any(ord(c) < 32 or ord(c) == 127 for c in value):
            params[key] = value
    for key, allowed in _RESULT_OPTIONS.items():
        value = query.get(key, query.get('result_view') if key == 'status' else None)
        if isinstance(value, str) and value in allowed:
            params[key] = value
    page = query.get('page', '')
    if 'assignment_id' in params and 'case_filter' in query:
        from .instructor_case_insights import parse_case_filter
        if parse_case_filter(query['case_filter'], results=True):
            params['case_filter'] = query['case_filter']
    if isinstance(page, str) and re.fullmatch(r'[1-9][0-9]{0,5}|1000000', page):
        params['page'] = page
    return '/app?' + urlencode(params)


COURSE_GROUPS = (
    ('수업', (('home', '', '수업 개요', None), ('classroom', 'classroom', '실습 교실', None))),
    ('과제·평가', (('assignments', 'assignments', '과제 관리', 'assignments'),
                 ('reports', 'reports', '실습 보고서', 'assignments'),
                 ('results', 'submissions', '제출·채점 현황', None),
                 ('semester-results', 'semester-results', '학생별 결과·학기 정산', 'assignments'),
                 ('gradebook', 'gradebook', '성적표 관리', 'gradebook'),
                 ('rubrics', 'rubrics', '평가 기준·루브릭', 'rubrics'))),
    ('학습자료', (('content', 'content', '강의자료', 'content_service'),
                ('materials', 'materials', '학생별 자료 배포', 'student_materials'),
                ('exam-papers', 'exam-papers', '시험지 배포', 'exam_papers'))),
    ('수강생', (('students', 'students', '수강생 관리', None),
              ('registrations', 'registrations', '명단·본인 확인', None))),
    ('설정', (('environments', 'environments', '실습 환경', None),
            ('extensions', 'extensions', 'IDE 확장 배포', 'extension_distribution'),
            ('settings', 'settings', '수업 설정', None))),
)


def instructor_caption(principal, *, include_username=False):
    """Keep the same role visible across the course pages and both dashboards."""
    if not principal:
        return '공유 운영자 계정'
    role = {'admin': '관리자', 'instructor': '담당 교수자', 'assistant': '조교 · 조회 전용',
            'evaluator': '평가자 · 조회 전용'}[principal.role]
    name = principal.display_name
    if include_username:
        name += f' ({principal.username})'
    return f'{name} · {role}'


def can_manage_courses(web):
    return not web.principal or web.principal.role == 'admin'


def can_review_semester(web):
    return not web.principal or web.principal.role in {'admin', 'instructor'}


def can_view_student_results(web, course):
    return (getattr(web, 'assignments', None) is not None and course['status'] != 'archived'
            and can_review_semester(web) and (not web.principal or web.principal.allows(course['course_key'])))


def student_results_url(base, query=None, *, student_id=None):
    """Return to the filtered roster, independently of the assignment page."""
    query = query or {}
    params = {'view': 'students'}
    if query.get('policy') == 'best':
        params['policy'] = 'best'
    if query.get('q'):
        params['q'] = query['q'][:100]
    if student_id is not None:
        if type(student_id) is not int or student_id < 1:
            raise ValueError('학생을 다시 선택하세요.')
        params['student'] = student_id
    if re.fullmatch(r'[1-9][0-9]{0,4}', str(query.get('list_page', ''))):
        params['list_page' if student_id is not None else 'page'] = query['list_page']
    return base + '/semester-results?' + urlencode(params)


def can_manage_reports(web, course):
    """Draft writing is only available to a teacher of the current live course."""
    if course['status'] != 'active' or getattr(web, 'assignments', None) is None:
        return False
    principal = web.principal
    return (principal is None or (not principal.read_only and can_review_semester(web)
                                  and principal.allows(course['course_key'])))


def _available(web, course, key, capability):
    if capability is not None and getattr(web, capability, None) is None:
        return False
    if key == 'reports':
        return can_manage_reports(web, course)
    if key == 'semester-results':
        return can_view_student_results(web, course)
    if key == 'gradebook':
        return can_review_semester(web)
    return True


def _destination(web, course, key, segment, title):
    href = results_url(web, course) if key == 'results' else web._base(course) + ('/' + segment if segment else '')
    return dict(id=key, label=title, href=href)


def task_destination(web, course, task):
    """Resolve a task again on the destination course. Never accept a return URL."""
    for _, definitions in COURSE_GROUPS:
        for key, segment, title, capability in definitions:
            if key == task and _available(web, course, key, capability):
                return _destination(web, course, key, segment, title)
    return None


def task_groups(web, visible_courses):
    """Fixed order within one authorization scope, independent of selected course.

    The chooser does not disclose course identifiers to a filtered results client.
    Only tasks offered in at least one of the instructor's courses are included.
    """
    groups = []
    for label, definitions in COURSE_GROUPS:
        items = [dict(id=key, label=title, href='/instructor?task=' + key)
                 for key, _, title, capability in definitions
                 if any(_available(web, c, key, capability) for c in visible_courses)]
        if items:
            groups.append(dict(label=label, items=items))
    return groups


def course_groups(web, course):
    groups = []
    for label, definitions in COURSE_GROUPS:
        items = [_destination(web, course, key, segment, title)
                 for key, segment, title, capability in definitions if _available(web, course, key, capability)]
        if items:
            groups.append(dict(label=label, items=items))
    return groups


def portal_groups(web):
    items = [dict(id='portal', label='담당 수업', href='/instructor')]
    if can_manage_courses(web):
        items.append(dict(id='admin', label='교과목·분반 관리', href='/instructor/admin'))
        if getattr(web, 'operations', None) is not None:
            items.append(dict(id='operations', label='서버·실습실 운영', href='/instructor/operations'))
    groups = [dict(label='포털', items=items)]
    from .instructor_account_web import enabled
    if enabled(web):
        items = [dict(id='account', label='내 계정', href='/instructor/account')]
        if web.principal and web.principal.role == 'admin':
            items.append(dict(id='accounts', label='교수자 계정 관리', href='/instructor/accounts'))
        groups.append(dict(label='계정', items=items))
    groups.append(dict(label='다른 포털', items=[dict(id='portal-home', label='포털 안내', href='/'),
                                               dict(id='student', label='학생 포털', href='/app/student')]))
    return groups


def course_section(base, path):
    """Resolve the task once for both the active menu and the location trail."""
    if not path.startswith(base + '/'):
        return ''
    parts = path[len(base) + 1:].split('/')
    # Reviews and failed changes belong to settings. Switching courses must
    # open the destination's settings, never replay a confirmation or POST.
    if len(parts) == 1 and parts[0] in {'privacy-archive', 'delete', 'status', 'update'}:
        return 'settings'
    if parts[0] == 'assignments' and parts[2:3] == ['reports']:
        return 'reports'
    if parts[0] in {'drafts', 'checks', 'assignment-templates', 'grading-templates'}:
        return 'assignments'
    return parts[0]


def _local_return(base, parts, section, query):
    """Optional return within the task. Sibling views are not extra menu tiers."""
    from .instructor_assignment_catalog import assignment_context_url
    if parts[:3] == ['submissions', 'interrupted', 'requests']:
        return base + '/submissions/interrupted', '중단된 채점 목록'
    if parts[:3] == ['assignments', 'import-term', 'receipts']:
        return assignment_context_url(base + '/assignments/import-term', query), 'Python 학기 ZIP 가져오기'
    if (len(parts) <= 2 or parts[1] in {'bulk', 'new', 'import'}
            or not re.fullmatch(r'[A-Za-z0-9_-]+', parts[1])):
        return None
    parent = base + '/' + parts[0] + '/' + parts[1]
    if section == 'reports':
        if len(parts) > 3:
            from .instructor_reports import report_context_url
            return report_context_url(parent + '/reports', query) + '#report-list', '실습 보고서 관리'
        if query.get('via') == 'assignment':
            return assignment_context_url(parent, query), '과제 상세'
        return None
    labels = {'drafts': '과제 작성', 'assignments': '과제 상세', 'materials': '자료 배포 상세',
              'exam-papers': '시험지 상세', 'content': '강의자료 상세',
              'submissions': '제출 이력', 'gradebook': '성적표 검토'}
    if parts[0] in labels:
        if parts[0] in {'assignments', 'drafts'}:
            parent = assignment_context_url(parent, query)
        elif parts[0] == 'submissions' and parts[1].startswith('bsub_'):
            parent += review_suffix(query)
        return parent, labels[parts[0]]
    return None


def _page_targets(web, course, path, query, course_label):
    """Global portal OR selected course → feature → task. Return links can be more specific."""
    if course and path == web._base(course) and query.get('view') == 'board':
        overview = (path, '수업 개요')
        return [overview], overview
    if course and path != web._base(course):
        from .instructor_assignment_catalog import assignment_context_url
        base = web._base(course)
        root = (base, course_label or course_location_label(course))
        section = course_section(base, path)
        key = 'results' if section == 'submissions' else section
        item = next((i for group in course_groups(web, course) for i in group['items'] if i['id'] == key), None)
        if item and section == 'semester-results' and query.get('view') == 'students' and 'student' in query:
            feature = (student_results_url(base, query), '학생별 과제 결과')
            return [root, feature], feature
        if item and section == 'semester-results' and query.get('view') == 'assignment':
            params = {key: query[key] for key in ('policy', 'selection', 'q') if query.get(key)}
            feature = (item['href'] + ('?' + urlencode(params) if params else ''), '분반 전체 정산')
            return [root, feature], feature
        if not item or path == base + '/' + section:
            return [root], root
        target = item['href']
        if path.startswith(base + '/submissions/bsub_'):
            selected = review_filters(query)
            target = results_url(web, course, selected)
            if selected and not target.startswith('/app'):
                target += '?' + urlencode(selected)
        elif path in (base + '/submissions/guidance-batch', base + '/submissions/guidance-followup'):
            selected = {k: query[k] for k in ('assignment_id', 'case_filter')
                        if isinstance(query.get(k), str) and query[k]}
            target = results_url(web, course, selected)
            if selected and not target.startswith('/app'):
                target += '?' + urlencode(selected)
        elif section == 'assignments':
            target = assignment_context_url(target, query)
        elif section == 'reports' and query.get('via') != 'assignment':
            target = assignment_context_url(target, {k: query[k] for k in ('q', 'page') if k in query})
        feature = (target, item['label'])
        local = _local_return(base, path[len(base) + 1:].split('/'), section, query)
        return [root, feature], local or feature
    if path == '/instructor':
        if 'task' in query:
            portal = ('/instructor', '교수자 포털')
            return [portal], portal
        home = ('/', '포털 안내')
        return [home], home
    ancestors = [('/instructor', '교수자 포털')]
    if path == '/instructor/accounts' and query.get('view') == 'history' and can_manage_courses(web):
        ancestors.append(('/instructor/accounts', '교수자 계정 관리'))
    elif path.startswith('/instructor/admin/') and can_manage_courses(web):
        ancestors.append(('/instructor/admin', '교과목·분반 관리'))
    elif path.startswith('/instructor/operations/') and can_manage_courses(web):
        ancestors.append(('/instructor/operations', '서버·실습실 운영'))
    return ancestors, ancestors[-1]


def page_ancestors(web, course, path, *, query=None, course_label=None):
    """Contextual return destinations, from the current workspace to the nearest parent."""
    trail, parent = _page_targets(web, course, path, query or {}, course_label)
    return [*trail[:-1], parent]


def page_location(web, course, path, title, *, query=None, course_label=None):
    ancestors, (url, label) = _page_targets(web, course, path, query or {}, course_label)
    e = lambda value: escape(str(value), quote=True)
    crumbs = ''.join(f'<a href="{e(url)}">{e(label)}</a><span aria-hidden="true">/</span>'
                     for url, label in ancestors)
    crumbs += f'<span aria-current="page">{e(title)}</span>'
    if course and url == web._base(course):
        label = '수업 개요'
    last = ord(label[-1]) if label else 0
    # A final Hangul consonant takes 으로, except ㄹ; keep 로 for course codes.
    particle = '으로' if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 not in (0, 8) else '로'
    back = f'<a class="page-back" data-parent-link href="{e(url)}"><span aria-hidden="true">←</span> {e(label)}{particle} 돌아가기</a>'
    return crumbs, back
