"""Private instructor trial setup command. Requires a separate trusted kit and user profile."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import sys
from zipfile import BadZipFile, ZipFile
from scripts.portal_setup import driver


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "check, install, inspect 중 하나와 설정 경로를 한 번씩 지정하세요.\n")


def _cancel(*_):
    raise KeyboardInterrupt


def main():
    parser = Parser(prog="python3.12 -ISB Autograde-Setup.pyz", allow_abbrev=False)
    parser.add_argument("action", choices=("check", "install", "inspect"))
    parser.add_argument("--profile", type=Path, action="append")
    parser.add_argument("--kits", type=Path, action="append")
    parser.add_argument("--existing-proxy", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if (len(args.profile or []) > 1 or len(args.kits or []) > 1):
        parser.error("duplicate")
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not hasattr(os, "geteuid") or os.geteuid() == 0):
        parser.exit(2, "Ubuntu 또는 Mac에서 일반 사용자로 python3.12 -ISB Autograde-Setup.pyz 명령을 사용하세요.\n")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _cancel)
    try:
        with ZipFile(sys.argv[0]) as tool:
            pins = driver.pins(tool.read("archives.sha256"))
        profile = (args.profile or [Path("classroom.json")])[0].absolute()
        kits = (args.kits or [Path.cwd()])[0].absolute()
        outcome = driver.exercise(args.action, profile, kits, pins, existing_proxy=args.existing_proxy)
    except KeyboardInterrupt:
        parser.exit(130, "중단했습니다. 설치 폴더를 보존하고 완료 여부를 inspect로 확인하세요.\n")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, BadZipFile):
        parser.exit(2, "도구의 지문, 임시 폴더와 파일 접근 권한을 확인하세요. 설치를 계속하지 마세요.\n")
    if args.json:
        print(json.dumps(outcome, ensure_ascii=False, sort_keys=True))
    else:
        for check in outcome["checks"]:
            word = {"pass": "통과", "error": "조치", "manual": "별도 확인"}[check["status"]]
            print(f'[{word}] {check["label"]} · {check["message"]}')
        if not outcome["ok"]:
            print("조치가 필요한 항목을 확인하세요. 기존 경로와 설치 기록은 보존하세요.")
        elif args.action == "check":
            print("사전 검사 완료 · 새 시험 서버에만 install을 실행하세요.")
        elif args.action == "install":
            print("설치와 대조 완료 · README.md에서 관리자 생성과 모의 수업 절차를 진행하세요.")
        else:
            print("대조 범위 일치 · HTTPS 연결과 수업 준비 상태는 별도로 확인하세요.")
    return 0 if outcome["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
