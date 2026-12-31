"""Institution-side command packaged by build_portal_offline.py. Standard library only."""
import sys

try:
    from argparse import ArgumentParser
    from contextlib import contextmanager
    from hashlib import sha256, sha512
    import json
    import os
    from pathlib import Path
    import platform
    import re
    import shutil
    import stat
    import subprocess
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile, BadZipFile, ZIP_STORED
except ImportError:
    print("설치 서버의 Python 3.12 전체 패키지와 표준 라이브러리를 확인하세요.", file=sys.stderr)
    raise SystemExit(2) from None


INDEX = "@INDEX_SHA256@"
VERSION = "3405e7cc80d5"
PYTHON = {"standard": 12, "google": 20}
CPUS = {"macos-arm64": "arm64", "ubuntu-amd64": "x86_64", "ubuntu-arm64": "aarch64"}
DIGEST = re.compile("[0-9a-f]{64}")
HELP = {
    "kit": "오프라인 파일 전체의 SHA-256을 별도로 받은 값과 비교하고 맞는 원본을 다시 받으세요.",
    "host": "Python 3.12와 운영체제·CPU 조합을 확인하고 전용 일반 계정으로 실행하세요.",
    "prepared": "같은 판의 인수 검증을 마친 Autograde-Institution-Python 폴더와 원래 파일을 확인하세요.",
    "profile": "기관용 설정의 운영체제, 설치 경로, HTTPS 주소, 채점 이미지와 Google 선택을 확인하세요.",
    "tools": "Python 3.12 venv와 Node.js 24.15 이상 24.x 또는 26.x, npm과 실행 경로를 확인하세요.",
    "docker": "로컬 Docker 소켓과 설치 계정의 접근 권한을 확인하세요. 원격 엔진은 지원하지 않습니다.",
    "preflight": "Git, Nginx, Docker와 등록된 채점 이미지의 다이제스트·CPU를 확인하세요.",
    "cache": "임시 폴더의 쓰기 권한과 여유 공간, 원본 패키지의 지문을 확인하세요.",
    "build": "위의 pip·npm 또는 Next.js 출력을 확인하세요. 설치 경로는 사용하지 않았습니다.",
    "install": "설치 중단 점검을 실행하세요. 설치 경로를 지우지 말고 원래 설정과 같은 판으로 재시도하세요.",
    "cleanup": "임시 폴더 정리를 확인하세요. 설치를 시도했다면 먼저 설치 중단 점검을 실행하세요.",
    "stopped": "요청이 중단되었습니다. 설치를 시도했다면 먼저 설치 중단 점검을 실행하세요.",
}


class Stop(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise Stop(code)


def unique(rows):
    if len(rows) != len(dict(rows)):
        raise ValueError("duplicate")
    return dict(rows)


def read(path, limit, code):
    require(path.is_absolute() and path.resolve(strict=True) == path, code)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit, code)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), code)
        body = stream.read(limit + 1)
        require(len(body) == info.st_size, code)
        return body


def write(path, body):
    # Destinations belong to a freshly created private temporary directory.
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(body)


def cache_path(name, data):
    if re.fullmatch(r"wheels/[a-zA-Z0-9_][a-zA-Z0-9_+.-]*\.whl", name):
        return Path(name)
    require(re.fullmatch(r"npm/(?:[a-zA-Z0-9_@.+-]+/)+[a-zA-Z0-9_.+-]+\.tgz", name)
            and not {"", ".", ".."}.intersection(name.split("/")), "kit")
    key = sha512(data).hexdigest()
    return Path("npm/_cacache/content-v2/sha512") / key[:2] / key[2:4] / key[4:]


