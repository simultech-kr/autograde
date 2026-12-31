"""Read a Python term or teaching workbook ZIP into private draft inputs. Never extract, run or publish them."""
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


# The offline workbook is a small, closed catalog. Pin each reviewed private
# export, never accept arbitrary nested ZIPs or trust a filename as provenance.
# tests/unit/test_workbook_import.py compares every variant with the writer.
_WORKBOOK_HASHES = {
    "count-50": "f24ebe3af5d447fb7fb6df562d061c1882b099c206cbe2018d51fa5d65befce1",
    "count-55": "bc1329111014e0dbb0c011b59f536be1547171fabe89a6e6cc93fb3fbabfb17e",
    "count-60": "8396eeb2d0a36739bc72c825efb154e562f702bb2004e0fadfc01102997135b8",
    "count-65": "8df5f3621395fb4f464b066624bf3670117f884420c744a9c9b1b2c89988308e",
    "count-70": "cbd930670e13c36eca93655b5c8f77bc31324e7a7e6e9e2ef1a6a68b3c50764b",
    "count-75": "eb5b2ff412871c63ffbc571268334a2c16ab115d94e69cca990b723e512214db",
    "count-80": "d2a5b50faae0762423df625fef6b309e28a67b67be02d86286b60c019f06f456",
    "count-85": "069ed2ad28407f26ccc2a91b858fced6cca7974dc8245a4d904ef15d0b14c68f",
    "count-90": "36d1a76653b008499aac705d5a4959a28139bfcb9e3abd828be138cafb03ea3b",
    "streak-50": "30752ebcfc9fa0e34a4c11570f2419a12610f832d0f7dff58ffd90ba9a82fc2d",
    "streak-55": "e0ead0428ab2a448b88bcd5566c07f149e4902a8e977c2851526af90c1efe315",
    "streak-60": "37e415fe619e0cef057fafe788f9cb11f7ce808461618367cf7f58403de4fede",
    "streak-65": "94eddc4c74916f05a0ef1e87824891a7fbae025e5824b49de69bb2943b8fa110",
    "streak-70": "1812a7819b142c1ad8f80d7f9b167c19b489d80d252976b8bce2a913f07196c6",
    "streak-75": "4b0d015fb7be94f0f68965b6f855d258833a462d54688ef93be52361d77d0c86",
    "streak-80": "527a3e6903abac68ebc597ab006dfcc202b8aa26052653976e8af6a8bb8f4011",
    "streak-85": "a6336199e3757562f93140669e79d5e1a8f9c4dca56582fb6403cc0c9591ab68",
    "streak-90": "6671fadf794e575d4300cc0da003ca8d0b07ed263887dc8a13e6e6cd6d7f94ef",
    "best-2": "f6f0045e6be2a358795e39163c5e28bbe7d24d51bd9d38c4381181e05603bb1c",
    "best-3": "e802223388a84df3ea6570abee219f52808f91cf53ed7d9a717e8dff926b9101",
    "best-4": "ae449e190255864685d7e4d8f6e18a24e581d530e1a67675b0ae01518474974f",
    "best-5": "267ca137d991f17d86a2efefddd70a8697782b10201557c61d19dc296166c2d1",
}


class WorkbookDrafts(list):
    """Rows in writer order, with identities independent of the outer ZIP."""

    def __init__(self, drafts, digests):
        super().__init__(drafts)
        self.digests = tuple(digests)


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
    # Both writers use short ASCII names, stored entries and no comments.
    # Check the actual directory walk as well as the advertised count *before*
    # ZipFile allocates ZipInfo objects. ZIP64 is outside this small format.
    end = len(content) - 22
    _require(end >= 30 and content[end:end + 4] == b"PK\x05\x06")
    count, size = struct.unpack_from("<HL", content, end + 10)
    _require(1 < count <= 1 + 4 * _MAX_ITEMS and 46 * count <= size <= 96 * count)
    _preflight(content)
    return count, end - size


