"""Read both attempts per synthetic student, including sources omitted by best/latest exports."""
from contextlib import closing
import gzip
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import sqlite3
import stat
import tarfile

from scripts.qa_files import _read, _require


def _rows(admin, trial):
    root = admin.paths.root
    database = root / "state.sqlite3"
    _require(root.is_absolute() and root.resolve(strict=True) == root
             and root.parts[-2:] == ("server", "data") and root.parents[1].name.startswith("ag-setup-")
             and database == admin.state.database and os.getuid() != 0
             and all(p.stat().st_uid == os.getuid() for p in (root, root.parent, root.parents[1])),
             "Expected a private test installation")
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = database.with_name(database.name + suffix)
        if not suffix or os.path.lexists(path):
            info = path.lstat()
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid(),
                     "Unsafe test database")

    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        count = db.execute("SELECT count(*) FROM bundle_submission_requests WHERE assignment_id=?",
                           (trial.assignment,)).fetchone()[0]
        rows = db.execute("""
            SELECT p.student_key, r.submission_id, r.received_at, t.receipt_id, t.accepted_at,
                   t.source_digest, t.source_size_bytes, t.source_path, t.release_id,
                   g.result_id, g.score, g.max_score, g.created_at, g.published_at
            FROM bundle_submission_requests r
            JOIN bundle_submission_receipts t USING (submission_id, student_id, assignment_id,
                                                     received_at, source_digest, source_size_bytes)
            JOIN bundle_submission_results g USING (submission_id, student_id, source_digest, max_score)
            JOIN platform_students p ON p.id=r.student_id AND p.active=1
            JOIN platform_enrollments e ON e.student_id=p.id AND e.course_key=t.course_key AND e.active=1
            WHERE r.assignment_id=? AND t.course_key=? AND t.runner_image=?
              AND r.state='published' AND g.published_at IS NOT NULL AND g.max_score=100
            ORDER BY p.student_key, r.received_at, r.rowid
        """, (trial.assignment, trial.course, admin.runner_image)).fetchall()
        _require(len(rows) == count, "Incomplete receipt, ownership or grade linkage")
        return rows


def _source(root, row, content):
    # The absolute path in the receipt is only a claim. Derive the sole permitted
    # path from this installation and the expected digest, never open that claim.
    digest = row["source_digest"]
    _require(re.fullmatch("sha256:[0-9a-f]{64}", digest), "Invalid source digest")
    folder = root / "bundles" / "sha256" / digest[7:9] / digest[7:]
    source = folder / "bundle.tar.gz"
    metadata = folder / "metadata.json"
    _require(row["source_path"] == str(source) and folder.resolve(strict=True) == folder
             and all(p.lstat().st_uid == os.getuid() for p in (source, metadata, folder)),
             "Source is not in this test installation")
    raw = _read(source, 128 << 10)
    _require(len(raw) == row["source_size_bytes"] and digest == "sha256:" + sha256(raw).hexdigest(),
             "Receipt archive mismatch")
    with gzip.GzipFile(fileobj=BytesIO(raw), mode="rb") as stream:
        payload = stream.read((128 << 10) + 1)
    _require(len(payload) <= 128 << 10, "Unexpected test archive size")
    with tarfile.open(fileobj=BytesIO(payload), mode="r:") as archive:
        members = archive.getmembers()
        _require(len(members) == 2 and all(m.isreg() for m in members)
                 and {m.name for m in members} == {"main.py", "AUTOGRADE-BUNDLE.json"},
                 "Unexpected submission files")
        answer = archive.extractfile("main.py").read()
        manifest = archive.extractfile("AUTOGRADE-BUNDLE.json").read()
    _require(answer == content, "Stored answer differs from submitted bytes")
    signature = sha256(answer).hexdigest()
    expected = dict(schema="autograde.bundle.v1", kind="submission", directories=[],
                    files=[dict(path="main.py", size=len(answer), executable=False, sha256="sha256:" + signature)],
                    totals=dict(file_count=1, expanded_bytes=len(answer)))
    _require(json.loads(manifest) == expected and json.loads(_read(metadata, 8192)) == dict(
        archive_sha256=digest, compressed_bytes=len(raw), member_count=1,
        manifest_bytes=len(manifest), manifest=expected), "Source metadata mismatch")
    return signature


def verify_sources(admin, trial, roster):
    """Compare originals in receipt order. Return only counts and a path-independent fingerprint."""
    rows = _rows(admin, trial)
    _require(roster and len(rows) == 2 * len(roster) and all(len(pair) == 2 for pair in roster.values()),
             "Expected two attempts per student")
    expected = ((student, attempt) for student in sorted(roster) for attempt in roster[student])
    summary = sha256()
    total = 0
    for row, (student, (sid, score, digest, content)) in zip(rows, expected, strict=True):
        _require((row["student_key"], row["submission_id"], row["score"], row["source_digest"])
                 == (student, sid, score, digest), "Submission history mismatch")
        signature = _source(admin.paths.root, row, content)
        entry = {key: row[key] for key in row.keys() if key != "source_path"}
        entry.update(course=trial.course, assignment=trial.assignment, main_sha256=signature)
        summary.update(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        total += len(content)
    return dict(students=len(roster), receipts=len(rows), published=len(rows),
                archives=len({row["source_digest"] for row in rows}), source_bytes=total,
                sha256=summary.hexdigest())
