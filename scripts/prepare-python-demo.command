#!/bin/bash
# Finder에서 더블클릭합니다. Python 3.12, Git, 실행 중인 Docker Desktop이 필요합니다.
# pip 설치나 Docker 빌드가 필요한 경우에만 네트워크 사용 동의를 묻습니다.
# 터미널에서 미리 동의하려면 --allow-network, 승인된 로컬 이미지를 지정하려면
# --image '저장소/이름@sha256:64자리값'을 사용합니다. 이미지를 외부에 올리지 않습니다.
set -eu
umask 077
cd "$(dirname "$0")/.."
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:$HOME/.docker/bin"
unset PYTHONHOME PYTHONPATH
if ! python3.12 -I -B -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
    echo "Python 3.12를 찾지 못했습니다. python3.12가 실행되는지 확인한 뒤 다시 시작하세요." >&2
    exit 1
fi
# Keep the terminal available for consent while Python reads this embedded script.
exec python3.12 -I -B - "$@" 3<&0 <<'PY'
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import secrets
import subprocess
import sys
import zipfile

# Replaced by the offline kit builder with a closed, pinned list of inputs.
OFFLINE = None


def require(condition, message):
    if not condition:
        raise SystemExit("준비 중단 · " + message)


def run(argv, message, *, capture=False, **kwargs):
    try:
        result = subprocess.run(argv, capture_output=capture, **kwargs)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("준비 중단 · " + message) from None
    require(result.returncode == 0, message)
    if capture:
        return result.stdout.decode("utf-8").strip()


def inspect_image(reference):
    metadata = run(["docker", "image", "inspect", "--format",
                    '{"RepoDigests":{{json .RepoDigests}},"Os":{{json .Os}}}', reference],
                   "지정한 채점 이미지를 Docker에서 찾지 못했습니다. 승인한 이미지를 이 Mac에 먼저 준비하세요.",
                   capture=True, timeout=15)
    info = json.loads(metadata)
    require(info.get("Os") == "linux", "채점용 Linux 이미지를 지정하세요.")
    return info.get("RepoDigests") or []


def verify_image(pin):
    require(len(pin) <= 512 and re.fullmatch(
        r"[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?(?:/[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*)+@sha256:[a-f0-9]{64}", pin),
        "이미지는 저장소/이름@sha256: 뒤에 소문자 64자리 값을 붙여 한 줄로 지정하세요. 태그나 이미지 ID는 사용할 수 없습니다.")
    digests = inspect_image(pin)
    require(any(item.endswith("@" + pin.split("@")[1]) for item in digests),
            "로컬 이미지의 SHA-256이 다릅니다. 승인한 전체 이미지 이름을 확인하세요.")


def verify_kit(wheel):
    # Read only these known inputs. A manifest from another kit must never
    # select a path outside the extracted server folder.
    inputs = (
        wheel.name, "runtime/fixed-stdio/Dockerfile", "scripts/prepare-python-demo.command",
        "scripts/demo-python.command", "scripts/author-python.command", "scripts/teach-python.command",
        "scripts/demo_python_class.py", "scripts/python_demo_console.py", "scripts/python_demo_console.html",
        "scripts/ide/demo-macos-seat.mjs",
    )
    if OFFLINE:
        inputs += (*OFFLINE["wheels"], OFFLINE["image"])
    manifest = Path("KIT-SHA256.json")
    recovery = "교수자 ZIP을 새 폴더에 다시 풀어 주세요."
    require(not manifest.is_symlink() and manifest.is_file() and manifest.stat().st_size <= 16384,
            "설치 파일 검사표(KIT-SHA256.json)를 확인할 수 없습니다. " + recovery)
    try:
        hashes = json.loads(manifest.read_bytes())
    except (ValueError, RecursionError):
        raise SystemExit("준비 중단 · 설치 파일 검사표가 손상됐습니다. " + recovery) from None
    require(isinstance(hashes, dict) and set(hashes) == set(inputs),
            "설치 파일 검사표와 키트 구성이 다릅니다. " + recovery)
    for name in inputs:
        item = Path(name)
        require(not any(p.is_symlink() for p in (item, *item.parents)) and item.is_file(),
                f"{name} 파일을 확인할 수 없습니다. " + recovery)
        digest = hashlib.sha256()
        with item.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        require(digest.hexdigest() == hashes[name], f"{name} 파일의 SHA-256이 다릅니다. " + recovery)
        if OFFLINE and name in OFFLINE["hashes"]:
            require(hashes[name] == OFFLINE["hashes"][name], f"{name} 승인본과 다릅니다. " + recovery)
        if item.suffix == ".command":
            require(os.access(item, os.X_OK), f"{name} 파일의 실행 권한을 확인하세요.")
    if OFFLINE:
        return hashlib.sha256(json.dumps([hashes[wheel.name], OFFLINE], sort_keys=True).encode()).hexdigest()
    return hashes[wheel.name]


