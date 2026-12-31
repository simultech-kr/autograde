"""Server-rendered rubric catalog views, separate from assessment and grade APIs."""
from decimal import Decimal
import json
import re
from urllib.parse import quote, urlencode

from .instructor_web import _e, _value, _button, _checkbox
from . import rubric_authoring
from .assignment_choice import display_title, due_label
from .platform_state import PlatformConflict, PlatformNotFound
from .rubric_engine import content_hash, decimal_text
from .rubric_cases import bound_cases
from .submission_review import _time


NOTICE = ('<div class="notice warning"><strong>평가 기준 관리 · 학생 점수 미연결</strong><br>'
          '등록은 평가 기준의 보존이며 평가 승인이나 학생 공개가 아닙니다. '
          '공유 운영자 계정으로 기록됩니다. 자동 검사의 실제 존재·실행 여부와 교수자 신원은 이 화면에서 검증하지 않습니다.</div>')


def notice(ui):
    if ui.rubrics and ui.rubrics.assessments and ui.principal:
        from .instructor_rubric_assessment import NOTICE as assessment_notice
        return assessment_notice
    if ui.principal:
        return NOTICE.replace('공유 운영자 계정으로 기록됩니다. 자동 검사의 실제 존재·실행 여부와 교수자 신원은 이 화면에서 검증하지 않습니다.',
                              '인증된 개인 계정으로 등록자를 기록합니다. 자동 검사의 실제 존재·실행 여부는 아직 검증하지 않습니다.')
    return NOTICE


def detail_path(base, row):
    return base + '/rubrics/versions/' + quote(row['rubric_id'], safe='') + '/' + str(row['version'])


def document_field(raw, label):
    return (f'<label for="document">{_e(label)}</label>'
            f'<textarea id="document" name="document" rows="16" spellcheck="false" required>{_e(raw)}</textarea>')


def _name(item):
    return display_title(item['title'], item['title_context'], include_due=False)


def _summary(ui, course, item):
    if not item:
        return '<p class="notice warning">현재 수업에서 연결된 과제를 찾을 수 없습니다. 기존 기록만 확인할 수 있습니다.</p>'
    url = ui._base(course) + '/assignments/' + quote(item['assignment_id'], safe='')
    availability = {'deleted': '휴지통 · 기존 기록만 조회', 'inactive': '보관', 'open': '진행 중',
                    'scheduled': '공개 예정', 'closed': '마감', 'hidden': '비공개'}
    return ('<div class="rubric-target">'
            f'<p>연결 과제 · <a href="{url}"><strong>{_e(_name(item))}</strong></a></p>'
            f'<p class="meta">{_e(availability.get(item["visibility"], ""))} · {_e(due_label(item["due_at"]))}'
            f' · <span>자동채점 배점 {_e(decimal_text(Decimal(str(item["max_score"]))))}점</span></p></div>')


def _target(ui, course, document):
    targets = ui.catalog.release_choices(course['course_key'], ids=[document['assignment_id']])
    return targets[0] if targets else None


def assignment_summary(ui, course, document):
    return _summary(ui, course, _target(ui, course, document))


def _picker(ui, course, query):
    base = ui._base(course) + '/rubrics/new'
    search = _value(query, 'q').strip()
    number = _value(query, 'page', '1')
    if not re.fullmatch('[1-9][0-9]{0,4}', number):
        raise ValueError('과제 목록 페이지를 확인하세요.')
    page = int(number)
    items = ui.catalog.release_choices(course['course_key'], search=search, page=page)
    body = (f'<form class="catalog-tools" method="get" action="{base}"><div>'
            f'<label for="q">과제명 검색</label><input type="search" id="q" name="q" value="{_e(search)}" maxlength="200"></div>'
            '<button type="submit">검색</button></form>')
    for item in items:
        url = base + '/' + quote(item['assignment_id'], safe='')
        body += (f'<div class="download-item">{_summary(ui, course, item)}'
                 f'<a class="ui-action" href="{url}" aria-label="평가 기준 작성 · {_e(_name(item))}">평가 기준 작성</a></div>')
    if not items:
        body += ('<p>검색 결과가 없습니다. 과제명을 확인하세요.</p>' if search else
                 '<p>선택할 과제가 없습니다. 과제 관리에서 과제를 등록해 주세요.</p>')
    body += '<div class="actions">'
    if search or page > 1:
        body += f'<a href="{base}">전체 과제</a>'
    for index, label in ((page-1, '이전 페이지'), (page+1, '다음 페이지')):
        if index >= 1 and (index < page or (items and items[0]['total'] > page * 20)):
            body += f'<a href="{base}?{_e(urlencode(dict(q=search, page=index)))}">{label}</a>'
    return body + '</div>'


