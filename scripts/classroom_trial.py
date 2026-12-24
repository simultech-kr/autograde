"""Run the installed synthetic classroom from its verified handoff."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile


KIT = "Autograde-Institution-Python.tar.gz"
# Original standalone R9.5 pins. The packaged launcher binds its own reviewed
# release in __main__.py before calling main() (see build_classroom_trial.py).
RELEASE = "R9.5"
KIT_SHA = "f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1"
IMAGES = {
    "arm64": "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
    "amd64": "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
}
GRADERS = {
    "arm64": "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    "amd64": "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
}
RUNNER = "Autograde-Check.pyz"
RUNNER_SHA = "caf965b2402919bca30b9c02e7040987b171da699e2e93791b18660536e79173"


class Stop(Exception):
    pass


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stage_package(tool, stage, arch):
    """Use fixed, separately verified files only. Never execute directly from the input directory."""
    for member, destination, expected in (
        (KIT, KIT, KIT_SHA),
        (f"Autograde-Python-Grader-linux-{arch}.pyz", "grader.pyz", GRADERS[arch]),
        (RUNNER, RUNNER, RUNNER_SHA),
    ):
        source = tool.with_name(member)
        if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size < 64 << 20:
            raise Stop(f"원본 {member} 파일을 시험 도구와 같은 폴더에 두세요.")
        copy = stage / destination
        shutil.copyfile(source, copy)
        if digest(copy) != expected:
            raise Stop(f"{member}의 SHA-256이 다릅니다. 원본을 확인하세요.")
    with zipfile.ZipFile(tool) as archive:
        (stage / "render_python_capacity.py").write_bytes(archive.read("render_python_capacity.py"))
    with zipfile.ZipFile(stage / RUNNER) as archive:
        (stage / "check_python_institution.py").write_bytes(archive.read("__main__.py"))


def local_environment():
    if sys.platform not in ("darwin", "linux") or os.geteuid() == 0:
        raise Stop("전용 Mac 또는 Ubuntu 시험 장비의 일반 사용자로 실행하세요.")
    if sys.platform == "linux" and not re.fullmatch(
            r"Ubuntu 24\.04(?:\.\d{1,2})? LTS", platform.freedesktop_os_release().get("PRETTY_NAME", "")):
        raise Stop("Linux 시험 장비는 Ubuntu 24.04 LTS를 사용하세요.")
    missing = [s for s in ("node", "npm", "git", "nginx", "openssl", "docker") if not shutil.which(s)]
    if missing:
        raise Stop("설치가 필요합니다 · " + ", ".join(missing))
    for port in (18080, 18081, 18082):
        try:
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", port))
        except OSError:
            raise Stop(f"내부 포트 {port}을 사용할 수 없습니다. 운영 서버를 중단하지 말고 별도 시험 장비를 사용하세요.") from None
    env = os.environ.copy()
    endpoint = env.get("DOCKER_HOST") if not env.pop("DOCKER_CONTEXT", None) else None
    if not endpoint:
        try:
            endpoint = subprocess.check_output(["docker", "context", "inspect", "--format",
                                                 "{{.Endpoints.docker.Host}}"],
                                                stderr=subprocess.DEVNULL, timeout=15, text=True).strip()
        except (OSError, subprocess.SubprocessError):
            raise Stop("로컬 Docker 실행 상태와 사용 권한을 확인하세요.") from None
    if (not endpoint.startswith("unix:///") or not endpoint[8:].strip("/")
            or not endpoint.isprintable() or any(c in endpoint for c in "?#")):
        raise Stop("로컬 Docker Unix 소켓만 지원합니다. 원격 Docker 설정은 변경하지 않았습니다.")
    env["DOCKER_HOST"] = endpoint
    return env


def check_tools(output, env):
    """Fail before requesting any persistent Docker changes."""
    try:
        version = subprocess.check_output(
            ["node", "--version"], env=env, stderr=subprocess.DEVNULL, timeout=10, text=True).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise Stop("Node.js 버전을 확인하지 못했습니다. node --version을 확인하세요.") from None
    stable = re.fullmatch(r"v(0|[1-9][0-9]{0,6})\.(0|[1-9][0-9]{0,6})\.(0|[1-9][0-9]{0,6})", version)
    node = tuple(map(int, stable.groups())) if stable else ()
    if not ((24, 15, 0) <= node < (25, 0, 0) or (26, 0, 0) <= node < (27, 0, 0)):
        raise Stop("Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전을 사용하세요.")
    if any(importlib.util.find_spec(name) is None for name in ("venv", "ensurepip")):
        raise Stop("Python 3.12의 venv와 ensurepip가 필요합니다. Ubuntu에서는 python3.12-venv를 확인하세요.")
    try:
        parent = output.parent if output is not None else Path.cwd()
        with tempfile.TemporaryDirectory(prefix=".autograde-write-", dir=parent) as probe:
            (Path(probe) / "check").write_bytes(b"1")
    except OSError:
        raise Stop("결과 폴더를 만들 수 없습니다. 저장 공간과 상위 폴더의 쓰기 권한을 확인하세요.") from None


def prepare(stage, arch, install, env):
    step = "--install" if install else "--check"
    completed = subprocess.run([sys.executable, "-ISB", stage / "grader.pyz", step, "--json"],
                               env=env, capture_output=True, timeout=420)
    data = json.loads(completed.stdout)
    if not isinstance(data, dict):
        raise Stop("채점 도구 응답 형식을 확인하세요.")
    if completed.returncode != 0 or data.get("ok") is not True:
        if data.get("error") == "missing":
            raise Stop("채점 이미지가 없습니다. 이 장비에 등록할 때만 --install-grader를 추가하세요.")
        hints = {"store": "첫 설치에는 Docker의 containerd 이미지 저장소가 필요합니다.",
                 "platform": "이 장비와 로컬 Docker의 CPU 종류가 일치하는지 확인하세요.",
                 "identity": "같은 이름의 다른 이미지가 있습니다. 기존 이미지를 보존하고 출처를 확인하세요.",
                 "probe": "격리 실행을 확인하지 못했습니다. Docker 자원과 실행 권한을 확인하세요."}
        raise Stop(hints.get(str(data.get("error")), "채점 이미지와 Docker를 확인하세요."))
    pin = IMAGES[arch]
    expected = "docker.io/library/autograde-kit-python-312-" + pin[:16] + "@sha256:" + pin
    if (data.get("production_approved") is not False or not install and data.get("status") != "reused"
            or data.get("arch") != arch or data.get("runner_image") != expected
            or data.get("probe") != "ok" or data.get("status") not in ("installed", "reused")):
        raise Stop("Python 채점 이미지와 실행 시험 결과를 확인하세요.")
    return expected


def run(args, tool):
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}.get(
        platform.machine().lower())
    if not arch or sys.version_info[:2] != (3, 12) or not __debug__:
        raise Stop("ARM64 또는 x86-64 장비에서 최적화 옵션 없이 Python 3.12로 실행하세요.")
    if args.output is not None and (os.path.lexists(args.output) or not args.output.parent.is_dir()):
        raise Stop("--output은 기존 폴더 아래에 만들 새 폴더 경로여야 합니다. 기존 결과는 덮어쓰지 않습니다.")
    with tempfile.TemporaryDirectory(prefix="ag-trial-") as name:
        stage = Path(name).resolve()
        stage_package(tool, stage, arch)
        print(f"1/3  {RELEASE} 설치 파일 확인 · {arch}", flush=True)
        if args.verify_only:
            subprocess.run([sys.executable, "-ISB", stage / "grader.pyz", "--verify-only"], check=True)
            return
        env = local_environment()
        check_tools(args.output, env)
        image = prepare(stage, arch, args.install_grader, env)
        if args.output is None:
            out = Path(tempfile.mkdtemp(prefix="Autograde-Trial-", dir=Path.cwd()))
        else:
            out = args.output.absolute()
            out.mkdir(mode=0o700)
        print(f"결과 폴더 · {out}", flush=True)
        print(f"2/3  격리 채점 확인 · 모의 학생 {args.class_size}명으로 진행합니다.", flush=True)
        report = out / "class.json"
        command = [sys.executable, "-IB", stage / RUNNER, "--kit", stage / KIT, "--sha256", KIT_SHA,
                   "--image", image, "--class-size", str(args.class_size), "--report", report]
        if subprocess.run(command, env=env).returncode:
            raise Stop("시험이 끝나지 않았습니다. 위 안내와 생성된 경우 class.json의 failed_stage를 확인하세요.")
        if report.is_symlink() or not report.is_file() or report.stat().st_size > 32768:
            raise Stop("시험 기록 파일을 확인하세요.")
        result = json.loads(report.read_bytes())
        if (result["image_sha256"] != IMAGES[arch]
                or result["runs"][0]["capacity"]["students"] != args.class_size):
            raise Stop("시험 기록과 지정한 학생 수 또는 채점 이미지가 일치하지 않습니다.")
        render = runpy.run_path(str(stage / "render_python_capacity.py"))["build"]
        render(report, out / "class.html", KIT_SHA, digest(stage / RUNNER))
        print(f"3/3  결과 확인 · {out / 'class.html'}")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=(
        "전용 시험 장비에서 Python 모의 수업을 실행합니다. 운영 서버에서 실행하지 마세요."))
    parser.add_argument("--class-size", type=int, default=40, metavar="20..60", help="동시 수강 인원. 기본 40명")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--install-grader", action="store_true", help="로컬 Docker에 승인된 채점 이미지가 없으면 등록")
    modes.add_argument("--verify-only", action="store_true", help="설치 파일만 검사. Docker, 서버, 네트워크 사용 없음")
    parser.add_argument("--output", type=Path, help="새 결과 폴더. 기본은 현재 위치에 자동 생성")
    args = parser.parse_args()
    if not 20 <= args.class_size <= 60:
        parser.error("동시 수강 인원은 20명부터 60명까지입니다.")
    os.umask(0o077)
    try:
        run(args, Path(sys.argv[0]).resolve())
    except Stop as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError, RecursionError,
            subprocess.SubprocessError, zipfile.BadZipFile):
        print("원본 패키지, Docker 상태와 파일 저장 권한을 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
