"""Entry point of a self-contained Python-only grading engine handoff."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


# Filled by build_python_runtime.py. The receiver must first compare the
# digest of the entire pyz via an independent trusted channel.
EXPECTED = None
ARCH = None
MANIFEST = None
TAR = "python.tar"
NATIVE = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
PROBE = ("import sys; assert sys.version_info[:3] == (3,12,14); "
         "assert sys.stdin.readline().strip() == '41'; "
         "print('python-3.12.14', ((41-30+9)//10)*500)")


class Failure(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법을 확인하세요. --verify-only, --check, --install 중 하나를 지정하세요.\n")


def verify(package, destination=None):
    """Check all packaged files and only stage one pinned image, never extract archive paths."""
    if ARCH not in {"amd64", "arm64"} or not EXPECTED or TAR not in EXPECTED:
        raise Failure("not_packaged", "배포 담당자가 만든 .pyz 파일로 실행하세요.")
    invalid = Failure("integrity", "채점 패키지 검사값이 다릅니다. 원본 파일과 SHA-256을 다시 확인하세요.")
    try:
        with zipfile.ZipFile(package) as bundle:
            if sorted(bundle.namelist()) != sorted(["__main__.py", *EXPECTED]):
                raise invalid
            for name, (size, digest) in EXPECTED.items():
                item = bundle.getinfo(name)
                if item.file_size != size or item.compress_type != zipfile.ZIP_STORED:
                    raise invalid
                data = bundle.read(item)
                if len(data) != size or sha256(data).hexdigest() != digest:
                    raise invalid
                if name == TAR and destination is not None:
                    with destination.open("xb") as file:
                        file.write(data)
    except (KeyError, zipfile.BadZipFile, EOFError, ValueError, RuntimeError, NotImplementedError):
        raise invalid from None


def docker(*command, timeout=15, stdin=None):
    try:
        result = subprocess.run(["docker", *command], input=stdin, timeout=timeout,
                                stdin=subprocess.DEVNULL if stdin is None else None,
                                capture_output=True, check=True)
        return result.stdout.decode("utf-8").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise Failure("docker", "로컬 Docker 실행 상태와 계정의 사용 권한을 확인하세요.") from None


def local_engine(run):
    # Bind all further commands to this specific local socket, even on a
    # machine with multiple Docker contexts. Never modify the active context.
    address = os.environ.get("DOCKER_HOST") if not os.environ.get("DOCKER_CONTEXT") else None
    if not address:
        address = run("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if (not address.startswith("unix:///") or not address[8:].strip("/") or not address.isprintable()
            or any(c in address for c in "?#")):
        raise Failure("remote", "현재 Docker 연결이 로컬 Unix 소켓인지 확인하세요. 원격 엔진은 변경하지 않습니다.")

    def call(*args, **kwargs):
        return run("--host", address, *args, **kwargs)

    try:
        info = json.loads(call("info", "--format", "[{{json .OSType}},{{json .Architecture}},{{json .DriverStatus}}]"))
        system, arch, drivers = info
        if system != "linux" or NATIVE.get(arch) != ARCH:
            raise Failure("platform", f"이 패키지는 Linux {ARCH} 엔진 전용입니다. 해당 서버 CPU용 파일을 선택하세요.")
        compatible = ["driver-type", "io.containerd.snapshotter.v1"] in drivers
        return call, compatible
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Failure("engine", "Linux Docker 엔진 정보와 이미지 저장소 상태를 확인하세요.") from None


def check_engine(image, install, *, run=docker):
    call, containerd = local_engine(run)
    repo = "autograde-kit-python-312-" + MANIFEST[:16]
    tag = repo + ":offline"
    pin = "docker.io/library/" + repo + "@sha256:" + MANIFEST

    def inspect(ref):
        try:
            item = json.loads(call("image", "inspect", ref, "--format",
                                   "[{{json .Os}},{{json .Architecture}},{{json .RepoDigests}}]"))
            system, platform, digests = item
            if (system == "linux" and platform == ARCH and isinstance(digests, list)
                    and (pin in digests or pin.removeprefix("docker.io/library/") in digests)):
                return
        except (ValueError, TypeError, RecursionError, Failure):
            pass
        raise Failure("identity", "이미지의 이름·검사값·CPU를 확인하지 못했습니다. 기존 태그를 변경하지 마세요.")

    loaded = False
    if call("image", "ls", "--all", "--quiet", "--no-trunc", "--filter", "reference=" + tag):
        inspect(tag)
    else:
        if not install:
            raise Failure("missing", "이 패키지의 이미지가 없습니다. 설치할 장비를 확인한 후 --install을 사용하세요.")
        if not containerd:
            raise Failure("store", "오프라인 설치에는 Docker의 containerd 이미지 저장소가 필요합니다. 관리자에게 문의하세요.")
        try:
            call("image", "load", "--quiet", "--input", str(image), timeout=180)
        except Failure:
            raise Failure("load", "이미지를 가져오지 못했습니다. 저장 공간과 Docker 상태를 확인한 후 --check로 재점검하세요.") from None
        loaded = True
        inspect(tag)
    inspect(pin)
    try:
        result = call("run", "--rm", "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
                      "--security-opt=no-new-privileges", "--user=65534:65534", "--pids-limit=16",
                      "--memory=96m", "--cpus=1", "--entrypoint=/usr/local/bin/python3", "-i",
                      pin, "-ISB", "-c", PROBE, stdin=b"41\n", timeout=40)
    except Failure:
        result = None
    if result != "python-3.12.14 1000":
        raise Failure("probe", "격리된 Python 실행 시험을 통과하지 못했습니다. 컨테이너 권한과 자원 한도를 확인하세요.")
    return {"status": "installed" if loaded else "reused", "runner_image": pin, "probe": "ok"}


def main(argv=None):
    parser = Arguments(allow_abbrev=False, description="Autograde Python 3.12 채점 이미지 준비 · 기본은 파일 검사만 진행합니다.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true", help="구성 파일과 고지문 확인. Docker 연결 없음")
    mode.add_argument("--check", action="store_true", help="이미 설치된 채점 이미지 확인 및 격리 실행")
    mode.add_argument("--install", action="store_true", help="현재 장비에 없을 때만 설치한 후 격리 실행")
    parser.add_argument("--json", action="store_true", help="기계 판독용 결과 출력")
    options = parser.parse_args(argv)
    try:
        if not options.install:
            verify(sys.argv[0])
            info = check_engine(None, False) if options.check else {"status": "verified"}
        else:
            with tempfile.TemporaryDirectory(prefix="autograde-runtime-") as folder:
                image = Path(folder).resolve() / TAR
                verify(sys.argv[0], image)
                info = check_engine(image, True)
        data = {"ok": True, "arch": ARCH, "production_approved": False, **info}
    except (Failure, OSError) as exc:
        if isinstance(exc, OSError):
            exc = Failure("storage", "점검 파일을 읽거나 임시 폴더를 만들 수 없습니다. 읽기 권한과 여유 공간을 확인하세요.")
        data = {"ok": False, "error": exc.code, "message": str(exc)}
    if options.json:
        print(json.dumps(data, ensure_ascii=False))
    elif not data["ok"]:
        print(f"[{data['error']}] {data['message']}", file=sys.stderr)
    elif data["status"] == "verified":
        print(f"Linux {ARCH} · 채점 패키지 검사 통과. Docker에는 접속하지 않았습니다.")
    else:
        verb = "새로 설치" if data["status"] == "installed" else "기존 이미지 재사용"
        print(f"Linux {ARCH} · {verb} · Python 3.12 격리 실행 통과")
        print("설치 설정의 runner_image에 다음 값을 사용하세요.")
        print(data["runner_image"])
        print("Python 전용입니다. 관리자 화면에서 Python 3.12 예제 채점도 확인하세요.")
    return 0 if data["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
