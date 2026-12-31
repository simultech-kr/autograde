"""Instructor portal presentation over existing course-scoped services.

This module has no authentication or persistence layer of its own. Callers must
pass the request-local, authenticated InstructorWeb instance. Counts retain the
existing latest-submission semantics instead of creating another grade model.
"""
from __future__ import annotations

from html import escape

from .institution_plugins import enabled_plugins
from .portal_runtime_view import STATES as RUNTIME_STATES, overview as runtime_overview, time_label
from .instructor_design import navigation_icon, task_card
from .course_labels import SEMESTER, section_label, course_location_labels
from .platform_state import PlatformNotFound
from .instructor_trial import KIT_STYLE, can_offer_kit, kit_panel
from .instructor_navigation import (can_manage_courses, can_manage_reports, can_review_semester, can_view_student_results,
                                    course_section, course_groups, portal_groups, task_groups, task_destination,
                                    results_url, student_results_url, instructor_caption)


STATUS = {'active': '운영', 'preparation': '준비', 'archived': '보관'}

STYLE = """
.portal-intro{max-width:72ch;color:var(--muted);margin-bottom:20px}
.portal-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:0;border-block:1px solid var(--border);margin:20px 0 24px}
.portal-metrics>div{padding:16px;min-width:0;background:var(--surface-raised)}
.portal-metrics dt{font-size:.875rem;color:var(--muted)}.portal-metrics dd{margin:4px 0 0;font-size:1.7rem;font-weight:650;line-height:1.2}
.portal-tools{display:flex;gap:12px;flex-wrap:wrap;align-items:end;margin:20px 0}
.portal-tools>div{flex:1 1 180px;min-width:0}.portal-tools>div:first-child{flex-grow:2}.portal-tools button{margin:0}
.portal-course-grid,.portal-workflow-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:16px}
.portal-course-card{min-width:0;border:1px solid var(--border);background:var(--surface);padding:20px;overflow-wrap:anywhere}
.portal-course-card h3{margin:12px 0 4px;font-size:1.15rem}.portal-course-card h3 a{color:var(--text)}
.portal-course-card p{margin:6px 0}.portal-course-card .actions{margin:12px 0 0;gap:8px 16px}
.portal-course-card .actions a{display:inline-flex;align-items:center;min-height:44px}
.portal-course-status{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:.875rem}
.portal-course-status .status-badge{font-weight:600}.portal-course-status [data-state=active]{background:var(--success-bg);color:var(--success)}
.portal-course-status [data-state=archived]{color:var(--muted)}
.portal-inline-counts{display:flex;flex-wrap:wrap;gap:8px 16px;color:var(--muted);font-size:.875rem}
.portal-attention{padding-top:12px;border-top:1px solid var(--border)}
.portal-workflow-card{display:block;min-width:0;min-height:120px;padding:20px;border:1px solid var(--border);background:var(--surface);text-decoration:none}
.portal-workflow-card strong{display:block;margin-bottom:8px;color:var(--link);font-size:1rem}.portal-workflow-card span{color:var(--muted);font-size:.9rem}
.portal-workflow-card:hover,.portal-course-card:focus-within{background:var(--surface-raised)}
.portal-section-heading{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin:24px 0 16px}
.portal-section-heading h3{margin:0}.portal-section-heading a{min-height:44px;display:inline-flex;align-items:center}
.portal-empty{padding:24px;border:1px dashed var(--control-border);background:var(--surface-raised)}
.portal-summary-note{font-size:.875rem;color:var(--muted)}
.portal-resource-list{list-style:none;padding:0;margin:0}.portal-resource-list li{padding:12px 0;border-bottom:1px solid var(--border)}
.portal-resource-list a{display:inline-block;min-height:44px;padding:8px 0}.portal-resource-list small{display:block}
.portal-runtime-status{border-inline-start:3px solid var(--accent);padding:16px;background:var(--soft);margin:16px 0}
.portal-runtime-status[data-state=unavailable]{border-inline-start-color:var(--error)}
.portal-runtime-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}
.portal-runtime-card{min-width:0;border:1px solid var(--border);padding:16px;overflow-wrap:anywhere}
.portal-runtime-card h3{margin:0 0 8px}.portal-runtime-card dl{margin:0}.portal-runtime-card dt{font-size:.85rem;color:var(--muted)}
.portal-runtime-card dd{margin:0 0 12px}.portal-runtime-card code{font-size:.85rem}
@media(max-width:760px){
 .portal-course-grid,.portal-workflow-grid{grid-template-columns:minmax(0,1fr)}
 .portal-course-card,.portal-workflow-card{padding:16px}.portal-tools button{width:100%}
}
""" + KIT_STYLE


