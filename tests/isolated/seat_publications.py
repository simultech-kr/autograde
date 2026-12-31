"""Publish synthetic seat-specific data through an isolated installation's HTTPS forms."""
import re
import secrets
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection
from io import BytesIO
from urllib.parse import urlsplit

from openpyxl import Workbook

MARKS = ((72, "SEAT_ALPHA"), (98, "SEAT_BRAVO"))
PRIVATE = "FACULTY_ONLY"
MATERIAL_TITLE = "Observer 패턴 실습 안내"
REPORT_TITLE = "실습 관찰"


def pdf(student):
    """Return a deterministic, readable one-page PDF for byte-for-byte checks."""
    if not re.fullmatch(r"[0-9]{4,20}", student):
        raise ValueError("Expected a synthetic numeric student key")
    stream = f"BT /F1 18 Tf 40 240 Td (Seat {student}) Tj ET\n".encode()
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 360 300] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>"),
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    )
    body = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(body)
    size = len(objects) + 1
    body.extend(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        body.extend(f"{offset:010d} 00000 n \n".encode())
    body.extend(f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(body)


def _workbook(students):
    with closing(Workbook()) as book:
        book.active.append(["학번", "중간고사", "개인 확인 문구", "교수자 메모"])
        for student, (score, marker) in zip(students, MARKS, strict=True):
            book.active.append([student, score, marker, PRIVATE])
        stream = BytesIO()
        book.save(stream)
    return stream.getvalue()


def _upload(teacher, path, fields, filename, media, data):
    boundary = secrets.token_hex(24)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = "".join(f'{part}"{key}"\r\n\r\n{v}\r\n' for key, v in fields.items()).encode()
    body += f'{part}"file"; filename="{filename}"\r\nContent-Type: {media}\r\n\r\n'.encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    web = teacher.server
    origin = urlsplit(web.public_base_url)
    with closing(HTTPSConnection(origin.hostname, origin.port, timeout=30, context=web.demo_tls_context)) as client:
        client.request("POST", path, body, {
            "Origin": web.public_base_url, "Cookie": teacher.cookie,
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with client.getresponse() as reply:
            assert reply.status == 303, (path, reply.status)
            return reply.getheader("Location")


def publish(app, demo, teacher, base, course, assignment, students):
    """Use the granted instructor session and the already published Python assignment."""
    if not __debug__:
        raise RuntimeError("Seat verification requires assertions")
    origin = urlsplit(app.web.public_base_url)
    assert origin.scheme == "https" and origin.hostname == "127.0.0.1" and origin.port
    assert teacher.server.public_base_url == app.web.public_base_url
    assert re.fullmatch(r"[a-z0-9_-]+", course) and base == f"/courses/{course}/instructor"
    assert re.fullmatch(r"[A-Za-z0-9_-]+", assignment)
    assert len(students) == len(set(students)) == 2
    files = {student + ".pdf": pdf(student) for student in students}
    field = demo["field"]

    def edit(page):
        return {key: field(page, key) for key in ("csrf", "revision")}

    def post(path, fields):
        return teacher.request(path, form=fields, expected=(303,))

    materials = base + "/materials"
    now = datetime.now(timezone.utc)
    material = post(materials, {
        "csrf": field(teacher.request(materials), "csrf"), "title": MATERIAL_TITLE, "instructions": "개인별 실습 안내",
        "opens_at": (now - timedelta(minutes=5)).isoformat(), "closes_at": (now + timedelta(hours=2)).isoformat()})
    assert re.fullmatch(re.escape(materials) + "/mat_[0-9a-f]{32}", material)
    for name, data in files.items():
        target = _upload(teacher, material + "/upload", edit(teacher.request(material)), name, "application/pdf", data)
        assert target == material
    page = teacher.request(material)
    assert all(name.encode() in page for name in files)
    assert post(material + "/publish", dict(edit(page), confirm="yes")) == material

    gradebook = base + "/gradebook"
    fields = {"csrf": field(teacher.request(gradebook), "csrf"), "title": "좌석 확인 성적",
                  "orientation": "rows", "student_column": "학번"}
    grades = _upload(teacher, gradebook + "/import", fields, "seat.xlsx",
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _workbook(students))
    assert re.fullmatch(re.escape(gradebook) + "/gbook_[A-Za-z0-9_-]+", grades)
    page = teacher.request(grades)
    assert PRIVATE.encode() in page
    selection = dict(edit(page), column_column_2="yes", column_column_3="yes")
    preview = post(grades + "/preview", selection)
    assert preview.startswith(grades + "?")
    page = teacher.request(preview)
    assert PRIVATE.encode() not in page and all(marker.encode() in page for _, marker in MARKS)
    assert post(grades + "/publish", dict(selection, preview=field(page, "preview"), confirm="yes")) == grades
    assert (grades + "/hide").encode() in teacher.request(grades)

    report = base + "/assignments/" + assignment + "/reports"
    result = post(report, dict(edit(teacher.request(report)), state="on", b1_title=REPORT_TITLE, b1_order="1",
                               b1_prompt="실행 결과를 설명하세요.", b1_required="yes"))
    assert result == report + "#report-status"
    page = teacher.request(report)
    assert b'<option value="on" selected>' in page and REPORT_TITLE.encode() in page
    return {"material_id": material.rsplit("/", 1)[1], "publication_id": grades.rsplit("/", 1)[1], "report_enabled": True}
