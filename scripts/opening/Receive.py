"""Interactive entry to the independently verified, two-catalog receiver."""
import os
from pathlib import Path
import re
import subprocess
import sys


def external(prompt):
    path = Path(input(prompt + " > "))
    desk = Path(__file__).resolve().parent
    if not path.is_absolute() or ".." in path.parts or path.resolve() != path or path.is_relative_to(desk):
        raise ValueError
    return path


def main(args):
    if (not __debug__ or sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or sys.platform not in ("darwin", "linux")
            or not os.getuid() or os.getuid() != os.geteuid() or len(args) != 2
            or args[0] not in ("standard", "google") or args[1] != ("mac" if sys.platform == "darwin" else "ubuntu")):
        sys.exit("설치판·서버 운영체제를 확인하고 설치 전용 일반 계정에서 Python 3.12 -ISB를 사용하세요.")
    os.umask(0o077)
    order = external("portal과 offline이 모두 들어 있는 전달 폴더의 절대 경로")
    if not order.is_dir():
        raise ValueError
    pin = input("별도 확인한 공급사 공개키 지문 (SHA256: 포함) > ")
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", pin):
        sys.exit("공급사에서 별도로 받은 SHA256:으로 시작하는 공개키 지문을 확인하세요.")
    tool = Path(__file__).resolve().parent / "intake/Offline-Intake.pyz"
    if tool.resolve(strict=True) != tool or not tool.is_file():
        raise ValueError

    def receive(action, *extra):
        return subprocess.run([sys.executable, "-ISB", tool, action, "--expect", args[0], "--delivery", order,
                               "--fingerprint", pin, *extra], stdin=subprocess.DEVNULL, check=False).returncode

    if receive("check"):
        return 1
    if input("설치판과 기종이 맞고 설치 파일을 준비하려면 yes > ") != "yes":
        print("확인만 마쳤습니다. 파일을 준비하지 않았습니다.")
        return 0
    ready = external("도구와 전달 폴더 밖에 새로 만들 준비 폴더의 절대 경로")
    if os.path.lexists(ready) or ready.is_relative_to(order):
        raise ValueError
    return receive("prepare", "--output", ready)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, ValueError, EOFError, KeyboardInterrupt, RuntimeError):
        sys.exit("폴더를 확인하세요. 준비 위치는 도구와 전달 폴더 밖의 새로운 경로여야 합니다.")