def _e(value):
    return escape(str(value if value is not None else ''), quote=True)


def course_caption(course):
    year = f'{course["year"]}학년도' if course.get('year') else '학년도 미설정'
    semester = SEMESTER.get(course.get('semester'), course.get('semester') or '학기 미설정')
    section = section_label(course.get('section')) or '분반 미설정'
    return f'{year} · {semester} · {section}'


def portal_header(web, current_path, switch='', *, choosing=False):
    identity = instructor_caption(web.principal)
    account = instructor_caption(web.principal, include_username=True)
    primary, *utilities = portal_groups(web)

    def link(item):
        href = item['href']
        current = (not choosing and (current_path == href or
                   (href not in {'/', '/instructor'} and current_path.startswith(href + '/'))))
        marker = ' aria-current=page' if current else ''
        return f'<a href="{_e(href)}"{marker}>{_e(item["label"])}</a>'

    primary_links = ''.join(link(item) for item in primary['items'])
    seat = getattr(web, 'browser_seat', None)
    logout = ''
    if seat:
        logout = ('<form method="post" action="/instructor/logout" class="ag-logout">'
                  f'<input type="hidden" name="csrf" value="{_e(seat["csrf"])}">'
                  '<button type="submit" data-faculty-logout>로그아웃</button></form>')
    utility_links = ''.join(f'<div role="group" aria-label="{_e(group["label"])}">' +
                            ''.join(link(item) for item in group['items']) +
                            (logout if any(item['id'] == 'account' for item in group['items']) else '')
                            + '</div>' for group in utilities)
    marker = (f' data-faculty-scope="{_e(seat["scope"])}" data-faculty-ttl="{int(seat["remaining_seconds"])}"'
              if seat else '')
    utility_title = '계정·포털' if any(item['id'] == 'account' for g in utilities for item in g['items']) else '포털 이동'
    return ('<header class="instructor-header ag-faculty"><a class="instructor-brand" href="/instructor">'
            '<span class="instructor-brand-mark" aria-hidden="true">A</span>'
            f'<div><h1 class="ag-title">Autograde 교수자 포털</h1><small title="{_e(account)}">{_e(identity)}</small></div></a>'
            f'<nav class="ag-primary" aria-label="교수자 포털 메뉴">{primary_links}</nav>{switch}'
            f'<details class="ag-utility"{marker}><summary>{utility_title}</summary>'
            f'<nav aria-label="포털 이동">{utility_links}</nav></details></header>')


def navigation(web, course, current_path, visible_courses, task=None):
    direct = {}
    if course:
        direct = {item['id']: item for group in course_groups(web, course) for item in group['items']}
        base = web._base(course)
        section = course_section(base, current_path)
        task = 'home' if current_path == base else 'results' if section == 'submissions' else section
    groups = task_groups(web, visible_courses)
    output, active = [], None
    for index, group in enumerate(groups):
        entries = []
        for item in group['items']:
            key = item['id']
            href = direct.get(key, item)['href']
            other = bool(course and key not in direct)
            if key == task and not other:
                active = item
            marker = ' aria-current=page' if active is item else ''
            note = '<small>다른 수업</small>' if other else ''
            entries.append(f'<a data-task="{key}" href="{_e(href)}"{marker}>{navigation_icon(key)}'
                           f'<span>{_e(item["label"])}</span>{note}</a>')
        output.append(f'<div class="portal-nav-group" role="group" aria-labelledby="portal-nav-{index}">'
                      f'<h2 id="portal-nav-{index}" class="portal-nav-label">{_e(group["label"])}</h2>'
                      f'<div class="portal-nav-links">{"".join(entries)}</div></div>')
    if not output:
        output.append('<p class="ag-empty">담당 수업을 등록하면 수업 메뉴가 표시됩니다.</p>')
    summary = active['label'] if active else '수업 선택'
    sidebar = ('<details class="portal-menu ag-task-menu" open><summary><span>수업 메뉴</span>'
               f'<strong>{_e(summary)}</strong></summary><nav class="portal-navigation" aria-label="수업 메뉴">'
               + ''.join(output) + '</nav></details>')
    return sidebar, active


