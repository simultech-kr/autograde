"""Build or byte-check the R10.49.19 operator archive without changing R10.49.18."""
import argparse
from hashlib import file_digest, sha256
from io import BytesIO
from itertools import product
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_institution_setup as previous


HERE = Path(__file__).resolve().parent
setup = previous.setup
RELEASE = "R10.49.19"
NAME = f"Autograde-Python-Setup-{RELEASE}.zip"
SERVER = f"Autograde-Python-Institution-{RELEASE}.zip"
# The approved .18 templates supply the staging implementation and the offline
# selector. Require an explicit review if the text or the installer changes.
TEMPLATES = {
    "build_institution_setup.py": "f064b8aeee05e16f72cb8f882fcdf95af4ea26ef9f8ce02b73ea80e522838c51",
    "institution_setup.py": "a261ba4c36f8585f9740775adf20fbe4bf50d193d3a5a730663bc4f5160bb51f",
    "faculty_tryout/server-start.html": "4bbfe84fa2efa4d1fcb059a58e4ef6cfc184c065a91ce6c686dd70c5c5115027",
}
# The entire institution ZIP, including the two install kits, UPDATE.md,
# software inventory and notices, must match the independently reviewed release.
CHECKS = {
    SERVER: "25cbeaec2074ee8781d4ede9c932d82ab0338614d114555fce3dedbfe626c4a0",
    "Autograde-Classroom-Check.pyz": "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2",
    "Autograde-Ubuntu.pyz": "1aba84cf60c70185c1bc3abe11be19943161433fd1cb2249134688fbf6d1f2d9",
    "Feedback-Check.pyz": "065b58d1198dadcdaa5dd5adfa001e59456c270e0ba44e1a52bb15eac886e21f",
}
KITS = {
    "standard": "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68",
    "google": "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def substitute(text, phrase, new):
    require(text.count(phrase) == 1, "설치 안내 원본의 문구를 확인하세요.")
    return text.replace(phrase, new)


def templates():
    files = {key: setup.verified(HERE, key, pin).decode() for key, pin in TEMPLATES.items()}
    require(setup.RELEASE == "R10.49.18" and all(isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin)
                                                for pin in CHECKS.values()), "검증된 설치판의 해시가 필요합니다.")
    installer = files["institution_setup.py"]
    installer = substitute(installer, f'RELEASE = "{setup.RELEASE}"', f'RELEASE = "{RELEASE}"')
    for (old_name, old), (name, new) in zip(setup.CHECKS.items(), CHECKS.items(), strict=True):
        require(old_name.replace(setup.RELEASE, RELEASE) == name, "준비 도구의 원본 목록이 다릅니다.")
        installer = substitute(installer, old, new)
    installer = substitute(installer, "새 server 폴더에 풀었습니다. server/INSTALL.md 1단계부터 진행하세요. 설치판은 이미 선택됐습니다.",
                           "새 server 폴더에 풀었습니다. server/INSTALL.md 1단계에서 준비한 판을 확인하세요. "
                           "기존 R10.49.18 서버는 그 다음 server/UPDATE.md를 따르세요.")
    # The R18 dependency archives are intentionally unchanged. They still
    # contain upstream packages. The R19 server applies its reviewed update.
    require(all(installer.count(pin) == 1 for pin in setup.OFFLINE.values()), "의존성 ZIP 원본을 확인하세요.")
    compile(installer, "setup.py", "exec")

    page = files["faculty_tryout/server-start.html"].replace(setup.RELEASE, RELEASE)
    page = substitute(page, "별도로 받은 의존성 ZIP을 놓으세요.",
                      "R10.49.18과 공통으로 쓰는 의존성 ZIP을 놓으세요. 설치판과 서버 종류가 일치해야 합니다.")
    page = substitute(page, "선택한 판과 장비에 맞춘 <code>server/INSTALL.md</code>를 여세요.",
                      "<strong>공통 준비</strong> · <code>server/INSTALL.md</code> 1단계에서 선택한 판을 확인하세요.")
    page = substitute(page, "1단계부터 진행하면 3단계에서 선택한 판만 풀립니다. 판을 다시 입력할 필요가 없습니다.",
                      "아래에서 해당 절차 하나만 진행합니다.</li>\n"
                      "          <li><strong>신규 설치</strong> · 빈 시험 장비에서 <code>server/INSTALL.md</code> "
                      "2단계부터 진행합니다.</li>\n"
                      "          <li><strong>기존 서버 갱신</strong> · 같은 판의 R10.49.18에서만 "
                      "<code>server/UPDATE.md</code>를 따릅니다. 기존 서버에는 신규 설치 명령을 실행하지 마세요.")
    # No change to JS, CSS or the CSP hashes.
    raw = files["faculty_tryout/server-start.html"]
    require(page[page.index("<script>"):] == raw[raw.index("<script>"):] and
            page[:page.index("<title>")] == raw[:raw.index("<title>")], "브라우저 실행 코드 변경을 확인하세요.")
    header, _, _ = previous.README.partition("5. 새 server/INSTALL.md")
    require(header != previous.README, "이전 안내의 설치 분기점을 확인하세요.")
    guide = header.replace(setup.RELEASE, RELEASE) + """5. 새 server/INSTALL.md의 1단계에서 원본과 선택된 판을 확인합니다.
   신규 설치와 기존 서버 갱신 중 한 가지 절차를 선택하세요.

## 신규 설치

빈 시험 장비에서 server/INSTALL.md 2단계부터 진행합니다.
모의 수업 검증을 마치고 3단계의 --stage-install로 선택한 판만 전개합니다.
새로운 installation 폴더에 설치 파일을 풀며 서비스가 자동으로 시작되지는 않습니다.
터미널을 다시 열었다면 INSTALL.md 1단계부터 진행합니다.
판이나 장비가 잘못 선택되었으면 새 수령 폴더에서 다시 준비하세요.

## 기존 서버 갱신

R10.49.18에서 같은 판의 R10.49.19로 갱신할 때는 server/UPDATE.md를 따릅니다.
기존 서버에서는 모의 수업, 신규 설치, 관리자 초기화를 실행하지 마세요.
기존 설치의 판과 전환 계획을 확인하고 서비스 중지와 백업을 마친 뒤 갱신합니다.
갱신이 완료된 후 이전 판으로 되돌리는 기능은 지원하지 않습니다.

## 전달물과 확인 범위

--prepare 대신 --verify-only를 사용하면 원본만 검사합니다.
오프라인 설치에는 R10.49.18에 쓰던 동일한 판·장비용 의존성 ZIP 한 개를 사용합니다.
웹 구성 요소의 변경은 R10.49.19 설치 과정에서 적용됩니다. npm ci만 따로 실행하지 마세요.
Google 선택판도 실제 기관 계정과 OAuth 설정은 별도로 검증해야 합니다.
원본 기관 ZIP의 구성 명세와 라이선스 고지를 함께 보관하세요.
기관 평가용 자료이며 정식 발행자 서명이나 판매 승인을 뜻하지 않습니다.
"""
    return {"setup.py": installer.encode(), "START.html": page.encode(), "README.md": guide.encode()}


