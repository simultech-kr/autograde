"""기관용 Python 수업의 공통 피드백 20명 점검 도구."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
import signal
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

QA_CHECKER = "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2"
PINS = {}
RELEASE = PINS.get("release", "R10.49.15")
FOLLOWUP = RELEASE != "R10.49.15"
SCHEMA = "autograde.batch-feedback-check.v2" if FOLLOWUP else "autograde.batch-feedback-check.v1"
RUNNER = "check-python-institution.pyz"
TEST = "test_python_batch_capacity"
FILE = "tests/isolated/" + TEST + ".py"
KIT = "Autograde-Institution-Python.tar.gz"
WORKERS = 8
COUNTS = dict(students=20, same_case_failures=20, publications=1, recipients=20, acknowledgements=20,
              foreign_reads_denied=20, foreign_acknowledgements_denied=20, duplicate_denied=1,
              latest_scores_unchanged=20, pending_after=0, verified_logouts=20)
if FOLLOWUP:
    COUNTS.update(followup_retries=20, followup_improved=20, followup_compared=20,
                  followup_confirmed=20, followup_private_denials=20)
HELP = {"input": f"{RELEASE} 원본 검사기와 선택한 판의 설치 파일을 확인하세요.",
        "host": "전용 시험 장비의 Python 3.12, Git, Node.js, npm, Nginx, Docker, OpenSSL 설치를 확인하세요.",
        "ports": "18080~18082 포트가 사용 중입니다. 운영 서버를 중지하지 말고 다른 시험 장비를 사용하세요.",
        "docker": "전용 시험 장비의 로컬 Docker Unix 소켓을 선택하세요. 원격 Docker는 사용할 수 없습니다.",
        "image": "이 장비에 맞는 기관용 Linux 채점 이미지를 먼저 Docker에 설치하세요.",
        "dependencies": "Python 가상환경과 잠금 패키지 설치 환경을 확인하세요.",
        "test": "임시 설치, Next.js 빌드, 격리 채점과 피드백 절차를 확인하세요.",
        "interrupted": "시험이 중단되거나 제한 시간을 넘겼습니다. 시험 장비의 상태를 확인한 뒤 다시 실행하세요.",
        "cleanup": "시험 서비스의 종료를 확인하지 못했습니다. 전용 시험 장비에서 ag-feedback- 임시 경로의 supervisor와 Nginx를 확인하세요. 포트 번호만으로 다른 서비스를 중지하지 마세요.",
        "evidence": "단일 시험 통과 기록과 20명 검증 수치가 일치하지 않습니다."}
STAGES = {
    "enroll": "임시 수업은 열렸습니다. 합성 계정 20명의 수강 등록과 웹 제출 설정을 확인하세요.",
    "first": "첫 제출 단계입니다. 채점 작업자와 자전거 실습의 부분 점수 60점, 테스트 3 실패를 확인하세요.",
    "send": "공통 피드백 단계입니다. 대상 20명, 미리보기, 공개와 중복 방지를 확인하세요.",
    "acknowledge": "확인 응답 단계입니다. 본인 확인 시각과 다른 학생의 조회·대리 응답 차단을 확인하세요.",
    "retry": "재제출 단계입니다. 공식 제출 이력의 최신 100점과 이전 최고 60점을 확인하세요.",
    "comparison": "코드 비교 단계입니다. 피드백 이후 변화에서 확인 기록, 테스트 3·4와 두 답안을 확인하세요.",
    "access": "열람 권한 점검 단계입니다. 첫 제출의 피드백 유지와 학생의 교수자 화면 접근 차단을 확인하세요.",
    "logout": "로그아웃 단계입니다. 세션 종료와 이전 계정 정보가 남지 않는지 확인하세요.",
}
if FOLLOWUP:
    HELP.update(STAGES)


def _failed_stage(output):
    """Expose only a known checkpoint. Raw pytest output may include private submissions."""
    stage = "test"
    output.seek(0)
    for line in output.read(65536).splitlines():
        if line.startswith(b"FEEDBACK_STAGE "):
            candidate = line[15:].decode("ascii", "replace")
            if candidate in STAGES:
                stage = candidate
    return stage


def _stage(tool, folder, edition, stage):
    if folder != folder.resolve(strict=True) or (folder / edition).is_symlink():
        raise ValueError
    with ZipFile(tool) as archive:
        members = PINS["members"]
        if (members[RUNNER] != QA_CHECKER or sorted(archive.namelist()) != sorted([*members, "__main__.py"])):
            raise ValueError
        files = {}
        for name, digest in members.items():
            if archive.getinfo(name).file_size > 4 << 20:
                raise ValueError
            data = archive.read(name)
            if sha256(data).hexdigest() != digest:
                raise ValueError
            files[name] = data
    runner = stage / RUNNER
    runner.write_bytes(files.pop(RUNNER))
    qa = runpy.run_path(str(runner))
    kit = qa["verified_copy"](folder / edition / KIT, PINS["kits"][edition], stage / "kit.tar.gz")
    root = qa["unpack"](kit, runner, stage)
    for name, data in files.items():
        with (root / name).open("xb") as stream:
            stream.write(data)
    return qa, kit, root


def _metrics(payload, edition, pin):
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError
        return dict(items)
    if len(payload) > 2048:
        raise ValueError
    data = json.loads(payload, object_pairs_hook=unique)
    expected = dict(COUNTS, target=edition, kit_sha256=pin)
    if data != expected or any(type(data[key]) is not int for key in COUNTS):
        raise ValueError
    return dict(COUNTS)


def _local_docker():
    # Inspect only CLI metadata before the pinned runner contacts any daemon.
    host = os.environ.get("DOCKER_HOST")
    if not host or os.environ.get("DOCKER_CONTEXT"):
        host = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            stderr=subprocess.DEVNULL, timeout=10).decode().strip()
    if not host.startswith("unix:///") or not Path(host.removeprefix("unix://")).is_socket():
        raise ValueError
    return host


def _wheelhouse(env):
    if os.environ.get("PIP_NO_INDEX") == "1":
        env["PIP_NO_INDEX"] = "1"
        value = os.environ.get("PIP_FIND_LINKS")
        if value:
            # prepare_offline_classroom exports one Path.as_uri() value, including
            # percent-encoded whitespace. Never turn a remote host into a local path.
            uri = value.startswith("file:")
            if uri:
                parsed = urlsplit(value)
                folder = Path(unquote(parsed.path, errors="strict"))
                if (parsed.netloc or not folder.is_absolute() or folder.as_uri() != value
                        or ".." in folder.parts or str(folder).startswith("//")):
                    raise ValueError
            else:
                folder = Path(value)
            if (not folder.is_absolute() or folder.is_symlink() or not folder.is_dir()
                    or any(ord(c) < 32 or ord(c) == 127 for c in str(folder))):
                raise ValueError
            resolved = folder.resolve(strict=True)
            if not uri and any(c.isspace() for c in value + str(resolved)):
                raise ValueError
            env["PIP_FIND_LINKS"] = resolved.as_uri() if uri else str(resolved)


def _stop_trial(stage, python, env):
    # The supervisor has its own session. Use the pinned installer and this
    # trial's private control socket, never a host PID or a shared TCP port.
    trial = stage / "ag-setup-batch"
    server = trial / "server"
    if (trial / ".stop-required").exists():
        source = trial / "kit/Autograde-Institution-Python/source"
        profile = trial / "local.json"
        if (source.resolve(strict=True) != source or server.resolve(strict=True) != server
                or profile.is_symlink() or json.loads(profile.read_bytes())["install_dir"] != str(server)):
            raise ValueError
        output = subprocess.check_output(
            [python, "-B", source / "scripts/deploy/deploy.py", "stop", "--profile", profile],
            cwd=source, env=env, stderr=subprocess.DEVNULL, timeout=110)
        reply = json.loads(output.splitlines()[-1])
        if reply["ok"] is not True or reply["result"]["running"] is not False:
            raise ValueError
    if any(os.path.lexists(server / "run" / name) for name in ("control.sock", "nginx.pid")):
        raise ValueError


def _rehearse(cmd, root, stage, env, result):
    def cancel(*_):
        raise KeyboardInterrupt

    # Let pytest unwind the proxy and portal fixtures, including the ASGI
    # shutdown grace period, before escalating only within our child session.
    previous = signal.signal(signal.SIGTERM, cancel)
    try:
        with tempfile.TemporaryFile(dir=stage) as out:
            child = subprocess.Popen(cmd, cwd=root, env=env, start_new_session=True,
                                     stdout=out, stderr=subprocess.DEVNULL)
            try:
                if child.wait(timeout=1800):
                    if FOLLOWUP:
                        result["failed_stage"] = _failed_stage(out)
                    raise ValueError
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                result["failed_stage"] = "interrupted"
                child.send_signal(signal.SIGINT)
                try:
                    child.wait(timeout=115)
                except subprocess.TimeoutExpired:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        if child.poll() is None:
                            os.killpg(child.pid, signal.SIGKILL)
                        child.wait(timeout=10)
                raise ValueError from None
            finally:
                try:
                    _stop_trial(stage, cmd[0], env)
                except Exception:
                    result["failed_stage"] = "cleanup"
                    raise
            out.seek(0)
            return out.read()
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run(qa, root, stage, kit, result):
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64", "amd64": "amd64"}[platform.machine()]
    pin = PINS["images"][arch]
    image = f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
    result["failed_stage"] = "docker"
    local = _local_docker()
    result["failed_stage"] = "host"
    try:
        current = qa["host_checks"](image)
    except qa["Failure"] as exc:
        if str(exc) in HELP:
            result["failed_stage"] = str(exc)
        raise
    if current != "linux/" + arch:
        raise ValueError
    result.update(image_sha256=pin, image_platform=current, workers=WORKERS, failed_stage="dependencies")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "PYTEST", "VIRTUAL_ENV", "NODE_OPTIONS", "DOCKER_CONTEXT", "PIP_"))
           or k in {"PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CERT", "PIP_CLIENT_CERT"}}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", NEXT_TELEMETRY_DISABLED="1",
               DOCKER_HOST=local, AUTOGRADE_BATCH_STAGE=str(stage), PIP_CONFIG_FILE=os.devnull,
               npm_config_update_notifier="false", PIP_DISABLE_PIP_VERSION_CHECK="1")
    # Only the packaged release may select the trial mode. A shell setting
    # cannot omit the follow-up checks or add them to a batch-only trial.
    env.pop("AUTOGRADE_CHECK_FOLLOWUP", None)
    if FOLLOWUP:
        env["AUTOGRADE_CHECK_FOLLOWUP"] = "1"
    _wheelhouse(env)
    python = qa["environment"](root, stage, env)
    result["failed_stage"] = "test"
    xml, temp = stage / "report.xml", stage / "pytest"
    cmd = [python, "-IB", "-m", "pytest", "-q", "-s", "--tb=no", "-p", "no:cacheprovider",
           "--junitxml", xml, "--basetemp", temp, FILE + "::" + TEST, "--rehearse-institution-install",
           "--candidate-archive", kit, "--candidate-sha256", result["kit_sha256"],
           "--isolated-grading-image", image, "--classroom-workers", str(WORKERS)]
    output = _rehearse(cmd, root, stage, env, result)
    result["failed_stage"] = "evidence"
    qa["verify_junit"](xml, TEST)
    marker = b"WEB_BATCH_GUIDANCE_METRICS "
    payload, = (line[len(marker):] for line in output.splitlines() if line.startswith(marker))
    saved, = (file for file in temp.glob("*/batch-capacity.json") if not file.parent.is_symlink())
    if saved.is_symlink() or saved.stat().st_size > 2049 or saved.read_bytes() != payload + b"\n":
        raise ValueError
    result["metrics"] = _metrics(payload, result["edition"], result["kit_sha256"])


def execute(tool, folder, edition, run):
    result = dict(schema=SCHEMA, release=RELEASE, edition=edition,
                  mode="run" if run else "verify-only", synthetic=True, production_approved=False,
                  started_utc=datetime.now(timezone.utc).isoformat(), passed=False, failed_stage="input")
    try:
        with tempfile.TemporaryDirectory(prefix="ag-feedback-", dir="/tmp") as tmp:
            stage = Path(tmp).resolve()
            qa, kit, root = _stage(tool, folder, edition, stage)
            result.update(kit_sha256=PINS["kits"][edition], runner_sha256=QA_CHECKER,
                          test_sha256=PINS["members"][FILE], tool_sha256=qa["sha"](tool))
            if run:
                result["failed_stage"] = "host"
                _run(qa, root, stage, kit, result)
        del result["failed_stage"]
        result["passed"] = True
    except Exception:
        # Never place pytest logs, paths, local identities or credentials in evidence.
        result["guidance"] = HELP[result["failed_stage"]]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--root", type=Path, help="압축을 푼 기관 패키지 루트. 기본값은 검사기 폴더입니다.")
    parser.add_argument("--report", type=Path, help="새 JSON 파일 경로. 기본값은 표준 출력입니다.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="전용 시험 장비에서 임시 설치 및 20명 시험 실행")
    mode.add_argument("--verify-only", action="store_true", help="파일 무결성만 검사합니다. 기본 동작입니다.")
    args = parser.parse_args()
    tool = Path(sys.argv[0]).absolute()
    folder = args.root.absolute() if args.root else tool.parent
    if args.report and os.path.lexists(args.report):
        parser.error("결과를 저장할 새 파일 경로를 지정하세요.")
    result = execute(tool, folder, args.edition, args.run)
    data = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if args.report:
        with open(args.report, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            stream.write(data + "\n")
    print(data)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
