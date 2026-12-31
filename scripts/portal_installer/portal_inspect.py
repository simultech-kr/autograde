"""Offline entry point shipped as Install-Check.pyz. Do not import site code."""
import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

from _policy import RELEASES, _check_build_tree, _service_config
from scripts.check_gradebook_site import KNOWN_ERRORS, _digest, _dir, _object, _read, require
from scripts.deploy.installation_profile import RUNTIME_DIRECTORIES, render_installation, validate_profile
from scripts.portal_installer.portal_failure import diagnose

MANIFEST = ".autograde-source-manifest.json"
MESSAGES = {
    "profile": "처음 사용한 설정 파일의 경로, 소유자, 기관용 Python 설정 및 선택한 판을 확인하세요.",
    "root": "설정의 설치 경로와 소유자 전용 권한을 확인하세요. 폴더를 만들거나 지우지 마세요.",
    "busy": "설치나 유지보수 작업이 진행 중입니다. 작업이 끝나면 다시 점검하세요.",
    "state": "설치 기록이 없거나 확인할 수 없습니다. 폴더를 보존하고 설치 담당자에게 문의하세요.",
    "profile_changed": "현재 설정이 최초 설치 기록과 다릅니다. 처음 사용한 파일을 찾고 두 설정을 대조하세요.",
    "upgrade": "갱신 기록이 있습니다. 신규 설치를 멈추고 해당 버전의 갱신 복구 절차를 확인하세요.",
    "restore": "백업 복원용 설치입니다. 신규 설치를 멈추고 복원 절차를 따르세요.",
    "installed": "설치 완료 기록이 있습니다. install을 반복하지 말고 원래 설치판에서 setup-status를 확인하세요.",
    "service": "서비스 실행 흔적이 있습니다. 운영 이력을 확인하고 신규 설치를 중단하세요.",
    "data": "데이터 폴더가 비어 있지 않습니다. 그대로 보존하고 수업 운영 이력을 확인하세요.",
    "record_mismatch": "선택한 버전과 판을 설치 기록에서 확인할 수 없습니다. 처음 받은 설치판을 확인하세요.",
    "source": "전달받은 원본의 경로, 프로그램 파일 목록 또는 지문이 맞지 않습니다. 검증된 원래 설치판을 확인하세요.",
    "snapshot": "설치 사본의 프로그램 파일 목록 또는 지문을 대조하지 못했습니다. 사본을 그대로 두고 지원을 요청하세요.",
    "paths": "작업 폴더의 권한·링크 또는 웹 설정을 확인하세요. 처음 설치할 때의 Python을 사용하세요.",
    "settings": "생성된 설정이 예상과 다릅니다. 설치 계정과 PATH를 확인하고 변경된 파일을 보존하세요.",
    "changed": "점검 도중 상태가 바뀌었습니다. 다른 작업의 종료를 확인한 후 다시 점검하세요.",
    "check_prerequisites": "중단된 신규 설치의 기록과 원본이 일치합니다. 실패 원인을 해결한 뒤 같은 설정으로 preflight를 진행하세요.",
}


class Stop(Exception):
    pass


@contextmanager
def step(code):
    try:
        yield
    except KNOWN_ERRORS + (OverflowError,):
        raise Stop(code) from None


@contextmanager
def folder(path):
    require(path.is_absolute() and path.resolve(strict=True) == path)
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and os.path.samestat(info, path.lstat()))
        yield fd
        require(os.path.samestat(info, path.lstat()) and info.st_ctime_ns == os.fstat(fd).st_ctime_ns)
    finally:
        os.close(fd)


def profile_at(path):
    # The documented profile path is "$PWD/../classroom.local".
    require(path.is_absolute() and path.resolve(strict=True) == Path(os.path.normpath(path)))
    with folder(path.parent.resolve(strict=True)) as parent:
        result = validate_profile(_object(_read(parent, path.name)))
    require(result["deployment"] == "institution" and result["platform"] in ("macos", "ubuntu"))
    require(result.get("http_server") == "uvicorn-asgi" and result.get("instructor_assignment_languages") == "python")
    return result


def existing(fd, name):
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    require(stat.S_ISDIR(info.st_mode))
    return True


def contents(fd, name):
    if not existing(fd, name):
        return set()
    with _dir(fd, name) as child:
        return set(os.listdir(child))


def no_activity(fd):
    names = contents(fd, "run")
    if "upgrade.json" in names:
        raise Stop("upgrade")
    if names.intersection(("supervisor.lock", "control.sock", "nginx.pid")):
        raise Stop("service")
    if existing(fd, "data"):
        with _dir(fd, "data") as data, os.scandir(data) as entries:
            if next(entries, None) is not None:
                raise Stop("data")


def program_files(fd, table, installed):
    # The original distribution also includes guides and profile examples.
    # Compare program directories only. Never traverse npm or Next output here.
    expected = {}
    for path in table:
        parts = path.split("/")
        if parts[0] in ("scripts", "src", "web", "release"):
            for index in range(1, len(parts)):
                expected.setdefault("/".join(parts[:index]), set()).add(parts[index])
    for name, names in expected.items():
        with _dir(fd, name) as current:
            extra = set(os.listdir(current)) - names
            if installed and name == "web":
                extra -= {"node_modules", ".next"}
            if "__pycache__" in extra and any(n.endswith(".py") for n in names):
                with _dir(current, "__pycache__") as cache:
                    for filename in os.listdir(cache):
                        info = os.stat(filename, dir_fd=cache, follow_symlinks=False)
                        require(filename.endswith(".pyc") and stat.S_ISREG(info.st_mode)
                                and info.st_nlink == 1 and info.st_uid == os.getuid())
                extra.remove("__pycache__")
            require(not extra)


