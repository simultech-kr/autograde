"""Instructor-only selection and optional weekly scheduling, including without JavaScript."""
from datetime import datetime
from html import escape

from . import python_semester
from .instructor_assignment_catalog import assignment_catalog_context, assignment_context_url
from .platform_state import PlatformAccessDenied, PlatformConflict


_FIELDS = {"lesson_" + name[:2]: name for name in python_semester.STEPS}
_BASE = {"csrf", "creation_key", "q", "visibility", "page", "term_start", "term_due"}


def _date(name, label, value, *, required=False):
    return (f'<div><label for="term-{name}">{label}</label>'
            f'<input type="datetime-local" name="{name}" id="term-{name}" step="60" '
            f'aria-describedby="term-{name}-time" value="{escape(value or "")}"'
            + (' required' if required else '') + '>'
            f'<span id="term-{name}-time" data-term-time></span></div>')


def _first_week(values):
    return ('<div class="term-week"><h4>첫 주 일정 <small>선택 · 한국 시간</small></h4>'
            '<p>선택한 실습을 번호순으로 매주 하나씩 배치합니다. 날짜를 입력하면 저장 전에 일정을 조정할 수 있습니다. '
            '나중에 정하려면 두 칸을 비워 두세요.</p>'
            '<div class="term-dates">'
            + _date("term_start", "첫 수령 시작", values.get("term_start"))
            + _date("term_due", "첫 제출 마감", values.get("term_due")) + '</div></div>')


def picker(web, course, session, fields, *, previous=None):
    options = python_semester.choices(web.assignments, course["course_key"])
    rows = []
    for item in options:
        name = item["name"]
        number = name[:2]
        field = "lesson_" + number
        used = item["used"]
        checked = (previous or {}).get(field) == name and not used
        rows.append(
            f'<label class="term-option"><input type="checkbox" name="{field}" value="{name}"'
            + (' disabled' if used else ' checked' if checked else '')
            + f'><span><span class="term-topic">{number} · {escape(item["topic"])}'
            + (' · 이미 등록' if used else '')
            + f'</span><strong>{escape(item["title"])}</strong></span></label>')
    available = sum(not row["used"] for row in options)
    controls = (
        '<div class="term-actions"><button type="button" class="secondary" data-term-all hidden>전체 선택</button>'
        '<span data-term-count aria-live="polite"></span>'
        '<button type="submit">선택 실습으로 초안 만들기</button></div>'
        if available else '<p>실습 10개가 이미 등록되어 있습니다.</p>')
    base = web._base(course)
    if available < len(options):
        controls += (f'<p><a class="button secondary" href="{escape(base)}/assignments">과제 관리 열기</a> '
                     '이미 등록한 실습의 검증·공개 상태를 확인하세요.</p>')
    note = ('<p>수업 시작 때 열린 기본 예제와 별도로 새 초안을 만듭니다. '
            '기본 예제의 학생과 점수는 복사하지 않습니다.</p>' if web.assignments.demo_sample_id else '')
    contents = (fields + note + '<p>실습마다 공개 연습 2개와 비공개 테스트 3개가 있습니다. 각 100점입니다. '
                '저장한 초안은 검증 후 직접 공개할 때까지 학생에게 보이지 않습니다.</p>'
                '<div class="term-grid">' + ''.join(rows) + '</div>'
                + (_first_week(previous or {}) if available else '') + controls)
    return ('<details data-term-picker id="semester-lessons"' + (' open' if previous else '') + '>'
            '<summary>학기 실습 구성 · Python 10회</summary>' +
            web._form(base + '/assignments/semester', session, contents, form_kind='semester') + '</details>')


def _hidden(fields):
    return ''.join(f'<input type="hidden" name="{name}" value="{escape(value)}">'
                   for name, value in fields.items())


