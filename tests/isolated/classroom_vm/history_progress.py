"""Read the local Ubuntu AMD64 rehearsal progress without starting or cleaning up a job."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_history_x86 as trial
from scripts.qa_files import _cli_path, _require

ERROR = "시험 경로가 바뀌었거나 입력과 일치하지 않습니다. 기존 작업을 보존하세요."
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
ACTIONS = {
    "waiting": "아직 해당 판을 시작하지 않았습니다.",
    "writing": "실행기와 Docker가 같은 로그에 연결돼 있습니다. 새 시험을 시작하지 마세요.",
    "unconfirmed": "실행 상태를 확인할 수 없습니다. 원래 터미널에서 종료 여부를 확인하세요.",
    "failed": "실패 기록이 있습니다. 마지막 단계와 사유를 확인하고 기존 폴더를 보존하세요.",
    "cleanup": "검증 기록이 있고 정리 대기 중입니다. 원래 작업이 끝난 뒤 같은 경로로 정리를 재개하세요.",
    "record": "설치판 기록과 임시 파일 정리를 확인했습니다.",
}
STEPS = {
    "[TCG] disk prepared": "가상 디스크 준비",
    "[VM] booting Ubuntu lab": "Ubuntu 부팅",
    "linux/amd64": "AMD64 채점 엔진 확인",
    "AG-CACHE verified": "의존성 원본 확인",
    "upgrade backup": "갱신 전 백업",
    "upgrade stale backup rejected": "오래된 백업으로 갱신 거부",
    "upgraded data, config and installed files checked": "갱신 후 파일과 수업 데이터 확인",
    "Verified scoped submission check": "담당 교수자 점검 화면 확인",
    "field verified upgraded": "갱신 후 현장 점검",
    "rollback backup": "복귀 전 백업",
    "rollback stale backup rejected": "오래된 백업으로 복귀 거부",
    "interruption confirmed after source move": "소스 전환 중단 재현",
    "field verified after_recovery": "이전 판 복구 확인",
    "field verified fresh": "신규 설치 현장 점검",
    "Verified submissions and report versions": "재제출과 보고서 확인",
    "Verified second check and history download": "점검 이력 저장 확인",
    "new installation, report history and backup verified": "신규 설치와 백업 확인",
    "FINISHED": "게스트 시험 종료",
    "[VM] complete": "가상 서버 종료 처리",
}
TIMINGS = ("next", "external", "portal", "engine", "image", "python", "exports", "local")
CARDS = ("workers", "next", "portal", "validation", "exports", "external")


# Surface specific, known clock/health failures without ever copying free-form errors.
NETWORK = ("timeout", "connection_error", "connection_refused", "wrong_page", "wrong_content", "invalid_response",
           "not_found", "service_unavailable", "tls_error", "stale_bundle", "missing_asset", "api_mismatch")
REASONS = {
    "next": NETWORK,
    "portal": {target + "." + cause for target in ("instructor_portal", "student_portal", "instructor_login",
               "student_bootstrap", "javascript", "stylesheet") for cause in NETWORK},
    "workers": ("observation_failed", "services", "pool", "records", "storage", "delay", "timing",
                "engine.cli_missing", "engine.permission_denied", "engine.timeout", "engine.unavailable",
                "engine.unexpected_platform"),
    "validation": ("worker_unavailable", "worker_mismatch", "isolation_disabled", "engine_unavailable",
                   "runner_image_invalid_reference", "runner_image_missing", "runner_image_digest_mismatch",
                   "runner_image_platform_mismatch", "runner_image_inspect_timeout", "runner_image_inspect_failed",
                   "python_runtime_unavailable", "python_check_failed", "python_score_mismatch", "python_busy",
                   "python_check_disabled", "python_previous_failure"),
    "exports": ("export_cache_path", "export_cache_permissions", "export_cache_space", "export_cache_busy",
                "export_cache_unavailable"),
}


DEPLOY = {"SIGSEGV", "SIGBUS", "SIGILL", "SIGKILL", "npm failed", "node failed", "python failed",
          "ENOMEM", "No space left", "Permission denied", "RuntimeError", "TimeoutExpired", "timed out"}
ROUTES = {"api", "web", "api_route", "next", "instructor_login", "instructor_portal", "student_portal",
          "student_bootstrap"}
KERNEL = {"kernel_web_segfault", "kernel_web_opcode", "kernel_web_fault", "kernel_web_oom",
          "web_signal_11", "web_signal_9", "oom_kill"}


def observations(data, edition):
    """Never return any free text, filenames, addresses or account fields from a log."""
    result = {"phase": "준비 중", "timings_ms": [], "diagnostics": []}
    installs = 0
    for raw in data.split(b"\n")[:-1]:
        line = raw.removesuffix(b"\r").decode("utf-8", "replace")
        if line in STEPS:
            if line != "[VM] complete" or not result["diagnostics"]:
                result["phase"] = STEPS[line]
        elif re.fullmatch(r"\[deploy\] (?:install|preflight|check|start|stop) exit -?[1-9][0-9]{0,2}", line):
            verb = line.split()[1]
            if verb == "install":
                result["phase"] = "신규 판 설치 중단" if installs else "이전 판 설치 중단"
            result["diagnostics"].append("deploy." + verb + ".exit_" + line.split()[-1])
        elif line.startswith("[deploy] ") and line.endswith(" failed") and not line.startswith("[deploy] category "):
            parts = line.split()
            if len(parts) == 4 and parts[1] in ("internal", "https") and parts[2] in ROUTES:
                result["phase"] = "접속 경로 점검 중단"
                result["diagnostics"].append(parts[1] + "." + parts[2])
        elif line.startswith("[deploy] category ") and line[18:] in DEPLOY:
            result["diagnostics"].append("deploy." + line[18:].replace(" ", "_"))
        elif line.startswith("[deploy] observed ") and line[18:] in trial.STAGES:
            result["diagnostics"].append("observed." + line[18:])
        elif line.startswith("QA kernel summary ") and len(line) < 2048:
            try:
                counters = json.loads(line[18:])
            except (ValueError, RecursionError):
                continue
            if type(counters) is dict:
                counts = {k: v for k, v in counters.items()
                          if k in KERNEL and type(v) is int and 0 <= v <= 1000000}
                if counts:
                    result["kernel_counts"] = counts
                for key in sorted(KERNEL & counters.keys()):
                    if type(counters[key]) is int and 0 < counters[key] <= 1000000:
                        result["diagnostics"].append("kernel." + key)
        elif line == "AG-START " + edition:
            result["phase"] = "설치 입력 대조"
        elif re.fullmatch(r"preflight classroom-[0-9a-f]{16} linux/amd64", line):
            result["phase"] = "신규 설치 사전 검사" if installs else "이전 판 사전 검사"
        elif line == "installed and matched wheel":
            installs += 1
            result["phase"] = "신규 설치 파일 확인" if installs > 1 else "이전 판 설치 확인"
        elif line == "internal + HTTPS ready":
            result["phase"] = "내부·HTTPS 접속 확인"
        elif line.startswith("[trial] stage_ms ") and len(result["timings_ms"]) < 3:
            fields = line.split()
            if 4 <= len(fields) <= 11 and fields[2] in ("python", "basic"):
                numbers = {}
                for item in fields[3:]:
                    name, _, value = item.partition("=")
                    if (name in TIMINGS and name not in numbers and re.fullmatch("[0-9]{1,7}", value)
                            and int(value) <= 3600000):
                        numbers[name] = int(value)
                if numbers and len(numbers) == len(fields) - 3:
                    result["timings_ms"].append({"scope": fields[2], **numbers})
        elif line.startswith("[trial] readiness "):
            fields = line.split()
            if len(fields) >= 4 and fields[2] in CARDS:
                state = fields[3] if fields[3] in ("warning", "error", "unknown", "missing", "checking") else "unexpected"
                codes = fields[4].split(",")[:8] if len(fields) == 5 else []
                safe = [fields[2] + "." + tag for tag in codes if tag in REASONS.get(fields[2], ())]
                result["diagnostics"].extend(safe or [fields[2] + "." + state])
        elif line in ("[trial] poll expired python", "[trial] poll expired basic",
                      "[trial] validation scope mismatch python", "[trial] validation scope mismatch basic"):
            result["diagnostics"].append(line[8:])
        elif line.startswith("AG-ERROR "):
            result["diagnostics"].append("guest_error")
    result["diagnostics"] = list(dict.fromkeys(result["diagnostics"]))[:24]
    return result


def _writers(rows):
    """The Python parent and its Docker child must both be writing the exact log."""
    names, parents, writers = {}, {}, set()
    pid = fd = None
    for row in rows.splitlines():
        tag, value = row[:1], row[1:]
        if tag == b"p":
            pid, fd = value, None
        elif tag == b"R":
            parents[pid] = value
        elif tag == b"c":
            names[pid] = value.lower()
        elif tag == b"f":
            fd = value
        elif tag == b"a" and value == b"w" and fd:
            writers.add(pid)
    return any(names.get(pid) == b"docker" and parents.get(pid) in writers
               and names.get(parents[pid], b"").startswith(b"python") for pid in writers)


def writing(path):
    try:
        probe = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-u", str(os.getuid()), "-FRpcfa", str(path)],
                               capture_output=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0 and not probe.stderr and _writers(probe.stdout)


def _folder(folder):
    _require(folder.resolve(strict=True) == folder and folder.is_dir() and folder.stat().st_uid == os.getuid(), ERROR)
    return set(os.listdir(folder))


def _read_tail(path):
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 <= before.st_size <= 2 << 20
             and before.st_uid == os.getuid() and path.resolve(strict=True) == path, ERROR)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        _require(os.path.samestat(before, os.fstat(stream.fileno())), ERROR)
        data = stream.read(before.st_size)
        active = writing(path)
        _require(os.path.samestat(before, path.lstat()) and len(data) == before.st_size, ERROR)
    return data, active


def _edition(runner, media, folder, edition, work):
    entries = _folder(folder)
    if entries == runner.COMPLETE:
        pins, files = runner.inputs(media, edition), runner.spec(edition)
        runner.read(folder, edition, pins, files)
        return {"state": "record"}
    if "verified.json" in entries and ("waiting.json" in entries or any(s.startswith("pending-") for s in entries)):
        runner.read(folder, edition, runner.inputs(media, edition), runner.spec(edition), pending=True)
        return {"state": "cleanup"}
    scratches = [s for s in entries if re.fullmatch(r"work-[0-9a-f]{16}", s)]
    active = [s for s in scratches if runner.stable_run._marker(s) not in entries]
    # A leftover directory alone cannot say whether the process is alive or finished.
    if len(active) > 1 or not scratches:
        return {"state": "unconfirmed"}
    name = active[0] if active else max(scratches, key=lambda s: (folder / runner.stable_run._marker(s)).lstat().st_mtime_ns)
    stage = folder / name
    files = _folder(stage)
    failed = runner.stable_run._marker(name) in entries
    previous = sorted(set(scratches) - {name})
    if failed or previous:
        key = runner.retry_key(edition, work, runner.inputs(media, edition), runner.spec(edition))
        parent = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for candidate in previous + ([name] if failed else []):
                runner.stable_run._review(folder, parent, media, key, candidate)
        finally:
            os.close(parent)
    result = dict(state="failed" if failed else "unconfirmed", failures=len(scratches) - len(active))
    if previous:
        result["earlier"] = []
        for earlier in previous:
            if "guest.log" in _folder(folder / earlier):
                raw, _ = _read_tail(folder / earlier / "guest.log")
                result["earlier"].append(observations(raw, edition))
    if "guest.log" in files:
        data, live = _read_tail(stage / "guest.log")
        result.update(observations(data, edition))
        if live:
            result["state"] = "writing"
    return result


def status(media, output=trial.OUTPUT, *, work=HERE.parents[2] / "build/fresh80-amd/builder3"):
    runner = trial.amd64()
    names = _folder(output) if os.path.lexists(output) else set()
    _require(names in (set(), {"standard"}, set(EDITIONS)), ERROR)
    rows = {key: (_edition(runner, media, output / key, key, work) if key in names else {"state": "waiting"})
            for key in EDITIONS}
    verified = all(row["state"] == "record" for row in rows.values())
    if verified:
        trial.check(media, output, verify=True)
    return dict(release=trial.inputs.RELEASE, editions=rows, both_verified=verified,
                physical_server=False, production_approved=False)


def describe(result):
    for edition, row in result["editions"].items():
        print(EDITIONS[edition], "·", ACTIONS[row["state"]])
        for prior in row.get("earlier", []):
            print("  앞선 시도 ·", prior["phase"], "·", ", ".join(prior["diagnostics"]))
        if "phase" in row:
            print("  마지막 관찰 단계 ·", row["phase"])
        for item in row.get("timings_ms", []):
            label = "예제 채점 포함" if item["scope"] == "python" else "기본 점검"
            print("  " + label + " (ms) ·", " · ".join(f"{k} {item[k]}" for k in TIMINGS if k in item))
        if row.get("diagnostics"):
            print("  점검 필요 ·", ", ".join(row["diagnostics"]))
            if {"https.instructor_portal", "https.student_portal"} & set(row["diagnostics"]):
                print("  포털 확인에 실패했습니다. Next.js 실행 상태와 /app 및 /app/student 응답을 확인하세요.")
            if "deploy.npm_failed" in row["diagnostics"]:
                if any(code.startswith("observed.next_") for code in row["diagnostics"]):
                    print("  Next.js 빌드 출력이 확인됐습니다. 마지막 빌드 단계와 종료 신호를 확인하세요.")
                else:
                    print("  이 기록만으로는 npm 의존성 설치와 웹 빌드 중 중단된 단계를 구분할 수 없습니다.")
        if "kernel_counts" in row:
            print("  커널 집계 ·", " · ".join(f"{k} {v}" for k, v in sorted(row["kernel_counts"].items())))
        if row["state"] == "failed" and row["failures"] >= 2:
            print("  두 차례 실패해 추가 실행이 차단됐습니다. 두 기록을 보존하고 실물 AMD64 장비에서 점검하세요.")
    print("AMD64 에뮬레이션 두 판 대조 완료" if result["both_verified"] else "두 판의 대조가 끝나지 않았습니다.")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--work", type=_cli_path, default=HERE.parents[2] / "build/fresh80-amd/builder3")
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
    try:
        report = status(args.media, work=args.work)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        cli.error(ERROR)
    if args.json:
        print(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2))
    else:
        describe(report)