def choose_course(web, task):
    courses = web.courses.list_courses()
    labels = course_location_labels(courses)
    choices = []
    for course in courses:
        target = task_destination(web, course, task)
        if target:
            title = target['label']
            label = labels[course['course_key']]
            status = STATUS.get(course['status'], course['status'])
            choices.append(f'<a href="{_e(target["href"])}"><span>{_e(label)}</span>'
                           f'<small>{_e(status)}</small><span aria-hidden="true">→</span></a>')
    if not choices:
        raise PlatformNotFound()
    return (f'{title} · 수업 선택',
            f'<p class="portal-intro">{_e(title)} 화면을 열 수업을 선택하세요. 이용 가능한 분반만 표시됩니다.</p>'
            f'<div data-course-choices>{"".join(choices)}</div>')


def _metrics(values, label):
    return f'<dl class="portal-metrics" aria-label="{_e(label)}">' + ''.join(
        f'<div><dt>{_e(title)}</dt><dd>{int(value)}</dd></div>' for title, value in values) + '</dl>'


def _filters(query, status):
    options = [('all', '모든 수업'), ('active', '운영 중'), ('preparation', '준비 중'), ('archived', '보관됨')]
    reset = ('<a class="ui-action quiet" href="/instructor">검색 초기화</a>'
             if query.strip() or status != 'all' else '')
    return ('<form method="get" action="/instructor" class="portal-tools" role="search">'
            f'<div><label for="portal-search">수업 찾기</label><input id="portal-search" name="q" type="search" maxlength="200" '
            f'value="{_e(query)}" placeholder="수업명 · 교과목 코드 · 분반"></div>'
            '<div><label for="portal-status">운영 상태</label><select id="portal-status" name="status">' +
            ''.join(f'<option value="{value}" {"selected" if status == value else ""}>{label}</option>' for value, label in options) +
            '</select></div><button type="submit" class="secondary">수업 검색</button>' + reset + '</form>')


