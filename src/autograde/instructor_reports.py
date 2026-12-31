"""Instructor-only report configuration and read-only inspection of pinned drafts."""
import re
from urllib.parse import quote, urlencode

from . import lab_reports
from .instructor_assignment_catalog import assignment_catalog_context
from .instructor_navigation import can_manage_reports
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .instructor_web import _VISIBILITY, _assignment_context_fields, _e, _timestamp, _value
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound


_LIMIT = 16
_ROSTER_PAGE_SIZE = 50
_FILTERS = {
    'all': '전체 수강생', 'unsaved': '보고서 미저장', 'saved': '보고서 저장',
    'missing': '코드 미제출', 'submitted': '코드 접수', 'former': '이전 수강생 작성본',
}
_STYLE = """
.report-context{display:flex;align-items:baseline;gap:8px 16px;flex-wrap:wrap;margin:16px 0}
.report-context h3{margin:0;color:var(--text);font-size:1.35rem}
.report-context .meta{font-size:.95rem}
.report-catalog .result-table thead th:first-child{width:31%}
.report-catalog .result-table thead th:nth-child(3){width:12%}
.report-catalog .result-table .meta{display:block;margin-top:6px}
.report-catalog .catalog-tools{margin:18px 0}
.report-catalog .catalog-tools button{margin:0;min-height:48px}
.report-block{min-width:0;margin:16px 0;padding:16px;border:1px solid var(--border)}
.report-block legend{font-weight:650;padding:0 6px}
.report-fields{display:grid;grid-template-columns:6rem minmax(0,1fr);gap:12px}
.report-fields label{margin-top:0}
.report-block textarea{min-height:4.5rem}
.report-save{display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:12px 0;background:var(--surface);border-top:1px solid var(--border)}
.report-save p,.report-save button{margin:0}
.report-save p{font-size:.875rem;color:var(--muted)}
.report-save button{flex-shrink:0}
@media(min-height:580px){
  .report-save{position:sticky;bottom:0;z-index:1}
  .report-block :is(input,textarea){scroll-margin-block-end:9rem}
}
.report-source{white-space:pre-wrap;overflow-wrap:anywhere;max-height:32rem;overflow:auto;
  background:var(--surface-raised);padding:14px;line-height:1.65}
.report-history li{margin-bottom:10px}
.shell nav.report-filters{display:flex;flex-wrap:wrap;gap:8px;padding:0;margin:16px 0}
.report-filters a.ui-action{display:inline-flex;gap:8px;align-items:center;margin:0;min-height:44px}
.report-filters a.ui-action[aria-current="true"]{border-color:var(--accent);background:var(--soft);
  color:var(--link);box-shadow:inset 0 -3px var(--accent)}
.report-filters a.ui-action[data-progress="former"]{margin-inline-start:auto}
@media(max-width:600px){.report-filters a.ui-action{flex:1 1 9rem;justify-content:space-between}}
#report-list{scroll-margin-top:5rem}
#report-list .meta{display:block;margin-top:4px}
@media(max-width:480px){.report-fields{grid-template-columns:minmax(0,1fr)}}
"""


def authorize(web, course):
    if not can_manage_reports(web, course):
        raise PlatformAccessDenied()


def _roster_context(context):
    """Keep only non-identifying filter state, independently of the assignment search."""
    values = {}
    mode = context.get('progress')
    if isinstance(mode, str) and mode in _FILTERS and mode != 'all':
        values['progress'] = mode
    page = context.get('roster_page')
    if isinstance(page, str) and re.fullmatch('[1-9][0-9]{0,4}', page) and page != '1':
        values['roster_page'] = page
    return values


def report_context_url(path, context):
    """Only trusted route paths are passed in. The optional origin is a token, never a URL."""
    context = context or {}
    params = assignment_catalog_context(context)
    if context.get('via') == 'assignment':
        params['via'] = 'assignment'
    else:
        params.pop('visibility', None)
    params.update(_roster_context(context))
    return path + ('?' + urlencode(params) if params else '')


