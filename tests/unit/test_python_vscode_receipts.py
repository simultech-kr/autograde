"""Fail closed if the VSIX rehearsal sees stale scores, crossed receipts or extra sources."""

from contextlib import closing, nullcontext
import csv
import io
import json
from pathlib import Path
import runpy
import sqlite3
from types import SimpleNamespace
import zipfile

import pytest

from autograde import semester_results


helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated/python_vscode_receipts.py"))
Evidence = helper["SubmissionEvidence"]


@pytest.mark.parametrize("copy", ["main (1).py", "main(12).py", "MAIN-3.PY", "main 2.py"])
def test_zip_verification_requires_exact_main_and_no_browser_copy(copy):
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr("student/main.py", b"print(1)\r\n")
        archive.writestr("student/README.md", b"notes")
        archive.writestr("other/main.py", b"print(2)\n")
        helper["_check_source"](archive, b"print(1)\r\n", "student/")
        with pytest.raises(RuntimeError, match="bytes"):
            helper["_check_source"](archive, b"print(1)\n", "student/")
        archive.writestr("student/" + copy, b"print(2)\n")
        with pytest.raises(RuntimeError, match="browser duplicate"):
            helper["_check_source"](archive, b"print(1)\r\n", "student/")


def test_only_matching_accepted_sources_count_and_only_matching_published_results_return():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE bundle_submission_requests
                (submission_id, student_id, assignment_id, state, received_at);
            CREATE TABLE bundle_submission_receipts
                (submission_id, student_id, assignment_id, receipt_id, source_digest, course_key, release_id);
            CREATE TABLE bundle_submission_results
                (submission_id, student_id, source_digest, score, max_score, published_at);
            INSERT INTO bundle_submission_receipts VALUES
                ('first', 3, 'a', 'r1', 'hash1', 'c', 'v'),
                ('other-student', 1, 'a', 'r2', 'hash2', 'c', 'v'),
                ('other-assignment', 3, 'b', 'r3', 'hash3', 'c', 'v'),
                ('other-course', 3, 'a', 'r4', 'hash4', 'd', 'v'),
                ('other-release', 3, 'a', 'r5', 'hash5', 'c', 'w');
            INSERT INTO bundle_submission_requests
                SELECT submission_id, student_id, assignment_id, 'published', 1 FROM bundle_submission_receipts;
            INSERT INTO bundle_submission_requests VALUES ('second', 3, 'a', 'queued', 1);
            INSERT INTO bundle_submission_results VALUES ('first', 3, 'hash1', 60, 100, 1);
        """)
        evidence = Evidence.__new__(Evidence)
        evidence.state = SimpleNamespace(_connection=lambda: nullcontext(db))
        evidence.course, evidence.assignment = "c", "a"
        evidence.release_id, evidence.student_id = "v", 3
        assert evidence.count() == 1
        assert evidence.wait_for(1, timeout=0) == 60
        with pytest.raises(TimeoutError):
            evidence.wait_for(2, timeout=0)
        db.executescript("""
            INSERT INTO bundle_submission_receipts VALUES ('second', 3, 'a', 'r6', 'hash6', 'c', 'v');
            UPDATE bundle_submission_requests SET state='published' WHERE submission_id='second';
            INSERT INTO bundle_submission_results VALUES ('second', 3, 'wrong', 100, 100, 1);
        """)
        assert evidence.count() == 2
        with pytest.raises(RuntimeError, match="extra receipt"):
            evidence.wait_for(1, timeout=0)
        with pytest.raises(TimeoutError):
            evidence.wait_for(2, timeout=0)
        db.execute("UPDATE bundle_submission_results SET source_digest='hash6', published_at=NULL WHERE submission_id='second'")
        with pytest.raises(TimeoutError):
            evidence.wait_for(2, timeout=0)
        db.execute("UPDATE bundle_submission_results SET published_at=2 WHERE submission_id='second'")
        assert evidence.wait_for(2, timeout=0) == 100
        db.execute("UPDATE bundle_submission_results SET score=80 WHERE submission_id='second'")
        with pytest.raises(RuntimeError, match="published scores"):
            evidence.verify([b"first", b"second"])


def _semester(count=1):
    assignments = [dict(assignment_id=f"a{i}", assignment_key=f"draft_{i}", release_id=f"r{i}",
                        title=f"실습, {i}", max_score=100) for i in range(count)]
    learners = []
    for key in ("990001", "990002", "990003"):
        cells = []
        for i, column in enumerate(assignments):
            done = key == "990003"
            sid = f"sub-{i}" if done else None
            recent = dict(submission_id=sid, state="published", status="결과 공개", has_receipt=True)
            cells.append(dict(column, score=(0 if i == 1 else 100) if done else None,
                              state="published" if done else "unsubmitted", status="결과 공개" if done else "미제출",
                              submission_id=sid, latest=recent if done else None, receipt_id=f"receipt-{i}" if done else None,
                              has_receipt=done, directory=f"learner/task-{i}" if done else None, needs_review=False))
        learners.append(dict(student_key=key, name="학생", cells=cells, active=True, review_count=0,
                             total=sum(c["score"] for c in cells) if done else None, total_max=100 * count))
    return dict(schema="autograde.semester-submissions.v1", course_key="test", policy="latest",
                as_of="2026-08-01T00:00:00Z", snapshot_id="a" * 64, assignments=assignments, students=learners)


def _verify_report(report, raw, legacy=False):
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr("manifest.json", json.dumps(report))
        archive.writestr("grades.csv", raw)
        return helper["_SEMESTER"]["verify_semester"](archive, raw, "test", "latest", legacy=legacy)


def test_cafe_score_sheet_matches_three_assignments_blank_grades_and_zero():
    report = _semester(3)
    scores = semester_results.semester_csv(report)
    assert not helper["_SEMESTER"]["legacy_exporter"](semester_results.__file__)
    assert _verify_report(report, scores) == report
    with pytest.raises(ValueError, match="CSV columns"):
        _verify_report(report, scores, legacy=True)
    with pytest.raises(ValueError, match="CSV values"):
        _verify_report(report, scores.replace(b"100,0,100", b"100,,100"))
    with pytest.raises(ValueError, match="duplicate CSV student"):
        _verify_report(report, scores.replace(b"990002", b"990001"))
    with pytest.raises(ValueError, match="CSV columns"):
        _verify_report(report, scores.replace("총점".encode(), "제출 ID,총점".encode()))


@pytest.mark.parametrize("field,value", [("state", "queued"), ("has_receipt", False),
                                          ("submission_id", "old"), ("release_id", "other")])
def test_score_only_csv_does_not_hide_wrong_receipt(field, value):
    report = _semester()
    scores = semester_results.semester_csv(report)
    report["students"][-1]["cells"][0][field] = value
    with pytest.raises(ValueError, match="published receipt|assignment mismatch"):
        _verify_report(report, scores)


def test_archived_detailed_csv_requires_matching_ids_status_and_snapshot():
    report = _semester()
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    fields = ("점수", "배점", "상태", "제출 ID", "최신 접수 상태", "최신 접수 ID", "점검 필요")
    writer.writerow(["수업 식별자", "기준 ID", "기준 시각 (UTC)", "반영 기준", "학번", "이름", "수강 상태",
                     *(f"실습, 0 [draft_0] {field}" for field in fields), "점검 건수", "총점", "총배점"])
    for learner in report["students"]:
        cell, = learner["cells"]
        writer.writerow(["test", report["snapshot_id"], report["as_of"], "최신 제출", learner["student_key"],
                         "학생", "수강 중", cell["score"], 100, cell["status"], cell["submission_id"],
                         cell["status"], cell["submission_id"], "", 0, learner["total"], 100])
    sheet = stream.getvalue().encode("utf-8-sig")
    assert _verify_report(report, sheet, legacy=True) == report
    with pytest.raises(ValueError, match="CSV columns"):
        _verify_report(report, sheet)
    for bad in (b"sub-0", b"a" * 64, "결과 공개".encode()):
        with pytest.raises(ValueError, match="CSV values"):
            _verify_report(report, sheet.replace(bad, b"changed", 1), legacy=True)
