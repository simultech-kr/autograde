"""최종 백업 대조와 원본 유실 시 수동 확인 복원 · R10.49.61 내부 시험용"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import sys
from zipfile import ZipFile

from scripts.portal_setup import continuity, driver, ide_recovery, operations


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "명령과 필수 옵션을 확인하세요. --help로 사용법을 볼 수 있습니다.\n")


def arguments(argv):
    cli = Parser(prog="python3.12 -ISB Autograde-Continuity.pyz", description=__doc__, allow_abbrev=False)
    subs = cli.add_subparsers(dest="action", required=True)
    for action, label in (("seal", "중지한 원본과 대조하고 최종 기록 발급"), ("rehearse", "새 설치에서 복원 연습"),
                          ("restore", "최신 권한·파기·이력 수동 대조 확인 후 복원")):
        parser = subs.add_parser(action, help=label, allow_abbrev=False)
        for flag, help_text in (("--profile", "원래 classroom.json"), ("--kits", "설치용 ZIP 폴더"),
                                ("--archive", "최종 백업 파일"), ("--record", "별도 기록 폴더 · 발급 시 새 경로")):
            parser.add_argument(flag, type=Path, action="append", required=True, help=help_text)
        if action == "seal":
            parser.add_argument("--sha256", required=True, action="append", help="별도로 전달받은 최종 백업 지문")
        else:
            parser.add_argument("--record-sha256", required=True, action="append", help="별도 대장에 보관한 최신 기록 지문")
        if action == "restore":
            parser.add_argument("--confirm-access-review", required=True, action="append", metavar="SNAPSHOT_ID",
                                help="마지막 변경과 권한을 독립 기록에서 직접 확인한 경우에만 백업 ID 입력")
        parser.add_argument("--json", action="store_true")
    args = cli.parse_args(argv)
    for name, values in vars(args).items():
        if isinstance(values, list):
            if len(values) != 1:
                cli.error("duplicate")
            setattr(args, name, values[0])
    return args


def cancel(*_):
    raise KeyboardInterrupt


def report(args):
    code = "final_source" if args.action == "seal" else "record"
    try:
        with ZipFile(sys.argv[0]) as tool:
            return continuity.operate(args, driver.pins(tool.read("archives.sha256")))
    except operations.Problem as exc:
        code = exc.code
    except ide_recovery.Incomplete as exc:
        if exc.args[0] in ide_recovery.HINTS:
            code = exc.args[0]
    except KeyboardInterrupt:
        code = "interrupted"
    except Exception:
        # Raw exceptions and subprocess output can include private paths, credentials and student data.
        pass
    hints = operations.HINTS | ide_recovery.HINTS | {
        "confirmation": "수동 대조를 마친 뒤 연습에서 확인한 백업 ID를 입력하세요.",
        "final_source": "서버와 모든 쓰기를 중지하고 최종 백업을 새로 만드세요. 최근 인증·권한 변경과 기록 폴더도 확인하세요.",
        "record": "복원 중단 · 기록 폴더, 별도 지문, 파기 이력과 백업 시점을 확인하세요. 서버를 시작하지 마세요.",
    }
    return dict(ok=False, code=code, message=hints[code])


def main():
    args = arguments(sys.argv[1:])
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or os.geteuid() == 0 or os.geteuid() != os.getuid()):
        print("설치 계정에서 python3.12 -ISB Autograde-Continuity.pyz 명령을 사용하세요.", file=sys.stderr)
        return 2
    os.umask(0o077)
    signal.signal(signal.SIGTERM, cancel)
    result = report(args)
    result.update(action=args.action, release=driver.VERSION, production_approved=False, signed=False)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        print(result["message"])
        if result["ok"]:
            print("기록 시각(UTC)", result["sealed_utc"], "· 백업 ID", result["snapshot_id"])
            if "record_sha256" in result:
                print("별도 보관할 기록 SHA-256", result["record_sha256"])
            total, ide = result["official"], result["ide_history"]
            print("기록 발급 당시 · 공식 접수", total["receipts"], "· 채점", total["results"],
                  "· 공개", total["published"], "· IDE 저장본", ide["learning_checkpoints"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
