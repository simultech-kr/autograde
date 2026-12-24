"""In-memory proof of a paired semester download for the disposable Mac class."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
import re
import stat
from urllib.parse import parse_qsl, urlsplit
from zipfile import ZipFile


# This guide checks a small synthetic class, not arbitrary institutional archives.
_LIMITS = {"grades.csv": 4 << 20, "submissions.zip": 16 << 20}
_POLICIES = ("latest", "best")
_MAX_PREVIEWS = 8


def _stamp(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size


def _current(path):
    if path.resolve(strict=True) != path:
        raise ValueError
    return _stamp(path.lstat())


def _read(binding):
    path, stamp = binding
    if _current(path) != stamp:
        raise ValueError
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != stamp:
            raise ValueError
        data = stream.read(stamp[-1] + 1)
    if len(data) != stamp[-1] or _current(path) != stamp:
        raise ValueError
    return data


def _member(archive, name, limit):
    if not 0 < archive.getinfo(name).file_size <= limit:
        raise ValueError
    return archive.read(name)


def _contains(data, grades, course, policy, assignment, student, submission):
    """Only called after checking both files against the authorized server response."""
    from autograde.instructor_submission_downloads import _component
    from autograde.semester_results import semester_csv

    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or _member(archive, "grades.csv", len(grades)) != grades:
            return False
        doc = json.loads(_member(archive, "manifest.json", 4 << 20))
        if (doc["schema"] != "autograde.semester-submissions.v1" or doc["course_key"] != course
                or doc["policy"] != policy):
            return False
        owner, = (s for s in doc["students"] if s["student_key"] == student)
        cell, = (c for c in owner["cells"] if c["assignment_id"] == assignment)
        if (cell["submission_id"] != submission or not cell["has_receipt"] or not cell["receipt_id"]
                or cell["state"] != "published" or cell["score"] is None):
            return False

        # A score alone cannot distinguish two receipts. The signed ZIP binds
        # the receipt above, and its ordered cells must reproduce the full CSV.
        index, = (i for i, a in enumerate(doc["assignments"]) if a["assignment_key"] == cell["assignment_key"])
        if owner["cells"][index] is not cell or semester_csv(doc) != grades:
            return False

        root = "students/" + _component(student)
        directory = root + "/" + _component(cell["assignment_key"]) + f'-v{cell["version"]:d}'
        if owner["directory"] != root or cell["directory"] != directory:
            return False
        name = directory + "/main.py"
        source = _member(archive, name, 1 << 20)
        item, = (f for f in doc["file_inventory"]["files"] if f["path"] == name)
        return item["size"] == len(source) and item["sha256"] == "sha256:" + sha256(source).hexdigest()


def _verify(room, cookies, query, files, assignment, student, submission):
    from autograde.platform_service import PlatformBinaryResponse, PlatformFileResponse

    # Replay only the two fixed, read-only endpoints. The instructor controller
    # rechecks the current grant, signed selection, snapshot and source receipts.
    request = room["instructor"].request
    base = f'/courses/{room["course"]}/instructor/semester-results/'
    sheet = request("GET", base + "grades.csv", query, cookies)
    if not isinstance(sheet, PlatformBinaryResponse) or sheet.status != 200:
        return False
    grades = _read(files["grades.csv"])
    if grades != sheet.body:
        return False
    bundle = request("GET", base + "submissions.zip", query, cookies)
    if not isinstance(bundle, PlatformFileResponse) or bundle.status != 200:
        return False
    data = _read(files["submissions.zip"])
    if sha256(data).hexdigest() != bundle.headers["X-Autograde-SHA256"]:
        return False
    return (_contains(data, grades, room["course"], query["policy"], assignment, student, submission)
            and all(_current(path) == stamp for path, stamp in files.values()))


class ReceiptPairs:
    """Remember recent local file bindings only. Never persist cookies, scores or sources."""

    def __init__(self):
        self._previews = {}

    def observe(self, room, cookies, url, path):
        # Browser callback: no server calls, file reads or archive processing.
        try:
            if not cookies or len(url) > 8192:
                return
            parsed = urlsplit(url)
            name = parsed.path.rsplit("/", 1)[-1]
            if (name not in _LIMITS or parsed.fragment or not name.endswith(path.suffix) or not path.suffix
                    or url.partition("?")[0] != room["base"] + "/semester-results/" + name):
                return
            origin = room["base"].removesuffix(f'/courses/{room["course"]}/instructor')
            if (origin != room.get("origin", origin)
                    or not re.fullmatch(r"https://127\.0\.0\.1(?::[0-9]{1,5})?", origin)):
                return
            fields = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True,
                               errors="strict", max_num_fields=4)
            query = dict(fields)
            if (len(query) != len(fields) or query["policy"] not in _POLICIES or not query["snapshot"]
                    or query["scope"] != "all" or set(query) - {"scope", "selection", "snapshot", "policy"}):
                return
            stamp = _current(path)
            if not 0 < stamp[-1] <= _LIMITS[name]:
                return
            # Only a whole-class pair from the same preview, in either download order.
            key = room["base"], tuple(sorted(fields))
            files = self._previews.pop(key, {})
            files[name] = path, stamp
            self._previews[key] = files
            if len(self._previews) > _MAX_PREVIEWS:
                del self._previews[next(iter(self._previews))]
        except (KeyError, OSError, RuntimeError, TypeError, ValueError):
            return

    def matched(self, room, cookies, assignment_id, student_key, submission_id):
        if not all((cookies, assignment_id, student_key, submission_id)):
            return ()
        found = set()
        for (base, fields), files in reversed(self._previews.items()):
            query = dict(fields)
            if base != room["base"] or query["policy"] in found or files.keys() != _LIMITS.keys():
                continue
            try:
                if _verify(room, cookies, query, files, assignment_id, student_key, submission_id):
                    found.add(query["policy"])
            except Exception:
                # A revoked grant, stale preview or changed attachment proves nothing.
                # Never forward provider errors, signed links or file paths to the guide.
                continue
        return tuple(policy for policy in _POLICIES if policy in found)
