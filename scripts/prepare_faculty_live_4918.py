"""Install a Mac faculty lesson from an R10.49.18 or R10.49.19 standard/offline delivery."""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
from tarfile import open as open_tar
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import institution_setup as setup
import prepare_faculty_live as host
import prepare_offline_classroom as offline
sys.path.pop(0)

RELEASE = "R10.49.18"
SETUP = f"operations/Autograde-Python-Setup-{RELEASE}.zip"
VENDOR_RELEASE = "R10.49.19"
VENDOR_SETUP = f"operations/Autograde-Python-Setup-{VENDOR_RELEASE}.zip"
VENDOR_PIN = "4deab7cd2d53f471616a2652fea6b0f3c20e7b05889a404cbc3b666270c57763"
VENDOR_SERVER = f"Autograde-Python-Institution-{VENDOR_RELEASE}.zip"
VENDOR_SERVER_PIN = "25cbeaec2074ee8781d4ede9c932d82ab0338614d114555fce3dedbfe626c4a0"
VENDOR_TOOL_PIN = "a0179049aad8ac9f2e77a4ef0f883e83277cd675ac62d65982102e6ad416392d"
OFFLINE = "standard/macos-arm64.zip"
PINS = {
    SETUP: "481dcb9f8a09e9021250d4d7a32088ee17b01867ae1fe43bbe31b56f6ab62eee",
    f"faculty/{host.TEACHER}": "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a",
    f"student/{host.STUDENT}": "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693",
}
BOOT = "피드백 수업 시작.command"
SOURCE = Path("Autograde-Institution-Python/source")
QA = ("scripts/demo_python_class.py", "tests/isolated/classroom_https.py")


def verified_delivery(delivery):
    """Refuse mixed releases, links and replacements before interpreting any archive."""
    if setup.RELEASE != RELEASE:
        raise ValueError("R10.49.18 설치기 버전을 확인하세요.")
    current = os.path.lexists(delivery / VENDOR_SETUP)
    if current and os.path.lexists(delivery / SETUP):
        raise ValueError("설치판 두 개가 섞여 있습니다. 시연할 버전만 한 폴더에 준비하세요.")
    version = VENDOR_RELEASE if current else RELEASE
    outer_name, outer_pin = (VENDOR_SETUP, VENDOR_PIN) if current else (SETUP, PINS[SETUP])
    server_name, server_pin = ((VENDOR_SERVER, VENDOR_SERVER_PIN) if current
                               else (setup.SERVER, setup.CHECKS[setup.SERVER]))
    bundle = "operations/offline/" + OFFLINE
    setup.verified(delivery, bundle, setup.OFFLINE[OFFLINE])
    files = {name: setup.verified(delivery, name, pin) for name, pin in PINS.items() if name != SETUP}
    with ZipFile(BytesIO(setup.verified(delivery, outer_name, outer_pin))) as outer:
        server = outer.read(server_name)
    if sha256(server).hexdigest() != server_pin:
        raise ValueError("기관 설치 원본이 다릅니다.")
    with ZipFile(BytesIO(server)) as archive:
        kit = archive.read("standard/Autograde-Institution-Python.tar.gz")
        runner = archive.read("standard/Web-Class.pyz")
    release = offline.WEB_RELEASES[version + "-standard"]
    if sha256(kit).hexdigest() != release.kit or sha256(runner).hexdigest() != release.wrapper:
        raise ValueError("표준판 서버와 수업 점검기 버전을 확인하세요.")
    with ZipFile(BytesIO(runner)) as source:
        qa = source.read("check-python-institution.pyz")
    if sha256(qa).hexdigest() != release.checker:
        raise ValueError("수업용 검증 모듈이 다릅니다.")
    with ZipFile(BytesIO(qa)) as archive:
        files.update({name: archive.read(name) for name in QA})
        test_lock = archive.read("qa-requirements.txt")
    return (kit, test_lock), files, delivery / bundle


def unpack(runtime, kit, files):
    """Keep all released source, wheel and manifest bytes intact. Add only the local trial helpers."""
    with open_tar(fileobj=BytesIO(kit), mode="r:gz") as archive:
        archive.extractall(runtime, filter="data")
    root = runtime / SOURCE
    additions = {root / name: files[name] for name in QA}
    for name in ("faculty_live.py", "faculty_feedback_live.py", "faculty_review.py",
                 "faculty_tryout/feedback-desk.html"):
        dest = runtime / ("live-desk.html" if name.endswith(".html") else name)
        additions[dest] = (HERE / name).read_bytes()
    assets = runtime / "수업 자료"
    additions[assets / host.TEACHER] = files["faculty/" + host.TEACHER]
    additions[assets / "학생용" / host.STUDENT] = files["student/" + host.STUDENT]
    for name, sample in (("1-60.py", "partial.py"), ("2-100.py", "solution.py")):
        additions[assets / name] = (root / "src/autograde/workshops/python_bicycle/instructor" / sample).read_bytes()
    for path, data in additions.items():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("xb") as stream:
            stream.write(data)
    return root, additions


def record_inputs(runtime, root, additions):
    manifest = root / ".autograde-source-manifest.json"
    pins = {root / name: pin for name, pin in json.loads(manifest.read_bytes()).items()}
    pins[manifest] = sha256(manifest.read_bytes()).hexdigest()
    pins.update({path: sha256(data).hexdigest() for path, data in additions.items()})
    lines = []
    for path, pin in sorted(pins.items()):
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError(f"설치 중 원본이 변경되었습니다. {path.name}")
        lines.append(f"{pin}  {path.relative_to(runtime)}\n")
    (runtime / "preview-inputs.sha256").write_text("".join(lines), encoding="utf-8")


