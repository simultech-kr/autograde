"""Server-rendered rubric editor. Advanced JSON keeps the full engine contract."""
from decimal import Decimal
import json
import re

from .instructor_web import _e, _field, _value
from .rubric_catalog import MAX_DOCUMENT_BYTES, template_key
from .rubric_engine import ID, NUMBER, decimal_text


# Only one row expands to a checkbox list so a full form fits in 420 fields.
MAX_ROWS = 50
FIELDS = ('title', 'points', 'description', 'miss', 'partial', 'full')


def case_label(case_id):
    """Plain text only. Callers must escape the label when rendering HTML."""
    if re.fullmatch(r'case_[1-9][0-9]?', case_id):
        return '테스트 ' + case_id[5:]
    return {'compile': '컴파일', 'execution': '정상 실행', 'output': '출력 비교'}.get(case_id, case_id)


def _rule(count, partial):
    levels = {str(i): 'partial' if partial else 'not_met' for i in range(1, count)}
    levels.update({'0': 'not_met', str(count): 'met'})
    return dict(operator='passed_case_count', all_cases_must_have_valid_results=True, level_by_count=levels)


def empty_item():
    return dict.fromkeys(FIELDS, '') | {'miss': '요구사항 미충족', 'full': '요구사항 충족', 'cases': []}


def project(document):
    """Only reopen documents that this editor can represent without changing semantics."""
    rows = []
    if (document['rubric_id'] != template_key(document['assignment_id'])
            or document['scoring']['decimal_places_display'] != 2):
        return None
    for index, criterion in enumerate(document['criteria']):
        if criterion['criterion_id'] != f'criterion_{index + 1}':
            return None
        levels = criterion['levels']
        if [(l['level_id'], l['ratio']) for l in levels] not in (
                [('not_met', '0'), ('met', '1')],
                [('not_met', '0'), ('partial', '0.5'), ('met', '1')]):
            return None
        cases = []
        if criterion['evaluator_kind'] == 'deterministic':
            cases = list(criterion['evidence']['case_ids'])
            if ((len(cases) == 1 and len(levels) == 3)
                    or criterion['rule'] != _rule(len(cases), len(levels) == 3)):
                return None
        elif criterion['evaluator_kind'] != 'instructor' or criterion['evidence']['kind'] != 'source_review':
            return None
        rows.append(dict(title=criterion['title'], points=criterion['maximum_points'],
                         description=criterion['description'], miss=levels[0]['description'],
                         partial=levels[1]['description'] if len(levels) == 3 else '',
                         full=levels[-1]['description'], cases=cases))
    return dict(name=document['title'], maximum=document['scoring']['maximum_points'],
                version=document['version'], rows=rows)


def draft(catalog, course, assignment):
    template = json.loads(catalog.template(course, assignment['assignment_id']))
    previous = catalog.store.latest_version(course['course_key'], template['rubric_id'])
    if previous:
        document = previous['document']
        if document['assignment_id'] != assignment['assignment_id'] or document['version'] >= 100000:
            # Never copy an unrelated assignment's content or propose an invalid version.
            template['rubric_id'] = ''
            return None, template
        template = dict(document, version=document['version'] + 1)
        return project(template), template
    maximum = decimal_text(Decimal(str(assignment['max_score'])))
    if not 0 < Decimal(maximum) <= 10000 or not NUMBER.fullmatch(maximum):
        maximum = '100'
    return dict(name=template['title'], maximum=maximum, version=1,
                rows=[empty_item() | dict(points=maximum)]), template


def parse_fields(form):
    count = _value(form, 'row_count')
    if not re.fullmatch(r'[1-9][0-9]?', count) or int(count) > MAX_ROWS:
        raise ValueError('평가 항목은 1~50개로 구성하세요.')
    version = _value(form, 'version')
    if not re.fullmatch(r'[1-9][0-9]{0,5}', version) or int(version) > 100000:
        raise ValueError('버전 번호를 확인하세요.')
    active = _value(form, 'case_row')
    if active and (not re.fullmatch(r'0|[1-9][0-9]?', active) or int(active) >= int(count)):
        raise ValueError('검사를 선택할 항목을 확인하세요.')
    # Never silently turn a submitted checkbox group into a manual review.
    checks = {key for key in form if '_check_' in key}
    if checks and (not active or not checks.issubset({f'c{active}_check_{j}' for j in range(50)})):
        raise ValueError('선택한 검사와 평가 항목이 일치하지 않습니다.')
    rows = []
    for i in range(int(count)):
        item = {field: _value(form, f'c{i}_{field}') for field in FIELDS}
        selected = _value(form, f'c{i}_cases')
        if active == str(i):
            if selected:
                raise ValueError('검사를 중복으로 선택할 수 없습니다.')
            cases = [_value(form, f'c{i}_check_{j}') for j in range(50) if f'c{i}_check_{j}' in checks]
        else:
            cases = selected.split(',') if selected else []
        if len(cases) > 50 or len(cases) != len(set(cases)) or any(not ID.fullmatch(c) for c in cases):
            raise ValueError(f'{i + 1}번 항목의 검사 목록을 확인하세요.')
        rows.append(item | dict(cases=cases))
    return dict(name=_value(form, 'name'), maximum=_value(form, 'maximum'), version=int(version),
                rows=rows, case_row=int(active) if active else None)


