"""Explicit course transfers for the local guide. Preserve the pinned native library."""
from __future__ import annotations

from hashlib import sha256
import importlib.util
from io import BytesIO
import os
from pathlib import Path
import struct
import tempfile


def _load_library():
    # Source checkout or signed app resource, never a path from the file chooser.
    base = Path(__file__).resolve().parent
    path = base / "Library.py" if base.name == "Resources" else base.parents[1] / "ide/instructor-mac/Library.py"
    if (path.resolve() != path or sha256(path.read_bytes()).hexdigest() !=
            "99a59cbae994e1a02d77ca8be951e4226fb874a28154be843e03e0b3aba09640"):
        raise ImportError("Python 수업 보관 도구의 버전을 확인하세요.")
    spec = importlib.util.spec_from_file_location("_trial_native_library", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_native = _load_library()
LibraryError = _native.LibraryError
MAX_FILE = _native.MAX_FILE
_check = _native._check


def _keys(connection, course, sample_id):
    return tuple(_native._key(row) for row, _ in _native._rows(connection, course, sample_id))


def catalog(admin, course, sample_id):
    """Identity of the teacher's saved drafts and releases, for in-memory comparison only."""
    with _native._protected():
        admin._course(course)
        with admin.state._connection() as connection:
            connection.execute("BEGIN")
            admin._course_transaction(connection, course)
            return _keys(connection, course, sample_id)


def published_keys(admin, course, sample_id):
    """Match the exporter's published keys without fetching documents or attachments for each refresh."""
    with _native._protected():
        admin._course(course)
        with admin.state._connection() as db:
            db.execute("BEGIN")
            admin._course_transaction(db, course)
            rows = db.execute("""
                SELECT d.draft_id, d.revision, d.published_assignment_id, a.due_at AS extended,
                       (SELECT MAX(revision) FROM assignment_document_revisions
                        WHERE assignment_id=d.published_assignment_id) AS description_version
                FROM instructor_assignment_drafts d
                LEFT JOIN bundle_assignment_releases a
                  ON a.course_key=d.course_key AND a.assignment_id=d.published_assignment_id
                WHERE d.course_key=? AND d.deleted_at IS NULL AND d.published_assignment_id<>?
                  AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x
                                  WHERE x.assignment_id=d.published_assignment_id)
                  AND json_extract(d.document_json,'$.language')='python'
            """, (course, sample_id or "")).fetchall()
            selected = _native._selection_keys(db, course, sample_id) if rows else {}
            return frozenset(_native._key(dict(row, selection_key=selected.get(row["draft_id"]))) for row in rows)


def _records(source, length):
    _check(22 <= length <= MAX_FILE)
    # Native transfers have short ASCII names, no ZIP64, comments or extra
    # fields. Bound central-directory allocation before ZipFile indexes it.
    source.seek(-22, os.SEEK_END)
    tag, disk, start, count, total, size, offset, comment = struct.unpack("<4s4H2LH", source.read(22))
    _check(tag == b"PK\x05\x06" and disk == start == comment == 0 and
           1 <= count == total <= 1 + 4 * _native.MAX_ITEMS and
           46 * total <= size <= 96 * total and offset + size + 22 == length)
    source.seek(0)
    records = _native._read(source)
    _check(records and total == 1 + sum(1 + len(uploads) for _, uploads, _, _ in records))
    return records


def _checked_records(library):
    library._directory = _native._stamp(library.path.parent, directory=True)
    library._file = _native._stamp(library.path)
    _check(library._file is not None)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(library.path, flags), "rb") as source:
        info = os.fstat(source.fileno())
        _check((info.st_dev, info.st_ino) == library._file[:2])
        records = _records(source, info.st_size)
    library._unchanged()
    return records


def inspect_archive(path):
    """Return counts of problems, dated lesson slots and all lesson slots. No titles or code."""
    with _native._protected():
        items = _checked_records(AssignmentLibrary(path))
        slots = [doc for doc, _, _, name in items if name]
        return len(items), sum(bool(doc["opens_at"] or doc["due_at"]) for doc in slots), len(slots)


class AssignmentLibrary(_native.AssignmentLibrary):
    """Single-use, private staging paths. The app chooses the final export location."""

    def save(self, admin, course, sample_id, *, expected_keys=None):
        if expected_keys is None:
            return super().save(admin, course, sample_id)
        with _native._protected():
            _check(isinstance(expected_keys, tuple) and 0 < len(expected_keys) <= _native.MAX_ITEMS)
            self._unchanged()
            # Isolate the native writer so a stale preview cannot replace even
            # a prior staging file. Compare the actual snapshot, then check for
            # intervening updates under the writer lock before publishing it.
            with tempfile.TemporaryDirectory(dir=self.path.parent) as directory:
                scratch = _native.AssignmentLibrary(Path(directory) / "term.zip")
                scratch.restore(admin, course, sample_id)
                count = scratch.save(admin, course, sample_id)
                _check(tuple(scratch._keys) == expected_keys)
                _check(inspect_archive(scratch.path)[0] == count)
                with admin.state._write() as connection:
                    admin._course_transaction(connection, course)
                    _check(_keys(connection, course, sample_id) == expected_keys)
                    self._unchanged()
                    scratch._unchanged()
                    os.replace(scratch.path, self.path)
                    self._file = _native._stamp(self.path)
                    self._keys = scratch._keys
                return count

    def restore(self, admin, course, sample_id, *, require_empty=False):
        if not require_empty:
            return super().restore(admin, course, sample_id)
        with _native._protected():
            _check(self._keys is None)
            records = _checked_records(self)
            keys = _restore(admin, course, sample_id, records, self._unchanged)
            self._keys = list(keys)
            return len(records)


def _restore(admin, course, sample_id, records, verify):
    from autograde.platform_auth import new_public_id
    from autograde.platform_state import utc_iso

    admin._require_runtime("python")
    admin._course(course)
    with admin.state._write() as connection:
        admin._course_transaction(connection, course)
        _check(not _keys(connection, course, sample_id))
        for document, uploads, metadata, name in records:
            request = f"semester:{os.urandom(32).hex()}:{name}" if name else None
            checksum = _native._sha(_native._encoded(dict(document=document, uploads=metadata)))
            admin._insert_draft(connection, course, new_public_id("draft"), utc_iso(), request,
                                checksum, document, uploads, metadata)
        keys = _keys(connection, course, sample_id)
        _check(len(keys) == len(records))
        verify()
    return keys


def recovery_snapshot(admin, course, sample_id, expected):
    """Build a validated teacher-only snapshot without staging a plaintext ZIP on disk."""
    with _native._protected(), BytesIO() as buf:
        _check(0 < len(expected) <= _native.MAX_ITEMS)
        admin._course(course)
        with admin.state._connection() as connection:
            connection.execute("BEGIN")
            admin._course_transaction(connection, course)
            keys = _native._snapshot(connection, course, sample_id, buf)
        _check(tuple(keys) == expected)
        _check(len(_records(buf, buf.tell())) == len(keys))
        return buf.getvalue()


def recovery_count(data):
    with _native._protected(), BytesIO(data) as buf:
        return len(_records(buf, len(data)))


def recover_private(admin, course, sample_id, data, verify):
    """Restore once, inside an empty destination. Recheck the approved slot before commit."""
    with _native._protected(), BytesIO(data) as buf:
        return _restore(admin, course, sample_id, _records(buf, len(data)), verify)