def unpack(bundle, destination=None):
    """Never extract archive-supplied paths. Verify every package even for preflight."""
    items = bundle.infolist()
    require(2 <= len(items) <= 90 and len(items) == len(set(bundle.namelist()))
            and all(i.filename == i.orig_filename and i.compress_type == ZIP_STORED
                    and i.external_attr >> 16 == stat.S_IFREG | 0o600 and not i.flag_bits & 1 for i in items)
            and 0 < bundle.getinfo("meta.json").file_size <= 128 << 10, "kit")
    raw = bundle.read("meta.json")
    require(sha256(raw).hexdigest() == INDEX, "kit")
    meta = json.loads(raw, object_pairs_hook=unique)
    packages = meta.pop("packages")
    require(meta.keys() == {"release", "target", "edition", "sums_sha256", "installer_sha256"}
            and meta["release"] == VERSION and meta["target"] in CPUS and meta["edition"] in PYTHON
            and DIGEST.fullmatch(meta["sums_sha256"]) and DIGEST.fullmatch(meta["installer_sha256"])
            and set(bundle.namelist()) == {"__main__.py", "meta.json"} | {"data/" + k for k in packages}, "kit")
    names, paths = set(), set()
    for pin, entry in packages.items():
        size, name = entry["size"], entry["member"]
        member = bundle.getinfo("data/" + pin)
        require(DIGEST.fullmatch(pin) and type(size) is int and 0 < size == member.file_size <= 80 << 20, "kit")
        data = bundle.read(member)
        require(sha256(data).hexdigest() == pin, "kit")
        path = cache_path(name, data)
        require(path not in paths and name not in names, "kit")
        paths.add(path)
        names.add(name)
        if destination:
            write(destination / path, data)
    python = sum(path.parts[0] == "wheels" for path in paths)
    require(python == PYTHON[meta["edition"]] and len(paths) - python == 68, "kit")
    return dict(meta, python=python, npm=68)


def snapshot(prepared, scratch, meta):
    """Copy only pinned inputs, never import any code from the caller's working tree."""
    require(prepared.resolve(strict=True) == prepared and prepared.is_dir()
            and prepared.stat().st_uid == os.getuid() and not prepared.stat().st_mode & 0o077, "prepared")
    sums = read(prepared / "SHA256SUMS", 128 << 10, "prepared")
    require(sha256(sums).hexdigest() == meta["sums_sha256"], "prepared")
    rows = sums.decode().splitlines()
    require(len(rows) == 500 + (meta["edition"] == "google"), "prepared")
    for line in rows:
        pin, name = line.split("  ", 1)
        require(DIGEST.fullmatch(pin) and not Path(name).is_absolute() and "\\" not in name
                and not {"", ".", ".."}.intersection(name.split("/")), "prepared")
        body = read(prepared / name, 32 << 20, "prepared")
        require(sha256(body).hexdigest() == pin, "prepared")
        if name.startswith("source/"):
            write(scratch / name, body)
    return scratch / "source"


def host(target):
    require(os.geteuid() == os.getuid() != 0 and platform.machine() == CPUS[target], "host")
    if target.startswith("ubuntu"):
        release = platform.freedesktop_os_release()
        require(sys.platform == "linux" and release.get("ID") == "ubuntu"
                and release.get("VERSION_ID") == "24.04", "host")
    else:
        require(sys.platform == "darwin", "host")


def local_socket():
    # Do not implicitly switch a remote deployment to a local Docker context.
    endpoint = os.environ.get("DOCKER_HOST")
    context = os.environ.get("DOCKER_CONTEXT")
    require(context in (None, "", "default", "desktop-linux"), "docker")
    if not endpoint:
        endpoint = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, timeout=15).strip()
    require(endpoint.startswith("unix:///") and Path(endpoint[7:]).is_socket(), "docker")
    return endpoint


def environment(tmp, endpoint):
    paths = os.environ.get("PATH", os.defpath).split(os.pathsep)
    require(all(os.path.isabs(entry) for entry in paths), "tools")
    env = dict(PATH=os.pathsep.join(paths), HOME=str(tmp), TMPDIR=str(tmp), LANG="C.UTF-8",
               PYTHONDONTWRITEBYTECODE="1", PIP_CONFIG_FILE=os.devnull, PIP_NO_CACHE_DIR="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INDEX="1", PIP_FIND_LINKS=(tmp / "wheels").as_uri(),
               NEXT_TELEMETRY_DISABLED="1", npm_config_cache=str(tmp / "npm"), npm_config_offline="true",
               npm_config_userconfig=os.devnull, npm_config_audit="false", npm_config_fund="false")
    if endpoint:
        env["DOCKER_HOST"] = endpoint
    return env


