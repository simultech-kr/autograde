"""Exercise real instructor forms and redirects with a synthetic course."""
from html import escape
from urllib.parse import urlencode

from autograde.python_semester import STEPS, create, lesson
from test_course_portal import cookie, request as http_request
from test_instructor_browser_auth import browser_http, login
from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import download, http_setup, send
from test_instructor_ux import Fields, release
from test_instructor_web import BASE, Forms, setup


PATH = BASE + "/assignments/semester"


def form(server, browser):
    status, _, content = download(server, BASE + "/assignments/new?q=practice&visibility=draft&page=2",
                                  browser=browser)
    assert status == 200
    page = content.decode()
    [entry] = [f for f in Forms(page).forms if f["action"] == PATH]
    return page, entry["fields"]


def submit(server, browser, fields):
    return send(server, PATH, urlencode(fields).encode(), "application/x-www-form-urlencoded", browser=browser)


def schedule_fields(page):
    assert 'data-term-schedule' in page and 'data-term-confirm' in page

    class ScheduleForms(Forms):
        def handle_starttag(self, tag, attrs):
            super().handle_starttag(tag, attrs)
            control = dict(attrs)
            if tag == 'input' and self.form is not None and control.get('type') == 'datetime-local':
                self.form['fields'][control['name']] = control['value']

    # A real browser submits only this form, not the course switcher's task.
    review, = (entry for entry in ScheduleForms(page).forms if entry['action'] == PATH)
    assert 'task' not in review['fields']
    return review['fields']


def test_schedule_review_recover_and_retry_all_ten_without_javascript(isolated):
    server, browser, service = isolated
    _, fields = form(server, browser)
    lessons = {"lesson_" + key[:2]: key for key in reversed(STEPS)}
    request = fields | lessons | {"term_start": "2030-11-01T13:50", "term_due": "2030-11-02T09:00"}
    status, _, body = submit(server, browser, request)
    assert status == 200 and not service.list_drafts("come2201")
    preview = schedule_fields(body.decode())
    assert preview["start_10"] == "2031-01-03T13:50" and preview["due_10"] == "2031-01-04T09:00"
    assert preview["creation_key"] == fields["creation_key"]
    assert all(lesson(name)["solution.py"] not in body.decode() for name in STEPS)
    status, _, back = submit(server, browser, preview | {"term_return": "yes"})
    assert status == 200 and 'data-term-picker' in back.decode()
    restored = Fields(back.decode()).inputs
    assert all("checked" in restored[name] for name in lessons)
    assert restored["term_start"]["value"] == request["term_start"]
    invalid = preview | {"due_02": "2030-11-08T12:30", "due_10": "2031-01-05T10:15"}
    status, _, body = submit(server, browser, invalid)
    assert status == 400 and "02회 제출 마감" in body.decode()
    assert not service.list_drafts("come2201")
    fixed = schedule_fields(body.decode())
    assert fixed["due_10"] == invalid["due_10"]
    fixed["due_02"] = "2030-11-09T15:00"
    status, headers, _ = submit(server, browser, fixed)
    assert status == 303 and len(service.list_drafts("come2201")) == 10
    location = headers["Location"]
    assert "?q=practice&visibility=draft&page=2&plan=" in location
    status, _, result = download(server, location, browser=browser)
    assert status == 200 and "마감 2031-01-05 10:15 · KST" in result.decode()
    assert "수령 2030-11-08 13:50" in result.decode()
    assert submit(server, browser, fixed)[1]["Location"] == location
    assert submit(server, browser, preview)[0] == 409
    assert len(service.list_drafts("come2201")) == 10


def test_invalid_first_week_tampered_dates_and_stale_preview_never_partially_create(isolated):
    server, browser, service = isolated
    _, fields = form(server, browser)
    chosen = dict(fields, lesson_02="02-signal", lesson_09="09-undo", term_start="2030-05-09T14:45")
    status, _, body = submit(server, browser, chosen)
    assert status == 400 and 'value="02-signal" checked' in body.decode()
    assert Fields(body.decode()).inputs["term_start"]["value"] == chosen["term_start"]
    status, _, body = submit(server, browser, dict(chosen, term_due="2030-05-09T15:15"))
    assert status == 200
    preview = schedule_fields(body.decode())
    for bad in (dict(preview, start_08="2030-05-03T14:30"), dict(preview, term_stage="confirm"),
                dict(preview, start_09="2030-05-08T15:15"), dict(preview, start_02='"><img src=x>'),
                {k: v for k, v in preview.items() if k != "due_09"}):
        status, _, body = submit(server, browser, bad)
        assert status == 400 and '<img src=x>' not in body.decode()
        assert not service.list_drafts("come2201")
    assert submit(server, browser, dict(preview, csrf="bad"))[0] == 403
    _, other = form(server, browser)
    assert submit(server, browser, dict(other, lesson_09="09-undo"))[0] == 303
    status, _, body = submit(server, browser, preview)
    assert status == 409 and 'value="09-undo" disabled' in body.decode()
    assert 'value="02-signal" checked' in body.decode()
    assert len(service.list_drafts("come2201")) == 1