def _check_selection(data):
    active = data.get('case_row')
    if active is not None and not data['rows'][active]['cases']:
        raise ValueError(f'{active + 1}번 항목에서 검사를 선택하거나 교수자 코드 검토로 변경하세요.')


def resize(data, change):
    rows = data['rows']
    active = data.get('case_row')
    if active is not None and change == f'manual_{active}':
        rows[active]['cases'] = []
        data['case_row'] = None
        return
    if active is None or change != f'remove_{active}':
        _check_selection(data)
    data['case_row'] = None
    if change == 'add' and len(rows) < MAX_ROWS:
        rows.append(empty_item())
    elif re.fullmatch('remove_[0-9]{1,2}', change) and len(rows) > 1 and int(change[7:]) < len(rows):
        rows.pop(int(change[7:]))
    elif re.fullmatch('cases_[0-9]{1,2}', change) and int(change[6:]) < len(rows):
        data['case_row'] = int(change[6:])
    elif active is not None and change == f'finish_cases_{active}':
        return
    else:
        raise ValueError('변경할 항목과 항목 수를 확인하세요.')


def _points(value, label, upper):
    value = value.strip()
    if not NUMBER.fullmatch(value) or not 0 < Decimal(value) <= upper:
        raise ValueError(f'{label}은 0보다 크고 {upper} 이하인 숫자로 입력하세요. 소수 여섯 자리까지 가능합니다.')
    return Decimal(value)


def _text(value, label, limit=4000):
    if not value.strip() or len(value.strip()) > limit:
        raise ValueError(f'{label} 내용을 1~{limit}자로 입력하세요.')
    return value.strip()


def compose(catalog, course, target, data):
    _check_selection(data)
    document = json.loads(catalog.template(course, target))
    sample, = document['criteria']
    document.update(title=_text(data['name'], '기준 이름', 200), version=data['version'], criteria=[])
    maximum = _points(data['maximum'], '총 배점', 500000)
    document['scoring']['maximum_points'] = decimal_text(maximum)
    options = set(catalog.case_options(course, target)) if any(row['cases'] for row in data['rows']) else set()
    total = Decimal(0)
    for i, item in enumerate(data['rows'], 1):
        points = _points(item['points'], f'{i}번 배점', 10000)
        total += points
        levels = [dict(level_id='not_met', ratio='0', description=_text(item['miss'], f'{i}번 미충족'))]
        if item['partial'].strip():
            levels.append(dict(level_id='partial', ratio='0.5', description=_text(item['partial'], f'{i}번 부분 충족')))
        levels.append(dict(level_id='met', ratio='1', description=_text(item['full'], f'{i}번 충족')))
        criterion = dict(sample, criterion_id=f'criterion_{i}', levels=levels,
            title=_text(item['title'], f'{i}번 항목 이름', 200), description=_text(item['description'], f'{i}번 판정 기준'),
            maximum_points=decimal_text(points))
        if cases := item['cases']:
            if not options.issuperset(cases):
                raise ValueError(f'{i}번 항목에 이 과제에서 사용할 수 없는 검사가 있습니다. 평가 방식을 다시 선택하세요.')
            if len(cases) == 1 and len(levels) == 3:
                raise ValueError(f'{i}번 항목에서 부분 충족을 비우거나 검사를 두 개 이상 선택하세요.')
            criterion.pop('review_reason_required')
            criterion.update(evaluator_kind='deterministic', evidence=dict(kind='test_case_results', case_ids=cases),
                             rule=_rule(len(cases), len(levels) == 3), infrastructure_failure='blocked_not_zero')
        document['criteria'].append(criterion)
    if total != maximum:
        raise ValueError(f'배점 합계 {decimal_text(total)}점과 총 배점 {decimal_text(maximum)}점이 다릅니다. 항목별 배점을 확인하세요.')
    raw = json.dumps(document, separators=(',', ':'), ensure_ascii=False)
    if len(raw.encode()) > MAX_DOCUMENT_BYTES:
        raise ValueError('작성한 기준이 32 KiB를 넘습니다. 항목 수나 설명을 줄인 뒤 다시 확인하세요.')
    return raw