def portal_home(web, query):
    search, status = query.get('q', ''), query.get('status', 'all')
    if not isinstance(search, str) or len(search) > 200 or not isinstance(status, str) or status not in {'all', *STATUS}:
        raise ValueError('수업 검색어와 운영 상태를 확인해 주세요.')
    courses = web.courses.management_overview()
    active = [c for c in courses if c['status'] == 'active']
    body = '<p class="portal-intro">수업을 선택해 실습 진행, 과제·채점, 학생과 배포 자료를 관리하세요. 현재 계정에 허용된 교과목·분반만 표시됩니다.</p>'
    body += _metrics([('운영 수업', len(active)), ('수강 중', sum(c['active_students'] for c in active)),
                      ('채점·공개 대기', sum(c['waiting'] for c in active)),
                      ('처리 오류', sum(c['errors'] for c in active))], '운영 중인 담당 수업 요약')
    body += '<details class="portal-summary-detail"><summary>운영 현황 집계 기준</summary><p class="portal-summary-note">수강 중은 수업별 등록 건수입니다. 제출 현황은 활성 학생 × 활성 공개 과제의 최신 접수본 기준이며, 재제출 횟수를 합산하지 않습니다. 채점·공개 대기와 처리 오류는 해당 학생·과제 건수입니다.</p></details>'
    body += _filters(search, status)
    search = search.casefold().strip()
    selected = [c for c in courses if (status == 'all' or c['status'] == status) and
                (not search or search in ' '.join(str(c.get(key) or '') for key in ('code', 'name', 'course_key', 'year', 'semester', 'section')).casefold())]
    selected.sort(key=lambda c: ({'active': 0, 'preparation': 1, 'archived': 2}[c['status']], c['code'], -(c.get('year') or 0), c.get('semester') or '', c.get('section') or '', c['course_key']))
    body += f'<div class="portal-section-heading"><h3>담당 수업 <span class="meta">{len(selected)} / {len(courses)}개</span></h3>'
    if enabled_plugins(web).classroom and not (web.principal and web.principal.read_only):
        body += '<a class="ui-action secondary" href="/instructor/google">Google Classroom 수업 연결</a>'
    if can_manage_courses(web):
        body += '<a href="/instructor/admin#course-registration">교과목·분반 등록</a>'
    body += '</div>'
    if not selected:
        message = ('할당된 교과목·분반이 없습니다. 관리자에게 담당 수업 권한을 요청하세요.'
                   if not courses and not can_manage_courses(web) else '등록된 수업이 없습니다. 교과목·분반 관리에서 첫 수업을 등록하세요.'
                   if not courses else '조건에 맞는 수업이 없습니다. 검색어나 운영 상태를 바꿔 보세요.')
        body += f'<div class="portal-empty" role="status">{message}</div>'
        if courses:
            body += '<p><a class="ui-action" href="/instructor">전체 수업 보기</a></p>'
    else:
        body += '<div class="portal-course-grid">'
        for course in selected:
            base = web._base(course)
            body += (f'<article class="portal-course-card" data-course-key="{_e(course["course_key"])}">'
                     f'<div class="portal-course-status"><span>{_e(course["code"])}</span>'
                     f'<span class="status-badge" data-state="{_e(course["status"])}">{STATUS[course["status"]]}</span></div>'
                     f'<h3><a href="{_e(base)}">{_e(course["name"] or course["code"])}</a></h3>'
                     f'<p class="meta">{_e(course_caption(course))}</p>'
                     f'<p class="portal-inline-counts"><span>수강 중 <strong>{course["active_students"]}</strong>명</span>'
                     f'<span>활성 공개 과제 <strong>{course["active_assignments"]}</strong>개</span></p>'
                     f'<p class="portal-attention">최신 접수 <strong>{course["submitted"]}</strong>건 · '
                     f'채점·공개 대기 {course["waiting"]} · 처리 오류 {course["errors"]}</p>'
                     f'<div class="actions"><a class="primary" href="{_e(base)}">수업 열기</a>')
            if web.assignments is not None:
                body += f'<a href="{_e(base)}/assignments">과제 관리</a>'
            if can_manage_reports(web, course):
                body += f'<a href="{_e(base)}/reports" data-testid="course-reports">실습 보고서</a>'
            if can_view_student_results(web, course):
                body += f'<a href="{_e(student_results_url(base))}" data-testid="course-student-results">학생별 과제 결과</a>'
            body += (f'<a href="{_e(results_url(web, course))}">제출·채점 현황</a>'
                     f'<a href="{_e(base)}/classroom">실습 교실</a></div></article>')
        body += '</div>'
    if can_offer_kit(web):
        body += kit_panel(first_visit=not courses and not search and status == 'all')
    if can_manage_courses(web):
        body += ('<div class="ui-task-launcher"><div><h3>교과목과 분반을 함께 관리하세요</h3>'
                 '<p>새 수업을 등록하거나, 같은 교과목의 분반별 학생·제출 현황을 비교할 수 있습니다.</p></div>'
                 '<a class="ui-action" href="/instructor/admin">교과목·분반 관리</a></div>')
    body += ('<div class="ui-task-launcher"><div><h3>학생에게 안내할 화면이 필요한가요?</h3>'
             '<p>학생 포털에서 로그인과 과제 수령 절차를 확인하세요. 교수자 계정은 그대로 유지됩니다.</p></div>'
             '<a class="ui-action" href="/app/student">학생 시작 화면 보기</a></div>')
    return '교수자 포털', body


