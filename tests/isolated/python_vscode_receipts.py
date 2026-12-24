"""Verify VSIX submissions independently via the disposable Python classroom."""

import base64
import csv
import io
import json
from pathlib import Path
import re
import runpy
import time
import zipfile


_HERE = Path(__file__).resolve().parent
_DEMO = runpy.run_path(str(_HERE.parents[1] / "scripts/demo_python_class.py"))
_EXPORT = runpy.run_path(str(_HERE / "institution_capacity_export.py"))
_STUDENT = "990003"
_CLASS = {"990001": 100, "990002": 60, _STUDENT: 100}
_COPY = re.compile(r"main(?: ?\([0-9]+\)|[ -][0-9]+)\.py", re.IGNORECASE)


def _check(condition, stage):
    if not condition:
        raise RuntimeError("VSIX submission check failed: " + stage)


def _check_source(archive, source, prefix=""):
    names = archive.namelist()
    _check(len(names) == len(set(names)), "duplicate ZIP entries")
    files = [name[len(prefix):] for name in names if name.startswith(prefix) and not name.endswith("/")]
    _check(not any(_COPY.fullmatch(name.rsplit("/", 1)[-1]) for name in files), "browser duplicate")
    _check("main.py" in files and archive.read(prefix + "main.py") == source, "submitted main.py bytes")