def _json_editor(ui, course, session, raw, target='', recovered=False):
    address = ui._base(course) + '/rubrics/preview' + ('/' + target if target else '')
    hint = ('선택한 과제와 JSON에 지정한 과제가 같아야 합니다.' if target else
            '현재 분반에 등록된 과제의 기준만 불러옵니다. 검토 화면에서 연결 과제를 확인하세요.')
    return (f'<p>{hint} 기존 기준을 수정할 때는 version을 올리세요.</p>'
            '<p class="hint">autograde.rubric.v1 · UTF-8 32 KiB 이내. 학생 정보와 제출 코드는 넣지 마세요.</p>'
            + ui._form(address, session, document_field(raw, '루브릭 JSON (배점·수준별 기준)')
                       + _button('배점·수준 미리보기'), form_kind='rubric-recovered' if recovered else 'rubric'))


def editor(ui, course, session, target, query):
    catalog, base = ui.rubrics, ui._base(course)
    back = f'<div class="actions"><a href="{base}/rubrics">루브릭 목록</a><a href="{base}/assignments">과제 관리</a></div>'
    if not target:
        body = ('<p>평가할 과제를 선택하세요. 기존에 작성한 기준은 아래에서 JSON으로 가져올 수 있습니다.</p>'
                + _picker(ui, course, query) + '<details><summary>기존 루브릭 JSON 가져오기</summary>'
                + _json_editor(ui, course, session, '') + '</details>')
        return '평가할 과제 선택', notice(ui) + body + back
    item = catalog._assignment_for_authoring(course, target)
    fields, template = rubric_authoring.draft(catalog, course, item)
    html = notice(ui) + _summary(ui, course, item)
    url = f'{base}/rubrics/new/{_e(target)}'
    if fields and _value(query, 'mode') != 'json':
        html += rubric_authoring.render(ui, course, session, target, fields)
        html += f'<p><a href="{url}?mode=json">고급 설정 · JSON으로 작성</a></p>'
    else:
        if not template['rubric_id']:
            html += '<p class="notice warning">기본 기준 번호를 사용할 수 없습니다. JSON의 rubric_id에 새 식별자를 입력하세요.</p>'
        html += _json_editor(ui, course, session, json.dumps(template, ensure_ascii=False, indent=2), target)
        if fields:
            html += f'<p><a href="{url}">항목별 입력으로 돌아가기</a></p>'
    return '루브릭 기준 입력', html + f'<p><a href="{base}/rubrics/new">다른 과제 선택</a></p>' + back


def recover_editor(ui, course, session, route, form):
    _, stage, *rest = route.split('/')
    target = rest[0] if rest else ''
    raw = _value(form, 'document')
    body = notice(ui)
    if target:
        body += assignment_summary(ui, course, {'assignment_id': target})
    fields = None
    if target and form.get('guided') == 'yes':
        if stage == 'preview':
            fields = rubric_authoring.parse_fields(form)
        else:
            try:
                document = ui.rubrics.parse(course, raw)
                if document['assignment_id'] == target:
                    fields = rubric_authoring.project(document)
            except (PlatformConflict, ValueError):
                pass
    if fields and stage == 'register':
        latest = ui.rubrics.store.latest_version(course['course_key'], document['rubric_id'])
        if latest and latest['version'] >= fields['version']:
            if latest['document']['assignment_id'] != target or latest['version'] >= 100000:
                fields = None
                body += '<p>기존 기준을 이어 쓸 수 없습니다. JSON에서 새 rubric_id를 지정한 뒤 다시 검토하세요.</p>'
            else:
                fields['version'] = latest['version'] + 1
                url = detail_path(ui._base(course), latest)
                body += (f'<p>입력 내용을 유지하고 새 버전 {fields["version"]}을 제안합니다. '
                         f'<a href="{_e(url)}" target="_blank" rel="noopener">등록된 버전 {latest["version"]} 확인 (새 탭)</a> 후 '
                         '차이를 반영하고 다시 미리보기 하세요. 아직 등록되지 않았습니다.</p>')
    if fields:
        body += rubric_authoring.render(ui, course, session, target, fields, recovered=True)
    else:
        body += _json_editor(ui, course, session, raw, target, recovered=True)
    return '루브릭 기준 입력', body + f'<p><a href="{ui._base(course)}/rubrics">루브릭 목록</a></p>'


def _raw(ui, course, form, target):
    raw = _value(form, 'document')
    if target:
        document = ui.rubrics.parse(course, raw)
        if document['assignment_id'] != target:
            raise ValueError('선택한 과제와 JSON의 과제가 다릅니다. 현재 과제용 기준을 입력하거나 과제를 다시 선택하세요.')
    return raw


