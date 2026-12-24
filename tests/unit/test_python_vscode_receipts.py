"""Fail closed if the VSIX rehearsal sees stale scores, crossed receipts or extra sources."""

from contextlib import closing, nullcontext
import io
from pathlib import Path
import runpy
import sqlite3
from types import SimpleNamespace
import zipfile

import pytest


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
