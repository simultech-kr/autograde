"""Check two instructor-issued exam PDFs and their request histories across a move."""
from datetime import datetime, timedelta, timezone
import re


def _pdf(label):
    """Deterministic one-page synthetic paper; no personal data or extra tools."""
    text = f"BT /F1 14 Tf 70 700 Td (Practice exam - {label}) Tj ET\n".encode()
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(text) + text + b"endstream",
    )
    pdf = b"%PDF-1.4\n"
    xref = b"xref\n0 6\n0000000000 65535 f \n"
    for index, obj in enumerate(objects, 1):
        xref += b"%010d 00000 n \n" % len(pdf)
        pdf += b"%d 0 obj\n" % index + obj + b"\nendobj\n"
    return pdf + xref + b"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n%d\n%%%%EOF\n" % len(pdf)


def _upload(lesson, teacher, path, data):
    page = teacher.request(path)
    marker = b"--autograde-guest-exam"
    parts = [b'Content-Disposition: form-data; name="%s"\r\n\r\n%s'
             % (key.encode(), lesson.field(page, key).encode()) for key in ("csrf", "revision")]
    parts.append(b'Content-Disposition: form-data; name="file"; filename="exam.pdf"\r\n'
                 b'Content-Type: application/pdf\r\n\r\n' + data)
    body = b"".join(marker + b"\r\n" + part + b"\r\n" for part in parts) + marker + b"--\r\n"
    headers = {**teacher.headers, "Origin": "https://127.0.0.1:20010",
               "Content-Type": "multipart/form-data; boundary=autograde-guest-exam"}
    conn = lesson.HTTPSConnection("127.0.0.1", teacher.port, timeout=30, context=teacher.context)
    try:
        conn.request("POST", path + "/upload", body, headers)
        with conn.getresponse() as response:
            assert response.status == 303 and response.getheader("Location") == path
    finally:
        conn.close()


def _change(lesson, teacher, path, operation):
    page = teacher.request(path)
    form = dict(csrf=lesson.field(page), revision=lesson.field(page, "revision"), confirm="yes")
    assert teacher.request(path + "/" + operation, form=form, status=303) == path
    return int(form["revision"]) + 1


def _publish(lesson, teacher, base, label):
    now = datetime.now(timezone(timedelta(hours=9)))
    form = dict(csrf=lesson.field(teacher.request(base)), title="Practice exam " + label,
                instructions="Read the practice paper.",
                opens_at=(now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                closes_at=(now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"))
    path = teacher.request(base, form=form, status=303)
    assert re.fullmatch(re.escape(base) + r"/ep_[0-9a-f]{32}", path)
    _upload(lesson, teacher, path, _pdf(label))
    assert teacher.request(path + "/download") == _pdf(label)
    return [path.rsplit("/", 1)[1], _change(lesson, teacher, path, "publish")]


def _history(teacher, path, portals, count):
    # Instructor history is a per-student request count, not proof of attendance.
    page = teacher.request(path).decode()
    rows = re.findall(r'<tr role="row">(.*?)</tr>', page.split("<tbody", 1)[1], re.S)
    cells = [re.findall(r'<div class="cell-value">(.*?)</div>', row, re.S) for row in rows]
    assert len(cells) == len(portals)
    assert {row[0]: row[-1] for row in cells} == dict.fromkeys(portals, str(count))


def _receive(course, portals, label, paper, withdrawn=None):
    prefix = f"/student/api/course/{course}/exam-papers/"
    for key, (client, _) in portals.items():
        page = client.student("course/" + course)
        assert page["student_key"] == key and not page["materials"]["truncated"]
        item, = [x for x in page["materials"]["items"] if x["kind"] == "exam"]
        assert [item["id"], item["revision"]] == paper
        assert item["title"] == "Practice exam " + label and item["availability"] == "open"
        assert item["filename"] == paper[0] + ".pdf" and item["file_revision"] == 1
        assert item["download_path"] == prefix + paper[0] + "/download"
        form = dict(csrf=page["csrf"], revision=paper[1], file_revision=1)
        assert client.request(item["download_path"], form=form) == _pdf(label)
        if withdrawn:
            # Use the current archived revision so a stale pin cannot hide a disclosure.
            form["revision"] = withdrawn[1]
            result = client.request(prefix + withdrawn[0] + "/download", form=form, status=404)
            assert result["error"]["code"] == "not_found"


def exercise(lesson, teacher, course, portals, saved, before):
    """Run after the material checks, using the existing authenticated clients."""
    assert __debug__ and len(portals) == 2 and ("exam" not in saved) is before
    base = f"/courses/{course}/instructor/exam-papers"
    if before:
        old = _publish(lesson, teacher, base, "withdrawn")
        _receive(course, portals, "withdrawn", old)
        old[1] = _change(lesson, teacher, base + "/" + old[0], "archive")
        saved["exam"] = {"live": _publish(lesson, teacher, base, "live"), "withdrawn": old}
    papers = saved["exam"]
    assert set(papers) == {"live", "withdrawn"} and papers["live"][0] != papers["withdrawn"][0]
    for label, (identifier, revision) in papers.items():
        assert re.fullmatch(r"ep_[0-9a-f]{32}", identifier) and type(revision) is int and revision > 0
        path = base + "/" + identifier
        assert teacher.request(path + "/download") == _pdf(label)
        _history(teacher, path, portals, 0 if before and label == "live" else 1)
    _receive(course, portals, "live", papers["live"], papers["withdrawn"])
    _history(teacher, base + "/" + papers["live"][0], portals, 1 if before else 2)
    _history(teacher, base + "/" + papers["withdrawn"][0], portals, 1)
    return True