def _selected(form):
    names = [name for key, name in _FIELDS.items() if form.get(key) == name]
    allowed = _BASE | _FIELDS.keys()
    if form.get("term_stage") == "review":
        allowed |= {"term_stage", "term_return"}
        allowed |= {prefix + name[:2] for name in names for prefix in ("start_", "due_")}
    if set(form) - allowed or any(key in form and form[key] != value for key, value in _FIELDS.items()):
        raise ValueError("학기 실습 목록에서 문제를 다시 선택하세요.")
    if not names:
        raise ValueError("학기 실습을 한 개 이상 선택하세요.")
    return names


def _edits(form, names):
    return {name: (form.get("start_" + name[:2], ""), form.get("due_" + name[:2], "")) for name in names}


def _review(web, course, session, form, schedule):
    materials = python_semester.bank()
    fields = {key: form.get(key, "") for key in ("creation_key", "term_start", "term_due")}
    fields.update(assignment_catalog_context(form))
    fields.update({"lesson_" + name[:2]: name for name in schedule})
    rows = []
    for name, (start, due) in schedule.items():
        n = name[:2]
        title = materials[name]["README.md"].splitlines()[0].removeprefix("# ")
        rows.append(
            f'<fieldset class="term-row" data-term-row="{n}"><legend>{n} · {escape(title)}</legend>'
            f'<noscript><p data-term-original>입력한 일정 · {escape(start.replace("T", " "))} ~ '
            f'{escape(due.replace("T", " "))} KST</p></noscript>'
            '<div class="term-dates">' + _date("start_" + n, "수령 시작", start, required=True)
            + _date("due_" + n, "제출 마감", due, required=True) + '</div>'
            '<div class="term-move" hidden>'
            f'<button class="secondary" type="button" data-weeks="1" aria-label="{n}회부터 한 주 미루기">한 주 미루기</button>'
            f'<button class="secondary" type="button" data-weeks="-1" aria-label="{n}회부터 한 주 앞당기기">한 주 앞당기기</button>'
            '</div></fieldset>')
    size = len(schedule)
    body = (_hidden(fields) + '<input type="hidden" name="term_stage" value="review">'
            + ''.join(rows) + '<p data-term-notice role="status"></p>'
            '<div class="actions"><button type="submit" data-term-confirm>'
            f'일정과 함께 초안 {size}개 만들기</button>'
            '<button type="submit" name="term_return" value="yes" formnovalidate class="secondary">'
            '실습 다시 선택</button></div>')
    return '실습 일정 확인', (
        f'<section data-term-schedule><h3>실습 {size}개 · 한국 시간 (KST)</h3>'
        '<p>아직 저장되지 않았습니다. '
        '<span data-term-tip hidden>휴강이 있으면 해당 실습의 ‘한 주 미루기’로 이후 실습까지 옮기세요. </span>'
        '각 날짜를 직접 변경할 수 있습니다. 실습을 다시 선택하면 첫 주부터 일정을 다시 계산합니다.</p>'
        '<p class="notice">수령 시작 시각이 지나도 비공개 초안은 열리지 않습니다. '
        '실습마다 검증한 뒤 직접 공개하세요.</p>'
        + web._form(web._base(course) + '/assignments/semester', session, body, form_kind='semester-review')
        + '</section>')


def recover(web, course, session, fields, form):
    if form.get("term_stage") == "validate":
        return _validation_review(web, course, form, session)
    if form.get("term_stage") == "review":
        try:
            names = _selected(form)
            web.assignments._validate_creation_key(form.get("creation_key"))
        except ValueError:
            pass
        else:
            used = {row["name"] for row in python_semester.choices(web.assignments, course["course_key"])
                    if row["used"]}
            if not used.intersection(names):
                return _review(web, course, session, form, _edits(form, names))
    return '학기 실습 구성', picker(web, course, session, fields, previous=form)


