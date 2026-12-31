"""Compose the portal's private score exercises from the reviewed offline exports.

Only public_examples() is intended for a browser. catalog() returns private bytes
for python_term_import.preview/create, never a public handout. Regenerate the
package resource with scripts/score_workshop/server_catalog.py on the build host.
"""
from __future__ import annotations

from base64 import b64decode
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
from struct import pack
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile
from zlib import crc32

from .assignment_admin import practice_examples
from .python_term_archive import _WORKBOOK_HASHES

_KINDS = ("count", "streak", "best")
_INVALID = "실습 문제를 한 개 이상 선택하고 각 문제의 조건을 확인하세요."
_UNAVAILABLE = "점수 실습 예제를 불러올 수 없습니다. 운영자에게 설치 파일 확인을 요청하세요."


class _Lesson(NamedTuple):
    archive: bytes
    title: str
    summary: str
    examples: tuple[tuple[str, str], ...]


def _lesson(key: str, encoded: str) -> _Lesson:
    raw = b64decode(encoded, validate=True)
    if sha256(raw).hexdigest() != _WORKBOOK_HASHES[key]:
        raise ValueError
    # Verify each ZIP before reading even its public description. Other members
    # are only consumed by the existing, permission-checked import transaction.
    with ZipFile(BytesIO(raw)) as bundle:
        document = json.loads(bundle.read("document.json"))
    examples = practice_examples(document)
    if len(examples) != 3:
        raise ValueError
    task = document["description"].split("\n\n", 2)[1]
    output = document["description"].split("## 출력\n\n")[1].split(" 안내 문구")[0]
    summary = task.removeprefix("한 학생의 가상 퀴즈 점수가 응시 순서대로 주어집니다. ") + " " + output
    return _Lesson(raw, document["title"], summary, tuple((e["input"], e["output"]) for e in examples))


@lru_cache(maxsize=1)
def _lessons() -> dict[str, _Lesson]:
    try:
        path = files("autograde").joinpath("workshops").joinpath("python_score_catalog.json")
        rows = json.loads(path.read_bytes())
        if not isinstance(rows, dict) or rows.keys() != _WORKBOOK_HASHES.keys():
            raise ValueError
        return {key: _lesson(key, rows[key]) for key in _WORKBOOK_HASHES}
    except (OSError, ValueError, TypeError, KeyError, IndexError, BadZipFile):
        raise ValueError(_UNAVAILABLE) from None


def public_examples() -> dict[str, dict]:
    """Return fresh JSON-compatible copies of explicitly public values only."""
    return {key: dict(title=row.title, description=row.summary,
                      examples=[dict(input=i, output=o) for i, o in row.examples])
            for key, row in _lessons().items()}


def _bundle(entries: list[tuple[str, bytes]]) -> bytes:
    """The offline writer marks ASCII filenames UTF-8 too. Match that ZIP32 layout.

    zipfile resets this flag for ASCII on write. Use fixed stored entries here
    rather than overriding a private zipfile method or altering a finished ZIP.
    """
    local, directory = bytearray(), bytearray()
    for name, data in entries:
        path = name.encode("ascii")
        header = pack("<5H3L2H", 20, 0x800, 0, 0, 33, crc32(data), len(data), len(data), len(path), 0)
        directory += b"PK\x01\x02\x14\x03" + header + pack("<3H2L", 0, 0, 0, 0o100600 << 16, len(local)) + path
        local += b"PK\x03\x04" + header + path + data
    end = pack("<4s4H2LH", b"PK\x05\x06", 0, 0, len(entries), len(entries), len(directory), len(local), 0)
    return bytes(local + directory + end)


def catalog(spec: str) -> bytes:
    """Accept one to three exact keys in teaching order, at most one per topic."""
    if not isinstance(spec, str) or not 1 <= len(spec) <= len("count-90,streak-90,best-5"):
        raise ValueError(_INVALID)
    keys = spec.split(",")
    if len(keys) > len(_KINDS) or any(key not in _WORKBOOK_HASHES for key in keys):
        raise ValueError(_INVALID)
    kinds = [key.split("-")[0] for key in keys]
    if kinds != [kind for kind in _KINDS if kind in kinds]:
        raise ValueError(_INVALID)

    lessons = _lessons()
    rows = [(f"Autograde-Python-{key}-instructor.zip", lessons[key]) for key in keys]
    # The note is part of the outer review digest, so retain even line endings
    # and the instructions used by scripts/score_workbook/faculty.js.
    note = "\r\n".join([
        "Autograde · 교수자용 과제 등록 자료",
        "정답과 비공개 테스트가 포함되어 있습니다. 학생에게 보내지 마세요.",
        "",
        "수업 묶음에 포함된 과제",
        *(item.title + "    " + name for name, item in rows),
        "",
        "1. 대상 분반에서 과제 관리 → Python 학기 ZIP 가져오기를 엽니다.",
        "2. ‘수업 묶음’ 안내가 있으면 다운로드한 교수자용 ZIP을 통째로 선택합니다. 압축을 풀지 마세요.",
        "3. 제목과 배점을 검토하고 필요한 과제만 선택합니다. 일정을 정한 뒤 비공개 초안으로 저장합니다.",
        "4. 각 초안에서 정답 100점, 예시 오답 60점과 학생 미리보기를 확인한 뒤 공개합니다.",
        "5. 포털에서 문제나 테스트를 바꿨다면 포털에서 갱신한 학생 자료를 사용하세요.",
        "",
        "‘수업 묶음’ 안내가 없는 이전 서버에서는 바깥 ZIP만 풀고 과제 관리 → 이전 과제 가져오기에서 안쪽 ZIP을 하나씩 등록합니다.",
        "",
    ])
    return _bundle([("READ-ME.txt", note.encode("utf-8-sig")), *((name, row.archive) for name, row in rows)])
