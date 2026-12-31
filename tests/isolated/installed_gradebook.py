"""Exercise a published gradebook across two real portal switches, on synthetic HTTPS only."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import re

from openpyxl import Workbook

import institution_capacity as seats
import seat_publications as publication


STUDENTS = ("990001", "990002")
ATTENDANCE = ("95.0%", "87.5%")
PRIVATE = "STAFF_ATTENDANCE_ONLY"


def _base(app, teacher, course, pins):
    if not __debug__ or not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", app.web.public_base_url):
        raise ValueError("Use an isolated HTTPS trial with assertions enabled")
    if (teacher.server.public_base_url != app.web.public_base_url or set(pins) != set(STUDENTS)
            or not re.fullmatch(r"[a-z0-9_-]{1,96}", course)):
        raise ValueError("Use the two enrolled synthetic students and their instructor")
    return f"/courses/{course}/instructor/gradebook"


def _views(app, demo, course, pins, version):
    """Compare each student's complete public view. Never log or save an individual grade."""
    books = []
    for index, key in enumerate(STUDENTS):
        client, csrf = seats._login(demo, app.web, key, pins[key])
        try:
            view = client.request("/student/api/course/" + course)["result"]
            assert view["student_key"] == key and view["course"]["course_key"] == course
            book = view["gradebook"]
            assert book["version"] == version
            assert re.fullmatch("gbook_[A-Za-z0-9_-]+", book["publication_id"])
            assert set(book) == {"publication_id", "title", "published_at", "version", "items"}
            score, marker = publication.MARKS[index]
            if version == 2:
                assert book["title"] == "출석 확인"
                assert book["items"] == [dict(key="column_2", label="출석률", value=ATTENDANCE[index])]
            else:
                assert book["title"] == "좌석 확인 성적"
                assert book["items"] == [dict(key="column_2", label="중간고사", value=score),
                                         dict(key="column_3", label="개인 확인 문구", value=marker)]
            assert all(tag not in json.dumps(view) for tag in
                       (publication.PRIVATE, PRIVATE, publication.MARKS[1 - index][1]))
            books.append(book)
        finally:
            client.request("/student/api/logout", form={"csrf": csrf})
    assert books[0]["publication_id"] == books[1]["publication_id"]
    return books[0]["publication_id"], sha256(json.dumps(books, sort_keys=True).encode()).hexdigest()


def _workbook():
    with closing(Workbook()) as book:
        book.active.title = "표지"
        book.active.merge_cells("A1:B1")
        book.active["A1"] = "합성 시험"
        sheet = book.create_sheet("학생별 결과")
        sheet.append(["학번", "출석률", "교수자 기록"])
        for row, (key, value) in enumerate(zip(STUDENTS, (0.95, 0.875), strict=True), 2):
            sheet.append([key, value, PRIVATE])
            sheet.cell(row, 2).number_format = "0.0%"
        stream = BytesIO()
        book.save(stream)
    return stream.getvalue()


def _edit(demo, page):
    return {key: demo["field"](page, key) for key in ("csrf", "revision")}


def _review(demo, teacher, path, *, restoring):
    page = teacher.request(path)
    selection = dict(_edit(demo, page), column_column_2="yes")
    if restoring:
        assert "공개본 1에서 복원한 성적표".encode() in page
        assert publication.PRIVATE.encode() not in page and b'name="column_column_4"' not in page
        assert all(f'name="column_column_{i}" value="yes" checked'.encode() in page for i in (2, 3))
        selection["column_column_3"] = "yes"
    else:
        assert PRIVATE.encode() in page
    preview = teacher.request(path + "/preview", form=selection, expected=(303,))
    assert preview.startswith(path + "?")
    review = teacher.request(preview)
    assert b"data-gradebook-withdrawal" in review and b'name="confirm_withdrawal"' in review
    assert all(hidden.encode() not in review for hidden in (PRIVATE, publication.PRIVATE))
    visible = [marker for _, marker in publication.MARKS] if restoring else ATTENDANCE
    assert all(tag.encode() in review for tag in visible)
    return dict(selection, preview=demo["field"](review, "preview"), confirm="yes", confirm_withdrawal="yes")


def original(app, demo, teacher, course, pins):
    """After seat_publications.publish, capture both student views on the old installation."""
    base = _base(app, teacher, course, pins)
    prior = _views(app, demo, course, pins, 1)
    assert publication.PRIVATE.encode() in teacher.request(base + "/" + prior[0])
    return prior


def stage(app, demo, teacher, course, pins, prior):
    """Publish the percentage sheet, then copy the earlier public columns into a private draft."""
    base = _base(app, teacher, course, pins)
    assert _views(app, demo, course, pins, 1) == prior
    fields = dict(csrf=demo["field"](teacher.request(base), "csrf"), title="출석 확인",
                  orientation="rows", sheet_name="학생별 결과", student_column="학번")
    path = publication._upload(teacher, base + "/import", fields, "attendance.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _workbook())
    assert re.fullmatch(re.escape(base) + "/gbook_[A-Za-z0-9_-]+", path)
    form = _review(demo, teacher, path, restoring=False)
    assert teacher.request(path + "/publish", form=form, expected=(303,)) == path
    current = _views(app, demo, course, pins, 2)
    assert path == base + "/" + current[0]
    old = base + "/" + prior[0]
    assert (old + "#restore-gradebook").encode() in teacher.request(base)
    page = teacher.request(old)
    assert (old + "/restore").encode() in page and publication.PRIVATE.encode() in page
    draft = teacher.request(old + "/restore", form=dict(_edit(demo, page), confirm="yes"), expected=(303,))
    assert re.fullmatch(re.escape(base) + "/gbook_[A-Za-z0-9_-]+", draft) and draft not in (old, path)
    _review(demo, teacher, draft, restoring=True)
    assert _views(app, demo, course, pins, 2) == current
    return draft, current


def publish(app, demo, teacher, course, pins, draft):
    """Re-open the private draft after the service restarts. Use a fresh signed review."""
    base = _base(app, teacher, course, pins)
    path, current = draft
    assert re.fullmatch(re.escape(base) + "/gbook_[A-Za-z0-9_-]+", path)
    assert _views(app, demo, course, pins, 2) == current
    form = _review(demo, teacher, path, restoring=True)
    assert teacher.request(path + "/publish", form=form, expected=(303,)) == path
    restored = _views(app, demo, course, pins, 3)
    assert path == base + "/" + restored[0]
    return restored


def rollback(app, demo, teacher, course, pins, restored):
    """The old program must read the exact new publication and keep private marks hidden."""
    base = _base(app, teacher, course, pins)
    assert _views(app, demo, course, pins, 3) == restored
    path = base + "/" + restored[0]
    page = teacher.request(path)
    assert (path + "/hide").encode() in page and publication.PRIVATE.encode() not in page
    return dict(versions=[1, 2, 3], students=2, hidden_columns_excluded=True, percent_verified=True,
                private_draft_preserved=True, republished=True, unchanged_after_rollback=True)
