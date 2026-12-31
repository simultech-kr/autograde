"""One explicit installation step per invocation. Run only from a reviewed standalone PYZ."""
import argparse
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import fcntl
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from scripts.delivery_signature.verify import _regular, _unique
from scripts.deploy.installation_profile import validate_profile, render_installation, RUNTIME_DIRECTORIES
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import offline_install as original
from scripts.portal_installer.install_diagnosis import Diagnosis

CHECKPOINT = ".autograde-install-assist.json"
BUILD_DIRS = (".venv", "source/web/node_modules", "source/web/.next")
INPUT_ERROR = "원본 설치 파일과 CPU, 준비 폴더의 권한 및 classroom.local 설정을 확인하세요."
GENERATED = "기존 설치 설정이 변경됐습니다. 수정한 파일을 보존하고 최초 설정과 대조하세요."
PROTECTED = "수업 자료나 운영 기록이 있거나 설치 상태가 다릅니다. 기존 파일을 보존하고 운영 담당자에게 확인하세요."
CHANGED = "실패 직후의 빌드 파일 또는 재시도 기록과 다릅니다. 기존 경로를 유지하고 별도 경로에 새로 설치하세요."


class Interrupted(Exception):
    def __init__(self, code, message, stage="input"):
        self.detail = dict(code=code, message=message, stage=stage)
        super().__init__(code)


def require(ok, code="input", message=INPUT_ERROR):
    if not ok:
        raise Interrupted(code, message)


def _read(path, limit):
    with _regular(path) as (file, size):
        require(0 < size <= limit)
        data = file.read(limit + 1)
        require(len(data) == size)
        return data


def _object(data):
    value = json.loads(data, object_pairs_hook=_unique)
    require(type(value) is dict)
    return value


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _private(path):
    require(path.is_dir() and path.resolve(strict=True) == path)
    mode = path.stat()
    require(mode.st_uid == os.getuid() and not mode.st_mode & 0o077)


@contextmanager
def lock(directory):
    """Directory descriptors survive atomic replacement of JSON files by the installer."""
    require(directory.resolve(strict=True) == directory)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Interrupted("busy", "같은 경로에서 다른 설치 작업이 진행 중입니다. 끝난 뒤 상태를 다시 확인하세요.")
        require(os.path.samestat(directory.lstat(), os.fstat(fd)))
        yield fd
    finally:
        os.close(fd)


def _only(kit, pattern):
    found = list(kit.glob(pattern))
    require(len(found) == 1, "kit", "압축을 푼 설치판 한 개만 있는 폴더를 지정하세요.")
    return found[0]


@dataclass(frozen=True)
class Kit:
    launcher: bytes
    archive: Path
    runtime: Path
    edition: str
    arch: str
    image: str
    manifest: str
    config: bytes = b""
    files: dict | None = None
    seal: bytes = b""


def load_kit(directory, installer_pin, manifests, setup):
    require(directory.is_dir() and directory.resolve(strict=True) == directory)
    launcher = _read(directory / "Autograde-Install.pyz", 4 << 20)
    require(sha256(launcher).hexdigest() == installer_pin, "installer_changed", "설치기 지문이 다릅니다. 검증한 원본으로 교체하세요.")
    archive = _only(directory, "Autograde-Portal-*.zip")
    runtime = _only(directory, "Autograde-Runtime-*.zip")
    # Validate ZIPs, CPU, release and the inner server and grader before running any code.
    inputs = original.media.load(archive, runtime)
    fields = (launcher, archive, runtime, inputs.edition, inputs.arch, inputs.image, manifests[inputs.edition])
    if not setup:
        return Kit(*fields), None
    files = original._files(inputs)
    config = _read(setup / original.PROFILE, 65536)
    profile = original._read_setup(setup, inputs, files)
    require(_json(_object(config)) == _json(profile), "profile_changed", "점검 중 설정이 바뀌었습니다.")
    root = original._check_config(profile, inputs, setup)
    require(not directory.is_relative_to(root) and not root.is_relative_to(directory),
            "overlap", "설치 경로를 배포 자료 폴더와 분리하세요.")
    return Kit(*fields, config, files, original._seal(inputs)), validate_profile(profile)


