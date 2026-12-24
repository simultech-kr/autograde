"""Personal, opt-in Mac authoring library. Only draft inputs cross a lesson boundary."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import zipfile


FORMAT = "autograde.python.authoring.v1"
SEMESTER_FORMAT = "autograde.python.authoring.v2"
SCHEDULE_FORMAT = "autograde.python.authoring.v3"
MAX_ITEMS = 100
MAX_FILE = 64 << 20
MAX_DOCUMENT = 2 << 20
ROLES = {"starter", "solution", "negative"}


class LibraryError(Exception):
    """Do not include private contents or the user's path in UI messages."""


def _check(condition):
    if not condition:
        raise LibraryError()


@contextlib.contextmanager
def _protected():
    try:
        yield
    except LibraryError:
        raise
    except Exception as error:
        raise LibraryError() from error


def _stamp(path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not directory:
            return None
        raise LibraryError() from None
    _check(info.st_uid == os.getuid() and info.st_mode & 0o077 == 0)
    if directory:
        _check(stat.S_ISDIR(info.st_mode) and path.resolve() == path)
        return info.st_dev, info.st_ino
    _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= MAX_FILE)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _body(document, *, keep_dates=False):
    # Dates belong to an unfinished term plan. Published exercises are reused
    # without their former schedule, except the deadline needed for delayed feedback.
    from autograde.assignment_admin import _document
    _check(document["language"] == "python")
    copy = _document(document)
    _check(copy == document)
    if keep_dates:
        return copy
    copy["opens_at"] = None
    if copy["result_policy"] != "after_deadline":
        copy["due_at"] = None
    return copy


