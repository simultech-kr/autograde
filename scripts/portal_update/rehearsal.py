"""Offline institution build rehearsal. Never takes an installation path or starts a service."""
from argparse import ArgumentParser, Namespace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

from scripts import portal_offline as runtime
from scripts.portal_installer.prepare import verified_server

HELP = {
    "host": "일반 계정, 운영체제와 Python 3.12를 확인하세요. Ubuntu 24.04 또는 Apple Silicon Mac이 필요합니다.",
    "installer": "기존 학교판 또는 새 운영 점검판의 표준판·Google 연동판 설치 ZIP 원본을 지정하세요.",
    "cache": "선택한 판과 CPU에 맞는 wheels와 npm 캐시를 원본으로 다시 준비하세요. 파일과 경로의 연결 여부도 확인하세요.",
    "kit": "기존 학교판의 Portal-Offline.pyz가 이 설치판·CPU와 일치하는지 지문을 대조하세요.",
    "destination": "새 캐시를 둘 실제 상위 폴더와 여유 공간을 확인하세요. 이미 있는 경로는 덮어쓰지 않습니다.",
    "tools": "Python의 venv·ensurepip, Node.js 24.15 이상 24.x 또는 26.x, npm과 실행 경로를 확인하세요.",
    "profile": "기관 설치 ZIP의 기본 설정과 임시 폴더를 확인하세요.",
    "venv": "Python 3.12 venv 구성 요소와 임시 폴더의 쓰기·실행 권한을 확인하세요.",
    "pip": "기종별 wheel 묶음과 Python 3.12의 일치 여부를 확인하세요.",
    "python_check": "서버 패키지와 Python 실행환경을 확인하세요. 기존 수업 DB를 변경하지 마세요.",
    "npm_ci": "Node.js·npm 버전, 오프라인 캐시와 임시 디스크 여유 공간을 확인하세요.",
    "next_build": "웹 빌드 단계입니다. CPU·메모리·여유 공간을 확인하고 같은 기종에서 다시 연습하세요.",
    "web_check": "설치 ZIP과 내장 웹 모듈, 산출물 검증 상태를 확인하세요.",
    "scratch": "임시 경로의 소유자, 권한과 디스크 여유 공간을 확인하세요.",
    "cleanup": "임시 파일을 정리하지 못했습니다. 이 실행 전용 임시 폴더의 점유 상태를 확인하세요.",
}


def _target():
    system = {"linux": "ubuntu", "darwin": "macos"}.get(sys.platform)
    target = next((k for k, v in runtime.CPUS.items() if k.startswith(str(system) + "-")
                   and v == platform.machine()), None)
    runtime.require(target, "host")
    runtime.host(target)
    return target


def _phase(args):
    command = [str(a) for a in args]
    if command[1:3] == ["-m", "venv"]:
        return "venv"
    if command[1:4] == ["-m", "pip", "install"]:
        return "pip"
    if command[1:3] == ["run", "build"]:
        return "next_build"
    if command[1:2] == ["ci"]:
        return "npm_ci"
    return "python_check"


def _command(args, *, cwd=None, env=None, timeout=900):
    # These build steps use no captured return value. Discard child output
    # rather than collecting error strings which may contain local paths.
    with subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            status = child.wait(timeout=timeout)
        except BaseException:
            # Stop only this private build group, including npm's worker processes.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
        if status:
            raise RuntimeError("build step failed")


def _runner(result, run=_command):
    def execute(argv, *, cwd=None, capture=False, timeout=900, env=None, initial_identity=False):
        phase = _phase(argv)
        result["phase"] = phase
        runtime.require(not capture and not initial_identity and timeout == 900, phase)
        start = time.monotonic()
        try:
            run([str(arg) for arg in argv], cwd=cwd, env=env, timeout=timeout)
        finally:
            row = result["timings"].setdefault(phase, dict(calls=0, total_ms=0, longest_ms=0))
            ms = int((time.monotonic() - start)*1000)
            row.update(calls=row["calls"] + 1, total_ms=row["total_ms"] + ms,
                       longest_ms=max(row["longest_ms"], ms))
        if phase in ("npm_ci", "next_build"):
            result["phase"] = "web_check"
    return execute


def _extract(kit, fingerprint, items, destination):
    # Only read data named by the reviewed dependency list. Never start, import
    # or extract the code or paths supplied by the previous installation kit.
    blob = runtime.read(kit, 140 << 20, "kit")
    runtime.require(sha256(blob).hexdigest() == fingerprint, "kit")
    with ZipFile(BytesIO(blob)) as archive:
        expected = {"data/" + v for v in items.values()} | {"__main__.py", "meta.json"}
        runtime.require(len(archive.infolist()) == len(expected) and set(archive.namelist()) == expected, "kit")
        for name, pin in items.items():
            entry = archive.getinfo("data/" + pin)
            runtime.require(0 < entry.file_size <= 80 << 20, "kit")
            body = archive.read(entry)
            runtime.require(sha256(body).hexdigest() == pin, "kit")
            runtime.write(destination / name, body)