def _files_equal(file, expected):
    try:
        return _read(file, len(expected)) == expected
    except (OSError, ValueError, Interrupted):
        return False


def _check_source(root, manifest):
    source = root / "source"
    require(source.resolve(strict=True) == source and source.is_dir(), "source_changed", PROTECTED)
    known = ".autograde-source-manifest.json"
    require(_object(_read(source / known, 4 << 20)) == manifest, "source_changed", PROTECTED)
    for key, digest in manifest.items():
        with _regular(source / key) as (stream, size):
            require(size <= 64 << 20 and file_digest(stream, "sha256").hexdigest() == digest, "source_changed",
                    "처음 설치한 프로그램과 파일 내용이 다릅니다. 원본 대조 후 새 경로를 사용하세요.")
    # Refuse extra configuration and executable files next to the release.
    allowed = set(manifest) | {known}
    for base, dirs, names in os.walk(source, onerror=_abort_walk):
        parent = Path(base)
        for directory in dirs[:]:
            path = parent / directory
            require(not path.is_symlink(), "source_changed", PROTECTED)
            if path.relative_to(root).as_posix() in BUILD_DIRS:
                dirs.remove(directory)
        require(all((parent / name).relative_to(source).as_posix() in allowed for name in names),
                "source_changed", PROTECTED)


def _abort_walk(error):
    raise error


def _workspace(root):
    """Identify only generated build trees, without following venv or npm links."""
    check = sha256()
    device = root.stat().st_dev
    for key in BUILD_DIRS:
        folder = root / key
        if not os.path.lexists(folder):
            continue
        require(folder.is_dir() and folder.resolve(strict=True) == folder, "build_changed", CHANGED)
        for base, dirs, names in os.walk(folder, onerror=_abort_walk):
            dirs.sort()
            for name in ["", *sorted(dirs + names)]:
                path = Path(base) / name
                mode = path.lstat()
                require(mode.st_uid == os.getuid() and mode.st_dev == device, "build_changed", CHANGED)
                record = [str(path.relative_to(root)), mode.st_mode, mode.st_ino, mode.st_size, mode.st_mtime_ns]
                if stat.S_ISLNK(mode.st_mode):
                    inside_npm = key == "source/web/node_modules" and path.resolve().is_relative_to(folder)
                    venv_link = key == ".venv" and (
                        (path == folder / "lib64" and path.resolve(strict=True) == folder / "lib")
                        or (path.parent == folder / "bin" and re.fullmatch(r"python(?:3(?:\.\d+)?)?", path.name)
                            and path.samefile(sys.executable))
                    )
                    require(inside_npm or venv_link, "build_changed", CHANGED)
                    record.append(os.readlink(path))
                elif stat.S_ISREG(mode.st_mode):
                    require(mode.st_nlink == 1, "build_changed", CHANGED)
                    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
                        info = os.fstat(stream.fileno())
                        require(os.path.samestat(mode, info) and stat.S_ISREG(info.st_mode), "build_changed", CHANGED)
                        record.append(file_digest(stream, "sha256").hexdigest())
                else:
                    require(stat.S_ISDIR(mode.st_mode), "build_changed", CHANGED)
                check.update(_json(record) + b"\n")
    return check.hexdigest()


