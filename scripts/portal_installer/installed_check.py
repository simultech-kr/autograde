"""Compare an Ubuntu classroom installation to a trusted release manifest.

No installed Python or deployment script is loaded. This covers the fixed
source snapshot and the installed autograde/ wheel payload. Generated web
outputs, bytecode contents, dependencies, settings, accounts, classroom data,
running processes and recovery readiness are outside this check.
"""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import re
import stat
from zipfile import BadZipFile, ZipFile
import zlib

if __package__:
    from autograde import operations_identity as identity
else:  # Standalone recipient zipapp, with no site-packages.
    import operations_identity as identity


_WHEEL = re.compile(r"release/school_autograde-[0-9][0-9A-Za-z.+!_]*-py3-none-any\.whl")
_CACHE = re.compile(r"(.+)\.cpython-312(?:\.opt-[12])?\.pyc")
_PACKAGE = ".venv/lib/python3.12/site-packages/autograde"
_HOST = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "amd64"}
_LIMIT = 32 << 20
_require = identity._require
_stamp = identity._stamp


def _folder(stack, parent, name):
    # identity._directory uses O_PATH on Linux. A readable descriptor is
    # needed for scandir and for the shared installation lock.
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    stack.callback(os.close, fd)
    info = os.fstat(fd)
    _require(info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    return fd


def _regular(info):
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= _LIMIT
             and info.st_uid == os.geteuid() and not info.st_mode & 0o022)


def _content(parent, name, info, expected):
    _regular(info)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        _require(_stamp(os.fstat(fd)) == _stamp(info))
        raw = stream.read(info.st_size + 1)
        _require(len(raw) == info.st_size and _stamp(os.fstat(fd)) == _stamp(info))
    _require(sha256(raw).hexdigest() == expected)
    return raw


def _inventory(fd, files, *, source=False, wheel=None, verify=True):
    """Scan only approved descendants and never follow a link during traversal."""
    pending = set(files)
    folders = set()
    caches = set()
    for name in pending:
        folders.update(p.as_posix() for p in Path(name).parents)
        if name.endswith(".py"):
            caches.add((Path(name).parent / "__pycache__").as_posix())
    stamps, payload = {}, []

    def visit(base, parent):
        with os.scandir(parent) as entries:
            for item in entries:
                name = base + item.name
                info = identity._stat(parent, item.name)
                if source and name == identity._MANIFEST:
                    continue  # Held separately with installation.json.
                if source and name in ("web/.next", "web/node_modules"):
                    _require(stat.S_ISDIR(info.st_mode))
                    continue
                stamps[name] = _stamp(info)
                if stat.S_ISDIR(info.st_mode):
                    _require(name in folders or name in caches)
                    with ExitStack() as stack:
                        child = _folder(stack, parent, item.name)
                        _require(os.path.samestat(info, os.fstat(child)))
                        visit(name + "/", child)
                elif base[:-1] in caches:
                    match = _CACHE.fullmatch(item.name)
                    _require(match and (Path(base).parent / (match[1] + ".py")).as_posix() in files)
                    _regular(info)
                else:
                    _require(name in pending)
                    pending.remove(name)
                    _regular(info)
                    if verify:
                        raw = _content(parent, item.name, info, files[name])
                        if name == wheel:
                            payload.append(raw)

    visit("", fd)
    _require(not pending)
    return stamps, payload


def _package_files(wheel, manifest):
    """Only open the archive after hashing its actual bytes against the fixed catalog."""
    entries = {}
    with ZipFile(BytesIO(wheel)) as archive:
        for item in archive.infolist():
            if not item.filename.startswith("autograde/"):
                continue
            key = item.filename.removeprefix("autograde/")
            _require(not item.is_dir() and key not in entries and item.file_size <= _LIMIT
                     and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG))
            entries[key] = sha256(archive.read(item)).hexdigest()
    prefix = "src/autograde/"
    _require("__init__.py" in entries and
             entries == {k[len(prefix):]: v for k, v in manifest.items() if k.startswith(prefix)})
    return entries


def check(root: Path, *, arch: str, manifest_digest: str) -> dict:
    """The caller supplies a complete, independently verified release digest."""
    message = "설치판이 서버 CPU와 다릅니다. 서버용 파일을 다시 선택하세요."
    try:
        _require(arch in ("amd64", "arm64") and _HOST.get(platform.machine()) == arch)
        message = "설치 경로와 소유자, 설치 완료 여부와 갱신·복원 작업 상태를 확인하세요."
        import fcntl

        with ExitStack() as stack:
            parent = identity._installation(stack, Path(root))
            home = _folder(stack, parent, ".")
            fcntl.flock(home, fcntl.LOCK_SH | fcntl.LOCK_NB)
            run = _folder(stack, home, "run")
            _require(not identity._exists(run, "upgrade.json"))
            source = _folder(stack, home, "source")
            lock = os.open("installation.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=home)
            stack.callback(os.close, lock)
            _regular(os.fstat(lock))
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            record, state_stamp = identity._read(home, "installation.json")
            _require(_stamp(os.fstat(lock)) == state_stamp)
            message = "설치 기록과 납품판의 원본 목록이 다릅니다. 버전과 로그인 방식을 확인하세요."
            manifest, list_stamp = identity._read(source, identity._MANIFEST)
            _require(identity._digest(record, manifest) == manifest_digest)
            wheel, = [key for key in manifest if _WHEEL.fullmatch(key)]
            message = "설치 원본 파일의 내용이나 구성이 다릅니다. 원본 설치판을 대조하세요."
            before, payload = _inventory(source, manifest, source=True, wheel=wheel)
            expected = _package_files(payload.pop(), manifest)
            message = "설치된 Python 패키지와 배포 파일이 다릅니다. 설치 환경을 확인하세요."
            package = home
            for part in _PACKAGE.split("/"):
                package = _folder(stack, package, part)
            installed, _ = _inventory(package, expected)

            message = "검사 중 설치 파일이 변경됐습니다. 작업이 끝나면 다시 확인하세요."
            _require(before == _inventory(source, manifest, source=True, verify=False)[0])
            _require(installed == _inventory(package, expected, verify=False)[0])
            current = identity._installation(stack, Path(root))
            _require(os.path.samestat(os.fstat(current), os.fstat(home))
                     and os.path.samestat(os.fstat(source), identity._stat(home, "source"))
                     and os.path.samestat(os.fstat(run), identity._stat(home, "run"))
                     and not identity._exists(run, "upgrade.json")
                     and _stamp(identity._stat(home, "installation.json")) == state_stamp
                     and _stamp(identity._stat(source, identity._MANIFEST)) == list_stamp)
            for part in _PACKAGE.split("/"):
                current = _folder(stack, current, part)
            _require(os.path.samestat(os.fstat(package), os.fstat(current)))
            return dict(manifest_sha256=manifest_digest, wheel_sha256=manifest[wheel],
                        source_files=len(manifest), python_files=len(expected))
    except (OSError, TypeError, ValueError, KeyError, IndexError, RuntimeError, EOFError, ImportError,
            OverflowError, BadZipFile, zlib.error):
        raise ValueError(message) from None