def _inputs(installer, cache, catalog, target, tmp, result, kit=None):
    result["phase"] = "installer"
    data = runtime.read(installer, 34 << 20, "installer")
    pin = sha256(data).hexdigest()
    item = catalog["installers"].get(pin)
    runtime.require(item is not None, "installer")
    result.update(edition=item["edition"], release=item["release"], installer_sha256=pin)
    files = verified_server(BytesIO(data), item["edition"], item["server_sha256"])
    for name, body in files.items():
        if name.startswith("source/"):
            runtime.write(tmp / name, body)
    key = item["edition"] + "-" + target
    items = catalog["packages"][key]
    if kit:
        result["phase"] = "kit"
        _extract(kit, catalog["kits"][key], items, tmp)
    else:
        result["phase"] = "cache"
        for name, digest in items.items():
            payload = runtime.read(cache / name, 80 << 20, "cache")
            runtime.require(sha256(payload).hexdigest() == digest, "cache")
            runtime.write(tmp / name, payload)
    result["verified_packages"] = len(items)
    return tmp / "source"


def _build(args, tmp, catalog, result):
    source = _inputs(args.installer, args.cache, catalog, result["target"], tmp, result, args.from_kit)
    result["phase"] = "tools"
    with runtime.isolated(tmp, None, source) as deploy:
        tools = runtime.tools()
        result["phase"] = "profile"
        stub = Namespace(prepared=source, action="build-check")
        profile = runtime.profile_for(stub, tmp, source, result, deploy)
        previous = deploy.execute
        try:
            runtime.require(previous.__kwdefaults__["timeout"] == 900, "profile")
            deploy.execute = _runner(result)
            result["phase"] = "web_check"
            digest = runtime.trial(deploy, source, profile, tools)
            result["phase"] = "web_check"
            runtime.require(re.fullmatch("[0-9a-f]{64}", digest) and
                            {"venv", "pip", "python_check", "npm_ci", "next_build"} == set(result["timings"]),
                            "web_check")
        finally:
            deploy.execute = previous
    result.update(web_verified=True)


def _new_parent(cache):
    runtime.require(cache.parent.resolve(strict=True) == cache.parent and cache.name not in ("", ".", "..")
                    and cache.parent.is_dir() and not os.path.lexists(cache), "destination")
    return cache.parent.stat()


def _publish_cache(args, catalog, result, parent):
    from scripts.institution_receiving.receive import _publish
    key = result["edition"] + "-" + result["target"]
    result["phase"] = "destination"
    runtime.require(os.path.samestat(parent, _new_parent(args.cache)), "destination")
    with TemporaryDirectory(dir=args.cache.parent, prefix=".autograde-") as scratch:
        out = Path(scratch) / "verified"
        out.mkdir(mode=0o700)
        # Publish clean package bytes only, never npm's mutable build cache.
        result["phase"] = "kit"
        _extract(args.from_kit, catalog["kits"][key], catalog["packages"][key], out)
        result["phase"] = "destination"
        runtime.require(os.path.samestat(parent, _new_parent(args.cache)), "destination")
        _publish(out, args.cache)
        result["cache_created"] = True


def rehearse(args, catalog):
    result = dict(schema="autograde.build-rehearsal.v1", ok=False, phase="host",
                  installed=False, services_started=False, production_approved=False, cache_created=False,
                  timed_out=False, web_verified=False, command_timeout_seconds=900, timings={})
    folder = None
    try:
        result["target"] = _target()
        if args.from_kit:
            result["phase"] = "destination"
            parent = _new_parent(args.cache)
        result["phase"] = "scratch"
        with TemporaryDirectory(prefix="autograde-build-") as name:
            folder = Path(name).resolve(strict=True)
            _build(args, folder, catalog, result)
        result["phase"] = "installer"
        runtime.require(sha256(runtime.read(args.installer, 34 << 20, "installer")).hexdigest()
                        == result["installer_sha256"], "installer")
        if args.from_kit:
            _publish_cache(args, catalog, result, parent)
        result.update(phase="complete", ok=True)
    except subprocess.TimeoutExpired:
        result["timed_out"] = True
    except (Exception, KeyboardInterrupt):
        # Information for field staff is closed over the phase names above.
        # Never emit argv, exceptions, log fragments or local paths.
        result["ok"] = False
    result["temporary_removed"] = folder is None or not os.path.lexists(folder)
    if not result["temporary_removed"]:
        result.update(ok=False, phase="cleanup")
    if not result["ok"]:
        result["message"] = HELP.get(result["phase"], HELP["scratch"])
        if result["timed_out"]:
            result["message"] = "명령 실행 시간 제한에 도달했습니다. " + result["message"]
    return result


def main(catalog):
    cli = ArgumentParser(description="기존 서버를 변경하지 않고 임시 경로에서 기관 설치판의 빌드를 연습합니다.",
                         allow_abbrev=False)
    cli.add_argument("--installer", type=Path, required=True, help="보관한 포털 설치 ZIP 절대 경로")
    cli.add_argument("--cache", type=Path, required=True, help="wheels와 npm이 있는 폴더의 절대 경로")
    cli.add_argument("--from-kit", type=Path, help="학교판 Portal-Offline.pyz로 연습하고 성공하면 --cache에 새 캐시를 만듭니다.")
    options = cli.parse_args()
    if not all(p.is_absolute() and ".." not in p.parts for p in (options.installer, options.cache, options.from_kit) if p):
        cli.error("설치 ZIP과 캐시를 절대 경로로 지정하세요.")
    os.umask(0o077)
    result = rehearse(options, catalog)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1