def _snapshot(kit, profile, root):
    """No live data, no upgrade or restore, no foreign files, same release and exact rendered settings."""
    _private(root)
    require(_json(_object(_read(root / "deployment.json", 65536))) == _json(profile), "profile_changed",
            "설치 설정이 최초 실행과 다릅니다. 원래 classroom.local을 확인하세요.")
    record = _object(_read(root / "installation.json", 4 << 20))
    require(record.get("status") == "failed" and not record.get("for_restore"), "protected", PROTECTED)
    manifest = record["source_manifest"]
    require(sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == kit.manifest
            and record["release_id"] == profile["installation_id"] + "-" + kit.manifest[:16], "source_changed", PROTECTED)
    for key in ("data", "run", "logs", "config", "ide"):
        directory = root / key
        require(directory.is_dir() and directory.resolve(strict=True) == directory, "protected", PROTECTED)
    require(not any((root / "data").iterdir()) and not any((root / "logs").iterdir()), "protected", PROTECTED)
    require(all(not p.is_symlink() and p.is_dir() and p.relative_to(root).as_posix() in RUNTIME_DIRECTORIES
                for p in (root / "run").rglob("*")), "protected", PROTECTED)
    require({p.name for p in root.iterdir()} <= {
        "installation.json", "deployment.json", "source", "run", "logs", "data", "config", "ide", ".venv", "pilot.csv"
    }, "protected", PROTECTED)
    _check_source(root, manifest)
    rendered = render_installation(profile, root / "source", root)
    for name, body in rendered.items():
        require(_files_equal(root / name, body.encode()), "generated_changed", GENERATED)
    for prefix in ("config", "ide"):
        require(all(p.relative_to(root).as_posix() in rendered for p in (root / prefix).iterdir()),
                "generated_changed", GENERATED)
    return dict(release=original.media.RELEASE, edition=kit.edition, arch=kit.arch,
                profile=sha256(_json(profile)).hexdigest(), record=sha256(_json(record)).hexdigest(),
                device=root.stat().st_dev, inode=root.stat().st_ino, build=_workspace(root))


def inspect(kit, profile, setup):
    root = Path(profile["install_dir"])
    if not os.path.lexists(root):
        require(not os.path.lexists(setup / CHECKPOINT), "build_changed",
                "다른 설치 경로의 재시도 기록이 있습니다. 기존 준비 폴더를 보존하고 새 폴더에서 준비하세요.")
        return "new"
    _private(root)
    state = _object(_read(root / "installation.json", 4 << 20))
    if state.get("status") == "installed":
        require(_json(_object(_read(root / "deployment.json", 65536))) == _json(profile)
                and state.get("release_id") == profile["installation_id"] + "-" + kit.manifest[:16],
                "protected", PROTECTED)
        return "already_installed"
    require(state.get("status") != "preparing", "busy", "설치 중이거나 중단된 상태입니다. 실행 여부를 먼저 확인하세요.")
    snapshot = _snapshot(kit, profile, root)
    require(_files_equal(setup / CHECKPOINT, _json(snapshot)), "build_changed", CHANGED)
    return "retry_available"


def _environment(kit, setup, root):
    """Do not forward operator credentials, shell startup or remote Docker settings."""
    directories = os.environ.get("PATH", os.defpath).split(os.pathsep)
    private = [p for p in (kit.archive.parent, setup, root) if p]
    for entry in directories:
        require(os.path.isabs(entry) and not any(Path(entry).resolve().is_relative_to(p) for p in private),
                "path", "절대 경로만 포함한 설치 전용 PATH를 사용하세요. 배포·설치 폴더는 제외하세요.")
    for name in ("node", "npm", "git", "nginx", "openssl", "docker", "python3", "python3.12"):
        exe = shutil.which(name)
        if exe:
            require(not any(Path(exe).resolve(strict=True).is_relative_to(p) for p in private),
                    "path", "설치 도구의 연결 대상이 배포·준비·설치 폴더 밖에 있어야 합니다.")
    require(os.environ.get("DOCKER_HOST", "") in ("", "unix:///var/run/docker.sock")
            and os.environ.get("DOCKER_CONTEXT", "") in ("", "default"), "docker",
            "기본 로컬 Docker를 사용하는 설치 계정에서 실행하세요.")
    return dict(PATH=os.pathsep.join(directories), LANG="C.UTF-8", LC_ALL="C.UTF-8")


