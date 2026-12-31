"""Offline build diagnostic. Only the pinned launcher's build-check can run."""
from argparse import ArgumentParser
from contextlib import contextmanager, ExitStack
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from scripts.delivery_signature.verify import _regular, _stamp, _unique
from scripts.portal_installer.install_diagnosis import Diagnosis, _SIGNALS

RELEASE = "7b9bba1fb0d4"
CHOICES = {"standard-amd64", "standard-arm64", "google-amd64", "google-arm64"}
PROGRAM = "Autograde-Install.pyz"
INPUT = "Classroom.pyz prepare로 준비한 같은 판의 전용 폴더와 주문한 판·CPU를 확인하세요. 원본을 수정하지 마세요."
USAGE = "python3.12 -ISB Autograde-Build-Check.pyz --kit /절대/경로 --expect 표준판또는구글판-CPU [--json]"
TOOLS = "설치 계정의 절대 경로 PATH에서 Node.js 24.15 이상 24.x 또는 26.x 정식 버전과 npm, libatomic1을 확인하세요."
HOST = "Ubuntu 24.04에서 sudo 없이 설치 전용 계정으로 실행하고 설치판과 장비 CPU가 같은지 확인하세요."
SUPPORT = "설치를 중단하고 이 점검 결과만 공급사에 전달하세요."
SUCCESS = "임시 빌드가 완료됐습니다. 설치·채점·운영 승인은 별도로 확인하세요."
VERSION = r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})"


def members(edition, arch):
    return {f"Autograde-Portal-{edition}.zip": 16 << 20, PROGRAM: 1 << 20,
            f"Autograde-Runtime-{arch}.zip": 192 << 20,
            f"Autograde-Ubuntu-Operations-{RELEASE}.zip": 4 << 20,
            "START.html": 1 << 20, "SHA256SUMS": 4096}


class Failure(Exception):
    def __init__(self, stage, code, message, signum=None):
        self.detail = dict(stage=stage, code=code, message=message, signal=signum)
        super().__init__(code)


def _private(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077
            or path.resolve(strict=True) != path):
        raise Failure("input", "input", INPUT)
    return _stamp(info)


@contextmanager
def _verified(kit, limits, pins):
    """Hold all six verified files open. Never execute a mutable file from the kit."""
    if not kit.is_absolute() or pins.keys() != limits.keys():
        raise Failure("input", "input", INPUT)
    original = _private(kit)
    for path in kit.iterdir():
        if path.name == "classroom-setup":
            _private(path)
        elif path.name not in pins:
            raise Failure("input", "input", INPUT)
    with ExitStack() as stack:
        for name, limit in limits.items():
            stream, size = stack.enter_context(_regular(kit / name))
            if not 0 < size <= limit:
                raise Failure("input", "input", INPUT)
            if name == PROGRAM:
                launcher = stream.read(size + 1)
                digest = sha256(launcher)
            else:
                digest = file_digest(stream, "sha256")
            if digest.hexdigest() != pins[name]:
                raise Failure("input", "input", INPUT)
        if _private(kit) != original:
            raise Failure("input", "input", INPUT)
        yield launcher
    if _private(kit) != original:
        raise Failure("input", "input", INPUT)


def _host(report):
    if sys.platform != "linux":
        raise Failure("host", "unsupported_host", HOST)
    report["cpu"] = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    try:
        version = platform.freedesktop_os_release()
    except (OSError, ValueError):
        raise Failure("host", "unsupported_host", HOST) from None
    if version.get("ID") == "ubuntu" and version.get("VERSION_ID") == "24.04":
        report["ubuntu"] = "24.04"
    if not report["ubuntu"] or report["cpu"] != report["arch"] or os.getuid() != os.geteuid() or not os.getuid():
        raise Failure("host", "unsupported_host", HOST)


