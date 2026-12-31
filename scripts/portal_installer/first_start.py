"""Read-only first administrator check for an existing classroom review installation."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import sys


STEPS = {
    "create": ("init-admin", "아직 등록하지 않았습니다. 설치 안내서의 첫 관리자 등록을 한 번 진행하세요."),
    "resume": ("init-admin", "첫 등록이 중단됐습니다. 빈 계정 DB를 유지하고 설치 안내서의 첫 관리자 등록부터 이어가세요."),
    "ready": ("start", "활성 관리자가 있습니다. 계정 등록을 건너뛰고 인증 설정과 시작 절차를 확인하세요. 첫 로그인에서 MFA도 확인하세요."),
    "restore-pending": ("restore", "복원용 설치입니다. 계정을 만들지 말고 백업 복원을 완료하세요."),
    "service-active": ("status", "서버가 사용 중이거나 통신 파일이 남아 있습니다. 운영 도구의 status로 먼저 확인하세요."),
    "review": ("review", "설치판·설정·기존 계정 또는 작업 상태를 확인하세요. 기존 파일을 보존하고 등록을 중단하세요."),
}


def _inspect(root, digest):
    # All imports are from the verified helper, never from the installation.
    import fcntl
    import installed_check as checker
    import operations_identity as identity
    import installation_profile as config
    from first_admin import check_admin

    require = identity._require
    with ExitStack() as stack:
        parent = identity._installation(stack, root)
        home = checker._folder(stack, parent, ".")
        fcntl.flock(home, fcntl.LOCK_SH | fcntl.LOCK_NB)
        run = checker._folder(stack, home, "run")
        require(not identity._exists(run, "upgrade.json"))
        fd = os.open("installation.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=home)
        stack.callback(os.close, fd)
        checker._regular(os.fstat(fd))
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        state, install_stamp = identity._read(home, "installation.json")
        require(install_stamp == identity._stamp(os.fstat(fd)))
        if state.get("for_restore") or state.get("status") == "restore-pending":
            return "restore-pending"
        if identity._exists(run, "control.sock"):
            return "service-active"
        if identity._exists(run, "supervisor.lock"):
            guard = os.open("supervisor.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=run)
            stack.callback(os.close, guard)
            checker._regular(os.fstat(guard))
            try:
                fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return "service-active"
        checker.check(root, arch=checker._HOST.get(platform.machine()), manifest_digest=digest)
        raw, config_stamp = identity._read(home, "deployment.json")
        profile = config.validate_profile(raw)
        require(profile["install_dir"] == str(root)
                and state["release_id"] == profile["installation_id"] + "-" + digest[:16])
        result = check_admin(root)
        if result in ("create", "resume"):
            pilot = config.render_installation(profile, root / "source", root)["pilot.csv"].encode()
            info = identity._stat(home, "pilot.csv")
            checker._regular(info)
            require(info.st_size == len(pilot))
            with os.fdopen(os.open("pilot.csv", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=home), "rb") as file:
                require(identity._stamp(os.fstat(file.fileno())) == identity._stamp(info)
                        and file.read(len(pilot) + 1) == pilot
                        and identity._stamp(identity._stat(home, "pilot.csv")) == identity._stamp(info))
        require(os.path.samestat(os.fstat(home), os.fstat(identity._installation(stack, root)))
                and os.path.samestat(os.fstat(run), identity._stat(home, "run"))
                and identity._stamp(identity._stat(home, "installation.json")) == install_stamp
                and identity._stamp(identity._stat(home, "deployment.json")) == config_stamp
                and not any(identity._exists(run, name) for name in ("upgrade.json", "control.sock"))
                and check_admin(root) == result)
        return result


def main(release, manifests, argv=None):
    parser = argparse.ArgumentParser(description="설치 소유자가 첫 관리자 등록 상태만 확인합니다.", allow_abbrev=False)
    parser.add_argument("--directory", required=True, type=Path, help="설치된 서버의 절대 경로")
    parser.add_argument("--edition", required=True, choices=sorted(manifests))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = "review"
    if (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.geteuid() != 0):
        try:
            result = _inspect(args.directory, manifests[args.edition])
        except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
            pass
    step, text = STEPS[result]
    ok = result in ("create", "resume", "ready")
    if args.json:
        print(json.dumps(dict(ok=ok, release=release, edition=args.edition, first_admin=result, next_step=step,
                              will_change=False, production_approved=False), sort_keys=True))
    else:
        print(f"Autograde {release} · {args.edition} · {result}\n{text}")
        print("읽기 전용 점검입니다. 설치 소유자가 Python 3.12의 -ISB 옵션으로 실행하세요.")
    return 0 if ok else 1