def criteria_view(catalog, course, document):
    body = ''
    bindings = bound_cases(document)
    if bindings:
        options = catalog.case_options(course, document['assignment_id'])
        missing = sum(key not in options for key in bindings)
        if missing:
            body += (f'<p class="notice warning">자동 검사 {missing}개를 현재 과제에 연결할 수 없습니다. '
                     '검사 번호와 결과 공개 방식을 확인하세요. 이 상태로 평가하면 총점이 확정되지 않습니다.</p>')
    body += (f'<h3>{_e(document["title"])}</h3><p>버전 {document["version"]} · '
            f'총 배점 {_e(document["scoring"]["maximum_points"])}점 · {len(document["criteria"])}개 항목</p>')
    for criterion in document['criteria']:
        body += f'<section><h3>{_e(criterion["title"])} · {_e(criterion["maximum_points"])}점</h3><p>{_e(criterion["description"])}</p>'
        manual = criterion['evaluator_kind'] == 'instructor'
        body += ('<p>교수자 코드 검토 · 파일/줄 근거와 판정 사유 필요</p>' if manual else
                 '<p>자동 검사 · 해당 제출의 공개된 검사 결과로 통과 개수를 계산합니다.</p>')
        body += '<ul>'
        for level in criterion['levels']:
            points = Decimal(criterion['maximum_points']) * Decimal(level['ratio'])
            name = {'not_met': '미충족', 'partial': '부분 충족', 'met': '충족'}.get(level['level_id'], level['level_id'])
            body += f'<li><strong>{_e(name)} · {_e(decimal_text(points))}점</strong> — {_e(level["description"])}</li>'
        body += '</ul>'
        if not manual:
            labels = {level['level_id']: level['description'] for level in criterion['levels']}
            body += '<p>연결 검사 · ' + ', '.join(_e(rubric_authoring.case_label(case))
                                                 for case in criterion['evidence']['case_ids']) + '</p><ul>'
            for count, level in sorted(criterion['rule']['level_by_count'].items(), key=lambda pair: int(pair[0])):
                body += f'<li>{count}개 통과 → {_e(labels[level])}</li>'
            body += '</ul><p>검사 누락·미실행·결과 비공개 시 총점은 미확정으로 남습니다.</p>'
        body += '</section>'
    return body


