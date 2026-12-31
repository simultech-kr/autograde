"""Revisioned instructor assignment service and its bounded validation worker.

Controllers must authenticate and enforce Origin/CSRF before calling this
service. It accepts files, never user-supplied paths, commands or grader code.
"""
from __future__ import annotations

from contextlib import nullcontext

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import signal
import sqlite3
import stat
import subprocess
import tempfile
import threading
import tokenize
import unicodedata
import zipfile
import zlib

from .assignment_case_review import case_review, description_warning, example_table_rows
from .assignment_languages import authoring_languages
from .platform_auth import new_public_id
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .platform_grader import PilotLocalGrader, PILOT_LOCAL_RUNNER
from .platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from .student_deadlines import pending_extensions

MAX_ZIP_BYTES = 5 * 1024 * 1024
MAX_ASSIGNMENT_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_EXPANDED_BYTES = 20 * 1024 * 1024
MAX_DRAFT_BYTES = 50 * 1024 * 1024
MAX_PRACTICE_EXAMPLES = 5
MAX_PRACTICE_TITLE_BYTES = 800
MAX_PRACTICE_IO_BYTES = 4096
PYTHON_EDITOR_BYTES = 32 * 1024
_PYTHON_EDITORS = {"starter": ("starter",), "grading": ("solution", "negative")}
MAX_FILES = 1000
MAX_QUEUED = 10
MAX_RELEASE_BATCH = 20
DOCUMENT_FIELDS = {"title", "description", "language", "mode", "platform", "opens_at", "due_at", "result_policy", "tests", "negative_score"}


class _ValidationGrader(PilotLocalGrader):
    def close(self):
        # Our fixed assessment handles SIGTERM by cleaning its active child
        # process group. Give it bounded cleanup time before the generic final
        # SIGKILL fallback. Arbitrary CLI assessments do not use this subclass.
        with self._lifecycle_lock:
            active = tuple(self._active_processes.values())
        for process in active:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for process in active:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        super().close()


def initialize_guidance_groups(db):
    """Per-instructor publication receipts. Never duplicate comments or roster identifiers."""
    db.execute("""CREATE TABLE IF NOT EXISTS instructor_guidance_groups (
        group_id TEXT PRIMARY KEY NOT NULL,
        course_key TEXT NOT NULL REFERENCES admin_courses(course_key),
        assignment_id TEXT NOT NULL REFERENCES bundle_assignment_releases(assignment_id),
        actor TEXT NOT NULL CHECK(length(actor) BETWEEN 1 AND 128 AND actor<>'shared-instructor'),
        case_filter TEXT NOT NULL CHECK(length(case_filter) BETWEEN 1 AND 24),
        at TEXT NOT NULL CHECK(length(at)=27),
        proof TEXT NOT NULL CHECK(length(proof)=64 AND proof NOT GLOB '*[^a-f0-9]*'),
        count INTEGER NOT NULL CHECK(typeof(count)='integer' AND count BETWEEN 1 AND 100)
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS instructor_guidance_history
                  ON instructor_guidance_groups(course_key,assignment_id,actor,at DESC,group_id)""")


