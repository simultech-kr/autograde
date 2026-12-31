"""Check real teacher and student HTTPS views between two isolated Ubuntu guests.

Run before shutdown on the source after boot_lesson.before, then on the new
host before boot_lesson.after. Only the existing private synthetic handover
file is used. The test creates no additional assignment or grade attempt.
"""
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time
from types import ModuleType
from urllib.parse import parse_qs, urlsplit

HOME = Path("/home/ubuntu")
LESSON = "89051852b0418641279b6f15b2ec176bf5877f0372f497a3754a94f10f7d38f1"
OWNER, OTHER = "990001", "990002"
MARKS = {OWNER: (0, None), OTHER: (87, 9.5)}
NOTE = "synthetic-instructor-only"
TEACHER = "transferteacher"


def load_lesson():
    # -IB deliberately omits the home directory from the module search path.
    code = (HOME / "boot_lesson.py").read_bytes()
    assert sha256(code).hexdigest() == LESSON
    lesson = ModuleType("boot_lesson")
    exec(compile(code, "boot_lesson.py", "exec"), lesson.__dict__)
    return lesson


def instructor(lesson, saved, before):
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.instructor_sessions import totp

    if before:
        saved["password"] = secrets.token_urlsafe(24)
        store = InstructorIdentityStore(lesson.DATA / "instructor-identities.sqlite3")
        store.create(TEACHER, "합성 인수 시험", "admin", saved["password"])
    else:
        # Wait for a new factor rather than reusing the enrollment counter.
        # The guest clocks are independent and neither may be adjusted.
        until = time.monotonic() + 65
        while int(time.time()) // 30 <= saved["counter"]:
            if time.monotonic() >= until:
                raise TimeoutError("Guest clock")
            time.sleep(.25)
    teacher = lesson.Client()
    request = teacher.request
    login = "/instructor/login"
    csrf = lesson.field(request(login))
    factor = "" if before else totp(saved["seed"], int(time.time()) // 30)
    path = request(login, status=303, form=dict(csrf=csrf, username=TEACHER,
                   password=saved["password"], factor=factor))
    if before:
        assert path == "/instructor/account"
        setup = request(path + "/mfa", form=dict(csrf=lesson.field(request(path))))
        saved["seed"] = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
        saved["counter"] = int(time.time()) // 30
        result = request(path + "/mfa/confirm", form=dict(csrf=lesson.field(setup),
                         factor=totp(saved["seed"], saved["counter"])))
        assert result.count(b"RC-") == 8
    else:
        assert path == "/instructor"
    return teacher


def students(lesson, pins):
    portals = {}
    for key, pin in pins.items():
        client = lesson.Client()
        member = client.student("login", student_key=key, password=pin, csrf=client.student("bootstrap")["csrf"])
        assert member["student"] == {"student_key": key, "verified": True}
        portals[key] = (client, member["csrf"])
    return portals


def book(grades, course, title, current):
    from openpyxl import Workbook

    content = BytesIO()
    workbook = Workbook()
    try:
        workbook.active.append(["학번", "중간고사", "출석", "교수자 메모"])
        for key, values in MARKS.items():
            workbook.active.append([key, *(values if current else (42, 3)), NOTE + key])
        workbook.save(content)
    finally:
        workbook.close()
    return grades.import_workbook(course, content.getvalue(), "transfer.xlsx", title=title)


def publish(grades, course, draft):
    return grades.publish(course, draft["draft_id"], draft["revision"],
                          selected_columns=["column_2", "column_3"], reviewed_id=draft["review_id"])


def pdf(key):
    return b"%PDF-1.4\n% synthetic file " + key.encode("ascii") + b"\n%%EOF\n"


def material(files, course, key, *, archive=False):
    now = datetime.now(timezone.utc)
    record = files.create(course, title="철회할 자료" if archive else "개인 자료",
                          opens_at=now - timedelta(hours=2), closes_at=now + timedelta(days=2), actor=TEACHER)
    mid = record["material_id"]
    record = files.upload(course, mid, revision=record["revision"], data=pdf("retired" if archive else key),
                          filename=key + ".pdf", actor=TEACHER)
    record = files.publish(course, mid, revision=record["revision"], actor=TEACHER)
    if archive:
        record = files.archive(course, mid, revision=record["revision"], actor=TEACHER)
    return [mid, record["revision"]]


def setup(grades, files, course, portals, saved):
    previous = publish(grades, course, book(grades, course, "철회한 성적", False))
    route = "course/" + course
    for client, _ in portals.values():
        assert client.student(route)["gradebook"]["publication_id"] == previous["draft_id"]
    grades.hide(course, previous["draft_id"], previous["revision"])
    for client, _ in portals.values():
        assert client.student(route)["gradebook"] is None
    live = publish(grades, course, book(grades, course, "확정 성적", True))
    draft = book(grades, course, "미공개 성적", False)
    saved["books"] = {item["draft_id"]: status for item, status in
                      ((previous, "hidden"), (live, "published"), (draft, "draft"))}
    saved["live"] = live["draft_id"]
    saved["materials"] = {key: material(files, course, key) for key in MARKS}
    saved["archived"] = material(files, course, OWNER, archive=True)


def verify(course, portals, saved, before):
    for key, peer in ((OWNER, OTHER), (OTHER, OWNER)):
        client, _ = portals[key]
        selected = client.student("course/" + course)
        assert selected["student_key"] == key
        marks = selected["gradebook"]
        assert marks["publication_id"] == saved["live"] and marks["title"] == "확정 성적"
        assert marks["items"] == [
            {"key": "column_2", "label": "중간고사", "value": MARKS[key][0]},
            {"key": "column_3", "label": "출석", "value": MARKS[key][1]},
        ]
        listing = selected["materials"]
        item, = listing["items"]
        assert listing["total"] == 1 and item["requested"] is (not before)
        visible = json.dumps([marks, listing])
        assert NOTE not in visible and peer + ".pdf" not in visible
        assert [item["id"], item["revision"]] == saved["materials"][key]
        assert item["filename"] == key + ".pdf" and item["availability"] == "open"
        csrf = selected["csrf"]
        result = client.request(item["download_path"], form=dict(csrf=csrf, revision=item["revision"],
                                                                 file_revision=item["file_revision"]))
        assert result == pdf(key)
        # Challenge each boundary with the exact current revision and the
        # authorized viewer's CSRF, so a stale token cannot mask a disclosure.
        for mid, revision in (saved["materials"][peer], saved["archived"]):
            url = f"/student/api/course/{course}/materials/{mid}/download"
            denied = client.request(url, status=404, form=dict(csrf=csrf, revision=revision, file_revision=1))
            assert denied["error"]["code"] == "not_found"


def semester(teacher, base):
    root = base + "/semester-results"
    digests = set()
    for policy in ("latest", "best"):
        page = teacher.request(root + "?policy=" + policy).decode()
        links = []
        for text in re.findall(r'href="([^"]+)"', page):
            url = unescape(text)
            path = urlsplit(url)
            query = parse_qs(path.query)
            if path.path == root + "/grades.csv" and query.get("scope") == ["all"]:
                assert url.startswith(root + "/grades.csv?") and query["policy"] == [policy] and query["snapshot"]
                links.append(url)
        link, = links
        raw = teacher.request(link)
        header, first, second = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        assert len(header) == len(first) == len(second) == 4
        assert header[:2] == ["학번", "이름"] and header[2] and header[3] == "총점"
        assert first[0] == OWNER and float(first[2]) == float(first[3]) == 60
        assert second[0] == OTHER and second[2:] == ["", ""] and NOTE.encode() not in raw
        digests.add(sha256(raw).hexdigest())
    result, = digests
    return result


def trial(phase):
    assert phase in ("before", "after")
    lesson = load_lesson()
    boot = lesson.guard()
    before = phase == "before"
    with os.fdopen(os.open(lesson.HANDOVER, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK), "r+b") as out:
        meta = os.fstat(out.fileno())
        assert stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid()
        assert stat.S_IMODE(meta.st_mode) == 0o600 and os.path.samestat(meta, lesson.HANDOVER.lstat())
        assert 0 < meta.st_size < 4096
        handover = json.load(out)
        assert (boot == handover["boot"]) is before and ("transfer" not in handover) is before
        assert handover["first"][1] == 60 and lesson.STUDENT == OWNER
        course = handover["course"]
        assert re.fullmatch("[a-z0-9_-]+", course)
        base = f"/courses/{course}/instructor"
        saved = handover.setdefault("transfer", {})
        teacher = instructor(lesson, saved, before)
        if before:
            saved["other"] = secrets.token_hex(12)
            lesson.STUDENT = OTHER
            try:
                lesson.enroll(teacher, base, course, saved["other"])
            finally:
                lesson.STUDENT = OWNER
        portals = students(lesson, {OWNER: handover["pin"], OTHER: saved["other"]})
        from autograde.course_gradebook import CourseGradebook
        from autograde.platform_state import PlatformStateStore
        from autograde.student_materials import StudentMaterialService
        state = PlatformStateStore(lesson.DATA / "state.sqlite3", initialize=False)
        grades = CourseGradebook(state)
        files = StudentMaterialService(state, lesson.DATA / "student-materials")
        if before:
            setup(grades, files, course, portals, saved)
        assert {row["draft_id"]: row["status"] for row in grades.list_for_instructor(course)} == saved["books"]
        verify(course, portals, saved, before)
        for key, (mid, _) in saved["materials"].items():
            requests = {r["student_key"]: r["request_count"] for r in files.receipts(course, mid)}
            assert requests == {student: (1 if before else 3) if key == student else 0 for student in MARKS}
        result = semester(teacher, base)
        for client, csrf in portals.values():
            client.student("logout", csrf=csrf)
        teacher.request("/instructor/logout", status=303, form=dict(csrf=lesson.field(teacher.request(base))))
        if before:
            saved["csv"] = result
            raw = json.dumps(handover, separators=(",", ":")).encode()
            assert len(raw) < 4096 and os.path.samestat(meta, lesson.HANDOVER.lstat())
            out.seek(0)
            out.write(raw)
            out.truncate()
            out.flush()
            os.fsync(out.fileno())
        else:
            assert result == saved["csv"]
    return {"csv_sha256": result, "grades": True, "materials": True, "withdrawn": True,
            "cross_student_denied": True, "mfa": True}


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(trial(sys.argv[1]), separators=(",", ":")), flush=True)
    except Exception as error:
        frame, lines = error.__traceback__, []
        while frame:
            if frame.tb_frame.f_code.co_filename in (__file__, "boot_lesson.py"):
                lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("Transfer lesson", type(error).__name__, ",".join(lines), file=sys.stderr)
        sys.exit(1)


def access_after_backup():
    """Legitimate additional downloads from the synthetic roster, no bytes changed."""
    lesson = load_lesson()
    current = lesson.guard()
    saved = json.loads(lesson.HANDOVER.read_bytes())
    assert saved["boot"] == current
    from autograde.platform_state import PlatformStateStore
    from autograde.student_materials import StudentMaterialService
    state = PlatformStateStore(lesson.DATA / "state.sqlite3", initialize=False)
    service = StudentMaterialService(state, lesson.DATA / "student-materials")
    course = saved["course"]
    for key, (mid, _) in saved["transfer"]["materials"].items():
        with state._connection() as db:
            student, = db.execute("SELECT id FROM platform_students WHERE student_key=?", (key,)).fetchone()
        assert service.download(course, mid, student).read_bytes() == pdf(key)