def _members(archive, content, count, central_offset, *, flags=0):
    entries = archive.infolist()
    names = set(archive.namelist())
    _require(len(entries) == len(names) == count and not archive.comment)
    offset = 0
    for entry in sorted(entries, key=lambda item: item.header_offset):
        _require(entry.header_offset == offset and entry.orig_filename == entry.filename
                 and entry.filename.isascii() and entry.flag_bits == flags and not entry.extra and not entry.comment
                 and not (entry.external_attr & 0x410)
                 and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                 and entry.compress_type == zipfile.ZIP_STORED
                 and 0 < entry.file_size == entry.compress_size <= admin.MAX_ZIP_BYTES)
        # Neither writer streams descriptors. Refuse to import a
        # damaged local header even when the central index alone still reads.
        local = struct.unpack_from("<4s2xHH4xLLLHH", content, offset)
        _require(local == (b"PK\x03\x04", flags, zipfile.ZIP_STORED, entry.CRC, entry.file_size,
                           entry.file_size, len(entry.filename), 0))
        offset += 30 + len(entry.filename) + entry.file_size
    _require(offset == central_offset)
    return names


def _workbook(archive, content, count, central_offset):
    # The browser writes ZIP32, uncompressed, with UTF-8 filename flags.
    _require(2 <= count <= 4 and len(content) <= 32 << 10)
    _members(archive, content, count, central_offset, flags=0x800)
    entries = archive.infolist()
    _require(entries[0].filename == "READ-ME.txt" and entries[0].file_size <= 4 << 10)
    # The note is strictly inert. Check its index against the actual titles
    # but never render, persist or act on any text from this file.
    lines = archive.read(entries[0]).decode("utf-8-sig").splitlines()
    _require(lines and lines[0] == "Autograde · 교수자용 과제 등록 자료")
    index = [line for line in lines if "    Autograde-Python-" in line]
    _require(len(index) == count - 1)
    drafts, digests = [], []
    kinds = ("count", "streak", "best")
    previous = -1
    for note, entry in zip(index, entries[1:]):
        name = entry.filename
        key = name.removeprefix("Autograde-Python-").removesuffix("-instructor.zip")
        _require(key in _WORKBOOK_HASHES and name == f"Autograde-Python-{key}-instructor.zip")
        position = kinds.index(key.split("-")[0])
        _require(position > previous)
        previous = position
        raw = archive.read(entry)
        digest = sha256(raw).hexdigest()
        _require(digest == _WORKBOOK_HASHES[key])
        # Match the single-assignment import checks before writing any row.
        doc, uploads = admin._parse_assignment_archive(raw)
        _require(doc["language"] == "python" and not doc["opens_at"] and not doc["due_at"]
                 and note == doc["title"] + "    " + name)
        drafts.append((doc, uploads, admin._draft_uploads(uploads, "python"), None))
        digests.append(digest)
    return WorkbookDrafts(drafts, digests)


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
        raise ValueError("학기 ZIP 또는 교수자용 수업 묶음 ZIP을 선택하세요.")
    if len(content) > MAX_TERM_BYTES:
        raise ValueError("학기 ZIP은 64 MiB 이하이어야 합니다.")
    try:
        count, central_offset = _directory(content)
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if "READ-ME.txt" in archive.namelist():
                return _workbook(archive, content, count, central_offset)
            return _records(archive, _members(archive, content, count, central_offset))
    except _RoleArchiveError:
        raise
    except (ValueError, TypeError, KeyError, OverflowError, RuntimeError, EOFError, OSError,
            struct.error, zipfile.BadZipFile, zlib.error):
        raise ValueError("학기 ZIP 또는 수업 묶음의 구성을 확인할 수 없습니다. "
                         "‘학기 수업 보관’에서 저장한 ZIP이나 ‘수업 묶음 만들기’에서 받은 교수자용 ZIP을 "
                         "그대로 선택하세요. 학생용 파일은 등록할 수 없습니다. "
                         "과제 한 개의 등록 자료는 ‘단일 과제 가져오기’에서 여세요.") from None