def settings_link(web, course, assignment, path, context):
    if not can_manage_reports(web, course) or not lab_reports.available(web.assignments.state, course['course_key'], assignment):
        return ''
    target = report_context_url(path + '/reports', {**(context or {}), 'via': 'assignment'})
    return f'<a class="ui-action" data-testid="report-settings-link" href="{_e(target)}">실습 보고서 관리</a>'


def _status(setting, visibility):
    if not setting['version']:
        return '<span class="ui-badge" data-tone="neutral">미설정</span>'
    if not setting['enabled']:
        return '<span class="ui-badge" data-tone="neutral">사용 안 함</span>'
    if visibility in {'inactive', 'hidden'}:
        return '<span class="ui-badge" data-tone="neutral">비활성</span>'
    if visibility == 'scheduled':
        return '<span class="ui-badge" data-tone="info">공개 대기</span>'
    if visibility == 'closed':
        return '<span class="ui-badge" data-tone="neutral">읽기 전용</span>'
    return '<span class="ui-badge" data-tone="success">사용 중</span>'


def _catalog(web, course, form, reauthorize):
    if set(form) - {'q', 'page'} or not re.fullmatch('[1-9][0-9]{0,4}', _value(form, 'page', '1')):
        raise ValueError('과제 검색 조건을 확인하세요.')
    search = _value(form, 'q').strip()
    data = lab_reports.course_reports(web.assignments.state, course['course_key'], search=search,
                                      page=int(form.get('page', '1')))
    reauthorize()
    base = web._base(course)
    path = base + '/reports'
    context = {'q': search} if search else {}
    if data['page'] > 1:
        context['page'] = str(data['page'])
    body = ('<div class="report-catalog" data-testid="report-catalog">'
            '<p>과제별로 보고서 양식을 설정하고 학생이 저장한 글과 코드를 확인하세요. '
            '저장 학생 수에는 이전 수강생의 작성본도 포함됩니다. 보고서 관리에서 현재 수강생의 저장과 코드 접수를 따로 확인하세요.</p>'
            f'<form class="catalog-tools" method="get" action="{_e(path)}"><div>'
            '<label for="report-search">과제명 검색</label>'
            f'<input type="search" id="report-search" name="q" value="{_e(search)}" maxlength="200"></div>'
            '<button type="submit">검색</button>')
    if search:
        body += f'<a class="ui-action quiet" href="{_e(path)}">검색 초기화</a>'
    body += '</form>'
    if not data['count']:
        if search:
            body += '<p class="notice">일치하는 과제가 없습니다. 다른 과제명을 입력하거나 검색을 초기화하세요.</p>'
        else:
            body += ('<section><h3>등록된 Python 실습 과제가 없습니다.</h3>'
                     '<p>과제 관리에서 Python 과제를 등록하고 공개하면 보고서 양식을 설정할 수 있습니다.</p>'
                     f'<a class="ui-action primary" href="{_e(base)}/assignments">과제 관리 열기</a></section>')
    else:
        rows = []
        for row in data['items']:
            title = _e(row['title'])
            detail = base + '/assignments/' + quote(row['assignment_id'], safe='') + '/reports'
            target = report_context_url(detail, context)
            assignment = f'<strong>{title}</strong><span class="meta">{_VISIBILITY[row["visibility"]]}'
            if row['due_at']:
                assignment += ' · 마감 ' + _e(_timestamp(row['due_at']).replace('T', ' ')) + ' KST'
            saved = _e(_timestamp(row['last_saved']).replace('T', ' ')) if row['last_saved'] else '저장 기록 없음'
            rows.append((assignment + '</span>', _status(row, row['visibility']), f'{row["students"]}명', saved,
                         f'<a class="ui-action" data-testid="report-manage" aria-label="{title} 보고서 관리" '
                         f'href="{_e(target)}">보고서 관리</a>'))
        body += result_table(('과제', '보고서 양식', '저장 학생', '최근 저장 (KST)', '관리'), rows,
                             f'Python 실습 과제 {data["count"]}개')
        if data['pages'] > 1:
            page = data['page']
            body += '<nav class="material-pagination" aria-label="보고서 과제 페이지">'
            if page > 1:
                prev = report_context_url(path, dict(context, page=str(page - 1)))
                body += f'<a href="{_e(prev)}">이전 페이지</a>'
            body += f'<span>{page} / {data["pages"]} 페이지</span>'
            if page < data['pages']:
                next_page = report_context_url(path, dict(context, page=str(page + 1)))
                body += f'<a href="{_e(next_page)}">다음 페이지</a>'
            body += '</nav>'
    return InstructorPageFragment('실습 보고서', body + '</div>', styles=_STYLE)