def _stream(command, env, descriptors):
    """Consume both pipes concurrently. No command output is persisted or forwarded."""
    diagnosis = Diagnosis()
    stdout = bytearray()
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          pass_fds=tuple(descriptors), cwd="/", env=env) as proc, selectors.DefaultSelector() as poll:
        poll.register(proc.stdout, selectors.EVENT_READ)
        poll.register(proc.stderr, selectors.EVENT_READ)
        while poll.get_map():
            for key, _ in poll.select():
                part = os.read(key.fd, 8192)
                if not part:
                    poll.unregister(key.fileobj)
                elif key.fileobj is proc.stderr:
                    diagnosis.feed(part)
                elif len(stdout) <= 65536:
                    stdout.extend(part)
        if proc.wait():
            raise Interrupted(**diagnosis.finish())
    require(0 < len(stdout) <= 65536, "receipt", "설치 도구의 완료 응답을 확인하지 못했습니다.")
    return _object(bytes(stdout))


def invoke(kit, action, setup, root, descriptors):
    env = _environment(kit, setup, root)
    with TemporaryDirectory(prefix="ag-assist-") as tmp:
        directory = Path(tmp).resolve(strict=True)
        program = directory / "Autograde-Install.pyz"
        _write(program, kit.launcher)
        args = [sys.executable, "-ISB", program, action, "--archive", kit.archive, "--runtime", kit.runtime]
        if setup:
            # An editor need not respect flock. Pass only the originally validated bytes.
            frozen = directory / "setup"
            original.portal.prepare(kit.files, frozen)
            _write(frozen / original.PROFILE, kit.config)
            _write(frozen / original.SEAL, kit.seal)
            require(_files_equal(setup / original.PROFILE, kit.config), "profile_changed", "점검 중 설정이 바뀌었습니다.")
            args += ["--directory", frozen]
        reply = _stream(args, dict(env, TMPDIR=str(directory), HOME=str(directory)), descriptors)
    want = dict(ok=True, action=action, release=original.media.RELEASE, edition=kit.edition, arch=kit.arch,
                image=kit.image, installed=action == "install", offline=True, ready=True, temporary_removed=True)
    if action != "build-check":
        want.update(status="checked" if action == "preflight" else "installed",
                    service_started=False, production_approved=False)
    require(_json(reply) == _json(want), "receipt", "설치 판과 결과가 다릅니다. 기존 설치 상태를 확인하세요.")


CHECK_ERRORS = (OSError, ValueError, TypeError, AttributeError, KeyError, BadZipFile,
                RecursionError, subprocess.SubprocessError, RuntimeError, OverflowError)


def _remember_failure(kit, profile, setup, root, previous):
    # Only an explicitly run, completely stopped failed install can issue this checkpoint.
    # Ignore incomplete copies and never authorize a retry when the metadata cannot be read.
    marker = setup / CHECKPOINT
    try:
        snapshot = _json(_snapshot(kit, profile, root))
        if previous is None:
            _write(marker, snapshot)
        else:
            with TemporaryDirectory(dir=setup) as temp:
                pending = Path(temp) / "checkpoint"
                _write(pending, snapshot)
                require(_files_equal(marker, previous), "build_changed", CHANGED)
                os.replace(pending, marker)
        return _files_equal(marker, snapshot)
    except (Interrupted, *CHECK_ERRORS):
        return False


