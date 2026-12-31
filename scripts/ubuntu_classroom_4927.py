"""Standalone Ubuntu 24.04 classroom rehearsal, R10.49.27. No Docker provisioning."""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile

SERVERS = {
    "standard": "4812eaeec1f5195704a4d8b8b3b47476b5b155c59c0eea5418905d6a8e8a84e6",
    "google": "04182ab4a538a50b748d08c401d08a86515659a687b99d2609a8d6f5f520efe6",
}
RUNNER = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
IMAGES = {
    "arm64": "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
    "amd64": "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
}
ARCH = {"arm64": "arm64", "aarch64": "arm64", "amd64": "amd64", "x86_64": "amd64"}
CHECKS = {"worker_count", "phases", "web_capacity", "runtime", "repeat_install", "css_failure",
          "api_failure", "readiness", "probe", "mfa", "export", "scores", "backup", "tls_cli",
          "preview", "delivery"}
GUIDANCE = dict(messages=20, acknowledged=20, retained=20, other_student_denied=1,
                stale_denied=1, replay_verified=1)
RESTORE = dict(verified_latest=20, stale_denied=1, other_student_denied=1)
STEPS = ("receipt_to_running_seconds", "running_to_graded_seconds", "graded_to_publication_seconds")
TOTAL = "receipt_to_publication_seconds"
WAVES = {"first": "첫 제출", "final": "재제출"}


class Stop(Exception):
    pass


def require(ok, message="20명의 이번 모의 수업 기록과 단계별 수치를 확인하세요."):
    if not ok:
        raise Stop(message)


def read(path, limit, pin=None):
    message = f"{path.name} 원본을 확인하세요. R10.49.27 배포 폴더에서 실행하세요."
    require(path.is_file() and path.resolve() == path and path.stat().st_size <= limit, message)
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    require(len(content) <= limit and (pin is None or hashlib.sha256(content).hexdigest() == pin), message)
    return content


def probe(command, env, hint):
    try:
        return subprocess.check_output(command, env=env, text=True, stderr=subprocess.DEVNULL,
                                       timeout=20).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise Stop(hint) from None


def image(arch):
    pin = IMAGES[arch]
    return f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"


def check_docker(arch, env):
    hint = "일반 사용자 계정으로 로컬 Docker에 연결할 수 있는지 확인하세요."
    endpoint = env.get("DOCKER_HOST") if not env.get("DOCKER_CONTEXT") else None
    if not endpoint:
        endpoint = probe(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], env, hint)
    require(re.fullmatch(r"unix:///(?!/)[^?#\s]+", endpoint), "시험용 PC의 로컬 Docker Unix 소켓을 선택하세요.")
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = endpoint
    host = probe(["docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"], env, hint)
    system, _, machine = host.partition("/")
    require(system == "linux" and ARCH.get(machine) == arch, "장비와 Docker 엔진의 CPU 종류가 다릅니다.")
    hint = f"담당자가 준비한 Linux {arch}용 채점 이미지를 확인하세요. 필요한 이미지 · {image(arch)}"
    installed = probe(["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}",
                       image(arch)], env, hint)
    require(installed == "linux/" + arch, hint)


def check_clock():
    # Some offline guests boot at the Unix epoch. Reject an impossible
    # timestamp before creating certificates or testing a one-time password.
    require(datetime.now(timezone.utc).year >= 2026,
            "시험 장비의 날짜가 배포본 제작 시점보다 이릅니다. date -u로 시간을 확인하고 시계를 맞춰 주세요.")