@contextmanager
def isolated(tmp, endpoint, source):
    # Children may write progress. Reserve stdout for the single final receipt.
    env = environment(tmp, endpoint)
    before, cwd, paths = dict(os.environ), Path.cwd(), sys.path[:]
    saved = os.dup(1)
    try:
        os.environ.clear()
        os.environ.update(env)
        os.chdir(tmp)
        sys.path.insert(0, str(source / "scripts/deploy"))
        os.dup2(2, 1)
        import deploy
        yield deploy
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)
        sys.path[:] = paths
        os.chdir(cwd)
        os.environ.clear()
        os.environ.update(before)


def tools():
    import ensurepip
    import venv
    binaries = {name: shutil.which(name) for name in ("node", "npm")}
    require(ensurepip.version() and callable(venv.EnvBuilder) and all(binaries.values()), "tools")
    version = subprocess.check_output([binaries["node"], "--version"], timeout=15, text=True).strip()
    require(re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", version), "tools")
    major, minor, _ = map(int, version[1:].split("."))
    require((major == 24 and minor >= 15) or major == 26, "tools")
    return binaries


def profile_for(args, tmp, source, meta, deploy):
    system = meta["target"].split("-")[0]
    if args.action == "build-check":
        settings = source / "config/deployment" / ("institution-" + system + ".example.json")
        raw = json.loads(settings.read_bytes())
        raw.update(runner_image="registry.example.invalid/lab@sha256:" + "a" * 64,
                   install_dir=str(tmp / "trial"), google_client_enabled=meta["edition"] == "google",
                   web_url="https://web.example.invalid", api_url="https://api.example.invalid")
        data = json.dumps(raw).encode()
    else:
        data = read(args.profile, 65536, "profile")
    file = tmp / "profile.json"
    write(file, data)
    profile = deploy.load_profile(file)
    root = Path(profile["install_dir"])
    require(profile["platform"] == system and profile["deployment"] == "institution"
            and profile.get("http_server") == "uvicorn-asgi"
            and profile.get("instructor_assignment_languages") == "python"
            and not (profile.get("google_client_enabled") and meta["edition"] != "google")
            and root.resolve(strict=False) == root and not root.is_relative_to(args.prepared)
            and not args.prepared.is_relative_to(root), "profile")
    if args.action != "build-check":
        require(not root.is_relative_to(tmp) and not tmp.is_relative_to(root)
                and not args.profile.is_relative_to(root) and not args.kit.resolve().is_relative_to(root)
                and len(os.fsencode(root / "run/control.sock")) <= 100
                and all("classroom.example.edu" not in profile[k].lower() for k in ("web_url", "api_url")), "profile")
    return profile


def trial(deploy, source, profile, binaries):
    root = Path(profile["install_dir"])
    root.mkdir(mode=0o700)
    deploy.write_json(root / "deployment.json", profile)
    manifest = deploy.copy_source(source, root / "source")
    deploy.require_google_runtime(profile, root / "source", manifest)
    for name in (*deploy.RUNTIME_DIRECTORIES, "data"):
        (root / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, text in deploy.render_installation(profile, root / "source", root).items():
        deploy.write_private(root / name, text)
    wheel = deploy._server_wheel(manifest)
    require(wheel, "prepared")
    deploy.build_runtime(root, profile, wheel, binaries)
    return deploy.web_runtime_digest(root)


def operate(args, tmp, result):
    cache = tmp if args.action in ("build-check", "install") else None
    with ZipFile(args.kit) as bundle:
        result.update(unpack(bundle, cache))
    if args.action == "verify":
        return dict(status="verified")
    result["code"] = "host"
    host(result["target"])
    result["code"] = "prepared"
    source = snapshot(args.prepared, tmp, result)
    result["code"] = "docker"
    endpoint = None if args.action == "build-check" else local_socket()
    result["code"] = "tools"
    with isolated(tmp, endpoint, source) as deploy:
        result["code"] = "profile"
        profile = profile_for(args, tmp, source, result, deploy)
        result["code"] = "tools"
        binaries = tools()
        if args.action == "build-check":
            result["code"] = "build"
            return dict(status="built", web_sha256=trial(deploy, source, profile, binaries))
        result["code"] = "preflight"
        _, checks = deploy._probe_prerequisites(profile)
        require(checks["digest_verified"] and checks["runner_platform"] == "linux/" + result["target"].split("-")[1],
                "preflight")
        if args.action == "preflight":
            return dict(status="checked", **checks)
        result["code"] = "install"
        done = deploy.install(profile, source, for_restore=args.for_restore)
        require(done["status"] in {"installed", "already-installed"} and done["started"] is False, "install")
        pending = done.get("restore_pending", False)
        _, state = deploy.installed(profile, allow_pending=pending)
        deploy.verify_installed_web(Path(profile["install_dir"]), state)
        return dict(status=done["status"], restore_pending=pending, web_sha256=state["web_runtime_sha256"])


def input_path(name):
    # The shipped guide uses "$PWD/../classroom.local" from the source directory.
    path = Path(name).absolute()
    if ".." in path.parts and path.resolve(strict=False) == Path(os.path.abspath(path)):
        return Path(os.path.abspath(path))
    return path


def main():
    cli = ArgumentParser(description="기관 평가판 · 외부 패키지 저장소 없이 설치", allow_abbrev=False)
    cli.add_argument("action", choices=("verify", "build-check", "preflight", "install"))
    cli.add_argument("--prepared", type=input_path, help="검증한 Autograde-Institution-Python 폴더")
    cli.add_argument("--profile", type=input_path, help="기관 설정 (기본값은 준비 폴더의 classroom.local)")
    cli.add_argument("--for-restore", action="store_true", help="설치 후 복원 대기")
    args = cli.parse_args()
    args.kit = Path(sys.argv[0]).absolute()
    if args.action in ("preflight", "install") and args.prepared and args.profile is None:
        args.profile = args.prepared / "classroom.local"
    if (bool(args.prepared) != (args.action != "verify")
            or bool(args.profile) != (args.action in ("preflight", "install"))
            or (args.for_restore and args.action != "install")):
        cli.error("verify는 인수 없이, build-check는 --prepared만, preflight와 install은 --prepared와 필요시 --profile을 지정하세요.")
    if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error("python3.12 -ISB 로 실행하세요.")
    os.umask(0o077)
    receipt = dict(action=args.action, ok=False, code="kit", service_started=False,
                   restore_pending=False, production_approved=False, redistribution_approved=False)
    scratch = None
    try:
        with TemporaryDirectory(prefix="ag-portal-") as folder:
            scratch = Path(folder).resolve(strict=True)
            info = operate(args, scratch, receipt)
        receipt.update(info, ok=True)
        del receipt["code"]
    except Stop as error:
        receipt["code"] = str(error)
    except KeyboardInterrupt:
        receipt["code"] = "stopped"
    except OSError as error:
        if scratch is None or error.errno in (28, 69, 122):
            receipt["code"] = "cache"
    except (ValueError, RuntimeError, TypeError, KeyError, ImportError, AttributeError,
            EOFError, RecursionError, subprocess.SubprocessError, BadZipFile):
        pass
    receipt["temporary_removed"] = scratch is None or not os.path.lexists(scratch)
    if not receipt["temporary_removed"]:
        receipt.update(ok=False, code="cleanup")
    if not receipt["ok"]:
        receipt["message"] = HELP[receipt["code"]]
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