def _encoded(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read(source):
    from autograde.assignment_admin import MAX_ZIP_BYTES, _draft_uploads
    from autograde.python_semester import STEPS

    # No extraction or executable deserialization. Bound every member and check
    # all documents and upload metadata before inserting the first private draft.
    with zipfile.ZipFile(source, "r") as archive:
        entries = archive.infolist()
        _check(1 <= len(entries) <= 1 + 4 * MAX_ITEMS)
        names = {entry.filename for entry in entries}
        _check(len(names) == len(entries) and not archive.comment)
        _check(all(entry.compress_type == zipfile.ZIP_STORED and not entry.flag_bits
                   and entry.orig_filename == entry.filename and entry.file_size == entry.compress_size
                   and 0 < entry.file_size <= MAX_ZIP_BYTES for entry in entries))
        _check(sum(entry.file_size for entry in entries) <= MAX_FILE)

        def read_json(name, size):
            _check(archive.getinfo(name).file_size <= size)
            names.remove(name)
            raw = archive.read(name)
            parsed = json.loads(raw.decode("utf-8"))
            _check(_encoded(parsed) == raw)
            return parsed, _sha(raw)

        manifest, _ = read_json("manifest.json", 64 << 10)
        _check(set(manifest) == {"format", "items"} and manifest["format"] in (FORMAT, SEMESTER_FORMAT, SCHEDULE_FORMAT))
        _check(isinstance(manifest["items"], list) and len(manifest["items"]) <= MAX_ITEMS)
        drafts = []
        selected = set()
        for i, item in enumerate(manifest["items"]):
            _check(isinstance(item, dict) and isinstance(item["uploads"], dict))
            if "lesson" in item:
                _check(manifest["format"] in (SEMESTER_FORMAT, SCHEDULE_FORMAT) and item["lesson"] in STEPS
                       and item["lesson"] not in selected)
                selected.add(item["lesson"])
            _check(set(item) - {"lesson"} == {"document", "uploads"})
            document, checksum = read_json(f"{i}/problem.json", MAX_DOCUMENT)
            timed = "lesson" in item and manifest["format"] == SCHEDULE_FORMAT
            _check(item["document"] == checksum and _body(document, keep_dates=timed) == document)
            _check(item["uploads"].keys() <= ROLES)
            uploads = {}
            for role, expected in item["uploads"].items():
                name = f"{i}/{role}.zip"
                names.remove(name)
                content = archive.read(name)
                _check(_sha(content) == expected)
                uploads[role] = content
            drafts.append((document, uploads, _draft_uploads(uploads, "python"), item.get("lesson")))
        _check(not names and (manifest["format"] != SCHEDULE_FORMAT or bool(selected)))
        return drafts


def _selection_keys(connection, course, sample_id):
    """Keep every document but resume only one version in each lesson slot."""
    from autograde.python_semester import semester_members

    members = {item["draft_id"]: item for item in semester_members(connection, course)
               if not item["removed"] and not (sample_id and item["published_assignment_id"] == sample_id)}
    if not members:
        return {}
    # A private successor holds unfinished work, even while a different version
    # is still public. Rank across creation requests too: an old archived release
    # can be restored after a teacher has selected the same lesson again.
    ranked = connection.execute("""
        SELECT d.draft_id FROM instructor_assignment_drafts d
        LEFT JOIN bundle_assignment_releases a
          ON a.assignment_id=d.published_assignment_id AND a.course_key=d.course_key
        WHERE d.course_key=? AND d.draft_id IN (SELECT value FROM json_each(?))
          AND json_extract(d.document_json,'$.language')='python'
        ORDER BY CASE WHEN d.published_assignment_id IS NULL THEN 0
                      WHEN a.active=1 AND a.ready=1 THEN 1 ELSE 2 END,
                 COALESCE(a.created_at,d.created_at) DESC,d.rowid DESC
    """, (course, json.dumps(list(members))))
    selected = {}
    for row in ranked:
        item = members[row["draft_id"]]
        selected.setdefault(item["lesson"], item)
    return {item["draft_id"]: item["request_key"] for item in selected.values()}


def _rows(connection, course, sample_id):
    # Restrict the query to authored material. Never copy a database, a work
    # directory, a receipt, a test run, a session ID or student-provided code.
    selections = _selection_keys(connection, course, sample_id)
    records = connection.execute("""
        SELECT d.draft_id, d.revision, d.published_assignment_id, d.document_json,
               (SELECT MAX(revision) FROM assignment_document_revisions
                WHERE assignment_id=d.published_assignment_id) AS description_version,
               (SELECT due_at FROM bundle_assignment_releases
                WHERE assignment_id=d.published_assignment_id AND course_key=d.course_key) AS extended
        FROM instructor_assignment_drafts d
        WHERE d.course_key=? AND d.deleted_at IS NULL
          AND (d.published_assignment_id IS NULL OR d.published_assignment_id<>?)
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x
                          WHERE x.assignment_id=d.published_assignment_id)
        ORDER BY d.created_at, d.draft_id""", (course, sample_id or ""))
    size = 0
    for row in records:
        document = json.loads(row["document_json"])
        if document["language"] == "python":
            size += len(row["document_json"])
            _check(size <= 6 * MAX_FILE)
            yield dict(row, selection_key=selections.get(row["draft_id"])), document


def _key(row):
    return (row["draft_id"], row["revision"], row["published_assignment_id"],
            row["description_version"] or 0, row["extended"], row["selection_key"])


def _snapshot(connection, course, sample_id, handle):
    from autograde.assignment_admin import MAX_ZIP_BYTES, MAX_DRAFT_BYTES, _upload_metadata
    from autograde.assignment_documents import current, digest
    from autograde.python_semester import STEPS

    items, keys, selected = [], [], set()
    scheduled = False
    with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_STORED) as archive:
        for i, (row, document) in enumerate(_rows(connection, course, sample_id)):
            _check(i < MAX_ITEMS)
            keys.append(_key(row))
            published = row["published_assignment_id"]
            if published:
                latest = current(connection, course, published, with_history=False)
                _check(latest["sha256"] == digest(latest["content"]))
                document["description"] = latest["content"]
                document["due_at"] = row["extended"]
            preserve = bool(row["selection_key"] and not published and
                            (document["opens_at"] or document["due_at"]))
            scheduled |= preserve
            raw = _encoded(_body(document, keep_dates=preserve))
            _check(len(raw) <= MAX_DOCUMENT)
            archive.writestr(f"{i}/problem.json", raw)
            uploads, total = {}, 0
            for role, length, metadata in connection.execute(
                    "SELECT role,length(archive),metadata_json FROM instructor_assignment_uploads "
                    "WHERE draft_id=? ORDER BY role", (row["draft_id"],)):
                _check(role in ROLES and 0 < length <= MAX_ZIP_BYTES and handle.tell() + length <= MAX_FILE)
                data = connection.execute(
                    "SELECT archive FROM instructor_assignment_uploads WHERE draft_id=? AND role=?",
                    (row["draft_id"], role)).fetchone()[0]
                info = _upload_metadata(role, data, "python")
                _check(info == json.loads(metadata))
                total += info["size_bytes"]
                _check(total <= MAX_DRAFT_BYTES)
                archive.writestr(f"{i}/{role}.zip", data)
                uploads[role] = _sha(data)
            item = dict(document=_sha(raw), uploads=uploads)
            if row["selection_key"]:
                # Keep the public lesson slug even if a teacher retitles or rewrites
                # the material. Never persist a session's request key or draft ID.
                name = row["selection_key"].rsplit(":", 1)[1]
                _check(name in STEPS and name not in selected)
                selected.add(name)
                item["lesson"] = name
            items.append(item)
        version = SCHEDULE_FORMAT if scheduled else SEMESTER_FORMAT if selected else FORMAT
        archive.writestr("manifest.json", _encoded(dict(format=version, items=items)))
    _check(handle.tell() <= MAX_FILE)
    return keys