def request(ui, method, course, route, form, session):
    base, catalog = ui._base(course), ui.rubrics
    if not catalog:
        raise PlatformNotFound()
    read_only = bool(ui.principal and ui.principal.read_only)
    page_match = re.fullmatch(r'rubrics/page/([0-9]{1,5})', route)
    if method == 'GET' and (route == 'rubrics' or page_match):
        listing = catalog.store.list_versions(course['course_key'], page=int(page_match[1]) if page_match else 1)
        body = notice(ui)
        if course['status'] == 'archived':
            body += '<p>보관된 수업: 조회만 가능합니다.</p>'
        elif not read_only:
            body += f'<p><a class="button" href="{base}/rubrics/new">루브릭 등록</a></p>'
        body += f'<p>등록된 버전 {listing["count"]}개 · {listing["page"]}/{listing["pages"]} 페이지</p>'
        if not listing['items']:
            body += '<p>등록된 루브릭이 없습니다. 먼저 과제를 등록한 뒤 평가 기준을 준비하세요.</p>'
        keys = {row['document']['assignment_id'] for row in listing['items']}
        targets = {item['assignment_id']: item for item in ui.catalog.release_choices(course['course_key'], ids=keys)}
        for row in listing['items']:
            document = row['document']
            state = '로컬 CLI 승인 기록 있음 · 운영 승인 아님' if row['approved_at'] else '등록됨 · 미승인'
            if catalog.assessments and ui.principal and catalog.assessments.approval(row):
                state = '교수자 전용 웹 평가 사용 승인됨 · 학생 미공개'
            item = targets.get(document['assignment_id'])
            title = document['title'] + ' · v' + str(row['version'])
            name = (title + ' · ' + _name(item)) if item else title
            body += (f'<section><h3><a href="{detail_path(base, row)}" aria-label="{_e(name)}">{_e(title)}</a></h3>'
                     + _summary(ui, course, item)
                     + f'<p>{_e(state)} · 총 배점 {_e(document["scoring"]["maximum_points"])}점</p></section>')
        body += '<div class="actions">'
        for number, label in [(listing['page'] - 1, '이전'), (listing['page'] + 1, '다음')]:
            if 1 <= number <= listing['pages']:
                body += f'<a href="{base}/rubrics/page/{number}">{label}</a>'
        return '루브릭 관리', body + '</div>'
    new = re.fullmatch(r'rubrics/new(?:/([A-Za-z0-9_.-]{1,96}))?', route)
    if method == 'GET' and new:
        if read_only:
            return ui._redirect(base + '/rubrics')
        catalog._writable(course)
        return editor(ui, course, session, new[1], form)
    author = re.fullmatch(r'rubrics/(preview|register)(?:/([A-Za-z0-9_.-]{1,96}))?', route)
    target = author[2] if author else None
    suffix = '/' + target if target else ''
    if method == 'POST' and author and author[1] == 'preview':
        guided = target and form.get('guided') == 'yes'
        if guided:
            catalog._writable(course)
            item = catalog._assignment_for_authoring(course, target)
            data = rubric_authoring.parse_fields(form)
            if form.get('change'):
                rubric_authoring.resize(data, _value(form, 'change'))
                return '루브릭 기준 입력', (notice(ui) + _summary(ui, course, item)
                    + rubric_authoring.render(ui, course, session, target, data, recovered=True)
                    + f'<p><a href="{base}/rubrics">루브릭 목록</a></p>')
            raw = rubric_authoring.compose(catalog, course, target, data)
        else:
            raw = _raw(ui, course, form, target)
        document, ticket = catalog.preview(course, raw, session)
        body = notice(ui) + '<p>배점과 수준을 확인하고 아래 확인란에 체크한 뒤 등록하세요. 검토는 15분간 유효합니다.</p>'
        body += assignment_summary(ui, course, document) + criteria_view(catalog, course, document)
        raw = json.dumps(document, ensure_ascii=False, separators=(',', ':'))
        fields = (f'<input type="hidden" name="document" value="{_e(raw)}">'
                  f'<input type="hidden" name="ticket" value="{_e(ticket)}">' +
                  _checkbox('confirm', '점수에는 반영되지 않으며 이 버전의 기준은 덮어쓸 수 없음을 확인했습니다.') + _button('이 버전 등록'))
        if guided:
            fields += '<input type="hidden" name="guided" value="yes">'
        body += ui._form(base + '/rubrics/register' + suffix, session, fields)
        body += '<details><summary>기준 수정 후 다시 검토</summary>'
        body += (rubric_authoring.render(ui, course, session, target, data) if guided else
                 _json_editor(ui, course, session, json.dumps(document, ensure_ascii=False, indent=2), target or ''))
        body += f'</details><p><a href="{base}/rubrics">루브릭 목록</a></p>'
        return '루브릭 배점·수준 검토', body
    if method == 'POST' and author and author[1] == 'register':
        if _value(form, 'confirm') != 'yes':
            raise ValueError('배점과 버전 보존에 관한 확인란을 선택하세요.')
        from .rubric_catalog import WEB_ACTOR
        row = catalog.register(course, _raw(ui, course, form, target), _value(form, 'ticket'), session,
                               actor=ui.principal.user_id if ui.principal else WEB_ACTOR)
        return ui._redirect(detail_path(base, row))
    detail = re.fullmatch(r'rubrics/versions/([A-Za-z0-9][A-Za-z0-9_.-]{0,95})/([0-9]{1,6})', route)
    if method == 'GET' and detail:
        row = catalog.get(course['course_key'], detail[1], int(detail[2]))
        document = row['document']
        item = _target(ui, course, document)
        body = notice(ui) + _summary(ui, course, item) + '<p>등록된 버전은 읽기 전용입니다.</p>'
        if (item and item['visibility'] != 'deleted' and course['status'] != 'archived'
                and not read_only and rubric_authoring.project(document)):
            body += f'<a class="ui-action" href="{base}/rubrics/new/{quote(document["assignment_id"], safe="")}">최신 기준으로 새 버전 작성</a>'
        body += criteria_view(catalog, course, document)
        body += (f'<p>등록 시각 · {_time(row["registered_at"])}</p>'
                 f'<details><summary>등록 기록과 내용 해시</summary><p>등록 계정 <code>{_e(row["registered_by"])}</code></p>'
                 f'<p>내용 해시 <code>{_e(content_hash(document))}</code></p></details>')
        if not (catalog.assessments and ui.principal):
            body += '<p>로컬 CLI 승인 기록만 존재합니다. 서버 평가 승인·학생 공개와 무관합니다.</p>' if row['approved_at'] else '<p>미승인 · 서버 평가 및 학생 공개 미연결</p>'
        from .instructor_rubric_assessment import approval_controls
        if item and item['visibility'] != 'deleted':
            body += approval_controls(ui, course, row, session)
        elif catalog.assessments and catalog.assessments.approval(row) and ui.principal:
            body += f'<p><a href="{detail_path(base, row)}/submissions">기존 평가 이력 확인</a></p>'
        body += '<details><summary>버전 원본 JSON (복사 가능)</summary><pre>' + _e(json.dumps(document, ensure_ascii=False, indent=2)) + '</pre></details>'
        return '루브릭 버전 상세', body + f'<p><a href="{base}/rubrics">목록으로</a></p>'
    if catalog.assessments:
        from .instructor_rubric_assessment import request as assessment_request
        return assessment_request(ui, method, course, route, form, session)
    raise PlatformNotFound()