def _submitted(form):
    if _value(form, 'state') not in ('on', 'off') or not re.fullmatch(r'[0-9]{1,10}', _value(form, 'revision')):
        raise ValueError('현재 보고서 설정을 다시 열어 주세요.')
    if any(key not in {'csrf', 'state', 'revision', 'q', 'visibility', 'page', 'via', 'progress', 'roster_page'}
           and not re.fullmatch(r'b([1-9]|1[0-6])_(order|title|prompt|required)', key) for key in form):
        raise ValueError('블록은 최대 16개까지 설정할 수 있습니다.')
    blocks = []
    for i in range(1, _LIMIT + 1):
        prefix = f'b{i}_'
        title = _value(form, prefix + 'title').strip()
        prompt = _value(form, prefix + 'prompt').replace('\r\n', '\n').strip()
        if not title and not prompt:
            continue
        order = _value(form, prefix + 'order', str(i))
        if not re.fullmatch(r'[1-9][0-9]?', order):
            raise ValueError(f'{i}번 블록 순서를 1~99 사이의 정수로 입력하세요.')
        if not title:
            raise ValueError(f'{i}번 블록 제목을 입력하세요. 삭제하려면 안내도 함께 비우세요.')
        checked = _value(form, prefix + 'required')
        if checked not in {'', 'yes'}:
            raise ValueError(f'{i}번 블록의 필수 표시를 다시 선택하세요.')
        blocks.append((int(order), dict(title=title, prompt=prompt, required=checked == 'yes')))
    if not blocks:
        raise ValueError('한 개 이상의 블록 제목을 입력하세요.')
    return [block for _, block in sorted(blocks, key=lambda pair: pair[0])]


def _fields(i, block, edited):
    key = f'b{i}_'
    title = edited.get(key + 'title', '') if edited else block.get('title', '')
    prompt = edited.get(key + 'prompt', '') if edited else block.get('prompt', '')
    required = edited.get(key + 'required') == 'yes' if edited else block.get('required', False)
    order = edited.get(key + 'order', i)
    return (f'<fieldset class="report-block"><legend>블록 {i}</legend><div class="report-fields">'
            f'<label>순서<input type="number" min="1" max="99" name="{key}order" value="{_e(order)}"></label>'
            f'<label>제목<input name="{key}title" maxlength="80" value="{_e(title)}"></label></div>'
            f'<label>학생에게 줄 안내<textarea name="{key}prompt" rows="2" maxlength="400">{_e(prompt)}</textarea></label>'
            f'<label><input type="checkbox" name="{key}required" value="yes"{" checked" if required else ""}> 필수 항목으로 표시</label>'
            '</fieldset>')


