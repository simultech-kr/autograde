"""Run the source checkout's Chrome portal checks against disposable loopback services.

After npm ci and npm run build in web/, use a Python 3.12 environment with
the project and Playwright installed, plus desktop Google Chrome:
    python -B scripts/portal_browser_smoke.py --output /absolute/new-directory
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib.util
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
NEXT_HEALTH = {
    "ok": True,
    "service": "autograde-instructor-web",
    "contract_version": "1",
}
API_HEALTH = {"status": "ok", "service": "autograde-ide-api", "contract_version": "1"}
START_SECONDS = 90
CHECK_SECONDS = 300


@dataclass(frozen=True)
class Check:
    name: str
    scope: str
    report: str

    @property
    def script(self):
        stem = "portal_navigation" if self.scope == "archived" else self.name
        return ROOT / "tests" / "isolated" / f"check_{stem}.py"


CHECKS = (
    Check("portal_navigation", "roles", "geometry.json"),
    Check("assignment_navigation", "roles", "check.json"),
    Check("portal_menu_fit", "roles", "report.json"),
    Check("portal_menu_loading", "roles", "geometry.json"),
    Check("catalog_controls", "roles", "geometry.json"),
    Check("portal_navigation_archived", "archived", "geometry.json"),
    Check("student_handoff", "handoff", "results.json"),
    Check("portal_admin_navigation", "next", "check.json"),
    Check("student_navigation_return", "next", "check.json"),
    Check("student_attempts_next", "next", "check.json"),
    Check("student_records", "next", "summary.json"),
)


class Failure(Exception):
    """A message safe to print without copying subprocess diagnostics."""


@contextmanager
def stop_requests():
    # Record the signal instead of raising between Popen and its finally block.
    stopped = [0]

    def record(number, _frame):
        stopped[0] = number

    old = {s: signal.signal(s, record) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield stopped
    finally:
        for number, handler in old.items():
            signal.signal(number, handler)


def environment():
    # Do not inherit service credentials, proxy routes, Node hooks or Python -O.
    allowed = (
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TMP",
        "TEMP",
        "SYSTEMROOT",
        "LOCALAPPDATA",
        "APPDATA",
        "USERPROFILE",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PATHEXT",
        "WINDIR",
        "XDG_RUNTIME_DIR",
    )
    env = {k: os.environ[k] for k in allowed if k in os.environ}
    return dict(
        env,
        PYTHONPATH=str(ROOT / "src"),
        PYTHONIOENCODING="utf-8",
        PYTHONUNBUFFERED="1",
        NO_PROXY="127.0.0.1,localhost",
        NEXT_TELEMETRY_DISABLED="1",
        NODE_ENV="production",
    )


def stop_child(child):
    if child.poll() is not None:
        return
    try:
        if os.name == "posix":
            # Each launch owns its own session. Never kill by port, name or a PID file.
            os.killpg(child.pid, signal.SIGTERM)
        else:
            child.send_signal(signal.CTRL_BREAK_EVENT)
        child.wait(timeout=6)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        if child.poll() is None:
            try:
                if os.name == "posix":
                    os.killpg(child.pid, signal.SIGKILL)
                else:
                    child.kill()
            except ProcessLookupError:
                pass
            child.wait(timeout=5)


@contextmanager
def running(command, *, cwd, capture=False):
    options = (
        {"start_new_session": True}
        if os.name == "posix"
        else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    )
    # The roles fixture prints synthetic login data. Read only its readiness
    # record in memory. Never copy stdout/stderr to the console or the reports.
    child = subprocess.Popen(
        command,
        cwd=cwd,
        env=environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **options,
    )
    try:
        yield child
    finally:
        try:
            stop_child(child)
        finally:
            if child.stdout is not None:
                child.stdout.close()


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def alive(stopped, services):
    if stopped[0]:
        raise Failure("중단 요청을 받았습니다.")
    if any(server.poll() is not None for server in services):
        raise Failure("이 검사에서 시작한 로컬 서버가 종료되었습니다.")


def health(port, path, expected, services, stopped):
    # Direct HTTPConnection follows neither environment proxies nor redirects.
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        alive(stopped, services)
        conn = http.client.HTTPConnection(HOST, port, timeout=1)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
                or json.loads(response.read(4097)) != expected
            ):
                raise Failure(f"{path} 응답이 예상한 서비스와 다릅니다.")
            alive(stopped, services)
            return
        except (ConnectionRefusedError, TimeoutError):
            time.sleep(0.1)
        finally:
            conn.close()
    raise Failure(f"{path} 응답 대기 시간이 지났습니다.")


def confirm_fixture(port, services, stopped, scenario):
    child = services[-1]
    line = []

    def read():
        try:
            line.append(child.stdout.readline(16385))
        except (OSError, ValueError):
            line.append(b"")

    reader = Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + START_SECONDS
    while reader.is_alive():
        alive(stopped, services)
        if time.monotonic() >= deadline:
            raise Failure("모의 수업 준비 시간이 지났습니다.")
        reader.join(timeout=0.1)
    alive(stopped, services)
    data = json.loads(line[0]) if line and len(line[0]) <= 16384 else None
    if not (
        isinstance(data, dict)
        and data.get("scenario") == scenario
        and data.get("url") == f"http://{HOST}:{port}/app/student"
        and data.get("course_key") == "come2201"
        and isinstance(data.get("fixture"), dict)
        and (
            scenario == "roles"
            and isinstance(data["fixture"].get("assignments"), dict)
            and data["fixture"]["assignments"].get("feedback") == "qa_feedback"
            or scenario == "handoff"
            and data["fixture"].get("report") == "pilot_come2201_01"
        )
    ):
        raise Failure("이 실행기가 만든 모의 수업 정보를 확인하지 못했습니다.")
    health(port, "/app/healthz", NEXT_HEALTH, services, stopped)
    health(port, "/v1/healthz", API_HEALTH, services, stopped)


def write_json(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


# These are the viewport cases selected by the checks, not observed pixel
# coordinates. Compare layouts within this run, regardless of device or font.
WIDTHS = {320, 375, 640, 768, 1100, 1101, 1366, 1920}
SCORE_CASE = {
    "ok": True,
    "scores": [6, 10, 6],
    "previous_best": 10,
    "reopened_poll_seconds": 1,
    "feedback_order": [3, 2, 1],
    "score_only": True,
    "widths": [1280, 375],
}


def _require(condition):
    if not condition:
        raise Failure("검사 결과에서 필수 화면이나 통과 조건을 확인하지 못했습니다.")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vector(values, size):
    return (
        isinstance(values, list) and len(values) == size and all(map(_number, values))
    )


def _viewport_rows(table, widths=WIDTHS):
    _require(isinstance(table, dict) and {str(w) for w in widths} <= table.keys())
    return table.values()


def _layout(row):
    _require(row["bad"] == [] and _number(row["overflow"]) and row["overflow"] <= 1)


def _navigation(data):
    for names, fields in (
        (
            ("home", "chooser", "assignments", "results", "classroom", "course"),
            ("header", "switch", "utility"),
        ),
        (
            ("student-practice", "student-materials", "student-scores"),
            ("student", "tabs"),
        ),
    ):
        reference = data[names[0]]
        for name in names:
            _viewport_rows(data[name])
            for width, row in data[name].items():
                _layout(row)
                _require(_vector(row["back"], 4))
                for field in fields:
                    _require(
                        _vector(row[field], 4) and row[field] == reference[width][field]
                    )
                if "switch" in fields:
                    _require(
                        {"home", "classroom", "results", "assignments"}
                        <= set(row["tasks"])
                    )
                    _require(row["tasks"] == reference[width]["tasks"])


def _archived(data):
    for role in ("course-active", "course-archived", "next-active", "next-archived"):
        for rows in _viewport_rows(data[role]):
            _require(isinstance(rows, list))
            for row in rows:
                _require(
                    isinstance(row, list)
                    and _vector(row[1:], 7)
                    and row[3] > 0
                    and row[4] >= 44
                    and row[-1] <= 1
                )
            tasks = {row[0] for row in rows}
            _require(
                len(tasks) == len(rows)
                and {"home", "results", "semester-results", "settings"} <= tasks
            )
        _require(data[role] == data["course-active"])


def _menu_fit(data):
    _require(data["synthetic"] is True and data["baseline"] is False)
    for key in ("shiftedStudentLayouts", "clippedFacultySelections"):
        _require(type(data[key]) is int and data[key] == 0)
    _require(data["tabOrder"] == ["실습 과제", "학습 자료", "내 점수"])
    _require(
        WIDTHS <= set(data["widths"])
        and len(data["student"]) == len(data["courseLabels"]) >= 2
    )
    for group in data["student"]:
        for positions in _viewport_rows(group, data["widths"]):
            _require(
                _vector(positions, len(data["tabOrder"])) and len(set(positions)) == 1
            )
    screens = set()
    for row in data["faculty"]:
        _require(
            row["visible"] is True and _number(row["overflow"]) and row["overflow"] <= 1
        )
        screens.add(row["screen"])
    _require({"settings", "resize", "results", "results-resize"} <= screens)


def _menu_loading(data):
    _require(isinstance(data, list))
    transitions = set()
    for row in data:
        _require(type(row["allowed"]) is bool and type(row["width"]) is int)
        transitions.add((row["screen"], row["width"], row["allowed"]))
        before, after = row["before"], row["after"]
        _require(
            all(_number(s["overflow"]) and s["overflow"] <= 0 for s in (before, after))
        )
        for key, size in (
            ("header", 4),
            ("main", 3),
            ("heading", 2),
            ("picker", 4),
            ("utility", 4),
        ):
            _require(_vector(before[key], size) and _vector(after[key], size))
            _require(all(abs(a - b) <= 1 for a, b in zip(before[key], after[key])))
    expected = {
        (page, w, allowed)
        for page in ("results", "classroom")
        for w in WIDTHS
        for allowed in (True, False)
    }
    _require(len(transitions) == len(data) and expected <= transitions)


def _catalog(data):
    for mode in ("interactive", "script_disabled"):
        _require(data[mode] == "search, select, preview, cancel, detail, return")
    for row in _viewport_rows(data["widths"]):
        _layout(row)
        _require(
            type(row["rows"]) is int and row["rows"] > 0 and len(row["alignments"]) == 1
        )
        _require(_number(row["selectAllShift"]) and 0 <= row["selectAllShift"] <= 1)


def _admin(data):
    _require(data["synthetic"] is True and isinstance(data["checks"], list))
    _require(isinstance(data["paging"], list) and len(data["paging"]) == 2)
    _require({entry["width"] for entry in data["paging"]} == {375, 1366})
    for entry in data["paging"]:
        _require(type(entry["width"]) is int and entry["other_kept_page"] is True
                 and entry["selected_required_refresh"] is True)
    widths = set()
    for row in data["checks"]:
        _require(row["ok"] is True and type(row["width"]) is int)
        _require(
            row["opened"]
            == ["/instructor", "/instructor/admin", "/instructor/operations"]
        )
        _require(
            {"field", "reset", "apply", "download", "search"} <= row["controls"].keys()
        )
        widths.add(row["width"])
    _require(WIDTHS <= widths and len(widths) == len(data["checks"]))


def _student_return(data):
    _require(data["ok"] is True and data["synthetic"] is True)
    _require(
        {"target", "assignment", "home", "materials"} <= set(data["checks"])
        and {1280, 375} <= set(data["widths"])
    )


def _attempts(data):
    _require(
        all(
            data[key] == value and type(data[key]) is type(value)
            for key, value in SCORE_CASE.items()
        )
    )


RECORD_VIEWS = [
    dict(width=width, scheme=scheme, assignments=102, versions=101, latest=60,
         previous_best=100, earliest_version=1, logout_verified=True,
         record_writes=0, pages_per_list=6, no_horizontal_overflow=True,
         first_feedback=True, restored_page=6, direct_page=True, overview_hidden=True,
         source_cancelled=True, source_downloads=1, source_version=1, source_verified=True,
         html_source_verified=True)
    for width, scheme in ((1366, "light"), (375, "dark"))
]
RECORD_SHOTS = {
    f"{topic}-{view['width']}.png": view["width"]
    for view in RECORD_VIEWS for topic in ("assignments", "history", "source")
}


def _records(data):
    _require(data["passed"] is True and data["synthetic"] is True
             and data["production_approved"] is False and data["scratch_removed"] is True)
    _require(re.fullmatch(r"\d+(?:\.\d+){3}", data["chrome"]))
    _require(type(data["temporary_file_bytes"]) is int and data["temporary_file_bytes"] > 0)
    _require(json.dumps(data["views"], sort_keys=True) == json.dumps(RECORD_VIEWS, sort_keys=True))
    shots = data["screenshots"]
    _require(shots.keys() == RECORD_SHOTS.keys() and len(set(shots.values())) == len(shots)
             and all(re.fullmatch("[a-f0-9]{64}", value) for value in shots.values()))


ASSIGNMENT_SHOTS = {"instructor-1440.png": 1440, "student-390.png": 390}


def _assignment_navigation(data):
    _require(set(data) == {"passed", "production_approved", "synthetic", "chrome", "checks", "screenshots"})
    _require(data["passed"] is True and data["synthetic"] is True and data["production_approved"] is False)
    _require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", data["chrome"]))
    expected = {
        "instructor": ["room", "legacy", "room", "results", "room", "other-section-cleared"],
        "student": ["login-scoped", "latest-35-best-95", "back", "tabs", "all", "missing", "duplicate"],
    }
    _require(data["checks"] == {"390": expected, "1440": expected})
    shots = data["screenshots"]
    _require(shots.keys() == ASSIGNMENT_SHOTS.keys() and len(set(shots.values())) == len(shots)
             and all(re.fullmatch("[a-f0-9]{64}", value) for value in shots.values()))


def _evidence_file(path, limit):
    _require(path.is_file() and path.resolve(strict=True) == path
             and path.stat().st_nlink == 1 and 0 < path.stat().st_size <= limit)
    return path.read_bytes()


def _verify_images(folder, data, shots, height):
    for name, width in shots.items():
        raw = _evidence_file(folder / name, 4 << 20)
        _require(raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                 and int.from_bytes(raw[16:20], "big") == width
                 and int.from_bytes(raw[20:24], "big") == height
                 and hashlib.sha256(raw).hexdigest() == data["screenshots"][name])


def verify_record_files(folder, data):
    """Bind both receipts and all six gallery images to this run."""
    validate_result("student_records", data)
    before = {key: value for key, value in data.items() if key != "scratch_removed"}
    receipt = json.loads(_evidence_file(folder / "verified.json", 64 << 10))
    _require(json.dumps(receipt, sort_keys=True) == json.dumps(before, sort_keys=True))
    _verify_images(folder, data, RECORD_SHOTS, 920)


def verify_assignment_files(folder):
    """Both entry points require the same scoped navigation evidence and captures."""
    def unique(items):
        result = dict(items)
        _require(len(result) == len(items))
        return result

    try:
        data = json.loads(_evidence_file(folder / "check.json", 16384), object_pairs_hook=unique)
        validate_result("assignment_navigation", data)
        _verify_images(folder, data, ASSIGNMENT_SHOTS, 960)
    except (ValueError, RecursionError, OSError, RuntimeError):
        raise Failure("과제 이동 검사 결과와 화면 지문을 확인하세요.") from None


def _handoff(data):
    _require(re.fullmatch(r"\d+(?:\.\d+){3}", data["chrome"]))
    _require(data["synthetic"] is True and data["baseline"] is False)
    expected = {
        "review": {
            "warning": True,
            "logoutRequests": 1,
            "savedAndReopened": True,
            "checkedWidths": [1366, 375],
        },
        "changed": {
            "openedNextAccount": False,
            "retryChecks": 2,
            "previousTabCourseRequests": 0,
        },
        "restricted": {"reviewBeforeLogout": True, "logoutRequests": 1},
    }
    for key, row in expected.items():
        # Reject boolean/integer substitutions even though True == 1 in Python.
        _require(json.dumps(data[key], sort_keys=True) == json.dumps(row, sort_keys=True))


def validate_result(name: str, data: object) -> None:
    """Fail closed on incomplete or contradictory evidence, without printing its contents."""
    validators = {
        "portal_navigation": _navigation,
        "assignment_navigation": _assignment_navigation,
        "portal_navigation_archived": _archived,
        "portal_menu_fit": _menu_fit,
        "portal_menu_loading": _menu_loading,
        "catalog_controls": _catalog,
        "portal_admin_navigation": _admin,
        "student_navigation_return": _student_return,
        "student_attempts_next": _attempts,
        "student_records": _records,
        "student_handoff": _handoff,
    }
    try:
        validators[name](data)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError):
        raise Failure("화면 검사 결과 형식이나 필수 항목을 확인하세요.") from None


def score_result(raw):
    # Keep only documented synthetic fields. Timings and other output are not evidence.
    data = json.loads(raw)
    validate_result("student_attempts_next", data)
    return SCORE_CASE.copy()


def exercise(check, directory, port, services, stopped):
    alive(stopped, services)
    score = check.name == "student_attempts_next"
    option = "--next-port" if check.scope == "next" else "--port"
    args = [sys.executable, "-B", str(check.script), option, str(port)]
    if check.scope == "archived":
        args.append("--archived-peer")
    if not score:
        args.extend(["--output", str(directory)])
    report = directory / check.report
    with running(args, cwd=ROOT, capture=score) as child:
        deadline = time.monotonic() + CHECK_SECONDS
        while child.poll() is None:
            alive(stopped, services)
            if time.monotonic() >= deadline:
                raise Failure("브라우저 검사 시간이 지났습니다.")
            time.sleep(0.1)
        alive(stopped, services)
        if child.returncode:
            raise Failure(
                "브라우저 검사에 실패했습니다. Chrome 설치와 해당 화면을 확인하세요."
            )
        if score:
            data = score_result(child.stdout.read(8193))
            directory.mkdir(mode=0o700)
            write_json(report, data)
    if (
        directory.is_symlink()
        or report.is_symlink()
        or not report.is_file()
        or not 0 < report.stat().st_size <= 2 << 20
    ):
        raise Failure("검사 결과 파일이 없거나 올바르지 않습니다.")
    if check.name == "assignment_navigation":
        verify_assignment_files(directory)
        return
    data = json.loads(report.read_bytes())
    if check.name == "student_records":
        verify_record_files(directory, data)
    else:
        validate_result(check.name, data)


def prerequisites():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise Failure("검증용 Python 3.12를 최적화 옵션 없이 실행하세요.")
    if importlib.util.find_spec("playwright") is None:
        raise Failure("실행 중인 Python 환경에 Playwright를 설치하세요.")
    node = shutil.which("node")
    if not node or not (ROOT / "web/node_modules/next/dist/bin/next").is_file():
        raise Failure("Node.js와 web 폴더의 npm ci 결과를 확인하세요.")
    if not (ROOT / "web/.next/BUILD_ID").is_file():
        raise Failure("web에서 npm run build를 먼저 실행하세요.")
    if (
        not all(c.script.is_file() for c in CHECKS)
        or not (ROOT / "scripts/check_student_portal_fixture.py").is_file()
    ):
        raise Failure(
            "포털 시험 스크립트가 빠져 있습니다. 같은 버전의 소스를 확인하세요."
        )
    return node


def run(output, stopped):
    rows = {
        c.name: {"name": c.name, "result": None, "status": "skipped"} for c in CHECKS
    }
    stage = "preflight"

    def batch(scope, port, services):
        nonlocal stage
        for check in CHECKS:
            if check.scope != scope:
                continue
            stage = check.name
            print(f"[portal] {stage}", flush=True)
            rows[stage]["status"] = "failed"
            exercise(check, output / stage, port, services, stopped)
            rows[stage].update(status="passed", result=f"{stage}/{check.report}")

    try:
        node = prerequisites()
        stage = "next"
        next_port = free_port()
        command = [
            node,
            "node_modules/next/dist/bin/next",
            "start",
            "--hostname",
            HOST,
            "--port",
            str(next_port),
        ]
        with running(command, cwd=ROOT / "web") as web:
            health(next_port, "/app/healthz", NEXT_HEALTH, [web], stopped)
            for scope in ("roles", "archived", "handoff"):
                scenario = "handoff" if scope == "handoff" else "roles"
                stage = f"fixture_{scope}"
                alive(stopped, [web])
                port = free_port()
                args = [
                    sys.executable,
                    "-B",
                    "scripts/check_student_portal_fixture.py",
                    "--scenario",
                    scenario,
                    "--port",
                    str(port),
                    "--next-port",
                    str(next_port),
                ]
                if scope == "archived":
                    args.append("--archived-peer")
                with running(args, cwd=ROOT, capture=True) as fixture:
                    confirm_fixture(port, [web, fixture], stopped, scenario)
                    batch(scope, port, [web, fixture])
            batch("next", next_port, [web])
    except (
        Failure,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        http.client.HTTPException,
    ) as error:
        detail = str(error) if isinstance(error, Failure) else type(error).__name__
        print(f"[portal] {stage} 실패 · {detail}", file=sys.stderr)
        return 1
    finally:
        write_json(output / "summary.json", {"checks": list(rows.values())})
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--output", type=Path, required=True, help="아직 없는 절대 경로"
    )
    args = parser.parse_args(argv)
    if not args.output.is_absolute() or ".." in args.output.parts:
        parser.error("--output에 새 폴더의 절대 경로를 지정하세요.")
    with stop_requests() as stopped:
        try:
            args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
        except OSError:
            parser.error(
                "새 결과 폴더를 만들 수 없습니다. 기존 경로와 쓰기 권한을 확인하세요."
            )
        try:
            result = run(args.output, stopped)
        except OSError:
            print("[portal] summary.json 작성 실패", file=sys.stderr)
            result = 1
        return 128 + stopped[0] if stopped[0] else result


if __name__ == "__main__":
    raise SystemExit(main())
