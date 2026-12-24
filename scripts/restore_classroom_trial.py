"""Ubuntu-only synthetic disaster recovery. No operator-provided server paths or accounts."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile

import check_python_institution as acceptance
import classroom_trial as host
import prepare_python_install_cache as dependencies
from render_recovery_trial import render


RELEASE = "R10.11"
KIT_SHA = "b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1"
TRANSFER = "classroom-private.tar.gz"
MAX_TRANSFER = 256 << 20
COMMON = {"expected.json", "backup.tar.gz", "history.json", "synthetic.json", "semester.json", "lesson.json"}
SCRIPTS = ("recovery_session.py", "semester_recovery.py")
BASE = "Readiness verified on 8 internal and 8 loopback TLS routes"
SOURCE = (BASE, "Fresh installation · course claim, 60 -> 100, previous 60, export verified",
          "Recovery baseline verified · latest and best CSV and ZIP", "Recovery lesson and device prepared",
          "Source stopped, synthetic backup and closure history ready")
RECOVER = (BASE, "Restore verified, bad checksum and second activation denied", "Recovery prior device denied",
           "Recovery session revocation verified", "Recovery login verified",
           "Recovery lesson verified", "Recovered table verified · private tests, source and student preview",
           "Recovered semester verified · latest and best CSV and ZIP before and after resubmission",
           "Recovered installation · MFA, gradebook, 3 verified sources, 60 -> 100 -> 60, previous 100, logout")
GUARDS = {"latest": ("Recovery withdrawal refused", "Verified rejection of backup predating seat token rotation"),
          "ledger": ("Missing and mismatched manual access attestations rejected",)}
STEPS = {
    "install": "설치·Next.js 빌드, 저장 공간과 채점 이미지 상태를 확인하세요.",
    "source": "모의 수업의 초안, 채점 결과와 학기 정산 파일을 확인하세요.",
    "backup": "모의 수업 자료와 중지된 서버의 백업 생성 상태를 확인하세요.",
    "compare": "원본 시험 장비에서 만든 전달 파일과 백업·공개 상태 검사 결과를 확인하세요.",
    "restore": "동일한 버전의 설치 파일, 백업과 대조 방식, 복원 결과를 확인하세요.",
    "login": "두 장비의 시계와 MFA, 이전 기기 연결 종료 여부를 확인하세요.",
    "history": "복원한 강의자료와 비공개 초안, 제출 이력 및 정산 파일을 확인하세요.",
}


class Stop(Exception):
    pass


def _require(condition, message="복원 시험용 전달 파일이 불완전합니다. 원본 시험 결과를 확인하세요."):
    if not condition:
        raise Stop(message)


def _machine(nonce):
    # Never emit the machine ID or put it in the operator's report.
    identity = Path("/etc/machine-id").read_text().strip()
    _require(re.fullmatch("[a-f0-9]{32}", identity) and int(identity, 16), "Ubuntu 장비 식별 상태를 확인하세요.")
    return hashlib.sha256((nonce + identity).encode()).hexdigest()


def _site(nonce):
    _require(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce))
    return Path("/tmp") / ("ag-recovery-" + nonce)


def _meta(source, mode, seconds):
    return dict(kit=KIT_SHA, nonce=source, mode=mode, tag=_machine(source), seconds=seconds,
                schema="autograde.recovery-transfer.v1", synthetic=True)


def _pack(folder, target, metadata):
    (folder / "trial.json").write_text(json.dumps(metadata))
    with tarfile.open(target, "x:gz", dereference=False) as archive:
        for path in sorted(folder.rglob("*")):
            info = path.lstat()
            _require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            archive.add(path, arcname=path.relative_to(folder).as_posix(), recursive=False)
    _require(target.stat().st_size <= MAX_TRANSFER)
    return host.digest(target)


def _read_transfer(path, expected, folder):
    """Authenticate the local copy before parsing. Never accept live deployment archives here."""
    _require(type(expected) is str and re.fullmatch("[0-9a-f]{64}", expected), "원본 장비에서 확인한 SHA-256이 필요합니다.")
    _require(path.absolute() == path.resolve() and path.is_file() and path.stat().st_nlink == 1
             and not path.stat().st_mode & 0o077 and path.stat().st_uid == os.getuid()
             and 0 < path.stat().st_size <= MAX_TRANSFER,
             "본인만 읽을 수 있는 일반 파일을 사용하세요. 전달 파일의 권한과 경로를 확인하세요.")
    local = folder.parent / "received.tar.gz"
    with path.open("rb") as source, local.open("xb") as target:
        shutil.copyfileobj(source, target)
    _require(host.digest(local) == expected, "전달 파일의 SHA-256이 일치하지 않습니다. 원본을 다시 확인하세요.")
    folder.mkdir(mode=0o700)
    members = set()
    total = 0
    with tarfile.open(local, "r:gz") as archive:
        for info in archive:
            name, item = info.name, Path(info.name)
            total += info.size
            _require(0 <= info.size <= MAX_TRANSFER and total <= MAX_TRANSFER and len(members) < 10000
                     and name not in members and item.parts and not item.is_absolute() and ".." not in item.parts
                     and name == item.as_posix() and (info.isfile() or info.isdir())
                     and (item.parts[0] == "latest" or info.isfile() and name in
                          COMMON | {"before-rotation.tar.gz", "trial.json"}))
            members.add(name)
            # Do not inherit archive uid/gid, extended attributes or permission bits.
            dest = folder / item
            if info.isdir():
                dest.mkdir(mode=0o700)
            else:
                with archive.extractfile(info) as source, dest.open("xb") as target:
                    shutil.copyfileobj(source, target)
                dest.chmod(0o600)
    _require(COMMON | {"trial.json"} <= members and (folder / "trial.json").stat().st_size < 2048)
    meta = json.loads((folder / "trial.json").read_bytes())
    _require(type(meta) is dict and meta.keys() == {"kit", "nonce", "mode", "tag", "seconds", "schema", "synthetic"}
             and meta["schema"] == "autograde.recovery-transfer.v1" and meta["synthetic"] is True
             and meta["kit"] == KIT_SHA and meta["mode"] in ("latest", "ledger")
             and type(meta["seconds"]) in (int, float) and 0 < meta["seconds"] < 7200
             and type(meta["tag"]) is str and re.fullmatch("[a-f0-9]{64}", meta["tag"]))
    site = _site(meta["nonce"])
    _require(meta["tag"] != _machine(meta["nonce"]), "원본 장비에서는 복원할 수 없습니다. 별도 Ubuntu 시험 장비에서 실행하세요.")
    _require(not os.path.lexists(site), "같은 시험 경로가 이미 있습니다. 기존 장비의 폴더를 지우지 말고 새 모의 수업으로 진행하세요.")
    latest = meta["mode"] == "latest"
    _require((folder / "latest").is_dir() == latest and ("before-rotation.tar.gz" in members) == latest
             and ("latest/state.sqlite3" in members) == latest)
    record = json.loads((folder / "expected.json").read_bytes())
    _require(type(record) is dict and record.get("kit") == KIT_SHA and record.get("site") == str(site / "server")
             and record.get("backup") == host.digest(folder / "backup.tar.gz")
             and record.get("history") == host.digest(folder / "history.json"))
    return meta


def _phase(lines, role):
    if role == "source":
        if "Recovery lesson and device prepared" in lines:
            return "backup"
        return "source" if BASE in lines else "install"
    if "Recovery login verified" in lines:
        return "history"
    if BASE in lines:
        return "login"
    return "restore" if any(s.startswith("Ubuntu installation verified") for s in lines) else "compare"


def _verified(lines, role, mode):
    _require(bool(lines), STEPS["install"])
    markers = SOURCE if role == "source" else RECOVER + GUARDS[mode]
    _require(all(lines.count(marker) == 1 for marker in markers), STEPS[_phase(lines, role)])
    status = json.loads(lines[-1])
    _require(isinstance(status, dict) and status.get("role") == role and status.get("sha256") == KIT_SHA
             and status.get("synthetic") is True and status.get("stopped") is True
             and status.get("latest") is (mode == "latest"), "시험 서비스의 중지와 결과 기록을 확인하세요.")


def _cleanup(site):
    """Remove only a newly created, stopped fixture, including read-only answer directories."""
    run = site / "server/server/run"
    refused = "시험 서비스의 종료를 확인할 수 없어 전용 경로를 보존했습니다. 전산 담당자에게 알려 주세요 · " + str(site)
    _require(site.is_dir() and site.resolve() == site and site.stat().st_uid == os.getuid()
             and run.resolve() == run, refused)
    lock = run / "supervisor.lock"
    try:
        fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK) if os.path.lexists(lock) else None
        try:
            if fd is not None:
                _require(stat.S_ISREG(os.fstat(fd).st_mode), refused)
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            _require(not any(os.path.lexists(run / n) for n in ("control.sock", "nginx.pid")), refused)
            for directory, _, _ in os.walk(site, followlinks=False):
                if not os.lstat(directory).st_mode & stat.S_IWUSR:
                    os.chmod(directory, 0o700, follow_symlinks=False)
            shutil.rmtree(site)
        finally:
            if fd is not None:
                os.close(fd)
    except OSError:
        raise Stop(refused) from None


def _process(cmd, source, env, site):
    site.mkdir(mode=0o700)
    child = None
    try:
        child = subprocess.Popen(cmd, cwd=source, env=env, start_new_session=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = child.communicate(timeout=1800)
        except (subprocess.TimeoutExpired, KeyboardInterrupt, InterruptedError):
            child.terminate()
            try:
                child.communicate(timeout=150)
            except subprocess.TimeoutExpired:
                raise Stop("중지 대기 중입니다. 시험 전용 경로를 보존했습니다 · " + str(site)) from None
            raise Stop("복원 시험이 중단됐습니다. 서비스가 종료된 후 새 경로에서 다시 시도하세요.") from None
        return subprocess.CompletedProcess(cmd, child.returncode, out, err)
    finally:
        if child is None or child.poll() is not None:
            _cleanup(site)


def _run(args, tool, work, arch, env, cache, transfer, meta):
    online = args.action == "prepare"
    dependencies.packages(work, cache, online)
    image = host.prepare(work, arch, args.install_grader, env)
    if online:
        print("설치 준비 완료 · 로컬 패키지와 Python 격리 채점을 확인했습니다.")
        return
    env = {k: v for k, v in env.items() if not k.startswith(("PYTHON", "PYTEST", "VIRTUAL_ENV", "NODE_OPTIONS"))}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", NEXT_TELEMETRY_DISABLED="1")
    kit = work / dependencies.KIT
    sandbox = work / "acceptance"
    sandbox.mkdir(mode=0o700)
    source = acceptance.unpack(kit, work / dependencies.CHECK, sandbox)
    with zipfile.ZipFile(tool) as runner:
        for script in SCRIPTS:
            name = "tests/isolated/" + script
            with (source / name).open("xb") as out:
                out.write(runner.read(name))
    python = acceptance.environment(source, sandbox, env)
    nonce = secrets.token_hex(16) if meta is None else meta["nonce"]
    mode = args.mode if meta is None else meta["mode"]
    site = _site(nonce)
    cmd = [python, "-B", "tests/isolated/recovery_session.py", args.action,
           "--site", site / "server", "--handover", transfer, "--kit", kit, "--sha256", KIT_SHA, "--image", image]
    if mode == "latest":
        cmd.append("--latest")
    if args.action == "source":
        print("모의 수업 생성 · 과제 초안, 자료 배포, 제출 및 정산을 확인합니다.", flush=True)
    else:
        print("교체 서버 복원 · 재로그인, 재제출 및 정산 원본을 대조합니다.", flush=True)
    # Identical immutable receipt paths on different hosts. No directory supplied by the operator is removed.
    started = time.monotonic()
    result = _process(cmd, source, env, site)
    seconds = round(time.monotonic() - started, 2)
    lines = result.stdout.decode(errors="replace").splitlines()
    if result.returncode:
        # Report only a fixed step and a line number in our own test files.
        matches = re.findall(rb'/([a-z_]+[.]py)", line ([0-9]+)', result.stderr)
        pos = next((f" ({n.decode()} {line.decode()})" for n, line in reversed(matches)
                    if n.decode() in (*SCRIPTS, "institution_handover.py", "test_python_institution_install.py")), "")
        raise Stop(STEPS[_phase(lines, args.action)] + pos)
    _verified(lines, args.action, mode)
    if meta is None:
        target = args.output / TRANSFER
        digest = _pack(transfer, target, _meta(nonce, mode, seconds))
        print("원본 시험 종료 · 전달 파일은 비공개로 보관하세요. 합성 인증 정보가 들어 있습니다.")
        print("교체 장비에 전달할 파일 · " + str(target))
        print("별도로 확인할 SHA-256 · " + digest)
        return
    checks = ["separate_host", "source", "tls", "mfa", "integrity", "repeat", "session",
              "draft", "history", "semester", "material", "logout"]
    checks.extend(["rotation", "withdrawal"] if mode == "latest" else ["review"])
    report = dict(schema="autograde.recovery-trial.v1", release=RELEASE, mode=mode, passed=True,
                  synthetic=True, production_approved=False, kit_sha256=KIT_SHA, source_seconds=meta["seconds"],
                  recovery_seconds=seconds, checks=checks)
    page = render(report)
    (args.output / "recovery.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output / "recovery.html").write_text(page, encoding="utf-8")
    print("복원 시험 완료 · " + str(args.output / "recovery.html"))
    print("두 장비의 비공개 전달 파일은 확인 후 파기하세요.")


def _interrupted(*_):
    raise InterruptedError


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="R10.11 전용 Ubuntu 서버 두 대에서 모의 수업 복원")
    commands = parser.add_subparsers(required=True, dest="action")
    for name, text in (("prepare", "양쪽 장비의 의존성과 격리 채점 준비"), ("source", "모의 수업 생성과 백업"),
                       ("recover", "교체 장비에서 복원과 재제출 시험")):
        p = commands.add_parser(name, help=text, allow_abbrev=False)
        p.add_argument("--cache", type=Path, default=Path.home() / ".ag-recovery-r1011")
        if name == "prepare":
            p.add_argument("--install-grader", action="store_true", help="필요한 채점 이미지를 로컬 Docker에 등록")
        else:
            p.set_defaults(install_grader=False)
            p.add_argument("--output", required=True, type=Path, help="새 결과 폴더")
        if name == "source":
            p.add_argument("--mode", choices=("latest", "ledger"), default="latest")
        if name == "recover":
            p.add_argument("--transfer", type=Path, required=True)
            p.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if not __debug__ or sys.platform != "linux" or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        parser.error("전용 Ubuntu 24.04 장비에서 Python 3.12와 일반 사용자 계정으로 실행하세요.")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _interrupted)
    try:
        tool = Path(sys.argv[0]).resolve(strict=True)
        arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine())
        _require(arch, "ARM64 또는 x86-64 시험 장비가 필요합니다.")
        cache = args.cache.absolute()
        prepare = args.action == "prepare"
        host_env = host.local_environment()
        if not prepare:
            _require(not os.path.lexists(args.output) and args.output.parent.is_dir()
                     and not args.output.resolve().is_relative_to(cache.resolve()),
                     "캐시 외부의 새 결과 폴더를 지정하세요. 이전 결과는 덮어쓰지 않습니다.")
        host.check_tools(None if prepare else args.output, host_env)
        dependencies.PINS[dependencies.KIT] = KIT_SHA
        dependencies.MARKER = ".autograde-r1011-recovery"
        with tempfile.TemporaryDirectory(prefix="ag-recover-", dir="/tmp") as tmp:
            work = Path(tmp).resolve()
            transfer = work / "handover"
            meta = _read_transfer(args.transfer, args.sha256, transfer) if args.action == "recover" else None
            dependencies.stage_files(tool.parent, work, arch, False)
            name = f"Autograde-Python-Grader-linux-{arch}.pyz"
            acceptance.verified_copy(tool.parent / name, dependencies.GRADERS[arch], work / "grader.pyz")
            with dependencies.lock_cache(cache, arch, prepare):
                env = dependencies.environment(cache, False)
                env.pop("DOCKER_CONTEXT", None)
                env["DOCKER_HOST"] = host_env["DOCKER_HOST"]
                if not prepare:
                    args.output.mkdir(mode=0o700)
                _run(args, tool, work, arch, env, cache, transfer, meta)
        return 0
    except (Stop, host.Stop, dependencies.Stop) as err:
        print(str(err).replace("R10.10", RELEASE), file=sys.stderr)
    except (acceptance.Failure, OSError, ValueError, KeyError, TypeError, OverflowError, tarfile.TarError,
            subprocess.SubprocessError, zipfile.BadZipFile):
        print("원본 설치 파일, 준비 단계, 전달 파일, 경로와 남은 공간을 확인하세요.", file=sys.stderr)
    return 1
