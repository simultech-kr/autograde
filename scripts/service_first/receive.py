"""Guided receiver shipped beside the independently verifiable Offline-Intake.pyz."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PIN = "97ee20c875076308a5444a001829745c3dc54be82fb9bcb20f94d1407c545656"
EDITIONS = {"1": ("standard", "표준판"), "2": ("google", "Google 연동판")}


def ask(label):
    value = input(label + " > ").strip()
    if not value:
        raise EOFError
    return value


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.platform in ("darwin", "linux")
            and os.getuid() == os.geteuid() != 0):
        sys.exit("일반 계정으로 python3.12 -ISB receive.py 명령을 사용하세요.")
    os.umask(0o077)
    tool = Path(__file__).resolve(strict=True).with_name("Offline-Intake.pyz")
    if (not tool.is_file() or tool.is_symlink() or tool.stat().st_size > 256 * 1024
            or sha256(tool.read_bytes()).hexdigest() != PIN):
        sys.exit("수령 도구의 지문이 다릅니다. 원본 ZIP을 별도 경로로 확인하세요.")
    print("Autograde 81c570880dc0 · 신규 설치 준비   |   빈 입력으로 취소")
    choice = ask("신청한 설치판   1 표준판   2 Google 연동판")
    if choice not in EDITIONS:
        sys.exit("받은 설치판에 따라 1 또는 2를 선택하세요.")
    edition, label = EDITIONS[choice]
    delivery = Path(ask("portal과 offline이 들어 있는 전달 폴더의 절대 경로"))
    if not delivery.is_absolute():
        sys.exit("따옴표 없이 슬래시(/)로 시작하는 전체 경로를 입력하세요.")
    fingerprint = ask("별도 경로로 확인한 공급사 공개키 지문 (SHA256: 포함)")
    if not re.fullmatch(r"SHA256:[a-zA-Z0-9+/]{43}", fingerprint):
        sys.exit("공개키 지문을 다시 확인하세요. 개인키나 비밀번호를 입력하지 마세요.")
    command = [sys.executable, "-ISB", tool]
    options = ["--expect", edition, "--delivery", delivery, "--fingerprint", fingerprint]

    def run(action, *args):
        result = subprocess.run(command + [action, *args] + options + ["--json"],
                                stdin=subprocess.DEVNULL, capture_output=True)
        try:
            row = json.loads(result.stdout)
        except ValueError:
            sys.exit("수령 결과를 읽지 못했습니다. Python 3.12와 OpenSSH 설치를 확인하세요.")
        if result.returncode or not row.get("ok"):
            sys.exit(row.get("message", "수령을 중단했습니다. 전달 원본과 준비 폴더를 보존하세요."))
        if row["edition"] != edition or not (row["signature_verified"] and row["offline_signature_verified"]):
            sys.exit("서명과 신청한 설치판을 확인하세요.")
        return row

    print(label + " · 이 장비에서 서명 두 개와 파일을 확인합니다.", flush=True)
    checked = run("check")
    print("파일과 서명 확인 완료 ·", label, "·", checked["target"])
    output = Path(ask("준비할 새 폴더의 절대 경로 (상위 폴더만 있어야 함)"))
    if not output.is_absolute() or os.path.lexists(output):
        sys.exit("기존 폴더를 덮어쓰지 않습니다. 새 절대 경로를 지정하세요.")
    print("설치판", label, "· 준비 위치", output)
    if input("새 폴더에 파일을 준비하려면 1을 입력하세요 > ").strip() != "1":
        raise EOFError
    prepared = run("prepare", "--output", output)
    print(f'파일 {prepared["prepared_files"]}개 준비 완료 · 서버는 아직 설치되지 않았습니다.')
    print("수령 안내 START.html의 2단계에서 이 장비의 설정을 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit("작업을 취소했습니다. 기존 자료는 그대로 두세요.")
    except OSError:
        sys.exit("수령 도구와 작업 폴더의 경로 및 접근 권한을 확인하세요.")
