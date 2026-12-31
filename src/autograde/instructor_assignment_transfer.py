"""Select a course, review one assignment, then copy its teaching material into a private draft."""
from html import escape
import re
import secrets
from urllib.parse import urlencode

from .course_labels import course_location_labels, section_label
from .instructor_assignment_catalog import assignment_catalog_context, assignment_context_url
from .instructor_page import InstructorPageFragment
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound


_PATH = "/assignments/from-course"
_PAGE_SIZE = 12
_POLICY = {"immediate": "채점 즉시 점수와 피드백", "score_only": "채점 즉시 점수만",
           "after_deadline": "마감 후 점수와 피드백"}
_STYLES = """
.course-transfer{max-width:960px;min-width:0;word-break:keep-all;overflow-wrap:anywhere}
.course-transfer h3,.course-transfer p{margin:0 0 10px}
.course-transfer .transfer-picker{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;align-items:end}
.course-transfer .transfer-picker :is(button,select,input,label){margin:0;min-width:0;max-width:100%}
.course-transfer .transfer-picker label{grid-column:1/-1}
.course-transfer .transfer-picker :is(select,input){width:100%}
.course-transfer .transfer-route,.course-transfer .transfer-details{display:grid;gap:14px;grid-template-columns:repeat(2,minmax(0,1fr));margin:16px 0}
.course-transfer .transfer-route>div{padding:14px;background:var(--soft);border-radius:var(--radius-md)}
.course-transfer .transfer-route>div:last-child{border-inline-start:4px solid var(--link)}
.course-transfer .transfer-item{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 14px;
  padding:14px 0;border-top:1px solid var(--border)}
.course-transfer .transfer-item>div{flex:1 1 260px;min-width:0}
.course-transfer .transfer-item p{margin:5px 0 0;color:var(--muted);font-size:.92rem}
.course-transfer .transfer-route small,.course-transfer dt{display:block;color:var(--muted);font-size:.9rem}
.course-transfer dd{margin:3px 0 0;font-weight:650}
.course-transfer .transfer-picker{margin-block:14px}
.course-transfer .transfer-submit{margin-top:16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.course-transfer .transfer-submit button{margin:0}
.course-transfer .transfer-description{white-space:pre-wrap;overflow-wrap:anywhere;padding-block:12px}
.course-transfer details{margin:12px 0}
.course-transfer summary{cursor:pointer;color:var(--link);font-weight:600;padding-block:10px}
.course-transfer .transfer-check{display:flex;align-items:baseline;gap:8px}
.course-transfer .transfer-check input{flex-shrink:0}
.course-transfer input[type=datetime-local]{max-width:100%;min-width:0;box-sizing:border-box;margin-bottom:12px}
@media(max-width:580px){
  .course-transfer :is(.transfer-route,.transfer-details,.transfer-picker){grid-template-columns:minmax(0,1fr)}
  .course-transfer .transfer-item>a,.course-transfer .transfer-submit>*{width:100%;justify-content:center}
}
"""


def source_tabs(base, form, *, active):
    items = (("course", _PATH, "다른 수업에서 가져오기"), ("file", "/assignments/import", "ZIP 파일로 가져오기"))
    links = []
    for key, path, label in items:
        current = ' aria-current="page"' if key == active else ''
        style = " primary" if key == active else ""
        url = assignment_context_url(base + path, form)
        links.append(f'<a class="ui-action{style}" href="{escape(url)}"{current}>{label}</a>')
    return '<nav class="ui-actions" aria-label="과제 가져오기 방법">' + ''.join(links) + '</nav>'


def _hidden(values):
    return ''.join(f'<input type="hidden" name="{key}" value="{escape(str(value))}">' for key, value in values.items())


def _link(path, values):
    return escape(path + '?' + urlencode(values))


def _page(start, content, status=200):
    return InstructorPageFragment("다른 수업에서 가져오기", start + content + '</div>', status=status, styles=_STYLES)