def compare(fd, pin, *, installed=False):
    table = _object(_read(fd, MANIFEST, 128 << 10))
    require(_digest(table) == pin)
    # Paths are trusted only after the complete canonical manifest matches.
    program_files(fd, table, installed)
    for name, expected in table.items():
        require(sha256(_read(fd, name, 8 << 20)).hexdigest() == expected)
    require(_digest(_object(_read(fd, MANIFEST, 128 << 10))) == pin)


def paths(root, fd):
    for name in (*RUNTIME_DIRECTORIES, "config", "ide", "services", "source",
                 "source/web", "source/web/.next", "source/web/node_modules", ".venv", ".venv/bin", ".venv/lib"):
        if existing(fd, name):
            with _dir(fd, name):
                pass
    for name in (".venv", "source/web/.next"):
        if existing(fd, name):
            _check_build_tree(root, root / name, os.fstat(fd).st_dev)
    require(not any(n.startswith(".env") or n == ".npmrc" for n in contents(fd, "source/web")))


def check(args):
    with step("profile"):
        profile = profile_at(args.profile)
        require(not profile.get("google_client_enabled") or args.expect == "google")
        root = Path(profile["install_dir"])
        require(len(os.fsencode(root / "run/control.sock")) <= 100)
    with step("root"), folder(root) as fd:
        require(not os.fstat(fd).st_mode & 0o077)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("busy") from None
        with step("profile_changed"):
            deployment = _read(fd, "deployment.json", 128 << 10)
            require(_digest(_object(deployment)) == _digest(profile))
        with step("state"):
            record = _read(fd, "installation.json", 256 << 10)
            state = _object(record)
            if "upgrade.json" in contents(fd, "run"):
                raise Stop("upgrade")
            if state.get("status") == "restore-pending" or state.get("for_restore") is True:
                raise Stop("restore")
            if state.get("status") == "installed":
                raise Stop("installed")
            require(state.get("status") in ("preparing", "failed") and state.get("for_restore", False) is False)
        with step("paths"):
            no_activity(fd)
            paths(root, fd)
        with step("record_mismatch"):
            pin = RELEASES[args.release][args.expect]
            require(state["release_id"] == profile["installation_id"] + "-" + pin[:16])
            require(_digest(state["source_manifest"]) == pin)
        with step("source"), folder(args.source) as source:
            require(root != args.source and root not in args.source.parents and args.source not in root.parents)
            compare(source, pin)
            with step("snapshot"), _dir(fd, "source") as snapshot:
                compare(snapshot, pin, installed=True)
            with step("settings"):
                settings = render_installation(profile, root / "source", root)
                settings.update(_service_config(root, profile))
                for name, value in settings.items():
                    try:
                        os.stat(name, dir_fd=fd, follow_symlinks=False)
                    except FileNotFoundError:
                        continue  # The installer completes missing generated files.
                    require(_read(fd, name, 1 << 20) == value.encode())
            with step("changed"):
                no_activity(fd)
                require(_read(fd, "installation.json", 256 << 10) == record)
                require(_read(fd, "deployment.json", 128 << 10) == deployment and profile_at(args.profile) == profile)
    return "check_prerequisites"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "명령과 옵션을 확인하세요. 사용법은 --help로 확인할 수 있습니다.\n")


def main():
    cli = Parser(description="신규 설치 중단 점검 · 파일을 변경하거나 설치를 실행하지 않습니다.", allow_abbrev=False)
    subs = cli.add_subparsers(dest="action", required=True)
    inspect = subs.add_parser("inspect", help="설정과 설치 사본 대조", allow_abbrev=False)
    inspect.add_argument("--source", required=True, type=Path, help="전달받은 source 폴더의 절대 경로")
    inspect.add_argument("--profile", required=True, type=Path, help="최초 설정 파일의 절대 경로")
    inspect.add_argument("--release", required=True, choices=tuple(RELEASES))
    inspect.add_argument("--expect", required=True, choices=("standard", "google"))
    log = subs.add_parser("diagnose", help="표준 입력에서 실패한 설치 출력 한 건 분류", allow_abbrev=False)
    for command in (inspect, log):
        command.add_argument("--json", action="store_true", help="담당자 전달용 요약")
    args = cli.parse_args()
    if args.action == "inspect":
        try:
            code = check(args)
        except Stop as exc:
            code = exc.args[0]
        row = dict(code=code, message=MESSAGES[code], release=args.release, edition=args.expect,
                   ok=code == "check_prerequisites")
    else:
        row = diagnose(sys.stdin.buffer)
        row["ok"] = row["code"] not in ("unknown", "read_error", "output_limit")
    row.update(action=args.action, modified=False, started=False, production_approved=False)
    if args.json:
        print(json.dumps(row, sort_keys=True, ensure_ascii=False))
    else:
        print(row["message"])
        print("점검 코드 ·", row["code"], "· 설치 및 변경 없음")
    return 0 if row["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
