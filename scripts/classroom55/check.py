"""Standalone R10.49.55 kit check. Verify the outer ZIP independently before use."""
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


SPEC = None
HELP = """Autograde 기관 평가판 · 설치 전 확인
먼저 별도로 받은 지문과 배포 ZIP의 SHA-256을 대조한 후 압축을 푸세요.
python3.12 -ISB check.py [--verify-only | --check | --install-grader] [--json]
  --verify-only     기본값. 배포 파일과 채점기 내부를 검사합니다. Docker에 연결하지 않습니다.
  --check           대상 서버와 기존 채점 이미지에서 격리 실행을 확인합니다.
  --install-grader  이미지가 없을 때만 로컬 Docker에 등록하고 다시 검사합니다.
서버 설치와 학생 제출 시험은 별도로 진행하세요."""
ERRORS = {
    "arguments": "점검 방법은 한 가지만 지정하세요. --help로 사용법을 확인하세요.",
    "python": "Python 3.12에서 -ISB 옵션으로 실행하세요.",
    "account": "Docker 점검과 이미지 등록은 관리자 권한 없이 설치 전용 일반 계정으로 진행하세요.",
    "target": "이 장비와 일치하는 Ubuntu 24.04 또는 Apple Silicon Mac용 설치 파일을 선택하세요.",
    "files": "원본 ZIP을 새 폴더에 다시 풀고 파일과 폴더가 링크로 연결되지 않았는지 확인하세요.",
    "storage": "임시 폴더의 여유 공간과 쓰기 권한을 확인하세요.",
    "interrupted": "점검이 중단되었습니다. 다시 등록하기 전에 --check로 이미지 상태를 확인하세요.",
}
GRADER_ERRORS = {
    "missing": "채점 이미지가 없습니다. 등록이 허용된 시험 장비에서 --install-grader를 실행하세요.",
    "remote": "현재 Docker 연결을 로컬 Unix 소켓으로 설정하세요. 원격 엔진은 사용할 수 없습니다.",
    "platform": "Linux 컨테이너 엔진의 CPU와 설치 파일의 CPU가 일치해야 합니다.",
    "store": "첫 이미지 등록에는 Docker의 containerd 이미지 저장소가 필요합니다.",
    "identity": "기존 이미지가 지정된 지문과 다릅니다. 삭제하지 말고 담당자와 확인하세요.",
    "load": "이미지 등록을 확인하지 못했습니다. Docker 여유 공간을 확인하고 --check를 실행하세요.",
    "probe": "Python 격리 실행에 실패했습니다. 컨테이너 실행 권한과 자원 한도를 확인하세요.",
    "docker": "로컬 Docker 실행 상태와 설치 계정의 접근 권한을 확인하세요.",
    "engine": "로컬 Linux Docker 엔진과 이미지 저장소 상태를 확인하세요.",
    "timeout": "채점기 점검 시간을 초과했습니다. 이미지 상태를 --check로 확인하세요.",
    "grader": "채점기의 응답과 지문을 확인하지 못했습니다. 승인된 원본으로 다시 점검하세요.",
}


class Stop(Exception):
    pass


def need(condition, code):
    if not condition:
        raise Stop(code)


def host(target):
    need(os.getuid() == os.geteuid() != 0, "account")
    if target == "macos-arm64":
        need(sys.platform == "darwin" and platform.machine() == "arm64", "target")
    else:
        need(sys.platform == "linux" and platform.machine() ==
             {"ubuntu-amd64": "x86_64", "ubuntu-arm64": "aarch64"}[target], "target")
        try:
            info = platform.freedesktop_os_release()
        except OSError:
            raise Stop("target") from None
        need(info.get("ID") == "ubuntu" and info.get("VERSION_ID") == "24.04", "target")


def regular(path):
    need(".." not in path.parts and all(stat.S_ISDIR(p.lstat().st_mode) for p in reversed(path.parents)), "files")
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "files")
    return info


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def verify_files(script, staged):
    """Check named originals only. Run a private copy of the exact bytes we hashed."""
    try:
        script = script.absolute()
        # macOS exposes these fixed /private aliases, including the default /var/folders temporary path.
        if sys.platform == "darwin" and script.parts[1] in {"tmp", "var", "etc"}:
            resolved = Path("/private").joinpath(*script.parts[1:])
            need(script.resolve(strict=True) == resolved, "files")
            script = resolved
        regular(script)
        need(SPEC["grader"] in SPEC["files"], "files")
        for name, (size, pin) in SPEC["files"].items():
            rel = Path(name)
            need(not rel.is_absolute() and ".." not in rel.parts and rel.as_posix() == name
                 and "\\" not in name and type(size) is int and size > 0, "files")
            path = script.parent / rel
            before = regular(path)
            need(before.st_size == size, "files")
            digest = sha256()
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                need(stamp(before) == stamp(os.fstat(source.fileno())), "files")
                with (staged.open("xb") if name == SPEC["grader"] else nullcontext()) as dest:
                    remaining = size
                    while remaining:
                        block = source.read(min(remaining, 1 << 20))
                        need(block, "files")
                        remaining -= len(block)
                        digest.update(block)
                        if dest is not None:
                            dest.write(block)
                need(stamp(before) == stamp(os.fstat(source.fileno())) == stamp(regular(path))
                     and digest.hexdigest() == pin, "files")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        raise Stop("files") from None


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), "grader")
    return obj


