"""Two observed HTTPS submission waves on a disposable Mac gradebook installation."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from html import unescape
from io import BytesIO
import os
import re
import sys
import tarfile
from threading import Barrier
import time
from types import SimpleNamespace

from openpyxl import load_workbook

import check_rubric_installation as kit
from check_installed_class import _course
import institution_capacity as ide
from institution_capacity_export import verify_exports
import institution_web_capacity as web
import mixed_class as mixed
import python_class_load as load
from seat_publications import _upload


def _guard(app):
    # qa_run.attempt(mac_grading=True) must own work-*/server directly so it
    # can recognize an empty Docker mount even if macOS still holds it open.
    stage = app.stage
    if (not __debug__ or sys.platform != "darwin" or os.getuid() != os.geteuid() or os.getuid() == 0
            or not re.fullmatch(r"/private/tmp/aglab\.[A-Za-z0-9]{8}/[A-Za-z0-9_-]+/work-[a-z0-9_]{8}", str(stage))
            or app.root != stage / "server" or (app.root / "data").resolve(strict=True) != app.root / "data"
            or mixed.N != 40):
        raise ValueError("Use the fresh private Mac installation under qa_run.attempt")
    for folder in (stage, stage.parent, stage.parent.parent):
        info = folder.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("The class load trial requires private working directories")
    urls = {app.web.public_base_url, app.api.public_base_url}
    if len(urls) != 2 or not all(re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", url)
                                 and int(url.rsplit(":", 1)[1]) <= 65535 for url in urls):
        raise ValueError("Two distinct loopback TLS origins are required")


def _wave(admin, trial, seats, roster, sources, *, second):
    """Measure the client's actual wait, including retries and status polling."""
    barrier = Barrier(mixed.N, timeout=45)
    route = f"/v1/assignments/{trial.assignment}/submissions"

    def submit(i, student, seat):
        correct = (i % 2 == 0) == second
        bundle, digest, key = sources[int(correct)][i]
        with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as archive:
            content = archive.extractfile("main.py").read()
        retry = not second and i % 5 == 0
        if isinstance(seat, web.WebSeat):
            form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=key,
                        source=base64.urlsafe_b64encode(content).decode("ascii").rstrip("="))
            barrier.wait()
            start = time.monotonic()
            reply = web._post(seat, form)
            elapsed = time.monotonic() - start
            assert (reply["student_key"], reply["course_key"], reply["assignment_id"]) == (
                student, trial.course, trial.assignment)
            sid = reply["submission_id"]
            if retry:
                assert web._post(seat, form) == dict(reply, replayed=True)
        else:
            barrier.wait()
            start = time.monotonic()
            reply = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
            elapsed = time.monotonic() - start
            sid = reply["submission"]["submission_id"]
            assert reply["submission"]["source_sha256"] == digest
            if retry:
                repeated = seat.client.request(route, archive=bundle, idempotency_key=key, expected=(202,))
                assert repeated["replayed"] and repeated["submission"]["submission_id"] == sid
        assert reply["replayed"] is False
        receipt = admin.state.get_bundle_receipt(sid)
        assert receipt.runner_image == admin.runner_image
        record = (sid, 100 if correct else 60, receipt.source_digest, content)
        prior = roster[student][0] if second else None
        if isinstance(seat, web.WebSeat):
            mixed._result(trial, seat, student, i, record, prior)
            visible = time.monotonic() - start
        else:
            assert receipt.source_digest == digest
            result = ide._wait(seat.client, sid, i / mixed.N)
            # The subsequent independent portal check is not part of IDE latency.
            visible = time.monotonic() - start
            ide._verify(seat, trial.course, trial.assignment, sid, digest, record[1], prior, result, student)
        return record, elapsed, visible, int(retry)

    with ThreadPoolExecutor(max_workers=mixed.N) as pool:
        rows = list(pool.map(submit, range(mixed.N), roster, seats))
    for attempts, row in zip(roster.values(), rows, strict=True):
        attempts.append(row[0])
    return dict(receipt_seconds=load._seconds([row[1] for row in rows]),
                visible_seconds=load._seconds([row[2] for row in rows]),
                replays=sum(row[3] for row in rows))


