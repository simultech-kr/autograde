"""Bounded, owner-only operations on a trusted R10.49.51 installation."""
from __future__ import annotations

import csv
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular
from scripts.deploy import deployment_config
from scripts.portal_setup import diagnose, driver, host


MANIFESTS = {
    "standard": "797e7cc291add1c3ad24a0eda47df0abe90ddaf7bb70367e08901029b252a691",
    "google": "72006da6d464084923307bfad7c3160f42b6c97e8ed20d4380c4e82955d00b64",
}
HISTORY = tuple(k + "_history_compared" for k in ("identity", "seat", "submission", "assignment", "closure"))
ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}")
HASH = re.compile(r"[a-f0-9]{64}")
HINTS = {
    "configuration": "설치할 때 사용한 classroom.json과 장비 종류를 확인하세요.",
    "installation": "설치 폴더와 계정 권한, 설치 완료 기록을 확인하세요. 갱신 중에는 완료 후 다시 시도하세요.",
    "integrity": "원본 서버 ZIP과 설치본을 대조하지 못했습니다. 설치 도구의 inspect로 확인하세요.",
    "invalid_input": "명령과 인수를 확인하세요. OPERATE.html의 실행 예시를 참조하세요.",
    "busy": "서버가 실행 중이거나 중지 상태를 확인할 수 없습니다. 쓰기 작업을 중지하고 다시 확인하세요.",
    "destination": "설치 폴더 밖에 소유자 전용 백업 폴더를 준비하세요. 링크는 사용할 수 없습니다.",
    "backup": "백업을 확인하지 못했습니다. 남은 공간, 수업 데이터와 저장 위치를 확인하세요. 기존 백업은 보존하세요.",
    "digest": "백업 파일과 따로 보관한 SHA-256이 다릅니다. 파일 출처를 확인하세요.",
    "archive": "전용 폴더에 보관한 원본 백업 파일과 소유자 권한을 확인하세요.",
    "version": "원래 설치 폴더, 기관 ID와 서버 판이 백업과 일치해야 합니다.",
    "history": "최신 자료와 백업 이력을 대조할 수 없습니다. 중지한 최신 서버의 data 사본과 최신 백업을 확인하세요.",
    "confirmation": "복원 연습에서 확인한 백업 ID를 --confirm에 정확히 입력하세요.",
    "fresh": "복원은 같은 경로에 새로 설치한 서버에서 계정 생성과 최초 실행 전에만 가능합니다.",
    "restore": "복원 결과를 확인하지 못했습니다. 서비스를 시작하지 말고 원본과 새 설치 폴더를 보존하세요.",
    "operation_failed": "도구와 설정 경로, 소유자 권한, 남은 공간을 확인하세요. 원본을 보존하세요.",
    "timeout": "점검 시간이 초과됐습니다. 서비스와 저장 장치의 상태를 확인하세요.",
    "interrupted": "작업이 중단됐습니다. 원본을 보존하고 설치 기록과 데이터 상태를 확인하세요.",
}


class Problem(ValueError):
    def __init__(self, code):
        super().__init__(HINTS[code])
        self.code = code


def need(condition, code):
    if not condition:
        raise Problem(code)


def _object(raw):
    parsed = json.loads(raw, object_pairs_hook=deployment_config._pairs, parse_constant=deployment_config._constant)
    if type(parsed) is not dict:
        raise ValueError
    return parsed


def _private(path, *, directory=True):
    info = path.lstat()
    return (path == path.resolve(strict=True) and info.st_uid == os.geteuid()
            and not info.st_mode & 0o077 and (stat.S_ISDIR(info.st_mode) if directory else
                                             stat.S_ISREG(info.st_mode) and info.st_nlink == 1))


def _read(path, limit):
    with _regular(path) as (stream, size):
        need(0 < size <= limit and _private(path, directory=False), "installation")
        return stream.read(size + 1)


