"""Build a private, source-based Apple Silicon rehearsal, never a production delivery."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
try:
    import build_python_acceptance as checks
    import build_python_institution as server
    import prepare_faculty_live_4918 as live
finally:
    sys.path.remove(str(HERE))

DEMO_SHA = "25d92c88f76d3d0f28a83dc750eecd2f9dfd19ee48fae5e033516967b182d23a"
BOOT = "Python 수업 시작.command"


def prepare(delivery, offline, target):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("일반 사용자 계정의 Apple Silicon Mac과 Python 3.12가 필요합니다.")
    if not target.parent.is_dir() or os.path.lexists(target):
        raise ValueError("설치 대상의 상위 폴더와 새 폴더 이름을 확인하세요.")
    launcher = live.launcher()
    live.setup.verified(offline.parent, offline.name, live.setup.OFFLINE[live.OFFLINE])
    raw = live.setup.verified(delivery, "Autograde-Python-Demo.zip", DEMO_SHA)
    with ZipFile(BytesIO(raw)) as source:
        lab = source.read("field/Autograde-Python-Lab.zip")
        materials = {"faculty/" + live.host.TEACHER: source.read("faculty/Instructor.zip"),
                     "student/" + live.host.STUDENT: source.read("faculty/student/Autograde-Bicycle.zip")}
        author = source.read("faculty/MAKE-LESSON.html")
    materials.update({name: (REPO / name).read_bytes() for name in live.QA})
    with TemporaryDirectory(dir=target.parent, prefix=".python-live-") as temp:
        work = Path(temp).resolve()
        lesson = work / "lesson"
        runtime = lesson / ".live"
        runtime.mkdir(mode=0o700, parents=True)
        print("1/3 · 현재 소스에서 시연 전용 포털과 채점기를 준비합니다.", flush=True)
        archive = work / "portal.tar.gz"
        (work / "lab.zip").write_bytes(lab)
        receipt = server.build(archive, trial=True, python_lab=work / "lab.zip")
        kit = archive.read_bytes()
        if not receipt["trial"] or receipt["production_approved"] or sha256(kit).hexdigest() != receipt["sha256"]:
            raise ValueError("시연용 서버 검증에 실패했습니다.")
        root, additions = live.unpack(runtime, kit, materials)
        editor = runtime / "수업 자료" / "MAKE-LESSON.html"
        with editor.open("xb") as out:
            out.write(author)
        additions[editor] = author
        print("2/3 · 오프라인 의존성으로 수업 포털을 빌드합니다.", flush=True)
        requirements = checks._requirements((REPO / "uv.lock").read_bytes())
        live.build_lesson(root, (kit, requirements), offline, additions, root / "scripts/deploy/web_vendor")
        live.record_inputs(runtime, root, additions)
        command = lesson / BOOT
        command.write_text(launcher, encoding="utf-8")
        command.chmod(0o700)
        print("3/3 · Chrome과 실제 채점기로 교수자와 세 학생을 확인합니다.", flush=True)
        live.host.check_start(command)
        if os.path.lexists(target):
            raise ValueError("설치 도중 같은 이름의 폴더가 생겼습니다.")
        lesson.rename(target)
    print("시연용 실행 파일 ·", target / BOOT)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("delivery", "offline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    prepare(args.delivery.absolute(), args.offline.absolute(), args.output.absolute())
