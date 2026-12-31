"""A generated template or a new ZIP must not silently discard an edited starter."""
from pathlib import Path
import shutil

import pytest

from autograde.assignment_admin import _archive_files
from test_instructor_draft_save import save
from test_instructor_python import isolated, unzip
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import BASE, WEB, setup


@pytest.fixture
def draft(isolated):
    server, browser, admin = isolated
    key = admin.create_draft("come2201", mode="direct", language="python")["draft_id"]
    return server, browser, admin, BASE + "/drafts/" + key, key


def test_first_registration_confirmation_cannot_overwrite_saved_code_or_documents(draft):
    server, browser, admin, path, key = draft
    original = _archive_files({"main.py": b"pass\n", "notes/read.txt": b"preserve"})
    replacement = _archive_files({"main.py": b"# replaced\n"})

    def upload(revision, approval, archive):
        mime, payload = multipart([("csrf", browser.csrf), ("revision", str(revision)), ("inline_save", "yes"),
                                   ("starter_confirm", approval), ("file", archive)])
        return send(server, path + "/uploads/starter", payload, mime, browser=browser)

    def registered():
        return download(server, path + "/downloads/starter.zip", browser=browser)[2]

    assert upload(1, "yes", original)[0] == 200
    assert registered() == original
    # Editing only main.py is a regular save and keeps the teacher's additional files.
    assert save(server, browser, path + "/python-code/starter", revision=2, starter_confirm="yes",
                starter="# edited\n", save_request="a" * 32)[0] == 200
    edited = registered()
    assert unzip(edited) == {"main.py": b"# edited\n", "notes/read.txt": b"preserve"}
    page = browser.get(path).body
    assert 'name="template_confirm" value="replace"' in page and 'name="starter_confirm" value="replace"' in page
    assert "기존 학생용 파일 전체를 교체합니다" in page and "기본 템플릿으로 교체" in page
    with pytest.raises(ValueError, match="이미 등록한 학생용 파일"):
        admin.save_starter_template("come2201", key, 3)
    for approval in ("", "yes", "no"):
        assert upload(3, approval, replacement)[0] == 400
        assert save(server, browser, path + "/starter-template", revision=3, template_confirm=approval)[0] == 400
        assert admin.get_draft("come2201", key)["revision"] == 3 and registered() == edited
    assert upload(2, "replace", replacement)[0] == 409
    conflict = browser.post(path + "/starter-template", revision="2", template_confirm="replace")
    assert conflict.status == 409 and registered() == edited
    assert "checked" not in conflict.body.split('name="template_confirm"', 1)[1].split(">", 1)[0]
    assert upload(3, "replace", replacement)[0] == 200 and registered() == replacement
    assert browser.post(path + "/starter-template", revision="4", template_confirm="replace").status == 303
    assert unzip(registered())["main.py"] == "# 아래에 답안을 작성하세요.\n".encode()


def test_real_browser_updates_starter_and_deadline_after_recovery_without_reloading(draft):
    api = pytest.importorskip("playwright.sync_api")
    server, browser, admin, path, key = draft
    calls = []

    def respond(route):
        req = route.request
        if not req.url.startswith(WEB + path):
            return route.abort()
        endpoint = req.url.removeprefix(WEB)
        if req.method == "GET":
            status, headers, body = download(server, endpoint, browser=browser)
        else:
            status, headers, body = send(server, endpoint, req.post_data_buffer, req.headers["content-type"],
                                         browser=browser)
            calls.append((endpoint, status))
            if len(calls) == 1:
                # Drop the response after the instructor's custom starter committed.
                return route.abort()
        route.fulfill(status=status, content_type=headers["Content-Type"], body=body)

    with api.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            chrome = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            chrome = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("Local Chrome or Chromium required")
        page = chrome.new_page(viewport={"width": 375, "height": 820})
        page.set_default_timeout(4000)
        page.route("**/*", respond)
        page.goto(WEB + path)
        template = page.locator('form[action$="/starter-template"]')
        upload = page.locator('form[action$="/uploads/starter"]')
        warning = page.locator("[data-draft-deadline-warning]")
        api.expect(warning).to_be_hidden()
        api.expect(template.locator("button")).to_have_text("기본 템플릿을 서버에 저장")
        page.locator('[data-python-editor="starter"] [data-open-code]').click()
        code = page.locator("#edit-starter")
        code.locator("textarea").fill("# teacher work\n")
        code.locator("[name=starter_confirm]").check()
        code.locator("button[type=submit]").click()
        page.locator("[data-draft-recover]").click()
        api.expect(page.locator("[data-draft-revision]")).to_have_text("2")
        assert calls == [(path + "/python-code/starter", 200)]
        api.expect(page.locator("[data-registered-starter]")).to_be_visible()
        page.locator("#draft-starter [data-zip-options] > summary").click()
        api.expect(page.locator("[data-starter-replacement]")).to_be_visible()
        for form, label in [(template, "기본 템플릿으로 교체"), (upload, "선택한 ZIP으로 교체")]:
            api.expect(form.locator("button")).to_have_text(label)
            api.expect(form.locator("input[type=checkbox]")).not_to_be_checked()
            api.expect(form.locator("input[type=checkbox]")).to_have_value("replace")
        template.locator("button").click()
        assert len(calls) == 1 and admin.python_sources("come2201", key, 2, "starter")["starter"] == "# teacher work\n"
        problem = page.locator('form[data-form-kind="problem"]')
        for revision, date in [(3, "2000-01-01T10:00"), (4, "2099-03-01T13:50")]:
            problem.locator("[name=due_at]").fill(date)
            problem.locator("button[type=submit]").click()
            api.expect(page.locator("[data-draft-revision]")).to_have_text(str(revision))
            if revision == 3:
                api.expect(warning).to_be_visible()
                api.expect(warning).to_contain_text("이미 지난 마감")
            else:
                api.expect(warning).to_be_hidden()
                api.expect(warning).to_be_empty()
        template.locator("input[type=checkbox]").check()
        template.locator("button").click()
        api.expect(page.locator("[data-draft-revision]")).to_have_text("5")
        api.expect(template.locator("input[type=checkbox]")).not_to_be_checked()
        assert calls[-1] == (path + "/starter-template", 200)
        assert admin.python_sources("come2201", key, 5, "starter")["starter"] != "# teacher work\n"
        chrome.close()
