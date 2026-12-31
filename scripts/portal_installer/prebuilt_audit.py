"""Offline comparison of the installed source, wheel and prebuilt classroom web files.

The zipapp imports only its own checked modules. It neither loads the installed
application nor reads classroom databases, tokens or browser profiles.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import stat
import sys

if __package__:
    from . import installed_check as installed, prebuilt_files as web
else:
    import installed_check as installed
    import prebuilt_files as web

identity = installed.identity
require = identity._require
HELP = {
    "host": "Ubuntu 24.04 AMD64 서버에서 설치 계정과 Python 3.12를 사용하세요.",
    "location": "설치 기록이 있는 절대 경로와 설치 계정의 읽기 권한을 확인하세요.",
    "incomplete": "이전 설치가 실패했습니다. 설치 기록을 보존하고 설치 오류를 먼저 해결하세요.",
    "busy": "설치·갱신·복원 중에는 작업이 끝난 후 다시 확인하세요.",
    "source": "선택한 판과 설치 원본, Python 패키지를 원본 설치판과 대조하세요.",
    "web": "웹 파일이 이 사전 빌드와 일치하지 않습니다. 다른 빌드이거나 파일이 변경됐을 수 있습니다. 현재 설치를 유지하고 사용한 도구와 판을 확인하세요.",
    "changed": "점검 중 설치 기록이나 파일이 변경됐습니다. 작업이 끝난 후 다시 확인하세요.",
}


class Issue(ValueError):
    def __init__(self, stage):
        self.stage = stage
        super().__init__(HELP[stage])


def _inspect_web(folder, expected):
    """Compare the exact installed tree except for cache and per-installation keys."""
    web._check(web._REQUIRED <= expected.keys() and len(expected) <= web._COUNT)
    dirs = {Path(key).parent.as_posix() for key in expected}
    dirs = {parent.as_posix() for key in dirs for parent in (Path(key), *Path(key).parents)}
    files, seen = {}, {}
    size = 0

    def walk(fd, prefix="", *, reading):
        nonlocal size
        for path in os.scandir(fd):
            name = prefix + path.name
            before = identity._stat(fd, path.name)
            if name == "cache":
                require(stat.S_ISDIR(before.st_mode) and before.st_uid == os.geteuid()
                        and not before.st_mode & 0o022)
                continue
            stamp = identity._stamp(before)
            if reading:
                require(name not in seen)
                seen[name] = stamp
            else:
                require(seen.pop(name) == stamp)
            if name in dirs:
                with ExitStack() as stack:
                    child = installed._folder(stack, fd, path.name)
                    require(identity._stamp(os.fstat(child)) == stamp)
                    walk(child, name + "/", reading=reading)
            else:
                require(name in expected)
                installed._regular(before)
                if reading:
                    size += before.st_size
                    require(0 < before.st_size <= web._FILE and size <= web._MAX)
                    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                    with os.fdopen(os.open(path.name, flags, dir_fd=fd), "rb") as stream:
                        require(identity._stamp(os.fstat(stream.fileno())) == stamp)
                        data = stream.read(before.st_size + 1)
                        require(len(data) == before.st_size and identity._stamp(os.fstat(stream.fileno())) == stamp)
                        files[name] = data
            require(identity._stamp(identity._stat(fd, path.name)) == stamp)

    walk(folder, reading=True)
    require(files.keys() == expected.keys())
    web._validate(files)
    web._replace_keys(files, False)
    require(all(sha256(data).hexdigest() == expected[name] for name, data in files.items()))
    walk(folder, reading=False)
    require(not seen)
    return len(files)


def verify(root, edition, profiles):
    stage = "location"
    try:
        import fcntl

        profile = profiles[edition]
        with ExitStack() as stack:
            home = installed._folder(stack, identity._installation(stack, root), ".")
            try:
                fcntl.flock(home, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Issue("busy") from None
            run = installed._folder(stack, home, "run")
            if identity._exists(run, "upgrade.json"):
                raise Issue("busy")
            record, stamp = identity._read(home, "installation.json")
            if record["status"] == "failed":
                raise Issue("incomplete")
            if record["status"] in ("preparing", "restore-pending") or record.get("for_restore") is True:
                raise Issue("busy")
            require(record["status"] == "installed" and record.get("for_restore", False) is False)
            stage = "source"
            source = installed.check(root, arch="amd64", manifest_digest=profile["manifest_sha256"])
            stage = "web"
            fd = home
            for part in ("source", "web", ".next"):
                fd = installed._folder(stack, fd, part)
            count = _inspect_web(fd, profile["files"])
            stage = "changed"
            current = identity._installation(stack, root)
            require(os.path.samestat(os.fstat(home), os.fstat(current))
                    and not identity._exists(run, "upgrade.json")
                    and os.path.samestat(os.fstat(run), identity._stat(home, "run"))
                    and identity._stamp(identity._stat(home, "installation.json")) == stamp)
            for part in ("source", "web", ".next"):
                current = installed._folder(stack, current, part)
            require(os.path.samestat(os.fstat(fd), os.fstat(current)))
        return dict(ok=True, status="files-match", edition=edition, release=profile["release"],
                    web_files=count, source_files=source["source_files"], python_files=source["python_files"],
                    web_payload_sha256=profile["payload_sha256"], runtime_verified=False, production_approved=False)
    except Issue:
        raise
    except (OSError, ValueError, TypeError, KeyError, ImportError, RuntimeError, OverflowError, IndexError):
        raise Issue(stage) from None


class _Parser(ArgumentParser):
    def error(self, message):
        # Do not echo pasted account details or paths in command-line errors.
        self.exit(2, "설치 경로와 판을 한 번씩 지정하세요. 사용법은 Autograde-Check-Web.pyz --help로 확인하세요.\n")


def main(profiles):
    cli = _Parser(prog="Autograde-Check-Web.pyz", allow_abbrev=False, description="기존 설치의 원본·Python 패키지·웹 파일을 읽기 전용으로 대조합니다.")
    cli.add_argument("--root", required=True, type=Path, action="append")
    cli.add_argument("--edition", required=True, choices=sorted(profiles), action="append")
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
    if len(args.root) != 1 or len(args.edition) != 1:
        cli.error("duplicate")
    args.root, args.edition = args.root[0], args.edition[0]
    try:
        if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
                and sys.version_info[:2] == (3, 12) and sys.platform == "linux"
                and os.getuid() == os.geteuid() != 0 and platform.machine() == "x86_64"
                and platform.freedesktop_os_release().get("ID") == "ubuntu"
                and platform.freedesktop_os_release().get("VERSION_ID") == "24.04"):
            raise Issue("host")
        result = verify(args.root, args.edition, profiles)
        label = "표준판" if args.edition == "standard" else "Google 연동판"
        message = (f"{label} {result['release']} · 설치 원본, Python 패키지와 웹 파일 {result['web_files']}개가 일치합니다.\n"
                   "서비스 시작과 채점, 복원 확인은 별도로 진행하세요.")
    except (Issue, OSError) as exc:
        stage = exc.stage if isinstance(exc, Issue) else "host"
        message = HELP[stage]
        result = dict(ok=False, stage=stage, message=message, production_approved=False)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False) if args.json else message)
    return int(not result["ok"])
