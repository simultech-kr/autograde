"""HTTP review and queueing using only temporary courses and synthetic instructor accounts."""
from html import escape
from urllib.parse import urlencode

from autograde.python_semester import create, lesson
from test_course_portal import cookie, request
from test_instructor_browser_auth import browser_http, login
from test_instructor_python import isolated
from test_instructor_upload_http import download, http_setup, send
from test_instructor_ux import Fields
from test_instructor_web import BASE, WEB, Forms, setup


COURSE = "come2201"
PATH = BASE + "/assignments/semester"
CONTEXT = {"q": "반복 & 연습", "visibility": "draft", "page": "2"}
SCHEDULE = PATH + "?" + urlencode(CONTEXT)
REVIEW = SCHEDULE + "&checks=review"
LESSONS = ["02-signal", "05-labels", "10-summary"]


def _review(isolated):
    server, browser, admin = isolated
    create(admin, COURSE, "course-checks-demo", LESSONS)
    status, _, body = download(server, SCHEDULE, browser=browser)
    assert status == 200 and f'href="{escape(REVIEW)}"' in body.decode()
    assert "<section data-term-checks" not in body.decode()
    status, headers, content = download(server, REVIEW, browser=browser)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    html = content.decode()
    assert "교수자 전용" in html and "비공개" in html and "<section data-term-checks" in html
    assert f'href="{escape(SCHEDULE)}"' in html
    for name in LESSONS:
        answer = escape(lesson(name)["solution.py"])
        assert answer not in body.decode() and answer in html
    submit, = [f for f in Forms(html).forms if f.get("data-form-kind") == "semester-checks"]
    assert submit["action"] == PATH and submit["method"] == "post"
    fields = submit["fields"]
    assert fields == dict(CONTEXT, csrf=browser.csrf, term_stage="validate")
    inputs = Fields(html).inputs
    options = {k: v for k, v in inputs.items() if k and k.startswith("check_")}
    assert set(options) == {"check_02", "check_05", "check_10"}
    assert "required" in inputs["trusted_code"]
    assert all("checked" not in v for v in [inputs["trusted_code"], *options.values()])
    assert not any(_status(admin).values())
    return fields, {k: v["value"] for k, v in options.items()}


def _post(isolated, data):
    server, browser, _ = isolated
    return send(server, PATH, urlencode(data).encode(), "application/x-www-form-urlencoded", browser=browser)


def _status(admin):
    drafts = admin.list_drafts(COURSE)
    assert len(drafts) == 3 and all(not d["published_assignment_id"] for d in drafts)
    return {d["title"]: d["latest_check"]["status"] if d["latest_check"] else None for d in drafts}


def test_review_queues_only_confirmed_selection_once_and_keeps_results_private(isolated):
    server, browser, admin = isolated
    fields, options = _review(isolated)
    selected = dict(fields, check_02=options["check_02"], check_10=options["check_10"], trusted_code="yes")
    status, headers, _ = _post(isolated, selected)
    assert status == 303 and headers["Location"] == SCHEDULE
    assert _status(admin) == {"가장 긴 연속 수신 기록": "queued", "축제 매장별 정산": "queued",
                              "실험 장비 라벨 통일하기": None}
    status, _, page = download(server, headers["Location"], browser=browser)
    assert status == 200 and page.decode().count("초안 · 검증 대기") == 2
    assert _post(isolated, selected)[0] == 409
    status, _, page = download(server, REVIEW, browser=browser)
    assert status == 200 and set(Fields(page.decode()).inputs) & options.keys() == {"check_05"}
    with admin.state._connection() as db:
        assert db.execute("SELECT count(*) FROM instructor_assignment_jobs").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM bundle_assignment_releases").fetchone()[0] == 0


def test_failed_interrupted_and_edited_jobs_offer_only_valid_recovery_actions(isolated, monkeypatch):
    server, browser, admin = isolated
    schedule = {name: (f"2032-03-{day}T09:00", f"2032-03-{day}T10:00")
                for name, day in zip(LESSONS, ("02", "09", "16"), strict=True)}
    create(admin, COURSE, "course-checks-retry", LESSONS, schedule=schedule)
    rows = sorted(admin.list_drafts(COURSE), key=lambda row: row["opens_at"])
    admin.update_draft(COURSE, rows[2]["draft_id"], 1, title="별도 수정한 종합 실습")
    for row, revision in zip(rows, (1, 1, 2), strict=True):
        admin.queue_check(COURSE, row["draft_id"], revision, trusted_code_confirmed=True)

    def overview():
        status, _, page = download(server, SCHEDULE, browser=browser)
        assert status == 200
        return page.decode().split("<section data-term-overview", 1)[1].split("</section>", 1)[0]

    pending = overview()
    assert 'data-checking="3"' in pending and "data-check-review" not in pending
    assert "data-term-review-link hidden" in pending and f'href="{escape(REVIEW)}"' in pending
    with admin.state._write() as db:
        db.executemany("UPDATE instructor_assignment_jobs SET status=? WHERE draft_id=?",
                       [(state, row["draft_id"]) for state, row in
                        zip(("failed", "interrupted", "failed"), rows, strict=True)])
    # The first draft expired while the queue was in progress. The second
    # remains eligible for batch review and the customized third needs manual review.
    clock = lambda: "2032-03-05T01:00:00Z"
    monkeypatch.setattr("autograde.instructor_assignment_catalog.utc_iso", clock)
    monkeypatch.setattr("autograde.python_semester.utc_iso", clock)
    mixed = overview()
    assert 'data-checking="0"' in mixed and "data-check-review" in mixed
    assert "검증 실패 2개 · 검증 중단 1개" in mixed and "검증 실패 · 마감 수정 필요" in mixed
    assert "마감이 지난 초안 1개" in mixed and "일정을 수정한 뒤 개별 검증" in mixed
    assert "다시 검증할 회차를 선택" in mixed and "해당 회차에서 다시 검증" in mixed
    assert "공개하세요" not in mixed
    status, _, review = download(server, REVIEW, browser=browser)
    inputs = Fields(review.decode()).inputs
    assert status == 200 and {key for key in inputs if key and key.startswith("check_")} == {"check_05"}
    assert "checked" not in inputs["trusted_code"] and "checked" not in inputs["check_05"]

    # No batch action or publication prompt when the entire schedule has expired.
    monkeypatch.setattr("autograde.instructor_assignment_catalog.utc_iso", lambda: "2032-03-17T01:00:00Z")
    expired = overview()
    assert "마감이 지난 초안 3개" in expired and "기본 실습 일괄 검증" not in expired
    assert "data-term-review-link" not in expired and "공개하세요" not in expired