class AssignmentLibrary:
    """Accessed by one classroom under an exclusive app lock. Detect external edits."""
    def __init__(self, path):
        self.path = Path(path)
        self._directory = self._file = self._keys = None

    def _unchanged(self):
        _check(_stamp(self.path.parent, directory=True) == self._directory)
        _check(_stamp(self.path) == self._file)

    def restore(self, admin, course, sample_id):
        from autograde.platform_auth import new_public_id
        from autograde.platform_state import utc_iso

        with _protected():
            _check(self._keys is None)
            self._directory = _stamp(self.path.parent, directory=True)
            self._file = _stamp(self.path)
            records = []
            if self._file is not None:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(self.path, flags), "rb") as source:
                    info = os.fstat(source.fileno())
                    _check((info.st_dev, info.st_ino) == self._file[:2])
                    records = _read(source)
            self._unchanged()
            if records:
                admin._require_runtime("python")
                admin._course(course)
                with admin.state._write() as connection:
                    admin._course_transaction(connection, course)
                    for document, uploads, metadata, name in records:
                        draft_id = new_public_id("draft")
                        # A fresh token keeps the previous classroom's receipt invalid.
                        request = f"semester:{os.urandom(32).hex()}:{name}" if name else None
                        checksum = _sha(_encoded(dict(document=document, uploads=metadata)))
                        admin._insert_draft(connection, course, draft_id, utc_iso(), request,
                                            checksum, document, uploads, metadata)
                    self._unchanged()
            with admin.state._connection() as connection:
                connection.execute("BEGIN")
                keys = [_key(row) for row, _ in _rows(connection, course, sample_id)]
            # A fresh lesson has only the built-in sample. If a user authored
            # more items before first attachment, do not treat them as saved.
            self._keys = keys if len(keys) == len(records) else []
            return len(records)

    def changed(self, admin, course, sample_id):
        with _protected():
            self._unchanged()
            with admin.state._connection() as connection:
                connection.execute("BEGIN")
                return self._keys != [_key(row) for row, _ in _rows(connection, course, sample_id)]

    def save(self, admin, course, sample_id):
        with _protected():
            self._unchanged()
            # Write inside the private directory. On interruption the previous
            # complete file is still readable, never replace it with partial data.
            scratch = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".saving-",
                                                 delete=False) as handle:
                    scratch = Path(handle.name)
                    with admin.state._connection() as connection:
                        connection.execute("BEGIN")
                        try:
                            keys = _snapshot(connection, course, sample_id, handle)
                        finally:
                            connection.rollback()
                    handle.flush()
                    os.fsync(handle.fileno())
                _stamp(scratch)
                self._unchanged()
                os.replace(scratch, self.path)
                self._file = _stamp(self.path)
                self._keys = keys
                return len(keys)
            finally:
                if scratch is not None:
                    scratch.unlink(missing_ok=True)


class LibrarySession:
    """Serialise successful instructor writes and both exit buttons in this demo only."""
    def __init__(self, path, channel, admin, lesson):
        self.library = AssignmentLibrary(path)
        self.channel, self.lesson = channel, lesson
        self.args = (admin, lesson.course, lesson.assignment)
        self.guard = threading.Lock()
        self.problem = False
        self.stopped = False
        self.count = self.library.restore(*self.args)
        self.channel.send("library", count=self.count)
        controller = lesson.web.facade.instructor
        self.controller = controller
        self.original = controller.request
        self.invoke = lesson.invoke
        controller.request = self.request
        lesson.invoke = self.action

    def checkpoint(self, *, finishing):
        try:
            changed = self.library.changed(*self.args)
            if changed:
                self.count = self.library.save(*self.args)
            if changed or self.problem:
                self.channel.send("library", count=self.count)
            self.problem = False
            return True
        except LibraryError:
            if finishing or not self.problem:
                self.channel.send("libraryBlocked" if finishing else "libraryProblem")
            self.problem = True
            return False

    def request(self, method, path, *args, **kwargs):
        if method != "POST" or not self.controller.matches(path):
            return self.original(method, path, *args, **kwargs)
        with self.guard:
            if self.stopped or self.lesson.ended.is_set():
                from autograde.platform_service import PlatformResponse
                return PlatformResponse(410, "수업이 종료되어 변경 사항을 저장하지 못했습니다.",
                                        {"Content-Type": "text/plain; charset=utf-8"})
            try:
                return self.original(method, path, *args, **kwargs)
            finally:
                # A handler can fail building its response after SQLite committed.
                self.checkpoint(finishing=False)

    def action(self, action, *args, **kwargs):
        if action == "/finish":
            with self.guard:
                if not self.lesson.ended.is_set() and self.lesson.seat.status not in ("starting", "running"):
                    if not self.checkpoint(finishing=True):
                        return 507, {}
                return self.invoke(action, *args, **kwargs)
        status, data = self.invoke(action, *args, **kwargs)
        if status == 200 and isinstance(data, dict) and "students" in data:
            data["library"] = {"count": self.count, "problem": self.problem}
        return status, data

    def disconnect(self):
        # The native process may lose its parent after a crash. Do not allow
        # any further edits while the disposable server is being torn down.
        with self.guard:
            self.stopped = True
            if not self.lesson.ended.is_set():
                _check(self.checkpoint(finishing=True))
