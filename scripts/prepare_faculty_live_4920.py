"""Prepare the standard R10.49.20 Mac demonstration offline without starting a class.

Use the reviewed standard kit directory, R10.49.19 delivery for unchanged offline
dependencies and teacher material, and the separate student ZIP with save protection.
The resulting .command is local to this Mac. Run its --check separately on a free host.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import prepare_faculty_live_4918 as live
finally:
    sys.path.pop(0)

KIT = "3bbe50ae66729bd025235a2f9073c281d0eae70861f7d52910ea478791abc385"
RUNNER = "829504ad962cd64acb64fa23ce77a667990816d3521c180251cc2860684d4076"
CHECKER = "e09d49a1be340be882b8d545511508dbb435dbd553bbbb0d3f275713c90e3ca2"
STUDENT = "89e7bb21ea803563cc16871354993bf3a27b6358227eae07a727e212519e75f4"


def verified_inputs(standard, delivery, student):
    def verified(folder, name, expected):
        try:
            return live.setup.verified(folder, name, expected)
        except ValueError as exc:
            raise ValueError(f"시연에 필요한 원본 파일과 검증값을 확인하세요. {name}") from exc

    kit = verified(standard, "Autograde-Institution-Python.tar.gz", KIT)
    runner = verified(standard, "Web-Class.pyz", RUNNER)
    teacher = "faculty/" + live.host.TEACHER
    offline = "operations/offline/" + live.OFFLINE
    files = {
        teacher: verified(delivery, teacher, live.PINS[teacher]),
        "student/" + live.host.STUDENT: verified(student.parent, student.name, STUDENT),
    }
    verified(delivery, offline, live.setup.OFFLINE[live.OFFLINE])
    with ZipFile(BytesIO(runner)) as archive:
        checker = archive.read("check-python-institution.pyz")
    if sha256(checker).hexdigest() != CHECKER:
        raise ValueError("표준판 수업 점검기 구성이 다릅니다.")
    with ZipFile(BytesIO(checker)) as archive:
        files.update({name: archive.read(name) for name in live.QA})
        lock = archive.read("qa-requirements.txt")
    return (kit, lock), files, delivery / offline


def prepare(standard, delivery, student, output):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 사용자 계정과 Python 3.12가 필요합니다.")
    if (os.path.lexists(output) or not output.parent.is_dir() or output.resolve() != output
            or any(output.is_relative_to(folder) for folder in (standard, delivery))):
        raise ValueError("원본 밖에 아직 없는 시연 폴더를 지정하세요.")
    launch = live.launcher()
    subprocess.run([sys.executable, "-IB", "-c", "import playwright.sync_api, cryptography, python_multipart"],
                   check=True, timeout=20)
    print("1/3 · 표준판 서버와 학생·교수자용 자료를 확인합니다.", flush=True)
    kit, files, bundle = verified_inputs(standard, delivery, student)
    with TemporaryDirectory(dir=output.parent, prefix=".live-4920-") as work:
        lesson = Path(work).resolve() / "lesson"
        runtime = lesson / ".live"
        lesson.mkdir(mode=0o700)
        runtime.mkdir(mode=0o700)
        root, additions = live.unpack(runtime, kit[0], files)
        print("2/3 · 오프라인으로 포털을 빌드합니다.", flush=True)
        vendor = root / "scripts/deploy/web_vendor"
        if vendor.resolve() != vendor or not vendor.is_dir():
            raise ValueError("설치본의 웹 구성 요소를 확인하세요.")
        live.build_lesson(root, kit, bundle, additions, vendor)
        live.record_inputs(runtime, root, additions)
        start = lesson / live.BOOT
        start.write_text(launch, encoding="utf-8")
        start.chmod(0o700)
        print("3/3 · 시작 파일과 설치 원본을 대조합니다.", flush=True)
        subprocess.run(["/bin/bash", "-n", start], check=True, timeout=10)
        subprocess.run(["/usr/bin/shasum", "-a", "256", "--status", "--check", "preview-inputs.sha256"],
                       cwd=runtime, check=True, timeout=60)
        if os.path.lexists(output):
            raise ValueError("설치 중 같은 이름의 폴더가 생성되었습니다.")
        lesson.rename(output)
    print("오프라인 설치 완료 · 수업 실행 점검은 별도로 진행하세요.", output / live.BOOT)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("standard", "delivery", "student", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.standard.resolve(strict=True), args.delivery.resolve(strict=True),
                Path(os.path.abspath(args.student)), Path(os.path.abspath(args.output)))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"시연 설치 중단 · {exc}") from None
