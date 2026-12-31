"""Terminal front end for verified institution review tools. No installer is executed."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
RELEASE = "e0d6c0c18db4"


def ask(prompt):
    value = input(prompt + " > ")
    if not value or value != value.strip():
        raise ValueError
    return value


def external(prompt):
    value = Path(ask(prompt))
    if not value.is_absolute() or value.resolve().is_relative_to(BASE):
        raise ValueError
    return value


def invoke(tool, *args):
    return subprocess.run([sys.executable, "-ISB", BASE / tool, *args],
                          stdin=subprocess.DEVNULL, check=False).returncode


def run(action, edition):
    label = "표준판" if edition == "standard" else "Google 연동판"
    mode = {"new": "처음 설치", "upgrade": "서버 갱신", "help": "신규 설치 중단 점검"}[action]
    print(f"Autograde · {label} · {mode} · {RELEASE}")
    if action == "help":
        source = external("처음 받은 원본의 source 폴더 절대 경로")
        profile = external("처음 사용한 설정 파일의 절대 경로")
        return invoke("help/Install-Check.pyz", "inspect", "--expect", edition, "--release", RELEASE,
                      "--source", source, "--profile", profile)
    order = external("전달 파일 네 개가 들어 있는 폴더의 절대 경로")
    pin = ask("별도로 받은 발행자 공개키 지문 (SHA256: 포함)")
    receiver = "intake/Update-Intake.pyz"
    args = ("--delivery", order, "--fingerprint", pin, "--expect", edition)
    if invoke(receiver, "check", *args):
        return 1
    output = external("도구와 전달 폴더 밖에 새로 만들 준비 폴더의 절대 경로")
    if output.resolve().is_relative_to(order.resolve()):
        raise ValueError
    return invoke(receiver, "prepare-new" if action == "new" else "prepare", *args, "--output", output)


if __name__ == "__main__":
    os.umask(0o077)
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or sys.platform not in ("darwin", "linux")
            or os.getuid() != os.geteuid() or not os.getuid()):
        sys.exit("설치 전용 일반 계정으로 Python 3.12 -ISB를 사용하세요.")
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=("new", "upgrade", "help"))
    parser.add_argument("--expect", choices=("standard", "google"), action="append", required=True)
    options = parser.parse_args()
    if len(options.expect) != 1:
        sys.exit("설치판을 하나만 선택하세요.")
    try:
        sys.exit(run(options.action, options.expect[0]))
    except (EOFError, OSError, ValueError, RuntimeError, KeyboardInterrupt):
        sys.exit("작업이 중단됐습니다. 도구 폴더 밖의 절대 경로와 입력값을 확인하세요.")
