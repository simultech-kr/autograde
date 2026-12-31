"""Private Python editor is a download action, never a public portal asset."""
from hashlib import sha256
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from autograde import python_faculty, python_faculty_studio, python_lab_browser
from test_course_portal import cookie, request
from test_instructor_browser_auth import browser_http, login
from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import http_setup
from test_instructor_web import BASE, WEB, Forms, setup

PATH = BASE + "/assignments/tools/python-editor"
STUDIO = b"<!doctype html><title>PRIVATE-STUDIO</title>"


@pytest.fixture
def studio(monkeypatch):
    render = Mock(return_value=STUDIO)
    monkeypatch.setattr(python_faculty_studio, "available", lambda admin: True)
    monkeypatch.setattr(python_faculty_studio, "render", render)
    return render


def _form(server, session, route="new"):
    status, _, raw = request(server, BASE + "/assignments/" + route, cookie=session)
    assert status == 200
    page = raw.decode()
    assert "정답이 포함된 파일" in page
    # Only the import form names the locally exported ZIP. It must not
    # expose an attachment or make any private answer downloadable.
    assert ("Autograde-Instructor-Python.zip" in page) == (route == "import")
    assert 'href="Autograde-Instructor-Python.zip"' not in page
    assert "data:application/zip" not in page
    assert "print(abs(x + y))" not in page and "부호 확인" not in page
    form, = [item for item in Forms(page).forms if item["action"] == PATH]
    assert form["method"] == "post"
    return form["fields"]


def _submit(server, session, fields, *, path=PATH, origin=WEB):
    return request(server, path, cookie=session, method="POST", origin=origin, data=fields)


def test_private_teacher_only_download_is_identical_to_offline_editor(isolated, browser_http):
    _, _, service = isolated
    server, _, _ = browser_http
    _, headers, _ = login(server, "teacher")
    session = cookie(headers)
    for page in ("new", "import"):
        fields = _form(server, session, page)
        assert _submit(server, session, fields)[0] == 400
        fields["private_copy"] = "yes"
        status, headers, body = _submit(server, session, fields)
        assert status == 200
        assert headers["Content-Type"] == "application/octet-stream"
        assert headers["Content-Disposition"] == 'attachment; filename="Autograde-Python-Editor.html"'
        assert "no-store" in headers["Cache-Control"] and headers["X-Content-Type-Options"] == "nosniff"
        assert body == python_faculty.render(review_points=True)
        assert sha256(body).hexdigest() == "a10cb907ff8b36bab814df9f92e2fca3da1eeab1d23001041a037aebcaf0eb73"
        assert b'id="score-fix"' in body
        for control in (b'draft-save', b'draft-open', b'draft-verify', b'feedback-review'):
            assert b'id="' + control + b'"' in body
        assert fields["csrf"].encode() not in body and session.encode() not in body
    assert not service.list_drafts("come2201")


def test_studio_shares_a_single_confirmation_and_preserves_lightweight_editor(isolated, browser_http, studio):
    _, _, service = isolated
    server, _, _ = browser_http
    _, headers, _ = login(server)
    session = cookie(headers)
    for route in ("new", "import"):
        status, _, raw = request(server, BASE + "/assignments/" + route, cookie=session)
        assert status == 200 and STUDIO not in raw
        panel = raw.decode().split("data-faculty-editor>", 1)[1].split("</details>", 1)[0]
        assert panel.count('name="private_copy"') == panel.count("<form ") == 1
        assert 'name="studio" value="yes">모의 채점 편집기 받기' in panel
        assert "3 채점 기준 → 여러 테스트 추가" in panel
        assert panel.index("모의 채점 편집기 받기") < panel.index("Python 과제 편집기 받기")
        assert "학생용 연습 ZIP" in panel and "정답과 비공개 테스트" in panel
        fields = _form(server, session, route)
        assert set(fields) == {"csrf"}
        for invalid in (dict(studio="yes"), dict(private_copy="no", studio="yes"),
                        dict(private_copy="yes", studio=""), dict(private_copy="yes", studio="no"),
                        dict(private_copy="yes", studio="yes", extra="yes")):
            status, headers, body = _submit(server, session, fields | invalid)
            assert status == 400 and "Content-Disposition" not in headers and STUDIO not in body
        fields["private_copy"] = "yes"
        status, headers, body = _submit(server, session, fields)
        assert status == 200 and body == python_faculty.render(review_points=True)
        assert headers["Content-Disposition"] == 'attachment; filename="Autograde-Python-Editor.html"'
        studio.assert_not_called()
        status, headers, body = _submit(server, session, dict(fields, studio="yes"))
        assert status == 200 and body == STUDIO
        assert headers["Content-Disposition"] == 'attachment; filename="MAKE-LESSON.html"'
        assert headers["Content-Type"] == "application/octet-stream"
        assert "no-store" in headers["Cache-Control"] and headers["X-Content-Type-Options"] == "nosniff"
        studio.assert_called_once_with(service, bulk=True)
        studio.reset_mock()
    assert not service.list_drafts("come2201")


