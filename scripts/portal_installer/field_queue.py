"""설치한 Python 포털의 채점 중단과 복구를 읽기 전용으로 확인합니다."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from scripts.delivery_signature.verify import _unique
from scripts.portal_installer.field_identity import identity
from scripts.portal_setup import queue_page
from scripts.portal_setup.queue_db import Failure, Observer, require
from scripts.qa_files import _cli_path, _read


VERSION = "d833beb51633"
ENGINE = "1b90a9d9e3974425215447f279a367a538dbe373aaad4ac531ea31c1afeec8c3"
INTERVAL = 5


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "설치 경로와 선택 항목을 확인하세요. --help에서 사용법을 볼 수 있습니다.\n")


def parse(argv):
    p = Parser(description=__doc__, allow_abbrev=False, prog=f"python3.12 -ISB Autograde-Queue-{VERSION}.pyz")
    p.add_argument("--root", required=True, type=_cli_path, action="append", help="실행 중인 포털의 install_dir")
    p.add_argument("--engine", type=_cli_path, action="append", help="전용 엔진을 사용할 때만 해당 버전의 도구 경로")
    p.add_argument("--course", action="append", help="해당 수업만 점검합니다. 기본은 기관 전체입니다.")
    p.add_argument("--watch-seconds", type=int, action="append", help="5~1800초 이내에 기존 접수의 복구를 확인합니다.")
    output = p.add_mutually_exclusive_group()
    output.add_argument("--json", action="count", help="자동화용 요약")
    output.add_argument("--html", action="count", help="보고서를 표준 출력으로 표시")
    output.add_argument("--save", type=_cli_path, action="append", help="새 HTML 파일로 저장")
    args = p.parse_args(argv)
    for key in ("root", "engine", "course", "watch_seconds", "save"):
        values = getattr(args, key) or [None]
        if len(values) != 1:
            p.error("duplicate")
        setattr(args, key, values[0])
    if ((args.json or args.html or 0) > 1
            or (args.watch_seconds is not None and not INTERVAL <= args.watch_seconds <= 1800)
            or (args.course is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,127}", args.course))):
        p.error("invalid")
    return args


def engine_copy(path, folder):
    if path is None:
        return None
    try:
        body = _read(path, 64 << 10)
        require(sha256(body).hexdigest() == ENGINE, "configuration")
        copy = folder / "engine.pyz"
        with copy.open("xb") as out:
            out.write(body)
        return copy
    except (ValueError, OSError):
        raise Failure("configuration") from None


def status(tool):
    if tool is None:
        return "not_checked"
    try:
        require(sha256(_read(tool, 64 << 10)).hexdigest() == ENGINE, "configuration")
        proc = subprocess.run([sys.executable, "-ISB", tool, "status", "--json"], cwd=tool.parent,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=35,
                              env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "C.UTF-8", "HOME": str(tool.parent)})
        if proc.stderr or not 0 < len(proc.stdout) <= 1024:
            return "unknown"
        row = json.loads(proc.stdout, object_pairs_hook=_unique)
        if (isinstance(row, dict) and row.get("schema") == "autograde.engine.v1" and row.get("release") == VERSION
                and row.get("production_approved") is False and row.get("cpu") in ("amd64", "arm64")):
            if proc.returncode == 0 and row.get("ok") is True and row.get("code") == "ready":
                return "ready"
            if proc.returncode == 1 and row.get("ok") is False:
                return {"unavailable": "offline", "needs_grader": "needs_grader"}.get(row.get("code"), "unknown")
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    return "unknown"


def outcome(counts, follow, engine):
    if counts["blocked"] or counts["other_failures"]:
        return "attention"
    if engine not in ("ready", "not_checked"):
        return "engine"
    if counts["latest"] or counts["older"]:
        return "interrupted"
    if counts["waiting"] or counts["running"]:
        return "waiting"
    if follow["unresolved"]:
        return "attention"
    return "resolved" if follow["tracked"] else "quiet"


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def observe(args, tool, notify):
    observer = Observer(args.course)
    database = args.root / "data/state.sqlite3"
    initial = identity(args.root)
    def unchanged():
        try:
            require(identity(args.root) == initial, "changed")
        except Failure:
            raise Failure("changed") from None
    start = time.monotonic()
    end = start + (args.watch_seconds or 0)
    count = 0
    while True:
        if count:
            unchanged()
        state = status(tool)
        counts, follow = observer.sample(database)
        checked = timestamp()
        unchanged()
        count += 1
        code = outcome(counts, follow, state)
        if args.watch_seconds:
            notify(count, code, state)
        now = time.monotonic()
        if code in ("quiet", "resolved") or now >= end:
            return dict(code=code, samples=count, elapsed_seconds=int(now - start), checked_at=checked,
                        engine=state, counts=counts, follow=follow)
        time.sleep(min(end - now, INTERVAL))


def inspect(args, notify):
    error = "internal"
    try:
        with TemporaryDirectory(prefix="ag-queue-", dir="/tmp") as temp:
            return observe(args, engine_copy(args.engine, Path(temp).resolve(strict=True)), notify)
    except Failure as exc:
        if str(exc) in queue_page._ERROR:
            error = str(exc)
    except KeyboardInterrupt:
        error = "cancelled"
    except Exception:
        # Do not expose server paths, SQLite diagnostics or control socket responses.
        pass
    return dict(code=error, samples=0, elapsed_seconds=0, checked_at=timestamp(),
                engine="not_checked", counts=None, follow=None)


def check_output(path, root):
    if (path.suffix.lower() != ".html" or os.path.lexists(path) or not path.parent.is_dir()
            or path.parent.resolve(strict=True) != path.parent or path.is_relative_to(root.resolve(strict=False))):
        raise ValueError


def save(path, root, text):
    check_output(path, root)
    raw = text.encode()
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if _read(path, 128 << 10) != raw:
        raise ValueError


def cancel(*_):
    raise KeyboardInterrupt


def main(argv=None):
    args = parse(argv)
    if not (__debug__ and sys.platform == "linux" and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0
            and not {"SUDO_UID", "SUDO_USER", "SUDO_GID"}.intersection(os.environ)
            and queue_page._RELEASE == VERSION):
        print("Ubuntu 포털 설치 계정에서 python3.12 -ISB로 실행하세요.", file=sys.stderr)
        return 2
    os.umask(0o077)
    signal.signal(signal.SIGTERM, cancel)
    def notify(index, code, engine):
        print(f"[queue:{index}] {code} {engine}", file=sys.stderr, flush=True)
    try:
        if args.save:
            check_output(args.save, args.root)
        row = inspect(args, notify)
        row.update(schema="autograde.queue.v1", release=VERSION, scope="course" if args.course else "site",
                   production_approved=False, ok=row["code"] in ("quiet", "resolved"))
        if args.save and row["counts"] is not None:
            save(args.save, args.root, queue_page.render(row))
            print("요약 보고서를 새 HTML 파일에 저장했습니다.", file=sys.stderr)
        print(json.dumps(row, sort_keys=True) if args.json else
              queue_page.render(row) if args.html else queue_page.text(row))
        return 0 if row["ok"] else (1 if row["counts"] is not None else 2)
    except (OSError, ValueError, RuntimeError):
        print("보고서 저장을 확인하지 못했습니다. 포털 설치 폴더 밖의 새 HTML 파일 경로를 확인하세요.", file=sys.stderr)
        return 2