def test_selection_web_to_draft_and_back(isolated):
    server, browser, service = isolated
    page, fields = form(server, browser)
    assert "학기 실습 구성" in page
    for name in STEPS:
        assert f'name="lesson_{name[:2]}" value="{name}"' in page
        assert lesson(name)["solution.py"] not in page
        assert all(case["title"] not in page for case in lesson(name)["tests.json"]["tests"] if not case["public"])
    selected = dict(fields, lesson_09="09-undo", lesson_02="02-signal")
    status, headers, _ = submit(server, browser, selected)
    assert status == 303
    url = headers["Location"]
    assert url.startswith(PATH + "?q=practice&visibility=draft&page=2&plan=")
    assert fields["creation_key"] not in url
    status, _, body = download(server, url, browser=browser)
    page = body.decode()
    assert status == 200 and "선택한 실습 2개" in page
    assert page.index("02 · 가장 긴 연속 수신 기록") < page.index("09 · 오디오 편집 기록 되돌리기")
    assert BASE + "/assignments?q=practice&amp;visibility=draft&amp;page=2" in page
    for draft in service.list_drafts("come2201"):
        path = BASE + "/drafts/" + draft["draft_id"] + "?q=practice&visibility=draft&page=2"
        assert escape(path) in page and download(server, path, browser=browser)[0] == 200
    assert submit(server, browser, selected)[1]["Location"] == url
    assert submit(server, browser, dict(selected, lesson_03="03-route"))[0] == 409
    again, newer = form(server, browser)
    assert 'value="09-undo" disabled' in again
    status, _, body = submit(server, browser, dict(newer, lesson_02="02-signal", lesson_10="10-summary"))
    assert status == 409
    assert 'value="10-summary" checked' in body.decode() and "새로 저장한 초안이 없습니다" in body.decode()
    assert len(service.list_drafts("come2201")) == 2


def test_selection_rejects_changed_role_bad_fields_and_stale_eligibility(isolated):
    server, browser, service = isolated
    _, fields = form(server, browser)
    selected = dict(fields, lesson_05="05-labels")
    assert submit(server, browser, fields)[0] == 400
    for change in ({"lesson_05": "01-studio"}, {"creation_key": ""}, {"lesson_11": "custom"},
                   {"title": "hidden"}, {"lesson_05": "../05-labels"}, {"preset": "python-bicycle"}):
        assert submit(server, browser, selected | change)[0] == 400
    assert submit(server, browser, [*selected.items(), ("lesson_05", "05-labels")])[0] == 400
    assert submit(server, browser, selected | {"csrf": "bad"})[0] == 403
    set_languages(browser, ("c", "cpp"))
    assert submit(server, browser, selected)[0] == 400
    assert '<details data-term-picker' not in browser.get(BASE + "/assignments/new").body
    assert not service.list_drafts("come2201")


def test_draft_check_release_and_replacement_link_back_to_the_same_lesson(isolated):
    server, browser, service = isolated
    _, fields = form(server, browser)
    assert submit(server, browser, dict(fields, lesson_02="02-signal", lesson_09="09-undo"))[0] == 303
    course = "come2201"
    drafts = {d["title"]: d["draft_id"] for d in service.list_drafts(course)}
    second = drafts["가장 긴 연속 수신 기록"]
    ninth = drafts["오디오 편집 기록 되돌리기"]
    context = urlencode({"q": "반복 & 되돌리기", "visibility": "draft", "page": "2"})

    def back(path, n):
        status, _, body = download(server, path + "?" + context, browser=browser)
        assert status == 200
        url = escape(PATH + "?" + context + "#term-" + n)
        assert body.decode().count(f'href="{url}">Python 학기 일정</a>') == 1

    back(BASE + "/drafts/" + second, "02")
    job = service.queue_check(course, ninth, 1, True)
    back(BASE + "/checks/" + job["job_id"], "09")
    # Link a synthetic published release to this lesson without running the external grader.
    original = release(service.state, course, assignment_id=second)
    with service.state._write() as connection:
        connection.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                           (original.assignment_id, second))
    back(BASE + "/assignments/" + original.assignment_id, "02")
    replacement = service.copy_release(course, original.assignment_id)
    back(BASE + "/drafts/" + replacement["draft_id"], "02")
    independent = service.reuse_release(course, original.assignment_id, creation_key="new-weekly-assignment")
    assert "Python 학기 일정" not in browser.get(BASE + "/drafts/" + independent["draft_id"]).body
    status, _, overview = download(server, PATH + "?" + context, browser=browser)
    assert status == 200
    for n in ("02", "09"):
        assert overview.decode().count(f'id="term-{n}"') == 1
    set_languages(browser, ("c", "cpp"))
    assert "Python 학기 일정" not in browser.get(BASE + "/drafts/" + second).body


def test_read_only_instructor_has_no_semester_edit_navigation(isolated, browser_http):
    _, _, service = isolated
    create(service, "come2201", "read-only-control", ["02-signal"])
    draft, = service.list_drafts("come2201")
    path = BASE + "/drafts/" + draft["draft_id"]
    personal, _, _ = browser_http
    for user in ("teacher", "reader"):
        _, headers, _ = login(personal, user)
        status, _, page = http_request(personal, path, cookie=cookie(headers))
        assert status == 200 and (b"#term-02" in page) == (user == "teacher")