def course_workflows(web, course):
    base = web._base(course)
    preparation = [(base + '/students', '학생 명단 관리', '수강할 학생을 등록하고 가입·본인 확인·수강 연결 상태를 한곳에서 확인합니다.')]
    if web.assignments is not None:
        preparation.insert(0, (base + '/assignments', '과제 준비·공개', '문제와 채점 자료를 함께 준비하고, 검증 결과를 확인한 뒤 학생에게 공개합니다.'))
    if web.content_service is not None:
        preparation.append((base + '/content', '강의자료', '교재와 예제 파일을 공개하면 학생 IDE에서 변경된 자료를 받을 수 있습니다.'))
    if web.student_materials is not None:
        preparation.append((base + '/materials', '학생별 자료 배포', '학번별 PDF·ZIP을 올려 각 학생에게 필요한 파일을 전달하고 수정합니다.'))
    if web.exam_papers is not None:
        preparation.append((base + '/exam-papers', '시험지 배포', '시험 자료를 배정하고 학생들이 수령했는지 확인합니다.'))
    teaching = [(base + '/classroom', '실습 교실 열기', '접속한 학생과 최근 활동을 확인하고 공지·과제 열기·저장 요청을 전달합니다.'),
                (base + '/environments', '실습 환경 확인', '학생 PC와 원격 서버 중 실습 실행 위치를 선택하고 원격 실행공간을 확인합니다.')]
    if web.extension_distribution is not None:
        teaching.append((base + '/extensions', 'IDE 확장 업데이트', '수업에 필요한 확장을 승인하고 설치·업데이트를 전달합니다.'))
    review = [(results_url(web, course), '제출·점수 확인', '최신 제출과 이전 최고점을 비교하고, 미제출 학생·코드·제출 이력을 확인합니다.')]
    if can_view_student_results(web, course):
        review.append((student_results_url(base), '학생별 과제 결과',
                       '학번이나 이름으로 학생을 찾아 모든 과제의 점수와 제출 코드를 한 번에 받습니다.'))
    if can_manage_reports(web, course):
        review.append((base + '/reports', '실습 보고서', 'Python 과제별 양식을 설정하고 학생의 코드, 실행 결과와 작성 이력을 확인합니다.'))
    if getattr(web, 'gradebook', None) is not None and can_review_semester(web):
        review.append((base + '/gradebook', '성적표 관리', '시험·출석 엑셀과 실습 점수를 합치고, 학생별 공개 내용을 먼저 확인합니다.'))
    if web.rubrics:
        review.append((base + '/rubrics', '평가 기준·루브릭', '루브릭의 평가 항목을 준비하고 학생 제출본에 적용합니다.'))
    review.append((base + '/settings', '수업 설정', '수업명·학기·분반과 운영 상태를 변경하고 수업 종료 절차를 진행합니다.'))
    groups = [('수업 준비', '학생과 과제, 배포할 자료를 준비합니다.', preparation),
              ('수업 진행', '현재 실습 상황을 확인하고 학생을 지원합니다.', teaching),
              ('평가·수업 관리', '제출 결과를 살펴보고 다음 수업을 준비합니다.', review)]
    return ''.join('<div class="portal-workflow-group"><div class="portal-workflow-group-heading">'
                   f'<h4>{_e(title)}</h4><p>{_e(description)}</p></div><div class="portal-workflow-grid">' +
                   ''.join(task_card(url, label, help_text) for url, label, help_text in cards) + '</div></div>'
                   for title, description, cards in groups)


def course_summary(web, course):
    # Existing service reads a single latest-submission snapshot; do not enumerate
    # students × assignments or fetch individual submission histories here.
    rows = web.courses.management_overview(course_keys={course['course_key']})
    if not rows:
        return ''
    summary, = rows
    return (_metrics([('수강 중', summary['active_students']), ('활성 공개 과제', summary['active_assignments']),
                      ('최신 접수', summary['submitted']), ('채점·공개 대기', summary['waiting']),
                      ('처리 오류', summary['errors'])], '현재 수업 요약') +
            '<p class="portal-summary-note">활성 공개 과제에는 마감 후에도 공개 중인 과제가 포함되고, 공개 예약 과제는 제외됩니다. 최신 접수는 활성 학생 × 활성 공개 과제의 최신 제출 건수입니다. '
            '공개된 총점이 만점이어도 교수자의 최종 평가·수료 판정을 의미하지 않습니다. '
            '미제출 여부·마감·점수는 제출·채점 현황에서 개별 확인하세요.</p>')