def _editor(path, session, context, setting, *, edited=None):
    edited = edited or {}
    enabled = edited.get('state') == 'on' if edited else setting['enabled']
    revision = edited.get('revision', setting['version'])  # Never retry a stale edit as a new revision.
    recovery = ' data-recovered' if edited else ''
    via = '<input type="hidden" name="via" value="assignment">' if context.get('via') == 'assignment' else ''
    roster = ''.join(f'<input type="hidden" name="{key}" value="{value}">'
                     for key, value in _roster_context(context).items())
    body = (f'<form method="post" action="{_e(path)}" data-testid="report-template" data-dirty-guard{recovery}>'
            f'<input type="hidden" name="csrf" value="{_e(session["csrf"])}">'
            f'<input type="hidden" name="revision" value="{_e(revision)}">' + _assignment_context_fields(context) + via + roster
            + '<label>학생 포털 보고서 작성<select name="state">'
            f'<option value="off"{"" if enabled else " selected"}>사용 안 함</option>'
            f'<option value="on"{" selected" if enabled else ""}>사용</option></select></label>'
            '<p>이미 저장한 학생은 기존 양식을 유지합니다. 사용을 중단해도 교수자는 저장본을 볼 수 있습니다.</p>'
            '<p class="hint">작은 순서부터 배치하며 같은 번호는 화면 순서를 따릅니다. '
            '제목과 안내를 모두 비우면 블록이 삭제됩니다. 필수 표시는 작성 안내용입니다.</p>')
    blocks = setting['blocks']
    visible = len(blocks)
    if edited:
        visible = max((i for i in range(1, _LIMIT + 1) if edited.get(f'b{i}_title') or edited.get(f'b{i}_prompt')),
                      default=1)
    for i in range(1, visible + 1):
        body += _fields(i, blocks[i - 1] if i <= len(blocks) else {}, edited)
    if visible < _LIMIT:
        body += '<details><summary>블록 추가 · 최대 16개</summary>'
        for i in range(visible + 1, _LIMIT + 1):
            body += (f'<details{" open" if i == visible + 1 else ""}><summary>블록 {i} 작성</summary>'
                     + _fields(i, {}, edited) + '</details>')
        body += '</details>'
    return (body + '<div class="report-save"><p data-save-status role="status" aria-live="polite">저장 후 학생 포털에 적용됩니다.</p>'
            '<button type="submit" data-testid="report-template-save">보고서 설정 저장</button></div></form>')


def _student_label(report):
    name = (report.get('student_name') or '').strip()
    key = report['student_key']
    return _e(f'{name} ({key})' if name and name != key else key)


def _student_row(path, context, student, report):
    submitted = student.get('submitted')
    if submitted is None:  # historical records never enter the active submission counts
        code = ()
    elif submitted:
        code = ('<span class="ui-badge" data-tone="success">접수</span>',)
    else:
        code = ('<span class="ui-badge" data-tone="neutral">미제출</span>',)
    if not report:
        return (_student_label(student), '미저장', *code, '—', '—')
    href = report_context_url(f'{path}/{student["student_id"]}', context)
    version = (f'저장 · 버전 {_e(report["version"])}'
               f'<span class="meta">양식 {_e(report["template_version"])}</span>')
    return (_student_label(student), version, *code, _e(_timestamp(report['saved_at']).replace('T', ' ')),
            f'<a class="ui-action" aria-label="{_e(student["student_key"])} 작성본 보기" href="{_e(href)}">작성본 보기</a>')


