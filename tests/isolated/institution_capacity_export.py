"""Reconcile the two real instructor exports against the synthetic IDE receipts."""
import csv
from hashlib import sha256
from html import unescape
import io
import json
import re
import stat
from urllib.parse import parse_qs, urlsplit
import zipfile


def _check(ok, stage):
    if not ok:
        raise RuntimeError("Class export mismatch: " + stage)


def _object(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs), "duplicate manifest key")
    return result


def _directory(key):
    label = re.sub(r"[^A-Za-z0-9_-]+", "-", key).strip("-")[:64] or "submission"
    return label + "-" + sha256(key.encode()).hexdigest()[:12]


def _download(teacher, base, policy):
    page = teacher.request(base + "?policy=" + policy).decode()
    links = {}
    tickets = set()
    for value in re.findall(r'href="([^"]+)"', page):
        url = unescape(value)
        parsed = urlsplit(url)
        if parsed.path not in (base + "/grades.csv", base + "/submissions.zip"):
            continue
        query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        if "all" not in query.get("scope", []):
            continue
        _check(url.startswith(parsed.path + "?") and not parsed.fragment
               and set(query) == {"policy", "scope", "snapshot"} and query["policy"] == [policy]
               and query["scope"] == ["all"] and len(query["snapshot"]) == 1 and query["snapshot"][0]
               and parsed.path not in links, "ambiguous download link")
        links[parsed.path] = url
        tickets.add(query["snapshot"][0])
    _check(len(links) == 2 and len(tickets) == 1, "missing or inconsistent signed links")
    return (teacher.request(links[base + "/grades.csv"]), teacher.request(links[base + "/submissions.zip"]))


def _verify_policy(grades, archive, course, assignment, students, policy):
    members = archive.infolist()
    names = {item.filename for item in members}
    _check(len(names) == len(members) == 2 + 3 * len(students)
           and sum(item.file_size for item in members) <= 8 * 1024 * 1024, "archive size or duplicate member")
    for item in members:
        expected_type = stat.S_IFDIR if item.is_dir() else stat.S_IFREG
        _check(item.orig_filename == item.filename and stat.S_IFMT(item.external_attr >> 16) == expected_type
               and not item.flag_bits & 1 and (not item.is_dir() or item.file_size == 0), "unsafe member")
    _check(archive.read("grades.csv") == grades, "standalone and embedded CSV")
    report = json.loads(archive.read("manifest.json"), object_pairs_hook=_object)
    column, = report["assignments"]
    _check(report["schema"] == "autograde.semester-submissions.v1"
           and report["course_key"] == course and report["policy"] == policy
           and report["review_count"] == report["review_students"] == 0
           and column["assignment_id"] == assignment and column["max_score"] == 100
           and re.fullmatch("[a-f0-9]{64}", report["snapshot_id"]), "course or assignment")

    csv_rows = csv.reader(io.StringIO(grades.decode("utf-8-sig"), newline=""), strict=True)
    header = ["학번", "이름", column["title"], "총점"]
    _check(next(csv_rows) == header, "CSV columns")
    records = {}
    for row in csv_rows:
        _check(len(row) == len(header) and row[0] not in records, "CSV shape or duplicate student")
        records[row[0]] = row
    _check(records.keys() == students.keys(), "CSV roster")

    expected = {"manifest.json", "grades.csv"}
    receipts = set()
    for student in report["students"]:
        key = student["student_key"]
        _check(key in records, "duplicate or unknown manifest student")
        row = records.pop(key)
        attempts = students[key]
        version = 2 if policy == "latest" or attempts[1][1] == 100 else 1
        sid, score, digest, source = attempts[version - 1]
        latest = attempts[-1][0]
        _check(row[:2] == [key, student["name"]] and float(row[2]) == float(row[3]) == score, "CSV grade")

        cell, = student["cells"]
        recent = cell["latest"]
        _check(student["active"] is True and student["review_count"] == 0 and student["total"] == score
               and student["total_max"] == 100 and cell["needs_review"] is False
               and all(cell[k] == column[k] for k in ("assignment_id", "assignment_key", "title", "release_id", "max_score"))
               and (cell["submission_id"], cell["version"], cell["score"], cell["source_digest"])
               == (sid, version, score, digest) and recent["submission_id"] == latest
               and all(c["has_receipt"] is True and c["state"] == "published" and c["status"] == "결과 공개"
                       for c in (cell, recent))
               and cell["receipt_id"] and cell["receipt_id"] not in receipts, "manifest grade or receipt")
        receipts.add(cell["receipt_id"])
        root = "students/" + _directory(key)
        folder = root + "/" + _directory(column["assignment_key"]) + f"-v{version}"
        filename = folder + "/main.py"
        _check(student["directory"] == root and cell["directory"] == folder
               and archive.read(filename) == source, "student folder or original main.py")
        expected.update((root + "/", folder + "/", filename))
    _check(not records and names == expected, "incomplete roster or unexpected archive contents")


def verify_exports(teacher, course_key, assignment, students) -> None:
    """Check every student's latest and best selection without extracting files."""
    _check(urlsplit(teacher.server.public_base_url).scheme == "https", "HTTPS required")
    _check(students and all(len(attempts) == 2 and {row[1] for row in attempts} == {60, 100}
                            for attempts in students.values())
           and len({row[0] for attempts in students.values() for row in attempts}) == len(students) * 2,
           "incomplete or repeated expected receipts")
    base = f"/courses/{course_key}/instructor/semester-results"
    for policy in ("latest", "best"):
        try:
            grades, data = _download(teacher, base, policy)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                _verify_policy(grades, archive, course_key, assignment, students, policy)
        except (KeyError, IndexError, TypeError, ValueError, StopIteration, csv.Error, zipfile.BadZipFile):
            raise RuntimeError(f"Invalid {policy} classroom export") from None