def verify_server_install(env, wheel, *, allow_empty=False):
    # Check from the host interpreter, before starting the venv or importing
    # anything from it. The Finder kit always uses a POSIX Python 3.12 venv.
    site = env / "lib/python3.12/site-packages"
    dist = wheel.name.removesuffix("-py3-none-any.whl") + ".dist-info"
    recovery = ("서버 설치본(.venv)이 키트와 다르거나 손상됐습니다. 기존 자료와 설치는 그대로 두고 "
                "교수자 ZIP을 새 폴더에 풀어 다시 준비하세요.")
    try:
        for directory in (env / "lib", env / "lib/python3.12", site):
            require(not directory.is_symlink(), recovery)
            if allow_empty and not directory.exists():
                return
            require(directory.is_dir(), recovery)
        found = {p.name for p in site.iterdir() if p.name.lower().startswith(
            ("school_autograde-", "school-autograde-", "autograde.")) or p.name.lower() == "autograde"}
        if allow_empty and not found:  # Retry an interrupted pip install with no server files.
            return
        require(found == {"autograde", dist}, recovery)
        with zipfile.ZipFile(wheel) as archive:
            pending = set(archive.namelist())
            require(len(pending) == len(archive.infolist()) and
                    {"autograde/__init__.py", dist + "/METADATA", dist + "/WHEEL", dist + "/RECORD"} <= pending,
                    recovery)
            for folder in (site / "autograde", site / dist):
                require(not folder.is_symlink() and folder.is_dir(), recovery)
                for item in folder.rglob("*"):
                    require(not item.is_symlink(), recovery)
                    if item.is_dir() or item.name == ".DS_Store":
                        continue
                    require(item.is_file(), recovery)
                    if item.parent.name == "__pycache__" and item.suffix == ".pyc":
                        continue
                    # pip adds installation metadata and rewrites RECORD.
                    if item.parent == site / dist and item.name in {"INSTALLER", "REQUESTED", "direct_url.json"}:
                        continue
                    name = item.relative_to(site).as_posix()
                    require(name in pending, recovery)
                    if name != dist + "/RECORD":
                        require(item.stat().st_size == archive.getinfo(name).file_size and
                                item.read_bytes() == archive.read(name), recovery)
                    pending.remove(name)
            require(not pending, recovery)
    except (OSError, zipfile.BadZipFile, RuntimeError):
        raise SystemExit("준비 중단 · " + recovery) from None


def prepare_offline_image():
    # Loading a Docker archive may move an existing tag. Preserve any unrelated
    # tag, including images that cannot prove their repository digest.
    tag, pin = OFFLINE["tag"], OFFLINE["pin"]
    # Docker lists official-library references without the registry prefix.
    local = run(["docker", "image", "ls", "--no-trunc", "--quiet", tag.removeprefix("docker.io/library/")],
                "기존 채점 이미지를 확인할 수 없습니다. Docker Desktop을 확인하세요.", capture=True, timeout=15)
    if local:
        require(any(item.endswith("@" + pin.split("@")[1]) for item in inspect_image(tag)),
                "같은 이름으로 다른 이미지가 설치되어 있습니다. 기존 이미지를 보존했습니다. 담당자에게 문의하세요.")
    else:
        store = run(["docker", "info", "--format", "{{json .DriverStatus}}"],
                    "Docker Desktop 이미지 저장소를 확인할 수 없습니다.", capture=True, timeout=15)
        require("io.containerd.snapshotter.v1" in store,
                "오프라인 이미지는 containerd 저장소가 필요합니다. 담당자에게 Docker Desktop 설정을 확인해 달라고 요청하세요.")
        print("이 Mac의 Docker에 수업용 Python 3.12 이미지를 한 번 등록합니다.", flush=True)
        run(["docker", "image", "load", "--quiet", "--input", OFFLINE["image"]],
            "동봉한 채점 이미지를 가져올 수 없습니다. Docker Desktop과 디스크 여유 공간을 확인하세요.", timeout=120)
    verify_image(pin)