def _list(path, context, overview):
    roster, reports = overview['roster'], overview['reports']
    body = '<section id="report-list" tabindex="-1">'
    if roster is None:
        body += f'<h3>학생별 작성본 · {len(reports)}명</h3>'
        if not reports:
            return body + '<p>아직 저장한 학생이 없습니다. 첫 저장 후 이곳에서 작성 내용과 버전 이력을 볼 수 있습니다.</p></section>'
        body += '<p>보고서 작성이 열려 있지 않아 저장 이력만 표시합니다.</p>'
        group, label, selected = 'history', '학생별 작성본', reports
    else:
        groups = {
            'all': roster, 'unsaved': [r for r in roster if not r['report']],
            'saved': [r for r in roster if r['report']],
            'missing': [r for r in roster if not r['submitted']],
            'submitted': [r for r in roster if r['submitted']], 'former': reports,
        }
        group = context.get('progress', 'all')
        label, selected = _FILTERS[group], groups[group]
        body += (f'<h3>학생별 작성 현황 · 현재 수강생 {len(roster)}명</h3>'
                 '<p>보고서는 첫 저장부터 집계합니다. 공식 코드는 채점 전이라도 접수되면 표시합니다. '
                 '두 항목은 독립적이므로 한 학생이 여러 조건에 해당할 수 있습니다.</p>'
                 '<nav class="report-filters" aria-label="보고서 저장과 공식 코드 접수 조건">')
        for key, text in _FILTERS.items():
            if key == 'former' and not reports and group != key:
                continue
            current = ' aria-current="true"' if group == key else ''
            href = report_context_url(path, dict(context, progress=key, roster_page='1'))
            body += (f'<a class="ui-action" data-progress="{key}"{current} href="{_e(href)}#report-list">'
                     f'{text} <strong>{len(groups[key])}명</strong></a>')
        body += '</nav>'
        if group == 'former':
            body += '<p>현재 수강 명단에 없는 학생의 저장 이력입니다. 현재 수강생 집계에서 제외합니다.</p>'
        if not selected:
            message = '현재 수강생이 없습니다.' if group == 'all' else f'‘{label}’에 해당하는 학생이 없습니다.'
            return body + f'<p class="notice">{message}</p></section>'

    pages = (len(selected) + _ROSTER_PAGE_SIZE - 1) // _ROSTER_PAGE_SIZE
    page = min(pages, int(context.get('roster_page', '1')))
    current = dict(context, roster_page=str(page))
    start = (page - 1) * _ROSTER_PAGE_SIZE
    records = selected[start:start + _ROSTER_PAGE_SIZE]
    saved_only = group in {'history', 'former'}
    rows = [_student_row(path, current, r, r if saved_only else r['report']) for r in records]
    headers = ('학생 · 학번', '실습 보고서') + (() if saved_only else ('공식 코드',)) + ('마지막 저장 (KST)', '상세')
    body += result_table(headers, rows, f'{label} · {len(selected)}명')
    if pages > 1:
        body += '<nav class="material-pagination" aria-label="학생별 작성 현황 페이지">'
        if page > 1:
            href = report_context_url(path, dict(context, roster_page=str(page - 1)))
            body += f'<a href="{_e(href)}#report-list">이전 학생</a>'
        body += f'<span>{page} / {pages} 페이지</span>'
        if page < pages:
            href = report_context_url(path, dict(context, roster_page=str(page + 1)))
            body += f'<a href="{_e(href)}#report-list">다음 학생</a>'
        body += '</nav>'
    return body + '</section>'


def _source(label, value):
    if not value:
        return f'<p class="hint">{label} 없음</p>'
    return f'<h4>{label}</h4><pre class="report-source" tabindex="0"><code>{_e(value)}</code></pre>'


def _evidence(proof):
    if not proof:
        return ''
    if proof['kind'] == 'browser':
        return ('<details><summary>브라우저 실행 기록 · 학생 제공</summary>'
                '<p class="hint">학생 브라우저에서 가져온 내용입니다. 서버에서 실행하거나 채점하지 않았습니다.</p>'
                + _source('Python 코드', proof['source']) + _source('입력', proof['stdin'])
                + _source('출력', proof['stdout']) + '</details>')
    if proof['kind'] != 'submission':
        return ''
    def points(value):
        return _e(int(value) if isinstance(value, float) and value.is_integer() else value)

    score = (f'{points(proof["score"])} / {points(proof["max_score"])}점'
             if proof['score'] is not None and proof['max_score'] is not None else '점수 정보 없음')
    return (f'<details><summary>공식 제출본 · 버전 {_e(proof["version"])} · {score}</summary>'
            f'<p>접수 {_e(_timestamp(proof["received_at"]).replace("T", " "))} KST</p>'
            + _source('Python 코드', proof['source']) + '</details>')


