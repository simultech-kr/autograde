"""Extra offline checks for the .61 operator. Return only aggregate counts."""
from contextlib import closing
from hashlib import file_digest
from itertools import zip_longest
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tarfile
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular


HINTS = {
    "roster_changed": "백업과 최신 자료의 가입·수강 신청·배정 상태가 다릅니다. 수강 처리 후 받은 백업을 확인하세요.",
    "roster_unavailable": "수강 정보를 대조할 수 없습니다. 서버 중지, 최신 DB 사본과 임시 공간을 확인하세요.",
    "checkpoint_history_invalid": "IDE 저장본을 읽지 못했습니다. Git 설치와 저장 목록·원본 파일을 확인하세요.",
    "checkpoint_history_mismatch": "IDE 저장본이 다릅니다. 마지막 코드 저장 이후 받은 백업을 확인하세요.",
    "extension_history_invalid": "확장 이력과 원본 VSIX 파일을 확인하세요.",
    "extension_history_mismatch": "확장 승인·철회 기록이 다릅니다. 마지막 변경 이후 받은 백업을 확인하세요.",
    "submission_history_mismatch": "공식 제출·채점·공개 이력이 다릅니다. 마지막 작업 이후 받은 백업을 확인하세요.",
    "ide_incomplete": "IDE 저장본·확장 대조가 불완전합니다. 설치한 판과 백업을 확인하세요.",
    "result_changed": "복원 연습과 실제 복원 결과가 다릅니다. 서버를 시작하지 말고 원본과 새 설치본을 보존하세요.",
}
# Compare both additions and removals. The service separately checks password
# changes, session invalidation, deleted courses and withdrawn permissions.
TABLES = {
    "platform_students": ("id,student_key,active", "id"),
    "platform_enrollments": ("id,student_id,course_key,active", "id"),
    "student_accounts": ("student_key,student_id,active,verified", "student_key"),
    "student_course_registrations": ("request_id,student_key,course_key,status", "request_id"),
    "student_course_eligibility": ("course_key,student_key", "course_key,student_key"),
}
IDE_COUNTS = ("learning_checkpoints", "ide_extension_releases", "ide_extensions_published")
CORE_COUNTS = ("assignments", "submission_receipts", "material_objects", "reference_closures")
REPORT_COUNTS = ("report_templates", "report_revisions")


class Incomplete(Exception):
    """Do not include record details in errors or allow the old CLI to swallow them."""


def require(test, code):
    if not test:
        raise Incomplete(code)


def _rows(db, name):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (name,)).fetchone():
        columns, order = TABLES[name]
        yield from db.execute(f"SELECT {columns} FROM {name} ORDER BY {order}")


def _db(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def _roster(saved, live):
    counts = {}
    with closing(_db(saved)) as previous, closing(_db(live)) as current:
        for db in (previous, current):
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
        for table in TABLES:
            counts[table] = 0
            for a, b in zip_longest(_rows(previous, table), _rows(current, table)):
                require(a is not None and a == b, "roster_changed")
                counts[table] += 1
    return counts


def _offline(source):
    for suffix in ("-wal", "-journal"):
        file = source.with_name(source.name + suffix)
        if os.path.lexists(file):
            info = file.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == 0, "roster_unavailable")


def compare_roster(archive, digest, reference):
    # Only called after the installed reader has authenticated and rehearsed
    # this exact archive. Copy a single known member, never use a tar path.
    live = reference / "state.sqlite3"
    try:
        with _regular(live), _regular(archive) as (source, _), TemporaryDirectory(prefix="ag-roster-") as temp:
            _offline(live)
            require(file_digest(source, "sha256").hexdigest() == digest, "digest")
            source.seek(0)
            saved = Path(temp).resolve() / "class.sqlite3"
            with tarfile.open(fileobj=source, mode="r|gz") as tar:
                for member in tar:
                    if member.name == "data/state.sqlite3":
                        require(member.isfile() and 0 < member.size <= 128 << 30, "archive")
                        with tar.extractfile(member) as stream, saved.open("xb") as output:
                            shutil.copyfileobj(stream, output, length=1 << 20)
                        require(saved.stat().st_size == member.size, "archive")
                        break
                else:
                    raise Incomplete("archive")
            counts = _roster(saved, live)
            _offline(live)
            return counts
    except (ValueError, OSError, EOFError, sqlite3.Error, tarfile.TarError):
        raise Incomplete("roster_unavailable") from None


