"""Check the Python classroom evaluation files and optionally stage a new server folder.

Shipped as setup.py next to the original institution archive. No network,
package installation, service restart or changes to an existing deployment.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import platform
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


RELEASE = "R10.49.18"
SERVER = f"Autograde-Python-Institution-{RELEASE}.zip"
GUIDE = "INSTALL.md"
PACKAGE = "Autograde-Institution-Python"
CHECKS = {
    SERVER: "7f27bac5d1f5c5ad040d967f1df5a602a316104cf147dd203d17d95e85e7a346",
    "Autograde-Classroom-Check.pyz": "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2",
    "Autograde-Ubuntu.pyz": "016e5dde1d3e39e19c1bbf60667002cd551ac9013856fe7238c1f923f704a22a",
    "Feedback-Check.pyz": "b42a72f8691048f86efc64fcc90b9e84222911021e5c9373571d865906ee8698",
}
OFFLINE = {
    "standard/macos-arm64.zip": "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792",
    "google/macos-arm64.zip": "0499cd2cfc02a2400d42e6fdd865e03d9470fe13f054a819c91651b7f657856a",
    "standard/ubuntu-amd64.zip": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "google/ubuntu-amd64.zip": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}


def verified(root, name, pin):
    path = root / name
    if not os.path.lexists(path):
        raise ValueError(f"{name} 파일을 수령 폴더의 해당 경로에 놓아 주세요.")
    info = path.lstat()
    if (path.resolve(strict=True) != path or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1 or not 0 < info.st_size <= 128 << 20):
        raise ValueError(f"{name}의 원본 파일과 경로를 확인하세요. 연결 파일은 지원하지 않습니다.")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError(f"점검 중 {name} 파일이 변경됐습니다.")
        raw = stream.read(info.st_size + 1)
    if len(raw) != info.st_size or sha256(raw).hexdigest() != pin:
        raise ValueError(f"{name} 파일이 {RELEASE} 원본과 다릅니다. 선택한 판과 파일을 다시 확인하세요.")
    return raw


def installation_guide(archive, folder, *, edition, target, offline):
    """Bind the new instructions to this preparation without editing pinned files."""
    # The template is an exact member of the pinned institution ZIP. Keep original
    # upgrade, backup and acceptance instructions. Stop if the template changes.
    text = archive.read("README.md").decode("utf-8")
    start = text.index("모든 파일이 일치해야 합니다.")
    end = text.index("Python 3.12와 venv", start)
    heading = "Google 선택판" if edition == "google" else "표준판"
    source = "오프라인" if offline else "인터넷 사용"
    # A guide copied from another preparation must not silently change editions.
    # This is a local mix-up check, not a signature or an access control boundary.
    marker = sha256(f"{folder.stat().st_ino}:{CHECKS[SERVER]}:{edition}:{target}:{offline}".encode()).hexdigest()
    title = (f"> **{heading} · {target} · {source}**\n> 이 폴더 전용 안내입니다. "
             "설치판을 바꾸려면 별도 수령 폴더에서 준비하세요.\n\n"
             f"<!-- preparation {marker} -->\n\n")
    text = title + text[:start] + (
        "모든 파일이 일치하면 아래 명령으로 준비할 때 선택한 판을 설정합니다. "
        "기존 설치의 갱신 또는 이전 시에는 현재 판과 일치해야 합니다.\n\n"
        f"```bash\nedition={edition}\n```\n\n"
        + ("Google 연동에는 별도 기관 OAuth 설정과 계정 검수가 필요합니다.\n\n" if edition == "google" else "")
    ) + text[end:]
    text = text.replace("전산 담당자는 1단계에서 판을 한 번 선택합니다.", "준비 화면에서 선택한 판으로 진행합니다.")
    # Show only the correct platform for the rehearsal.
    ubuntu = text.index("**Ubuntu 24.04 x86-64**에서는")
    mac = text.index("**Apple Silicon Mac arm64**에서는", ubuntu)
    common = text.index("실행 종료 시 출력된", mac)
    text = text[:ubuntu] + (text[ubuntu:mac] if target == "ubuntu-amd64" else text[mac:common]) + text[common:]
    start = text.index('(cd "$server" && mkdir -m 700 installation')
    end = text.index("```", start)
    command = ('python3.12 -ISB "${received:?1단계부터 다시 진행하세요}/setup.py" --stage-install '
               '--edition "${edition:?1단계부터 다시 진행하세요}" --target ' + target
               + (" --offline" if offline else ""))
    return (text[:start] + command + "\n" + text[end:]).encode()


def unpack(raw, destination, *, selection=None):
    if os.path.lexists(destination):
        raise ValueError("server 폴더가 이미 있습니다. 원본을 그대로 두고 새 수령 폴더에서 준비하세요.")
    with TemporaryDirectory(dir=destination.parent) as work, ZipFile(BytesIO(raw)) as archive:
        stage = Path(work) / "server"
        stage.mkdir(mode=0o700)
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            if (name.is_absolute() or ".." in name.parts or item.is_dir() or "\\" in item.filename
                    or item.filename != name.as_posix() or name == PurePosixPath(".")):
                raise ValueError("서버 ZIP의 경로를 확인하세요.")
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as target:
                target.write(archive.read(item))
        if selection is not None:
            with (stage / GUIDE).open("xb") as guide:
                guide.write(installation_guide(archive, stage, **selection))
        if os.path.lexists(destination):
            raise ValueError("준비 중 server 폴더가 생성됐습니다. 새 폴더에서 다시 준비하세요.")
        stage.rename(destination)


def stage_install(data, server, selection):
    """Stage the chosen edition atomically. Never run its code or overwrite a tree."""
    if server.resolve(strict=True) != server or not server.is_dir():
        raise ValueError("준비한 server 원본 폴더에서 진행하세요.")
    dest = server / "installation"
    if os.path.lexists(dest):
        raise ValueError("installation 폴더가 이미 있습니다. 기존 파일을 보존하고 별도 경로를 사용하세요.")
    with ZipFile(BytesIO(data)) as archive:
        guide = installation_guide(archive, server, **selection)
        try:
            verified(server, GUIDE, sha256(guide).hexdigest())
        except ValueError as exc:
            raise ValueError("INSTALL.md와 설치판·장비·준비 방식이 일치하지 않습니다. "
                             "이 폴더의 INSTALL.md 1단계부터 확인하세요. "
                             "이전 준비본이거나 안내서가 변경됐다면 새 수령 폴더에서 준비하세요.") from exc
        selected = f"{selection['edition']}/{PACKAGE}.tar.gz"
        for name in archive.namelist():
            verified(server, name, sha256(archive.read(name)).hexdigest())
        # Extract from the pinned bytes, not a second open of the on-disk tar.
        raw = archive.read(selected)
    with TemporaryDirectory(dir=server) as work, tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
        stage = Path(work) / "installation"
        stage.mkdir(mode=0o700)
        for item in bundle:
            name = PurePosixPath(item.name)
            if (not item.isfile() or len(name.parts) < 2 or name.parts[0] != PACKAGE
                    or ".." in name.parts or "\\" in item.name or name.as_posix() != item.name
                    or item.mode not in (0o600, 0o700)):
                raise ValueError("설치 원본에 허용되지 않은 경로나 형식이 있습니다.")
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with bundle.extractfile(item) as source, path.open("xb") as target:
                target.write(source.read())
            path.chmod(item.mode)
        if not (stage / PACKAGE / "START-HERE.md").is_file() or os.path.lexists(dest):
            raise ValueError("신규 설치 경로와 START-HERE.md를 확인하세요.")
        stage.rename(dest)


def run(root, *, edition, target, offline, prepare, install=False):
    key = f"{edition}/{target}.zip"
    if key not in OFFLINE or root.resolve(strict=True) != root:
        raise ValueError("수령 폴더와 설치판, 장비 종류를 확인하세요.")
    if prepare and install:
        raise ValueError("준비와 신규 설치 파일 전개는 따로 진행하세요.")
    if prepare or install:
        systems = {("Darwin", "arm64"): "macos-arm64", ("Linux", "x86_64"): "ubuntu-amd64"}
        if systems.get((platform.system(), platform.machine())) != target:
            raise ValueError("선택한 대상과 현재 장비의 운영체제 또는 CPU가 다릅니다. 설치할 장비에서 다시 준비하세요.")
    if offline:
        verified(root, "offline/" + key, OFFLINE[key])
    for name, pin in CHECKS.items():
        if name != SERVER:
            verified(root, name, pin)
    data = verified(root, SERVER, CHECKS[SERVER])
    selection = dict(edition=edition, target=target, offline=offline)
    if prepare:
        unpack(data, root / "server", selection=selection)
    elif install:
        stage_install(data, root / "server", selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--edition", required=True, choices=["standard", "google"])
    parser.add_argument("--target", required=True, choices=["macos-arm64", "ubuntu-amd64"])
    parser.add_argument("--offline", action="store_true", help="선택한 장비의 오프라인 ZIP도 대조합니다.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-only", action="store_true", help="설치 장비와 무관하게 원본만 확인합니다.")
    mode.add_argument("--prepare", action="store_true", help="원본을 확인한 뒤 새 server 폴더에 풉니다.")
    mode.add_argument("--stage-install", action="store_true", help="준비한 판의 신규 설치 파일만 풉니다.")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or os.name != "posix":
        parser.error("Mac 또는 Ubuntu에서 Python 3.12로 실행하세요.")
    try:
        run(Path(__file__).absolute().parent, edition=args.edition, target=args.target,
            offline=args.offline, prepare=args.prepare, install=args.stage_install)
    except (OSError, ValueError, BadZipFile, RuntimeError, tarfile.TarError) as exc:
        parser.error(str(exc))
    print(f"{RELEASE} · {args.edition} · {args.target} · 원본 파일 일치")
    if args.prepare:
        print("새 server 폴더에 풀었습니다. server/INSTALL.md 1단계부터 진행하세요. 설치판은 이미 선택됐습니다.")
        if args.offline:
            print("server/OFFLINE.md에 따라 설치 전 의존성을 활성화하세요.")
    elif args.stage_install:
        print(f"선택한 판의 신규 설치 파일을 풀었습니다. server/installation/{PACKAGE}/START-HERE.md를 확인하세요.")
    print("서버 설치·기동과 실제 장비 점검은 실행하지 않았습니다.")


if __name__ == "__main__":
    main()
