"""Autograde R10.49.51 · 상태 확인, 백업과 이전 서버 이력 대조 후 복원"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from zipfile import BadZipFile, ZipFile

from scripts.portal_setup import driver, operations


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, operations.HINTS["invalid_input"] + "\n")


def arguments(argv):
    cli = Parser(prog="python3.12 -ISB Autograde-Operate.pyz", description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for action, title in (("status", "서비스·접속 진단"), ("backup", "중지한 서버의 백업"),
                          ("rehearse", "백업 복원 연습"), ("restore", "새로 설치한 서버에 복원")):
        command = commands.add_parser(action, help=title, allow_abbrev=False)
        command.add_argument("--profile", type=Path, action="append", help="classroom.json 경로")
        command.add_argument("--kits", type=Path, action="append", help="설치 ZIP 폴더")
        command.add_argument("--json", action="store_true")
        if action == "backup":
            command.add_argument("--destination", type=Path, action="append", required=True)
        if action in ("rehearse", "restore"):
            command.add_argument("--archive", type=Path, action="append", required=True)
            command.add_argument("--sha256", action="append", required=True)
            command.add_argument("--compare-data-root", type=Path, action="append", required=True)
        if action == "restore":
            command.add_argument("--confirm", action="append", required=True, help="연습에서 확인한 백업 ID")
    args = cli.parse_args(argv)
    for key, value in vars(args).items():
        if isinstance(value, list):
            if len(value) != 1:
                cli.error("duplicate")
            setattr(args, key, value[0])
    args.profile = args.profile or Path("classroom.json")
    args.kits = args.kits or Path.cwd()
    return args


def _cancel(*_):
    raise KeyboardInterrupt


def report(args):
    failure = "operation_failed"
    try:
        with ZipFile(sys.argv[0]) as tool:
            return operations.operate(args, driver.pins(tool.read("archives.sha256")))
    except operations.Problem as error:
        failure = error.code
    except subprocess.TimeoutExpired:
        failure = "timeout"
    except KeyboardInterrupt:
        failure = "interrupted"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, BadZipFile):
        # A command, config, path or exception may contain sensitive information.
        pass
    return dict(ok=False, code=failure, message=operations.HINTS[failure])


def main():
    args = arguments(sys.argv[1:])
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not hasattr(os, "geteuid") or os.geteuid() == 0):
        print("일반 설치 계정에서 python3.12 -ISB Autograde-Operate.pyz 명령을 사용하세요.", file=sys.stderr)
        return 2
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _cancel)
    reply = report(args)
    reply.update(schema="autograde.operations.v1", release=driver.VERSION, action=args.action,
                 production_approved=False, signed=False)
    if args.json:
        print(json.dumps(reply, ensure_ascii=False, sort_keys=True))
    else:
        print(f'[{reply["code"]}] {reply["message"]}')
        if args.action == "status":
            for row in reply.get("checks", []):
                if row["status"] == "error":
                    print(f'  {row["label"]} · {row["message"]}')
        elif reply["ok"]:
            for key, label in (("filename", "백업 파일"), ("sha256", "SHA-256"), ("snapshot_id", "백업 ID"),
                               ("restored_course_count", "다시 연결한 Next.js 분반 수")):
                if key in reply:
                    print(f'{label} · {reply[key]}')
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