def _read(path, context, title, report):
    body = (f'<div class="report-context"><h3>{_e(title)}</h3><span class="meta">양식 {_e(report["template_version"])} · 읽기 전용</span></div>'
            f'<p><strong>{_student_label(report)}</strong> · 작성본 버전 {_e(report["version"])}</p>'
            f'<p>저장 {_e(_timestamp(report["saved_at"]).replace("T", " "))} KST · Git <code>{_e(report["commit"][:12])}</code></p>'
            '<p class="hint">저장 당시의 Markdown 원문과 연결한 자료입니다. 작성본은 공식 제출이나 성적에 반영되지 않습니다.</p>')
    if report['history'] and report['history'][0]['commit'] != report['commit']:
        href = report_context_url(path, context)
        body += f'<p>이전 버전을 보고 있습니다. <a class="ui-action" href="{_e(href)}">최신 작성본 열기</a></p>'
    body += '<details class="report-history"><summary>최근 저장 이력 · 다른 버전 보기</summary><ul>'
    for entry in report['history']:
        label = (f'버전 {_e(entry["version"])} · {_e(_timestamp(entry["saved_at"]).replace("T", " "))} KST '
                 f'· <code>{_e(entry["commit"][:12])}</code>')
        url = report_context_url(path + '/' + entry['commit'], context)
        if entry['commit'] == report['commit']:
            body += f'<li><strong aria-current="page">{label} · 보는 중</strong></li>'
        else:
            body += f'<li><a href="{_e(url)}">{label}</a></li>'
    body += '</ul></details>'
    for index, block in enumerate(report['blocks'], 1):
        required = ' · 필수' if block['required'] else ''
        body += (f'<section><h3>{index}. {_e(block["title"])}{required}</h3>'
                 f'<p class="hint">{_e(block["prompt"])}</p>' + _source('Markdown', block['markdown'])
                 + _evidence(block.get('evidence')) + '</section>')
    return InstructorPageFragment(f'{report["student_key"]} 작성본 · 버전 {report["version"]}', body, styles=_STYLE)


def request(web, method, course, match, form, session, *, reauthorize):
    authorize(web, course)
    if match is None:
        if method != 'GET':
            raise PlatformNotFound()
        return _catalog(web, course, form, reauthorize)
    if 'via' in form and _value(form, 'via') != 'assignment':
        raise ValueError('보고서 관리 화면을 다시 열어 주세요.')
    if (_value(form, 'progress', 'all') not in _FILTERS or
            not re.fullmatch('[1-9][0-9]{0,4}', _value(form, 'roster_page', '1'))):
        raise ValueError('학생별 작성 현황의 조회 조건을 확인하세요.')
    assignment, student, commit = match.groups()
    key = course['course_key']
    state = web.assignments.state
    item = web.catalog.get_release(key, assignment)
    if not lab_reports.available(state, key, assignment):
        raise PlatformNotFound()
    path = web._base(course) + '/assignments/' + assignment + '/reports'
    if student:
        if method != 'GET' or int(student) > 2**63 - 1:
            raise PlatformNotFound()
        report = lab_reports.inspect_report(state, key, assignment, int(student), commit=commit or '')
        reauthorize()
        return _read(path + '/' + student, form, item['title'], report)
    status, notice = 200, ''
    if method == 'POST':
        try:
            blocks = _submitted(form)
            lab_reports.configure(state, key, assignment, enabled=form['state'] == 'on', version=int(form['revision']),
                                  blocks=blocks, actor=web.principal.user_id if web.principal else 'shared-instructor',
                                  reauthorize=reauthorize)
        except (ValueError, PlatformConflict) as exc:
            status = 409 if isinstance(exc, PlatformConflict) else 400
            href = report_context_url(path, form)
            notice = (f'<div class="notice error" role="alert"><strong>저장하지 못했습니다.</strong> {_e(exc)} '
                      f'입력한 내용을 확인하거나 <a href="{_e(href)}">저장된 설정 다시 열기</a></div>')
        else:
            return web._redirect(report_context_url(path, form) + '#report-status')
    overview = lab_reports.list_reports(state, key, assignment, overview=True)
    setting = overview['setting']
    reauthorize()
    version = f'저장된 양식 {setting["version"]}' if setting['version'] else '기본 양식'
    body = (f'<div id="report-status" class="report-context"><h3>{_e(item["title"])}</h3>{_status(setting, item["visibility"])}'
            f'<span class="meta">{_e(version)} · {_VISIBILITY[item["visibility"]]}</span></div>'
            '<p>학생이 보고서를 저장하면 교수자가 작성 중인 내용과 연결한 코드를 볼 수 있습니다. '
            '보고서 저장은 공식 제출이나 점수에 반영되지 않습니다.</p>' + notice)
    editing = notice or not (overview['roster'] or overview['reports'])
    body += ('<section><details' + (' open' if editing else '') + '><summary>보고서 양식과 사용 설정</summary>'
             + _editor(path, session, form, setting, edited=form if notice else None) + '</details></section>')
    body += _list(path, form, overview)
    return InstructorPageFragment('실습 보고서 관리', body, status, _STYLE)
