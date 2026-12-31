"""The Mac guide saves one verified, whole-class snapshot without displaying its contents."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import queue
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from autograde.instructor_semester_web import _score_export
from autograde.platform_service import PlatformBinaryResponse, PlatformFileResponse, PlatformResponse
from autograde.semester_check import render

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial, trial_settlement as settlement
    from scripts.portal_trial.trial_receipts import ReceiptPairs
finally:
    sys.path.pop(0)


BASE = "/courses/demo/instructor/semester-results"
SHEET = b"student,quiz\r\nprivate-student,73\r\n"
TEACHER = {"role": "private-session"}
SNAPSHOT = "private-ticket+v1="


@pytest.fixture
def desk(tmp_path):
    ui = trial.Portals.__new__(trial.Portals)
    ui.profiles = {}
    ui.room = dict(course="demo", base="https://127.0.0.1/courses/demo/instructor",
                   cookies={"teacher": "role=private-session"}, instructor=Mock())
    ui.downloads = tmp_path.resolve() / "downloads"
    ui.review = SimpleNamespace(pairs=ReceiptPairs())
    return ui


def serve(ui, requested="latest", *, embedded=SHEET, **changes):
    manifest = dict(schema="autograde.semester-submissions.v1", course_key="demo", policy=requested,
                    review_count=0, students=[dict(student_key="private-student", cells=[dict(has_receipt=True)])])
    manifest.update(changes)
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("grades.csv", embedded)
        archive.writestr("students/private-student/main.py", "private-source")
    payload = stream.getvalue()
    digest = sha256(payload).hexdigest()
    path = ui.downloads.parent / "private-cache.zip"
    path.write_bytes(payload)
    checker = render(csv_digest="sha256:" + sha256(SHEET).hexdigest(), archive_digest="sha256:" + digest,
                     scope="all", policy=requested)
    link = _score_export(BASE, dict(policy=requested, snapshot=SNAPSHOT))
    responses = [PlatformResponse(200, link), PlatformBinaryResponse(200, SHEET),
                 PlatformFileResponse(200, path, headers={"X-Autograde-SHA256": digest}),
                 PlatformBinaryResponse(200, checker)]
    ui.room["instructor"].request.side_effect = responses
    return responses


def refused(ui, reason="세 파일"):
    message = settlement.save_results(ui, "latest")
    assert reason in message and "private-" not in message
    assert not ui.downloads.exists()
    assert not ui.review.pairs._previews


@pytest.mark.parametrize("policy, label", [("latest", "최신 제출"), ("best", "공개 최고점")])
def test_private_files_bound_to_one_authorized_preview(desk, policy, label):
    _, sheet, archive, checker = serve(desk, policy)
    message = settlement.save_results(desk, policy)
    assert label + " 저장 완료" in message and "학생 1명 · 반영 답안 1건" in message
    assert "private-" not in message and "73" not in message.splitlines()[0]
    params = dict(scope="all", policy=policy, snapshot=SNAPSHOT)
    assert [c.args for c in desk.room["instructor"].request.call_args_list] == [
        ("GET", BASE, {"policy": policy}, TEACHER),
        *(("GET", BASE + "/" + name, params, TEACHER) for name in ("grades.csv", "submissions.zip", "check.html")),
    ]
    folder, = desk.downloads.iterdir()
    assert folder.name.startswith("Autograde-" + policy + "-") and folder.name in message
    assert not (folder.stat().st_mode & 0o077)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == {
        "grades.csv": sheet.body, "submissions.zip": archive.path.read_bytes(), "check.html": checker.body}
    assert all(not (p.stat().st_mode & 0o077) for p in folder.iterdir())
    assert b"private-" not in checker.body
    previews = desk.review.pairs._previews
    assert set(previews) == {(desk.room["base"], tuple(sorted(params.items())))}
    assert "private-session" not in repr(previews) and "private-student" not in repr(previews)


def test_student_window_cannot_request_teacher_export_or_choose_paths(desk):
    desk.guide_url = "https://127.0.0.1/guide"
    desk.guide = Mock(url=desk.guide_url)
    desk.display = {"stage": "ready"}
    desk.commands = queue.SimpleQueue()
    guide = dict(page=desk.guide, frame=desk.guide.main_frame)
    for source in (guide | {"page": Mock()}, guide | {"frame": Mock()}):
        with pytest.raises(ValueError):
            desk.action(source, "settlement", "best")
    for value in ("student", "../../private-student", None, {"course": "other"}):
        with pytest.raises(ValueError):
            desk.action(guide, "settlement", value)
    assert desk.commands.empty()
    desk.action(guide, "settlement", "best")
    assert desk.commands.get_nowait() == ("settlement", "best")
    desk.room["instructor"].request.assert_not_called()


def test_expired_teacher_profile_cannot_reuse_bootstrap_session(desk):
    desk.profiles["teacher"] = Mock(pages=[])
    desk.profiles["teacher"].cookies.return_value = []
    refused(desk, "로그인")
    desk.room["instructor"].request.assert_not_called()


@pytest.mark.parametrize("index, status", [(0, 403), (1, 409), (2, 409), (3, 409), (3, 401)])
def test_reauthorization_and_snapshot_conflicts_stop_at_failing_request(desk, index, status):
    serve(desk)[index] = PlatformResponse(status, "private-student")
    refused(desk, "바뀌었습니다" if status == 409 else "로그인")
    assert desk.room["instructor"].request.call_count == index + 1


@pytest.mark.parametrize("old,new", [
    ("/demo/", "/wrong/"), ("grades.csv", "submissions.zip"), ("scope=all", "scope=student"),
    ("policy=latest", "policy=best"), ("scope=all", "scope=all&amp;selection=private-student"),
    ("scope=all", "scope=all&amp;scope=all"), ("snapshot=", "other="),
])
def test_foreign_or_filtered_links_cannot_trigger_an_export(desk, old, new):
    responses = serve(desk)
    assert old in responses[0].body
    responses[0] = PlatformResponse(200, responses[0].body.replace(old, new))
    refused(desk)
    assert desk.room["instructor"].request.call_count == 1


@pytest.mark.parametrize("changes, reason", [
    ({"course_key": "wrong"}, "세 파일"), ({"policy": "best"}, "세 파일"),
    ({"embedded": b"private-old-scores"}, "세 파일"), ({"review_count": 1}, "점검"),
    ({"students": [{"cells": [{"has_receipt": False}]}]}, "공식 제출"),
])
def test_invalid_or_unfinished_results_never_reach_downloads(desk, changes, reason):
    serve(desk, **changes)
    refused(desk, reason)
    assert desk.room["instructor"].request.call_count == 3


@pytest.mark.parametrize("corrupt", ["archive", "checker"])
def test_modified_attachment_or_checker_from_another_snapshot_is_rejected(desk, corrupt):
    responses = serve(desk)
    if corrupt == "archive":
        responses[2].path.write_bytes(b"private-corrupt")
    else:
        responses[3] = PlatformBinaryResponse(200, render(csv_digest="sha256:" + sha256(SHEET).hexdigest(),
            archive_digest="sha256:" + "0" * 64, scope="all", policy="latest"))
    refused(desk)


def test_oversize_archive_rejected_before_reading_or_checking(desk, monkeypatch):
    serve(desk)
    monkeypatch.setitem(settlement._LIMITS, "submissions.zip", 1)
    read = Mock()
    monkeypatch.setattr(settlement, "_read", read)
    refused(desk, "크기")
    read.assert_not_called()
    assert desk.room["instructor"].request.call_count == 3


def test_linked_downloads_cannot_redirect_grades(desk):
    serve(desk)
    other = desk.downloads.parent / "private-student"
    other.mkdir()
    desk.downloads.symlink_to(other, target_is_directory=True)
    message = settlement.save_results(desk, "latest")
    assert "저장 완료" not in message and "private-" not in message
    assert not list(other.iterdir()) and not desk.review.pairs._previews


def test_partial_disk_failure_keeps_previous_export_and_removes_staging(desk, monkeypatch):
    serve(desk)
    assert "저장 완료" in settlement.save_results(desk, "latest")
    original, = desk.downloads.iterdir()
    saved = {p.name: p.read_bytes() for p in original.iterdir()}
    serve(desk, "best")
    flush = Mock(side_effect=[None, OSError("private-source")])
    monkeypatch.setattr(settlement.os, "fsync", flush)
    message = settlement.save_results(desk, "best")
    assert "저장하지 못했습니다" in message and "private-" not in message
    assert flush.call_count == 2 and list(desk.downloads.iterdir()) == [original]
    assert saved == {p.name: p.read_bytes() for p in original.iterdir()}
    assert len(desk.review.pairs._previews) == 1
