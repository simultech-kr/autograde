"""Course overview of effective Python practice and submission permissions."""
from html import escape

from .assignment_choice import choice_context, display_title
from .instructor_assignment_handoff import WEB_ACCESS_CHECK, can_share
from .python_lab_sharing import shared_release_ids
from .python_web_policy import release_revisions


STYLE = """
.python-readiness .ui-toolbar{margin:0 0 8px}
.python-readiness .ui-assignment-list li{padding:12px 0;gap:8px}
.python-readiness .ui-assignment-list div{min-width:0;overflow-wrap:anywhere}
.python-readiness summary{cursor:pointer;font-weight:600;color:var(--link);padding:10px 0}
"""


def _open_python(web, course, catalog):
    items = catalog['items']
    if catalog['count'] > len(items):
        # The overview has only the first page. Reuse the same release window
        # without paging through submission counts or loading assignment files.
        with web.catalog.state._connection() as db:
            items = [dict(row) for row in db.execute(web.catalog._QUERY + """
                SELECT assignment_id,title,due_at,environment_package,active,ready,visibility,origin,language,
                       same_title,display_number
                FROM named WHERE visibility='open' AND origin='web' AND language='python'
                ORDER BY updated_at DESC,item_id
            """, dict(course=course['course_key'], now=catalog['generated_at']))]
            for item in items:
                if item['same_title'] > 1:
                    item['title_context'] = choice_context(item['due_at'], item['display_number'])
    return [item for item in items if item['origin'] == 'web' and item['language'] == 'python'
            and can_share(course, item)]


def render(web, course, catalog):
    """Show optional setup links only within the editor's active section."""
    key = course['course_key']
    if (course['status'] != 'active' or not catalog or not catalog['count'] or web.assignments is None
            or (web.principal and (web.principal.read_only or not web.principal.allows(key)))):
        return ''
    items = _open_python(web, course, catalog)
    if not items:
        return ''

    practice = shared_release_ids(web.assignments, key, items)
    submissions = release_revisions(web.assignments, key, items)
    base = web._base(course)
    rows = []
    for item in items:
        assignment = item['assignment_id']
        if assignment in practice and assignment in submissions:
            continue
        if assignment in practice:
            status = '연습 ZIP 배포 중 · 웹 공식 제출 확인'
        elif assignment in submissions:
            status = '웹 공식 제출 허용 중 · 연습 ZIP 배포 확인'
        else:
            status = 'IDE 제출만 가능 · 연습 ZIP 배포와 웹 공식 제출 확인'
        title = escape(display_title(item['title'], item.get('title_context')))
        target = escape(f'{base}/assignments/{assignment}#browser-setup')
        rows.append(f'<li><div><h4>{title}</h4><p>{status}</p></div>'
                    f'<a class="ui-action" href="{target}" aria-label="{title} · 실습 설정">실습 설정</a></li>')

    check = f'<span data-web-access-check>{WEB_ACCESS_CHECK}</span>' if submissions else ''
    if not rows:
        return ('<p class="ui-muted" data-testid="python-readiness">'
                f'<span class="ui-badge" data-tone="success">Python 브라우저 실습</span> '
                f'진행 중인 과제 {len(items)}개에서 연습 ZIP 배포와 웹 공식 제출이 모두 허용되어 있습니다. {check}</p>')

    body = ('<section class="python-readiness" data-testid="python-readiness">'
            '<div class="ui-toolbar"><h3>Python 브라우저 실습</h3>'
            f'<span class="ui-badge" data-tone="info">준비 완료 {len(items) - len(rows)}개 · 설정 확인 {len(rows)}개</span></div>'
            f'<p class="ui-muted">IDE로만 제출받는 과제는 설정을 바꾸지 않아도 됩니다. {check}</p>'
            '<ul class="ui-assignment-list">' + ''.join(rows[:2]) + '</ul>')
    if len(rows) > 2:
        body += (f'<details><summary>과제 {len(rows) - 2}개 더 보기</summary>'
                 '<ul class="ui-assignment-list">' + ''.join(rows[2:]) + '</ul></details>')
    return body + '</section>'
