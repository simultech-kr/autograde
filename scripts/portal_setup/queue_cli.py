"""중단된 채점과 복구 결과를 대조합니다. 채점 요청이나 점수 공개를 실행하지 않습니다."""
from argparse import ArgumentParser
import csv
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
from zipfile import ZipFile

from scripts.delivery_signature.verify import _regular
from scripts.portal_setup import diagnose, driver, operations, queue_page
from scripts.portal_setup.queue_db import Failure, Observer, require


RELEASE = "R10.49.62"
PROGRAM = f"Autograde-Queue-{RELEASE}.pyz"
ENGINE_SHA = "89c9d55fd72bb43017c3a278aa3bab45941cc315010fd3ba26f4878dd86f2540"
INTERVAL = 5


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "인수를 확인하세요. --help에서 사용법을 볼 수 있습니다.\n")


def arguments(argv):
    cli = Parser(description=__doc__, prog="python3.12 -ISB " + PROGRAM, allow_abbrev=False)
    cli.add_argument("--profile", type=Path, action="append", help="설치에 사용한 classroom.json")
    cli.add_argument("--kits", type=Path, action="append", help="설치한 Compact ZIP의 폴더")
    cli.add_argument("--course", action="append", help="수업 코드 하나로 제한합니다. 기본은 기관 전체입니다.")
    cli.add_argument("--engine", type=Path, action="append", help="선택 사항 · 전용 엔진 점검용 Autograde-Engine-R10.49.62.pyz")
    cli.add_argument("--watch-seconds", type=int, action="append",
                     help="5~1800초 동안 미완료 접수를 추적합니다. 생략하면 한 번만 점검합니다.")
    fmt = cli.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="count", help="자동화용 JSON")
    fmt.add_argument("--html", action="count", help="표준 출력으로 오프라인 보고서 내보내기")
    args = cli.parse_args(argv)
    for k, default in (("profile", Path("classroom.json")), ("kits", Path.cwd()), ("engine", None),
                       ("course", None), ("watch_seconds", None)):
        values = getattr(args, k) or [default]
        if len(values) != 1:
            cli.error("duplicate")
        v = values[0]
        setattr(args, k, v.absolute() if isinstance(v, Path) else v)
    if ((args.json or args.html or 0) > 1 or
            (args.course is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,127}", args.course))
            or (args.watch_seconds is not None and not INTERVAL <= args.watch_seconds <= 1800)):
        cli.error("invalid")
    return args


def _engine_copy(path, work):
    if path is None:
        return None
    try:
        with _regular(path) as (stream, size):
            require(0 < size <= (64 << 10), "configuration")
            raw = stream.read(size+1)
        require(sha256(raw).hexdigest() == ENGINE_SHA, "configuration")
        target = work / "engine.pyz"
        with target.open("xb") as f:
            f.write(raw)
        return target
    except (OSError, ValueError):
        raise Failure("configuration") from None


def _engine(path, env):
    if path is None:
        return "not_checked"
    try:
        proc = driver.invoke([sys.executable, "-ISB", path, "status", "--json"], path.parent, env, timeout=30)
        row = json.loads(proc.stdout)
        if (type(row) is dict and row.get("schema") == "autograde.engine.v1" and row.get("release") == RELEASE
                and row.get("production_approved") is False and row.get("cpu") in ("amd64", "arm64")):
            if proc.returncode == 0 and row.get("ok") is True and row.get("code") == "ready":
                return "ready"
            if proc.returncode == 1 and row.get("ok") is False:
                return {"unavailable": "offline", "needs_grader": "needs_grader"}.get(row.get("code"), "unknown")
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    return "unknown"


def _code(counts, follow, engine):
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


def _observe(args, pins, work, notify):
    tool = _engine_copy(args.engine, work)
    root, profile, release = operations._inspect(args.profile, args.kits, pins, work)
    env = driver.environment(work)
    source = root / "data/state.sqlite3"
    observer = Observer(args.course)
    initial = None

    def check():
        nonlocal initial
        try:
            require(operations.installation(root, profile) == release, "changed")
            digest = tuple(sha256(operations._read(root / name, 1 << 20)).digest()
                           for name in ("deployment.json", "pilot.csv"))
            pids = diagnose._supervisor(lambda action: operations._execute(root, env, action))
            require(pids is not None, "changed" if initial else "installation")
            require(pids, "stopped")
            require(initial in (None, (digest, pids)), "changed")
            initial = digest, pids
        except (OSError, ValueError, KeyError, RuntimeError, csv.Error, operations.Problem):
            raise Failure("changed" if initial else "installation") from None

    start = time.monotonic()
    deadline = start + (args.watch_seconds or 0)
    samples = 0
    while True:
        check()
        engine = _engine(tool, env)
        counts, follow = observer.sample(source)
        checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
        check()
        samples += 1
        code = _code(counts, follow, engine)
        if args.watch_seconds:
            notify(samples, code, engine)
        now = time.monotonic()
        if code in ("quiet", "resolved") or now >= deadline:
            return dict(code=code, samples=samples, elapsed_seconds=int(now-start), checked_at=checked,
                        engine=engine, counts=counts, follow=follow)
        time.sleep(min(INTERVAL, deadline-now))


def inspect(args, notify):
    code = "internal"
    try:
        with ZipFile(sys.argv[0]) as tool:
            pins = driver.pins(tool.read("archives.sha256"))
        with TemporaryDirectory(prefix="ag-queue-") as work:
            return _observe(args, pins, Path(work).resolve(strict=True), notify)
    except Failure as error:
        code = str(error)
    except operations.Problem as error:
        code = "configuration" if error.code == "configuration" else "installation"
    except KeyboardInterrupt:
        code = "cancelled"
    except Exception:
        # Never return paths, SQL or control-channel payloads from a live installation.
        pass
    return dict(code=code, samples=0, elapsed_seconds=0, checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                engine="not_checked", counts=None, follow=None)


def _cancel(*_):
    raise KeyboardInterrupt


def main(argv=None):
    if (not __debug__ or sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or driver.VERSION != RELEASE or not hasattr(os, "geteuid")
            or os.getuid() != os.geteuid() or os.getuid() == 0 or os.getgid() != os.getegid()
            or {"SUDO_USER", "SUDO_UID", "SUDO_GID"}.intersection(os.environ)):
        print(f"설치 계정으로 python3.12 -ISB {PROGRAM} 명령을 사용하세요.", file=sys.stderr)
        return 2
    args = arguments(argv)
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _cancel)

    def notify(index, code, engine):
        print(f"[queue:{index}] {code} {engine}", file=sys.stderr, flush=True)

    row = inspect(args, notify)
    row.update(schema="autograde.queue.v1", release=RELEASE, scope="course" if args.course else "site",
               production_approved=False, ok=row["code"] in ("quiet", "resolved"))
    print(json.dumps(row, sort_keys=True) if args.json else
          queue_page.render(row) if args.html else queue_page.text(row))
    return 0 if row["ok"] else (1 if row["counts"] is not None else 2)