def _case_controls(action, i, options, selected, editing):
    """Keep IDs in the form. An unavailable selection must not acquire a new meaning on resubmit."""
    if not options and not selected and not editing:
        return ''

    def button(change, label):
        return (f'<button type="submit" class="secondary" name="change" value="{change}_{i}" '
                f'formaction="{_e(action)}#criterion-{i+1}" formnovalidate>{label}</button>')

    missing = not set(selected).issubset(options)
    if editing and not missing:
        body = (f'<input type="hidden" name="case_row" value="{i}">'
                f'<p id="checks-{i}"><strong>자동 평가에 사용할 검사 선택</strong></p>'
                f'<div class="rubric-levels" role="group" aria-labelledby="checks-{i}">')
        for j, case in enumerate(options):
            name = f'c{i}_check_{j}'
            checked = ' checked' if case in selected else ''
            body += (f'<label><input type="checkbox" name="{name}" id="{name}" value="{_e(case)}"{checked}> '
                     f'{_e(case_label(case))}</label>')
        return (body + '</div><div class="actions">' + button('finish_cases', '선택 적용')
                + button('manual', '교수자 코드 검토로 변경') + '</div>')

    name = f'c{i}_cases'
    body = (f'<div class="catalog-tools"><div><label for="{name}">평가 방식</label>'
            f'<select id="{name}" name="{name}" aria-label="{i+1}번 평가 방식">')
    choices = [([], '교수자 코드 검토')]
    if len(options) > 1:
        choices.append((options, f'자동 평가 · 전체 검사 {len(options)}개'))
    choices.extend(([case], '자동 평가 · ' + case_label(case)) for case in options)
    if selected and selected != options and (missing or len(selected) > 1):
        label = '사용할 수 없는 검사 포함' if missing else f'자동 평가 · 선택한 검사 {len(selected)}개'
        choices.append((selected, label))
    for cases, label in choices:
        current = ' selected' if cases == selected else ''
        body += f'<option value="{_e(",".join(cases))}"{current}>{_e(label)}</option>'
    body += '</select></div>'
    if not missing and len(options) > 2:
        body += button('cases', '여러 검사 직접 선택')
    body += '</div>'
    if missing:
        body += '<p class="notice warning">기존 검사를 확인할 수 없습니다. 평가 방식을 다시 선택하세요.</p>'
    if missing or (len(selected) > 1 and selected != options):
        body += '<p class="hint">기존 검사 조합 · ' + ', '.join(_e(case_label(case)) for case in selected) + '</p>'
    return body


def render(ui, course, session, target, data, *, recovered=False):
    action = ui._base(course) + '/rubrics/preview/' + target
    rows = data['rows']
    options = ui.rubrics.case_options(course, target)
    fields = ('<button type="submit" hidden>배점·수준 미리보기</button>'
              f'<input type="hidden" name="row_count" value="{len(rows)}">'
              f'<input type="hidden" name="version" value="{data["version"]}">'
              '<input type="hidden" name="guided" value="yes">'
              f'<h3>평가 기준 · 버전 {data["version"]}</h3>'
              '<div class="rubric-pair"><div>' +
              _field('name', '기준 이름', data['name'], required=True, extra='maxlength="200"') + '</div><div>' +
              _field('maximum', '총 배점', data['maximum'], required=True, extra='inputmode="decimal"') + '</div></div>'
              '<p class="hint">각 항목에 판정 기준을 적으세요. 부분 충족을 비워 두면 0점과 만점 중에서 선택합니다.</p>')
    if options:
        fields += ('<p class="hint">자동 평가는 선택한 검사를 모두 통과하면 만점입니다. '
                   '검사가 두 개 이상이고 부분 충족을 입력하면 일부 통과 시 50%를 줍니다. '
                   '그 밖의 미충족은 0점입니다. 확인할 수 없는 결과가 있으면 판정을 보류합니다.</p>')
    else:
        fields += '<p class="hint">연결 가능한 자동 검사가 없습니다. 교수자가 제출 코드를 검토해 평가합니다.</p>'
    for i, item in enumerate(rows):
        def field(key, label, extra='', *, required=True):
            name = f'c{i}_{key}'
            return '<div>' + _field(name, label, item[key], required=required,
                        extra=f'aria-label="{i+1}번 {label}" ' + extra) + '</div>'

        def memo(key, label, required=True):
            name = f'c{i}_{key}'
            return (f'<div><label for="{name}">{label}</label>'
                    f'<textarea id="{name}" name="{name}" aria-label="{i+1}번 {label}" rows="2" maxlength="4000" '
                    f'{"required" if required else ""}>\n{_e(item[key])}</textarea></div>')

        fields += (f'<fieldset id="criterion-{i+1}"><legend>평가 항목 {i+1}</legend><div class="rubric-pair">'
                   + field('title', '항목 이름', 'maxlength="200"') + field('points', '배점', 'inputmode="decimal"')
                   + '</div>' + _case_controls(action, i, options, item['cases'], data.get('case_row') == i)
                   + memo('description', '판정 기준') + '<div class="rubric-levels">'
                   + memo('miss', '미충족 · 0%') + memo('partial', '부분 충족 · 50% (선택)', False)
                   + memo('full', '충족 · 100%') + '</div>')
        if len(rows) > 1:
            fields += (f'<button type="submit" class="secondary" name="change" value="remove_{i}" '
                       f'formnovalidate>{i+1}번 항목 삭제</button>')
        fields += '</fieldset>'
    fields += '<p data-rubric-total role="status"></p><div class="actions">'
    if len(rows) < MAX_ROWS:
        fields += (f'<button type="submit" class="secondary" name="change" value="add" '
                   f'formaction="{_e(action)}#criterion-{len(rows)+1}" formnovalidate>항목 추가</button>')
    fields += '<button type="submit">배점·수준 미리보기</button></div>'
    return ui._form(action, session, fields, form_kind='rubric-recovered' if recovered else 'rubric')