def initialize_assignment_admin(target):
    """Run inside the caller's migration transaction (no executescript)."""
    if not isinstance(target, sqlite3.Connection):
        with target._write() as connection:
            initialize_assignment_admin(connection)
        return
    initialize_guidance_groups(target)
    for sql in (
        """CREATE TABLE IF NOT EXISTS instructor_assignment_drafts (
            draft_id TEXT PRIMARY KEY, course_key TEXT NOT NULL, revision INTEGER NOT NULL,
            document_json TEXT NOT NULL, published_assignment_id TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT)""",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_uploads (
            draft_id TEXT NOT NULL REFERENCES instructor_assignment_drafts(draft_id),
            role TEXT NOT NULL, archive BLOB NOT NULL, metadata_json TEXT NOT NULL,
            PRIMARY KEY(draft_id, role))""",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_create_requests (
            course_key TEXT NOT NULL, request_key TEXT NOT NULL,
            draft_id TEXT NOT NULL REFERENCES instructor_assignment_drafts(draft_id),
            document_digest TEXT NOT NULL, PRIMARY KEY(course_key,request_key))""",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_origins (
            draft_id TEXT PRIMARY KEY REFERENCES instructor_assignment_drafts(draft_id),
            source_assignment_id TEXT NOT NULL REFERENCES bundle_assignment_releases(assignment_id),
            assignment_key TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_jobs (
            job_id TEXT PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES instructor_assignment_drafts(draft_id),
            course_key TEXT NOT NULL, revision INTEGER NOT NULL, status TEXT NOT NULL,
            assignment_id TEXT, details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT)""",
        "CREATE INDEX IF NOT EXISTS instructor_jobs_queue ON instructor_assignment_jobs(status, created_at)",
        "CREATE INDEX IF NOT EXISTS instructor_jobs_draft ON instructor_assignment_jobs(draft_id)",
        "CREATE INDEX IF NOT EXISTS instructor_jobs_release ON instructor_assignment_jobs(assignment_id)",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_events (
            id INTEGER PRIMARY KEY, course_key TEXT NOT NULL, draft_id TEXT,
            action TEXT NOT NULL, created_at TEXT NOT NULL, assignment_id TEXT)""",
        """CREATE TABLE IF NOT EXISTS instructor_assignment_deletions (
            assignment_id TEXT PRIMARY KEY REFERENCES bundle_assignment_releases(assignment_id),
            course_key TEXT NOT NULL, deleted_at TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS instructor_assignment_deletions_course ON instructor_assignment_deletions(course_key,deleted_at)",
        """CREATE TRIGGER IF NOT EXISTS instructor_assignment_deletion_scope
            BEFORE INSERT ON instructor_assignment_deletions
            WHEN NOT EXISTS (SELECT 1 FROM bundle_assignment_releases
                WHERE assignment_id=NEW.assignment_id AND course_key=NEW.course_key
                AND active=0 AND ready=0)
            BEGIN SELECT RAISE(ABORT, 'assignment_deletion_requires_archive'); END""",
        """CREATE TRIGGER IF NOT EXISTS instructor_assignment_deleted_release_guard
            BEFORE UPDATE ON bundle_assignment_releases
            WHEN EXISTS (SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=OLD.assignment_id)
                AND (NEW.active<>0 OR NEW.ready<>0 OR NEW.due_at IS NOT OLD.due_at)
            BEGIN SELECT RAISE(ABORT, 'assignment_deleted'); END""",
        """CREATE TRIGGER IF NOT EXISTS instructor_assignment_deleted_check_guard
            BEFORE INSERT ON bundle_release_checks
            WHEN EXISTS (SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=NEW.assignment_id)
            BEGIN SELECT RAISE(ABORT, 'assignment_deleted'); END""",
    ):
        target.execute(sql)
    columns = {row[1] for row in target.execute("PRAGMA table_info(instructor_assignment_drafts)")}
    if "deleted_at" not in columns:
        target.execute("ALTER TABLE instructor_assignment_drafts ADD COLUMN deleted_at TEXT")
    # Existing v12 tables gain deleted_at above. SQLite validates a partial
    # index's predicate immediately, even inside the migration transaction.
    target.execute("""CREATE INDEX IF NOT EXISTS instructor_drafts_unpublished
                      ON instructor_assignment_drafts(course_key)
                      WHERE published_assignment_id IS NULL AND deleted_at IS NULL""")
    event_columns = {row[1] for row in target.execute("PRAGMA table_info(instructor_assignment_events)")}
    if "assignment_id" not in event_columns:
        target.execute("ALTER TABLE instructor_assignment_events ADD COLUMN assignment_id TEXT")
    # Version 11/13 databases do not yet contain the document table. Version 15
    # reruns this initializer after that table has been migrated.
    if target.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assignment_document_revisions'").fetchone():
        target.execute("""CREATE TRIGGER IF NOT EXISTS instructor_assignment_deleted_document_guard
            BEFORE INSERT ON assignment_document_revisions
            WHEN NEW.revision>0 AND EXISTS (
                SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=NEW.assignment_id)
            BEGIN SELECT RAISE(ABORT, 'assignment_deleted'); END""")
    from .python_practice_store import initialize as initialize_practice
    initialize_practice(target)


def _source_filename(language):
    if language not in ("c", "cpp", "python"):
        raise ValueError("C17, C++17, Python 3.12 중 하나를 선택하세요.")
    return {"c": "main.c", "cpp": "main.cpp", "python": "main.py"}[language]


def _zip_files(content, language):
    main = _source_filename(language)
    if not isinstance(content, bytes) or len(content) > MAX_ZIP_BYTES:
        raise ValueError("ZIP은 5 MiB 이하이어야 합니다.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, ValueError) as exc:
        raise ValueError("올바른 ZIP 파일이 필요합니다.") from exc
    files, names, total = {}, set(), 0
    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_FILES:
            raise ValueError("ZIP은 1000개 항목 이하이어야 합니다.")
        for entry in entries:
            name = entry.filename.rstrip("/")
            path = PurePosixPath(name)
            components = name.split("/")
            mode = (entry.external_attr >> 16) & 0xffff
            if (not name or "\\" in name or ":" in name or path.is_absolute()
                    or any(part in {"", ".", ".."} or part.endswith((".", " ")) for part in components)
                    or any(ord(character) < 32 or ord(character) == 127 or character in '<>"|?*' for character in name)
                    or entry.flag_bits & 1 or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR))):
                raise ValueError("ZIP에 허용되지 않은 경로나 링크가 있습니다.")
            key = unicodedata.normalize("NFC", name).casefold()
            if key in names or any(component.split(".")[0].upper() in
                    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
                    for component in components):
                raise ValueError("ZIP에 중복되거나 예약된 파일 이름이 있습니다.")
            names.add(key)
            if entry.is_dir():
                continue
            if language == "python":
                if name != main and path.suffix.lower() not in {".md", ".txt"}:
                    raise ValueError("Python ZIP에는 최상위 main.py 한 개와 문서(.md, .txt)만 넣으세요.")
            elif path.suffix.lower() not in {".c", ".cpp", ".h", ".hpp", ".md", ".txt", ".sln", ".vcxproj", ".filters"}:
                raise ValueError("소스·문서·Visual Studio 프로젝트 파일만 업로드할 수 있습니다.")
            total += entry.file_size
            if total > MAX_EXPANDED_BYTES or entry.file_size > MAX_EXPANDED_BYTES:
                raise ValueError("ZIP 해제 용량은 20 MiB 이하이어야 합니다.")
            try:
                with archive.open(entry) as stream:
                    data = stream.read(MAX_EXPANDED_BYTES + 1)
            except (zipfile.BadZipFile, RuntimeError, EOFError, NotImplementedError, zlib.error) as exc:
                raise ValueError("ZIP 파일이 손상되었습니다.") from exc
            if len(data) != entry.file_size or len(data) > MAX_EXPANDED_BYTES:
                raise ValueError("ZIP 파일 크기가 올바르지 않습니다.")
            files[name] = data
    if main not in files:
        raise ValueError(f"ZIP 최상위에 {main} 파일이 필요합니다. 상위 폴더 없이 다시 압축하세요.")
    if len(files[main]) > 1024 * 1024:
        raise ValueError(f"{main}은 1 MiB 이하이어야 합니다.")
    # Reject file/directory alias collisions before any extraction.
    file_names = {unicodedata.normalize("NFC", name).casefold() for name in files}
    if any(unicodedata.normalize("NFC", str(parent)).casefold() in file_names for name in files
           for parent in PurePosixPath(name).parents if str(parent) != "."):
        raise ValueError("ZIP 파일과 디렉터리 경로가 충돌합니다.")
    return files


def _score_number(raw, label):
    if not isinstance(raw, bool):
        try:
            value = float(raw)
            if math.isfinite(value):
                return value
        except (TypeError, ValueError, OverflowError):
            pass
    raise ValueError(f"{label}에 유효한 숫자를 입력하세요.")


def _validate_practice_example(document, item):
    if not isinstance(item["practice"], bool):
        raise ValueError("로컬 연습 예제 설정은 true 또는 false를 선택하세요.")
    if not item["practice"]:
        return
    if document["language"] != "python" or document["mode"] != "direct":
        raise ValueError("로컬 연습 예제는 Python 직접 작성 과제에서만 설정할 수 있습니다.")
    if item["public"] is not True:
        raise ValueError("로컬 연습 예제는 학생에게 공개하는 테스트만 선택하세요.")
    for key, label, limit in (("title", "제목", MAX_PRACTICE_TITLE_BYTES),
                              ("input", "입력", MAX_PRACTICE_IO_BYTES),
                              ("output", "예상 출력", MAX_PRACTICE_IO_BYTES)):
        text = item[key]
        if "\r" in text or "\x00" in text:
            raise ValueError("로컬 연습 예제의 줄바꿈은 LF만 사용하고 NUL 문자를 제거하세요.")
        try:
            size = len(text.encode("utf-8"))
        except UnicodeEncodeError:
            raise ValueError(f"로컬 연습 예제의 {label}을 UTF-8 텍스트로 입력하세요.") from None
        if size > limit:
            raise ValueError(f"로컬 연습 예제의 {label}은 UTF-8 기준 {limit}바이트 이하로 입력하세요.")


def _with_draft_title(previous, fields):
    """Keep a matching Markdown heading paired with its draft title, never rewrite a custom heading."""
    revised = {**previous, **fields}
    before, after = previous["title"], revised["title"]
    text = revised["description"]
    if (before == after or not isinstance(after, str) or not isinstance(text, str)
            or any(c in after or c in before for c in ("\r", "\n"))):
        return revised
    header = "# " + before
    if all(body.partition("\n")[0].removesuffix("\r") == header for body in (previous["description"], text)):
        updated = "# " + after + text[len(header):]
        if len(updated) > 20000:
            raise ValueError("과제 제목을 반영하면 문제 설명이 20,000자를 넘습니다. 설명을 줄여 주세요.")
        revised["description"] = updated
    return revised


def _document(fields):
    if set(fields) - DOCUMENT_FIELDS:
        raise ValueError("지원하지 않는 과제 설정입니다.")
    result = {"title": "Hello World", "description": "Hello, World! 한 줄과 줄바꿈을 출력하세요.",
              "language": "cpp", "mode": "template", "platform": "linux", "opens_at": None,
              "due_at": None, "result_policy": "immediate", "tests": [], "negative_score": 5, **fields}
    for key, limit in (("title", 200), ("description", 20000)):
        if not isinstance(result[key], str) or len(result[key]) > limit or (key == "title" and not result[key].strip()):
            raise ValueError(f"{key} 길이를 확인하세요.")
    _source_filename(result["language"])
    if result["mode"] not in ("template", "direct") or result["platform"] not in ("linux", "windows"):
        raise ValueError("과제 유형과 실행 환경을 확인하세요.")
    if result["language"] == "python":
        # Python uses the same IDE package and Linux grading runner on every seat.
        result["platform"] = "linux"
        if result["mode"] == "direct" and "negative_score" not in fields:
            result["negative_score"] = 0
    if result["result_policy"] not in ("immediate", "score_only", "after_deadline"):
        raise ValueError("결과 공개 방식을 확인하세요.")
    for key in ("opens_at", "due_at"):
        result[key] = utc_iso(result[key]) if result[key] else None
    if result["opens_at"] and result["due_at"] and result["opens_at"] >= result["due_at"]:
        raise ValueError("마감은 시작 이후여야 합니다.")
    if result["result_policy"] == "after_deadline" and not result["due_at"]:
        raise ValueError("마감 후 공개 방식에는 마감 시각이 필요합니다.")
    tests = result["tests"]
    if not isinstance(tests, list) or len(tests) > 50:
        raise ValueError("테스트는 1~50개를 사용하세요.")
    normalized = []
    for test in tests:
        if not isinstance(test, dict):
            raise ValueError("테스트 설정이 올바르지 않습니다.")
        unknown = set(test) - {"title", "input", "output", "weight", "public", "hint", "evaluation", "practice"}
        if unknown:
            # Report bounded field names only; private inputs/expected outputs
            # and unsupported field values must never appear in this message.
            names = sorted(
                ("".join(character if character.isprintable() else "?" for character in name[:40])
                 + ("…" if len(name) > 40 else "")) if isinstance(name, str) else "(문자열이 아닌 필드명)"
                for name in unknown
            )
            shown = ", ".join(names[:5]) + (f" 외 {len(names) - 5}개" if len(names) > 5 else "")
            raise ValueError(f"테스트 설정이 올바르지 않습니다. 지원하지 않는 필드: {shown}. 채점 ZIP 형식과 서버 버전을 확인하세요.")
        item = {"title": "테스트", "input": "", "output": "", "weight": 1, "public": False, **test}
        if any(not isinstance(item[key], str) for key in ("title", "input", "output")) or len(item["title"]) > 200:
            raise ValueError("테스트 입력/출력은 텍스트여야 합니다.")
        if "hint" in item and (not isinstance(item["hint"], str) or len(item["hint"]) > 2048):
            raise ValueError("학생용 수정 가이드는 2048자 이하의 텍스트여야 합니다.")
        if "evaluation" in item and (not isinstance(item["evaluation"], str) or len(item["evaluation"]) > 2048):
            raise ValueError("학생 공개 평가 요소는 2048자 이하의 텍스트여야 합니다.")
        item["weight"] = _score_number(item["weight"], "테스트 배점")
        if not 0 < item["weight"] <= 10000 or not isinstance(item["public"], bool):
            raise ValueError("배점 및 공개 설정을 확인하세요.")
        if "practice" in item:
            _validate_practice_example(result, item)
        normalized.append(item)
    if sum(item.get("practice") is True for item in normalized) > MAX_PRACTICE_EXAMPLES:
        raise ValueError(f"로컬 연습 예제는 최대 {MAX_PRACTICE_EXAMPLES}개까지 선택하세요.")
    if len(json.dumps(normalized, ensure_ascii=False).encode()) > 1024 * 1024:
        raise ValueError("테스트 전체 크기는 1 MiB 이하이어야 합니다.")
    result["tests"] = normalized
    result["negative_score"] = _score_number(result["negative_score"], "오답 기대 점수")
    maximum = 10 if result["mode"] == "template" else sum(test["weight"] for test in normalized)
    if result["negative_score"] < 0 or (maximum and result["negative_score"] >= maximum):
        raise ValueError("오답 기대 점수는 0 이상 만점 미만이어야 합니다.")
    if result["mode"] == "template":
        result["negative_score"] = 5
        result["tests"] = []
    return result


def practice_examples(document):
    """Return only explicitly selected inputs and answers from a valid Python draft."""
    if (not isinstance(document, dict) or document.get("language") != "python"
            or document.get("mode") != "direct" or document.get("platform") != "linux"):
        return []
    # A saved draft may include extra administrative metadata. Never serialize
    # it or rely on truthy flags in unvalidated historical records.
    try:
        fields = {key: document[key] for key in DOCUMENT_FIELDS}
        if _document(fields) != fields:
            return []
    except (KeyError, TypeError, ValueError, OverflowError):
        return []
    return [{key: item[key] for key in ("title", "input", "output")}
            for item in fields["tests"] if item["public"] is True and item.get("practice") is True]


def _grading_configuration(document):
    """Keep the grader's tests.json independent of pre-submission practice settings."""
    return {"mode": document["mode"], "language": document["language"],
            "tests": [{k: v for k, v in test.items() if k != "practice"} for test in document["tests"]]}


def _template_materials(document):
    """One source of truth for instructor previews and immutable starter files."""
    filename = _source_filename(document["language"])
    solution = {
        "c": '#include <stdio.h>\nint main(void){puts("Hello, World!");return 0;}\n',
        "cpp": '#include <iostream>\nint main(){std::cout << "Hello, World!\\n";return 0;}\n',
        "python": 'print("Hello, World!")\n',
    }[document["language"]]
    negative = "pass\n" if document["language"] == "python" else "int main(void){return 0;}\n"
    result = {role: {filename: source.encode()} for role, source in
              (("starter", negative), ("solution", solution), ("negative", negative))}
    result["starter"]["README.md"] = (document["description"] + "\n").encode("utf-8")
    if document["language"] == "python":
        result["starter"][filename] = "# 아래에 답안을 작성하세요.\n".encode("utf-8")
    elif document["platform"] == "windows":
        language = "C" if document["language"] == "c" else "CXX"
        result["starter"]["CMakeLists.txt"] = (
            f"cmake_minimum_required(VERSION 3.20)\nproject(HelloWorld LANGUAGES {language})\n"
            f"add_executable(hello {filename})\n"
            f"set_target_properties(hello PROPERTIES {language}_STANDARD 17 {language}_STANDARD_REQUIRED YES {language}_EXTENSIONS NO)\n").encode()
    return result


def _template_archive(document):
    """Build a reproducible student-only starter archive for one document."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(_template_materials(document)["starter"].items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(entry, content)
    content = output.getvalue()
    # Keep generation and upload validation on one contract. This also makes it
    # difficult for a later template change to accidentally add private files.
    _zip_files(content, document["language"])
    return content


def _archive_files(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(entry, content)
    return output.getvalue()


def _grading_template_archive(document):
    """Build one private instructor bundle containing positive/negative examples and tests."""
    materials = _template_materials(document)
    filename = _source_filename(document["language"])
    tests = document.get("tests") or [{
        "title": "예시 출력 테스트 - 과제에 맞게 수정",
        "input": "",
        "output": "Hello, World!\n",
        "weight": 10,
        "public": True,
    }]
    negative_score = document.get("negative_score", 0)
    if document["language"] == "python" and not document.get("tests"):
        # This ZIP is imported in direct mode with a single 10-point output test.
        negative_score = 0
    configuration = {"negative_score": negative_score, "tests": tests}
    files = {
        f"solution/{filename}": materials["solution"][filename],
        f"negative/{filename}": materials["negative"][filename],
        "tests.json": (json.dumps(configuration, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "README.md": (
            "# Autograde 채점 템플릿\n\n"
            "solution과 negative 코드를 실제 과제에 맞게 수정하고 tests.json의 입력, 예상 출력, "
            "배점 및 공개 여부를 확인하세요. 이 ZIP은 학생에게 제공하지 않습니다.\n\n"
            "## 학생에게 제공되는 수정 안내\n\n"
            "채점 결과에는 확인된 실패 단계, 수정 가이드, 확인 가능한 소스 위치가 포함됩니다. "
            "컴파일 실패로 실행하지 못한 항목은 미검사로 구분합니다. "
            "public이 true인 테스트만 제목·입력·예상 출력이 공개됩니다. "
            "비공개 테스트 자료와 학생 프로그램의 원시 출력, 컴파일 로그는 공개하지 않습니다.\n\n"
            "각 테스트에 선택 항목 evaluation으로 학생 공개 평가 요소(2048자 이하)를 작성할 수 있습니다. "
            "evaluation은 public이 false여도 통과·실패·미검사 모두에서 학생에게 공개됩니다. "
            "평가할 개념과 요구사항을 간결하게 적고 정답·비공개 입력·예상 출력은 넣지 마세요.\n\n"
            "각 테스트에 선택 항목 hint로 수정 가이드(2048자 이하)를 작성할 수 있습니다. "
            "hint는 public이 false여도 해당 테스트 실패 시 학생에게 공개됩니다. "
            "정답이나 비공개 입력 대신 점검할 개념·경계 조건을 안내하세요.\n\n"
            "서버를 업데이트한 뒤 미공개 초안을 수정·저장하여 새 리비전으로 검증하고 공개해야 새 채점기가 적용됩니다. "
            "이미 공개한 과제의 채점 파일과 이전 제출 결과는 자동으로 변경되지 않습니다.\n"
        ).encode("utf-8"),
    }
    return _archive_files(files)


def _grading_bundle(content, language):
    """Validate and decode the exact instructor grading-template contract."""
    if not isinstance(content, bytes) or len(content) > MAX_ZIP_BYTES:
        raise ValueError("채점 템플릿 ZIP은 5 MiB 이하이어야 합니다.")
    filename = _source_filename(language)
    required = {f"solution/{filename}", f"negative/{filename}", "tests.json"}
    allowed = required | {"README.md"}
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, ValueError) as exc:
        raise ValueError("올바른 채점 템플릿 ZIP이 필요합니다.") from exc
    files, seen, total = {}, set(), 0
    with archive:
        entries = archive.infolist()
        if not entries or len(entries) > len(allowed):
            raise ValueError("채점 템플릿 파일 구성을 확인하세요.")
        for entry in entries:
            name = unicodedata.normalize("NFC", entry.filename)
            mode = (entry.external_attr >> 16) & 0xffff
            if (entry.is_dir() or name not in allowed or name.casefold() in seen or entry.flag_bits & 1
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                raise ValueError("채점 템플릿에 허용되지 않은 파일이나 링크가 있습니다.")
            seen.add(name.casefold())
            total += entry.file_size
            if total > MAX_EXPANDED_BYTES or entry.file_size > MAX_EXPANDED_BYTES:
                raise ValueError("채점 템플릿 해제 용량은 20 MiB 이하이어야 합니다.")
            try:
                with archive.open(entry) as stream:
                    data = stream.read(MAX_EXPANDED_BYTES + 1)
            except (zipfile.BadZipFile, RuntimeError, EOFError, NotImplementedError, zlib.error) as exc:
                raise ValueError("채점 템플릿 ZIP이 손상되었습니다.") from exc
            if len(data) != entry.file_size or len(data) > MAX_EXPANDED_BYTES:
                raise ValueError("채점 템플릿 파일 크기가 올바르지 않습니다.")
            files[name] = data
    if not required <= set(files):
        raise ValueError(f"solution/{filename}, negative/{filename}, tests.json이 필요합니다.")
    if len(files[f"solution/{filename}"]) > 1024 * 1024 or len(files[f"negative/{filename}"]) > 1024 * 1024:
        raise ValueError("정답·오답 소스는 각각 1 MiB 이하이어야 합니다.")
    try:
        configuration = json.loads(files["tests.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("tests.json은 UTF-8 JSON이어야 합니다.") from exc
    if not isinstance(configuration, dict) or set(configuration) != {"tests", "negative_score"}:
        raise ValueError("tests.json에는 tests와 negative_score만 입력하세요.")
    return files, configuration


def _upload_metadata(role, content, language):
    files = _zip_files(content, language)
    if language == "python" and role == "starter":
        # The bundled IDE runs UTF-8 sources up to 512 KiB per file.
        source = files["main.py"]
        if len(source) > 512 * 1024:
            raise ValueError("IDE에서 연습할 학생용 main.py는 512 KiB 이하로 줄여 주세요.")
        try:
            source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("학생용 main.py를 UTF-8로 저장한 뒤 다시 압축하세요.") from exc
        if b"\x00" in source:
            raise ValueError("학생용 main.py는 UTF-8 텍스트 파일이어야 합니다.")
    return {"role": role, "files": sorted(files), "size_bytes": sum(map(len, files.values())),
            "sha256": hashlib.sha256(content).hexdigest(),
            "source_sha256": hashlib.sha256(files[_source_filename(language)]).hexdigest()}


def _private_archives(content, language):
    files, configuration = _grading_bundle(content, language)
    filename = _source_filename(language)
    return {
        role: _archive_files({filename: files[f"{role}/{filename}"]})
        for role in ("solution", "negative")
    }, configuration


def _export_json(data):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON fields")
        return result

    value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    # Reject NaN, infinities and isolated UTF-16 surrogates before storing or comparing.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    return value


def _export_members(content, limits, *, role=False, allow_repack=False):
    """Read a fixed set of members, never extract to disk or traverse nested archives."""
    from .student_materials import _zip_preflight
    _zip_preflight(content)  # Bound the actual directory count before allocating ZipInfo objects.
    methods = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    # Only already registered, integrity-checked role archives may be repacked.
    # Incoming assignment and grading ZIPs retain their original format restrictions.
    if role and allow_repack:
        methods += (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA)
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries = archive.infolist()
        if (not entries or min(entry.header_offset for entry in entries) != 0
                or (not role and len(entries) != len(limits)) or len(set(archive.namelist())) != len(entries)
                or (role and sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES)):
            raise ValueError("unexpected ZIP entries")
        files = {}
        for entry in entries:
            name = entry.filename
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if (entry.orig_filename != name or entry.flag_bits & 1 or entry.external_attr & 0x400
                    or (entry.external_attr & 0x10 and not entry.is_dir())
                    or entry.compress_type not in methods
                    or kind not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)
                    or (entry.is_dir() and (entry.file_size or not role or name.endswith("//")))):
                raise ValueError("invalid ZIP entry")
            # Role ZIPs may contain additional permitted files. _create_draft
            # checks all their paths, sizes, contents and SHA-256 via _upload_metadata.
            if entry.is_dir():
                with archive.open(entry) as stream:
                    if stream.read(1):
                        raise ValueError("nonempty ZIP directory")
                continue
            if name not in limits:
                if role:
                    continue
                raise ValueError("unknown ZIP entry")
            if entry.file_size > limits[name]:
                raise ValueError("ZIP member too large")
            with archive.open(entry) as stream:
                files[name] = stream.read(entry.file_size + 1)
            if len(files[name]) != entry.file_size:
                raise ValueError("incorrect ZIP size")
        if files.keys() != limits.keys():
            raise ValueError("missing ZIP member")
        return files


def valid_python_feedback(rubric, document):
    """Require one complete negative-example verdict per expected criterion."""
    if not isinstance(rubric, dict) or not rubric:
        return False
    if document["mode"] == "template":
        weights = {"compile": 2, "execution": 3, "output": 5}
    else:
        weights = {"compile": None}
        weights.update({f"case_{index}": test["weight"] for index, test in enumerate(document["tests"], 1)})
    if rubric.keys() != weights.keys():
        # Older size-limited responses could silently omit the last tests.
        return False
    for key, item in rubric.items():
        if (not isinstance(item, dict)
                or item.get("status") not in ("passed", "failed")
                or (key == "compile" and item["status"] != "passed")
                or not all(isinstance(item.get(field), str) and item[field].strip() for field in ("title", "feedback"))
                or not isinstance(item.get("hint", ""), str)
                or ("line" in item and type(item["line"]) is not int)):
            return False
        if weights[key] is None:
            if "score" in item or "max_score" in item:
                return False
            continue
        if (type(item.get("max_score")) not in (float, int) or item["max_score"] != weights[key]
                or type(item.get("score")) not in (float, int)
                or item["score"] != (weights[key] if item["status"] == "passed" else 0)):
            return False
    from .assignment_admin_operations import python_negative_matches
    return (any(item["status"] == "failed" for item in rubric.values())
            and python_negative_matches(sum(item.get("score", 0) for item in rubric.values()),
                                        document["negative_score"], sum(w for w in weights.values() if w is not None)))


def _python_answer(source):
    """Catch accidentally copied answers even when the starter has a TODO banner.

    Compare token boundaries without executing or compiling uploaded files. Keep
    literal text, significant newlines and the actual block structure. Incomplete
    student scaffolds are allowed and may not tokenize yet.
    """
    source = source.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    source = source.lstrip(b"\n").rstrip(b" \t\n")
    signature = hashlib.sha256()
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source.decode("utf-8")).readline)
        for token in tokens:
            if token.type in {tokenize.COMMENT, tokenize.NL}:
                continue
            if token.type == tokenize.ERRORTOKEN:
                return b"raw:" + source
            text = b"" if token.type in {tokenize.NEWLINE, tokenize.INDENT} else token.string.encode("utf-8")
            signature.update(token.type.to_bytes(2, "big"))
            signature.update(len(text).to_bytes(4, "big"))
            signature.update(text)
    except (UnicodeError, tokenize.TokenError, SyntaxError):
        return b"raw:" + source
    return b"tokens:" + signature.digest()


def _public_python_fields(document, starter):
    """Mirror the handout and grader's student-facing fields, not the private rubric."""
    yield "과제 제목", document["title"]
    yield "과제 설명", document["description"]
    for name, data in starter.items():
        if name != "README.md":  # Regenerated from the description and practice cases.
            yield ("학생용 main.py" if name == "main.py" else "학생용 추가 문서"), data.decode("utf-8-sig", "replace")
    feedback = document["result_policy"] != "score_only"
    for number, test in enumerate(document["tests"], 1):
        if test["public"] and (feedback or test.get("practice")):
            for key, label in (("title", "제목"), ("input", "입력"), ("output", "예상 출력")):
                # Public arrays can contain part of a different input. Compare
                # the complete lines of those examples, unlike prose and hints.
                yield f"{number}번 테스트 {label}", test[key], key in ("input", "output")
        # Hints and evaluation criteria can be shown even for private tests.
        if feedback:
            for key, label in (("hint", "힌트"), ("evaluation", "평가 요소")):
                yield f"{number}번 테스트 {label}", test.get(key, "")


def _python_copy_block(text, *, uncomment=False):
    """Match complete lines, including copies pasted as Python comments."""
    # Use a stream so a newline-heavy extra document doesn't allocate a huge list.
    block = io.StringIO()
    block.write("\n")
    for line in io.StringIO(text, newline=None):
        line = line.strip()
        if uncomment:
            line = line.removeprefix("#").lstrip()
        if line:
            block.write(line)
            block.write("\n")
    return block.getvalue()


def _copied_example(text, value, *, code):
    """Match a literal example in prose, excluding parts of identifiers and numbers."""
    start = text.find(value)
    while start >= 0:
        end = start + len(value)
        before = text[start - 1] if start else ""
        after = text[end:end + 1]
        if not (re.match(r"[\w.]" if code else r"[\w.+-]", before, re.ASCII)
                or re.match(r"\w", after, re.ASCII)
                or (after == "." and re.match("[0-9]", text[end + 1:end + 2]))):
            return True
        start = text.find(value, start + 1)
    return False


def _labelled_example_pairs(text):
    """Recognize complete, explicitly labelled pairs without guessing from numbers in prose."""
    if "|" in text:
        yield from example_table_rows(text)
    if ":" not in text and "：" not in text:
        return

    def literal(value):
        value = value.strip()
        if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
            return value[1:-1].strip()
        return value

    pending = None
    for number, line in enumerate(io.StringIO(text, newline=None), 1):
        previous, pending = pending, None
        line = line.strip().removeprefix("#").lstrip()
        if line.startswith(("- ", "* ", "+ ", "> ")):
            line = line[2:].lstrip()
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) != 2 or len(parts[0]) > 64:
            continue
        name = "".join(parts[0].lower().split()).removeprefix("**").removesuffix("**")
        value = parts[1].strip()
        if name in ("예시", "예제", "example", "sample"):
            pair = re.split(r"→|->|=>", value, maxsplit=1)
            if len(pair) == 2:
                yield number, literal(pair[0]), literal(pair[1])
        elif name in ("입력", "예시입력", "예제입력", "input", "sampleinput", "exampleinput"):
            # Match inline labels or two consecutive lines in the same field.
            pair = re.split(r"(?:[,;]\s*|\s)(?:예상\s*출력|출력|(?:expected\s*)?output)\s*[:：]",
                            value, maxsplit=1, flags=re.IGNORECASE)
            if len(pair) == 2:
                yield number, literal(pair[0]), literal(pair[1])
            else:
                pending = literal(value)
        elif previous and name in ("출력", "예상출력", "예시출력", "예제출력", "output", "expectedoutput",
                                   "sampleoutput", "exampleoutput"):
            yield number - 1, previous, literal(value)


def _check_python_disclosure(document, solution, fields):
    """Guard against accidental full copies without echoing either private value."""
    source = solution.decode("utf-8-sig", "replace")
    # A single import, expression or short input token can be a legitimate example.
    code = [line.strip() for line in io.StringIO(source, newline=None)
            if line.strip() and not line.lstrip().startswith("#")]
    answers = set()
    single = code[0] if len(code) == 1 else ""
    # First-week Python solutions often fit in one complete print expression.
    if len(code) >= 2 or (len(single) >= 8 and ("=" in single or "(" in single)
                          and not re.fullmatch(r"(?:input|print)\s*\(\s*\)", single)
                          and not re.fullmatch(r"(?:from|import)\s[^;]+", single)):
        # Keep a second spelling for exact copies that include interleaved comments.
        answers = {"\n".join(code), _python_copy_block(source).strip()}
    private = set()
    phrases = set()
    pairs = {}
    for number, test in enumerate(document["tests"], 1):
        if not test["public"]:
            pair = (test["input"].strip(), test.get("output", "").strip())
            if all(part and "\n" not in part and "\r" not in part for part in pair):
                pairs.setdefault(pair, number)
            block = _python_copy_block(test["input"])
            value = block.strip()
            if len(value.split(None, 1)) > 1:
                phrases.add(value)
            if len(value) >= 8 or value in phrases:
                private.add(block)
    if not answers and not private and not pairs:
        return
    for label, text, *example in fields:
        if pairs:
            for number, stdin, stdout in _labelled_example_pairs(text):
                case = pairs.get((stdin, stdout))
                if case:
                    raise ValueError(f"{label}에 비공개 테스트 입력과 예상 출력이 함께 표시됩니다. "
                                     f"{number}행의 예시를 지우거나 {case}번 테스트를 공개로 변경하세요.")
        for uncomment in ((False, True) if "#" in text else (False,)):
            visible = _python_copy_block(text, uncomment=uncomment)
            if any(_copied_example(visible, value, code=True) for value in answers):
                raise ValueError(f"{label}에 정답 코드 전체가 포함되어 있습니다. 정답을 제거한 뒤 다시 확인하세요.")
            if any(block in visible for block in private) or (
                    not any(example) and any(_copied_example(visible, value, code=False) for value in phrases)):
                raise ValueError(f"{label}에 비공개 테스트 입력 전체가 포함되어 있습니다. 다른 예시를 사용하세요.")


def _assignment_export(content):
    roles = ("starter", "solution", "negative")
    members = _export_members(content, {
        "document.json": 2 * 1024 * 1024, "download-info.json": 4096,
        **{f"{name}.zip": MAX_ZIP_BYTES for name in (*roles, "grading")},
    })
    info = _export_json(members["download-info.json"])
    if (set(info) != {"assignment_id", "draft_id", "origin", "unavailable"}
            or info["origin"] != "web" or info["unavailable"] != {}
            or not re.fullmatch(r"draft_[a-zA-Z0-9_-]{1,128}", info["draft_id"])
            or (info["assignment_id"] is not None and
                not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", info["assignment_id"]))):
        raise ValueError("incomplete export")
    raw = _export_json(members["document.json"])
    if set(raw) != DOCUMENT_FIELDS or raw["mode"] != "direct" or not raw["tests"]:
        raise ValueError("missing direct assignment settings")
    document = _document(raw)
    if document != raw:
        raise ValueError("inconsistent assignment settings")
    main = _source_filename(document["language"])
    code_limit = 1024 * 1024
    grading = _export_members(members["grading.zip"], {
        "tests.json": 2 * 1024 * 1024, f"solution/{main}": code_limit, f"negative/{main}": code_limit,
    })
    config = _export_json(grading["tests.json"])
    expected = {key: document[key] for key in ("tests", "negative_score")}
    # Unlike normal dict equality, JSON equality distinguishes 1 and true.
    if json.dumps(config, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("inconsistent grading settings")
    archives = {role: members[f"{role}.zip"] for role in roles}
    sources = {role: _export_members(data, {main: code_limit}, role=True)[main] for role, data in archives.items()}
    if any(sources[role] != grading[f"{role}/{main}"] for role in ("solution", "negative")):
        raise ValueError("inconsistent grading sources")
    if document["language"] == "python" and any(
            _python_answer(sources["solution"]) == _python_answer(sources[role]) for role in ("starter", "negative")):
        raise ValueError("duplicate Python answer")
    return document, archives


def _draft_uploads(archives, language):
    metadata = {role: _upload_metadata(role, data, language) for role, data in archives.items()}
    if sum(item["size_bytes"] for item in metadata.values()) > MAX_DRAFT_BYTES:
        raise ValueError("초안 전체 자료는 50 MiB 이하이어야 합니다.")
    return metadata


def _parse_assignment_archive(content):
    if not isinstance(content, bytes) or not content:
        raise ValueError("가져올 ‘등록 자료 전체’ ZIP을 선택하세요.")
    if len(content) > MAX_ASSIGNMENT_ARCHIVE_BYTES:
        raise ValueError("등록 자료 전체 ZIP은 25 MiB 이하이어야 합니다.")
    try:
        return _assignment_export(content)
    except (ValueError, TypeError, KeyError, OverflowError, zipfile.BadZipFile, RuntimeError,
            EOFError, OSError, zlib.error):
        # Never echo parser messages or untrusted names to the instructor.
        from .assignment_import_help import mismatch
        raise ValueError(mismatch(content)) from None


def _read_assignment_archive(content):
    """Check all upload limits even when no draft is actually written."""
    document, archives = _parse_assignment_archive(content)
    _draft_uploads(archives, document["language"])
    return document, archives


class AssignmentLanguageUnavailable(ValueError):
    code = "authoring_language_disabled"


class AssignmentAdminService:
    def __init__(self, state, paths, course_status=None, *, grading_runtime="pilot-local", runner_image=None,
                 languages=None, grading_slots=None):
        self.state, self.paths, self.course_status = state, paths, course_status
        self.grading_slots = grading_slots
        if grading_runtime not in {"pilot-local", "docker", "podman"}:
            raise ValueError("unsupported assignment validation runtime")
        self.languages = authoring_languages(grading_runtime, languages)
        if grading_runtime == "pilot-local":
            if runner_image is not None:
                raise ValueError("pilot-local authoring must not configure a container image")
        else:
            runner_image = normalize_runner_image(runner_image)
            RunnerImageAvailabilityChecker(runtime=grading_runtime).check(runner_image)
        self.grading_runtime, self.runner_image = grading_runtime, runner_image
        # Only the disposable Mac classroom has a pre-published, non-persistent example.
        self.demo_sample_id: str | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._grader_lock = threading.Lock()
        self._active_grader = None

    @property
    def python_enabled(self):
        return "python" in self.languages and self.grading_runtime in ("docker", "podman") and bool(self.runner_image)

    def _require_runtime(self, language):
        if language == "python" and (self.grading_runtime == "pilot-local" or not self.runner_image):
            raise AssignmentLanguageUnavailable("Python 과제는 Docker 또는 Podman 격리 채점이 필요합니다. "
                                                "운영자에게 Python 3.12 채점 이미지 설정을 요청하세요.")
        if language not in self.languages:
            raise AssignmentLanguageUnavailable("현재 서버에서 출제가 허용된 언어를 선택하세요. 기존 과제는 보존됩니다.")

    def _validation_instance_label(self):
        from .assignment_admin_operations import _grader_instance_label
        # Never share orphan-reconciliation scope with a student course worker.
        return "authoring-" + _grader_instance_label(self.paths, "validation").removeprefix("service-")

    def _course(self, course, *, publishing=False):
        if self.course_status:
            status = self.course_status(course)
            if isinstance(status, dict):
                status = status["status"]
            if status == "archived" or (publishing and status != "active"):
                raise PlatformConflict("수업 운영 상태를 확인하세요. 보관된 수업은 변경할 수 없습니다.")

    @staticmethod
    def _course_transaction(connection, course, *, publishing=False):
        # Recheck under the same write lock as queue/publish. A callback checked
        # before BEGIN alone would race course archival.
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_courses'").fetchone():
            row = connection.execute("SELECT status FROM admin_courses WHERE course_key=?", (course,)).fetchone()
            if row is None:
                raise PlatformNotFound("수업을 찾을 수 없습니다.")
            if row[0] == "archived" or (publishing and row[0] != "active"):
                raise PlatformConflict("수업 운영 상태를 확인하세요.")

    @staticmethod
    def _row(connection, course, draft_id):
        row = connection.execute(
            "SELECT * FROM instructor_assignment_drafts WHERE draft_id=? AND course_key=? AND deleted_at IS NULL",
            (draft_id, course),
        ).fetchone()
        if row is None:
            raise PlatformNotFound("과제 초안을 찾을 수 없습니다.")
        return row

    @staticmethod
    def _release(connection, course, assignment_id, *, allow_deleted=False):
        row = connection.execute(
            "SELECT * FROM bundle_assignment_releases WHERE course_key=? AND assignment_id=?",
            (course, assignment_id),
        ).fetchone()
        if row is None:
            raise PlatformNotFound("과제를 찾을 수 없습니다.")
        if not allow_deleted and connection.execute(
            "SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=?", (assignment_id,),
        ).fetchone():
            raise PlatformConflict("삭제된 과제입니다. 복원한 뒤 다시 시도하세요.")
        return row

    def _editable(self, connection, course, draft_id, revision):
        self._course_transaction(connection, course)
        row = self._row(connection, course, draft_id)
        if row["revision"] != int(revision):
            raise PlatformConflict("다른 창에서 변경되었습니다. 최신 초안을 다시 여세요.")
        if row["published_assignment_id"]:
            raise PlatformConflict("공개본은 수정할 수 없습니다. 새 초안으로 복제하세요.")
        if connection.execute("SELECT 1 FROM instructor_assignment_jobs WHERE draft_id=? AND status IN ('queued','running')", (draft_id,)).fetchone():
            raise PlatformConflict("검증 중에는 초안을 수정할 수 없습니다.")
        return row

    @staticmethod
    def _event(connection, course, draft, action, assignment_id=None):
        connection.execute(
            "INSERT INTO instructor_assignment_events(course_key,draft_id,action,created_at,assignment_id) VALUES (?,?,?,?,?)",
            (course, draft, action, utc_iso(), assignment_id),
        )

    @staticmethod
    def _draft_slots(connection, course):
        # A publication retains its draft as evidence and for future copies.
        # Only editable drafts consume working capacity, never past classes.
        archived = ""
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_courses'").fetchone():
            archived = (" AND NOT EXISTS (SELECT 1 FROM admin_courses c WHERE c.course_key=d.course_key "
                        "AND c.status='archived')")
        counts = connection.execute(
            "SELECT COUNT(*) total,COUNT(CASE WHEN course_key=? THEN 1 END) course_total "
            "FROM instructor_assignment_drafts d WHERE deleted_at IS NULL AND published_assignment_id IS NULL"
            + archived,
            (course,),
        ).fetchone()
        return max(0, min(100 - counts["course_total"], 500 - counts["total"]))

    def _draft_capacity_full(self, connection, course):
        return self._draft_slots(connection, course) == 0

    def create_draft(self, course, *, creation_key=None, **fields):
        if self.languages == ("python",):
            fields.setdefault("language", "python")
        return self._create_draft(course, creation_key, _document(fields), {})

    def create_python_workshop(self, course, *, creation_key, preset="python-bicycle", tariff=None):
        """One idempotent transaction. No blank draft or partially imported exercise on retry."""
        from .python_workshop import build_workshop
        self._require_runtime("python")
        if not creation_key:
            raise ValueError("새 등록 화면에서 예제 초안을 만들어 주세요.")
        try:
            workshop = build_workshop(preset, tariff=tariff) if tariff is not None else build_workshop(preset)
        except (OSError, KeyError, TypeError, IndexError, json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError("선택한 실습 파일을 읽을 수 없습니다. 관리자가 설치 자료를 확인할 때까지 다른 예제나 직접 작성을 이용하세요.") from exc
        archives, configuration = _private_archives(workshop["grading"], "python")
        archives["starter"] = workshop["starter"]
        return self._create_draft(course, creation_key, _document(workshop["document"] | configuration), archives)

    def preview_assignment_archive(self, course, content):
        """Check portability without running code, persisting a copy or reading source-course state."""
        self._course(course)
        document, _ = _read_assignment_archive(content)
        self._require_runtime(document["language"])
        tests = document["tests"]
        blocker = (case_review(document) or {}).get("blocker")
        return dict(title=document["title"], language=document["language"], platform=document["platform"],
                    test_count=len(tests), public_count=sum(t["public"] for t in tests),
                    practice_count=sum(bool(t.get("practice")) for t in tests),
                    max_score=sum(t["weight"] for t in tests), negative_score=document["negative_score"],
                    result_policy=document["result_policy"], requires_deadline=document["result_policy"] == "after_deadline",
                    sha256=hashlib.sha256(content).hexdigest(),
                    **({"review_blocker": blocker} if blocker else {}))

    def import_assignment_archive(self, course, content, *, creation_key, due_at=None, review_sha256=None):
        """Import materials only. Never copy identity, roster, schedule, validation or publication."""
        self._course(course)
        if not creation_key:
            raise ValueError("새 등록 화면에서 과제를 가져오세요.")
        # _create_draft validates all uploads while computing their metadata.
        document, archives = _parse_assignment_archive(content)
        digest = hashlib.sha256(content).hexdigest()
        if review_sha256 is not None and review_sha256 != digest:
            raise ValueError("확인한 파일과 다릅니다. ZIP을 다시 선택하고 저장 전 확인을 눌러 주세요.")
        if document["result_policy"] == "after_deadline" and due_at is None:
            raise ValueError("마감 후 공개 방식에는 새 마감 시각이 필요합니다.")
        try:
            document["due_at"] = utc_iso(due_at) if due_at is not None else None
        except (ValueError, TypeError, OverflowError):
            raise ValueError("새 마감 시각을 확인하세요.") from None
        document["opens_at"] = None
        return self._create_draft(course, creation_key, document, archives, archive_digest=digest)

    @staticmethod
    def _validate_creation_key(creation_key):
        if (not isinstance(creation_key, str) or not 16 <= len(creation_key) <= 128
                or not all(character.isascii() and (character.isalnum() or character in "_-") for character in creation_key)):
            raise ValueError("초안 생성 요청 식별자가 올바르지 않습니다.")

    def created_draft_id(self, course, creation_key):
        """Read the first-save receipt without creating, changing or reopening a draft."""
        self._validate_creation_key(creation_key)
        with self.state._connection() as connection:
            row = connection.execute(
                "SELECT draft_id FROM instructor_assignment_create_requests WHERE course_key=? AND request_key=?",
                (course, creation_key),
            ).fetchone()
            if row is None:
                return None
            # A deleted draft is not an invitation to retry the original POST.
            return self._row(connection, course, row["draft_id"])["draft_id"]

    def _previous_creation(self, connection, course, creation_key, document_digest):
        previous = connection.execute(
            "SELECT draft_id,document_digest FROM instructor_assignment_create_requests WHERE course_key=? AND request_key=?",
            (course, creation_key),
        ).fetchone()
        if previous:
            if previous["document_digest"] != document_digest:
                raise PlatformConflict("같은 생성 요청의 내용이 변경되었습니다. 새 등록 화면을 여세요.")
            return self.get_draft(course, previous["draft_id"], _connection=connection)

    def _create_draft(self, course, creation_key, document, archives, *, archive_digest=None):
        self._require_runtime(document["language"])
        draft_id, now = new_public_id("draft"), utc_iso()
        if creation_key is not None:
            self._validate_creation_key(creation_key)
        metadata = _draft_uploads(archives, document["language"])
        identity = {"document": document, "uploads": metadata} if archives else document
        if archive_digest is not None:
            # Different exports can normalize to the same draft after resetting dates.
            identity["archive_sha256"] = archive_digest
        document_digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            if creation_key is not None:
                previous = self._previous_creation(connection, course, creation_key, document_digest)
                if previous:
                    return previous
            if archive_digest is not None and document["due_at"] and document["due_at"] <= utc_iso():
                raise ValueError("새 마감은 현재 시각 이후로 지정하세요.")
            self._insert_draft(connection, course, draft_id, now, creation_key, document_digest,
                               document, archives, metadata, imported=archive_digest is not None)
        return self.get_draft(course, draft_id)

    def _insert_draft(self, connection, course, draft_id, now, creation_key, document_digest,
                      document, archives, metadata, *, imported=False):
        """Insert one checked draft in the caller's transaction, including uploads and history."""
        if self._draft_capacity_full(connection, course):
            raise PlatformConflict("저장 가능한 초안 한도에 도달했습니다.")
        connection.execute(
            "INSERT INTO instructor_assignment_drafts(draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at,deleted_at) VALUES (?,?,1,?,NULL,?,?,NULL)",
            (draft_id, course, json.dumps(document), now, now),
        )
        if creation_key is not None:
            connection.execute("INSERT INTO instructor_assignment_create_requests VALUES (?,?,?,?)", (course, creation_key, draft_id, document_digest))
        self._event(connection, course, draft_id, "created")
        if archives:
            connection.executemany(
                "INSERT INTO instructor_assignment_uploads VALUES (?,?,?,?)",
                [(draft_id, role, data, json.dumps(metadata[role])) for role, data in archives.items()],
            )
            self._event(connection, course, draft_id,
                        "imported_assignment_archive" if imported else "imported_python_workshop")

    @staticmethod
    def _public_version(connection, course, assignment_key, *, exclude=""):
        # A closed or scheduled release still occupies its version slot.
        return connection.execute(
            """SELECT r.assignment_id, r.title,
                      (EXISTS (SELECT 1 FROM platform_assignment_acceptances a WHERE a.assignment_id=r.assignment_id)
                       OR EXISTS (SELECT 1 FROM bundle_submission_requests s WHERE s.assignment_id=r.assignment_id)) AS has_activity
               FROM bundle_assignment_releases r
               WHERE r.course_key=? AND r.assignment_key=? AND r.assignment_id<>? AND r.ready=1 AND r.active=1
               LIMIT 1""", (course, assignment_key, exclude),
        ).fetchone()

    @property
    def _validation_image(self):
        return PILOT_LOCAL_RUNNER if self.grading_runtime == "pilot-local" else self.runner_image

    def outdated_validations(self, course, draft_ids, *, _connection=None):
        """Do not reuse checks against a previous image or ambiguous Python scores."""
        from .assignment_admin_operations import python_negative_matches

        if not draft_ids:
            return set()
        with (self.state._connection() if _connection is None else nullcontext(_connection)) as connection:
            rows = connection.execute(
                """SELECT d.draft_id, r.runner_image, r.max_score,
                          json_extract(j.details_json,'$.cases[0].score') AS solution,
                          json_extract(j.details_json,'$.cases[1].score') AS negative,
                          json_extract(j.details_json,'$.cases[1].expected_score') AS expected
                   FROM instructor_assignment_drafts d
                   JOIN instructor_assignment_jobs j ON j.rowid=(
                      SELECT rowid FROM instructor_assignment_jobs WHERE draft_id=d.draft_id
                      ORDER BY rowid DESC LIMIT 1)
                   LEFT JOIN bundle_assignment_releases r ON r.assignment_id=j.assignment_id AND r.course_key=d.course_key
                   WHERE d.course_key=? AND d.published_assignment_id IS NULL AND d.deleted_at IS NULL
                     AND j.revision=d.revision AND j.status='succeeded'
                     AND (r.runner_image IS NOT ? OR
                          (r.environment_package='python-3.12' AND r.rubric_version='fixed-stdio-oci-v1'))
                     AND d.draft_id IN (""" + ",".join("?" for _ in draft_ids) + ")",
                (course, self._validation_image, *draft_ids),
            )
            # Release checks store solution first and negative second, including
            # score-only jobs that have no public preview. Keep pre-case audits
            # readable and never change an already published assignment.
            return {row["draft_id"] for row in rows if row["runner_image"] != self._validation_image
                    or (row["negative"] is not None and (
                        row["solution"] != row["max_score"]
                        or not python_negative_matches(row["negative"], row["expected"], row["max_score"])))}

    def get_draft(self, course, draft_id, *, _connection=None, review_delivery=True):
        with (self.state._connection() if _connection is None else nullcontext(_connection)) as connection:
            if _connection is None and review_delivery:
                # Read the job, its revision and uploaded files from one snapshot.
                connection.execute("BEGIN")
            row = self._row(connection, course, draft_id)
            result = {**json.loads(row["document_json"]), **{key: row[key] for key in row.keys() if key != "document_json"}}
            result["uploads"] = [json.loads(upload[0]) for upload in connection.execute("SELECT metadata_json FROM instructor_assignment_uploads WHERE draft_id=? ORDER BY role", (draft_id,))]
            job = connection.execute("SELECT * FROM instructor_assignment_jobs WHERE draft_id=? ORDER BY rowid DESC LIMIT 1", (draft_id,)).fetchone()
            result["latest_check"] = self._job(job) if job else None
            result["can_publish"] = False
            result["visibility"] = "draft"
            result["deletion_at"] = None
            result["accepted_count"] = result["submission_count"] = 0
            if not row["published_assignment_id"]:
                checked = bool(job and job["status"] == "succeeded" and job["revision"] == row["revision"])
                if checked and self.outdated_validations(course, [draft_id], _connection=connection):
                    result["validation_outdated"] = True
                origin = connection.execute("SELECT assignment_key FROM instructor_assignment_origins WHERE draft_id=?",
                                            (draft_id,)).fetchone()
                if origin:
                    version = self._public_version(connection, course, origin["assignment_key"])
                    if version:
                        result["blocking_version"] = dict(version)
                result["can_publish"] = (checked and not result.get("validation_outdated")
                                         and not result.get("blocking_version")
                                         and (not result["due_at"] or result["due_at"] > utc_iso())
                                         and not (case_review(result) or {}).get("blocker"))
                # A prior server may have accepted a solution in the handout.
                # Preserve its validation history but never offer release on
                # that evidence alone. Metadata-only views defer ZIP inspection.
                if result["can_publish"] and result["language"] == "python" and result["mode"] == "direct":
                    if not review_delivery:
                        result["delivery_review_required"] = True
                        result["can_publish"] = False
                    else:
                        try:
                            self._check_python_starter(connection, draft_id, result)
                        except ValueError as exc:
                            result["disclosure_blocker"] = str(exc)
                            result["can_publish"] = False
            if row["published_assignment_id"]:
                release = connection.execute("SELECT * FROM bundle_assignment_releases WHERE assignment_id=?", (row["published_assignment_id"],)).fetchone()
                if release:
                    now = utc_iso()
                    result["visibility"] = ("inactive" if not release["active"] else "hidden" if not release["ready"]
                        else "scheduled" if release["opens_at"] and release["opens_at"] > now
                        else "closed" if release["due_at"] and release["due_at"] <= now else "open")
                    deletion = connection.execute(
                        "SELECT deleted_at FROM instructor_assignment_deletions WHERE assignment_id=?",
                        (release["assignment_id"],),
                    ).fetchone()
                    if deletion:
                        result["visibility"] = "deleted"
                        result["deletion_at"] = deletion["deleted_at"]
                    result["release_opens_at"] = release["opens_at"]
                    result["release_due_at"] = release["due_at"]
                    result["release_ready"] = bool(release["ready"])
                    result["accepted_count"] = connection.execute("SELECT COUNT(*) FROM platform_assignment_acceptances WHERE assignment_id=?", (release["assignment_id"],)).fetchone()[0]
                    result["submission_count"] = connection.execute("SELECT COUNT(*) FROM bundle_submission_requests WHERE assignment_id=?", (release["assignment_id"],)).fetchone()[0]
        if result["mode"] == "template":
            result["uploads"] = [{"role": role, "files": sorted(files), "size_bytes": sum(map(len, files.values())), "virtual": True}
                                 for role, files in _template_materials(result).items()]
        result["max_score"] = 10 if result["mode"] == "template" else sum(test["weight"] for test in result["tests"])
        return result

    @staticmethod
    def _save_event(connection, course, draft_id, revision, request_key, kind):
        """Persist response-loss evidence in the same transaction as the edit.

        The random correlation key contains no content or identity and is not an
        authorization credential. A rollback also rolls back this evidence.
        """
        if request_key is None:
            return
        if not isinstance(request_key, str) or not re.fullmatch(r'[a-f0-9]{32}', request_key):
            raise ValueError('저장 요청 번호를 확인해 주세요.')
        AssignmentAdminService._event(connection, course, draft_id,
            f'save_confirmed:{int(revision) + 1}:{kind}:{request_key}')

    def recover_save(self, course, draft_id, revision, request_key, kind):
        if not isinstance(request_key, str) or not re.fullmatch(r'[a-f0-9]{32}', request_key):
            raise ValueError('저장 요청 번호를 확인해 주세요.')
        if kind not in {'problem', 'tests', 'uploads/starter', 'uploads/solution', 'uploads/negative', 'grading-template',
                        'python-code/starter', 'python-code/grading'}:
            raise ValueError('저장 영역을 확인해 주세요.')
        revision = int(revision)
        if revision < 1:
            raise ValueError('저장 버전을 확인해 주세요.')
        with self.state._connection() as connection:
            connection.execute('BEGIN')
            draft = self.get_draft(course, draft_id, _connection=connection, review_delivery=False)
            confirmed = connection.execute(
                'SELECT 1 FROM instructor_assignment_events WHERE course_key=? AND draft_id=? AND action=?',
                (course, draft_id, f'save_confirmed:{revision + 1}:{kind}:{request_key}'),
            ).fetchone() is not None
            try:
                self._editable(connection, course, draft_id, draft['revision'])
                editable = True
            except PlatformConflict:
                editable = False
            status = ('locked' if not editable else 'saved' if confirmed and draft['revision'] == revision + 1
                      else 'not_saved' if not confirmed and draft['revision'] == revision else 'conflict')
            return {'draft': draft, 'status': status, 'request_saved': confirmed}

    def preview_files(self, course, draft_id):
        draft = self.get_draft(course, draft_id, review_delivery=False)
        return {upload["role"]: upload["files"] for upload in draft["uploads"]}

    def _cached_archive(self, content, namespace):
        """Materialize one immutable, content-addressed download in managed cache."""
        digest = hashlib.sha256(content).hexdigest()
        directory = self.paths.cache / namespace
        if os.path.lexists(directory) and directory.is_symlink():
            raise OSError("template cache must not be a symlink")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.chmod(0o700)
        target = directory / f"{digest}.zip"
        if os.path.lexists(target):
            info = target.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or target.read_bytes() != content:
                raise OSError("template cache entry is not trusted")
        else:
            descriptor, temporary_name = tempfile.mkstemp(prefix="template-", suffix=".tmp", dir=directory)
            temporary = Path(temporary_name)
            try:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.chmod(0o600)
                try:
                    os.link(temporary, target)
                except FileExistsError:
                    pass
            finally:
                temporary.unlink(missing_ok=True)
        info = target.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or target.read_bytes() != content:
            raise OSError("template cache entry is not trusted")
        return {"path": target, "sha256": digest, "size_bytes": len(content)}

    def _cached_template(self, document):
        return self._cached_archive(_template_archive(document), "assignment-templates")

    def default_starter_template(self, language, platform):
        self._require_runtime(language)
        document = _document({"language": language, "platform": platform, "mode": "direct"})
        return self._cached_template(document)

    def draft_starter_template(self, course, draft_id):
        draft = self.get_draft(course, draft_id, review_delivery=False)
        self._require_runtime(draft["language"])
        return self._cached_template(draft)

    def default_grading_template(self, language, platform):
        self._require_runtime(language)
        document = _document({"language": language, "platform": platform, "mode": "direct", "negative_score": 0})
        return self._cached_archive(_grading_template_archive(document), "grading-templates")

    def draft_grading_template(self, course, draft_id):
        draft = self.get_draft(course, draft_id, review_delivery=False)
        self._require_runtime(draft["language"])
        return self._cached_archive(_grading_template_archive(draft), "grading-templates")

    def save_starter_template(self, course, draft_id, revision, *, save_request=None, replace_existing=False):
        """Save the generated starter as the direct draft's real student upload."""
        draft = self.get_draft(course, draft_id, review_delivery=False)
        if draft["mode"] != "direct":
            raise PlatformConflict("예제 모드는 설정 자체가 서버 템플릿으로 저장됩니다.")
        return self.upload_zip(course, draft_id, revision, "starter", _template_archive(draft),
                               save_request=save_request, create_only=not replace_existing)

    def import_grading_template(self, course, draft_id, revision, content, *, save_request=None):
        """Atomically replace direct-mode positive/negative sources and test configuration."""
        self._course(course)
        draft = self.get_draft(course, draft_id, review_delivery=False)
        self._require_runtime(draft["language"])
        if draft["mode"] != "direct":
            raise PlatformConflict("예제 모드는 채점 자료가 고정되어 있습니다. 직접 만들기를 사용하세요.")
        archives, configuration = _private_archives(content, draft["language"])
        document = _document({key: draft[key] for key in DOCUMENT_FIELDS} | configuration)
        metadata = {role: _upload_metadata(role, data, draft["language"]) for role, data in archives.items()}
        with self.state._write() as connection:
            self._editable(connection, course, draft_id, revision)
            existing = [json.loads(row[0]) for row in connection.execute(
                "SELECT metadata_json FROM instructor_assignment_uploads WHERE draft_id=? AND role NOT IN ('solution','negative')",
                (draft_id,),
            )]
            if sum(item["size_bytes"] for item in metadata.values()) + sum(item["size_bytes"] for item in existing) > MAX_DRAFT_BYTES:
                raise ValueError("초안 전체 자료는 50 MiB 이하이어야 합니다.")
            connection.execute(
                "UPDATE instructor_assignment_drafts SET document_json=?,revision=revision+1,updated_at=? WHERE draft_id=?",
                (json.dumps(document), utc_iso(), draft_id),
            )
            for role in ("solution", "negative"):
                connection.execute(
                    "INSERT INTO instructor_assignment_uploads VALUES (?,?,?,?) "
                    "ON CONFLICT(draft_id,role) DO UPDATE SET archive=excluded.archive,metadata_json=excluded.metadata_json",
                    (draft_id, role, archives[role], json.dumps(metadata[role])),
                )
            self._event(connection, course, draft_id, "imported_grading_template")
            self._save_event(connection, course, draft_id, revision, save_request, "grading-template")
        return self.get_draft(course, draft_id)

    def list_drafts(self, course):
        with self.state._connection() as connection:
            ids = [row[0] for row in connection.execute(
                "SELECT draft_id FROM instructor_assignment_drafts d WHERE course_key=? AND deleted_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=d.published_assignment_id) "
                "ORDER BY updated_at DESC",
                (course,),
            )]
        return [self.get_draft(course, draft_id, review_delivery=False) for draft_id in ids]

    def update_draft(self, course, draft_id, revision, *, save_request=None, **fields):
        self._course(course)
        with self.state._write() as connection:
            row = self._editable(connection, course, draft_id, revision)
            old = json.loads(row["document_json"])
            self._require_runtime(old["language"])
            document = _document(_with_draft_title(old, fields))
            self._require_runtime(document["language"])
            if document["language"] != old["language"] or document["mode"] != old["mode"]:
                connection.execute("DELETE FROM instructor_assignment_uploads WHERE draft_id=?", (draft_id,))
            connection.execute("UPDATE instructor_assignment_drafts SET document_json=?,revision=revision+1,updated_at=? WHERE draft_id=?", (json.dumps(document), utc_iso(), draft_id))
            self._event(connection, course, draft_id, "updated")
            self._save_event(connection, course, draft_id, revision, save_request, "tests" if "tests" in fields else "problem")
        return self.get_draft(course, draft_id)

    def get_assignment_document(self, course, assignment_id):
        from .assignment_documents import current
        with self.state._connection() as connection:
            return current(connection, course, assignment_id)

    def update_assignment_document(self, course, assignment_id, revision, content, change_note):
        from .assignment_documents import revise
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            # Release identity, files, availability, receipts and grades stay immutable.
            self._release(connection, course, assignment_id)
            revised = revise(connection, course, assignment_id, revision, content, change_note, at=utc_iso())
            if revised["revision"] != revision:
                # Check only the new public text. A failure rolls back the entire revision.
                draft = connection.execute(
                    "SELECT draft_id,document_json FROM instructor_assignment_drafts "
                    "WHERE course_key=? AND published_assignment_id=?", (course, assignment_id),
                ).fetchone()
                document = json.loads(draft["document_json"]) if draft else {}
                if document.get("language") == "python" and document.get("mode") == "direct":
                    row = connection.execute(
                        "SELECT archive FROM instructor_assignment_uploads WHERE draft_id=? AND role='solution' "
                        "AND length(archive) BETWEEN 1 AND ?", (draft["draft_id"], MAX_ZIP_BYTES),
                    ).fetchone()
                    if not row:
                        raise ValueError("정답 코드의 등록 상태를 확인하세요.")
                    _check_python_disclosure(document, _zip_files(row[0], "python")["main.py"],
                                             (("과제 설명", revised["content"]), ("변경 사유", revised["change_note"])))
                    warning = description_warning(document, revised["content"])
                    if warning:
                        raise ValueError(warning)
            return revised

    def delete_draft(self, course, draft_id, revision):
        """Remove an unpublished draft from active management while retaining its audit trail."""
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            row = self._row(connection, course, draft_id)
            if row["revision"] != int(revision):
                raise PlatformConflict("다른 창에서 변경되었습니다. 최신 초안을 다시 여세요.")
            if row["published_assignment_id"]:
                raise PlatformConflict("공개 과제는 먼저 보관한 뒤 과제 삭제를 사용하세요.")
            if connection.execute(
                "SELECT 1 FROM instructor_assignment_jobs WHERE draft_id=? AND status IN ('queued','running')",
                (draft_id,),
            ).fetchone():
                raise PlatformConflict("검증 대기·실행 중에는 초안을 삭제할 수 없습니다.")
            now = utc_iso()
            connection.execute(
                "UPDATE instructor_assignment_drafts SET deleted_at=?,updated_at=?,revision=revision+1 WHERE draft_id=?",
                (now, now, draft_id),
            )
            self._event(connection, course, draft_id, "deleted")

    def _python_editor_files(self, course, draft_id, revision, section):
        """Read only the requested section from one editable revision, without running code."""
        self._course(course)
        self._require_runtime("python")
        roles = _PYTHON_EDITORS.get(section)
        if not roles:
            raise ValueError("Python 코드 편집 영역을 확인하세요.")
        with self.state._connection() as connection:
            connection.execute("BEGIN")
            row = self._editable(connection, course, draft_id, revision)
            document = json.loads(row["document_json"])
            if document["mode"] != "direct" or document["language"] != "python":
                raise ValueError("Python 직접 만들기 초안에서만 코드를 편집할 수 있습니다.")
            archives = {}
            for role in roles:
                upload = connection.execute(
                    "SELECT archive FROM instructor_assignment_uploads WHERE draft_id=? AND role=?",
                    (draft_id, role)).fetchone()
                if upload:
                    archives[role] = upload[0]
        initial = {"starter": _template_materials(document)["starter"],
                   "solution": {"main.py": b""}, "negative": {"main.py": b"pass\n"}}
        return {role: _zip_files(archives[role], "python") if role in archives else initial[role]
                for role in roles}

    @staticmethod
    def _editor_text(source):
        if len(source) > PYTHON_EDITOR_BYTES:
            raise ValueError("편집기에서는 main.py 한 개당 32 KiB까지 저장할 수 있습니다. 큰 파일은 ZIP으로 등록하세요.")
        try:
            text = source.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("main.py를 UTF-8 텍스트로 변환하고 ZIP으로 다시 등록하세요.") from exc
        if any(ord(c) < 32 and c not in "\r\n\t" for c in text):
            raise ValueError("main.py에 편집기에서 처리할 수 없는 문자가 있습니다. ZIP 원본을 확인하세요.")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def python_sources(self, course, draft_id, revision, section):
        return {role: self._editor_text(files["main.py"]) for role, files in
                self._python_editor_files(course, draft_id, revision, section).items()}

    def save_python_sources(self, course, draft_id, revision, section, sources, *, save_request=None):
        """Update main.py only. Private examples are always saved as a single revision."""
        current = self._python_editor_files(course, draft_id, revision, section)
        if not isinstance(sources, dict) or set(sources) != set(current):
            raise ValueError("저장할 코드 영역과 파일 구성이 일치하지 않습니다.")
        replacements = {}
        for role, files in current.items():
            if not isinstance(sources[role], str) or not sources[role].strip():
                raise ValueError("코드를 입력하세요. 의도적으로 아무 것도 출력하지 않는 오답은 pass로 작성하세요.")
            text = self._editor_text(sources[role].encode("utf-8"))
            if not text.strip():
                raise ValueError("코드를 입력하세요.")
            # Do not clobber large/non-UTF-8 ZIPs or rewrite unchanged files (BOM, CRLF).
            if text != self._editor_text(files["main.py"]):
                files["main.py"] = text.encode("utf-8")
            content = _archive_files(files)
            replacements[role] = (content, _upload_metadata(role, content, "python"))
        if section == "grading" and self._editor_text(current["solution"]["main.py"]).rstrip() == self._editor_text(current["negative"]["main.py"]).rstrip():
            raise ValueError("정답과 오답 코드가 같습니다. 테스트가 구분할 수 있도록 오답을 수정하세요.")
        with self.state._write() as connection:
            self._editable(connection, course, draft_id, revision)
            retained = sum(json.loads(meta)["size_bytes"] for role, meta in connection.execute(
                "SELECT role,metadata_json FROM instructor_assignment_uploads WHERE draft_id=?", (draft_id,))
                           if role not in replacements)
            if retained + sum(meta["size_bytes"] for _, meta in replacements.values()) > MAX_DRAFT_BYTES:
                raise ValueError("초안 전체 자료는 50 MiB 이하이어야 합니다.")
            for role, (content, metadata) in replacements.items():
                connection.execute(
                    "INSERT INTO instructor_assignment_uploads VALUES (?,?,?,?) "
                    "ON CONFLICT(draft_id,role) DO UPDATE SET archive=excluded.archive,metadata_json=excluded.metadata_json",
                    (draft_id, role, content, json.dumps(metadata)))
            connection.execute("UPDATE instructor_assignment_drafts SET revision=revision+1,updated_at=? WHERE draft_id=?",
                               (utc_iso(), draft_id))
            self._event(connection, course, draft_id, "edited_python_" + section)
            self._save_event(connection, course, draft_id, revision, save_request, "python-code/" + section)
        return self.get_draft(course, draft_id)

    def upload_zip(self, course, draft_id, revision, role, content, *, save_request=None, create_only=False):
        self._course(course)
        if role not in ("starter", "solution", "negative"):
            raise ValueError("파일 역할을 확인하세요.")
        draft = self.get_draft(course, draft_id, review_delivery=False)
        self._require_runtime(draft["language"])
        if draft["mode"] != "direct":
            raise PlatformConflict("예제 자료는 고정입니다. 직접 만들기를 사용하세요.")
        metadata = _upload_metadata(role, content, draft["language"])
        with self.state._write() as connection:
            self._editable(connection, course, draft_id, revision)
            # An initial registration cannot replace a saved archive, even if
            # the browser advanced its revision after an inline editor save.
            if create_only and connection.execute(
                "SELECT 1 FROM instructor_assignment_uploads WHERE draft_id=? AND role=?", (draft_id, role)
            ).fetchone():
                raise ValueError("이미 등록한 학생용 파일이 있습니다. 기존 파일을 내려받은 뒤 교체 여부를 확인하세요.")
            existing = [json.loads(row[0]) for row in connection.execute("SELECT metadata_json FROM instructor_assignment_uploads WHERE draft_id=? AND role<>?", (draft_id, role))]
            if metadata["size_bytes"] + sum(item["size_bytes"] for item in existing) > MAX_DRAFT_BYTES:
                raise ValueError("초안 전체 자료는 50 MiB 이하이어야 합니다.")
            connection.execute("INSERT INTO instructor_assignment_uploads VALUES (?,?,?,?) ON CONFLICT(draft_id,role) DO UPDATE SET archive=excluded.archive,metadata_json=excluded.metadata_json", (draft_id, role, content, json.dumps(metadata)))
            connection.execute("UPDATE instructor_assignment_drafts SET revision=revision+1,updated_at=? WHERE draft_id=?", (utc_iso(), draft_id))
            self._event(connection, course, draft_id, "uploaded_" + role)
            self._save_event(connection, course, draft_id, revision, save_request, "uploads/" + role)
        return self.get_draft(course, draft_id)

    @staticmethod
    def starter_requirement(document):
        return "학생용 코드(직접 편집 또는 ZIP)" if document.get("language") == "python" else "학생용 starter ZIP"

    @classmethod
    def missing_materials(cls, document, roles):
        """Share direct-mode validation prerequisites with the instructor UI."""
        if document.get("mode") != "direct":
            return []
        roles = set(roles)
        missing = [label for role, label in (
            ("starter", cls.starter_requirement(document)), ("solution", "정답 코드"), ("negative", "오답 코드"),
        ) if role not in roles]
        if not document.get("tests"):
            missing.append("채점 테스트(1개 이상)")
        return missing

    @staticmethod
    def _check_python_starter(connection, draft_id, document, *, revised=None):
        """Do not send a pasted answer to students, even across ZIP/editor formats."""
        if document["language"] != "python" or document["mode"] != "direct":
            return
        # A corrected public description supersedes the original examples and score statement.
        # Still inspect the immutable starter and original for accidental disclosure.
        review = case_review({**document, "description": revised["content"]} if revised else document)
        if review and review["blocker"]:
            raise ValueError(review["blocker"])
        starter, solution = None, None
        for role, archive in connection.execute(
            "SELECT role,archive FROM instructor_assignment_uploads "
            "WHERE draft_id=? AND role IN ('starter','solution') AND length(archive) BETWEEN 1 AND ?",
            (draft_id, MAX_ZIP_BYTES),
        ):
            if role == "starter":
                starter = _zip_files(archive, "python")
            else:
                solution = _zip_files(archive, "python")["main.py"]
        if not starter or not solution:
            raise ValueError("학생용 코드와 정답 코드의 등록 상태를 확인하세요.")
        if _python_answer(starter["main.py"]) == _python_answer(solution):
            raise ValueError("학생용 main.py가 정답 코드와 같습니다. 학생에게 배포할 미완성 코드로 교체한 뒤 다시 검증하세요.")
        _check_python_disclosure(document, solution, _public_python_fields(document, starter))
        if revised and revised["revision"]:
            _check_python_disclosure(document, solution, (
                ("최신 과제 설명", revised["content"]), ("최신 변경 사유", revised["change_note"]),
            ))

    def queue_check(self, course, draft_id, revision, trusted_code_confirmed=False, *, refresh_preview=False):
        self._course(course)
        if trusted_code_confirmed is not True:
            message = "정답·오답 코드와 예상 점수를 검토했음을 확인하세요."
            if self.grading_runtime == "pilot-local":
                message += " pilot-local은 보안 격리가 아닙니다."
            raise ValueError(message)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            job = self._queue_check(connection, course, draft_id, revision, refresh_preview=refresh_preview)
        self._wake.set()
        return job

    def _queue_check(self, connection, course, draft_id, revision, *, refresh_preview=False):
        """The caller owns one write transaction and wakes the worker only on commit."""
        row = self._row(connection, course, draft_id)
        if row["revision"] != int(revision) or row["published_assignment_id"]:
            raise PlatformConflict("최신 미공개 초안에서 검증을 요청하세요.")
        document = json.loads(row["document_json"])
        self._require_runtime(document["language"])
        # Never revive a past success after a retry failed. The last
        # successful check is reusable only for the same runner image.
        previous = connection.execute("SELECT * FROM instructor_assignment_jobs WHERE draft_id=? AND revision=? ORDER BY rowid DESC LIMIT 1", (draft_id, revision)).fetchone()
        if previous and previous["status"] in ("queued", "running"):
            return self._job(previous)
        if (previous and previous["status"] == "succeeded" and
                not self.outdated_validations(course, [draft_id], _connection=connection)):
            # An explicit instructor recheck can backfill a pre-preview job.
            # Viewing, publishing and ordinary retries never rerun student code.
            checked = self._job(previous)
            if (not refresh_preview or document["language"] != "python"
                    or document["result_policy"] == "score_only"
                    or any(c.get("case") == "negative" and c.get("passed") is True
                           and valid_python_feedback(c.get("preview"), document)
                           for c in checked["details"].get("cases", []))):
                self._check_python_starter(connection, draft_id, document)
                return checked
        if document["mode"] == "direct":
            roles = {r[0] for r in connection.execute("SELECT role FROM instructor_assignment_uploads WHERE draft_id=?", (draft_id,))}
            missing = self.missing_materials(document, roles)
            if missing:
                message = "검증 준비 미완료: " + ", ".join(missing) + "."
                if "starter" not in roles:
                    message += (" 학생 배포 자료에서 미완성 main.py를 저장하세요." if document["language"] == "python"
                                else " 채점 ZIP에는 학생용 starter가 포함되지 않으므로 별도 등록하세요.")
                raise ValueError(message)
            sources = {}
            for upload in connection.execute("SELECT role,metadata_json FROM instructor_assignment_uploads WHERE draft_id=? AND role IN ('solution','negative')", (draft_id,)):
                sources[upload[0]] = json.loads(upload[1])["source_sha256"]
            if sources["solution"] == sources["negative"]:
                raise ValueError("정답과 오답 소스는 달라야 합니다.")
            self._check_python_starter(connection, draft_id, document)
        if connection.execute("SELECT COUNT(*) FROM instructor_assignment_jobs WHERE status='queued'").fetchone()[0] >= MAX_QUEUED:
            raise PlatformConflict("검증 대기열이 가득 찼습니다. 잠시 후 다시 시도하세요.")
        # Completed and failed jobs remain audit records. They must not
        # consume queue slots or permanently disable checks in other courses.
        job_id = new_public_id("check")
        connection.execute("INSERT INTO instructor_assignment_jobs(job_id,draft_id,course_key,revision,status,created_at) VALUES (?,?,?,?,'queued',?)", (job_id, draft_id, course, revision, utc_iso()))
        self._event(connection, course, draft_id, "check_queued")
        return self._job(connection.execute("SELECT * FROM instructor_assignment_jobs WHERE job_id=?", (job_id,)).fetchone())


    @staticmethod
    def _job(row):
        return {**{key: row[key] for key in row.keys() if key != "details_json"}, "details": json.loads(row["details_json"])}

    def get_check(self, course, job_id):
        with self.state._connection() as connection:
            row = connection.execute("SELECT * FROM instructor_assignment_jobs WHERE job_id=? AND course_key=?", (job_id, course)).fetchone()
            if row is None:
                raise PlatformNotFound("검증 작업을 찾을 수 없습니다.")
            return self._job(row)

    def publish(self, course, draft_id, revision, *, browser=None):
        self._course(course, publishing=True)
        with self.state._write() as connection:
            self._course_transaction(connection, course, publishing=True)
            row = self._row(connection, course, draft_id)
            if row["revision"] != int(revision):
                raise PlatformConflict("변경된 자료를 다시 검증하세요.")
            document = json.loads(row["document_json"])
            self._require_runtime(document["language"])
            if browser is not None and (row["published_assignment_id"] or document["language"] != "python"
                                        or document["mode"] != "direct"):
                raise PlatformConflict("현재 초안에서 브라우저 실습을 함께 공개할 수 없습니다. 공개 상태를 다시 확인하세요.")
            if row["published_assignment_id"]:
                assignment_id = row["published_assignment_id"]
                self._release(connection, course, assignment_id)
            else:
                job = connection.execute("SELECT * FROM instructor_assignment_jobs WHERE draft_id=? AND revision=? ORDER BY rowid DESC LIMIT 1", (draft_id, revision)).fetchone()
                if not job or job["status"] != "succeeded":
                    raise PlatformConflict("최신 초안의 서버 검증 성공 후 공개할 수 있습니다.")
                # Successful jobs from older installations predate the starter check.
                self._check_python_starter(connection, draft_id, document)
                assignment_id = job["assignment_id"]
                release = self._release(connection, course, assignment_id)
                check = connection.execute("SELECT status FROM bundle_release_checks WHERE assignment_id=? ORDER BY id DESC LIMIT 1", (assignment_id,)).fetchone()
                if not release or not release["active"] or not check or check[0] != "passed":
                    raise PlatformConflict("검증된 공개본을 확인할 수 없습니다.")
                if release["runner_image"] != self._validation_image:
                    raise PlatformConflict("검증 시 사용한 채점 환경이 현재 설정과 다릅니다. 저장된 초안을 다시 검증하세요.")
                if document["language"] == "python" and self.outdated_validations(course, [draft_id], _connection=connection):
                    raise PlatformConflict("기존 검증에서 정답과 오답의 점수를 확인할 수 없습니다. 저장된 초안을 다시 검증하세요.")
                if release['due_at'] and release['due_at'] <= utc_iso():
                    raise PlatformConflict('마감이 지난 과제는 새로 공개할 수 없습니다. 일정을 수정하고 다시 검증하세요.')
                if self._public_version(connection, course, release["assignment_key"], exclude=assignment_id):
                    raise PlatformConflict("다른 버전이 이미 공개되어 있습니다. 초안을 다시 열어 공개 중인 버전을 확인하세요.")
                if document["language"] == "python":
                    # A preview is optional. Verify the actual delivery even if the
                    # instructor skips it or the artifact changed since then.
                    from .assignment_admin_operations import _bundle_store
                    from .platform_bundle import BundleError
                    try:
                        starter = _bundle_store(self.paths).get(release["starter_digest"])
                        if (starter.metadata.kind != "starter"
                                or str(starter.path) != release["starter_path"]
                                or starter.compressed_bytes != release["starter_size_bytes"]):
                            raise ValueError("invalid student delivery")
                    except (BundleError, OSError, ValueError):
                        raise PlatformConflict("학생 배포본을 확인할 수 없어 공개를 중단했습니다. 관리자에게 배포 파일 복구를 요청하세요.") from None
                connection.execute("UPDATE bundle_assignment_releases SET ready=1,updated_at=? WHERE assignment_id=?", (utc_iso(), assignment_id))
                connection.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=?,updated_at=? WHERE draft_id=?", (assignment_id, utc_iso(), draft_id))
                self._event(connection, course, draft_id, "published", assignment_id)
                from .assignment_documents import ensure_original
                ensure_original(connection, course, assignment_id)
                if browser is not None:
                    from .python_web_policy import grant_at_publication
                    grant_at_publication(connection, self, course, job, release, starter, browser)
        return self.state.get_bundle_assignment(assignment_id)

    def copy_release(self, course, assignment_id):
        """Create a replacement draft that keeps the current assignment's version fence."""
        return self._copy_release(course, assignment_id, independent=False)

    def reuse_release(self, course, assignment_id, *, creation_key, due_at=None):
        """Reuse only the teaching materials as a separate assignment in the same course."""
        self._validate_creation_key(creation_key)
        try:
            due_at = utc_iso(due_at) if due_at is not None else None
        except (ValueError, TypeError, OverflowError):
            raise ValueError("새 마감 시각을 확인하세요.") from None
        return self._copy_release(course, assignment_id, independent=True, creation_key=creation_key, due_at=due_at)

    def _copy_release(self, course, assignment_id, *, independent, creation_key=None, due_at=None):
        self._course(course)
        draft_id, now = new_public_id("draft"), utc_iso()
        # The copy must never exist without its origin/version fence. Read the
        # current release and insert the draft, private files and audit records
        # under one lock, so archival, deadline changes or failures cannot leave
        # a partially independent assignment behind.
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            source_release = self._release(connection, course, assignment_id)
            source = connection.execute("SELECT draft_id,document_json FROM instructor_assignment_drafts WHERE course_key=? AND published_assignment_id=?", (course, assignment_id)).fetchone()
            if not source:
                raise PlatformNotFound("웹에서 등록한 공개 과제만 복제할 수 있습니다.")
            document = json.loads(source["document_json"])
            self._require_runtime(document["language"])
            if independent:
                # A retry after a lost redirect returns the original copy, even if the
                # teacher has since corrected the source instructions or the copy.
                digest = hashlib.sha256(json.dumps(["reuse_release", assignment_id, due_at]).encode()).hexdigest()
                previous = self._previous_creation(connection, course, creation_key, digest)
                if previous:
                    return previous
                if document["result_policy"] == "after_deadline" and due_at is None:
                    raise ValueError("마감 후 공개 방식에는 새 마감 시각이 필요합니다.")
                if due_at and due_at <= utc_iso():
                    raise ValueError("새 마감은 현재 시각 이후로 지정하세요.")
                document["opens_at"] = None
            if self._draft_capacity_full(connection, course):
                raise PlatformConflict("저장 가능한 초안 한도에 도달했습니다.")
            from .assignment_documents import current
            instructions = current(connection, course, assignment_id, with_history=False)
            if instructions is not None:
                document["description"] = instructions["content"]
            document = _with_draft_title(document, {"title": document["title"][:190] + " (복사)"})
            document["due_at"] = due_at if independent else source_release["due_at"]
            document = _document(document)
            connection.execute(
                "INSERT INTO instructor_assignment_drafts(draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at,deleted_at) VALUES (?,?,1,?,NULL,?,?,NULL)",
                (draft_id, course, json.dumps(document), now, now),
            )
            assignment_key = draft_id if independent else source_release["assignment_key"]
            connection.execute("INSERT INTO instructor_assignment_origins VALUES (?,?,?)", (draft_id, assignment_id, assignment_key))
            if independent:
                connection.execute("INSERT INTO instructor_assignment_create_requests VALUES (?,?,?,?)",
                                   (course, creation_key, draft_id, digest))
            connection.execute("INSERT INTO instructor_assignment_uploads(draft_id,role,archive,metadata_json) SELECT ?,role,archive,metadata_json FROM instructor_assignment_uploads WHERE draft_id=?", (draft_id, source["draft_id"]))
            self._event(connection, course, draft_id, "created")
            self._event(connection, course, draft_id, "reused_release" if independent else "copied", assignment_id)
        return self.get_draft(course, draft_id)

    def hide_release(self, course, assignment_id):
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            self._release(connection, course, assignment_id)
            if connection.execute("SELECT 1 FROM platform_assignment_acceptances WHERE assignment_id=? LIMIT 1", (assignment_id,)).fetchone() or connection.execute("SELECT 1 FROM bundle_submission_requests WHERE assignment_id=? LIMIT 1", (assignment_id,)).fetchone():
                raise PlatformConflict("이미 수락하거나 제출한 학생이 있어 숨길 수 없습니다.")
            if pending_extensions(connection, course, [assignment_id], utc_iso()):
                raise PlatformConflict("개인 마감이 남은 과제는 숨길 수 없습니다. 제출을 중단하려면 과제 보관에서 영향을 확인하세요.")
            connection.execute("UPDATE bundle_assignment_releases SET ready=0,updated_at=? WHERE assignment_id=?", (utc_iso(), assignment_id))
            self._event(connection, course, None, "hidden", assignment_id)
        return self.state.get_bundle_assignment(assignment_id)

    def archive_impact(self, course, assignment_id):
        self._course(course)
        with self.state._connection() as connection:
            return pending_extensions(connection, course, [assignment_id], utc_iso()).get(assignment_id)

    def archive_release(self, course, assignment_id, *, extension_revision=None):
        """Deactivate a published assignment without destroying receipts or grading evidence."""
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            row = self._release(connection, course, assignment_id)
            impact = pending_extensions(connection, course, [assignment_id], utc_iso()).get(assignment_id)
            if extension_revision != (impact["revision"] if impact else None):
                raise PlatformConflict("개인 마감 현황을 다시 확인해야 합니다. 과제를 다시 열고 보관 대상을 확인하세요.")
            self._archive_release(connection, course, row)
        return self.state.get_bundle_assignment(assignment_id)

    def _archive_release(self, connection, course, row):
        if not row["active"] and not row["ready"]:
            return False
        assignment_id = row["assignment_id"]
        connection.execute(
            "UPDATE bundle_assignment_releases SET active=0,ready=0,updated_at=? WHERE assignment_id=?",
            (utc_iso(), assignment_id),
        )
        draft = connection.execute(
            "SELECT draft_id FROM instructor_assignment_drafts WHERE course_key=? AND published_assignment_id=? AND deleted_at IS NULL",
            (course, assignment_id),
        ).fetchone()
        self._event(connection, course, draft["draft_id"] if draft else None, "archived", assignment_id)
        return True

    def delete_release(self, course, assignment_id):
        """Move an already archived release to the recoverable deleted list."""
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            row = self._release(connection, course, assignment_id, allow_deleted=True)
            self._delete_release(connection, course, row)
        return self.state.get_bundle_assignment(assignment_id)

    def _delete_release(self, connection, course, row):
        assignment_id = row["assignment_id"]
        if row["active"] or row["ready"]:
            raise PlatformConflict("먼저 과제를 보관한 뒤 삭제하세요.")
        if connection.execute(
            "SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=?", (assignment_id,),
        ).fetchone():
            return False
        if connection.execute(
            "SELECT 1 FROM bundle_release_checks WHERE assignment_id=? AND status='pending'",
            (assignment_id,),
        ).fetchone():
            raise PlatformConflict("검증 대기·실행 중에는 과제를 삭제할 수 없습니다.")
        connection.execute(
            "INSERT INTO instructor_assignment_deletions(assignment_id,course_key,deleted_at) VALUES (?,?,?)",
            (assignment_id, course, utc_iso()),
        )
        draft = connection.execute(
            "SELECT draft_id FROM instructor_assignment_drafts WHERE course_key=? AND published_assignment_id=?",
            (course, assignment_id),
        ).fetchone()
        self._event(connection, course, draft["draft_id"] if draft else None, "release_deleted", assignment_id)
        return True

    @staticmethod
    def _release_batch_ids(action, assignment_ids):
        if not isinstance(action, str) or action not in {"archive", "delete"}:
            raise ValueError("일괄 작업은 보관 또는 삭제를 선택하세요.")
        if not isinstance(assignment_ids, (list, tuple)) or not 1 <= len(assignment_ids) <= MAX_RELEASE_BATCH:
            raise ValueError("한 번에 과제 1~20개를 선택하세요.")
        if any(not isinstance(value, str) or len(value) > 255 or re.fullmatch(r"[A-Za-z0-9_-]+", value) is None
               for value in assignment_ids):
            raise ValueError("과제 식별자가 올바르지 않습니다.")
        if len(set(assignment_ids)) != len(assignment_ids):
            raise ValueError("같은 과제를 중복 선택할 수 없습니다.")
        return sorted(assignment_ids)

    def _release_batch_snapshot(self, connection, course, action, assignment_ids):
        self._course_transaction(connection, course)
        from .assignment_choice import display_numbers
        numbers = display_numbers(connection, course, assignment_ids)
        extensions = pending_extensions(connection, course, assignment_ids, utc_iso()) if action == "archive" else {}
        items, releases, versions = [], [], []
        for assignment_id in assignment_ids:
            row = self._release(connection, course, assignment_id)
            draft = connection.execute(
                "SELECT draft_id,revision,updated_at,document_json FROM instructor_assignment_drafts "
                "WHERE course_key=? AND published_assignment_id=? AND deleted_at IS NULL ORDER BY draft_id LIMIT 1",
                (course, assignment_id),
            ).fetchone()
            # Match catalog membership: unpublished validation releases are
            # private worker artifacts, not independently manageable CLI work.
            if draft is None and connection.execute(
                "SELECT 1 FROM instructor_assignment_jobs WHERE assignment_id=?", (assignment_id,),
            ).fetchone():
                raise PlatformNotFound("현재 수업의 공개본을 찾을 수 없습니다.")
            if connection.execute(
                "SELECT 1 FROM bundle_release_checks WHERE assignment_id=? AND status='pending'", (assignment_id,),
            ).fetchone() or connection.execute(
                "SELECT 1 FROM instructor_assignment_jobs WHERE status IN ('queued','running') "
                "AND (assignment_id=? OR draft_id IN (SELECT draft_id FROM instructor_assignment_drafts "
                "WHERE course_key=? AND published_assignment_id=?))",
                (assignment_id, course, assignment_id),
            ).fetchone():
                raise PlatformConflict("검증 대기·실행 중인 과제가 있습니다. 검증 완료 후 다시 선택하세요.")
            if action == "delete" and (row["active"] or row["ready"]):
                raise PlatformConflict("선택한 과제를 모두 보관한 뒤 삭제하세요.")
            counts = connection.execute(
                "SELECT (SELECT COUNT(DISTINCT enrollment_id) FROM platform_assignment_acceptances "
                "WHERE assignment_id=? AND delivery_mode='bundle') accepted_students,"
                "COUNT(DISTINCT student_id) submitted_students,COUNT(*) submission_count "
                "FROM bundle_submission_requests WHERE assignment_id=?", (assignment_id, assignment_id),
            ).fetchone()
            item = {"assignment_id": assignment_id, "due_at": row["due_at"],
                    "display_number": numbers[assignment_id],
                    "title": json.loads(draft["document_json"])["title"] if draft else row["title"],
                    "active": bool(row["active"]), "ready": bool(row["ready"]), "deleted_at": None,
                    **dict(counts)}
            if assignment_id in extensions:
                impact = extensions[assignment_id]
                item["extensions"] = {"count": impact["count"], "latest": impact["latest"]}
            check = connection.execute(
                "SELECT id,status,completed_at FROM bundle_release_checks WHERE assignment_id=? ORDER BY id DESC LIMIT 1",
                (assignment_id,),
            ).fetchone()
            versions.append({**item, "updated_at": row["updated_at"], "due_at": row["due_at"],
                             "opens_at": row["opens_at"],
                             "draft": {key: draft[key] for key in ("draft_id", "revision", "updated_at")} if draft else None,
                             "check": dict(check) if check else None})
            if assignment_id in extensions:
                versions[-1]["extension_revision"] = extensions[assignment_id]["revision"]
            items.append(item)
            releases.append(row)
        fingerprint = hashlib.sha256(json.dumps(
            {"course": course, "action": action, "items": versions}, sort_keys=True,
            separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        return {"action": action, "assignment_ids": assignment_ids, "fingerprint": fingerprint,
                "has_python": any(row["environment_package"] == "python-3.12" for row in releases),
                "items": items, "count": len(items)}, releases

    def preview_release_batch(self, course, action, assignment_ids):
        """Read a bounded, consistent confirmation snapshot without changing state."""
        assignment_ids = self._release_batch_ids(action, assignment_ids)
        self._course(course)
        with self.state._connection() as connection:
            connection.execute("BEGIN")
            preview, _ = self._release_batch_snapshot(connection, course, action, assignment_ids)
        return preview

    def apply_release_batch(self, course, action, assignment_ids, expected_fingerprint, *, confirm_extensions=False):
        """Recheck the confirmation and mutate all targets under one write lock."""
        assignment_ids = self._release_batch_ids(action, assignment_ids)
        self._course(course)
        with self.state._write() as connection:
            preview, releases = self._release_batch_snapshot(connection, course, action, assignment_ids)
            if not isinstance(expected_fingerprint, str) or expected_fingerprint != preview["fingerprint"]:
                raise PlatformConflict("선택한 과제의 상태가 변경되었습니다. 목록에서 다시 선택하고 확인하세요.")
            if any("extensions" in item for item in preview["items"]) and confirm_extensions is not True:
                raise PlatformConflict("개인 마감이 남은 학생의 제출도 중단됨을 먼저 확인하세요.")
            mutate = self._archive_release if action == "archive" else self._delete_release
            changed = sum(mutate(connection, course, row) for row in releases)
        return {"action": action, "count": len(releases), "changed_count": changed,
                "unchanged_count": len(releases) - changed}

    def restore_release(self, course, assignment_id):
        """Restore visibility in the archived list without reopening student access."""
        self._course(course)
        with self.state._write() as connection:
            self._course_transaction(connection, course)
            row = self._release(connection, course, assignment_id, allow_deleted=True)
            if row["active"] or row["ready"]:
                raise PlatformConflict("삭제되었거나 보관된 과제만 복원할 수 있습니다.")
            if connection.execute(
                "SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=?", (assignment_id,),
            ).fetchone():
                draft = connection.execute(
                    "SELECT draft_id FROM instructor_assignment_drafts WHERE course_key=? AND published_assignment_id=?",
                    (course, assignment_id),
                ).fetchone()
                connection.execute(
                    "UPDATE bundle_assignment_releases SET active=0,ready=0,updated_at=? WHERE assignment_id=?",
                    (utc_iso(), assignment_id),
                )
                connection.execute("DELETE FROM instructor_assignment_deletions WHERE assignment_id=?", (assignment_id,))
                self._event(connection, course, draft["draft_id"] if draft else None, "release_restored", assignment_id)
        return self.state.get_bundle_assignment(assignment_id)

    def extend_deadline(self, course, assignment_id, due_at, reason):
        self._course(course)
        return self.state.extend_bundle_deadline(assignment_id, course_key=course, due_at=due_at, reason=reason, actor="instructor-web")

    def student_deadline_overview(self, course, assignment_id):
        """Offer only currently applicable changes. The writer repeats its checks in the transaction."""
        from .student_deadlines import history
        self._course(course)
        with self.state._connection() as connection:
            release = self._release(connection, course, assignment_id)
            disclosed = release["result_policy"] == "after_deadline" and connection.execute(
                "SELECT 1 FROM bundle_submission_requests WHERE assignment_id=? AND state='published' LIMIT 1",
                (assignment_id,),
            ).fetchone() is not None
            # Do not load authentication records or students from other sections into the picker.
            students = {}
            if not disclosed and release["active"] and release["ready"] and release["due_at"]:
                students = dict(connection.execute("""
                    SELECT s.student_key, COALESCE(p.name,'')
                    FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id
                    LEFT JOIN admin_student_profiles p ON p.student_id=s.id
                    WHERE e.course_key=? AND s.active=1 AND e.active=1 ORDER BY s.student_key
                """, (course,)))
        return history(self.state, course_key=course, assignment_id=assignment_id), disclosed, students

    def extend_student_deadline(self, course, assignment_id, *, student_key, due_at, reason, actor):
        from .student_deadlines import extend
        self._course(course, publishing=True)
        return extend(self.state, course_key=course, assignment_id=assignment_id, student_key=student_key,
                      due_at=due_at, reason=reason, actor=actor)

    def start(self):
        if self.is_alive():
            return
        if self.grading_runtime != "pilot-local":
            from .fixed_stdio_grader import FixedStdioContainerGrader
            with FixedStdioContainerGrader(runtime=self.grading_runtime,
                    instance_label=self._validation_instance_label()) as stale:
                stale.reconcile_orphans()
        with self.state._write() as connection:
            connection.execute("UPDATE bundle_release_checks SET status='failed',completed_at=?,details_json=? "
                "WHERE status='pending' AND assignment_id IN (SELECT assignment_id FROM instructor_assignment_jobs WHERE status='running')",
                (utc_iso(), json.dumps({"error_type": "worker_interrupted"})))
            connection.execute("UPDATE instructor_assignment_jobs SET status='interrupted',completed_at=?,details_json=? WHERE status='running'", (utc_iso(), json.dumps({"error_type": "worker_interrupted"})))
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="instructor-assignment-validation", daemon=True)
        self._thread.start()

    def stop(self, timeout=5):
        self._stop.set()
        self._wake.set()
        with self._grader_lock:
            grader = self._active_grader
        if grader:
            grader.close()
        if self._thread:
            self._thread.join(timeout)
        return not self.is_alive()

    def is_alive(self):
        return bool(self._thread and self._thread.is_alive())

    @property
    def healthy(self):
        return self.is_alive() and not self._stop.is_set()

    def _run(self):
        while not self._stop.is_set():
            if not self.run_one():
                self._wake.wait(.5)
                self._wake.clear()

    def run_one(self):
        """Claim one durable job; also usable for deterministic integration tests."""
        if self.grading_slots is None:
            return self._claim_and_validate()
        # Do not compete with student submissions on an idle poll. Leave the job
        # queued and release the connection before waiting for grading capacity.
        with self.state._connection() as connection:
            if not connection.execute(
                "SELECT 1 FROM instructor_assignment_jobs WHERE status='queued' LIMIT 1"
            ).fetchone():
                return False
        with self.grading_slots.acquire(cancel=self._stop) as admitted:
            if not admitted:
                return False
            return self._claim_and_validate()

    def _claim_and_validate(self):
        # Recheck under the write lock, since the queue can change while waiting.
        with self.state._write() as connection:
            row = connection.execute("SELECT * FROM instructor_assignment_jobs WHERE status='queued' ORDER BY created_at,rowid LIMIT 1").fetchone()
            if not row:
                return False
            connection.execute("UPDATE instructor_assignment_jobs SET status='running',started_at=? WHERE job_id=?", (utc_iso(), row["job_id"]))
            job = self._job(row)
        details, status, assignment_id = {}, "failed", None
        try:
            assignment_id, details = self._validate(job)
            status = "succeeded"
        except Exception as exc:
            error_type = getattr(exc, "code", type(exc).__name__)
            details = {"error_type": error_type}
            with self.state._connection() as connection:
                saved = connection.execute("SELECT assignment_id FROM instructor_assignment_jobs WHERE job_id=?", (job["job_id"],)).fetchone()
                assignment_id = saved[0]
            if assignment_id:
                history = self.state.bundle_operation_history(assignment_id, course_key=job["course_key"])
                if history["checks"]:
                    details.update(json.loads(history["checks"][0]["details_json"]))
            details["error_type"] = error_type
            details["category"] = ("environment" if hasattr(exc, "code") or isinstance(exc, OSError)
                                   else "score_mismatch" if details.get("cases") else "materials")
        with self.state._write() as connection:
            if self._stop.is_set():
                status = "interrupted"
                details["error_type"] = "worker_shutdown"
                for case in details.get("cases", ()):
                    case.pop("preview", None)
            connection.execute("UPDATE instructor_assignment_jobs SET status=?,details_json=?,assignment_id=?,completed_at=? WHERE job_id=? AND status='running'", (status, json.dumps(details), assignment_id, utc_iso(), job["job_id"]))
        return True

    def _validate(self, job):
        from .assignment_admin_operations import _add_bundle_assignment, _check_bundle_assignment
        from . import assignment_admin_grader
        draft = self.get_draft(job["course_key"], job["draft_id"])
        # A durable validation job can be recovered after a runtime change.
        self._require_runtime(draft["language"])
        self._course(job["course_key"])
        if draft["revision"] != job["revision"]:
            raise PlatformConflict("draft_revision_changed")
        with self.state._connection() as connection:
            origin = connection.execute("SELECT assignment_key FROM instructor_assignment_origins WHERE draft_id=?", (draft["draft_id"],)).fetchone()
            assignment_key = origin[0] if origin else draft["draft_id"]
        with tempfile.TemporaryDirectory(prefix="admin-validation-", dir=self.paths.instructor_inputs) as temporary:
            root = Path(temporary)
            directories = {role: root / role for role in ("starter", "solution", "negative", "assessment", "data")}
            for directory in directories.values():
                directory.mkdir(mode=0o700)
            if draft["mode"] == "template":
                for role, files in _template_materials(draft).items():
                    for name, content in files.items():
                        (directories[role] / name).write_bytes(content)
            else:
                with self.state._connection() as connection:
                    uploads = list(connection.execute("SELECT role,archive FROM instructor_assignment_uploads WHERE draft_id=?", (draft["draft_id"],)))
                for upload in uploads:
                    for name, content in _zip_files(upload[1], draft["language"]).items():
                        destination = directories[upload[0]] / name
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_bytes(content)
            from .assignment_documents import starter_readme
            (directories["starter"] / "README.md").write_text(starter_readme(draft), encoding="utf-8", newline="\n")
            if self.grading_runtime == "pilot-local":
                (directories["assessment"] / "grade.py").write_bytes(Path(assignment_admin_grader.__file__).read_bytes())
            else:
                from .fixed_stdio_grader import write_recipe
                write_recipe(directories["assessment"])
            (directories["data"] / "tests.json").write_text(json.dumps(_grading_configuration(draft)), encoding="utf-8")
            assignment_id = new_public_id("basn")
            args = argparse.Namespace(grading_runtime=self.grading_runtime, runner_image=self.runner_image,
                runner_image_inspect_timeout=15, starter=directories["starter"],
                assessment=directories["assessment"], data=directories["data"], assignment_id=assignment_id,
                assignment_key=assignment_key, release_id=f"revision-{draft['revision']}-{job['job_id']}",
                environment_package="python-3.12" if draft["language"] == "python" else None,
                title=draft["title"], rubric_version="fixed-stdio-v1" if self.grading_runtime == "pilot-local" else "fixed-stdio-oci-v1", max_score=draft["max_score"],
                result_policy=draft["result_policy"], opens_at=draft["opens_at"], due_at=draft["due_at"],
                solution=directories["solution"], negative_solution=directories["negative"], negative_score=draft["negative_score"],
                expected_test_count=len(draft["tests"]) if draft["mode"] == "direct" else 0)
            _add_bundle_assignment(args, self.paths, self.state, job["course_key"])
            with self.state._write() as connection:
                connection.execute("UPDATE instructor_assignment_jobs SET assignment_id=? WHERE job_id=?", (assignment_id, job["job_id"]))
            with self._grader_lock:
                if self._stop.is_set():
                    raise InterruptedError("worker_shutdown")
                if self.grading_runtime == "pilot-local":
                    grader = _ValidationGrader()
                else:
                    from .fixed_stdio_grader import FixedStdioContainerGrader
                    grader = FixedStdioContainerGrader(runtime=self.grading_runtime,
                        instance_label=self._validation_instance_label())
                    grader.reconcile_orphans()
                self._active_grader = grader
            try:
                details = _check_bundle_assignment(args, self.paths, self.state, job["course_key"],
                                                   grader=grader, include_preview=True)
            finally:
                grader.close()
                with self._grader_lock:
                    self._active_grader = None
            return assignment_id, dict(details)
