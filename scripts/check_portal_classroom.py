"""Check one institutional Ubuntu installer, then optionally rehearse only a synthetic classroom."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "tests/isolated"
sys.path[:0] = [str(ROOT), str(QA)]
try:
    import check_fit_release as fit
    from institution_guard import exclusive_rehearsal
    from scripts.qa_files import _cli_path, _read
    from scripts.classroom_trial_summary import render as render_summary
    from scripts.classroom_trial import GRADERS, IMAGES
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.institution_receiving import receive
    from scripts.portal_setup import host
    from scripts.portal_update import fit_release as release
finally:
    del sys.path[:2]

SETUP = "Autograde-Setup.pyz"
OPERATE = "Autograde-Operate.pyz"
TRIAL = QA / "check_setup_first_class.py"
FIELD = "Autograde-Ubuntu-Field-R10.49.46"
FIELD_PIN = "63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4"
FIELD_KITS = {
    "arm64": "bfe9356e07572c832f4208722a88bf40b396b2fedf1cc6079387a01ff04100bd",
    "amd64": "9ac5f8cbc0920cf41ad836faacda8eafb8dbb64ba88b796c1a16ef7196b9b8b8",
}
QA_DEPS = {
    "amd64": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
    "arm64": "d3926703de45ab0e382860670c1a458552e03525db3c9f5a1e9e0dad6faf1114",
}
GUIDANCE = {
    "python": "일반 사용자로 QA 가상환경의 Python 3.12에서 -ISB로 실행하세요.",
    "media": "R10.49.54 Ubuntu 원본 ZIP의 이름, 선택한 판, 지문, 링크 여부와 읽기 권한을 확인하세요.",
    "field": "Autograde-Ubuntu-Field-R10.49.46.zip 원본과 채점 도구·오프라인 의존성의 지문을 확인하세요.",
    "target": "Ubuntu 24.04 시험 서버의 CPU에 맞는 설치본을 선택하세요.",
    "station": "운영 설정 또는 기존 컨테이너가 감지됐습니다. 기존 서버를 변경하지 말고 전용 시험 장비를 사용하세요.",
    "ports": "로컬 TCP 18080~18082와 UDP 18082가 비어 있는 다른 시험 장비에서 실행하세요.",
    "space": "시험 장비의 /tmp 쓰기 권한과 여유 공간 6 GiB를 확인하세요.",
    "tools": "Python 3.12와 venv, Git, Nginx, npm, 정식 Node.js 24.15 이상 24.x 또는 26.x를 확인하세요.",
    "qa": "전체 소스의 QA 도구와 전용 가상환경에 설치한 dev, server 의존성을 확인하세요.",
    "engine": "시험 전용 로컬 Docker Unix 소켓, 일반 계정 권한과 Linux 엔진 CPU를 확인하세요.",
    "grader": "서버 CPU용 Python 채점 이미지가 미리 등록됐는지 해당 채점 도구의 --check로 확인하세요.",
    "output": "입력 ZIP 폴더 밖에 아직 존재하지 않는 새 폴더를 지정하세요.",
    "trial": "합성 수업을 마치지 못했습니다. 전용 시험 장비의 상태와 여유 공간을 확인하고 처음부터 다시 실행하세요.",
    "restore": "백업 후 재설치·복원 또는 재제출 검증에 실패했습니다. 시험 장비와 채점 이미지 상태를 확인하세요.",
    "receipt": "실제 설치·복원·재제출 결과가 검증 기준과 다릅니다. 동일한 판의 코드와 원본을 사용하세요.",
    "interrupted": "점검이 중단되었습니다. 시험 장비에서 남은 서비스와 임시 파일을 확인하세요.",
    "internal": "시험 환경과 도구 버전을 확인하세요. 서비스나 시험 장비의 로그를 공개하지 마세요.",
}


class Stop(Exception):
    """Only public, non-user-controlled error codes may be reported."""


def require(ok, code):
    if not ok:
        raise Stop(code)


@contextmanager
def step(code):
    try:
        yield
    except Stop:
        raise
    except Exception:
        # No paths, child process output, environment values or exception messages in field reports.
        raise Stop(code) from None


def installer(archive, edition):
    """Authenticate the exact outer bytes before reading only three fixed member names."""
    with step("media"):
        target, = [f"ubuntu-{cpu}" for cpu in IMAGES
                   if archive.name == f"Autograde-Server-{release.VERSION}-{edition}-ubuntu-{cpu}.zip"]
        raw = _read(archive, 160 << 20)
        require(sha256(raw).hexdigest() == release.DELIVERIES[archive.name], "media")
        compact = f"Autograde-Compact-{edition}-{target}.zip"
        pins = {SETUP: release.SETUP_PIN, OPERATE: release.OPERATIONS_PIN, compact: fit._catalog()[compact]}
        with ZipFile(BytesIO(raw)) as z:
            members = {name: z.read(name) for name in pins}
        require(all(sha256(data).hexdigest() == pins[name] for name, data in members.items()), "media")
    return target, members


def image_for(cpu):
    pin = IMAGES[cpu]
    return f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"


def prepare_qa(field, output, archive, cpu):
    """Copy only the pinned Linux grader and QA wheels. Never execute the field archive."""
    with step("field"):
        require(field.name == FIELD + ".zip", "field")
        with _regular(field) as (source, size):
            require(0 < size <= 600 << 20 and file_digest(source, "sha256").hexdigest() == FIELD_PIN, "field")
            source.seek(0)
            with ZipFile(source) as container:
                kit = container.read(f"{FIELD}/{cpu}/{FIELD}-{cpu}.zip")
                # dev includes google-auth for both editions. No .46 application code is copied.
                cache = container.read(f"{FIELD}/offline/google/ubuntu-{cpu}.zip")
        require(sha256(kit).hexdigest() == FIELD_KITS[cpu] and sha256(cache).hexdigest() == QA_DEPS[cpu], "field")
        with ZipFile(BytesIO(kit)) as bundle:
            grader = bundle.read("grader.pyz")
        require(sha256(grader).hexdigest() == GRADERS[cpu], "field")
        with ZipFile(BytesIO(cache)) as deps:
            wheels = {name: deps.read(name) for name in deps.namelist()
                      if re.fullmatch(r"wheels/[A-Za-z0-9_.+-]+\.whl", name)}
        require(len(wheels) == 25, "field")
    with step("output"):
        require(not output.is_relative_to(field.parent) and not any(p.samefile(field.parent) for p in output.parents),
                "output")
        with receive.destination(output, archive.parent) as dest:
            receive._write(dest / f"Autograde-Python-Grader-linux-{cpu}.pyz", grader)
            (dest / "wheels").mkdir(mode=0o700)
            for name, body in wheels.items():
                receive._write(dest / name, body)
    return len(wheels)


def run(command, env):
    return subprocess.run(command, env=env, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=30, text=True).stdout.strip()


def docker(env, cpu):
    with step("engine"):
        # Resolve the current context once. Do not pass the caller's Docker configuration to the trial.
        probe = {**env, **{k: os.environ[k] for k in ("HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")
                           if k in os.environ}}
        host.local_engine(probe)
        env["DOCKER_HOST"] = probe["DOCKER_HOST"]
        server = run(["docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"], env)
        require(server in {"linux/" + cpu, "linux/" + {"amd64": "x86_64", "arm64": "aarch64"}[cpu]}, "engine")
        require(not run(["docker", "ps", "--all", "--quiet"], env), "station")
    with step("grader"):
        pin = image_for(cpu)
        details = run(["docker", "image", "inspect", "--format",
                       "[{{json .Os}},{{json .Architecture}},{{json .RepoDigests}}]", pin], env)
        system, arch, digests = json.loads(details)
        require(system == "linux" and arch == cpu and isinstance(digests, list)
                and (pin in digests or pin.removeprefix("docker.io/library/") in digests), "grader")


def check_station(target, paths):
    with step("target"):
        require(host.machine() == target, "target")
    with step("station"):
        require(not any(k in os.environ for k in ("AUTOGRADE_CONFIG", "AUTOGRADE_PILOT_CONFIG", "SUDO_USER")), "station")
        for path in paths:
            require(not any(os.path.lexists(parent / marker) for parent in (path, *path.parents)
                            for marker in ("pilot.csv", "deployment.json", "data/state.sqlite3", "run/control.sock")),
                    "station")
    with step("ports"):
        with exclusive_rehearsal():
            pass  # The running trial acquires this same lock again before changing anything.
    with step("space"):
        require(os.access("/tmp", os.W_OK | os.X_OK) and shutil.disk_usage("/tmp").free >= 6 << 30, "space")
    with step("tools"):
        env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", PYTHONDONTWRITEBYTECODE="1",
                   NEXT_TELEMETRY_DISABLED="1")
        require(all(Path(p).is_absolute() for p in env["PATH"].split(os.pathsep)), "tools")
        require(all(shutil.which(p, path=env["PATH"]) for p in ("node", "npm", "git", "nginx", "docker")), "tools")
        require(re.fullmatch(r"v(?:24\.(?:1[5-9]|[2-9]\d|\d{3,})|26\.\d+)\.\d+",
                             run(["node", "--version"], env)), "tools")
        # Minimal Ubuntu installations need not provide an unversioned python3 shim.
        run([sys.executable, "-ISB", "-c", "import ensurepip, sys, venv; assert sys.version_info[:2] == (3,12)"], env)
    with step("qa"):
        run([sys.executable, "-IB", "-c",
             "import cryptography, defusedxml, google.auth, h11, openpyxl, pyjevsim, pytest, "
             "python_multipart, requests, uvicorn"], env)
        run([sys.executable, "-IB", TRIAL, "--help"], env)
    docker(env, target.removeprefix("ubuntu-"))
    return env


def receipt(raw, edition, target):
    """Reuse the reviewed .54 shape. Unknown fields (including private logs) prevent publication."""
    with step("receipt"):
        data = json.loads(raw, object_pairs_hook=_unique)
        fit.linux_install(data, edition, target)
    return data


def rehearse(output, archive, members, edition, target, env):
    with step("output"), receive.destination(output, archive.parent) as dest:
        with step("trial"), TemporaryDirectory(prefix="ag-station-", dir="/tmp") as temp:
            work = Path(temp).resolve(strict=True)
            kits = work / "kits"
            kits.mkdir(mode=0o700)
            for name, contents in members.items():
                receive._write((work if name in (SETUP, OPERATE) else kits) / name, contents)
            result = work / "verified.json"
            command = [sys.executable, "-IB", TRIAL, "--release", "54", "--edition", edition, "--kits", kits,
                       "--tool", work / SETUP, "--sha256", release.SETUP_PIN, "--operations", work / OPERATE,
                       "--operations-sha256", release.OPERATIONS_PIN, "--output", result]
            child = subprocess.run(command, cwd=work, env=dict(env, HOME=str(work), TMPDIR=str(work)), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if child.returncode:
                if f"{edition} · same-path replacement".encode() in child.stderr:
                    raise Stop("restore")
                raise Stop("trial")
            with step("receipt"):
                verified = receipt(_read(result, 64 << 10), edition, target)
                summary = render_summary(verified)
        receive._write(dest / "rehearsal.json", json.dumps(verified, indent=2, sort_keys=True).encode() + b"\n")
        receive._write(dest / "RESULT.html", summary)
    return verified


def execute(args):
    require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "python")
    archive = args.archive.absolute()
    target, members = installer(archive, args.edition)
    result = dict(ok=True, release=release.VERSION, edition=args.edition, target=target, action="verify",
                  archive_sha256=release.DELIVERIES[archive.name], synthetic=True, services_started=False,
                  rehearsal_passed=False, production_approved=False, external_google_account_tested=False)
    if args.verify_only:
        return result
    if args.prepare_qa:
        del members
        cpu = target.removeprefix("ubuntu-")
        count = prepare_qa(*args.prepare_qa, archive, cpu)
        result.update(action="prepare-qa", wheels=count, grader_sha256=GRADERS[cpu], field_sha256=FIELD_PIN)
        return result
    output = args.rehearse.absolute() if args.rehearse else None
    paths = (ROOT, Path.cwd(), archive.parent) + ((output.parent,) if output else ())
    env = check_station(target, paths)
    result.update(action="preflight", grader=image_for(target.removeprefix("ubuntu-")))
    if output:
        verified = rehearse(output, archive, members, args.edition, target, env)
        result.update(action="rehearse", services_started=True, rehearsal_passed=True,
                      scores=verified["portal_and_api_history"], previous_best=verified["previous_best"],
                      restored=True, clean_stops=verified["clean_stops"])
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "인자를 확인하세요. --help에서 설치 파일과 시험 모드를 확인할 수 있습니다.\n")


def main(argv=None):
    parser = Parser(allow_abbrev=False, description="Ubuntu 24.04 전용 시험 장비에서 R10.49.54를 확인합니다.")
    parser.add_argument("--edition", required=True, choices=("standard", "google"))
    parser.add_argument("--archive", required=True, type=_cli_path, help="압축을 풀지 않은 Ubuntu 통합 설치 ZIP")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true", help="장비 점검을 생략하고 파일만 확인")
    mode.add_argument("--prepare-qa", nargs=2, type=_cli_path, metavar=("FIELD_ZIP", "NEW_FOLDER"),
                      help="R10.49.46 현장 진단 ZIP에서 채점 도구와 QA 패키지만 새 폴더에 복사")
    mode.add_argument("--rehearse", type=_cli_path, metavar="NEW_FOLDER", help="합성 수업과 복원 시험 후 새 폴더에 결과 저장")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = execute(args)
    except (Stop, KeyboardInterrupt) as exc:
        code = "interrupted" if isinstance(exc, KeyboardInterrupt) else exc.args[0]
        result = dict(ok=False, code=code, message=GUIDANCE[code], production_approved=False)
    except Exception:
        result = dict(ok=False, code="internal", message=GUIDANCE["internal"], production_approved=False)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif not result["ok"]:
        print(result["message"], file=sys.stderr)
    else:
        message = {"verify": "설치 파일 일치 · 장비 점검과 합성 수업은 실행하지 않았습니다.",
                   "prepare-qa": "채점 도구와 QA 패키지 25개를 복사했습니다. 설치·실행은 하지 않았습니다.",
                   "preflight": "장비 점검 통과 · 합성 수업은 실행하지 않았습니다.",
                   "rehearse": "합성 수업·복원 통과 · 최신 점수 60, 이전 최고 100 · RESULT.html에서 결과 보기"}
        print(release.VERSION, result["target"], result["edition"], message[result["action"]])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