def main():
    parser = argparse.ArgumentParser(prog="prepare-python-demo.command", description="Python 수업 시연 준비 및 사전 점검")
    parser.add_argument("--allow-network", action="store_true", help="pip 설치 및 Docker 빌드에 필요한 네트워크 사용에 동의")
    parser.add_argument("--image", help="이 Mac에 준비한 승인 이미지의 전체 이름과 SHA-256")
    parser.add_argument("--prepare-only", action="store_true", help="환경만 준비합니다. 이어서 시연을 시작할 때 사용하세요.")
    args = parser.parse_args()
    print("[1/4] 시연 키트와 Mac 실행 환경을 확인합니다.", flush=True)
    if OFFLINE:
        require(sys.platform == "darwin" and platform.machine() == "arm64",
                "이 오프라인 키트는 Apple Silicon Mac의 기본 Python 3.12 전용입니다.")
        require(not args.allow_network and args.image in (None, OFFLINE["pin"]),
                "오프라인 키트는 동봉한 패키지와 채점 이미지만 사용합니다.")
    wheels = list(Path.cwd().glob("school_autograde-*.whl"))
    require(len(wheels) == 1 and re.fullmatch(r"school_autograde-[0-9][a-zA-Z0-9_.+!]+-py3-none-any\.whl", wheels[0].name),
            "server 폴더에 school_autograde 서버 wheel 파일이 하나만 있어야 합니다. ZIP을 새 폴더에 풀어 주세요.")
    wheel = wheels[0]
    fingerprint = verify_kit(wheel)
    dockerfile = Path("runtime/fixed-stdio/Dockerfile")
    launcher = Path("scripts/demo-python.command")
    demo = Path("build/python-class-demo")
    env = Path(".venv")
    for directory in (demo.parent, demo, env):
        require(not directory.is_symlink() and (not directory.exists() or directory.is_dir()),
                f"{directory} 경로를 사용할 수 없습니다. ZIP을 새 폴더에 풀어 주세요.")
    require(not os.path.lexists(demo / "venv"), "기존 시연 가상환경을 보존했습니다. 키트를 별도 폴더에 풀어 주세요.")
    marker = env / ".autograde-python-demo-v1"
    installed = env / ".installed"
    python = str(env / "bin/python")
    if env.exists():
        require(not marker.is_symlink() and marker.is_file() and marker.read_bytes() == fingerprint.encode()
                and not installed.is_symlink() and (not installed.exists() or installed.is_file()),
                "기존 .venv가 이 시연 키트의 환경이 아닙니다. 기존 환경을 유지하고 ZIP을 새 폴더에 풀어 주세요.")
        verify_server_install(env, wheel, allow_empty=not installed.exists())
    install = not installed.exists()
    image_file = demo / "image.txt"
    pin = OFFLINE["pin"] if OFFLINE else args.image
    require(not image_file.is_symlink(), "image.txt 링크를 사용할 수 없습니다. 별도 폴더에 키트를 준비하세요.")
    if image_file.exists():
        require(image_file.is_file(), "image.txt가 일반 파일인지 확인하세요.")
        saved = image_file.read_text().removesuffix("\n")
        require(pin is None or pin == saved, "기존 image.txt와 다른 이미지는 별도 키트 폴더에서 준비하세요.")
        pin = saved

    run(["git", "--version"], "Git을 찾지 못했습니다. git --version을 확인하세요.", capture=True, timeout=10)
    local = "이 Mac의 Docker Desktop을 실행하고 로컬 Linux 엔진을 선택하세요."
    require(os.environ.get("DOCKER_HOST", "unix:///").startswith("unix:///"), local)
    context = run(["docker", "context", "show"], local, capture=True, timeout=10)
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", context), local)
    endpoint = run(["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"], local,
                   capture=True, timeout=10)
    require(endpoint.startswith("unix:///"), local)
    # Keep this process on the checked local endpoint, even if the global selection changes.
    os.environ["DOCKER_CONTEXT"] = context
    os.environ.pop("BUILDX_BUILDER", None)
    require(run(["docker", "info", "--format", "{{.OSType}}"], local, capture=True, timeout=15) == "linux", local)
    if pin is not None and not OFFLINE:
        verify_image(pin)

    if OFFLINE:
        print("오프라인 설치 · 동봉한 Python 패키지와 이미지의 SHA-256을 확인했습니다.", flush=True)
    elif install or pin is None:
        tasks = (["가상환경에 서버와 의존 패키지 설치(pip)"] if install else [])
        if pin is None:
            tasks.append("동봉한 Dockerfile로 채점 이미지 빌드")
        print("네트워크 사용 예정 · " + " / ".join(tasks), flush=True)
        if not args.allow_network:
            print("다운로드와 설치를 진행할까요? [y/N] ", end="", flush=True)
            with os.fdopen(3) as terminal:
                require(terminal.readline().strip().lower() in {"y", "yes", "예"},
                        "설치와 빌드를 취소했습니다. 준비되면 다시 실행하세요.")

    print("[2/4] 시연 전용 Python 3.12 환경을 준비합니다.", flush=True)
    if not env.exists():
        env.mkdir()
        run(["python3.12", "-I", "-m", "venv", str(env)], "가상환경을 만들지 못했습니다. 폴더 쓰기 권한과 Python 3.12를 확인하세요.")
        with marker.open("x") as stream:
            stream.write(fingerprint)
    run([python, "-I", "-c", "import sys,pathlib; sys.exit(sys.version_info[:2] != (3,12) or pathlib.Path(sys.prefix) != pathlib.Path('.venv').resolve())"],
        "시연용 .venv의 Python 3.12를 확인하지 못했습니다. ZIP을 새 폴더에 풀어 주세요.")
    if install:
        extras = ["--no-index", "--no-deps", "--only-binary=:all:", *OFFLINE["wheels"]] if OFFLINE else []
        run([python, "-I", "-m", "pip", "--isolated", "--require-virtualenv", "--disable-pip-version-check",
             "--no-input", "install", "--no-user", "--no-cache-dir", *extras, str(wheel)],
            ("오프라인 패키지 설치 실패 · Python 3.12와 디스크 여유 공간을 확인하세요." if OFFLINE else
             "서버 패키지 설치에 실패했습니다. 네트워크 연결과 디스크 여유 공간을 확인하고 다시 실행하세요."),
            env={**os.environ, "PIP_CONFIG_FILE": os.devnull})
        verify_server_install(env, wheel)
        if OFFLINE:
            run([python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check"],
                "시연 패키지 의존성을 확인하지 못했습니다. 새 폴더에 다시 풀어 주세요.",
                env={**os.environ, "PIP_CONFIG_FILE": os.devnull})
        installed.touch(exist_ok=False)

    print("[3/4] 로컬 채점 이미지의 Linux 정보와 SHA-256을 확인합니다.", flush=True)
    if OFFLINE:
        prepare_offline_image()
    elif pin is None:
        # Unique tag, Dockerfile-only context. No teacher files are sent to the builder.
        name = "autograde-python-demo-" + secrets.token_hex(8)
        tag = name + ":local"
        run(["docker", "build", "--builder", context, "--load", "--tag", tag, "-"],
            "Docker 빌드에 실패했습니다. 네트워크와 Docker Desktop의 디스크 공간을 확인하고 다시 실행하세요.",
            input=dockerfile.read_bytes())
        candidates = {item.split("@")[1] for item in inspect_image(tag)
                      if re.fullmatch(r"(?:docker\.io/library/)?" + name + r"@sha256:[a-f0-9]{64}", item)}
        require(len(candidates) == 1,
                f"{tag}에서 저장소 SHA-256을 확인하지 못했습니다. 담당자에게 승인된 이미지를 요청한 뒤 --image로 지정하세요.")
        pin = "docker.io/library/" + name + "@" + candidates.pop()
        verify_image(pin)
    if not image_file.exists():
        demo.mkdir(parents=True, exist_ok=True)
        with image_file.open("x") as stream:
            stream.write(pin + "\n")

    if args.prepare_only:
        print("[4/4] 수업 환경이 준비됐습니다. 실습은 시연 시작 후 점검합니다.", flush=True)
        return
    print("[4/4] 임시 수업에서 과제 검증과 학생 제출, 성적 정산을 점검합니다.", flush=True)
    run([str(launcher), "--check"], "시연 점검 실패 · 위 오류와 docs/operations/python-class-demo.md를 확인하세요.")
    print("준비 완료 · 수업 시연을 시작하려면 scripts 폴더의 teach-python.command를 더블클릭하세요.")


try:
    main()
except KeyboardInterrupt:
    raise SystemExit("\n준비를 중단했습니다. 준비되면 다시 실행하세요.") from None
except (OSError, ValueError, AttributeError, TypeError) as error:
    raise SystemExit(f"준비 중단 · 키트 파일과 폴더 권한, Docker 이미지 정보를 확인하세요. ({type(error).__name__})") from None
PY