def _environment(kit, work):
    path = os.environ.get("PATH", os.defpath)
    for entry in path.split(os.pathsep):
        if not os.path.isabs(entry) or Path(entry).resolve().is_relative_to(kit):
            raise Failure("tools", "path", TOOLS)
    for name in ("node", "npm", "git", "python3", "python3.12", "sh"):
        tool = shutil.which(name, path=path)
        if tool and Path(tool).resolve(strict=True).is_relative_to(kit):
            raise Failure("tools", "path", TOOLS)
    return dict(PATH=path, HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8", LC_ALL="C.UTF-8",
                npm_config_userconfig=os.devnull, npm_config_offline="true", npm_config_logs_max="0",
                NEXT_TELEMETRY_DISABLED="1")


def _run(argv, env, work, timeout, stage):
    """Drain both streams. Bound the receipt, stderr work and the whole process group."""
    diagnosis, receipt = Diagnosis(), bytearray()
    deadline, budget = monotonic() + timeout, 32 << 20
    with subprocess.Popen(argv, env=env, cwd=work, start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc, selectors.DefaultSelector() as poll:
        try:
            poll.register(proc.stdout, selectors.EVENT_READ)
            poll.register(proc.stderr, selectors.EVENT_READ)
            while poll.get_map():
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                for key, _ in poll.select(remaining):
                    part = os.read(key.fd, 8192)
                    budget -= len(part)
                    if budget < 0:
                        raise Failure(stage, "output_limit", "점검 출력 한도를 초과했습니다. " + SUPPORT)
                    if not part:
                        poll.unregister(key.fileobj)
                    elif key.fileobj is proc.stderr:
                        diagnosis.feed(part)
                    elif len(receipt) + len(part) <= 65536:
                        receipt.extend(part)
                    else:
                        raise Failure(stage, "output_limit", "점검 응답 한도를 초과했습니다. " + SUPPORT)
            status = proc.wait(timeout=max(0, deadline - monotonic()))
        except BaseException as exc:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if isinstance(exc, subprocess.TimeoutExpired):
                raise Failure(stage, "timeout", "점검 제한 시간을 초과했습니다. " + SUPPORT) from None
            raise
    return status, bytes(receipt), diagnosis.finish()


def _versions(report, env, work):
    for tool in ("node", "npm"):
        try:
            status, raw, _ = _run([tool, "--version"], env, work, 20, "tools")
            version = raw.decode("ascii").strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            raise Failure("tools", "node_runtime", TOOLS) from None
        match = re.fullmatch(("v" if tool == "node" else "") + VERSION, version)
        if status or not match:
            raise Failure("tools", "node_runtime", TOOLS)
        report[tool] = version
        if tool == "node" and not (match[1] == "26" or (match[1] == "24" and int(match[2]) >= 15)):
            raise Failure("tools", "node_runtime", TOOLS)


def _failure(status, detail):
    if detail["code"] == "web_signal":
        for name, text in _SIGNALS.items():
            if detail["message"] == text:
                return Failure("web_build", "web_signal",
                               f"Next.js 빌드 작업자가 {name} 신호로 종료됐습니다. 원인은 확인되지 않았습니다. " + SUPPORT, name)
    if status < 0:
        name = next((n for n in _SIGNALS if getattr(signal, n, None) == -status), None)
        return Failure("build-check", "launcher_signal", "점검 프로세스가 신호로 종료됐습니다. " + SUPPORT, name)
    if detail["code"] in ("web_build_failed", "unknown"):
        return Failure(detail["stage"], detail["code"], "임시 빌드가 중단됐습니다. " + SUPPORT)
    return Failure(**detail)


def _invoke(report, launcher, image, kit, work):
    env = _environment(kit, work)
    _versions(report, env, work)
    program = work / PROGRAM
    with program.open("xb") as target:
        target.write(launcher)
    edition, arch = report["edition"], report["arch"]
    command = [sys.executable, "-ISB", program, "build-check", "--archive",
               kit / f"Autograde-Portal-{edition}.zip", "--runtime", kit / f"Autograde-Runtime-{arch}.zip"]
    status, raw, detail = _run(command, env, work, 3600, "build-check")
    if status:
        raise _failure(status, detail)
    expected = dict(ok=True, action="build-check", release=RELEASE, edition=edition, arch=arch,
                    image=image, installed=False, offline=True, ready=True, temporary_removed=True)
    try:
        receipt = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if json.dumps(receipt, sort_keys=True) == json.dumps(expected, sort_keys=True):
            return
    except (ValueError, RecursionError):
        pass
    raise Failure("build-check", "receipt", "임시 빌드의 완료 응답이 일치하지 않습니다. " + SUPPORT)


def _temporary(report, launcher, image, kit):
    try:
        with TemporaryDirectory(prefix="ag-build-check-", dir="/tmp") as tmp:
            work = Path(tmp).resolve(strict=True)
            _invoke(report, launcher, image, kit, work)
    except OSError:
        raise Failure("build-check", "filesystem", "설치 계정의 /tmp 접근 권한과 여유 공간을 확인하세요.") from None
    finally:
        if "tmp" in locals():
            if os.path.lexists(tmp):
                raise Failure("cleanup", "cleanup", "임시 작업 폴더 정리를 확인할 수 없습니다. " + SUPPORT)
            report["temporary_removed"] = True


def check(kit, expect, pins, images):
    report = dict(schema="autograde.first-class-build-check.v1", release=RELEASE, action="build-check",
                  edition=None, arch=None, cpu=None, ubuntu=None, node=None, npm=None, signal=None,
                  ok=False, installed=False, grading_verified=False, production_approved=False, temporary_removed=False)
    try:
        if expect not in CHOICES or kit is None:
            raise Failure("input", "arguments", USAGE)
        edition, arch = expect.split("-")
        report.update(edition=edition, arch=arch)
        with _verified(kit, members(edition, arch), pins[expect]) as launcher:
            _host(report)
            _temporary(report, launcher, images[arch], kit)
        report.update(ok=True, stage="build-check", code="built", message=SUCCESS)
    except Failure as exc:
        report.update(exc.detail)
    except (OSError, ValueError, RuntimeError):
        report.update(stage="input", code="input", message=INPUT)
    except (Exception, KeyboardInterrupt):
        report.update(stage="build-check", code="interrupted", message="점검이 중단됐습니다. " + SUPPORT)
    return report


class _Parser(ArgumentParser):
    def error(self, message):
        raise ValueError(USAGE)


def main(pins, images):
    os.umask(0o077)
    parser = _Parser(prog="Autograde-Build-Check.pyz", allow_abbrev=False,
                     description="첫 수업판 Ubuntu 임시 빌드 진단 전용 · 설치 또는 운영 승인 기능 없음")
    parser.add_argument("--kit", type=Path, action="append", required=True, help="Classroom.pyz prepare 완료 폴더의 절대 경로")
    parser.add_argument("--expect", choices=sorted(CHOICES), action="append", required=True)
    parser.add_argument("--json", action="count", default=0)
    try:
        args = parser.parse_args()
        if len(args.kit) != 1 or len(args.expect) != 1 or args.json > 1:
            raise ValueError(USAGE)
        kit, expect = args.kit[0], args.expect[0]
    except ValueError:
        kit = expect = None
    flags = sys.flags
    if sys.version_info[:2] == (3, 12) and flags.isolated and flags.no_site and flags.dont_write_bytecode:
        report = check(kit, expect, pins, images)
    else:
        report = check(None, None, pins, images)
        report.update(code="python", message="Python 3.12로 실행하세요. " + USAGE)
    if "--json" in sys.argv[1:]:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    else:
        print("Autograde 임시 빌드 점검 · " + " · ".join(report[k] or "미확인" for k in ("release", "edition", "arch")))
        print(" · ".join(f"{k} {report[k] or '미확인'}" for k in ("cpu", "ubuntu", "node", "npm")))
        print(" · ".join(filter(None, (report["stage"], report["code"], report["signal"]))))
        print(report["message"])
        print("실제 설치·채점 실행·운영 승인을 수행하지 않습니다.")
    return 0 if report["ok"] else 1