def preflight():
    check_clock()
    require(sys.platform == "linux" and os.geteuid() != 0, "전용 Ubuntu 24.04 장비에서 일반 계정으로 실행하세요.")
    release = platform.freedesktop_os_release()
    arch = ARCH.get(platform.machine().lower())
    require(arch and release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04",
            "Ubuntu 24.04 x86-64 또는 ARM64가 필요합니다.")
    require(find_spec("venv") and find_spec("ensurepip"), "python3.12-venv 설치를 확인하세요.")
    missing = [cmd for cmd in ("node", "npm", "nginx", "docker", "git", "openssl") if not shutil.which(cmd)]
    require(not missing, "설치와 PATH를 확인하세요 · " + ", ".join(missing))
    env = os.environ.copy()
    env.pop("NODE_OPTIONS", None)
    hint = "Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전이 필요합니다."
    version = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", probe(["node", "--version"], env, hint))
    require(version and (version[1] == "26" or version[1] == "24" and int(version[2]) >= 15), hint)
    for port in (18080, 18081, 18082):
        try:
            with socket.socket() as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", port))
        except OSError:
            raise Stop(f"내부 포트 {port} 사용 중 · 운영 서버를 중단하지 말고 전용 시험 장비를 사용하세요.") from None
    check_docker(arch, env)
    return arch, env


def distinct(items):
    data = dict(items)
    require(len(data) == len(items), "기록에 중복된 항목이 있습니다.")
    return data


def match(data, expected):
    require(type(data) is dict and all(type(data.get(k)) is type(v) and data[k] == v for k, v in expected.items()))


def timing(pair):
    require(type(pair) is dict and set(pair) == {"p95", "max"}
            and all(type(v) in (float, int) and 0 <= v <= 1800 for v in pair.values())
            and pair["p95"] <= pair["max"])


def verify(report, edition, arch, workers, start, end):
    identity = dict(schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
                    passed=True, kit_sha256=SERVERS[edition], image_sha256=IMAGES[arch], runner_sha256=RUNNER,
                    image_platform="linux/" + arch, arch=platform.machine(), python=platform.python_version(),
                    os=platform.freedesktop_os_release().get("PRETTY_NAME", "Linux"))
    match(report, identity)
    require(set(report) == {*identity, "started_utc", "runs"})
    stamp = datetime.fromisoformat(report["started_utc"])
    require(stamp.tzinfo and start <= stamp <= end and type(report["runs"]) is list and len(report["runs"]) == 1)
    run = report["runs"][0]
    match(run, dict(scenario="fresh", passed=True))
    require(set(run) == {"scenario", "passed", "checks", "seconds", "web_capacity", "phases"}
            and type(run["seconds"]) in (int, float) and 0 < run["seconds"] <= 3600)
    checks = run["checks"]
    require(type(checks) is dict and CHECKS <= checks.keys() and "capacity" not in checks
            and all(v is True for v in checks.values()))
    counts = dict(students=20, workers=workers, submissions=40, replays=8, improved=10, regressed=10,
                  verified_exports=2, portal_results=40, previous_verified=20, verified_logouts=20,
                  practice_downloads=20, web_submissions=40, ide_claims=0, cross_student_denials=1)
    m = run["web_capacity"]
    match(m, counts)
    times = {"setup_seconds", "practice_seconds", *(w + "_" + t + "_seconds" for w in WAVES
                                                   for t in ("receipt", "result", "visible"))}
    require(set(m) == {*counts, *times, "retries", "guidance", "restore", "retry_stages"})
    for name in times:
        timing(m[name])
    match(m["guidance"], GUIDANCE)
    match(m["restore"], RESTORE)
    require(set(m["guidance"]) == set(GUIDANCE) and set(m["restore"]) == {*RESTORE, "restore_seconds"})
    timing(m["restore"]["restore_seconds"])
    stages = m["retry_stages"]
    require(set(stages) == {"login", "practice", "first", "final", "export", "logout"})
    for row in (m["retries"], *stages.values()):
        require(set(row) == {"web_busy", "web_429"} and all(type(v) is int and 0 <= v <= 2000 for v in row.values()))
    for name, value in m["retries"].items():
        require(sum(row[name] for row in stages.values()) == value)
    require(set(run["phases"]) == WAVES.keys())
    for wave, phase in run["phases"].items():
        match(phase, {"submissions": 20})
        require(set(phase) == {*STEPS, TOTAL, "submissions"})
        for key in (*STEPS, TOTAL):
            timing(phase[key])
        total = phase[TOTAL]
        require(total == m[wave + "_result_seconds"] and 0 < total["p95"] <= total["max"] <= 360
                and all(phase[k][p] <= total[p] <= m[wave + "_visible_seconds"][p] for k in STEPS for p in total)
                and total["max"] <= sum(phase[k]["max"] for k in STEPS) + .002001)
    return m


