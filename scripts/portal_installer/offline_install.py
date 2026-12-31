"""Install one verified Python classroom using the same offline inputs as its trial."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_installer import offline_inputs as media
from scripts.portal_installer import prepare as portal

PROFILE = "classroom.local"
SEAL = "installation-inputs.json"
EXAMPLE = "source/config/deployment/institution-ubuntu.example.json"
ACTIONS = ("prepare", "preflight", "install", "build-check", "register-grader")


def _encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def _files(inputs):
    # Reuse the installed distribution's schema, member and SHA256SUMS checks.
    wrapper = BytesIO()
    with ZipFile(wrapper, "w") as z:
        z.writestr(inputs.edition + ".tar.gz", inputs.server)
    return portal.verified_server(wrapper, inputs.edition, media.SERVERS[inputs.edition])


def _seal(inputs):
    return _encode(dict(arch=inputs.arch, edition=inputs.edition, release=media.RELEASE,
                        checker_sha256=inputs.checker_sha256, archive_sha256=inputs.archive_sha256))


def _profile(files, inputs):
    sample = json.loads(files[EXAMPLE], object_pairs_hook=_unique)
    sample.update(runner_image=inputs.image, google_client_enabled=inputs.edition == "google")
    return sample


def _read(path, limit):
    with _regular(path) as (source, size):
        _require(0 < size <= limit, "파일 크기가 다릅니다. 원본과 설정을 확인하세요.")
        return source.read()


def prepare(inputs, files, folder):
    _require(folder.parent.resolve(strict=True) == folder.parent and not os.path.lexists(folder),
             "기존 경로를 유지합니다. 새 준비 폴더를 지정하세요.")
    with TemporaryDirectory(dir=folder.parent, prefix=".ag-prepare-") as temp:
        stage = Path(temp) / "setup"
        portal.prepare(files, stage)
        _write(stage / PROFILE, _encode(_profile(files, inputs)))
        _write(stage / SEAL, _seal(inputs))
        _read_setup(stage, inputs, files)
        _publish(stage, folder)


def _read_setup(folder, inputs, files):
    _require(folder.resolve(strict=True) == folder and folder.is_dir()
             and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077,
             "같은 사용자로 준비한 비공개 폴더를 확인하세요.")
    _require(_read(folder / SEAL, 4096) == _seal(inputs),
             "준비할 때 사용한 설치판과 CPU용 검사기를 지정하세요.")
    source = folder / portal.ROOT
    # The operator will continue here for account creation. Diagnose changes
    # before directing them back to this tree. Never import or execute this copy.
    _require(source.resolve(strict=True) == source and source.is_dir(), "준비 폴더의 원본 경로를 확인하세요.")
    for file in source.rglob("*"):
        _require(not file.is_symlink() and (file.is_dir() or file.relative_to(source).as_posix() in files),
                 "준비한 설치 자료에 다른 파일이 있습니다. 원본으로 다시 준비하세요.")
    for key, expected in files.items():
        with _regular(source / key) as (stream, size):
            _require(size == len(expected) and stream.read() == expected,
                     "설치 자료가 변경됐습니다. 새 폴더에 원본을 준비하세요.")
    return json.loads(_read(folder / PROFILE, 65536), object_pairs_hook=_unique)


def _check_config(raw, inputs, folder):
    _require(isinstance(raw, dict) and raw.get("deployment") == "institution" and raw.get("platform") == "ubuntu"
             and raw.get("http_server") == "uvicorn-asgi" and raw.get("instructor_assignment_languages") == "python"
             and raw.get("runner_image") == inputs.image and raw.get("google_client_enabled") is (inputs.edition == "google"),
             "classroom.local의 서버 유형·채점 이미지·로그인 설정을 준비한 판과 맞추세요.")
    for key in ("web_url", "api_url", "tls_certificate", "tls_key"):
        value = raw.get(key)
        _require(isinstance(value, str) and value and "classroom.example.edu" not in value.lower(),
                 f"classroom.local의 {key}에 기관에서 사용할 값을 지정하세요.")
    _require(isinstance(raw.get("install_dir"), str), "install_dir를 확인하세요.")
    root = Path(raw["install_dir"])
    _require(root.is_absolute() and root.resolve(strict=False) == root
             and not root.is_relative_to(folder) and not folder.is_relative_to(root),
             "install_dir는 준비 폴더와 분리한 실제 절대 경로여야 합니다.")
    return root


def _host(arch, action):
    _require(sys.platform == "linux" and os.getuid() == os.geteuid() != 0,
             "Ubuntu 24.04에서 일반 사용자로 실행하세요.")
    version = platform.freedesktop_os_release()
    _require(version.get("ID") == "ubuntu" and version.get("VERSION_ID") == "24.04"
             and platform.machine() == {"amd64": "x86_64", "arm64": "aarch64"}[arch],
             "Ubuntu 24.04와 장비 CPU에 맞는 검사기를 확인하세요.")
    if action != "build-check":
        _require(os.environ.get("DOCKER_HOST", "") in ("", "unix:///var/run/docker.sock")
                 and os.environ.get("DOCKER_CONTEXT", "") in ("", "default")
                 and Path("/var/run/docker.sock").is_socket(), "기본 로컬 Docker 소켓을 확인하세요.")


def _environment(temp):
    # Inherit no registry credentials, user npmrc, remote Docker contexts or build hooks.
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(temp), TMPDIR=str(temp),
               LANG="C.UTF-8", LC_ALL="C.UTF-8", PIP_CONFIG_FILE=os.devnull,
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INDEX="1", PIP_NO_CACHE_DIR="1",
               PIP_FIND_LINKS=(temp / "cache/wheels").as_uri(), NEXT_TELEMETRY_DISABLED="1",
               npm_config_cache=str(temp / "cache/npm"), npm_config_offline="true",
               npm_config_userconfig=os.devnull, npm_config_audit="false", npm_config_fund="false")
    return env


@contextmanager
def _isolated_process(temp):
    # deploy.py invokes pip, npm and system tools. Reserve stdout for the one JSON receipt.
    env = _environment(temp)
    previous = dict(os.environ)
    stdout = os.dup(1)
    try:
        os.environ.clear()
        os.environ.update(env)
        os.dup2(2, 1)
        yield
    finally:
        sys.stdout.flush()
        os.dup2(stdout, 1)
        os.close(stdout)
        os.environ.clear()
        os.environ.update(previous)


def _test_build(deploy, src, profile, root):
    """Exercise the real build without registering an image or starting a server."""
    root.mkdir(mode=0o700)
    deploy.write_json(root / "deployment.json", profile)
    snapshot = deploy.copy_source(src, root / "source")
    deploy.require_google_runtime(profile, root / "source", snapshot)
    for name in (*deploy.RUNTIME_DIRECTORIES, "data"):
        (root / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, body in deploy.render_installation(profile, root / "source", root).items():
        deploy.write_private(root / name, body)
    tools = {name: shutil.which(name) for name in ("node", "npm")}
    _require(all(tools.values()), "Node.js와 npm을 확인하세요.")
    wheel = deploy._server_wheel(snapshot)
    _require(wheel, "서버 설치 패키지를 확인하세요.")
    deploy.build_runtime(root, profile, wheel, tools)
    deploy.web_runtime_digest(root)


def _operate(action, inputs, temp, folder):
    if action == "register-grader":
        _write(temp / "grader.pyz", inputs.grader)
        for mode in ("--verify-only", "--install", "--check"):
            subprocess.run([sys.executable, "-ISB", temp / "grader.pyz", mode], stdin=subprocess.DEVNULL,
                           timeout=600, check=True)
        return "registered"
    files = _files(inputs)
    if action == "build-check":
        raw = _profile(files, inputs)
        raw.update(install_dir=str(temp / "build"), web_url="https://web.example.invalid",
                   api_url="https://api.example.invalid")
    else:
        raw = _read_setup(folder, inputs, files)
        _check_config(raw, inputs, folder)
    # Source code comes from the two pinned SHA-256 inputs only. Never run
    # the prepared copy, nor read Python modules from the caller's directory.
    portal.prepare(files, temp / "original")
    src = temp / "original" / portal.ROOT / "source"
    sys.path.insert(0, str(src / "scripts/deploy"))
    import deploy
    _write(temp / PROFILE, _encode(raw))
    profile = deploy.load_profile(temp / PROFILE)
    root = Path(profile["install_dir"])
    if action != "build-check":
        _, checks = deploy._probe_prerequisites(profile)
        _require(checks["digest_verified"], "채점 이미지를 확인하세요.")
        if root.exists():
            _require(root.is_dir() and not root.is_symlink() and root.stat().st_uid == os.getuid()
                     and not root.stat().st_mode & 0o077, "다른 사용자의 설치 경로는 변경하지 않습니다.")
            previous = json.loads(_read(root / "installation.json", 4 << 20), object_pairs_hook=_unique)
            _require(previous.get("status") in ("installed", "failed", "preparing")
                     and not previous.get("for_restore")
                     and json.loads(_read(root / "deployment.json", 65536), object_pairs_hook=_unique) == profile
                     and previous.get("source_manifest") == deploy.source_files(src),
                     "기존 설치와 버전 또는 설정이 다릅니다. 새 설치 경로나 갱신 절차를 사용하세요.")
        if action == "preflight":
            return "checked"
    inputs.extract_cache(temp / "cache")
    if action == "build-check":
        _test_build(deploy, src, profile, root)
        return "built"
    result = deploy.install(profile, src)
    _require(result["status"] in {"installed", "already-installed"} and result["started"] is False,
             "설치 상태를 확인하세요.")
    deploy.installed(profile)
    return result["status"]


def execute(args):
    inputs = media.load(args.archive, args.checker)
    action = args.action
    if action == "prepare":
        prepare(inputs, _files(inputs), args.directory)
        status = "prepared"
        print("classroom.local에서 기관 주소·설치 경로·TLS 경로·실습실 대역을 설정하세요.", file=sys.stderr)
    else:
        _host(inputs.arch, action)
        with TemporaryDirectory(prefix="ag-offline-") as tmp:
            with _isolated_process(Path(tmp)):
                status = _operate(action, inputs, Path(tmp), args.directory)
        _require(not os.path.lexists(tmp), "임시 캐시 정리를 확인하세요.")
    result = dict(ok=True, action=action, release=media.RELEASE, edition=inputs.edition, arch=inputs.arch,
                  image=inputs.image, installed=action == "install", offline=True,
                  ready=action in ("build-check", "preflight", "install"), temporary_removed=True)
    if action != "build-check":
        result.update(status=status, service_started=False, production_approved=False)
    return result


def main():
    parser = argparse.ArgumentParser(description="Ubuntu 24.04 기관 평가판 오프라인 설치", allow_abbrev=False)
    parser.add_argument("action", choices=ACTIONS)
    for key in ("archive", "checker", "directory"):
        parser.add_argument("--" + key, type=lambda p: Path(p).absolute(), required=key != "directory")
    args = parser.parse_args()
    if bool(args.directory) != (args.action in ("prepare", "preflight", "install")):
        parser.error("prepare, preflight, install 단계에만 --directory를 지정하세요.")
    if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error("python3.12 -ISB Autograde-Install.pyz 로 실행하세요.")
    os.umask(0o077)
    try:
        result = execute(args)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, ImportError,
            subprocess.SubprocessError, BadZipFile) as exc:
        hint = {"prepare": "파일 원본과 새 준비 경로를 확인하세요.",
                "preflight": "기관 설정과 로컬 채점 이미지, Node.js를 확인하세요.",
                "install": "기관 설정, 설치 권한과 여유 공간을 확인한 뒤 같은 설정으로 다시 실행하세요.",
                "build-check": "Ubuntu와 CPU, Python venv, Node.js와 npm을 확인하세요.",
                "register-grader": "로컬 Docker의 접근 권한과 이미지 저장소를 확인하세요."}
        print(f"{args.action} 중단 · {type(exc).__name__} · {hint[args.action]}", file=sys.stderr)
        if isinstance(exc, (ValueError, RuntimeError)) and "\n" not in str(exc):
            print(str(exc)[:250], file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
