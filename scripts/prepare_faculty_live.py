"""Prepare a host-local Mac rehearsal from the reviewed R10.49.14 delivery. No school data."""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import shlex
import shutil
import signal
import subprocess
import sys
from tarfile import open as open_tar
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SERVER = "f9c5bbdf85e75cc0fe49191e82df46e52339a850b68ca85baac229a31451537d"
FACULTY = "262839e3ac85903f3c7bfbbd78cdd98297697c3f6aab237a7aa2c6cead966e90"
STANDARD = "d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf"
OFFLINE = "macos-arm64"
STUDENT = "Autograde-Student-Bicycle.zip"
TEACHER = "Autograde-Instructor-Bicycle.zip"
BOOT = "수업 시작.command"


def checked(path, expected, limit):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
        raise ValueError(f"원본 파일을 확인하세요. {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or sha256(raw).hexdigest() != expected:
        raise ValueError(f"검증값이 다른 파일입니다. {path.name}")
    return raw


def unpack(delivery, target):
    """Pin the transport before reading any paths or executing any bundled code."""
    carrier = checked(delivery / "operations/Autograde-Python-Institution-R10.49.14.zip", SERVER, 120 << 20)
    teacher = checked(delivery / "Autograde-Python-R10.49.14-Instructor-Only.zip", FACULTY, 45 << 20)
    with ZipFile(BytesIO(carrier)) as outer:
        kit = outer.read("standard/Autograde-Institution-Python.tar.gz")
        if sha256(kit).hexdigest() != STANDARD:
            raise ValueError("표준판 검증에 실패했습니다.")
        with ZipFile(BytesIO(outer.read("standard/Web-Class.pyz"))) as runner:
            qa = runner.read("check-python-institution.pyz")
    with open_tar(fileobj=BytesIO(kit), mode="r:gz") as archive:
        archive.extractall(target, filter="data")
    root = target / "Autograde-Institution-Python/source"
    with ZipFile(BytesIO(qa)) as source:
        test_lock = source.read("qa-requirements.txt")
        for name in ("scripts/demo_python_class.py", "tests/isolated/classroom_https.py"):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.read(name))
    assets = target / "수업 자료"
    (assets / "학생용").mkdir(parents=True)
    with ZipFile(BytesIO(teacher)) as archive:
        (assets / TEACHER).write_bytes(archive.read("instructor-only/" + TEACHER))
        (assets / "학생용" / STUDENT).write_bytes(archive.read("student/" + STUDENT))
    for name, sample in (("1-60.py", "partial.py"), ("2-100.py", "solution.py")):
        shutil.copyfile(root / "src/autograde/workshops/python_bicycle/instructor" / sample, assets / name)
    return root, (kit, test_lock)


def web_build(root, kit, offline_path, *, after_install=None):
    with TemporaryDirectory(prefix="autograde-web-") as scratch:
        cache = Path(scratch).resolve()
        env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
        env.update(NEXT_TELEMETRY_DISABLED="1", npm_config_userconfig=os.devnull,
                   npm_config_audit="false", npm_config_fund="false", npm_config_update_notifier="false")
        if offline_path:
            sys.path.insert(0, str(HERE))
            try:
                import prepare_offline_classroom as offline
            finally:
                sys.path.pop(0)
            try:
                locks = offline._server_locks(kit[0])
                locks["qa-requirements.txt"] = kit[1]
                result = offline.verify(locks, offline_path, cache)
            except offline.Stop as exc:
                raise ValueError(str(exc)) from exc
            if result["target"] != OFFLINE:
                raise ValueError("표준판 macos-arm64.zip이 필요합니다.")
            env.update(offline.exports(cache))
        subprocess.run(["npm", "ci", "--ignore-scripts"], cwd=root / "web", check=True, timeout=420, env=env)
        if after_install:
            after_install(root / "web")
        subprocess.run(["npm", "run", "build"], cwd=root / "web", check=True, timeout=420, env=env)
        build = root / "web/.next"
        if not (build / "BUILD_ID").is_file():
            raise ValueError("Next.js 빌드가 완료되지 않았습니다.")
        if (build / "cache").is_dir():
            shutil.rmtree(build / "cache")


def launcher():
    bins = []
    for tool in ("node", "nginx", "docker", "git"):
        command = shutil.which(tool)
        if not command or not Path(command).is_absolute():
            raise ValueError(f"{tool}의 설치 위치를 확인하세요.")
        bins.append(str(Path(command).parent))
    env_path = ":".join(dict.fromkeys([*bins, "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    return f"""#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
unset PYTHONPATH PYTHONHOME NODE_OPTIONS NODE_PATH
export PATH={shlex.quote(env_path)} NEXT_TELEMETRY_DISABLED=1
exec {shlex.quote(sys.executable)} -IB .live/faculty_live.py "$@"
"""


def check_start(start):
    """Let the child close Chrome, HTTPS listeners and temp storage on interruption."""
    with subprocess.Popen([str(start), "--check"], cwd=start.parent, start_new_session=True) as proc:
        try:
            status = proc.wait(timeout=120)
            if status:
                raise ValueError("시연 시작 점검에 실패했습니다. 위 안내를 확인하세요.")
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            raise


def prepare(delivery, destination, offline_path):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac에서 Python 3.12를 일반 사용자로 실행하세요.")
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("기존 설치와 다른 새 폴더를 지정하세요.")
    if destination.resolve().is_relative_to(delivery.resolve()):
        raise ValueError("원본 배포 폴더 밖에 시연을 설치하세요.")
    launch = launcher()
    subprocess.run([sys.executable, "-IB", "-c", "import playwright.sync_api, cryptography, python_multipart"], check=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".trial-") as temp:
        target = Path(temp).resolve() / "lesson"
        target.mkdir(mode=0o700)
        runtime = target / ".live"
        runtime.mkdir(mode=0o700)
        root, kit = unpack(delivery, runtime)
        web_build(root, kit, offline_path)
        for name in ("faculty_live.py", "faculty_tryout/live-desk.html"):
            shutil.copyfile(HERE / name, runtime / Path(name).name)
        start = target / BOOT
        start.write_text(launch, encoding="utf-8")
        start.chmod(0o700)
        check_start(start)
        if destination.exists() or destination.is_symlink():
            raise ValueError("설치 경로가 이미 사용 중입니다.")
        target.rename(destination)
    print(f"수업 시작 파일 · {destination / BOOT}")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline", type=Path, help="표준판 macos-arm64.zip을 사용해 npm을 오프라인으로 준비")
    args = parser.parse_args()
    try:
        prepare(args.delivery.resolve(), args.output.absolute(), args.offline)
    except (ValueError, OSError, subprocess.SubprocessError) as issue:
        raise SystemExit(f"설치 중단 · {issue}") from None