def create(web, course, form, session):
    if (web.principal and web.principal.read_only) or course["status"] == "archived":
        raise PlatformAccessDenied()
    if not web.assignments.python_enabled:
        raise ValueError(web._disabled_language_message('python'))
    if form.get("term_stage") == "validate":
        keys = {"check_" + name[:2]: name for name in python_semester.STEPS}
        if set(form) - (keys.keys() | {"csrf", "term_stage", "trusted_code", "q", "visibility", "page"}):
            raise ValueError("검증할 실습을 다시 확인하세요.")
        selected = {name: form[key] for key, name in keys.items() if key in form}
        python_semester.queue_validations(web.assignments, course["course_key"], selected,
                                          confirmed=form.get("trusted_code") == "yes")
        return web._redirect(assignment_context_url(web._base(course) + '/assignments/semester', form))
    names = _selected(form)
    web.assignments._course(course["course_key"])
    web.assignments._validate_creation_key(form.get("creation_key"))
    schedule = None
    if form.get("term_stage") == "review":
        if "term_return" in form:
            if form["term_return"] != "yes":
                raise ValueError("실습과 일정을 다시 확인하세요.")
            fields = _hidden({"creation_key": form["creation_key"], **assignment_catalog_context(form)})
            return '학기 실습 구성', picker(web, course, session, fields, previous=form)
        schedule = _edits(form, names)
    elif form.get("term_start") or form.get("term_due"):
        schedule = python_semester.weekly_plan(names, form.get("term_start"), form.get("term_due"))
        return _review(web, course, session, form, schedule)
    token = python_semester.create(web.assignments, course["course_key"], form["creation_key"],
                                   names, schedule=schedule)
    url = assignment_context_url(web._base(course) + '/assignments/semester', form)
    return web._redirect(url + ('&' if '?' in url else '?') + 'plan=' + token)


def result(web, course, form, session):
    if (web.principal and web.principal.read_only) or course["status"] == "archived":
        raise PlatformAccessDenied()
    base = web._base(course)
    if form.get("checks") == "review" and web.assignments.python_enabled:
        return _validation_review(web, course, form, session)
    if "plan" not in form:
        return _overview(web, course, form)
    rows = python_semester.receipt(web.assignments, course["course_key"], form.get("plan"), with_dates=True)
    if not rows:
        raise PlatformConflict("이 수업에서 확인할 수 있는 실습이 없습니다. 과제 관리에서 목록을 확인하세요.")
    links = []
    for item in rows:
        url = assignment_context_url(base + '/drafts/' + item["draft_id"],
                                     {'visibility': 'draft', **assignment_catalog_context(form)})
        status = '등록본 보기' if item['published'] else '초안 열기'
        dates = ''
        if item["opens_at"] or item["due_at"]:
            first, last = _time(item["opens_at"]), _time(item["due_at"])
            dates = f'<small>수령 {first or "공개 즉시"}<br>마감 {last or "없음"} · KST</small>'
        links.append(f'<a href="{escape(url)}"><span>{item["number"]} · {escape(item["title"])}</span>'
                     f'<strong>{status} →</strong>{dates}</a>')
    body = (f'<section data-term-result><h3>선택한 실습 {len(rows)}개</h3>'
            '<p>초안은 학생에게 보이지 않습니다. 각 과제에서 일정과 채점 기준을 확인하고 '
            '정답·오답 검증을 마친 뒤 공개하세요.</p>'
            '<div class="term-grid">' + ''.join(links) + '</div></section>'
            f'<div class="actions"><a class="button" href="{escape(assignment_context_url(base + "/assignments/semester", form))}">학기 일정 전체 보기</a>'
            f'<a class="button secondary" href="{base}/assignments?visibility=draft">비공개 초안 목록</a></div>')
    return '학기 실습 구성', body


def _step(item, now):
    if item["visibility"] != "draft":
        return {"scheduled": "수령 예정", "open": "진행 중", "closed": "마감",
                "hidden": "숨김", "inactive": "보관"}[item["visibility"]]
    if item["due_at"] and item["due_at"] <= now:
        if item["checked_revision"] == item["revision"] and item["check_status"] in {"failed", "interrupted"}:
            issue = "검증 실패" if item["check_status"] == "failed" else "검증 중단"
            return issue + " · 마감 수정 필요"
        return "마감 수정 필요"
    if not item["check_status"]:
        return "검증 전"
    if item["revision"] != item["checked_revision"] or item["stale"]:
        return "재검증 필요"
    return {"queued": "검증 대기", "running": "검증 중", "failed": "검증 실패",
            "succeeded": "검증 통과", "interrupted": "검증 중단"}.get(item["check_status"], "검증 기록 확인")


