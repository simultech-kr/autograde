"""Distinguish reusing a weekly assignment from replacing its active version."""
from urllib.parse import urlencode, urlsplit

import pytest

from autograde.platform_service import PlatformAPIError
from test_course_portal import cookie, request
from test_instructor_assignment_deletion import published
from test_instructor_browser_auth import browser_http, login
from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import http_setup
from test_instructor_ux import release
from test_instructor_web import AUTH, BASE, WEB, Forms, setup


COURSE = "come2201"


def reuse_form(page, path):
    return next(form["fields"] for form in Forms(page).forms if form["action"] == path + "/reuse")


def test_teacher_can_edit_python_copy_without_reselecting_grading_materials(isolated):
    _, browser, _ = isolated
    service = set_languages(browser, ("python",))
    source = service.create_python_workshop(COURSE, creation_key="python-week-one-exercise")
    original = release(service.state, COURSE, assignment_id="python_week_one")
    with service.state._write() as connection:
        connection.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                           (original.assignment_id, source["draft_id"]))
    service.update_assignment_document(COURSE, original.assignment_id, 0, "새 학기 설명", "문구 개선")
    path = BASE + "/assignments/" + original.assignment_id
    filters = {"q": "Python", "visibility": "open", "page": "2"}
    page = browser.web.request("GET", path, filters, browser.cookies, authorization=AUTH)
    assert "독립 과제로 복사" in page.body and "새 버전 초안으로 복제" in page.body
    fields = reuse_form(page.body, path)
    assert all(fields[k] == v for k, v in filters.items())
    fields.update(confirm="yes", due_at="2099-09-21T18:00")
    response = browser.web.request("POST", path + "/reuse", fields, browser.cookies, WEB, AUTH)
    assert response.status == 303
    destination = urlsplit(response.headers["Location"])
    assert destination.query == urlencode(filters)
    assert destination.path.startswith(BASE + "/drafts/")
    copied_id = destination.path.split("/")[-1]
    draft = service.get_draft(COURSE, copied_id)
    assert draft["language"] == "python" and draft["description"] == "새 학기 설명"
    assert draft["opens_at"] is None and draft["due_at"] == "2099-09-21T09:00:00.000000Z"
    assert draft["uploads"] == source["uploads"] and draft["tests"] == source["tests"]
    assert not draft["can_publish"] and not draft.get("blocking_version")
    editor = browser.get(destination.path)
    assert "학생에게 과제 공개</button>" not in editor.body
    assert "문제·일정 저장" in editor.body and "현재 저장 버전 검증 시작" in editor.body
    assert browser.post(destination.path, revision="1", title="2주차 요금 계산",
                        opens_at="2099-09-25T12:00", due_at="2099-09-26T13:50").status == 303
    retry = browser.web.request("POST", path + "/reuse", fields, browser.cookies, WEB, AUTH)
    assert retry.headers["Location"] == response.headers["Location"]
    edited = service.get_draft(COURSE, copied_id)
    assert edited["title"] == "2주차 요금 계산" and edited["due_at"].startswith("2099-09-26T04:50")
    assert edited["uploads"] == source["uploads"] and not edited["published_assignment_id"]
    assert service.state.get_bundle_assignment(original.assignment_id) == original


def test_version_copy_explains_blocker_then_allows_publication_after_hide(setup):
    browser, _, _, _, service = setup
    source = service.create_draft(COURSE, language="c", title="1주차 <출력>")
    service.queue_check(COURSE, source["draft_id"], 1, True)
    assert service.run_one()
    original = service.publish(COURSE, source["draft_id"], 1)
    path = BASE + "/assignments/" + original.assignment_id
    copy = browser.post(path + "/copy", confirm="yes")
    assert copy.status == 303
    draft_path = copy.headers["Location"]
    draft_id = draft_path.split("/")[-1]
    assert "새 버전 공개 조건 확인" in browser.get(draft_path).body
    service.queue_check(COURSE, draft_id, 1, True)
    assert service.run_one()
    draft = service.get_draft(COURSE, draft_id)
    assert draft["latest_check"]["status"] == "succeeded" and not draft["can_publish"]
    assert draft["blocking_version"]["assignment_id"] == original.assignment_id
    page = browser.get(draft_path).body
    assert "1주차 &lt;출력&gt; 운영 화면" in page and "기존 버전을 숨기거나" in page
    assert path + "#reuse-assignment" in page and "학생에게 과제 공개</button>" not in page
    assert browser.post(draft_path + "/publish", revision="1", confirm="yes").status == 409
    assert browser.post(path + "/hide", confirm="yes").status == 303
    assert service.get_draft(COURSE, draft_id)["can_publish"]
    assert "학생에게 과제 공개</button>" in browser.get(draft_path).body
    assert browser.post(draft_path + "/publish", revision="1", confirm="yes").status == 303
    replacement = service.get_draft(COURSE, draft_id)["published_assignment_id"]
    assert service.state.get_bundle_assignment(replacement).assignment_key == original.assignment_key
    # Copying the old hidden version should point to the actual current release.
    older_copy = service.copy_release(COURSE, original.assignment_id)
    assert older_copy["blocking_version"]["assignment_id"] == replacement


