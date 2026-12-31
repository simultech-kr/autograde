"""Build or verify the transferable server operator kit from reviewed artifacts."""
import argparse
from hashlib import sha256, file_digest
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import institution_setup as setup


HERE = Path(__file__).resolve().parent
NAME = f"Autograde-Python-Setup-{setup.RELEASE}.zip"
PREVIOUS_SETUP = "481dcb9f8a09e9021250d4d7a32088ee17b01867ae1fe43bbe31b56f6ab62eee"
NOTICES = f"Autograde-Python-{setup.RELEASE}-web-notices.zip"
EVIDENCE = {
    "feedback-standard.json": "9138573b94c66caceced5cfdd1c8857e1951fdfe4fd01ab1b2b40a1b3b118e86",
    "feedback-google.json": "8a8770e6758bf3c98b0fb41d056102b2103aab4798accd812585034c6aaee9ff",
    "changes/" + NOTICES: "6b625e883a43015f40946abb2eeb2fd58fc31451d9dddda38314b99ec925ce5c",
}
README = """# Python 수업 서버 · 기관 평가용 R10.49.18

전산 담당자가 사용하는 자료입니다. 학생에게 배포하지 마세요.

1. 다른 신뢰할 수 있는 경로로 받은 SHA-256과 외부 ZIP을 비교한 뒤 새 비공개 폴더에 모두 풉니다.
2. START.html을 열고 설치할 장비, 설치판, 네트워크 환경을 선택하세요.
3. 오프라인 환경에서는 표시된 경로에 해당 의존성 ZIP 한 개를 따로 준비합니다.
4. 수령 폴더의 Bash에서 화면의 준비 명령을 실행합니다. 준비 도구는 기관 ZIP과 점검기 세 개,
   지정한 경우 오프라인 ZIP까지 대조한 뒤 새 server 폴더에 풉니다.
5. 새 server/INSTALL.md의 1단계부터 진행합니다. 선택한 판이 이미 반영되어 있습니다.
   원본 ZIP용 server/README.md의 수동 선택 및 압축 해제 명령은 사용하지 마세요.
   이미 운영 중인 장비에는 신규 설치 시험을 실행하지 마세요.
   기존 설치는 같은 판의 R10.49.17에서만 갱신할 수 있습니다. 갱신 완료 뒤 이전 판으로 복귀할 수 없습니다.

setup.py의 --prepare 대신 --verify-only를 사용하면 기존 폴더에 쓰지 않고 파일만 검사합니다.
장비 요건, 채점기 기동과 실제 수업은 설치 안내에 따라 별도 확인합니다.
서버 ZIP은 두 판을 함께 제공하며 파일을 풀어도 Google 계정이나 서비스가 활성화되지 않습니다.
모의 수업을 마친 뒤 신규 설치는 INSTALL.md의 3단계 명령으로 진행합니다.
--stage-install은 준비 기록과 원본을 다시 대조하고 선택한 판만 server/installation에 풉니다.
기존 폴더는 덮어쓰지 않습니다. 터미널을 다시 열었다면 INSTALL.md 1단계부터 진행하세요.
설치판이나 대상 장비를 바꾸려면 새 수령 폴더에서 다시 준비하세요.

## 시험 범위

server/standard와 server/google에는 각각 모의 학생 20명의 수업 결과 classroom-20.html이 있습니다.
evidence의 feedback 파일은 두 판에서 피드백과 재제출을 확인한 합성 기록입니다. 실제 학생 정보는 없습니다.
웹 변경 고지 ZIP은 이전 판 이후 달라진 의존성에 대한 보충 자료입니다. 전체 구성 명세는 별도 검토 대상입니다.
Mac에서 실행한 결과로 교내 Ubuntu 장비나 기관의 실제 Google 계정 동작을 판단할 수 없습니다.
이 평가판은 기관 발행자 서명과 판매 승인을 받지 않았습니다.
"""


def originals(root):
    for name, pin in setup.CHECKS.items():
        yield name, setup.verified(root / "release", name, pin)
    for name, pin in EVIDENCE.items():
        yield "evidence/" + Path(name).name, setup.verified(root, name, pin)


def previous(kit):
    """Repackage only the original reviewed members. Never run the previous installer."""
    if kit.name != NAME:
        raise ValueError(f"이전 설치 묶음의 이름 {NAME}을 확인하세요.")
    data = setup.verified(kit.parent, kit.name, PREVIOUS_SETUP)
    with ZipFile(BytesIO(data)) as archive:
        pins = {**setup.CHECKS, **{"evidence/" + Path(name).name: pin for name, pin in EVIDENCE.items()}}
        for name, pin in pins.items():
            raw = archive.read(name)
            if sha256(raw).hexdigest() != pin:
                raise ValueError(f"{name} 원본을 확인하세요.")
            yield name, raw


def entries(root, *, from_kit=False):
    yield from previous(root) if from_kit else originals(root)
    yield "README.md", README.encode()
    yield "START.html", (HERE / "faculty_tryout/server-start.html").read_bytes()
    yield "setup.py", (HERE / "institution_setup.py").read_bytes()


def make(root, dest, *, check, from_kit=False):
    """Use stored entries to preserve identical results across zlib versions."""
    root = Path(os.path.abspath(root))
    dest = Path(os.path.abspath(dest))
    if root.resolve(strict=True) != root or dest.resolve() != dest or dest.name != NAME:
        raise ValueError(f"실제 경로와 파일명 {NAME}을 확인하세요.")
    if not check and os.path.lexists(dest):
        raise ValueError("새 설치 묶음 경로를 지정하세요.")
    with TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / NAME
        sums = {}
        with ZipFile(path, "x") as archive:
            def write(name, data):
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                archive.writestr(info, data)
            for name, raw in entries(root, from_kit=from_kit):
                write(name, raw)
                sums[name] = sha256(raw).hexdigest()
            write("SHA256SUMS", "".join(f"{sums[k]}  {k}\n" for k in sorted(sums)).encode())
        path.chmod(0o600)
        with path.open("rb") as stream:
            pin = file_digest(stream, "sha256").hexdigest()
        if check:
            setup.verified(dest.parent, dest.name, pin)
        else:
            os.link(path, dest)
    return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path)
    source.add_argument("--from-kit", type=Path, help="최초 R10.49.18 설치 ZIP의 검증된 원본을 사용합니다.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        print(make(args.root or args.from_kit, args.output or args.check,
                   check=bool(args.check), from_kit=bool(args.from_kit)), NAME)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