def _time(stamp):
    return datetime.fromisoformat(stamp).astimezone(python_semester.KST).strftime("%Y-%m-%d %H:%M") if stamp else ""


def _validation_review(web, course, form, session):
    path = web._base(course) + '/assignments/semester'
    cancel = f'<a class="button secondary" href="{escape(assignment_context_url(path, form))}">학기 일정으로 돌아가기</a>'
    options = python_semester.validation_options(web.assignments, course["course_key"])
    title = '기본 실습 일괄 검증'
    intro = ('<p>기본 실습 중 검증이 필요한 원본 초안만 표시합니다. 직접 수정한 실습과 새 버전은 '
             '각 초안을 열어 검증하세요. 이미 대기 중이거나 마감된 실습은 제외합니다.</p>')
    if not options:
        return title, '<section data-term-checks><h3>일괄 검증할 초안이 없습니다</h3>' + intro + cancel + '</section>'
    materials = python_semester.bank()
    rows = []
    for option in options:
        name = option['name']
        number, material = name[:2], materials[name]
        key = 'check_' + number
        marked = ' checked' if form.get(key) == option["token"] else ''
        sources = ''.join(f'<strong>{label}</strong><pre>{escape(material[role + ".py"])}</pre>'
                          for role, label in (("starter", "학생용 시작 코드"), ("solution", "정답"), ("negative", "예시 오답")))
        rows.append(
            f'<div class="term-check"><label><input type="checkbox" name="{key}" value="{option["token"]}"{marked}>'
            f'<span><strong>{number}회 · {escape(option["title"])}</strong><small>'
            f'테스트 {option["tests"]}개 · 정답 100점 · 오답 {option["negative_score"]:g}점</small></span></label>'
            f'<details><summary>{number}회 코드 확인</summary>{sources}</details></div>')
    fields = _hidden({"term_stage": "validate", **assignment_catalog_context(form)})
    choices = (f'<div class="term-actions"><button type="button" class="secondary" data-check-all hidden>전체 선택</button>'
               f'<span role="status" data-check-count>선택 가능 {len(options)}개</span></div>')
    footer = ('<label class="term-confirm"><input type="checkbox" name="trusted_code" value="yes" required>'
              '선택한 실습의 정답·오답 코드와 예상 점수를 확인했습니다.</label>'
              '<p>서버에서 검증한 뒤에도 비공개로 유지됩니다. 결과를 확인하고 회차별로 공개하세요.</p>'
              '<div class="actions"><button type="submit">선택 실습 검증 시작</button>' + cancel + '</div>')
    return title, ('<section data-term-checks><h3>검증할 실습 선택</h3>' + intro
                   + '<p class="notice">교수자 전용 코드가 포함되어 있습니다. 학생과 공유하기 전에 화면 공유를 멈추세요.</p>'
                   + web._form(path, session, fields + choices + ''.join(rows) + footer, form_kind="semester-checks")
                   + '</section>')


def _batch_candidate(item, now):
    # The review page separately verifies the complete original archives.
    return (item["visibility"] == "draft" and not item["replacement"] and item["revision"] == 1
            and (not item["due_at"] or item["due_at"] > now)
            and (item["check_status"] in {None, "failed", "interrupted"} or item["stale"]))


def _check_guidance(items, now):
    """Use the same recovery instructions on initial load, manual refresh and live updates."""
    counts = {"failed": 0, "interrupted": 0}
    expired = 0
    retry_batch = retry_individual = False
    for item in items:
        if item["visibility"] != "draft":
            continue
        status = item["check_status"]
        current = item["revision"] == item["checked_revision"]
        if current and status in counts:
            counts[status] += 1
        if item["due_at"] and item["due_at"] <= now:
            expired += 1
        elif status in counts or item["stale"] or (status and not current):
            if _batch_candidate(item, now):
                retry_batch = True
            else:
                retry_individual = True
    notes = []
    issues = [f"{label} {counts[key]}개" for key, label in (("failed", "검증 실패"), ("interrupted", "검증 중단"))
              if counts[key]]
    if issues:
        notes.append(" · ".join(issues) + ". 해당 회차를 열어 원인을 확인하세요.")
    if expired:
        notes.append(f"마감이 지난 초안 {expired}개는 일정을 수정한 뒤 개별 검증하세요.")
    if retry_batch:
        notes.append("기본 실습 일괄 검증에서 다시 검증할 회차를 선택하세요.")
    if retry_individual:
        notes.append("수정한 초안과 새 버전은 해당 회차에서 다시 검증하세요.")
    return " ".join(notes)