def environment_page(web, course, session):
    """Render course policy and worker status without allocating a workspace."""
    base = web._base(course)
    reader = web.learning_runtime_overview
    state = runtime_overview((lambda: reader(course['course_key'])) if callable(reader) else None)
    enabled = bool(course['remote_practice_enabled'])
    body = ('<section><h3>실습 실행 위치</h3>'
            '<p>학생 PC에서는 IDE에 설치된 도구로 실행합니다. 원격 실습을 허용하면 학생이 IDE에서 수업 서버의 Linux 실행공간을 사용할 수 있습니다. '
            '공식 제출은 두 방식 모두 수업 서버에서 채점합니다.</p>')
    if course['status'] == 'archived' or (web.principal and web.principal.read_only):
        body += '<p>' + ('원격 실습 허용' if enabled else '학생 PC에서 실습') + '</p>'
    else:
        body += web._form(base + '/environments', session,
            f'<input type="hidden" name="revision" value="{int(course["revision"])}">'
            '<label for="practice-mode">이 수업의 실습 방식</label><select name="practice_mode" id="practice-mode">'
            f'<option value="local" {"" if enabled else "selected"}>학생 PC에서 실습 (기본)</option>'
            f'<option value="remote" {"selected" if enabled else ""}>원격 실습 허용</option></select>'
            '<button type="submit">실습 설정 저장</button>')
    body += ('</section><h3>원격 서버 상태</h3>'
             f'<div class="actions"><a href="{_e(base)}/environments">상태 새로고침</a>'
             f'<a href="{_e(base)}/classroom">실습 교실</a><a href="{_e(results_url(web, course))}">공식 제출 확인</a></div>')
    if state['status'] == 'disabled':
        body += ('<div class="portal-runtime-status" data-state="disabled" role="status"><strong>원격 실습 환경 미설정</strong>'
                 '<p>학생별 Linux 실행공간이 아직 연결되지 않았습니다. 서버 운영자가 실행 관리자를 준비하고 '
                 '원격 실습 연결을 설정해야 합니다. 기존 과제 수령·제출은 계속 이용할 수 있습니다.</p></div>')
    elif state['status'] == 'unavailable':
        body += ('<div class="portal-runtime-status" data-state="unavailable" role="alert"><strong>원격 실습 연결 확인 필요</strong>'
                 '<p>현재 실행 관리자의 상태를 확인하지 못했습니다. 학생에게 준비 완료로 안내하지 마세요. '
                 '운영자에게 실행 관리자·도구 이미지·저장 공간을 확인하도록 요청한 뒤 새로고침하세요.</p></div>')
    else:
        languages = ' · '.join({'c': 'C', 'cpp': 'C++', 'python': 'Python'}[lang] for lang in state['languages']) or '확인 필요'
        body += ('<div class="portal-runtime-status" data-state="ready" role="status"><strong>원격 실행 관리자 연결됨</strong>'
                 f'<p>제공 언어: {_e(languages)} · 학생별 Linux 실행공간</p>'
                 '<p>관리자 연결은 각 과제의 컴파일 성공을 뜻하지 않습니다. 학생이 IDE에서 실제 빌드·실행 결과를 확인해야 합니다.</p></div>')
        sessions = state['sessions']
        active = sum(s.get('status') not in {'closed', 'expired'} for s in sessions)
        attention = sum(s.get('status') in {'cleanup_failed', 'error'} for s in sessions)
        body += _metrics([('표시 중인 실행공간', len(sessions)), ('종료 전', active), ('확인 필요', attention)], '이 수업의 원격 실행공간')
        body += '<section><h3>학생 실행공간</h3><p class="portal-summary-note">현재 상태를 최대 100건 표시합니다. 모든 시각은 한국 시간입니다. 학생 코드·실행 출력·인증 정보는 이 화면에 표시하지 않습니다.</p>'
        if not sessions:
            body += '<p class="portal-empty">아직 생성된 실행공간이 없습니다. 학생이 IDE에서 원격 실습 환경을 준비하면 표시됩니다.</p>'
        else:
            body += '<div class="portal-runtime-grid">'
            for item in sessions:
                label = RUNTIME_STATES.get(item.get('status'), '상태 확인 필요')
                student = item.get('student_key') or '학생 확인 필요'
                body += (f'<article class="portal-runtime-card"><h3>{_e(student)}</h3>'
                         f'<p><strong>{label}</strong></p><dl><dt>과제 식별자</dt><dd>{_e(item.get("assignment_id"))}</dd>'
                         f'<dt>생성 시각</dt><dd>{_e(time_label(item.get("created_at")))}</dd>'
                         f'<dt>사용 기한</dt><dd>{_e(time_label(item.get("expires_at")))}</dd>'
                         f'<dt>연결된 서버 작업 저장본</dt><dd><code>{_e(item.get("checkpoint_id") or "저장본 확인 필요")}</code></dd>'
                         f'<dt>실행공간 식별자</dt><dd><code>{_e(item.get("id"))}</code></dd></dl></article>')
            body += '</div>'
        body += '</section>'
    if enabled:
        body += ('<section><h3>수업 진행 절차</h3><ol><li>과제와 공개 테스트를 등록하고 학생에게 수령을 안내합니다.</li>'
                 '<li>학생은 IDE에서 작업을 서버에 저장한 뒤 원격 실습 환경을 준비합니다.</li>'
                 '<li>학생이 실행 결과를 확인하고, 평가를 받으려면 별도로 공식 제출합니다.</li>'
                 '<li>실습 종료 시 최신 작업 저장과 실행공간 삭제 결과를 확인합니다. 정리 오류가 있으면 운영자에게 전달합니다.</li></ol>'
                 '<p class="portal-summary-note">C/C++ 빌드·실행과 Python 실행을 제공합니다. Java·디버거·환경 조합 편집은 후속 기능입니다.</p></section>')
    return '실습 환경', body
