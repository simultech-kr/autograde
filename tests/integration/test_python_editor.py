"""Direct Python authoring shares the teacher's authenticated revision history."""
import json
from pathlib import Path

import pytest

from autograde.assignment_admin import _archive_files
from test_instructor_draft_save import recovery, save
from test_instructor_python import isolated, unzip
from test_instructor_upload_http import http_setup, download
from test_instructor_web import BASE, setup


@pytest.fixture
def edit(isolated):
    server, browser, admin = isolated
    draft = admin.create_python_workshop("come2201", creation_key="python-browser-edit-1")
    path = BASE + "/drafts/" + draft["draft_id"]
    return server, browser, admin, path, draft


def test_opening_a_public_editor_never_sends_private_source_and_read_requires_session(edit):
    server, browser, admin, path, draft = edit
    private = path + "/python-code/grading?revision=1"
    public = path + "/python-code/starter?revision=1"
    status, headers, response = download(server, private, browser=browser)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    files = json.loads(response)["sources"]
    assert set(files) == {"solution", "negative"}
    assert files == admin.python_sources("come2201", draft["draft_id"], 1, "grading")
    status, headers, response = download(server, public, browser=browser)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert set(json.loads(response)["sources"]) == {"starter"}
    assert files["solution"] not in browser.get(path).body
    assert download(server, private, browser=browser, authorization=None)[0] == 401
    assert download(server, private.replace("come2201", "come3105"), browser=browser)[0] == 404
    assert download(server, private + "&source=foo", browser=browser)[0] == 400
    browser.cookies.clear()
    assert download(server, private, browser=browser)[0] == 403


def test_saving_private_pair_is_atomic_and_recoverable_with_no_source_in_receipt(edit):
    server, browser, admin, path, draft = edit
    endpoint = path + "/python-code/grading"
    original = admin.python_sources("come2201", draft["draft_id"], 1, "grading")
    solution = '\n# </textarea><script>alert(1)</script>\nprint("정답 파일")\n'
    pair = {"solution": solution, "negative": "pass\n"}
    for invalid in ({"negative": ""}, {"negative": solution}, {"starter": "pass\n"}, {"solution": "a" * 32769}):
        status, _, body = save(server, browser, endpoint, revision=1, save_request="a" * 32, **(pair | invalid))
        assert status == 400 and json.loads(body)["error"]["code"] == "draft_input"
        assert admin.python_sources("come2201", draft["draft_id"], 1, "grading") == original
    status, _, response = save(server, browser, endpoint, revision=1, save_request="a" * 32, **pair)
    receipt = json.loads(response)
    assert status == 200 and receipt["revision"] == 2 and receipt["values"] == {}
    assert "alert(1)" not in response.decode() and "alert(1)" not in browser.get(path).body
    assert admin.python_sources("come2201", draft["draft_id"], 2, "grading") == pair
    assert admin.get_draft("come2201", draft["draft_id"])["tests"] == draft["tests"]
    assert save(server, browser, endpoint, revision=1, save_request="b" * 32, **pair)[0] == 409
    assert download(server, endpoint + "?revision=1", browser=browser)[0] == 409
    status, _, response = recovery(server, browser, path, 1, "a" * 32, "python-code/grading")
    assert status == 200 and json.loads(response)["status"] == "saved" and "alert" not in str(response)
    archive = unzip(download(server, path + "/downloads/grading.zip", browser=browser)[2])
    assert archive["solution/main.py"] == solution.encode()
    assert archive["negative/main.py"] == b"pass\n"


def test_existing_document_and_indentation_preserved_without_private_zip_leak(edit):
    server, browser, admin, path, draft = edit
    admin.upload_zip("come2201", draft["draft_id"], 1, "starter",
                     _archive_files({"main.py": b"pass\n", "notes/tips.txt": b"keep", "README.md": b"original"}))
    endpoint = path + "/python-code/starter"
    fields = dict(starter="if True:\r\n\tprint('연습')\r\n", revision=2, save_request="7" * 32)
    assert save(server, browser, endpoint, **fields)[0] == 400
    assert save(server, browser, endpoint, starter_confirm="yes", **fields)[0] == 200
    archive = unzip(download(server, path + "/downloads/starter.zip", browser=browser)[2])
    assert archive == {"main.py": "if True:\n\tprint('연습')\n".encode(), "notes/tips.txt": b"keep", "README.md": b"original"}
    assert admin.queue_check("come2201", draft["draft_id"], 3, True)["status"] == "queued"
    assert download(server, endpoint + "?revision=3", browser=browser)[0] == 409
    assert save(server, browser, endpoint, starter_confirm="yes", **(fields | {"revision": 3}))[0] == 409


def test_korean_problem_and_tests_keep_separate_limits_on_the_same_endpoint(edit):
    server, browser, admin, path, draft = edit
    description = "예제\n" * 6666 + "끝🐍"
    assert save(server, browser, path, revision=1, title="한국어", description=description.replace("\n", "\r\n"))[0] == 200
    assert admin.get_draft("come2201", draft["draft_id"])["description"] == description
    assert save(server, browser, path, revision=2, description=description + "끝")[0] == 400
    assert save(server, browser, path, revision=2, description="짧은 설명", tests_present="yes",
                test_0_input="가" * 10000)[0] == 413
    assert save(server, browser, path, revision=2, description="가" * 30000)[0] == 413
    assert admin.get_draft("come2201", draft["draft_id"])["revision"] == 2


def test_editor_supports_url_encoded_korean_larger_than_default_limit_only_on_code_routes(edit):
    server, browser, admin, path, draft = edit
    solution, negative = "# " + "가" * 10000, "# " + "나" * 10000
    fields = dict(solution=solution, negative=negative, revision=1, save_request="1" * 32)
    assert save(server, browser, path, **fields)[0] == 413
    assert save(server, browser, path + "/python-code/grading", **fields)[0] == 200
    assert admin.python_sources("come2201", draft["draft_id"], 2, "grading")["negative"] == negative
    nginx = (Path(__file__).resolve().parents[2] / "config/nginx-autograde-portal.conf.example").read_text()
    block = nginx.split("/python-code/(starter|grading)$ {")[1].split("}", 1)[0]
    assert "client_max_body_size 256k;" in block and "access_log off;" in block


@pytest.mark.parametrize(("mode", "language"), [("template", "python"), ("direct", "cpp")])
def test_editor_cannot_replace_a_fixed_or_non_python_assignment(isolated, mode, language):
    server, browser, admin = isolated
    draft = admin.create_draft("come2201", mode=mode, language=language)
    endpoint = BASE + "/drafts/" + draft["draft_id"] + "/python-code/starter"
    assert download(server, endpoint + "?revision=1", browser=browser)[0] == 400
    assert save(server, browser, endpoint, revision=1, save_request="d" * 32, starter="pass", starter_confirm="yes")[0] == 400
    assert admin.get_draft("come2201", draft["draft_id"])["revision"] == 1