def test_reuse_scope_csrf_schedule_and_stale_form_guards(setup):
    browser, _, _, _, service = setup
    source, _ = published(setup)
    path = BASE + "/assignments/" + source.assignment_id
    fields = reuse_form(browser.get(path).body, path)
    fields.update(confirm="yes", no_deadline="yes")
    action = path + "/reuse"
    assert browser.get(action).status == 404
    for auth, origin, token, status in [(None, WEB, browser.csrf, 401), (AUTH, None, browser.csrf, 403),
                                        (AUTH, WEB, "invalid", 403)]:
        with pytest.raises(PlatformAPIError) as caught:
            browser.web.request("POST", action, dict(fields, csrf=token), browser.cookies, origin, auth)
        assert caught.value.status == status
    for values in ({"confirm": ""}, {"creation_key": ""}, {"no_deadline": ""}, {"ready": "1"},
                   {"due_at": "2099-12-19T01:00"}, {"due_at": "2020-12-19T01:00", "no_deadline": ""}):
        invalid = browser.web.request("POST", action, fields | values, browser.cookies, WEB, AUTH)
        assert invalid.status == 400 and 'data-recovered' in invalid.body
    other = action.replace(COURSE, "come3105")
    assert browser.web.request("POST", other, fields, browser.cookies, WEB, AUTH).status == 404
    service.archive_release(COURSE, source.assignment_id)
    service.delete_release(COURSE, source.assignment_id)
    assert browser.web.request("POST", action, fields, browser.cookies, WEB, AUTH).status == 409
    assert not service.list_drafts(COURSE) and not service.list_drafts("come3105")


def test_read_only_teacher_cannot_reuse_or_replace_a_release(browser_http, setup):
    server, _, _ = browser_http
    source, _ = published(setup)
    path = BASE + "/assignments/" + source.assignment_id
    _, headers, _ = login(server, "reader")
    session = cookie(headers)
    status, _, page = request(server, path, cookie=session)
    assert status == 200 and "독립 과제로 복사".encode() not in page
    assert "새 버전 초안으로 복제".encode() not in page
    csrf = next(f["fields"]["csrf"] for f in Forms(page.decode()).forms if "csrf" in f["fields"])
    for action in ("/reuse", "/copy"):
        status, _, _ = request(server, path + action, method="POST", origin=WEB, cookie=session,
                               data=dict(creation_key="test-reader-copy", csrf=csrf, no_deadline="yes", confirm="yes"))
        assert status == 403
    assert len(setup[-1].list_drafts(COURSE)) == 1


def test_teacher_grant_is_required_even_with_valid_cookie_and_csrf(browser_http, setup):
    server, _, _ = browser_http
    local, _ = published(setup, assignment_id="local")
    other, _ = published(setup, assignment_id="restricted", course="come3105")
    _, headers, _ = login(server, "teacher")
    session = cookie(headers)
    path = BASE + "/assignments/" + local.assignment_id
    status, _, page = request(server, path, cookie=session)
    assert status == 200
    fields = dict(reuse_form(page.decode(), path), confirm="yes", no_deadline="yes")
    denied = "/courses/come3105/instructor/assignments/" + other.assignment_id + "/reuse"
    assert request(server, denied, method="POST", origin=WEB, cookie=session, data=fields)[0] == 404
    assert len(setup[-1].list_drafts("come3105")) == 1
    assert request(server, path + "/reuse", method="POST", origin=WEB, cookie=session, data=fields)[0] == 303


def test_after_deadline_copy_requires_a_new_due_date_and_preserves_delayed_feedback(setup):
    browser, state, _, _, service = setup
    source = service.create_draft(COURSE, due_at="2020-03-13T09:00:00Z", result_policy="after_deadline")
    original = release(state, COURSE, assignment_id="withheld_grades")
    with state._write() as connection:
        connection.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                           (original.assignment_id, source["draft_id"]))
    path = BASE + "/assignments/" + original.assignment_id
    page = browser.get(path).body
    assert "마감 후 결과를 공개하는 과제이므로 새 마감 시각이 필요합니다." in page
    fields = reuse_form(page, path)
    fields["confirm"] = "yes"
    invalid = browser.web.request("POST", path + "/reuse", dict(fields, no_deadline="yes"),
                                  browser.cookies, WEB, AUTH)
    assert invalid.status == 400 and "새 마감 시각이 필요합니다" in invalid.body
    response = browser.web.request("POST", path + "/reuse", dict(fields, due_at="2099-09-24T14:00"),
                                   browser.cookies, WEB, AUTH)
    assert response.status == 303
    copied = service.get_draft(COURSE, response.headers["Location"].split("/")[-1])
    assert copied["result_policy"] == "after_deadline" and copied["due_at"].startswith("2099-09-24T05:00")
