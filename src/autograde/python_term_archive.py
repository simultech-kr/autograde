"""Read a Mac Python term ZIP into private draft inputs. Never extract, run or publish them."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import stat
import struct
import zipfile
import zlib

from . import assignment_admin as admin
from .python_semester import STEPS
from .student_materials import _zip_preflight

MAX_TERM_BYTES = 64 << 20
_MAX_ITEMS = 100
_ROLES = {"starter", "solution", "negative"}
_V1 = "autograde.python.authoring.v1"
_V2 = "autograde.python.authoring.v2"
_V3 = "autograde.python.authoring.v3"


class _RoleArchiveError(ValueError):
    """A safe position and fixed label, never values supplied by the archive."""


def _require(condition):
    if not condition:
        raise ValueError


def _preflight(data):
    _zip_preflight(data)
    # ZipFile can prefer a ZIP64 locator over the checked 32-bit directory.
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    _require(end >= 20 and data[end - 20:end - 16] != b"PK\x06\x07")


def _directory(content):
    # The Mac writer uses short ASCII names, stored entries and no comments.
    # Check the actual directory walk as well as the advertised count *before*
    # ZipFile allocates ZipInfo objects. ZIP64 is outside this small format.
    end = len(content) - 22
    _require(end >= 30 and content[end:end + 4] == b"PK\x05\x06")
    count, size = struct.unpack_from("<HL", content, end + 10)
    _require(1 < count <= 1 + 4 * _MAX_ITEMS and 46 * count <= size <= 96 * count)
    _preflight(content)
    return count, end - size


def _members(archive, content, count, central_offset):
    entries = archive.infolist()
    names = set(archive.namelist())
    _require(len(entries) == len(names) == count and not archive.comment)
    offset = 0
    for entry in sorted(entries, key=lambda item: item.header_offset):
        _require(entry.header_offset == offset and entry.orig_filename == entry.filename
                 and entry.filename.isascii() and not entry.flag_bits and not entry.extra and not entry.comment
                 and not (entry.external_attr & 0x410)
                 and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                 and entry.compress_type == zipfile.ZIP_STORED
                 and 0 < entry.file_size == entry.compress_size <= admin.MAX_ZIP_BYTES)
        # The native writer never streams descriptors. Refuse to import a
        # damaged local header even when the central index alone still reads.
        local = struct.unpack_from("<4s2xHH4xLLLHH", content, offset)
        _require(local == (b"PK\x03\x04", 0, zipfile.ZIP_STORED, entry.CRC, entry.file_size,
                           entry.file_size, len(entry.filename), 0))
        offset += 30 + len(entry.filename) + entry.file_size
    _require(offset == central_offset)
    return names


def _read_json(archive, names, name, limit):
    names.remove(name)
    _require(archive.getinfo(name).file_size <= limit)
    raw = archive.read(name)
    value = admin._export_json(raw)
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    _require(raw == canonical.encode("utf-8"))
    return value, sha256(raw).hexdigest()


def _records(archive, names):
    manifest, _ = _read_json(archive, names, "manifest.json", 64 << 10)
    version, items = manifest["format"], manifest["items"]
    _require(set(manifest) == {"format", "items"} and version in (_V1, _V2, _V3)
             and isinstance(items, list) and 0 < len(items) <= _MAX_ITEMS)
    lessons = set()
    drafts = []
    for index, item in enumerate(items):
        _require(isinstance(item, dict) and set(item) - {"lesson"} == {"document", "uploads"}
                 and isinstance(item["uploads"], dict) and item["uploads"].keys() <= _ROLES)
        lesson = item.get("lesson")
        if "lesson" in item:
            _require(version != _V1 and lesson in STEPS and lesson not in lessons)
            lessons.add(lesson)

        doc, digest = _read_json(archive, names, f"{index}/problem.json", 2 << 20)
        _require(item["document"] == digest and doc["language"] == "python" and admin._document(doc) == doc)
        # Hello World uses virtual inputs. Uploaded archives would be hidden in
        # its editor and never used for grading.
        _require(doc["mode"] != "template" or not item["uploads"])
        # Only a v3 lesson slot preserves the schedule. Other drafts can
        # retain a deadline solely when it controls delayed result release.
        if not (version == _V3 and lesson):
            _require(doc["opens_at"] is None and (doc["due_at"] is None or doc["result_policy"] == "after_deadline"))

        uploads = {}
        for role, expected in item["uploads"].items():
            name = f"{index}/{role}.zip"
            names.remove(name)
            data = archive.read(name)
            _require(sha256(data).hexdigest() == expected)
            # Apply the same HTTP transfer limits even to an unfinished draft.
            # _draft_uploads then validates every path, source and Python README.
            try:
                _preflight(data)
                admin._export_members(data, {}, role=True)
            except (ValueError, zipfile.BadZipFile, RuntimeError, EOFError, OSError, struct.error, zlib.error):
                label = {"starter": "학생용", "solution": "정답", "negative": "오답"}[role]
                raise _RoleArchiveError(
                    f"학기 ZIP의 {index + 1}번째 과제에서 {label} ZIP을 읽지 못했습니다. "
                    "해당 코드 자료를 저장 또는 Deflate 방식의 ZIP으로 다시 압축하고 "
                    "원본 초안에서 교체한 뒤 학기 ZIP을 다시 저장하세요.") from None
            uploads[role] = data
        drafts.append((doc, uploads, admin._draft_uploads(uploads, "python"), lesson))
    _require(not names and (version != _V3 or lessons))
    return drafts


def read_archive(content: bytes) -> list[tuple[dict, dict, dict, str | None]]:
    """Validate all drafts in manifest order before returning any of them."""
    if not isinstance(content, bytes) or not content:
        raise ValueError("Mac 시연 앱에서 저장한 교수자용 학기 ZIP을 선택하세요.")
    if len(content) > MAX_TERM_BYTES:
        raise ValueError("학기 ZIP은 64 MiB 이하이어야 합니다.")
    try:
        count, central_offset = _directory(content)
        with zipfile.ZipFile(BytesIO(content)) as archive:
            return _records(archive, _members(archive, content, count, central_offset))
    except _RoleArchiveError:
        raise
    except (ValueError, TypeError, KeyError, OverflowError, RuntimeError, EOFError, OSError,
            struct.error, zipfile.BadZipFile, zlib.error):
        raise ValueError("학기 ZIP의 과제 구성이나 파일을 확인할 수 없습니다. "
                         "Mac 시연 앱의 ‘학기 수업 보관’에서 과제 1~100개를 다시 저장하세요.") from None
