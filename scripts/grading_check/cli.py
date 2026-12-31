"""기관 설치형 포털에서 제출 접수 후 채점이 중단된 원인을 확인합니다."""
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import warnings

from scripts.grading_check import events, installation, report, snapshot
from scripts.portal_setup.queue_db import Failure, require

ERRORS = {
    "arguments": "설치 경로와 선택 항목을 확인하세요. 접수번호는 --receipt-stdin으로만 입력합니다.",
    "installation": "설치 폴더와 실행 계정, deployment.json, pilot.csv, 설치 완료 상태와 경로 권한을 확인하세요.",
    "release": "점검 대상 설치판과 코드가 일치하지 않습니다. 설치본 확인 도구로 원본을 확인하세요.",
    "changed": "점검 중 설치나 접수 상태가 변경됐습니다. 잠시 후 다시 확인하세요.",
    "database": "제출 DB와 SQLite 부속 파일의 경로, 소유자와 읽기 권한을 확인하세요. 파일을 지우지 마세요.",
    "busy": "갱신 또는 DB 작업이 끝난 뒤 다시 확인하세요.",
    "schema": "지원 대상인 SQLite 스키마 29와 필요한 테이블을 확인하세요. DB를 초기화하지 마세요.",
    "limit": "점검 한도에 도달했습니다. 수업 또는 접수 한 건으로 범위를 좁히세요.",
    "mismatch": "접수와 채점 기록이 일치하지 않습니다. 재채점을 보류하고 원본과 백업을 먼저 대조하세요.",
    "not_found": "지정한 범위에서 확인할 수 없습니다. 수업 코드와 제출 접수번호를 확인하세요.",
    "save": "설치 폴더 밖에 있는 본인 전용 폴더와 새 .html 파일명을 지정하세요.",
    "unknown": "점검을 완료하지 못했습니다. 현재 설치와 접수 기록을 그대로 보존하세요.",
}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, ERRORS["arguments"] + "\n")


def _parse(argv):
    parser = _Parser(prog="python3.12 -ISB check_grading.pyz", description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True, action="append", help="포털 설치 폴더의 절대 경로")
    parser.add_argument("--course", action="append", help="교과목 코드 1개로 제한")
    parser.add_argument("--receipt-stdin", action="count", help="제출 접수번호 한 건을 별도로 입력")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="count", help="자동 점검용 집계")
    output.add_argument("--html", action="count", help="오프라인 HTML을 표준 출력으로 표시")
    output.add_argument("--save", action="append", help="설치 경로 밖에 새 .html 보고서 저장")
    args = parser.parse_args(argv)
    for key in ("root", "course", "save"):
        values = getattr(args, key) or [None]
        if len(values) != 1:
            parser.error("duplicate")
        setattr(args, key, values[0])
    if (not Path(args.root).is_absolute() or (args.receipt_stdin or 0) > 1 or (args.json or args.html or 0) > 1
            or args.course is not None and not snapshot.COURSE.fullmatch(args.course)):
        parser.error("arguments")
    return args


def _receipt():
    try:
        if sys.stdin.isatty():
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                value = getpass.getpass("제출 접수번호 입력 (bsub_로 시작)  ")
        else:
            value = sys.stdin.buffer.readline(130).decode("ascii").removesuffix("\n").removesuffix("\r")
        require(snapshot.RECEIPT.fullmatch(value), "arguments")
        return value
    except (EOFError, OSError, ValueError, getpass.GetPassWarning):
        raise Failure("arguments") from None


def check(root, course=None, receipt=None):
    with installation.identify(root) as profile:
        db = root / "data/state.sqlite3"
        counts, ids = snapshot.sample(db, course, receipt)
        coverage, hints = events.hints(root, ids)
        if ids:
            # The DB read transaction is already closed. Never hold a reader during
            # log I/O. Reject a changed sample rather than associating a retry.
            require(snapshot.sample(db, course, receipt) == (counts, ids), "changed")
    status = ("interrupted" if counts["worker_interrupted"] or counts["sandbox_execution_failed"] else
              "review" if counts["other_failures"] else "clear")
    return dict(schema="autograde.grading-check.v1", **profile, production_approved=False,
                checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                scope="receipt" if receipt else "course" if course else "institution",
                status=status, counts=counts, log=coverage, events=hints)


def _save(root, name, html):
    target = Path(name).absolute()
    base = target.parent
    try:
        require(target.suffix == ".html" and not target.is_relative_to(root)
                and base.resolve(strict=True) == base, "save")
        parent = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            meta = os.fstat(parent)
            require(stat.S_ISDIR(meta.st_mode) and meta.st_uid == os.getuid() and not meta.st_mode & 0o077, "save")
            fd = os.open(target.name, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
            created = os.fstat(fd)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(html.encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
                require(os.path.samestat(created, target.lstat()) and target.lstat().st_nlink == 1, "save")
                os.fsync(parent)
            except BaseException:
                info = os.stat(target.name, dir_fd=parent, follow_symlinks=False)
                if os.path.samestat(created, info):
                    os.unlink(target.name, dir_fd=parent)
                raise
        finally:
            os.close(parent)
    except (ValueError, OSError, RuntimeError):
        raise Failure("save") from None


def main(argv=None):
    args = _parse(argv)
    try:
        root = Path(args.root)
        row = check(root, args.course, _receipt() if args.receipt_stdin else None)
        if args.json:
            print(json.dumps(row, sort_keys=True))
        elif args.html:
            print(report.render(row))
        else:
            if args.save:
                _save(root, args.save, report.render(row))
                print("새 HTML 보고서를 저장했습니다.")
            print(report.describe(row))
        return 0 if row["status"] == "clear" else 1
    except (Failure, ValueError, RuntimeError, TypeError, KeyError, OSError, RecursionError, OverflowError) as exc:
        code = str(exc) if isinstance(exc, Failure) and str(exc) in ERRORS else "unknown"
        if args.json:
            print(json.dumps(dict(status="unavailable", error=code, production_approved=False)))
        else:
            print(ERRORS[code], file=sys.stderr)
        return 2