def check_guides(data, folder):
    """Check all rendered instructions before publishing a new operator kit."""
    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        inventory = {"inventory/" + name for name in setup.OFFLINE}
        require(len(names) == len(set(names)) and setup.GUIDE not in names
                and {"README.md", "OFFLINE.md", "UPDATE.md", "SHA256SUMS"} | inventory <= set(names),
                "기관 ZIP의 안내서와 구성 명세 목록을 확인하세요.")
        update = archive.read("UPDATE.md").decode()
        require(all(s in update for s in ("INSTALL.md", setup.RELEASE, RELEASE, "upgrade-plan", "backup")),
                "UPDATE.md의 대상 판과 갱신 절차를 확인하세요.")
        for edition, pin in KITS.items():
            require(sha256(archive.read(f"{edition}/{setup.PACKAGE}.tar.gz")).hexdigest() == pin,
                    f"{edition} 서버 설치 원본을 확인하세요.")
            for target, offline in product(("macos-arm64", "ubuntu-amd64"), (False, True)):
                guide = setup.installation_guide(archive, folder, edition=edition, target=target, offline=offline).decode()
                command = f'--target {target}' + (" --offline" if offline else "") + "\n"
                require(RELEASE in guide and f"\nedition={edition}\n" in guide
                        and guide.count("--stage-install ") == 1 and command in guide
                        and 'read -r -p "설치판' not in guide and "tar -xzf" not in guide,
                        "신규 설치판 선택 또는 설치 파일 전개 명령을 확인하세요.")


def make(release, destination, *, check=False):
    release = Path(os.path.abspath(release))
    destination = Path(os.path.abspath(destination))
    require(release.resolve(strict=True) == release and release.is_dir() and destination.resolve() == destination
            and destination.name == NAME, f"실제 경로와 파일명 {NAME}을 확인하세요.")
    require(check or not os.path.lexists(destination), "비어 있는 새 출력 경로를 지정하세요.")
    text = templates()
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / NAME
        sums = {}

        def include(archive, name, raw):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, raw)
            sums[name] = sha256(raw).hexdigest()

        with ZipFile(staged, "x") as archive:
            for name, pin in CHECKS.items():
                try:
                    data = setup.verified(release, name, pin)
                except (OSError, ValueError) as exc:
                    raise ValueError(f"{RELEASE} 배포 원본 {name}의 파일명과 SHA-256을 확인하세요.") from exc
                if name == SERVER:
                    check_guides(data, Path(tmp))
                include(archive, name, data)
            for name, raw in text.items():
                include(archive, name, raw)
            include(archive, "SHA256SUMS", "".join(f"{sums[k]}  {k}\n" for k in sorted(sums)).encode())
        staged.chmod(0o600)
        with staged.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if check:
            try:
                setup.verified(destination.parent, destination.name, digest)
            except (OSError, ValueError) as exc:
                raise ValueError(f"{NAME} 원본과 일치하지 않습니다.") from exc
        else:
            os.link(staged, destination)
    return digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release-dir", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    try:
        print(make(args.release_dir, args.output or args.check, check=bool(args.check)), NAME)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
