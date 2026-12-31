"""Exercise the installed teacher's first-class ZIP with two synthetic HTTPS sessions."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
import json
import re
import secrets
from urllib.parse import urlsplit
from zipfile import ZipFile

from autograde.instructor_trial_pack import KIT, TYPES, build_bundle
from institution_capacity import _activate_member, _confirm_roster, _login
from seat_publications import MARKS, PRIVATE, _upload

STUDENTS = ("990001", "990002")
DOWNLOAD = "/instructor/trial-kit"


def _attachment(teacher, path, filename, mime):
    web = teacher.server
    origin = urlsplit(web.public_base_url)
    with closing(HTTPSConnection(origin.hostname, origin.port, timeout=30, context=web.demo_tls_context)) as conn:
        conn.request("GET", path, headers={"Cookie": teacher.cookie})
        with conn.getresponse() as response:
            assert response.status == 200, (filename, response.status)
            data = response.read(128 << 10)
            assert 0 < len(data) < 128 << 10
            assert response.getheader("Content-Disposition") == f'attachment; filename="{filename}"'
            assert response.getheader("Content-Type") == mime
            assert "no-store" in response.getheader("Cache-Control", "")
            assert "nosniff" in response.getheader("X-Content-Type-Options", "")
            assert response.getheader("X-Autograde-SHA256") == sha256(data).hexdigest()
            return data


def _downloads(teacher):
    home = teacher.request("/instructor")
    assert b'data-testid="instructor-trial-kit"' in home and f'href="{DOWNLOAD}"'.encode() in home
    data = _attachment(teacher, DOWNLOAD, KIT, "application/zip")
    assert data == build_bundle()
    with ZipFile(BytesIO(data)) as archive:
        assert sorted(archive.namelist()) == sorted(["START.html", *TYPES])
        files = {name: archive.read(name) for name in TYPES}
        for name, mime in TYPES.items():
            path = DOWNLOAD + "?file=" + name
            assert f'href="{path}"'.encode() in home
            assert _attachment(teacher, path, name, mime) == files[name]
    return files, sha256(data).hexdigest()


def _register(demo, teacher, base, course, content):
    assert content.decode("utf-8-sig").splitlines() == ["학번", *STUDENTS]
    path = base + "/registrations"
    csrf = demo["field"](teacher.request(path), "csrf")
    boundary = secrets.token_hex(24)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = (f'{part}"csrf"\r\n\r\n{csrf}\r\n{part}"mode"\r\n\r\nadd\r\n'
            f'{part}"file"; filename="roster.csv"\r\nContent-Type: text/csv\r\n\r\n').encode()
    body += content + f"\r\n--{boundary}--\r\n".encode()
    web = teacher.server
    origin = urlsplit(web.public_base_url)
    with closing(HTTPSConnection(origin.hostname, origin.port, timeout=30, context=web.demo_tls_context)) as conn:
        conn.request("POST", path + "/roster", body, {
            "Origin": web.public_base_url, "Cookie": teacher.cookie,
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with conn.getresponse() as response:
            assert response.status == 200, ("roster", response.status)
            preview = response.read()
    assert "<dt>새 학번</dt><dd>2명</dd>".encode() in preview
    _confirm_roster(demo, teacher, course, csrf, preview, len(STUDENTS))
    pins = {student: secrets.token_hex(12) for student in STUDENTS}
    for student, password in pins.items():
        _activate_member(demo, teacher, web, course, student, password, csrf)
    return pins


def _publish(demo, teacher, base, course, files, portals):
    field = demo["field"]

    def edit(page):
        return {key: field(page, key) for key in ("csrf", "revision")}

    def post(path, **fields):
        return teacher.request(path, form=fields, expected=(303,))

    materials = base + "/materials"
    now = datetime.now(timezone.utc)
    item = post(materials, csrf=field(teacher.request(materials), "csrf"), title="모의 수업 자료",
                instructions="본인 학번을 확인하세요.", opens_at=(now - timedelta(minutes=5)).isoformat(),
                closes_at=(now + timedelta(hours=2)).isoformat())
    assert re.fullmatch(re.escape(materials) + "/mat_[0-9a-f]{32}", item)
    batch = _upload(teacher, item + "/upload-batch", edit(teacher.request(item)),
                    "materials.zip", TYPES["materials.zip"], files["materials.zip"])
    assert re.fullmatch(re.escape(item) + "/batch-review/mbatch_[0-9a-f]{32}", batch)
    review = teacher.request(batch)
    assert "신규 2명".encode() in review and all(f"{s}.pdf".encode() in review for s in STUDENTS)
    assert post(batch + "/apply", csrf=field(review, "csrf"), confirm="yes") == item
    page = teacher.request(item)
    assert all(f"{s}.pdf".encode() in page for s in STUDENTS)

    gradebook = base + "/gradebook"
    fields = dict(csrf=field(teacher.request(gradebook), "csrf"), title="모의 수업 성적",
                  orientation="rows", student_column="학번")
    grades = _upload(teacher, gradebook + "/import", fields, "grades.xlsx",
                     TYPES["grades.xlsx"], files["grades.xlsx"])
    assert re.fullmatch(re.escape(gradebook) + "/gbook_[A-Za-z0-9_-]+", grades)
    workbook = teacher.request(grades)
    assert PRIVATE.encode() in workbook
    selection = dict(edit(workbook), column_column_2="yes", column_column_3="yes")
    preview_path = post(grades + "/preview", **selection)
    assert preview_path.startswith(grades + "?")
    preview = teacher.request(preview_path)
    assert PRIVATE.encode() not in preview and all(marker.encode() in preview for _, marker in MARKS)
    for portal, _ in portals.values():
        draft = portal.request("/student/api/course/" + course)["result"]
        assert draft["gradebook"] is None and draft["materials"]["total"] == 0
    assert post(item + "/publish", **edit(page), confirm="yes") == item
    assert post(grades + "/publish", **selection, preview=field(preview, "preview"), confirm="yes") == grades
    return item.rsplit("/", 1)[1]


def _verify_student(demo, portal, course, index, material, pdf):
    student, other = STUDENTS[index], STUDENTS[1 - index]
    mark, marker = MARKS[index]
    peer = MARKS[1 - index][1]
    assert f"(Seat {student})".encode() in pdf and other.encode() not in pdf
    api = "/student/api/course/" + course
    data = portal.request(api)["result"]
    assert data["student_key"] == student and data["course"]["course_key"] == course
    assert [(item["label"], str(item["value"])) for item in data["gradebook"]["items"]] == [
        ("중간고사", str(mark)), ("개인 확인 문구", marker)]
    item, = data["materials"]["items"]
    path = "/materials/" + material + "/download"
    assert item["filename"] == student + ".pdf" and item["download_path"] == api + path
    request = dict(csrf=data["csrf"], revision=str(item["revision"]), file_revision=str(item["file_revision"]))
    assert portal.request(api + path, form=request) == pdf
    course_path = "/courses/" + course
    listing = portal.request(course_path + "/materials")
    assert (course_path + path).encode() in listing and item["filename"].encode() in listing
    assert portal.request(course_path + path, form=dict(csrf=demo["field"](listing, "csrf"))) == pdf
    results = portal.request(course_path + "/results")
    assert re.findall(rb'<p class="portal-score"[^>]*>([^<]*)</p>', results) == [str(mark).encode(), marker.encode()]
    for response in (listing, results, json.dumps(data, ensure_ascii=False).encode()):
        assert not any(value.encode() in response for value in (other + ".pdf", peer, PRIVATE, "교수자 메모"))


def prepare(app, demo, teacher, base, course):
    """Use only downloaded bytes and HTTPS forms, returning fresh credentials to the grading test."""
    if not __debug__ or not re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", app.web.public_base_url):
        raise RuntimeError("An isolated loopback HTTPS classroom with assertions is required")
    assert teacher.server is app.web and re.fullmatch(r"[a-z0-9_-]+", course)
    assert base == f"/courses/{course}/instructor"
    files, digest = _downloads(teacher)
    pins = _register(demo, teacher, base, course, files["roster.csv"])
    portals = {s: _login(demo, app.web, s, password) for s, password in pins.items()}
    material = _publish(demo, teacher, base, course, files, portals)
    with ZipFile(BytesIO(files["materials.zip"])) as archive:
        assert sorted(archive.namelist()) == [s + ".pdf" for s in STUDENTS]
        for index, student in enumerate(STUDENTS):
            portal, csrf = portals[student]
            _verify_student(demo, portal, course, index, material, archive.read(student + ".pdf"))
            portal.request("/student/api/logout", form=dict(csrf=csrf))
    app.log.update(trial_kit_sha256=digest, trial_downloads=4, roster_activated=2, distinct_pdfs=2,
                   distinct_marks=2, private_column_hidden=True, drafts_hidden=True)
    return pins