def _location(path):
    """Leave no developer account name in the launcher, including when tool paths contain spaces."""
    if not path.is_absolute() or any(ch in str(path) for ch in ":\r\n"):
        raise ValueError("도구 경로에 콜론이나 줄 바꿈을 사용할 수 없습니다.")
    if path.is_relative_to(Path.home()):
        return '"$HOME"/' + shlex.quote(str(path.relative_to(Path.home())))
    return shlex.quote(str(path))


def launcher():
    bins = []
    for tool in ("node", "nginx", "docker", "git"):
        path = shutil.which(tool)
        if not path:
            raise ValueError(f"{tool} 설치 위치를 확인하세요.")
        bins.append(_location(Path(path).parent))
    env_path = ":".join(dict.fromkeys([*bins, "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    return f"""#!/bin/bash
set -eu
umask 077
unset CDPATH PYTHONPATH PYTHONHOME NODE_OPTIONS NODE_PATH
cd -P "$(/usr/bin/dirname "$0")/.live"
export PATH={env_path} NEXT_TELEMETRY_DISABLED=1
if ! /usr/bin/shasum -a 256 --status --check preview-inputs.sha256; then
    echo '시연 파일이 누락되었거나 변경되었습니다. 새 폴더에 다시 설치하세요.' >&2
    exit 1
fi
exec {_location(Path(sys.executable))} -IB faculty_feedback_live.py "$@"
"""


def check_candidate(web, candidate, action):
    tool = web.parent / "scripts/next_semver_rebuild.py"
    if candidate != web.parent / "scripts/deploy/web_vendor":
        tool = HERE / "next_semver_rebuild.py"
    elif tool.is_symlink() or sha256(tool.read_bytes()).hexdigest() != VENDOR_TOOL_PIN:
        raise ValueError("시연용 웹 구성 요소 검증 도구가 다릅니다.")
    command = [sys.executable, "-ISB", tool, action,
               "--web", web, "--candidate", candidate]
    result = subprocess.run(command, check=True, stdout=subprocess.PIPE, timeout=60)
    receipt = json.loads(result.stdout)
    if receipt.get("ok") is not True or receipt.get("action") != action or receipt.get("production_approved") is not False:
        raise ValueError("시연용 웹 구성 요소 검증에 실패했습니다.")
    return result.stdout


def build_lesson(root, kit, bundle, additions, candidate):
    vendor = root / "scripts/deploy/web_vendor"
    if sha256(kit[0]).hexdigest() == offline.WEB_RELEASES[VENDOR_RELEASE + "-standard"].kit:
        if candidate is not None:
            raise ValueError("R10.49.19는 내장된 웹 구성 요소만 사용할 수 있습니다.")
        if not vendor.is_dir() or vendor.resolve() != vendor:
            raise ValueError("설치 원본에서 웹 구성 요소를 확인할 수 없습니다.")
        candidate = vendor
    if candidate is None:
        host.web_build(root, kit, bundle)
        return
    web = root / "web"
    def record(action):
        data = check_candidate(web, candidate, action)
        path = root.parent.parent / f"semver-{action}.json"
        with path.open("xb") as file:
            file.write(data)
        additions[path] = data

    host.web_build(root, kit, bundle, after_install=lambda _: record("apply"))
    record("verify")
    for name in ("index.js", "package.json", "LICENSE"):
        path = web / "node_modules/next/dist/compiled/semver" / name
        additions[path] = path.read_bytes()


def prepare(delivery, target, *, candidate=None):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 사용자 계정과 Python 3.12가 필요합니다.")
    if not target.parent.is_dir() or os.path.lexists(target) or target.resolve().is_relative_to(delivery):
        raise ValueError("원본 배포 폴더 밖에 아직 없는 설치 폴더 이름을 지정하세요.")
    launch = launcher()
    subprocess.run([sys.executable, "-IB", "-c", "import playwright.sync_api, cryptography, python_multipart"], check=True)
    print("1/3 · 표준판 서버와 실습 자료를 확인합니다.", flush=True)
    kit, files, bundle = verified_delivery(delivery)
    with TemporaryDirectory(dir=target.parent, prefix=".live-4918-") as work:
        lesson = Path(work).resolve() / "lesson"
        runtime = lesson / ".live"
        lesson.mkdir(mode=0o700)
        runtime.mkdir(mode=0o700)
        root, additions = unpack(runtime, kit[0], files)
        print("2/3 · 인터넷 연결 없이 학생·교수자 포털을 빌드합니다.", flush=True)
        build_lesson(root, kit, bundle, additions, candidate)
        record_inputs(runtime, root, additions)
        start = lesson / BOOT
        start.write_text(launch, encoding="utf-8")
        start.chmod(0o700)
        print("3/3 · 로컬 채점기와 교수자·학생 세 명의 화면을 점검합니다.", flush=True)
        host.check_start(start)
        if os.path.lexists(target):
            raise ValueError("설치 중 같은 이름의 폴더가 생성되었습니다. 다른 경로를 선택하세요.")
        lesson.rename(target)
    print("수업 시작 파일 ·", target / BOOT)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, help="격리된 시험용 Next.js 내장 semver 교체 후보 폴더")
    args = parser.parse_args()
    try:
        prepare(args.delivery.resolve(), args.output.absolute(), candidate=args.candidate)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"시연 설치 중단 · {exc}") from None