def _workbook(demo, teacher, base, course, seats, roster):
    """Re-import the real latest-score workbook and publish just its total."""
    semester = base + "/semester-results"
    page = teacher.request(semester + "?policy=latest").decode()
    link, = (unescape(href) for href in re.findall(r'href="([^"]+)"', page)
             if href.startswith(semester + "/gradebook.xlsx?") and "scope=all" in href)
    data = teacher.request(link)
    with closing(load_workbook(BytesIO(data), read_only=True)) as book:
        header, *rows = book.active.values
    assert len(header) == 3 and header[0] == "학번" and header[2] == "총점"
    scores = {student: attempts[-1][1] for student, attempts in roster.items()}
    assert sorted(rows) == sorted((key, score, score) for key, score in scores.items())
    endpoint = base + "/gradebook"
    field = demo["field"]
    fields = dict(csrf=field(teacher.request(endpoint), "csrf"), title="학기 정산", orientation="rows",
                  student_column="학번")
    path = _upload(teacher, endpoint + "/import", fields, "semester.xlsx",
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", data)
    assert re.fullmatch(re.escape(endpoint) + "/gbook_[A-Za-z0-9_-]+", path)
    draft = teacher.request(path)
    selection = dict(csrf=field(draft, "csrf"), revision=field(draft, "revision"), column_column_3="yes")
    preview = teacher.request(path + "/preview", form=selection, expected=(303,))
    assert preview.startswith(path + "?")
    form = dict(selection, preview=field(teacher.request(preview), "preview"), confirm="yes")
    assert teacher.request(path + "/publish", form=form, expected=(303,)) == path
    for student, seat in zip(roster, seats, strict=True):
        view = seat.portal.request("/student/api/course/" + course)["result"]
        assert view["student_key"] == student and view["course"]["course_key"] == course
        published = view["gradebook"]
        assert published["version"] == 1 and path == endpoint + "/" + published["publication_id"]
        assert published["items"] == [dict(key="column_3", label="총점", value=scores[student])]


def exercise(app, demo, owner, password):
    """Use seeded accounts and an installed, stopped kit. Keep only aggregate evidence."""
    _guard(app)
    with app.serving():
        teacher, base, course = _course(app, demo, owner, password)
        admin = kit._assignment_admin(app.root, app.log["image"])
        assert admin.paths.root == app.root / "data" and admin.grading_runtime == "docker"
        pins = ide._roster(mixed.N, None)
        ide._enroll(demo, teacher, app.web, course, pins)
        print("Enrolled", mixed.N, flush=True)
        assignment = demo["publish"](teacher, base, course, admin)
        trial = SimpleNamespace(course=course, assignment=assignment)
        for action in ("practice-sharing", "web-submission"):
            web._grant(demo, teacher, base + "/assignments/" + assignment, action)
        starter = {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}
        roster = {key: [] for key in pins}
        web_users = set(list(pins)[mixed.N // 2:])

        def connect(website, api, key, student, pin, task):
            if student in web_users:
                return web._connect(demo, website, api, key, student, pin, task)
            return ide._connect(demo, starter, website, api, key, student, pin, task)

        seats, setup = load._setup_seats(connect, app.web, app.api, course, assignment, pins, True)
        assert len(seats) == len(roster) == mixed.N
        assert sum(isinstance(s, web.WebSeat) for s in seats) == len(web_users) == 20
        app.log.update(setup_seconds=setup, students=mixed.N, web=len(web_users), ide=mixed.N - len(web_users))
        sources = load._answers(mixed.N)
        for name in ("first", "second"):
            app.log[name] = _wave(admin, trial, seats, roster, sources, second=name == "second")
            print(name, app.log[name], flush=True)
        assert not mixed._pending(admin.state, trial)
        ide._reconcile(admin.state, trial, roster, web_users=web_users)
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        verify_exports(teacher, course, assignment, roster)
        _workbook(demo, teacher, base, course, seats, roster)
        for seat in seats:
            if isinstance(seat, web.WebSeat):
                ide._logout_portal(seat)
            else:
                ide._logout(seat)
        replays = app.log["first"]["replays"] + app.log["second"]["replays"]
        assert replays == 8
        app.log.update(submissions=2 * mixed.N, published=2 * mixed.N, replays=replays,
                       exports=["latest", "best"], gradebook_students=mixed.N, gradebook_roundtrip=True)