class SubmissionEvidence:
    """Observe a single release in demo.rehearse_lab(*session, topic='signal')."""

    def __init__(self, session, assignment):
        self.web, api, self.course, teacher, pins, admin, _ = session
        _check(pins.keys() == _CLASS.keys() and all(
            re.fullmatch(r"https?://127\.0\.0\.1:[1-9][0-9]{0,4}", server.public_base_url)
            for server in (self.web, api)
        ), "synthetic loopback classroom required")
        self.pin = pins[_STUDENT]
        self.assignment = assignment
        self.state = admin.state
        self.teacher = _DEMO["Browser"](
            self.web, "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        )
        self.base = f"/courses/{self.course}/instructor"
        cell = self._dashboard()
        self.student_id, self.release_id = cell.student_id, cell.release_id

    def _dashboard(self):
        rows = self.state.list_bundle_dashboard_rows(course_key=self.course, assignment_id=self.assignment)
        selected = [row for row in rows if row.student_key == _STUDENT and row.assignment_id == self.assignment]
        _check(len(selected) == 1, "student assignment not unique")
        return selected[0]

    def claim(self) -> str:
        return _DEMO["claim"](self.web, self.course, _STUDENT, self.pin, self.assignment)

    def _receipts(self):
        # A request without an accepted source bundle must never count as a receipt.
        with self.state._connection() as db:
            return db.execute("""
                SELECT t.submission_id, t.receipt_id, t.source_digest, r.state,
                       g.score, g.max_score, g.published_at
                FROM bundle_submission_receipts t
                JOIN bundle_submission_requests r USING (submission_id, student_id, assignment_id)
                LEFT JOIN bundle_submission_results g
                  ON g.submission_id=t.submission_id AND g.student_id=t.student_id
                 AND g.source_digest=t.source_digest
                WHERE t.course_key=? AND t.assignment_id=? AND t.release_id=? AND t.student_id=?
                ORDER BY r.received_at, r.rowid
            """, (self.course, self.assignment, self.release_id, self.student_id)).fetchall()

    def count(self) -> int:
        return len(self._receipts())

    def wait_for(self, n, timeout=160) -> int:
        _check(n > 0, "invalid receipt number")
        deadline = time.monotonic() + timeout
        while True:
            rows = self._receipts()
            _check(len(rows) <= n, "unexpected extra receipt")
            if len(rows) == n:
                row = rows[-1]
                _check(row["state"] not in {"infra_failed", "assessment_failed", "failed", "rejected"},
                       "grading failed")
                if row["state"] == "published" and row["published_at"]:
                    _check(row["max_score"] == 100 and row["score"] == int(row["score"]), "score scale")
                    return int(row["score"])
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"VSIX receipt {n} not published in time (accepted {len(rows)})")
            time.sleep(min(0.25, remaining))

    def _semester(self, latest, source):
        grades, data = _EXPORT["_download"](self.teacher, self.base + "/semester-results", "latest")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _check(archive.read("grades.csv") == grades, "embedded and standalone grades")
            report = json.loads(archive.read("manifest.json"), object_pairs_hook=_EXPORT["_object"])
            column, = report["assignments"]
            _check(report["schema"] == "autograde.semester-submissions.v1" and report["policy"] == "latest"
                   and report["course_key"] == self.course and column["assignment_id"] == self.assignment
                   and column["release_id"] == self.release_id and column["max_score"] == 100,
                   "semester course and release")
            students = {row["student_key"]: row for row in report["students"]}
            _check(len(report["students"]) == len(_CLASS) and students.keys() == _CLASS.keys(), "ZIP roster")
            csv_rows = list(csv.DictReader(io.StringIO(grades.decode("utf-8-sig"), newline=""), strict=True))
            records = {row["학번"]: row for row in csv_rows}
            _check(len(csv_rows) == len(_CLASS) and records.keys() == _CLASS.keys(), "CSV roster")
            title = column["title"] + " [" + column["assignment_key"] + "] "
            for key, score in _CLASS.items():
                cell, = students[key]["cells"]
                row = records[key]
                _check(cell["assignment_id"] == self.assignment and cell["release_id"] == self.release_id
                       and cell["state"] == "published" and cell["score"] == students[key]["total"] == score
                       and cell["latest"]["submission_id"] == cell["submission_id"]
                       and row["수업 식별자"] == self.course and row["기준 ID"] == report["snapshot_id"]
                       and row["반영 기준"] == "최신 제출" and float(row[title + "점수"]) == float(row["총점"]) == score
                       and row[title + "제출 ID"] == row[title + "최신 접수 ID"] == cell["submission_id"],
                       "semester score or submission")
                if key == _STUDENT:
                    directory = _EXPORT["_directory"]
                    root = "students/" + directory(key)
                    folder = root + "/" + directory(column["assignment_key"]) + "-v2"
                    _check(students[key]["directory"] == root and cell["directory"] == folder,
                           "latest student's own folder")
                    _check(cell["version"] == 2 and all(
                        cell[field] == latest[field] for field in ("submission_id", "receipt_id", "source_digest")
                    ), "latest receipt in semester ZIP")
                    _check_source(archive, source, folder + "/")

    def verify(self, answers: list[bytes]) -> dict:
        rows = self._receipts()
        _check(len(rows) == len(answers) == 2 and answers[0] != answers[1], "two distinct submissions")
        first, latest = rows
        _check([row["score"] for row in rows] == [60, 100] and all(
            row["max_score"] == 100 and row["state"] == "published" and row["published_at"] for row in rows
        ), "published scores")
        _check(self.state.get_bundle_previous_best(first["submission_id"]) is None, "first previous best")
        previous = self.state.get_bundle_previous_best(latest["submission_id"])
        _check(previous and previous["submission_id"] == first["submission_id"]
               and previous["score"] == 60 and previous["max_score"] == 100, "resubmission previous best")
        cell = self._dashboard()
        _check(cell.student_id == self.student_id and cell.release_id == self.release_id
               and cell.acceptance_count >= 1 and cell.download_count >= 1 and cell.submission_count == 2
               and cell.latest_submission_id == latest["submission_id"] and cell.latest_score == 100,
               "instructor dashboard")
        for row, source in zip(rows, answers, strict=True):
            data = self.teacher.request(self.base + "/submissions/" + row["submission_id"] + "/download.zip")
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                _check_source(archive, source)
        self._semester(latest, answers[-1])
        _check(self.count() == 2, "unexpected submission during verification")
        return {
            "scores": [int(row["score"]) for row in rows], "previous_best": int(previous["score"]),
            "receipts": len(rows), "accepted": cell.acceptance_count, "downloads": cell.download_count,
            "individual_sources": len(rows), "semester_zip": True, "semester_csv": True,
            "browser_copies_excluded": True,
        }