def test_authenticated_bulk_editor_from_verified_lab(isolated, browser_http, monkeypatch):
    """Set AUTOGRADE_PYTHON_LAB_HTML to the approved public HTML or ZIP for this HTTP exercise."""
    lab = python_lab_browser
    source = os.getenv("AUTOGRADE_PYTHON_LAB_HTML")
    package = Path(source).absolute() if source else Path(__file__).resolve().parents[2] / "release" / lab.PACKAGE
    if not source and not package.exists():
        pytest.skip("Provide the verified public lab in AUTOGRADE_PYTHON_LAB_HTML")
    verified = lab.read_template(package, packaged=package.suffix.lower() == ".zip")
    _, _, service = isolated
    server, _, identities = browser_http
    local = service.paths.root / "python-lab" / lab.PAGE
    local.parent.mkdir(exist_ok=True)
    local.write_bytes(verified)
    monkeypatch.setattr(python_faculty_studio, "_bulk_ready", None)
    _, headers, _ = login(server, "teacher")
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes", studio="yes")
    assert _submit(server, None, fields)[0] in (401, 403)
    assert _submit(server, session, dict(fields, private_copy="no"))[0] == 400
    assert python_faculty_studio._bulk_ready is None
    status, headers, body = _submit(server, session, fields)
    assert status == 200
    assert headers["Content-Disposition"] == 'attachment; filename="MAKE-LESSON.html"'
    assert "no-store" in headers["Cache-Control"] and headers["X-Content-Type-Options"] == "nosniff"
    assert sha256(body).hexdigest() == python_faculty_studio.BULK_STUDIO_SHA256
    assert b'id="bulk-open"' in body and b'id="bulk-note"' in body
    assert fields["csrf"].encode() not in body and session.encode() not in body
    # A warm cache must not continue delivering a private file after a rollback
    # or after withdrawal of the teacher's course grant.
    local.unlink()
    assert _submit(server, session, fields)[0] == 503
    local.write_bytes(verified)
    identities.set_grant("teacher", "come2201", allowed=False)
    assert _submit(server, session, fields)[0] in (401, 403, 404)
    assert not service.list_drafts("come2201")


@pytest.mark.parametrize("extra", [{}, {"studio": "yes"}])
def test_denied_channels_never_return_private_content(isolated, browser_http, studio, extra):
    server, _, identities = browser_http
    _, headers, _ = login(server, "teacher")
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes", **extra)
    _, reader, _ = login(server, "reader")
    reader_session = cookie(reader)
    assert b"data-faculty-editor" not in request(server, BASE + "/assignments/new", cookie=reader_session)[2]
    for response in (
        request(server, PATH, cookie=session),
        _submit(server, None, fields),
        _submit(server, reader_session, fields),
        _submit(server, session, fields, origin="https://other.example.edu"),
        _submit(server, session, dict(fields, csrf="expired")),
        _submit(server, session, dict(fields, arbitrary="not-allowed")),
        _submit(server, session, fields, path=PATH.replace("come2201", "other")),
    ):
        status, headers, raw = response
        assert status in (400, 401, 403, 404, 405)
        assert "Content-Disposition" not in headers and b"lesson-preset" not in raw and STUDIO not in raw
    identities.set_grant("teacher", "come2201", allowed=False)
    assert _submit(server, session, fields)[0] in (401, 403, 404)
    studio.assert_not_called()


@pytest.mark.parametrize("change", ["runtime", "archive"])
def test_revoked_runtime_cannot_reuse_previous_download_form(isolated, browser_http, setup, studio, change):
    _, browser, _ = isolated
    server, _, _ = browser_http
    _, headers, _ = login(server)
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes")
    if change == "runtime":
        set_languages(browser, ("c", "cpp"))
    else:
        setup[2].set_status("come2201", "archived")
    assert b"data-faculty-editor" not in request(server, BASE + "/assignments/new", cookie=session)[2]
    assert _submit(server, session, fields)[0] == 403
    assert _submit(server, session, dict(fields, studio="yes"))[0] == 403
    studio.assert_not_called()


def test_changed_studio_availability_keeps_only_the_lightweight_editor(isolated, browser_http, studio, monkeypatch):
    server, _, _ = browser_http
    _, headers, _ = login(server)
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes")
    for availability in (Mock(return_value=False), Mock(side_effect=python_lab_browser.LabUnavailable())):
        monkeypatch.setattr(python_faculty_studio, "available", availability)
        for route in ("new", "import"):
            status, _, raw = request(server, BASE + "/assignments/" + route, cookie=session)
            assert status == 200 and "Python 과제 편집기 받기" in raw.decode()
            assert b'name="studio"' not in raw and "모의 채점 편집기 받기" not in raw.decode()
            assert "여러 테스트 추가" not in raw.decode()
        status, headers, body = _submit(server, session, dict(fields, studio="yes"))
        assert status == 503 and "Content-Disposition" not in headers and STUDIO not in body
        assert _submit(server, session, fields)[2] == python_faculty.render(review_points=True)
    studio.assert_not_called()


@pytest.mark.parametrize("error", [OSError, ValueError, python_lab_browser.LabUnavailable])
def test_studio_render_failure_never_swaps_editor_or_exposes_path(isolated, browser_http, studio, error):
    server, _, _ = browser_http
    _, headers, _ = login(server)
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes", studio="yes")
    studio.side_effect = error("/private/operator/path")
    status, headers, body = _submit(server, session, fields)
    assert status == 503 and "Content-Disposition" not in headers
    assert b"/private/operator/path" not in body and b"lesson-preset" not in body


def test_missing_editor_data_never_returns_partial_attachment(isolated, browser_http, monkeypatch):
    server, _, _ = browser_http
    _, headers, _ = login(server)
    session = cookie(headers)
    fields = dict(_form(server, session), private_copy="yes")

    def broken(*, review_points):
        assert review_points
        raise FileNotFoundError("/private/operator/path")

    monkeypatch.setattr(python_faculty, "render", broken)
    status, headers, body = _submit(server, session, fields)
    assert status == 503 and "Content-Disposition" not in headers
    assert b"/private/operator/path" not in body