def grader(path, mode):
    try:
        child = subprocess.run([sys.executable, "-ISB", path, mode, "--json"], cwd=path.parent,
                               stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               timeout=360)
        need(0 < len(child.stdout) <= 4096, "grader")
        data = json.loads(child.stdout, object_pairs_hook=unique)
        need(type(data) is dict, "grader")
        if child.returncode == 1 and data.get("ok") is False:
            reason = data.get("error")
            need(set(data) == {"ok", "error", "message"} and type(data["message"]) is str
                 and type(reason) is str and reason in GRADER_ERRORS, "grader")
            raise Stop(reason)
        need(child.returncode == 0 and data.get("ok") is True and data.get("production_approved") is False
             and data.get("arch") == SPEC["target"].split("-")[1], "grader")
        if mode == "--verify-only":
            need(data.get("status") == "verified", "grader")
        else:
            need(data.get("probe") == "ok" and data.get("runner_image") == SPEC["runner_image"]
                 and (data.get("status") == "reused" or
                      (mode == "--install" and data.get("status") == "installed")), "grader")
        return data["status"]
    except subprocess.TimeoutExpired:
        raise Stop("timeout") from None
    except (OSError, ValueError, RecursionError):
        raise Stop("grader") from None


def check(path, mode):
    grader(path, "--verify-only")
    if mode == "--verify-only":
        return "verified"
    host(SPEC["target"])
    try:
        grader(path, "--check")
        return "ready"
    except Stop as error:
        if mode != "--install-grader" or error.args != ("missing",):
            raise
    installed = grader(path, "--install")
    grader(path, "--check")
    return "installed" if installed == "installed" else "ready"


def run(args):
    modes = [arg for arg in args if arg != "--json"]
    need(args.count("--json") <= 1 and (not modes or len(modes) == 1 and modes[0] in
         ("--verify-only", "--check", "--install-grader")), "arguments")
    need(sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated
         and sys.flags.no_site and sys.dont_write_bytecode and os.name == "posix", "python")
    need(type(SPEC) is dict and SPEC.get("release") == "R10.49.55" and SPEC.get("edition") in ("standard", "google")
         and SPEC.get("target") in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
         and SPEC.get("grader") == f'grader/Autograde-Python-Grader-linux-{SPEC["target"].split("-")[1]}.pyz'
         and re.fullmatch(r"docker\.io/library/autograde-kit-python-312-[a-f0-9]{16}@sha256:[a-f0-9]{64}",
                          SPEC.get("runner_image", "")), "files")
    with TemporaryDirectory(prefix="ag55-") as directory:
        staged = Path(directory).resolve() / "grader.pyz"
        verify_files(Path(__file__), staged)
        code = check(staged, modes[0] if modes else "--verify-only")
    return dict(ok=True, code=code, production_approved=False,
                **{key: SPEC[key] for key in ("release", "edition", "target", "runner_image")})


def failure(code):
    return dict(ok=False, code=code, message=(ERRORS | GRADER_ERRORS)[code], production_approved=False)


def main(args):
    if args in (["-h"], ["--help"]):
        print(HELP)
        return 0
    try:
        result = run(args)
    except Stop as exc:
        result = failure(exc.args[0])
    except KeyboardInterrupt:
        result = failure("interrupted")
    except OSError:
        result = failure("storage")
    except Exception:
        result = failure("files")
    if "--json" in args:
        print(json.dumps(result))
    elif not result["ok"]:
        print(f'[{result["code"]}] {result["message"]}')
    elif result["code"] == "verified":
        print("[verified] 배포 파일과 채점기 내부 검사를 통과했습니다. 설치할 서버에서 --check로 채점 실행을 확인하세요.")
    else:
        print(f'[{result["code"]}] 채점 이미지와 격리 실행을 확인했습니다. 설치 설정의 이미지 주소와 대조하세요.')
        print(result["runner_image"])
    return 0 if result["ok"] else 2 if result["code"] in GRADER_ERRORS else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
