"""Ubuntu timer and the only two privileged actions of the vault zipapp.

The system manager invokes these short helpers directly. They never load
operator configuration, touch student data or run a command from a user path.
"""
from hashlib import sha256
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys


TOOL = Path("/usr/local/lib/autograde-boot/Autograde-Vault-f199b2ad85c3.pyz")
PYTHON = "/usr/bin/python3.12"
UNITS = Path("/etc/systemd/system")
RUN = Path("/run")
PORTAL_PIN = "4cceb4b8da927eac39ccb9303edf553f7b67ad6eef75d2fd8d48bdd37aa9be8f"
BOOT_PIN = "6019c7a928511d4e97b5107e5d6d925f4d3ea9387b2bc75b1f6cd8f01475720a"
ERROR = "예약 백업의 실행 계정과 서비스 상태, 수업 서버 재시작 기록을 확인하세요."


def render(kind: str, at: str | None = None) -> str:
    if kind == "timer" and isinstance(at, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at):
        return f"""[Unit]
Description=Daily Autograde backup for %i

[Timer]
OnCalendar=*-*-* {at}:00 UTC
AccuracySec=1s
Persistent=false
Unit=autograde-vault@%i.service

[Install]
WantedBy=timers.target
"""
    if kind != "service" or at is not None:
        raise ValueError("예약 종류와 UTC 기준 24시간 형식의 시각을 확인하세요.")
    # No dependency on the portal. Ordering one unit after the other could
    # cause the nested start or stop to wait for this very service to finish.
    cli = f"{PYTHON} -ISB {TOOL}"
    return f"""[Unit]
Description=Autograde scheduled offline backup for %i
After=network-online.target docker.service time-sync.target

[Service]
Type=oneshot
User=%i
UMask=0077
Environment=LANG=C.UTF-8
NoNewPrivileges=yes
LimitCORE=0
TimeoutStartSec=2h
TimeoutStopSec=9min
ExecStartPre={cli} preflight
ExecStartPre=+{cli} suspend %i
ExecStart={cli} save
ExecStopPost=+{cli} resume %i
ExecStopPost={cli} health
"""


def _require(ok):
    if not ok:
        raise RuntimeError(ERROR)


def _trusted(path, directory=False):
    _require(path.is_absolute() and path.resolve(strict=True) == path)
    for parent in path.parents:
        entry = parent.lstat()
        _require(stat.S_ISDIR(entry.st_mode) and entry.st_uid == 0 and not entry.st_mode & 0o022)
    entry = path.lstat()
    _require(entry.st_uid == 0 and not entry.st_mode & 0o022 and
             (stat.S_ISDIR(entry.st_mode) if directory else stat.S_ISREG(entry.st_mode) and entry.st_nlink == 1))
    return entry


def _system(*args, timeout=15, statuses=(0,)):
    result = subprocess.run(
        ["/usr/bin/systemctl", "--system", "--no-ask-password", "--no-pager", *args],
        cwd="/", env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    _require(result.returncode in statuses)
    return result.stdout.strip()


def _check_unit(name, account, properties):
    unit = f"autograde-{name}@{account}.service"
    fragment = UNITS / f"autograde-{name}@.service"
    _require(_trusted(fragment).st_size <= 4096)
    if name == "portal":
        boot = TOOL.with_name("portal_boot.py")
        _require(sha256(fragment.read_bytes()).hexdigest() == PORTAL_PIN
                 and _trusted(boot).st_size <= 65536 and sha256(boot.read_bytes()).hexdigest() == BOOT_PIN)
    else:
        _require(fragment.read_bytes() == render("service").encode())
    keys = "Id,FragmentPath,User,NeedDaemonReload,DropInPaths," + properties
    rows = _system("show", unit, "--property=" + keys).splitlines()
    values = dict(row.split("=", 1) for row in rows)
    _require(len(values) == len(rows) and values.get("Id") == unit and values.get("FragmentPath") == str(fragment)
             and values.get("User") == account and values.get("NeedDaemonReload") == "no"
             and not values.get("DropInPaths"))
    return values


def _context(action, account):
    _require(__debug__ and sys.platform == "linux" and os.getuid() == os.geteuid() == 0 and os.getppid() == 1
             and sys.orig_argv == [PYTHON, "-ISB", str(TOOL), action, account]
             and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", account))
    owner = pwd.getpwnam(account)
    _require(owner.pw_name == account and owner.pw_uid != 0)
    _trusted(TOOL)
    _trusted(RUN, directory=True)
    unit = f"autograde-vault@{account}.service"
    group = Path("/proc/self/cgroup").read_text().splitlines()
    _require(any(row.startswith("0::/") and unit in row.split("/") for row in group))
    invocation = os.environ.get("INVOCATION_ID", "")
    job = _check_unit("vault", account, "ControlPID,InvocationID")
    _require(re.fullmatch("[a-f0-9]{32}", invocation) and int(invocation, 16)
             and job.get("InvocationID") == invocation and job.get("ControlPID") == str(os.getpid()))
    return (invocation + "\n").encode()


def _portal(account):
    state = _check_unit("portal", account, "UnitFileState,ActiveState,SubState,MainPID")
    _require(state.get("UnitFileState") == "enabled")
    if state.get("ActiveState") == "active" and state.get("SubState") == "running":
        _require(int(state["MainPID"]) > 1)
        return True
    _require(state.get("ActiveState") == "inactive" and state.get("SubState") == "dead"
             and state.get("MainPID") == "0")
    return False


def _change(account, command):
    # Never replace another job (notably an administrator's shutdown).
    _require(_system("is-system-running", statuses=(0, 1)) in {"running", "degraded", "starting"})
    _system("--job-mode=fail", command, f"autograde-portal@{account}.service",
            timeout=170 if command == "stop" else 405)


def control(action: str, account: str) -> None:
    """A resume requires an exclusive root receipt for this service invocation."""
    try:
        _require(action in ("suspend", "resume"))
        token = _context(action, account)
        marker = RUN / f"autograde-vault-{account}.resume"
        if action == "suspend":
            _require(_portal(account))
            with marker.open("xb") as file:
                os.fchmod(file.fileno(), 0o600)
                file.write(token)
                file.flush()
                os.fsync(file.fileno())
            _change(account, "stop")
            _require(not _portal(account))
            return
        # ExecStopPost also runs when storage preflight failed. In that case
        # there is no authorization, so leave the portal completely untouched.
        if not os.path.lexists(marker):
            return
        info = _trusted(marker)
        _require(stat.S_IMODE(info.st_mode) == 0o600 and info.st_size == len(token) and marker.read_bytes() == token)
        if not _portal(account):
            _change(account, "start")
            _require(_portal(account))
        _require(os.path.samestat(info, marker.lstat()))
        marker.unlink()
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError):
        raise RuntimeError(ERROR) from None
