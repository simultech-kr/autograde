"""Read-only lesson board. No student-by-student lookup, score, or ID crosses this boundary."""
from datetime import datetime, timedelta, timezone
from html import escape
import json
from urllib.parse import urlencode

from .assignment_choice import display_title, due_label
from .course_labels import course_location_label
from .instructor_course_start import lesson_room_id
from .instructor_navigation import review_filters
from .platform_auth import secret_digest
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformNotFound


def _selection(query):
    if query == {}:
        return None
    if set(query) == {"assignment_id"} and review_filters(query) == query:
        return query["assignment_id"]
    raise PlatformAPIError(400, "invalid_board_selection", "현황판에서 과제를 다시 선택하세요.")


def snapshot(web, course, session, query, reauthorize):
    if course["status"] != "active" or web.catalog is None:
        raise PlatformNotFound()
    selected = _selection(query)
    key = course["course_key"]
    catalog = web.catalog.course_overview(key, include_progress=False, assignment_id=selected)
    rows = []
    for item in catalog["items"]:
        # Preserve IDs accepted by at least one gateway. A key outside both
        # grammars still contributes counts but never becomes a destination.
        task = item["assignment_id"]
        assignment = review_filters({"assignment_id": task}).get("assignment_id") or lesson_room_id(task, item["enrolled"])
        rows.append(dict(assignment=assignment, title=display_title(item["title"], item["title_context"],
                                                                   include_due=False),
                         due=due_label(item["due_at"]), enrolled=item["enrolled"],
                         submitted=item["submitted_students"], accepted=item["accepted_students"],
                         published=item["published_students"], resubmitted=item["resubmitted_students"],
                         waiting=item["waiting"], errors=item["errors"]))
    # A long read cannot outlive a revoked course grant. The opaque value also
    # prevents a browser from applying an answer for another login, section or pin.
    if reauthorize() != course:
        raise PlatformNotFound()
    binding = json.dumps([session["sid"], key, course["revision"], selected])
    instant = datetime.fromisoformat(catalog["generated_at"].replace("Z", "+00:00"))
    return dict(schema="autograde.course-board.v1", scope=secret_digest(web.secret, "course-board", binding),
                course=key, selected=selected, total=catalog["count"], rows=rows,
                as_of=instant.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S"))


def live(web, course, session, query, reauthorize):
    data = snapshot(web, course, session, query, reauthorize)
    return PlatformResponse(200, json.dumps(data, ensure_ascii=False),
                            {"Content-Type": "application/json; charset=utf-8"})


def url(base, assignment=None):
    args = dict(view="board")
    if assignment is not None:
        args["assignment_id"] = assignment
    return escape(base + "?" + urlencode(args))


_FIELDS = (("accepted", "IDE 수락"), ("resubmitted", "재제출"), ("waiting", "채점·공개 대기"),
           ("published", "최신 결과 공개"), ("errors", "처리 오류"))


def _card(base, item, *, results, single):
    # Reuse this same markup for new deadlines that come into view while watching.
    row = item or {}
    assignment = row.get("assignment") or ""
    title = row.get("title", "")
    total = row.get("enrolled", 0)
    submitted = row.get("submitted", 0)
    missing = total - submitted
    label = "수강생 없음" if not total else f"미제출 {missing}명" if missing else "전원 제출"
    actions = ""
    review = review_filters({"assignment_id": assignment}).get("assignment_id")
    if not single and (review or not item):
        actions = (f'<a class="cb-pin" href="{url(base, assignment)}" '
                   f'aria-label="{escape(title)} 한 과제만 보기">한 과제만 보기</a>')
    room = lesson_room_id(assignment, total)
    if room or item is None:
        href = f' href="{base}/classroom?assignment_id={room}"' if room else ''
        actions += f'<a class="cb-room"{href} aria-label="{escape(title)} 실습 교실 열기">실습 교실 열기</a>'
    if results and (review or not item):
        target = escape(base + "/submissions?" + urlencode({"assignment_id": assignment}))
        actions += (f'<a class="cb-results" href="{target}" aria-label="{escape(title)} 제출 현황">제출 현황</a>'
                    f'<a class="cb-missing" href="{target}&amp;status=unsubmitted" '
                    f'aria-label="{escape(title)} 미제출 명단" {"" if missing else "hidden"}>미제출 명단</a>')
    stats = "".join(f'<div class="cb-{name}"><dt>{text}</dt><dd data-count="{name}">{row.get(name, 0)}명</dd></div>'
                    for name, text in _FIELDS)
    return (f'<article class="cb-lesson" data-assignment="{escape(assignment)}" '
            f'data-issue="{int(bool(row.get("errors")))}">'
            f'<div class="cb-heading"><div><h3>{escape(title)}</h3><p class="cb-due">{escape(row.get("due",""))}</p></div>'
            f'<div class="cb-rate"><strong>전체 제출 {submitted}명 / {total}명</strong>'
            f'<span>{label}</span></div></div>'
            f'<progress max="{max(total, 1)}" value="{submitted}" aria-label="{escape(title)} 제출 인원"></progress>'
            f'<dl>{stats}</dl><div class="cb-links">{actions}</div></article>')


def page(web, course, session, form, reauthorize):
    data = snapshot(web, course, session, {k: v for k, v in form.items() if k != "view"}, reauthorize)
    base = web._base(course)
    single = bool(data["selected"])
    results = bool(web.dashboard_service or web.submissions)
    cards = "".join(_card(base, row, single=single, results=results) for row in data["rows"])
    count = data["total"]
    other = f'<a href="{url(base)}">마감 순으로 보기</a>' if single else ""
    subtitle = ("선택한 과제" if single else
                f"진행 중 {count}개 · 마감이 가까운 5개 표시" if count > 5 else f"진행 중 {count}개")
    empty = ("선택한 과제는 현재 열려 있지 않습니다. 마감과 공개 상태를 확인하세요."
             if single else "진행 중인 과제가 없습니다. 과제가 열리면 이곳에 표시됩니다.")
    return "수업 현황판", f"""
<div class="course-board" data-course-board data-board-scope="{data['scope']}"
 data-course="{escape(data['course'])}" data-selected="{escape(data['selected'] or '')}">
  <div class="cb-toolbar">
    <div><strong class="cb-course">{escape(course_location_label(course))}</strong>
    <p class="cb-caption">{subtitle}</p></div>
    <div class="cb-controls" hidden>
      <button type="button" data-board-refresh>지금 확인</button>
      <button type="button" data-board-pause>자동 확인 멈춤</button>
      <button type="button" data-board-present>발표 화면</button>
    </div>
  </div>
  <div class="cb-timing"><span data-board-mode>페이지를 다시 열면 업데이트됩니다.</span>
    <span>마지막 확인 <time>{data['as_of']}</time> KST</span></div>
  <div class="cb-feedback" role="status" aria-live="polite" aria-atomic="true"></div>
  <div data-board-list>{cards}</div>
  <p class="cb-empty" {'' if cards else 'hidden'}>{empty}</p>
  <div class="cb-nav">{other}<a href="{base}/assignments?visibility=open">진행 과제 선택</a></div>
  <p class="cb-help">진행 여부는 분반 전체 마감 기준입니다. 개인 마감은 과제 관리에서 확인하세요.
  한 학생은 과제마다 한 명으로 셉니다. IDE 수락은 공식 제출과 별개입니다.
  재제출은 두 번 이상 제출한 학생 수입니다. 대기·공개·오류는 마지막 접수 기준이며, 공개 후에도 학생이 결과를 읽었는지는 알 수 없습니다.</p>
  <p class="cb-private">발표 화면은 이 현황판의 메뉴와 명단 링크를 숨깁니다. 화면 공유를 끝낸 후 실습 교실과 개인별 제출 현황을 여세요.</p>
  <template>{_card(base, None, single=single, results=results)}</template>
</div>"""
