"""Ubuntu 24.04 수업 서버 재부팅 전후 점검. 서버를 시작하거나 재부팅하지 않습니다."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import pwd
import re
import secrets
import stat
import subprocess
import sys


BOOT = Path("/usr/local/lib/autograde-boot/portal_boot.py")
UNIT = Path("/etc/systemd/system/autograde-portal@.service")
PINS = {
    BOOT: "27f97f46953f404a95abfe6b16febcb40e827d7b0a03d14d8b2ab9d5227b7957",
    UNIT: "4cceb4b8da927eac39ccb9303edf553f7b67ad6eef75d2fd8d48bdd37aa9be8f",
}
MANIFESTS = {
    "727d4f8070ea4308df9d8e94cf801e16b33f50259a45c317df391cfa0690e424": ("08ca712571a0", "standard"),
    "5e01533c797da985b6cd352d0b3a39b651aedc949f08655b8e277c1b6c3071fa": ("08ca712571a0", "google"),
    "5e80ad682b83de91a615f6f68ea526eb2effa1d695567076ffb1d25b4780d27c": ("6e6e9655ee88", "standard"),
    "401250d88ff9d9b134b77a7edf105bef5cd82b56ccaf229015492552593387fb": ("6e6e9655ee88", "google"),
}
ROUTES = ("api", "web", "api_route", "next", "instructor_portal", "student_portal",
          "student_bootstrap", "instructor_login")
PUBLIC = ("release", "edition", "architecture", "proxy")
PRIVATE = ("machine", "boot", "installation")
BAD_STATE = "재부팅 전 기록을 확인할 수 없습니다. 같은 점검에서 만든 원본 상태 파일과 권한 600을 확인하세요."
BAD_PATH = "설치 계정 소유의 권한 700 폴더를 준비하세요. 링크와 상위 폴더 이동(..)은 허용하지 않습니다."
BAD_CHECK = "서비스 점검 결과가 올바르지 않습니다. 설치한 자동 시작 도구와 서비스 실행 상태를 확인하세요."


class Problem(Exception):
    """Only fixed operator messages, never raw paths, account names or subprocess logs."""


def require(condition, message):
    if not condition:
        raise Problem(message)


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


@contextmanager
def directory(path):
    """Anchor subsequent reads and exclusive creations to the checked directory."""
    path = Path(path).absolute()
    require(".." not in path.parts and path.name, BAD_PATH)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(path.anchor, flags)
    try:
        for name in path.parent.parts[1:]:
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        meta = os.fstat(fd)
        require(meta.st_uid == os.getuid() and stat.S_IMODE(meta.st_mode) == 0o700, BAD_PATH)
        yield fd, path.name
    finally:
        os.close(fd)


def read_private(target):
    fd, name = target
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
        meta = os.fstat(stream.fileno())
        require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.getuid() and meta.st_nlink == 1
                and stat.S_IMODE(meta.st_mode) == 0o600 and meta.st_size <= 65536, BAD_STATE)
        return stream.read(65537)


def unused(target):
    fd, name = target
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise Problem("저장할 이름이 이미 사용 중입니다. 기존 파일은 보존했습니다. 새 파일 이름을 지정하세요.")


def write_new(target, raw):
    fd, name = target
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.fsync(fd)
    require(read_private(target) == raw, "저장 결과가 달라졌습니다. 저장 공간과 권한을 확인하고 다시 점검하세요.")


def snapshot():
    """Check the local installation identity without importing or running its code."""
    environment = "Ubuntu 24.04의 일반 설치 계정에서 /usr/bin/python3.12 -ISB 명령으로 실행하세요."
    require(__debug__ and sys.platform == "linux" and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and os.getuid() == os.geteuid() != 0, environment)
    info = platform.freedesktop_os_release()
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    require(arch and info.get("ID") == "ubuntu" and info.get("VERSION_ID") == "24.04", environment)
    account = pwd.getpwuid(os.getuid())
    try:
        for path, pin in PINS.items():
            meta = path.lstat()
            require(path.resolve(strict=True) == path and stat.S_ISREG(meta.st_mode)
                    and meta.st_uid == 0 and not meta.st_mode & 0o022
                    and meta.st_size <= 65536 and digest(path.read_bytes()) == pin,
                    "자동 시작 도구 또는 서비스 파일이 다릅니다. 전산 담당자와 설치 원본을 대조하세요.")
        machine = Path("/etc/machine-id").read_text().strip()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        require(re.fullmatch("[a-f0-9]{32}", machine) and int(machine, 16)
                and re.fullmatch("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", boot)
                and int(boot.replace("-", ""), 16), "장비 또는 부팅 정보를 읽을 수 없습니다. Ubuntu 설치를 확인하세요.")
        settings = Path(account.pw_dir) / ".autograde-boot.json"
        raw = read_private((None, settings))
        options = json.loads(raw)
        release, edition = MANIFESTS[options["manifest"]]
        return dict(machine=digest(machine.encode()), boot=digest(boot.encode()), installation=digest(raw),
                    release=release, edition=edition, architecture=arch, proxy=options["proxy"],
                    service=f"autograde-portal@{account.pw_name}.service")
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        raise Problem("자동 시작 설치와 장비 정보를 읽지 못했습니다. 설치 계정과 configure 완료 여부를 확인하세요.") from error


def service_check():
    try:
        result = subprocess.run(["/usr/bin/python3.12", "-ISB", str(BOOT), "check"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=180, cwd="/",
                                env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        raise Problem("점검 시간이 3분을 넘었습니다. 서비스와 HTTPS 연결 상태를 확인한 뒤 다시 시도하세요.") from None
    if result.returncode and not result.stdout:
        for keyword, advice in (
            ("시각", "장비 시각을 확인하세요. 시간 동기화가 끝난 뒤 다시 시도하세요."),
            ("Docker", "로컬 Docker 실행과 설치 계정의 접근 권한, 승인된 채점 이미지를 확인하세요."),
            ("Google", "Google 연동 설정을 check-google로 확인하세요."),
        ):
            if keyword.encode() in result.stderr:
                raise Problem(advice)
        raise Problem("서버 점검에 실패했습니다. 자동 시작 서비스 등록과 실행 상태를 확인하고 설치 계정에서 check를 실행하세요.")
    try:
        result_data = json.loads(result.stdout)
    except (ValueError, RecursionError):
        raise Problem(BAD_CHECK) from None
    require(isinstance(result_data, dict) and (result.returncode == 0 or
            (result.returncode == 1 and result_data.get("ok") is False)), BAD_CHECK)
    return result_data


def validate(site, checks):
    require(isinstance(checks, dict) and checks.get("service") == site["service"]
            and checks.get("proxy") == site["proxy"] and checks.get("enabled") is True
            and checks.get("docker") is True,
            "점검 대상이 다르거나 준비되지 않았습니다. 설치 계정과 서비스 등록, 프록시, Docker를 확인하세요.")
    for group, label, action in (
        ("internal", "내부", "포털, Next.js와 채점 API 실행 상태를 확인하세요."),
        ("https", "HTTPS", "기관 DNS, 인증서와 프록시 연결을 확인하세요."),
    ):
        row = checks.get(group)
        require(isinstance(row, dict) and row.keys() == set(ROUTES), BAD_CHECK)
        missing = [key for key in ROUTES if row[key] is not True]
        require(not missing, f"{label} 연결 실패 ({', '.join(missing)}). {action}")
    require(checks.get("ok") is True, BAD_CHECK)


def baseline(site, trial_id, checked_at):
    # This private checksum detects accidental damage, not an operator editing the evidence.
    values = dict(schema="autograde-reboot-state-v1", trial_id=trial_id, checked_at=checked_at,
                  service=digest(site["service"].encode()), **{k: site[k] for k in (*PRIVATE, *PUBLIC)})
    return encode(dict(**values, checksum=digest(encode(values))))


def compare(raw, site):
    try:
        values = json.loads(raw)
        trial_id = values["trial_id"]
        checked_at = values["checked_at"]
        stamp = datetime.strptime(checked_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        require(re.fullmatch("[a-f0-9]{32}", trial_id) and re.fullmatch("[a-f0-9]{64}", values["boot"]), BAD_STATE)
        require(values["machine"] == site["machine"], "다른 장비의 기록입니다. 재부팅 전에 점검한 서버에서 실행하세요.")
        require(raw == baseline(dict(site, boot=values["boot"]), trial_id, checked_at),
                "설치 정보가 달라졌거나 기록이 손상됐습니다. 이전 상태 파일과 설치판, 계정, 프록시를 확인하세요.")
        require(site["boot"] != values["boot"], "같은 부팅에서 실행했습니다. 승인된 재부팅이 끝난 뒤 after를 실행하세요.")
        require(datetime.now(timezone.utc).replace(microsecond=0) > stamp, "서버 시각이 이전 점검보다 늦어야 합니다. 시간 동기화를 확인하세요.")
        return trial_id, checked_at
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Problem(BAD_STATE) from None


def run(phase: str, state: Path, report: Path) -> dict:
    require(phase in ("before", "after"), "before 또는 after를 선택하세요.")
    message = BAD_PATH
    try:
        with directory(state) as local, directory(report) as public:
            require(local[1] != public[1] or not os.path.samestat(os.fstat(local[0]), os.fstat(public[0])),
                    "상태와 결과에 서로 다른 파일 이름을 지정하세요.")
            unused(public)
            if phase == "before":
                unused(local)
            message = "설치 계정과 자동 시작 서비스의 등록 상태를 확인하세요."
            site = snapshot()
            require((site["release"], site["edition"]) in MANIFESTS.values()
                    and site["architecture"] in ("amd64", "arm64") and site["proxy"] in ("existing", "dedicated")
                    and all(re.fullmatch("[a-f0-9]{64}", site[k]) for k in PRIVATE), BAD_CHECK)
            if phase == "after":
                message = BAD_STATE
                raw = read_private(local)
                trial_id, before_at = compare(raw, site)
            else:
                trial_id = secrets.token_hex(16)
            message = BAD_CHECK
            validate(site, service_check())
            require(snapshot() == site, "점검 중 장비 또는 설치 정보가 변경됐습니다. 상태를 확인하고 다시 시도하세요.")
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if phase == "after":
                require(now > before_at, "점검 중 서버 시각이 바뀌었습니다. 시간 동기화를 확인하고 다시 점검하세요.")
            # Rebuild all outward-facing data from an allowlist. Do not forward the service name or logs.
            data = dict(schema="autograde-reboot-check-v1", phase=phase, trial_id=trial_id, checked_at=now,
                        ok=True, enabled=True, docker=True, reboot_observed=phase == "after",
                        production_approved=False, scope="server_only", internal=dict.fromkeys(ROUTES, True),
                        https=dict.fromkeys(ROUTES, True), **{key: site[key] for key in PUBLIC})
            message = "저장하지 못했습니다. 남은 공간과 권한을 확인한 뒤 새 파일 이름으로 다시 실행하세요."
            if phase == "before":
                write_new(local, baseline(site, trial_id, now))
            else:
                require(read_private(local) == raw, BAD_STATE)
            write_new(public, encode(data))
            return data
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        raise Problem(message) from error


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "명령 형식을 확인하세요. before 또는 after에 --state와 --report를 모두 지정하세요.\n")


def main(argv=None):
    parser = Parser(description=__doc__, prog="reboot_check.py", allow_abbrev=False,
                    epilog="별도 PC의 접속, 설치 계정 로그인 전 자동 기동 및 실제 재제출은 별도 확인하세요.")
    parser.add_argument("phase", choices=["before", "after"], help="재부팅 전 before, 재부팅 후 after")
    parser.add_argument("--state", required=True, type=Path, help="서버에만 보관할 상태 파일. 전후에 같은 이름 사용")
    parser.add_argument("--report", required=True, type=Path, help="반출 가능한 결과 JSON. 매번 새 이름 사용")
    args = parser.parse_args(argv)
    try:
        print(encode(run(args.phase, args.state, args.report)).decode(), end="")
        return 0
    except Problem as error:
        print("점검 중단 ·", error, file=sys.stderr)
    except Exception:
        print("점검을 완료하지 못했습니다. 설치 환경과 저장 권한을 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