def _available(state, source, keyword, page, languages):
    """Only discover complete direct web material. No roster/submission joins or ZIP loads."""
    if not languages:
        return 0, 1, 1, []
    where = """
      FROM instructor_assignment_drafts d
      WHERE d.course_key=? AND d.deleted_at IS NULL
        AND json_valid(d.document_json)
        AND json_extract(d.document_json,'$.mode')='direct'
        AND json_extract(d.document_json,'$.language') IN (""" + ','.join('?' for _ in languages) + """)
        AND instr(lower(json_extract(d.document_json,'$.title')),lower(?))>0
        AND json_array_length(d.document_json,'$.tests')>0
        AND (SELECT count(*) FROM instructor_assignment_uploads u WHERE u.draft_id=d.draft_id
             AND u.role IN ('starter','solution','negative'))=3
        AND (d.published_assignment_id IS NULL OR (
          EXISTS(SELECT 1 FROM bundle_assignment_releases a WHERE a.course_key=d.course_key
                 AND a.assignment_id=d.published_assignment_id)
          AND NOT EXISTS(SELECT 1 FROM instructor_assignment_deletions x
                 WHERE x.assignment_id=d.published_assignment_id)))
    """
    args = (source, *languages, keyword)
    with state._connection() as db:
        db.execute('BEGIN')
        count = db.execute("SELECT count(*) " + where, args).fetchone()[0]
        pages = max(1, (count + _PAGE_SIZE - 1) // _PAGE_SIZE)
        page = min(pages, page)
        rows = db.execute("""SELECT d.draft_id, d.updated_at, d.revision, d.published_assignment_id IS NOT NULL AS published,
                   json_extract(d.document_json,'$.title') AS title,
                   json_extract(d.document_json,'$.language') AS language,
                   json_array_length(d.document_json,'$.tests') AS cases """ + where +
                          " ORDER BY d.updated_at DESC, d.draft_id LIMIT ? OFFSET ?",
                          (*args, _PAGE_SIZE, (page - 1) * _PAGE_SIZE)).fetchall()
    return count, page, pages, rows


def _picker(web, course, path, start, context, source, keyword, page):
    from .instructor_web import _LANGUAGE_LABELS, _STATUS, _timestamp
    courses = web.courses.list_courses()
    target = course['course_key']
    labels = course_location_labels(courses)
    eligible = [row for row in courses if row['course_key'] != target]
    if target not in labels or (source and source not in labels):
        raise PlatformNotFound()
    body = ('<section class="ui-panel"><h3>원본 수업 선택</h3>'
            f'<p>새 초안을 만들 수업　<strong>{escape(labels[target])}</strong></p>'
            '<p class="hint">같은 서버에서 담당하는 수업을 선택하세요. 정답이 든 파일을 PC에 저장할 필요가 없습니다.</p>')
    if not eligible:
        return _page(start, body + '<p class="notice">접근할 수 있는 다른 수업이 없습니다. '
                     '보유한 교수자용 ZIP을 사용하거나 관리자에게 수업 권한을 요청하세요.</p></section>')
    options = '<option value="">수업을 선택하세요</option>'
    for row in eligible:
        key = row['course_key']
        selected = " selected" if key == source else ""
        label = labels[key]
        section = section_label(row.get("section"))
        if section:
            # Keep the section in view on narrow screens, even for a long course name.
            label = section + ' · ' + label.replace(' · ' + section + ' · ', ' · ', 1).removesuffix(' · ' + section)
        options += (f'<option value="{escape(key)}"{selected}>{escape(label)}'
                    f' · {escape(_STATUS[row["status"]])}</option>')
    body += (f'<form method="get" action="{escape(path)}" class="transfer-picker">{_hidden(context)}'
             '<label for="transfer-source">가져올 원본 수업·분반</label>'
             f'<select id="transfer-source" name="source" required>{options}</select>'
             '<button type="submit">과제 보기</button></form></section>')
    if not source:
        return _page(start, body)
    count, page, pages, rows = _available(web.assignments.state, source, keyword, page, web._authoring_languages())
    fields = dict(context, source=source)
    body += (f'<section class="ui-panel"><h3>{escape(labels[source])} · {count:,}개</h3>'
             '<p class="hint">코드와 테스트가 등록된 과제와 초안만 표시합니다. 삭제한 과제와 고정 템플릿은 제외합니다.</p>'
             f'<form method="get" action="{escape(path)}" class="transfer-picker">{_hidden(fields)}'
             '<label for="transfer-search">과제 제목 검색</label>'
             f'<input id="transfer-search" name="keyword" type="search" maxlength="200" value="{escape(keyword)}">'
             '<button type="submit">검색</button></form>')
    if keyword:
        body += f'<p><a href="{_link(path, fields)}">검색 초기화</a></p>'
        fields['keyword'] = keyword
    if not rows:
        body += '<p class="notice">' + ('일치하는 과제가 없습니다.' if keyword else
                 '가져올 수 있는 과제가 없습니다. 원본 수업에서 학생용 코드, 정답, 오답과 테스트를 등록해 주세요.') + '</p>'
    for row in rows:
        url = _link(path, dict(fields, source_page=page, item=row["draft_id"]))
        label = escape(row["title"])
        try:
            modified = _timestamp(row["updated_at"]).replace("T", " ")
        except (ValueError, OverflowError):
            modified = ""
        state = '공개 이력 있음' if row["published"] else '비공개 초안'
        body += (f'<div class="transfer-item" data-source-item><div><strong>{label}</strong>'
                 f'<p>{_LANGUAGE_LABELS[row["language"]]} · {state} · 테스트 {row["cases"]}개'
                 f' · 저장 버전 {row["revision"]} · 수정 {modified or "시각 미상"}</p></div>'
                 f'<a class="ui-action" href="{url}" aria-label="내용 확인 · {label}">내용 확인</a></div>')
    if pages > 1:
        body += '<div class="ui-actions">'
        for number, label in ((page-1, '이전'), (page+1, '다음')):
            if 1 <= number <= pages:
                body += f'<a class="ui-action" href="{_link(path, dict(fields, source_page=number))}">{label}</a>'
        body += f'<span>{page} / {pages} 페이지</span></div>'
    return _page(start, body + '</section>')


def _review(web, path, start, session, fields, labels, preview, back, form, error):
    from .instructor_web import _LANGUAGE_LABELS, _checkbox, _value
    origin, destination = (escape(label) for label in labels)
    language = _LANGUAGE_LABELS[preview["language"]]
    if preview["platform"] == "windows":
        language += " · Visual Studio"
    count, public = preview["test_count"], preview["public_count"]
    details = (
        ("실습 환경", language),
        ("총 배점", f'{preview["max_score"]:g}점'),
        (f'테스트 {count}개', f'공개 {public}개 · 비공개 {count-public}개 · 연습 {preview["practice_count"]}개'),
        ("학생 결과 공개", _POLICY[preview["result_policy"]]),
    )
    summary = ''.join(f'<div><dt>{title}</dt><dd>{value}</dd></div>' for title, value in details)
    body = (f'<section class="ui-panel"><h3>{escape(preview["title"])}</h3>'
            f'<div class="transfer-route"><div><small>원본 수업 · 유지</small><strong>{origin}</strong></div>'
            f'<div><small>새 초안을 만들 수업</small><strong>{destination}</strong></div></div>'
            f'<dl class="transfer-details">{summary}</dl>'
            '<details><summary>학생용 문제 설명 확인</summary>'
            f'<div class="transfer-description">{escape(preview["description"] or "등록된 문제 설명이 없습니다.")}</div></details>'
            '<p>문제 설명, 학생용 코드, 정답·오답과 테스트를 복사합니다. 기존 일정, 학생과 제출물, 성적은 제외합니다.</p>')
    if preview.get("review_blocker"):
        body += '<p class="notice warning">채점 기준에 확인할 항목이 있습니다. 새 초안에서 수정한 뒤 검증하세요.</p>'
    body += '</section><section class="ui-panel"><h3>새 수업의 마감</h3>'
    if error:
        body += f'<p role="alert" class="notice warning">{escape(error)}</p>'
    due = _value(form, 'due_at') if error else ''
    required = preview["requires_deadline"]
    schedule = ('<div>' if required else '<div data-draft-schedule>') + (
        '<label for="transfer-deadline">마감 일시 · 한국 시간</label>'
        f'<input id="transfer-deadline" type="datetime-local" name="due_at" value="{escape(due[:16])}"'
        + (' required><p class="hint">마감 후 결과를 공개하려면 마감 일시가 필요합니다.</p>' if required else
           '><label class="transfer-check"><input name="no_deadline" type="checkbox" value="yes"> 마감 없음</label>')
        + '</div>')
    inputs = (_hidden(dict(fields, creation_key=secrets.token_urlsafe(32), review_sha256=preview["sha256"]))
              + schedule + _checkbox("confirm", f'{labels[1]}에 비공개 초안을 생성합니다.')
              + '<p class="hint">학생에게 배포하려면 생성된 초안에서 다시 검증하고 공개하세요.</p>'
              + '<div class="transfer-submit"><button type="submit">비공개 초안으로 가져오기</button>' + back + '</div>')
    body += web._form(path, session, inputs, form_kind='course-transfer') + '</section>'
    return _page(start, body, 400 if error else 200)


def handle(web, method, course, form, session, authorization):
    from . import assignment_transfer
    from .instructor_web import _new_deadline, _value
    if course["status"] == "archived" or (web.principal and web.principal.read_only):
        raise PlatformAccessDenied()
    target, base = course['course_key'], web._base(course)
    path = base + _PATH
    start = source_tabs(base, form, active="course") + '<div class="course-transfer">'
    context = assignment_catalog_context(form)
    source, item = _value(form, 'source'), _value(form, 'item')
    keyword, page = _value(form, 'keyword').strip(), _value(form, 'source_page', '1')
    allowed = {'q', 'visibility', 'page', 'source', 'item', 'keyword', 'source_page'}
    if method == 'POST':
        allowed.update({'csrf', 'due_at', 'no_deadline', 'creation_key', 'review_sha256', 'confirm'})
    if (method not in ('GET', 'POST') or set(form) - allowed or len(keyword) > 200
            or not re.fullmatch('[1-9][0-9]{0,5}', page)
            or (source and not re.fullmatch('[a-z0-9_-]{1,96}', source))
            or source == target or (method == 'POST' and not item)
            or (item and (not source or not re.fullmatch('[A-Za-z0-9_-]{1,128}', item)))):
        raise PlatformNotFound()
    original = web.courses.get_course(source) if source else None

    def reauthorize():
        # Recheck the separate account store at write time, without reading
        # the course database again while holding its transaction.
        principal = web._scoped(authorization, touch_session=False).principal
        if principal is None and web.principal is None:
            return
        if (not principal or not web.principal or principal.read_only
                or principal.session_binding != web.principal.session_binding
                or not principal.allows(target) or (source and not principal.allows(source))):
            raise PlatformAccessDenied()

    if not item:
        result = _picker(web, course, path, start, context, source, keyword, int(page))
        reauthorize()
        return result
    fields = dict(context, source=source, source_page=page, keyword=keyword)
    back = f'<a class="ui-action" href="{_link(path, fields)}">원본 과제 목록으로</a>'
    error = ''
    if method == 'POST':
        try:
            if _value(form, 'confirm') != 'yes':
                raise ValueError('새 초안을 만들 수업과 비공개 상태를 확인하세요.')
            draft = assignment_transfer.copy_draft(
                web.assignments, source, target, item, creation_key=_value(form, 'creation_key'),
                review_sha256=_value(form, 'review_sha256'), due_at=_new_deadline(form), reauthorize=reauthorize)
        except (ValueError, PlatformConflict) as exc:
            error = str(exc)
        else:
            return web._redirect(assignment_context_url(base + '/drafts/' + draft['draft_id'], context))
    try:
        preview = assignment_transfer.preview(web.assignments, source, target, item,
                                              shown_courses=(original, course))
    except (ValueError, PlatformConflict) as exc:
        reauthorize()
        return _page(start, '<section class="ui-panel"><h3>원본 과제를 확인하세요</h3>'
                     f'<p role="alert" class="notice warning">{escape(str(exc))}</p>{back}</section>', 400)
    reauthorize()
    labels = course_location_labels((original, course))
    return _review(web, path, start, session, dict(fields, item=item), (labels[source], labels[target]),
                   preview, back, form, error)