def rehearse(args, folder, *, supervise=None):
    runner = read(folder / "QA3.pyz", 2 << 20, RUNNER)
    kit = read(folder / "server" / (args.edition + ".tar.gz"), 128 << 20, SERVERS[args.edition])
    arch, env = preflight()
    print(f"R10.49.27 · {args.edition} · Ubuntu 24.04 {arch} · 작업자 {args.workers}개 · 장비 점검 통과")
    if not args.run:
        print("서버와 채점은 실행하지 않았습니다. 모의 수업은 --run --output 새폴더 로 진행하세요.")
        return
    out = args.output.absolute()
    require(out.resolve() == out and out.parent.is_dir() and not os.path.lexists(out),
            "--output은 기존 폴더 아래의 새 경로로 지정하세요. 이전 기록을 덮어쓰지 않습니다.")
    out.mkdir(mode=0o700)
    report = out / "report.json"
    print("합성 학생 20명의 첫 제출과 재제출을 검증합니다. 임시 서버가 종료될 때까지 기다리세요.", flush=True)
    start = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="ag-class-") as work:
        stage = Path(work)
        tool, archive = stage / "QA3.pyz", stage / "server.tar.gz"
        tool.write_bytes(runner)
        archive.write_bytes(kit)
        command = [sys.executable, "-ISB", tool, "--kit", archive, "--sha256", SERVERS[args.edition],
                   "--image", image(arch), "--report", report, "--web-class-size", "20",
                   "--workers", str(args.workers), "--phases"]
        status = (supervise(command, cwd=stage, env=env) if supervise is not None
                  else subprocess.run(command, cwd=stage, env=env).returncode)
    if status == 130:
        raise KeyboardInterrupt
    if status:
        raise Stop("시험이 끝나지 않았습니다. 위의 중단 단계와 report.json의 guidance를 확인하세요. "
                   "동시 채점 지연 시 Docker 자원 여유와 작업자 수를 확인한 뒤 새 폴더에서 다시 시도하세요.")
    data = json.loads(read(report, 64 << 10), object_pairs_hook=distinct)
    metrics = verify(data, args.edition, arch, args.workers, start, datetime.now(timezone.utc))
    print("통과 · 실습 다운로드 20명 · 웹 제출 40건 · 이전 점수 대조, 피드백 확인, 최신 코드 복원 각 20명")
    for key, label in WAVES.items():
        print(f"{label} 점수 조회까지 · 95백분위 {metrics[key + '_visible_seconds']['p95']}초")
    print("합성 시험 결과 ·", report)
    print("교내망 접속, 실제 Google 로그인과 운영 승인은 별도 확인이 필요합니다.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Ubuntu 24.04 Python 모의 수업 · R10.49.27", allow_abbrev=False)
    parser.add_argument("--edition", choices=SERVERS, required=True)
    parser.add_argument("--workers", type=int, choices=(4, 8), default=4)
    parser.add_argument("--run", action="store_true", help="새 임시 서버에서 20명 시험을 실행합니다.")
    parser.add_argument("--output", type=Path, help="report.json을 저장할 새 폴더")
    args = parser.parse_args(argv)
    if args.run != (args.output is not None):
        parser.error("--run과 --output 새폴더 를 함께 사용하세요.")
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
                and sys.version_info[:2] == (3, 12), "python3.12 -ISB classroom.py 로 실행하세요.")
        rehearse(args, Path(__file__).absolute().parent)
        return 0
    except Stop as exc:
        print("확인 필요 ·", exc, file=sys.stderr)
    except KeyboardInterrupt:
        print("시험 중단 · 시험 서버 종료와 포트 반환을 확인하세요.", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, subprocess.SubprocessError):
        print("시험 중단 · 시험 경로, 쓰기 권한, 저장 공간 및 결과 기록 형식을 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