def test_explicit_confirmation_and_csrf_are_mandatory_and_user_can_recover(isolated):
    server, browser, admin = isolated
    fields, options = _review(isolated)
    selected = dict(fields, check_02=options["check_02"])
    confirmed = dict(selected, trusted_code="yes")
    assert _post(isolated, dict(confirmed, csrf="bad"))[0] == 403
    for url in (REVIEW + "&plan=conflict", PATH + "?checks=queue", PATH + "?check_02=bad"):
        assert download(server, url, browser=browser)[0] == 400
    for bad in (selected, dict(selected, trusted_code="no"), dict(fields, trusted_code="yes"),
                dict(confirmed, check_11="unknown"), dict(confirmed, publish="yes")):
        status, _, html = _post(isolated, bad)
        assert status == 400 and "이 요청에서 추가한 검증이 없습니다" in html.decode()
        assert "<section data-term-checks" in html.decode() and not any(_status(admin).values())
        inputs = Fields(html.decode()).inputs
        assert "checked" not in inputs["trusted_code"]
        assert ("checked" in inputs["check_02"]) == ("check_02" in bad)
    assert _post(isolated, [*confirmed.items(), ("check_02", options["check_02"])])[0] == 400
    assert not any(_status(admin).values())
    assert _post(isolated, confirmed)[0] == 303


def test_stale_review_and_queue_capacity_both_rollback_entire_selection(isolated, monkeypatch):
    _, _, admin = isolated
    fields, options = _review(isolated)
    selected = dict(fields, **options, trusted_code="yes")
    with monkeypatch.context() as scoped:
        scoped.setattr("autograde.assignment_admin.MAX_QUEUED", 1)
        status, _, html = _post(isolated, selected)
        assert status == 409 and "대기열" in html.decode() and not any(_status(admin).values())
    changed, = [d for d in admin.list_drafts(COURSE) if d["title"] == "축제 매장별 정산"]
    admin.update_draft(COURSE, changed["draft_id"], changed["revision"], title="별도 수정한 종합 실습")
    status, _, html = _post(isolated, selected)
    assert status == 409 and "이 요청에서 추가한 검증이 없습니다" in html.decode()
    assert not any(_status(admin).values())
    inputs = Fields(html.decode()).inputs
    assert "check_10" not in inputs and "checked" not in inputs["trusted_code"]
    retained = {k: inputs[k]["value"] for k in options if k in inputs and "checked" in inputs[k]}
    assert retained == {k: options[k] for k in ("check_02", "check_05")}
    assert _post(isolated, dict(fields, **retained, trusted_code="yes"))[0] == 303
    assert _status(admin)["별도 수정한 종합 실습"] is None


def test_role_grant_is_enforced_for_private_review_and_submission(isolated, browser_http):
    _, _, admin = isolated
    create(admin, COURSE, "private-course-demo", LESSONS)
    server, _, _ = browser_http
    teacher = cookie(login(server, "teacher")[1])
    reader = cookie(login(server, "reader")[1])
    status, _, page = request(server, REVIEW, cookie=teacher)
    assert status == 200
    fields = Fields(page.decode()).inputs
    proposal = {"trusted_code": "yes", **{k: fields[k]["value"] for k in ("csrf", "term_stage", "check_02")}}
    status, _, denial = request(server, REVIEW, cookie=reader)
    assert status == 403 and escape(lesson(LESSONS[0])["solution.py"]) not in denial.decode()
    assert request(server, PATH, cookie=reader, method="POST", data=proposal, origin=WEB)[0] == 403
    other = PATH.replace("come2201", "come3105")
    assert request(server, other + "?checks=review", cookie=teacher)[0] == 404
    assert request(server, other, cookie=teacher, method="POST", data=proposal, origin=WEB)[0] == 404
    assert not any(_status(admin).values())
    assert request(server, PATH, cookie=teacher, method="POST", data=proposal, origin=WEB)[0] == 303