def _overview(web, course, form):
    if not web.assignments.python_enabled:
        raise PlatformAccessDenied()
    base = web._base(course)
    now, rows = web.catalog.semester(course["course_key"], web.assignments)
    items = sorted((r for r in rows if r["lesson"] in python_semester.STEPS),
                   key=lambda r: (r["lesson"], r["visibility"] == "draft", r["updated_at"], r["draft_id"]))
    private = sum(r["visibility"] == "draft" for r in items)
    checking = sum(r["visibility"] == "draft" and r["check_status"] in {"queued", "running"}
                   and r["revision"] == r["checked_revision"] for r in items)
    groups = {}
    for item in items:
        n = item["lesson"][:2]
        draft = item["visibility"] == "draft"
        target = base + ("/drafts/" + item["draft_id"] if draft else "/assignments/" + item["assignment_id"])
        opens = _time(item["opens_at"]) or "공개 즉시"
        due = _time(item["due_at"]) or "없음"
        revision = ' · 새 버전' if item["replacement"] else ''
        groups.setdefault(n, []).append(
            f'<a href="{escape(assignment_context_url(target, form))}" data-term-revision="{item["revision"]}">'
            f'<span class="term-title"><small>{n}회 · {python_semester.STEPS[item["lesson"]]}{revision}</small>'
            f'<strong>{escape(item["title"])}</strong></span>'
            f'<span class="term-limits">수령 {opens}<br>마감 {due}</span>'
            f'<span class="term-state">{"초안 · " if draft else ""}{_step(item, now)} →</span></a>')
    cards = [f'<li data-term-lesson="{num}" id="term-{num}">' + ''.join(links) + '</li>'
             for num, links in groups.items()]
    add = assignment_context_url(base + '/assignments/new', form) + '#semester-lessons'
    schedule = assignment_context_url(base + '/assignments/semester', form)
    actions = []
    if len(groups) < len(python_semester.STEPS):
        actions.append(f'<a class="button" href="{escape(add)}">실습 선택하기</a>')
    available = any(_batch_candidate(item, now) for item in items)
    if available or checking:
        review = schedule + ('&' if '?' in schedule else '?') + 'checks=review'
        state = "data-check-review" if available else "hidden"
        actions.append(f'<a class="button" data-term-review-link {state} href="{escape(review)}">기본 실습 일괄 검증</a>')
    if private:
        actions.append(f'<a class="button secondary" href="{escape(schedule)}">검증 상태 새로고침</a>')
    notice = ('<p class="notice warning">수업이 준비 중입니다. 운영 상태로 전환하기 전에는 학생이 수령할 수 없습니다.</p>'
              if course["status"] != "active" else '')
    contents = ('<ol>' + ''.join(cards) + '</ol>' if cards else
                '<p>아직 학기 실습으로 만든 초안이 없습니다. 실습을 선택하고 첫 주 일정을 입력해 보세요.</p>')
    return 'Python 학기 일정', (
        f'<section data-term-overview data-checking="{checking}"><h3>실습 {len(groups)}개 · 비공개 초안 {private}개</h3>'
        f'<p>학기 실습 구성에서 만든 과제만 표시합니다. 개별 등록 과제는 과제 관리에서 확인하세요.</p>'
        f'<p class="meta">한국 시간 · {_time(now)} 기준</p>{notice}'
        f'<div class="actions">{"".join(actions)}</div>'
        f'<p class="meta" data-term-progress role="status">{escape(_check_guidance(items, now))}</p>'
        f'{contents}</section>')