def installation(root, profile):
    """Recheck the release that will execute, including scripts used by status."""
    need(all(_private(p) for p in (root, root / "run", root / "data")), "installation")
    need(not os.path.lexists(root / "run/upgrade.json") and
         not any((root / "run" / p).is_symlink() for p in ("control.sock", "supervisor.lock")), "installation")
    state = _object(_read(root / "installation.json", 8 << 20))
    manifest = state.get("source_manifest")
    edition = "google" if profile.get("google_client_enabled") else "standard"
    digest = MANIFESTS[edition]
    release = profile["installation_id"] + "-" + digest[:16]
    need(state.get("status") == "installed" and state.get("release_id") == release
         and sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == digest, "integrity")
    for script in ("deploy", "supervisor", "deployment_config"):
        relative = f"scripts/deploy/{script}.py"
        need(sha256(_read(root / "source" / relative, 1 << 20)).hexdigest() == manifest[relative], "integrity")
    python = root / ".venv/bin/python"
    need(python.parent == python.parent.resolve(strict=True) and python.is_file()
         and os.access(python, os.X_OK), "installation")
    rows = list(csv.reader(io.StringIO(_read(root / "pilot.csv", 1 << 20).decode("utf-8-sig"))))
    need([r for r in rows if r and r[0].strip() == "data_root"] == [["data_root", "data"]], "installation")
    return release


def _inspect(profile_path, kits, pins, scratch):
    snapshot = scratch / "profile.json"
    try:
        # Preserve the submitted bytes. Normalization adds deploy-only defaults
        # such as ssh_port which the institution input schema forbids.
        with _regular(profile_path) as (stream, size):
            need(0 < size <= deployment_config.MAX_PROFILE_BYTES, "configuration")
            snapshot.write_bytes(stream.read(size + 1))
        profile = host.profile_from(snapshot, host.machine())
    except (OSError, ValueError, KeyError):
        raise Problem("configuration") from None
    root = Path(profile["install_dir"])
    try:
        release = installation(root, profile)
        receipt = driver.exercise("inspect", snapshot, kits, pins)
        need(receipt.get("ok") is True and receipt.get("web_build_verified") is True, "integrity")
        need(release == installation(root, profile), "integrity")
    except Problem:
        raise
    except (OSError, KeyError, ValueError, RuntimeError, csv.Error):
        raise Problem("installation") from None
    return root, profile, release


