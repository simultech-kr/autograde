"""Package the two reviewed institutional releases and the inherited grader tools."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import build_scheduled_classroom as classroom
from scripts import institution_semver_inventory as inventory
from scripts import institution_setup as previous
from scripts import prepare_offline_classroom as offline
from scripts import prepare_python_feedback_update as update

RELEASE = "R10.49.19"
NAME = f"Autograde-Python-Institution-{RELEASE}.zip"
PREVIOUS = "481dcb9f8a09e9021250d4d7a32088ee17b01867ae1fe43bbe31b56f6ab62eee"
EVIDENCE = {
    "standard": "1d118dca62adc5449e8acd26040506c5b5108fc1949c9c5c2f1f8ec7e64e8587",
    "google": "de33a0a4b64244f7cda988a4426c22540bc61e413edbefdfa859a92086f4a171",
}


def grader_files(old_setup):
    """Retain only the two pinned cross-platform graders and their guides."""
    data = classroom.read(old_setup, PREVIOUS, 128)
    with ZipFile(BytesIO(data)) as kit:
        raw = kit.read(previous.SERVER)
    if sha256(raw).hexdigest() != previous.CHECKS[previous.SERVER]:
        raise ValueError("이전 채점기 원본을 확인하세요.")
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / previous.SERVER
        path.write_bytes(raw)
        return classroom.graders(path, previous.CHECKS[previous.SERVER])


def guides():
    documents = HERE.parent / "docs/operations"
    guide = (documents / "python-r1049-19.md").read_text()
    steps = (documents / "python-offline-r1049-19.md").read_bytes()
    start = guide.index("## 4. 같은 서버의 R10.49.18")
    if ("web-vendor-r10.49.18-r10.49.19" not in guide[start:] or
            "## 6. 검수 후" not in guide[start:] or NAME not in guide):
        raise ValueError("설치 버전과 갱신 안내를 확인하세요.")
    change = ("# R10.49.18에서 같은 판의 R10.49.19로 갱신\n\n"
              "먼저 server/INSTALL.md 1단계를 완료하세요. 새 터미널에서는 다시 1단계부터 시작합니다. "
              "오프라인 환경에서는 같은 셸에서 OFFLINE.md의 의존성 활성화도 마치세요. "
              "신규 설치, 관리자 초기화, 다른 판으로 변경을 진행하지 마세요. "
              "실패 복구와 완료 후 복귀는 다릅니다. 전환이 완료되면 구판으로 되돌릴 수 없습니다.\n\n")
    return {"README.md": guide.encode(), "UPDATE.md": (change + guide[start:]).encode(), "OFFLINE.md": steps}


def server(run, operations):
    files = {**guides(), "prepare.py": (HERE / "prepare_python_feedback_update.py").read_bytes(),
             "prepare_offline_classroom.py": (HERE / "prepare_offline_classroom.py").read_bytes()}
    for edition in ("standard", "google"):
        folder = run / edition
        archive = folder / offline.KIT
        if update.WEB_VENDOR[edition] != offline.WEB_RELEASES[RELEASE + "-" + edition].kit:
            raise ValueError("갱신 대상과 신규 설치본의 지문이 다릅니다.")
        files.update(classroom.reviewed_class(folder, edition, release=RELEASE, records=EVIDENCE))
        for target in ("ubuntu-amd64", "macos-arm64"):
            key = f"{edition}/{target}.zip"
            bundle = operations / "offline" / key
            if sha256(offline.local(bundle, 128 << 20)).hexdigest() != previous.OFFLINE[key]:
                raise ValueError(f"의존성 ZIP이 서로 다른 판 또는 장비용입니다. {key}")
            files["inventory/" + key] = inventory.build(bundle, HERE / "deploy/web_vendor", kit=archive)
    return {**files, **grader_files(operations / "Autograde-Python-Setup-R10.49.18.zip")}


def build(run, operations, output, *, check=False):
    output = Path(os.path.abspath(output))
    if output.name != NAME or output.resolve() != output or not output.parent.is_dir():
        raise ValueError("새 기관 ZIP의 이름과 실제 경로를 확인하세요.")
    if not check and os.path.lexists(output):
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as scratch:
        path = Path(scratch) / NAME
        classroom.pack(path, server(run, operations))
        path.chmod(0o600)
        fingerprint = sha256(path.read_bytes()).hexdigest()
        if check:
            classroom.read(output, fingerprint, 128)
        else:
            os.link(path, output)
    return fingerprint


def source_folder(value):
    # Keep ordinary relative paths (including ../output) usable without
    # hiding a linked input directory from offline.local's path checks.
    folder = Path(os.path.abspath(value))
    if not folder.is_dir() or folder.resolve() != folder or Path(value).resolve() != folder:
        raise argparse.ArgumentTypeError("연결 경로를 제외한 실제 원본 폴더를 지정하세요.")
    return folder


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run", required=True, type=source_folder)
    parser.add_argument("--operations", required=True, type=source_folder)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args()
    print(build(args.run, args.operations, args.check or args.output, check=bool(args.check)), NAME)