def perform(args, installer_pin, manifests):
    setup = args.directory
    if not setup:
        kit, _ = load_kit(args.kit, installer_pin, manifests, None)
        invoke(kit, "build-check", None, None, [])
        return "built"
    _private(setup)
    with ExitStack() as guard:
        descriptors = [guard.enter_context(lock(setup))]
        kit, profile = load_kit(args.kit, installer_pin, manifests, setup)
        root = Path(profile["install_dir"])
        config = kit.config
        require(_files_equal(setup / original.PROFILE, config), "profile_changed", "점검 중 설정이 바뀌었습니다.")
        if os.path.lexists(root):
            _private(root)
            descriptors.append(guard.enter_context(lock(root)))
        elif args.action == "install":
            # Protect fresh installs from a second setup pointing to the same new destination.
            ancestor = next(p for p in root.parents if p.exists())
            descriptors.append(guard.enter_context(lock(ancestor)))
        state = inspect(kit, profile, setup)
        if args.action == "inspect":
            return state
        if state == "already_installed":
            raise Interrupted("already_installed", "이미 설치된 서버입니다. 설치를 반복하지 않고 상태를 유지합니다.")
        expected = "new" if args.action == "install" else "retry_available"
        require(state == expected, "action", "신규 설치와 재시도를 구분하세요. inspect로 먼저 상태를 확인하세요.")
        marker = setup / CHECKPOINT
        previous = None
        if expected == "new":
            require(not os.path.lexists(marker), "build_changed", CHANGED)
        else:
            previous = _read(marker, 4096)
        invoke(kit, "preflight", setup, root, descriptors)
        require(_files_equal(setup / original.PROFILE, config), "profile_changed", "점검 중 설정이 바뀌었습니다.")
        require(inspect(kit, profile, setup) == expected, "protected", PROTECTED)
        try:
            invoke(kit, "install", setup, root, descriptors)
        except Interrupted as exc:
            if exc.detail["code"] != "receipt" and _remember_failure(kit, profile, setup, root, previous):
                exc.detail["message"] += " 조치 후 inspect로 확인하고 retry를 실행하세요."
            raise
        require(_files_equal(setup / original.PROFILE, config)
                and inspect(kit, profile, setup) == "already_installed", "receipt", PROTECTED)
        if previous is not None and _files_equal(marker, previous):
            marker.unlink()
        return "installed"


SUCCESS = {
    "built": "임시 빌드를 마쳤습니다. 서버를 설치하거나 시작하지 않았습니다.",
    "new": "새 설치 경로입니다. 채점기 등록과 설정을 확인한 뒤 install을 실행하세요.",
    "retry_available": "실패 당시와 설정 및 작업 파일이 같습니다. 원인을 조치한 뒤 retry를 실행할 수 있습니다.",
    "already_installed": "설치 완료 기록이 있습니다. 기동 여부는 운영 도구의 status에서 확인하세요.",
    "installed": "설치를 마쳤습니다. 서버는 정지 상태입니다. START.html에서 첫 관리자 등록으로 진행하세요.",
}


def main(installer_pin, manifests, argv=None):
    cli = argparse.ArgumentParser(allow_abbrev=False, description="Ubuntu 수업 서버 설치 · 실패 진단과 명시적 재시도")
    cli.add_argument("action", choices=("inspect", "build-check", "install", "retry"))
    cli.add_argument("--kit", type=lambda x: Path(x).absolute(), required=True, help="ZIP을 푼 폴더")
    cli.add_argument("--directory", type=lambda x: Path(x).absolute(), help="준비한 classroom-setup 폴더")
    cli.add_argument("--json", action="store_true", help="개인정보를 제외한 지원용 응답 한 건")
    args = cli.parse_args(argv)
    if bool(args.directory) != (args.action != "build-check"):
        cli.error("build-check를 제외한 단계에는 --directory를 지정하세요.")
    if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        cli.error("python3.12 -ISB Autograde-Install-Assist.pyz 로 실행하세요.")
    os.umask(0o077)
    report = dict(schema="autograde.install-assist.v1", action=args.action, release=original.media.RELEASE,
                  ok=False, production_approved=False)
    try:
        code = perform(args, installer_pin, manifests)
        report.update(ok=True, code=code, message=SUCCESS[code], stage=args.action)
    except Interrupted as exc:
        report.update(exc.detail)
    except CHECK_ERRORS:
        report.update(code="input", stage="input", message=INPUT_ERROR)
    if args.json:
        print(_json(report).decode("utf-8"))
    else:
        label = "완료" if report["ok"] else "확인 필요"
        print(f'{label} · {report["stage"]} · {report["code"]}\n{report["message"]}')
    return 0 if report["ok"] else 1