def _execute(root, env, command, *args):
    if command == "rehearse":
        argv = [root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli", "rehearse-restore"]
    else:
        argv = [sys.executable, "-ESB", root / "source/scripts/deploy/deploy.py",
                command, "--profile", root / "deployment.json"]
    # The installer owns the transaction, including its interlocks. Avoid a second,
    # shorter timeout interrupting it between data and configuration publication.
    limit = {"check": 300, "status": 30, "rehearse": 7200}.get(command)
    # Ctrl+C must not kill the child between publishing data and replacing
    # pilot.csv. The installer finishes this transaction in a separate session.
    previous = {}
    try:
        if command == "restore":
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.signal(sig, lambda *_: None)
        process = driver.invoke([*argv, *args], root, env, timeout=limit)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if process.returncode and not (command == "check" and process.returncode == 2):
        raise ValueError
    result = _object(process.stdout)
    if result.get("ok") is not (process.returncode == 0) or type(result.get("result")) is not dict:
        raise ValueError
    return result


def _stopped(execute):
    try:
        status = execute("status")
        need(status.get("ok") is True and status["result"].get("running") is False and
             status["result"].get("control_unavailable", False) is False, "busy")
    except (ValueError, OSError, KeyError):
        raise Problem("busy") from None


def _stamp(archive, stream, size, digest):
    need(size > 0 and _private(archive, directory=False), "archive")
    need(file_digest(stream, "sha256").hexdigest() == digest, "digest")


def backup(root, destination, execute):
    location = destination.absolute()
    try:
        need(not location.is_relative_to(root) and _private(location), "destination")
    except OSError:
        raise Problem("destination") from None
    _stopped(execute)
    try:
        data = execute("backup", "--destination", location)["result"]
        sid, digest = data["snapshot_id"], data["sha256"]
        need(data.get("backup") == "completed" and isinstance(sid, str) and ID.fullmatch(sid)
             and isinstance(digest, str) and HASH.fullmatch(digest), "backup")
        name = f"autograde-backup-{sid}.tar.gz"
        need(data["archive"] == str(location / name), "backup")
        with _regular(location / name) as (stream, size):
            _stamp(location / name, stream, size, digest)
    except (OSError, ValueError, KeyError, TypeError):
        raise Problem("backup") from None
    return dict(ok=True, code="backed_up", filename=name, snapshot_id=sid, sha256=digest, size_bytes=size,
                message="백업을 대조했습니다. SHA-256은 백업 파일과 별도로 보관하고 복원 연습을 진행하세요.")


def _identify(archive, digest, root, release):
    """Read only the first, size-limited manifest after authenticating the supplied file digest."""
    try:
        need(HASH.fullmatch(digest), "digest")
        with _regular(archive) as (stream, size):
            _stamp(archive, stream, size, digest)
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r|gz") as package:
                entry = package.next()
                need(entry and entry.isfile() and entry.name == "manifest.json" and 0 < entry.size <= 128 << 20, "archive")
                data = _object(package.extractfile(entry).read())
        sid = data.get("snapshot_id")
        need(data.get("schema") == "autograde-backup-v1" and isinstance(sid, str) and ID.fullmatch(sid), "archive")
        need(data.get("release_id") == release and data.get("source_root") == str(root / "data"), "version")
        return sid
    except Problem:
        raise
    except (OSError, ValueError, EOFError, tarfile.TarError, RecursionError):
        raise Problem("archive") from None


def _history(info, sid, *, restored):
    code = "restore" if restored else "history"
    need(info.get("snapshot_id") == sid and info.get("restored") is restored
         and info.get("access_review_required") is False, code)
    checks = info.get("checks")
    keys = (*HISTORY, "external_digest_checked")
    need(type(checks) is dict and all(checks.get(key) is True for key in keys), code)
    return {key: True for key in keys}


def recover(root, release, request, execute):
    archive, reference = request.archive.absolute(), request.compare_data_root.absolute()
    apply = request.action == "restore"
    _stopped(execute)
    if apply:
        need(not any((root / "data").iterdir()) and not os.path.lexists(root / "run/supervisor.lock")
             and not os.path.lexists(root / "run/control.sock"), "fresh")
    try:
        need(not archive.is_relative_to(root) and not archive.is_relative_to(reference), "archive")
        need((not reference.is_relative_to(root) or (not apply and reference == root / "data"))
             and not root.is_relative_to(reference) and _private(reference), "history")
        need((reference / "state.sqlite3").is_file() and not (reference / "state.sqlite3").is_symlink(), "history")
    except OSError:
        raise Problem("history") from None
    digest = request.sha256.lower()
    sid = _identify(archive, digest, root, release)
    if apply:
        need(request.confirm == sid, "confirmation")
    args = [archive, "--sha256", digest, "--compare-data-root", reference]
    try:
        trial = execute("rehearse", *args)["result"]
        need(trial.get("services_started") is False and trial.get("offline_checks_passed") is True, "history")
        checks = _history(trial, sid, restored=False)
    except (OSError, ValueError, KeyError, TypeError):
        raise Problem("history") from None
    if not apply:
        return dict(ok=True, code="rehearsed", restored=False, started=False, snapshot_id=sid, checks=checks,
                    message="계정·좌석·제출·과제·파기 이력을 대조했습니다. 실제 데이터는 복원하지 않았습니다.")
    _stopped(execute)
    try:
        restored = execute("restore", "--archive", *args)["result"]
        count = restored["restored_course_count"]
        need(_history(restored, sid, restored=True) == checks and restored.get("started") is False
             and restored.get("release_id") == release and type(count) is int and count >= 0, "restore")
    except (OSError, ValueError, KeyError, TypeError):
        raise Problem("restore") from None
    return dict(ok=True, code="restored", restored=True, started=False, snapshot_id=sid, checks=checks,
                restored_course_count=count, message="복원 완료 · 서비스는 중지 상태입니다. 새 백업을 만든 후 수업을 확인하세요.")


def operate(request, pins):
    with TemporaryDirectory(prefix="ag-operate-") as work:
        scratch = Path(work).resolve()
        root, profile, release = _inspect(request.profile.absolute(), request.kits.absolute(), pins, scratch)
        env = driver.environment(scratch)

        def execute(command, *args):
            return _execute(root, env, command, *args)

        if request.action == "status":
            return diagnose.run(root, profile, execute)
        if request.action == "backup":
            return backup(root, request.destination, execute)
        return recover(root, release, request, execute)
