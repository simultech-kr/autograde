"""수업 전 서비스 점검 · 각 경로와 서비스가 유지되는지 3회 확인합니다."""
from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import BadZipFile, ZipFile

from scripts.deploy import deployment_config
from scripts.portal_setup import driver, operations, readiness_page, stability

RELEASE = "R10.49.62"
PROGRAM = "Autograde-Ready-" + RELEASE + ".pyz"


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "인수를 확인하세요. --help에서 사용법을 볼 수 있습니다.\n")


def arguments(argv):
    parser = Parser(description=__doc__, prog="python3.12 -ISB " + PROGRAM, allow_abbrev=False)
    parser.add_argument("--profile", type=Path, action="append", help="설치에 사용한 classroom.json")
    parser.add_argument("--kits", type=Path, action="append", help="해당 판의 Compact ZIP이 있는 폴더")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="자동화용 JSON 결과")
    output.add_argument("--html", action="store_true", help="표준 출력으로 오프라인 보고서 내보내기")
    args = parser.parse_args(argv)
    for key, default in (("profile", Path("classroom.json")), ("kits", Path.cwd())):
        paths = getattr(args, key) or [default]
        if len(paths) != 1:
            parser.error("duplicate")
        setattr(args, key, paths[0].absolute())
    return args


def _check(args, pins, work, progress):
    root, profile, release = operations._inspect(args.profile, args.kits, pins, work)
    env = driver.environment(work)
    # Keep one checked installation and configuration throughout the observation.
    deployment = root / "deployment.json"

    def fingerprint():
        operation = operations.installation(root, profile)
        operations.need(operation == release, "integrity")
        return tuple(sha256(operations._read(p, limit)).digest() for p, limit in (
            (deployment, deployment_config.MAX_PROFILE_BYTES * 2), (root / "pilot.csv", 1 << 20)))

    initial = fingerprint()
    started = time.monotonic_ns()
    observed = 0

    class Changed(Exception):
        """Report local evidence changes separately from a failed control connection."""

    def require_same():
        try:
            if initial == fingerprint():
                return
        except (ValueError, OSError, KeyError, RuntimeError, csv.Error):
            pass
        raise Changed

    def step(index):
        nonlocal observed
        observed = index
        progress(index)

    def execute(action):
        operations.need(action in ("status", "check"), "integrity")
        require_same()
        return operations._execute(root, env, action)

    try:
        result = stability.run(root, profile, execute, progress=step)
        if result["ok"]:
            require_same()
        return result
    except Changed:
        return dict(ok=False, code="installation_changed", checks=[], completed=max(0, observed - 1),
                    failed_at=observed or None, required=stability.REQUIRED,
                    interval_seconds=stability.INTERVAL_SECONDS,
                    elapsed_ms=(time.monotonic_ns() - started) // 1_000_000,
                    message="점검 중 설치본 또는 설정이 달라졌거나 대조할 수 없습니다. 설치 상태를 확인하세요.")


def inspect(args, progress):
    failure = "operation_failed"
    try:
        with ZipFile(sys.argv[0]) as tool:
            pins = driver.pins(tool.read("archives.sha256"))
        with TemporaryDirectory(prefix="ag-ready-") as work:
            return _check(args, pins, Path(work).resolve(strict=True), progress)
    except operations.Problem as error:
        if error.code in {"installation", "configuration", "integrity"}:
            failure = error.code
    except csv.Error:
        failure = "installation"
    except subprocess.TimeoutExpired:
        failure = "timeout"
    except KeyboardInterrupt:
        failure = "interrupted"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, BadZipFile):
        pass
    return dict(ok=False, code=failure, message=operations.HINTS[failure], checks=[], completed=0,
                required=stability.REQUIRED, interval_seconds=stability.INTERVAL_SECONDS, failed_at=None, elapsed_ms=0)


def _cancel(*_):
    raise KeyboardInterrupt


def main(argv=None):
    if (not __debug__ or sys.version_info[:2] != (3, 12) or not sys.flags.isolated
            or not sys.flags.no_site or not sys.dont_write_bytecode or driver.VERSION != RELEASE
            or not hasattr(os, "geteuid") or os.geteuid() != os.getuid() or os.geteuid() == 0):
        print(f"설치 계정으로 python3.12 -ISB {PROGRAM} 명령을 사용하세요.", file=sys.stderr)
        return 2
    args = arguments(argv)
    signal.signal(signal.SIGTERM, _cancel)
    os.umask(0o077)

    def notify(index):
        if not args.json:
            print(f"[{index}/3] 내부 8개 · HTTPS 8개 경로 점검 중", file=sys.stderr, flush=True)

    if not args.json:
        print("설치 원본과 웹 빌드를 대조합니다. 각 점검이 끝나면 10초 후 다음 점검을 시작합니다.",
              file=sys.stderr, flush=True)
    result = inspect(args, notify)
    result.update(release=RELEASE, schema="autograde.readiness.v1", production_approved=False,
                  signed=False, checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if args.json:
        text = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False)
    elif args.html:
        text = readiness_page.render(result)
    else:
        text = readiness_page.console(result)
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
