"""Synthetic gradebook and semester checks for the live institution recovery drill."""
from contextlib import closing
import csv
from hashlib import sha256
from html import unescape
import http.client
from io import BytesIO, StringIO
import json
import re
import secrets
from urllib.parse import urlsplit
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook


_MARKS = {"990001": (0, None), "990002": (87, 9.5), "990003": (45, 0)}
_NOTE = "synthetic-faculty-only"


def _upload(teacher, endpoint, csrf):
    book = Workbook()
    try:
        book.active.append(["학번", "중간고사", "출석", "교수자 메모"])
        for key, (exam, attendance) in _MARKS.items():
            book.active.append([key, exam, attendance, _NOTE + "-" + key])
        output = BytesIO()
        book.save(output)
    finally:
        book.close()
    boundary = secrets.token_hex(24)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = (f'{part}"csrf"\r\n\r\n{csrf}\r\n{part}"title"\r\n\r\n학기 정산 실험\r\n'
            f'{part}"file"; filename="before.xlsx"\r\n'
            'Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n').encode()
    body += output.getvalue() + f'\r\n--{boundary}--\r\n'.encode()
    web = teacher.server
    origin = urlsplit(web.public_base_url)
    assert origin.scheme == "https" and origin.hostname == "127.0.0.1"
    with closing(http.client.HTTPSConnection(origin.hostname, origin.port, timeout=30,
                                             context=web.demo_tls_context)) as connection:
        connection.request("POST", endpoint + "/import", body,
                           {"Origin": web.public_base_url, "Cookie": teacher.cookie,
                            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with connection.getresponse() as response:
            assert response.status == 303, response.status
            path = response.getheader("Location")
    assert re.fullmatch(re.escape(endpoint) + "/gbook_[A-Za-z0-9_-]+", path)
    return path


def verify_student(portal, course, student, publication_id):
    record = portal.request(f"/student/api/course/{course}")["result"]
    assert record["student_key"] == student
    book = record["gradebook"]
    assert book["publication_id"] == publication_id and book["version"] == 1
    assert book["title"] == "학기 정산 실험" and _NOTE not in str(book)
    exam, attendance = _MARKS[student]
    assert book["items"] == [
        {"key": "column_2", "label": "중간고사", "value": exam},
        {"key": "column_3", "label": "출석", "value": attendance},
    ]
    return book


def publish_before_upgrade(demo, teacher, portal, course, *, preview_required=False):
    """Publish two columns on the old server, checking privacy defaults before backup."""
    endpoint = f"/courses/{course}/instructor/gradebook"
    csrf = demo["field"](teacher.request(endpoint), "csrf")
    path = _upload(teacher, endpoint, csrf)
    page = teacher.request(path)
    columns = re.findall(rb'<input type="checkbox" name="column_column_\d+"[^>]*>', page)
    assert len(columns) == 3 and not any(b"checked" in col for col in columns)
    selection = dict(csrf=csrf, revision=demo["field"](page, "revision"),
                     column_column_2="yes", column_column_3="yes")
    preview = teacher.request(path + "/preview", form=selection, expected=(303,))
    assert preview.startswith(path + "?")
    page = teacher.request(preview)
    assert _NOTE.encode() not in page
    if preview_required:
        selection["preview"] = demo["field"](page, "preview")
    assert teacher.request(path + "/publish", form=dict(selection, confirm="yes"), expected=(303,)) == path
    record = verify_student(portal, course, "990001", path.split("/")[-1])
    print("Prior HTTPS · three grade rows, default private columns, explicit selection, zero and blank", flush=True)
    return record


def verify_after_upgrade(teacher, portal, course, baseline, *, restored):
    """Read the old publication and compare the new export with actual graded retry state."""
    assert verify_student(portal, course, "990001", baseline["publication_id"]) == baseline
    endpoint = f"/courses/{course}/instructor"
    review = teacher.request(endpoint + "/gradebook/" + baseline["publication_id"])
    assert all((_NOTE + "-" + key).encode() in review for key in _MARKS)
    base = endpoint + "/semester-results"
    page = teacher.request(base + "?policy=best").decode()
    link, = (unescape(address) for address in re.findall('href="([^"]+)"', page)
             if address.startswith(base + "/gradebook.xlsx?") and "scope=all" in address)
    with closing(load_workbook(BytesIO(teacher.request(link)), read_only=True)) as results:
        header, *rows = results.active.values
    assert len(header) == 3 and header[0] == "학번" and header[2] == "총점"
    assert len(rows) == 3 and sorted(rows) == [
        ("990001", 100, 100), ("990002", 100, 100),
        ("990003", 100, 100) if restored else ("990003", 60, 60),
    ]
    print("Restored" if restored else "Upgraded", "HTTPS · Excel selected columns and assignment totals verified",
          flush=True)


def preview_scores(demo, teacher, course):
    """Post the same controls a teacher would use, including the signed form."""
    field = demo["field"]
    base = f"/courses/{course}/instructor"
    url = base + "/semester-results"
    page = teacher.request(url + "?policy=best")
    create = dict(csrf=field(page, "csrf"), policy="best", snapshot=field(page, "snapshot"), mode="all")
    path = teacher.request(url + "/gradebook", form=create, expected=(303,))
    assert re.fullmatch(re.escape(base) + "/gradebook/gbook_[A-Za-z0-9_-]+", path)
    return _preview_draft(demo, teacher, path)


def _preview_draft(demo, teacher, path):
    field = demo["field"]
    draft = teacher.request(path)
    assert b"data-semester-merge" in draft and _NOTE.encode() in draft
    names = re.findall(rb'<input type="checkbox" name="(column_column_\d+)"[^>]* checked', draft)
    assert {n.decode() for n in names} == {f"column_column_{n}" for n in (2, 3, 5, 6)}
    selection = dict(csrf=field(draft, "csrf"), revision=field(draft, "revision"),
                     **{n.decode(): "yes" for n in names})
    location = teacher.request(path + "/preview", form=selection, expected=(303,))
    assert location.startswith(path + "?")
    preview = teacher.request(location)
    assert _NOTE.encode() not in preview and "실습 합계".encode() in preview
    return path, dict(selection, preview=field(preview, "preview"), confirm="yes")


def review_again(demo, teacher, portal, course, previous, marks):
    """Recover a .38 private semester draft, without reusing its previous MFA session's approval."""
    path, old = previous
    _, current = _preview_draft(demo, teacher, path)
    assert current["csrf"] != old["csrf"] and current["preview"] != old["preview"]
    assert dict(old, csrf=current["csrf"], preview=current["preview"]) == current
    denied = teacher.request(path + "/publish", form=dict(current, preview=old["preview"]), expected=(409,))
    assert "이번 요청으로 공개된 점수는 없습니다.".encode() in denied
    assert verify_student(portal, course, "990001", marks["publication_id"]) == marks
    print("Upgraded HTTPS · previous draft and choices preserved · cross-session preview rejected 409", flush=True)
    return path, current


def latest_work(teacher, trial, source, recipients, retries):
    """Compare all latest code and grades with submitted bytes, not just the score shown on screen."""
    from institution_capacity_export import _download, _object

    instructor = source / "src/autograde/workshops/python_bicycle/instructor"
    answer = (instructor / "solution.py").read_bytes()
    partial = (instructor / "partial.py").read_bytes()
    expected = {"990001": (trial.final, trial.final_digest, 2, 100, answer)}
    for number, key in enumerate(("990002", "990003"), 1):
        record = retries.get(key, recipients[key][2])
        version, score, data = ((2, 100, answer + f"\n# retry {key}\n".encode()) if key in retries else
                                (1, 60, partial + f"\n# sample {number}\n".encode()))
        expected[key] = (record["submission_id"], record["result"]["source_sha256"], version, score, data)
    grades, archive = _download(teacher, f"/courses/{trial.course}/instructor/semester-results", "latest")
    reader = csv.reader(StringIO(grades.decode("utf-8-sig"), newline=""), strict=True)
    with ZipFile(BytesIO(archive)) as files:
        assert len(set(files.namelist())) == len(files.namelist()) == 2 + 3 * len(expected)
        assert files.read("grades.csv") == grades
        manifest = json.loads(files.read("manifest.json"), object_pairs_hook=_object)
        assert manifest["course_key"] == trial.course and manifest["policy"] == "latest"
        column, = manifest["assignments"]
        assert column["assignment_id"] == trial.assignment
        assert next(reader) == ["학번", "이름", column["title"], "총점"]
        assert sorted((k, float(score), float(total)) for k, _, score, total in reader) == sorted(
            (k, score, score) for k, (_, _, _, score, _) in expected.items())
        for student in manifest["students"]:
            receipt, digest, version, score, code = expected.pop(student["student_key"])
            item, = student["cells"]
            assert item["submission_id"] == item["latest"]["submission_id"] == receipt
            assert item["source_digest"] == digest and item["version"] == version and item["score"] == score
            assert files.read(item["directory"] + "/main.py") == code
        assert not expected and manifest.pop("as_of")
    print("HTTPS · three submitted sources, receipt IDs, versions, digests and grade exports matched", flush=True)
    return sha256(grades + json.dumps(manifest, sort_keys=True).encode()).digest()


def publish_scores(demo, teacher, portal, course, marks, earlier):
    stale_path, stale_fields = earlier
    denied = teacher.request(stale_path + "/publish", form=stale_fields, expected=(409,))
    assert "최신 정산에서 다시 반영".encode() in denied
    assert verify_student(portal, course, "990001", marks["publication_id"]) == marks
    path, fields = preview_scores(demo, teacher, course)
    assert teacher.request(path + "/publish", form=fields, expected=(303,)) == path
    publication = path.split("/")[-1]
    verify_merged(portal, course, "990001", publication)
    verify_notes(teacher, course, publication)
    print("Upgraded HTTPS · stale gradebook refused 409, fresh review published v2 with exam and assignment scores",
          flush=True)
    return publication


def verify_merged(portal, course, student, publication):
    result = portal.request(f"/student/api/course/{course}")["result"]
    assert result["student_key"] == student
    book = result["gradebook"]
    assert book["publication_id"] == publication and book["version"] == 2 and _NOTE not in str(book)
    items = book["items"]
    assert [item["key"] for item in items] == [f"column_{n}" for n in (2, 3, 5, 6)]
    assert [item["value"] for item in items] == [*_MARKS[student], 100, 100]
    assert items[-1]["label"] == "실습 합계"


def verify_notes(teacher, course, publication):
    page = teacher.request(f"/courses/{course}/instructor/gradebook/" + publication)
    assert all((_NOTE + "-" + key).encode() in page for key in _MARKS)

