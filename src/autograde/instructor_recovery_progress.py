"""Read-only, course-scoped view of one recovery request and its original submissions."""
from collections import Counter
from html import escape
from urllib.parse import quote

from .grading_recovery import recent_recoveries, recovery_progress
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .platform_service import PlatformResponse
from .submission_review import _time

STATES = {
    "waiting": ("채점 대기", "info"),
    "running": ("채점 중", "info"),
    "published": ("공개 완료", "success"),
    "held": ("공개 대기", "warning"),
    "interrupted": ("다시 중단", "error"),
    "superseded": ("후속 복구 요청", "neutral"),
    "attention": ("확인 필요", "error"),
}


def recent(state, key, url):
    items = recent_recoveries(state, key)
    if not items:
        return ""
    links = "".join(
        f'<a class="ui-action" href="{url}/requests/{item["token"]}">'
        f'{_time(item["requested_at"])} · {item["count"]}건</a>'
        for item in items)
    return ('<section class="recovery-history" aria-label="최근 복구 요청">'
            '<h3>최근 복구 요청</h3><p>요청 시각을 선택하면 해당 접수의 처리 결과를 볼 수 있습니다.</p>'
            f'<div class="actions">{links}</div></section>')


def snapshot(token, rows):
    """The polling response uses the original, verified order. No identities or answer data."""
    counts = Counter(row["state"] for row in rows)
    pending = counts["waiting"] + counts["running"]
    issues = counts["interrupted"] + counts["attention"]
    done = counts["held"] + counts["published"]
    other = counts["superseded"]
    if issues:
        hint = "다시 중단되거나 확인이 필요한 접수가 있습니다. 답안과 이전 작업 종료 여부를 개별 확인하세요."
    elif pending:
        hint = "원래 접수로 채점을 진행합니다. 학생에게 같은 답안을 다시 받지 마세요."
    elif other:
        hint = "다시 복구를 요청한 접수는 최신 요청이나 개별 답안에서 결과를 확인하세요."
    elif counts["held"]:
        hint = "채점이 끝났습니다. 공개 대기 중인 답안은 과제의 공개 방식과 공개 시각을 확인하세요."
    else:
        hint = "모든 접수의 채점과 결과 공개가 끝났습니다."
    return dict(token=token, hint=hint, pending=pending,
                metrics={"pending": pending, "published": counts["published"], "held": counts["held"],
                         "attention": issues, "superseded": other},
                completed=done, rows=[dict(label=STATES[r["state"]][0], tone=STATES[r["state"]][1],
                                           newer=bool(r["has_newer"])) for r in rows])


def render(ui, course, token, *, status):
    data = recovery_progress(ui.assignments.state, course["course_key"], token)
    rows = data["rows"]
    view = snapshot(token, rows)
    if status:
        return PlatformResponse(200, view)
    base = ui._base(course) + "/submissions"
    url = f"{base}/interrupted/requests/{token}"
    count = len(rows)
    labels = (("pending", "대기·채점 중"), ("published", "공개 완료"), ("held", "공개 대기"),
              ("attention", "확인 필요"), ("superseded", "후속 요청"))
    metrics = "".join(f'<div><dt>{label}</dt><dd data-metric="{name}">{view["metrics"][name]}</dd></div>'
                      for name, label in labels)
    body = (
        f'<section class="recovery" data-recovery-progress="{token}" data-pending="{view["pending"]}" '
        f'aria-label="요청한 접수 {count}건">'
        f'<div class="recovery-bar"><div><h3>복구 요청 {count}건</h3>'
        f'<p class="hint">요청 {_time(data["requested_at"])}</p></div>'
        f'<a class="ui-action" href="{url}">상태 새로고침</a></div>'
        '<div role="status" aria-live="polite" aria-atomic="true">'
        f'<p><strong data-recovery-done>{view["completed"]} / {count}건 채점 완료</strong></p>'
        f'<progress aria-label="채점 완료" max="{count}" value="{view["completed"]}"></progress>'
        f'<p data-recovery-hint>{view["hint"]}</p></div>'
        f'<dl class="ui-metrics">{metrics}</dl>'
        '<div class="recovery-bar"><p class="hint" data-recovery-live></p>'
        '<label data-recovery-filter hidden><input type="checkbox" autocomplete="off">'
        '확인 필요만 보기</label></div>'
    )
    cells = []
    for item, report in zip(rows, view["rows"], strict=True):
        sid = quote(item["submission_id"], safe="")
        newer = "" if report["newer"] else " hidden"
        cells.append((escape(item["student_key"]), escape(item["title"]),
                      _time(item["received_at"]),
                      f'<span data-recovery-badge class="ui-badge" data-tone="{report["tone"]}">'
                      f'{report["label"]}</span><span class="hint" data-newer{newer}>더 최근 제출 있음</span>',
                      f'<a class="ui-action" href="{base}/{sid}">답안·결과 확인</a>'))
    body += result_table(("학번", "과제", "원래 접수 시각", "처리 상태", "상세"), cells,
                         caption="이번 요청에 포함된 접수만 표시합니다. 새 제출은 포함되지 않습니다.")
    body += ('<div class="actions">'
             f'<a class="ui-action" href="{base}/interrupted">중단된 채점 목록</a>'
             f'<a class="ui-action" href="{base}">제출·채점 현황</a></div></section>')
    return InstructorPageFragment("채점 복구 진행 상황", body)
