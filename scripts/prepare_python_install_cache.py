"""Prepare and recheck the R10.10 classroom's locked dependencies on the trial computer."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile


KIT = "Autograde-Institution-Python.tar.gz"
CHECK = "Autograde-Check.pyz"
CLASS = "Autograde-Classroom.pyz"
PINS = {
    KIT: "9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4",
    CHECK: "fbece6d3aa8530a14fd74dec6d450d000a4fdb45a35ec1e0bc15f5be8031b9cb",
    CLASS: "8462cba9ad4d0be693db1407c7b5e6d183f5d425d71ee9b93cbaf9030a410361",
}
GRADERS = {
    "arm64": "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    "amd64": "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
}
MARKER = ".autograde-r1010"


class Stop(Exception):
    pass


def owner_only(path: Path):
    info = path.lstat()
    if (info.st_uid != os.geteuid() or info.st_mode & 0o022 or not (
            stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise Stop("공유·연결된 캐시는 사용할 수 없습니다. 본인 전용 경로를 지정하세요.")


def lock_cache(root: Path, arch: str, prepare: bool):
    if not root.name or root.resolve() != root or not root.parent.is_dir():
        raise Stop("캐시 경로는 기존 폴더 바로 아래에 지정하세요. 링크는 사용할 수 없습니다.")
    identity = dict(kit=PINS[KIT], check=PINS[CHECK], arch=arch, os=sys.platform)
    marker = root / MARKER
    if prepare and not root.exists():
        root.mkdir(mode=0o700)
        with marker.open("x", encoding="ascii") as output:
            json.dump(identity, output)
    if not root.is_dir() or not marker.is_file():
        raise Stop("이 버전의 준비 기록이 없습니다. prepare와 새로운 --cache 경로로 시작하세요.")
    owner_only(root)
    owner_only(marker)
    if root.stat().st_mode & 0o077 or marker.stat().st_size > 512 or json.loads(marker.read_bytes()) != identity:
        raise Stop("현재 장비와 버전에 맞는 전용 캐시가 필요합니다. 새 경로에서 prepare를 실행하세요.")
    handle = marker.open("rb")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise Stop("다른 준비 작업이나 수업 시험이 끝난 뒤 다시 시도하세요.") from None
    try:
        for child in root.rglob("*"):
            owner_only(child)
            if child.parent == root and child.name not in (MARKER, "npm", "wheels"):
                raise Stop("캐시에 다른 자료가 있습니다. 새 전용 경로에서 준비하세요.")
        for name in ("npm", "wheels"):
            if prepare:
                (root / name).mkdir(mode=0o700, exist_ok=True)
            if not (root / name).is_dir():
                raise Stop("준비 파일이 부족합니다. 같은 경로에 prepare를 다시 실행하세요.")
        return handle
    except BaseException:
        handle.close()
        raise


def stage_files(folder: Path, work: Path, arch: str, launch: bool):
    requested = {KIT: PINS[KIT], CHECK: PINS[CHECK]}
    if launch:
        requested.update({CLASS: PINS[CLASS], f"Autograde-Python-Grader-linux-{arch}.pyz": GRADERS[arch]})
    for name, expected in requested.items():
        source = folder / name
        if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size < 64 << 20:
            raise Stop(f"같은 폴더에서 원본 {name} 파일을 확인하세요.")
        target = work / name
        shutil.copyfile(source, target)
        with target.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise Stop(f"{name} 파일이 R10.10 검증본과 다릅니다. 원본을 확인하세요.")
    # Only take manifests from the verified files. Never unpack an archive into the cache.
    with zipfile.ZipFile(work / CHECK) as runner:
        (work / "qa.txt").write_bytes(runner.read("qa-requirements.txt"))
    with tarfile.open(work / KIT, "r:gz") as archive:
        for name in ("release/server-requirements.txt", "web/package-lock.json", "web/package.json"):
            member = archive.getmember("Autograde-Institution-Python/source/" + name)
            if not member.isreg() or not 0 < member.size < 1 << 20:
                raise Stop("의존성 목록을 읽을 수 없습니다.")
            (work / Path(name).name).write_bytes(archive.extractfile(member).read())


def environment(cache, online):
    env = {k: v for k, v in os.environ.items() if not k.lower().startswith(
        ("node_options", "pythonpath", "npm_config_cache", "npm_config_offline", "pip_find_links"))}
    env.update(npm_config_cache=str(cache / "npm"), npm_config_fund="false", npm_config_audit="false",
               npm_config_update_notifier="false", PIP_DISABLE_PIP_VERSION_CHECK="1",
               NEXT_TELEMETRY_DISABLED="1", PIP_NO_CACHE_DIR="1")
    if not online:
        env.update(PIP_NO_INDEX="1", PIP_FIND_LINKS=(cache / "wheels").as_uri(), npm_config_offline="true")
    return env


def command(args, env, work, step, online=False):
    try:
        run = subprocess.run(args, env=env, cwd=work, capture_output=True, timeout=420)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(f"{step} 실행을 마치지 못했습니다. 도구 설치와 남은 공간을 확인하세요.") from None
    if run.returncode:
        # Do not echo registry addresses, credentials, argv, output or log paths.
        code = re.search(rb"\b(ECONNRESET|EAI_AGAIN|ENOTFOUND|ETIMEDOUT|ENOSPC|ENOTCACHED|EINTEGRITY)\b",
                         run.stderr + run.stdout)
        detail = f" ({code[1].decode()})" if code else ""
        if code and code[1] == b"ENOSPC":
            hint = "저장 공간을 확보한 뒤 재시도하세요."
        elif step == "Python 환경":
            hint = "Python 3.12의 venv와 ensurepip를 확인하세요."
        elif online:
            hint = "저장소 연결 또는 기관 미러를 확인하고 같은 경로로 prepare를 다시 실행하세요."
        else:
            hint = "이 장비에서 prepare를 다시 실행하세요. 실패가 반복되면 새 캐시를 사용하세요."
        raise Stop(f"{step} 실패{detail}. {hint}")


def packages(work, cache, prepare):
    python = work / "qa/bin/python"
    command([sys.executable, "-IB", "-m", "venv", work / "qa"], environment(cache, False),
            work, "Python 환경")
    for online in ([True, False] if prepare else [False]):
        mode = "내려받기" if online else "로컬 검증"
        env = environment(cache, online)
        print(f"Python 패키지 {mode}", flush=True)
        destination = cache / "wheels" if online else work / "wheel-check"
        command([python, "-IB", "-m", "pip", "download", "--require-hashes", "--only-binary=:all:",
                 "-r", "server-requirements.txt", "-r", "qa.txt", "--dest", destination],
                env, work, "Python " + mode, online)
        print(f"Next.js 패키지 {mode}", flush=True)
        command(["npm", "ci", "--ignore-scripts", "--include=dev", "--no-audit", "--no-fund"],
                env, work, "npm " + mode, online)
        # npm ci uses a managed temporary directory. The next pass must work from cache alone.
        shutil.rmtree(work / "node_modules")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="R10.10 전용 시험 장비의 설치 패키지 준비")
    parser.add_argument("action", choices=("prepare", "verify", "classroom"))
    parser.add_argument("--cache", type=Path, required=True, help="새로 만들거나 이 도구로 만든 전용 경로")
    parser.add_argument("--class-size", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--install-grader", action="store_true")
    args = parser.parse_args()
    launch = args.action == "classroom"
    arch = {"arm64": "arm64", "aarch64": "arm64", "amd64": "amd64", "x86_64": "amd64"}.get(platform.machine().lower())
    if (not arch or not __debug__ or sys.version_info[:2] != (3, 12) or sys.platform not in ("darwin", "linux")
            or os.geteuid() == 0):
        parser.error("Mac 또는 Ubuntu 시험 장비의 일반 사용자로 Python 3.12에서 실행하세요.")
    if launch:
        if args.output is None or os.path.lexists(args.output) or not args.output.parent.is_dir():
            parser.error("기존 폴더 아래에 만들 새 --output 경로가 필요합니다.")
        if args.class_size is not None and not 20 <= args.class_size <= 60:
            parser.error("수강 인원은 20~60명입니다.")
        if args.output.resolve().is_relative_to(args.cache.resolve()):
            parser.error("결과 폴더는 패키지 캐시 밖에 지정하세요.")
    elif args.class_size is not None or args.install_grader or args.output:
        parser.error("모의 수업 옵션은 classroom에서만 사용할 수 있습니다.")
    os.umask(0o077)
    try:
        cache = args.cache.absolute()
        prepare = args.action == "prepare"
        with tempfile.TemporaryDirectory(prefix="ag-deps-") as tmp:
            work = Path(tmp).resolve()
            stage_files(Path(__file__).resolve().parent, work, arch, launch)
            with lock_cache(cache, arch, prepare):
                packages(work, cache, prepare)
                print("Python·Next.js 설치 패키지의 로컬 검증을 통과했습니다.", flush=True)
                if launch:
                    cmd = [sys.executable, "-IB", work / CLASS, "--class-size", str(args.class_size or 40),
                           "--output", args.output.absolute()]
                    if args.install_grader:
                        cmd.append("--install-grader")
                    return subprocess.run(cmd, env=environment(cache, False)).returncode
    except Stop as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile):
        print("원본 파일과 캐시 경로, 사용자 권한, 임시 공간을 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