def _count(values, key, error):
    value = values.get(key)
    require(type(value) is int and 0 <= value < 2**53, error)
    return value


def receipt(result):
    checks = result.get("checks")
    require(type(checks) is dict and checks.get("closure_history_source") == "installation", "history")
    ide = {key: _count(checks, key, "ide_incomplete") for key in IDE_COUNTS}
    require(ide["ide_extensions_published"] <= ide["ide_extension_releases"], "ide_incomplete")
    for key in ("extension_history_compared", "checkpoint_history_compared"):
        require(checks.get(key) is True, "ide_incomplete")
        ide[key] = True
    counts = {key: _count(checks, key, "history") for key in CORE_COUNTS}
    if any(k in checks for k in (*REPORT_COUNTS, "report_history_compared")):
        require(checks.get("report_history_compared") is True, "history")
        counts.update({key: _count(checks, key, "history") for key in REPORT_COUNTS})
    return dict(ide_history=ide, history_counts=counts)


def official(result):
    rows = result.get("submission_comparison")
    require(type(rows) is dict, "history")
    totals = {}
    for key in ("receipts", "results", "published"):
        row = rows.get(key)
        require(type(row) is dict, "history")
        totals[key] = _count(row, "backup", "history")
        require(totals[key] == _count(row, "reference", "history")
                and all(_count(row, k, "history") == 0 for k in ("missing", "extra", "changed")), "history")
    require(totals["published"] <= totals["results"], "history")
    return totals


def _stamp(reference):
    path = reference / "state.sqlite3"
    try:
        _offline(path)
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve(strict=True) == path,
                "roster_unavailable")
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    except (OSError, ValueError):
        raise Incomplete("roster_unavailable") from None


def recover(base, root, release, request, execute):
    baseline = totals = enrollment = None
    stamp = None
    reference = request.compare_data_root.absolute()

    def observed(command, *args):
        nonlocal baseline, totals, enrollment, stamp
        if command == "rehearse":
            stamp = _stamp(reference)
        elif command == "restore":
            require(stamp is not None and enrollment and stamp == _stamp(reference), "roster_changed")
        response = execute(command, *args)
        if command == "rehearse":
            result = response["result"]
            require(result.get("offline_checks_passed") is True and result.get("services_started") is False, "history")
            baseline, totals = receipt(result), official(result)
            enrollment = compare_roster(request.archive.absolute(), request.sha256.lower(), reference)
            require(stamp == _stamp(reference), "roster_changed")
        elif command == "restore":
            try:
                require(receipt(response["result"]) == baseline, "result_changed")
            except (Incomplete, AttributeError, KeyError, TypeError):
                raise Incomplete("result_changed") from None
        return response

    result = base(root, release, request, observed)
    require(baseline and totals and enrollment, "history")
    return dict(result, **baseline, official=totals, roster_compared=True, roster_counts=enrollment)


def display(result):
    if "ide_history" in result:
        ide, school, totals = result["ide_history"], result["roster_counts"], result["official"]
        print(f"가입 계정 {school['student_accounts']}개 · 수강 신청 기록 {school['student_course_registrations']}건"
              f" · 수강 배정 기록 {school['platform_enrollments']}건")
        print(f"공식 접수 {totals['receipts']}건 · 채점 {totals['results']}건 · 공개 {totals['published']}건")
        print(f"IDE 저장본 {ide['learning_checkpoints']}개 · 확장 등록 {ide['ide_extension_releases']}개"
              f" · 배포 중 {ide['ide_extensions_published']}개")
