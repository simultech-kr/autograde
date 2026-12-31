"""Run the actual server and web verification from a disposable local source tree."""

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from html import escape
from pathlib import Path
from string import Template
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import portal_browser_smoke
from scripts.maintenance import qa_run

PAGE = Path(__file__).with_name("portal_checkout_report.html")
CASES = {
    "unit": (
        "course_admin",
        "instructor_browser_sessions",
        "instructor_identity",
        "student_scores_view",
        "platform_worker",
        "platform_grader",
        "fixed_stdio_grader",
        "web_design_shell",
        "web_design_tokens",
        "python_demo_console_unit",
        "python_practice_draft_unit",
        "python_web_submission",
        "instructor_submission_downloads",
        "semester_downloads",
        "recovery_report",
        "restore_lab_reports",
        "instructor_reports",
        "backup_health",
        "operations_readiness",
        "deployment_backup",
        "course_worker_wakeup",
        "classroom_grading_capacity",
        "classroom_task_links",
        "portal_browser_smoke",
        "portal_checkout",
    ),
    "integration": (
        "instructor_personal_auth",
        "instructor_browser_auth",
        "instructor_account_history",
        "instructor_login_tabs",
        "instructor_session_activity",
        "instructor_grant_picker",
        "instructor_portal",
        "preparation_roster_web",
        "instructor_web",
        "course_opening",
        "course_privacy_archive_web",
        "course_start",
        "course_open_submissions",
        "assignment_participation",
        "instructor_students",
        "student_portal_home",
        "student_registration",
        "student_browser_sessions",
        "student_shared_browser",
        "course_portal",
        "operations_readiness_http",
        "instructor_runtime",
        "instructor_web_api",
        "student_submission_guidance",
        "student_material_http",
        "exam_paper_http",
        "submission_timeline",
        "instructor_submission_review",
        "student_connection_scope",
        "student_membership_api",
        "google_login",
        "google_classroom_web",
        "student_gradebook_http",
        "instructor_gradebook",
        "gradebook_lifecycle",
        "student_workbench_api",
        "student_records",
        "student_records_html",
        "student_records_http",
        "student_source",
        "submission_history",
        "student_attempt_feedback",
        "python_decimal_grading",
        "instructor_task_navigation",
        "classroom_navigation",
        "portal_ui_navigation",
        "instructor_responsive",
        "student_portal_ux",
        "instructor_stable_menu",
        "assignment_claim_25_load",
        "student_assignment_link",
        "student_claim_navigation",
        "assignment_role_consistency",
    ),
}
TESTS = [
    f"tests/{group}/test_{name}.py" for group, names in CASES.items() for name in names
]
SCREENS = {
    "portal_navigation",
    "assignment_navigation",
    "portal_menu_fit",
    "portal_menu_loading",
    "portal_navigation_archived",
    "catalog_controls",
    "portal_admin_navigation",
    "student_navigation_return",
    "student_attempts_next",
    "student_records",
    "student_handoff",
}
CHECK_INPUTS = {
    "scripts/check_portal_checkout.py",
    "scripts/maintenance/qa_run.py",
    "scripts/portal_checkout_report.html",
    "scripts/portal_browser_smoke.py",
    "scripts/check_student_portal_fixture.py",
    "scripts/check_nextjs_pilot.py",
    *(f"tests/isolated/check_{name}.py" for name in SCREENS - {"portal_navigation_archived"}),
    *TESTS,
}
REQUIRED = {
    "README.md",
    "uv.lock",
    "pyproject.toml",
    "web/package.json",
    "web/package-lock.json",
    "web/tests/navigation-shell.test.ts",
    "src/autograde/instructor_seat.js",
    "web/src/app/faculty-seat.d.ts",
    "web/src/app/useFacultySession.ts",
    "web/tests/faculty-seat.test.ts",
    *CHECK_INPUTS,
}

# Use the same local Chrome channel and sandbox as the screen exercises. Do
# this before test collection and compilation so a missing browser is obvious.
CHROME_PROBE = """
from playwright.sync_api import sync_playwright
with sync_playwright() as kit:
    with kit.chromium.launch(channel="chrome", chromium_sandbox=True, timeout=30000) as browser:
        page = browser.new_page()
        page.set_content("<title>Autograde</title>")
        if page.title() != "Autograde":
            raise RuntimeError("Chrome page did not open")
        print(browser.version)
"""


class Failed(RuntimeError):
    """An actionable reason for a failed local check, without copying test data."""


def need(condition, message):
    if not condition:
        raise Failed(message)


def candidate(root, include_changes):
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", root, *args],
            env=environment(),
            timeout=45,
        )

    need(
        Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n"))) == root,
        "Autograde 저장소 루트에서 실행하세요.",
    )
    need(not git("ls-files", "-u", "-z"), "Git 병합 충돌을 해결하세요.")
    base = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    status = git("status", "--porcelain=v1", "-z", "--untracked-files=normal")
    need(
        include_changes or not status,
        "커밋되지 않은 파일이 있습니다. 현재 수정·새 파일을 함께 검사하려면 --worktree를 붙이세요.",
    )
    names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    selected = set()
    for raw in names.split(b"\0"):
        if not raw:
            continue
        name = os.fsdecode(raw)
        p = Path(name)
        need(
            not p.is_absolute() and ".." not in p.parts and ".git" not in p.parts,
            "검사 폴더 밖의 경로가 있습니다.",
        )
        if include_changes and not os.path.lexists(root / p):
            continue
        need(".sync-conflict-" not in name, "동기화 충돌 사본을 정리하세요.")
        selected.add(name)
    missing = REQUIRED - selected
    need(not missing, "필수 소스가 빠졌습니다. " + ", ".join(sorted(missing)[:5]))
    return base, bool(status), selected


def fingerprint(root, names, dest=None):
    # Do not use a checkout or a temporary index. Neither the repository nor
    # the developer's current installs, credentials or browser profile are needed.
    if dest is not None:
        dest.mkdir(mode=0o700)
    catalog = hashlib.sha256()
    for name in sorted(names):
        source = root / name
        info = source.lstat()
        need(
            stat.S_ISREG(info.st_mode) and source.resolve(strict=True) == source,
            "임시 환경에 복사할 수 없는 링크나 특수 파일이 있습니다.",
        )
        with source.open("rb") as original:
            current = os.fstat(original.fileno())
            need(os.path.samestat(info, current), "복사 중 소스가 바뀌었습니다.")
            if dest is not None:
                target = dest / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as copy:
                    shutil.copyfileobj(original, copy, 1 << 20)
                    need(copy.tell() == info.st_size, "복사 중 소스가 바뀌었습니다.")
                target.chmod(0o700 if info.st_mode & 0o111 else 0o600)
                with target.open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").digest()
            else:
                digest = hashlib.file_digest(original, "sha256").digest()
            after = os.fstat(original.fileno())
            need(
                info.st_mtime_ns == after.st_mtime_ns
                and info.st_ctime_ns == after.st_ctime_ns
                and os.path.samestat(info, source.lstat())
                and info.st_size == after.st_size,
                "복사 중 소스가 바뀌었습니다.",
            )
        catalog.update(
            os.fsencode(name) + b"\0" + bytes([bool(info.st_mode & 0o111)]) + digest
        )
    return catalog.hexdigest()


def copy_inputs(root, dest, names):
    return fingerprint(root, names, dest)


def portal_fingerprint(root, names):
    """Bind the portal runtime separately from the complete checkout digest."""
    files = {
        name
        for name in names
        if name.startswith(("src/", "web/")) or name in {"pyproject.toml", "uv.lock"}
    }
    return fingerprint(root, files)


def verify_inputs(root, report, include_changes):
    head, _, names = candidate(root, include_changes)
    report["portal_unchanged"] = portal_fingerprint(root, names) == report["portal_sha256"]
    report["checks_unchanged"] = fingerprint(root, CHECK_INPUTS) == report["checks_sha256"]
    report["source_unchanged"] = (
        head == report["base_commit"] and fingerprint(root, names) == report["source_sha256"]
    )
    need(report["portal_unchanged"], "검사 중 서버·웹 소스가 바뀌었습니다.")
    need(report["checks_unchanged"], "검사 중 지정한 시험 파일이 바뀌었습니다.")
    need(
        include_changes or report["source_unchanged"],
        "검사 중 커밋 또는 소스가 바뀌었습니다.",
    )


def environment():
    # Exclude deployment-specific endpoints and interpreter/session settings.
    allowed = (
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TMP",
        "TEMP",
        "XDG_RUNTIME_DIR",
        "XDG_CACHE_HOME",
        "USER",
        "LOGNAME",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "http_proxy",
        "https_proxy",
        "SSL_CERT_FILE",
    )
    env = {k: os.environ[k] for k in allowed if k in os.environ}
    env.update(
        NEXT_TELEMETRY_DISABLED="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUNBUFFERED="1",
        PYTHONNOUSERSITE="1",
        UV_PYTHON_DOWNLOADS="never",
        CI="1",
        NO_COLOR="1",
        NO_PROXY="127.0.0.1,localhost,::1",
        no_proxy="127.0.0.1,localhost,::1",
    )
    return env


def web_results(text):
    values = {}
    for key in ("tests", "pass", "fail", "cancelled", "skipped", "todo"):
        match = re.findall(r"^.*?\b" + key + r"\s+(\d+)\s*$", text, re.MULTILINE)
        need(len(match) == 1, "Node 시험 집계를 읽지 못했습니다.")
        values[key] = int(match[0])
    need(
        values["tests"] == values["pass"] > 0
        and not any(values[k] for k in ("fail", "cancelled", "skipped", "todo")),
        "웹 시험에 미통과 항목이 있습니다.",
    )
    return values["pass"]


def python_results(report, expected=None):
    cases = ElementTree.parse(report).findall(".//testcase")
    need(
        cases
        and all(
            c.find(tag) is None
            for c in cases
            for tag in ("error", "failure", "skipped")
        ),
        "핵심 Python 시험에 실패하거나 건너뛴 항목이 있습니다.",
    )
    if expected is not None:
        observed = Counter("/".join(c.get("classname", "").split(".")[:3]) + ".py"
                           for c in cases)
        need(observed == expected, "실행한 모듈과 시험 건수가 수집 결과와 다릅니다.")
        return len(cases)
    names = {part for c in cases for part in c.get("classname", "").split(".")}
    need(
        all(Path(p).stem in names for p in TESTS),
        "핵심 모듈 중 실행되지 않은 시험이 있습니다.",
    )
    return len(cases)


def browser_results(folder):
    summary = folder / "summary.json"
    need(
        summary.resolve(strict=True) == summary and summary.is_file(),
        "브라우저 검사 요약 파일을 확인하세요.",
    )
    checks = json.loads(summary.read_bytes())["checks"]
    need(
        len(checks) == len(SCREENS) and {x["name"] for x in checks} == SCREENS,
        "필수 브라우저 검사 목록과 다릅니다.",
    )
    for row in checks:
        need(
            row["status"] == "passed" and row["result"],
            "브라우저 확인을 끝내지 못했습니다.",
        )
        path = folder / row["result"]
        need(
            not Path(row["result"]).is_absolute()
            and path.parent == folder / row["name"]
            and path.suffix == ".json"
            and path.resolve(strict=True) == path
            and path.is_file()
            and path.stat().st_size > 0,
            "브라우저 검사 결과 파일을 확인하세요.",
        )
        if row["name"] == "assignment_navigation":
            need(path.name == "check.json", "과제 이동 검사 요약을 확인하세요.")
            try:
                portal_browser_smoke.verify_assignment_files(path.parent)
            except portal_browser_smoke.Failure as error:
                raise Failed("과제 이동 검사 결과와 화면 지문을 확인하세요.") from error
            continue
        data = json.loads(path.read_bytes())
        need(data, "빈 화면 검사 결과가 있습니다.")
        if row["name"] == "student_records":
            need(path.name == "summary.json", "학기 기록 검사 요약을 확인하세요.")
            try:
                portal_browser_smoke.verify_record_files(path.parent, data)
            except portal_browser_smoke.Failure as error:
                raise Failed("학기 기록 검사 결과와 화면 지문을 확인하세요.") from error
    return sorted(SCREENS)


def run_process(argv, cwd, env, log, timeout):
    with log.open("xb") as output:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            status = proc.wait(timeout)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(10)
    need(status == 0, f"종료 코드 {status}. {log.name} 파일을 확인하세요.")
    return log.read_text(errors="replace")


@contextmanager
def stage(report, folder, key):
    print(f"[{len(report['steps']) + 1}] {key}", flush=True)
    item = {"name": key, "passed": False}
    report["steps"].append(item)
    start = time.monotonic()
    try:
        yield
        item["passed"] = True
    finally:
        item["seconds"] = round(time.monotonic() - start, 2)
        write_report(report, folder)


def write_report(report, folder):
    tmp = folder / ".summary.tmp"
    tmp.write_text(
        json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    )
    tmp.replace(folder / "summary.json")


def review_page(folder, report):
    steps = {
        "source_review": (
            "검사 후 소스 대조",
            "검사 중 변경된 포털 소스를 확인하고 새 폴더에서 다시 검사하세요.",
        ),
        "source": ("소스 복사", "Git 상태, 필수 파일과 Node.js 버전을 확인하세요."),
        "dependencies": (
            "설치와 Chrome 준비",
            "uv, Chrome과 npm 설치 기록을 확인하세요.",
        ),
        "collection": (
            "Python 시험 수집",
            "collect.log에서 불러오지 못한 시험 파일을 확인하세요.",
        ),
        "server": ("서버와 채점", "마지막 server-번호.log에서 실패한 묶음을 확인하세요."),
        "web": (
            "웹 시험과 빌드",
            "typecheck.log, web.log와 build.log를 순서대로 확인하세요.",
        ),
        "browser": (
            "포털 화면",
            "browser.log에서 마지막으로 실행한 화면 검사를 확인하세요.",
        ),
    }
    rows = []
    for row in report["steps"]:
        name, hint = steps[row["name"]]
        passed = row["passed"]
        label = (
            '<strong class="state">통과</strong>'
            if passed
            else '<strong class="state stop">중단</strong>'
        )
        note = "" if passed else f"<p>{hint}</p>"
        rows.append(
            f"<li>{name}<small>{row['seconds']:,.1f}초</small>{label}{note}</li>"
        )
    shots = []
    if report["passed"]:
        for title, path, widths in (
            ("교수자 · 제출·채점 현황", "portal_admin_navigation/admin", (1366, 375)),
            ("교수자 · 교실에서 선택한 과제", "assignment_navigation/instructor", (1440,)),
            ("학생 · 선택한 과제의 최신 점수와 이전 최고점", "assignment_navigation/student", (390,)),
            ("교수자 · 과제 관리", "portal_navigation/assignments", (1366, 375)),
            ("학생 · 수업과 과제", "student_navigation_return/home", (1280, 375)),
            ("학생 · 다른 탭의 작성 중인 보고서 확인", "student_handoff/confirm", (1366, 375)),
            ("학생 · 마감된 과제와 이전 최고점", "student_records/assignments", (1366, 375)),
            ("학생 · 첫 제출의 평가 항목", "student_records/history", (1366, 375)),
            ("학생 · 공용 PC에서 제출 코드 저장 전 확인", "student_records/source", (1366, 375)),
            (
                "학생 · 최신 점수와 이전 최고점",
                "student_navigation_return/assignment",
                (1280, 375),
            ),
        ):
            figures = []
            for size in widths:
                src = f"screens/{path}-{size}.png"
                image = folder / src
                if image.resolve() != image or not image.is_file():
                    continue
                alt = f"{title} / {size}px"
                figures.append(
                    f'<figure><a href="{src}"><img src="{src}" alt="{alt}"></a>'
                    f"<figcaption>{size}px · 원본 열기</figcaption></figure>"
                )
            if figures:
                opened = "" if shots else " open"
                shots.append(
                    f'<details{opened}><summary>{title}</summary><div class="pair">{"".join(figures)}</div></details>'
                )
    gallery = (
        ""
        if not shots
        else (
            '<h2 id="screens">화면 비교</h2><p>화면을 선택하면 원래 크기로 열립니다.</p>'
            + "".join(shots)
            + '<a class="source" href="screens/summary.json">화면별 검사 기록</a>'
        )
    )
    versions = " · ".join(
        f"{label} {escape(str(report[key]))}"
        for key, label in (
            ("python", "Python"),
            ("node", "Node.js"),
            ("next", "Next.js"),
            ("chrome", "Chrome"),
        )
        if key in report
    )

    def count(key):
        return f"{report[key]:,}건" if key in report else "미확인"

    kind = "수정 사항을 포함한 사본" if report.get("worktree_changes") else "Git 소스"
    passed = report["passed"]
    if passed and report.get("source_unchanged") is False:
        kind = "검사 사본 · 포털과 지정 시험 일치, 전체 저장소 변경 있음"
    notice = ""
    if not passed:
        notice = '<p class="notice">검사를 완료하지 못했습니다. 마지막 단계와 터미널 메시지를 확인한 뒤 새 결과 폴더에서 다시 실행하세요.</p>'
    fixtures = report.get("server_fixtures", {})
    batches = report.get("server_batches")
    if batches:
        done, planned = batches["completed"], batches["planned"]
        links = []
        for index in range(1, done + 1):
            path = f"server-fixtures/batch-{index:02d}/summary.json"
            target = folder / path
            if target.resolve() == target and target.is_file():
                links.append(f'<a href="{path}">{index}번</a>')
        notice += (
            f'<p class="notice">정리한 묶음 {done} / {planned}개'
            f' · 누적 파일 크기 {batches["temporary_file_bytes"]:,}바이트'
            f' · 한 묶음의 최대 파일 크기 {batches["peak_batch_bytes"]:,}바이트'
            '<br>파일 크기의 합계는 실제 디스크 여유량 변화와 다를 수 있습니다.'
            + ("<br>정리 기록 " + " · ".join(links) if links else "")
            + "</p>"
        )
    if fixtures.get("scratch_removed") is True:
        notice += (
            '<p class="notice">서버 시험 임시 파일 정리 완료 · 파일 크기 합계 '
            f'{fixtures["temporary_file_bytes"]:,}바이트 · '
            '<a href="server-fixtures/summary.json">정리 기록</a></p>'
        )
    elif (folder / "server-fixtures").is_dir():
        notice += '<p class="notice">임시 파일 정리가 확인되지 않았습니다. server-fixtures 폴더를 보존하고 검사 로그를 확인하세요.</p>'
    page = Template(PAGE.read_text(encoding="utf-8")).substitute(
        nav='<a href="#screens">화면 비교</a>' if shots else "",
        color="" if passed else "stop",
        status="전체 단계 통과" if passed else "검사 미완료",
        kind=kind,
        server=count("python_passed"),
        web=count("web_passed"),
        browser=f"{len(report['screens'])}개 묶음" if "screens" in report else "미확인",
        notice=notice,
        steps="".join(rows),
        gallery=gallery,
        versions=versions,
    )
    tmp = folder / ".review.tmp"
    tmp.write_text(page, encoding="utf-8")
    tmp.replace(folder / "index.html")


def isolate_output(root, folder):
    # Only main's newly created result directory, never the checkout's ignore file.
    if folder.is_relative_to(root) and folder != root:
        with (folder / ".gitignore").open("x", encoding="utf-8") as ignore:
            ignore.write("# Local portal logs, screenshots and synthetic classroom data\n*\n")


def pytest_command(python, scratch, name):
    # pytest clears an existing --basetemp. Never pass the result directory,
    # an earlier trial, or a directory from the caller's environment.
    base = scratch / name
    need(
        name in {"collect", "pytest"} and scratch.resolve(strict=True) == scratch
        and not os.path.lexists(base),
        "시험 전용 임시 경로를 확인하세요.",
    )
    return [python, "-B", "-m", "pytest", "-p", "no:cacheprovider", "--basetemp", base]


def run_server_batches(folder, app, py, report, expected, run, verify):
    """Retire a verified batch before starting the next one, including on slow CI."""
    need(len(TESTS) == len(set(TESTS)) and TESTS
         and all(expected.get(name, 0) > 0 for name in TESTS),
         "검사 목록과 collect.log의 모듈별 수집 건수를 확인하세요.")
    groups = [TESTS[i:i + 8] for i in range(0, len(TESTS), 8)]
    stats = dict(completed=0, planned=len(groups), temporary_file_bytes=0, peak_batch_bytes=0)
    report["server_batches"] = stats
    total = 0
    for index, files in enumerate(groups, 1):
        target = folder / "server-fixtures" / f"batch-{index:02d}"
        print(f"  서버 시험 {index}/{len(groups)} · {len(files)}개 모듈", flush=True)
        with qa_run.attempt(target, app) as (work, proof):
            base = pytest_command(py, work, "pytest")
            xml = work / "tests.xml"
            run(f"server-{index:02d}",
                [*base, "-q", "--tb=short", f"--junitxml={xml}", *files], timeout=1200)
            counts = {name: expected[name] for name in files}
            tests = python_results(xml, counts)
            verify()
            proof.update(
                passed=True, production_approved=False, tests=tests, modules=counts,
                checks_sha256=report["checks_sha256"], portal_sha256=report["portal_sha256"],
                temporary_file_bytes=fixture_bytes(work),
            )
        size = proof["temporary_file_bytes"]
        total += tests
        stats["completed"] = index
        stats["temporary_file_bytes"] += size
        stats["peak_batch_bytes"] = max(stats["peak_batch_bytes"], size)
        write_report(report, folder)
    return total


def fixture_bytes(scratch):
    return sum(
        info.st_size for path in scratch.rglob("*")
        if stat.S_ISREG((info := path.lstat()).st_mode)
    )


@contextmanager
def server_fixtures(folder, app, report):
    receipts = folder / "server-fixtures"
    with qa_run.attempt(receipts, app) as (scratch, proof):
        yield scratch
        need(
            report.get("portal_unchanged") is True
            and report.get("checks_unchanged") is True
            and type(report.get("python_passed")) is int and report["python_passed"] > 0
            and report.get("screens") == sorted(SCREENS)
            and type(report.get("web_passed")) is int and report["web_passed"] > 0,
            "소스 대조가 끝나지 않아 시험 자료를 보존합니다.",
        )
        batches = report.get("server_batches", {})
        if batches:
            need(batches["planned"] == batches["completed"] > 0,
                 "일부 시험 묶음의 정리가 끝나지 않았습니다.")
        proof.update(
            passed=True,
            production_approved=False,
            tests=report["python_passed"],
            checks_sha256=report["checks_sha256"],
            portal_sha256=report["portal_sha256"],
            temporary_file_bytes=fixture_bytes(scratch) + batches.get("temporary_file_bytes", 0),
        )
        if batches:
            proof["batches"] = dict(batches)
    report["server_fixtures"] = dict(proof, scratch_removed=True)


def check(root, work, folder, report, include_changes):
    app = work / "source"
    web = app / "web"
    py = app / ".venv/bin/python"
    env = environment()

    def run(name, cmd, cwd=app, timeout=600):
        return run_process(cmd, cwd, env, folder / (name + ".log"), timeout)

    with stage(report, folder, "source"):
        isolate_output(root, folder)
        for tool in ("uv", "git", "node", "npm"):
            need(shutil.which(tool), tool + " 실행 파일을 PATH에서 찾지 못했습니다.")
        head, dirty, names = candidate(root, include_changes)
        report.update(
            base_commit=head,
            worktree_changes=dirty,
            source_files=len(names),
            source_sha256=copy_inputs(root, app, names),
            portal_sha256=portal_fingerprint(app, names),
            checks_sha256=fingerprint(app, CHECK_INPUTS),
        )
        node = run("node", ["node", "--version"]).strip()
        match = re.fullmatch(r"v(24|26)\.(\d+)\.\d+", node)
        need(
            match and (match[1] == "26" or int(match[2]) >= 15),
            "Node.js 24.15 이상 24.x 또는 26.x 정식판을 사용하세요.",
        )
        report.update(
            node=node,
            python=sys.version.split()[0],
            uv=run("uv", ["uv", "--version"]).strip().split()[1],
        )
    with stage(report, folder, "dependencies"):
        run(
            "sync",
            [
                "uv",
                "sync",
                "--locked",
                "--python",
                sys.executable,
                "--extra",
                "dev",
                "--extra",
                "server",
                "--extra",
                "discovery",
            ],
        )
        run(
            "playwright", ["uv", "pip", "install", "--python", py, "playwright==1.66.0"]
        )
        run("pip-check", ["uv", "pip", "check", "--python", py])
        try:
            version = run("chrome", [py, "-IB", "-c", CHROME_PROBE], timeout=50).strip()
        except (Failed, subprocess.TimeoutExpired) as error:
            raise Failed(
                "Chrome 시작 실패. Chrome 설치와 일반 사용자 샌드박스 설정을 확인하세요. 세부 정보는 chrome.log에 있습니다."
            ) from error
        need(
            re.fullmatch(r"\d+(?:\.\d+){3}", version),
            "chrome.log에서 실행된 Chrome 버전을 확인하세요.",
        )
        report["chrome"] = version
        run("npm-ci", ["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"], web)
        report["next"] = json.loads(
            (web / "node_modules/next/package.json").read_bytes()
        )["version"]
    with server_fixtures(folder, app, report) as scratch:
        with stage(report, folder, "collection"):
            base = pytest_command(py, scratch, "collect")
            log = run("collect", [*base, "--collect-only", "-qq"])
            counts = re.findall(r"^(tests/.*?\.py): (\d+)$", log, re.MULTILINE)
            expected = {name: int(n) for name, n in counts}
            need(expected and len(counts) == len(expected), "Python 시험 수집 결과를 확인하세요.")
            report["python_collected"] = sum(expected.values())
        with stage(report, folder, "server"):
            def verify_batch():
                _, _, current = candidate(root, include_changes)
                need(portal_fingerprint(root, current) == report["portal_sha256"]
                     == portal_fingerprint(app, names)
                     and fingerprint(root, CHECK_INPUTS) == report["checks_sha256"]
                     == fingerprint(app, CHECK_INPUTS),
                     "묶음 검사 중 서버·웹 소스 또는 시험 파일이 바뀌었습니다.")

            report["python_passed"] = run_server_batches(
                folder, app, py, report, expected, run, verify_batch)
        with stage(report, folder, "web"):
            run("typecheck", ["npm", "run", "typecheck"], web)
            report["web_passed"] = web_results(run("web", ["npm", "test"], web))
            run("build", ["npm", "run", "build"], web)
            need((web / ".next/BUILD_ID").is_file(), "새 Next.js 빌드를 확인하세요.")
        with stage(report, folder, "browser"):
            dest = folder / "screens"
            run(
                "browser",
                [py, "-B", "scripts/portal_browser_smoke.py", "--output", dest],
                timeout=1200,
            )
            report["screens"] = browser_results(dest)
        with stage(report, folder, "source_review"):
            verify_inputs(root, report, include_changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--worktree", action="store_true", help="커밋 전의 수정·신규 소스도 검사합니다."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="결과를 남길 새 폴더. 기본값은 build 아래 자동 생성입니다.",
    )
    args = parser.parse_args()
    if (
        sys.version_info[:2] != (3, 12)
        or not __debug__
        or os.name != "posix"
        or os.geteuid() == 0
    ):
        parser.error("일반 계정으로 Mac 또는 Ubuntu에서 python3.12 -ISB를 사용하세요.")
    os.umask(0o077)
    if args.output is None:
        base = ROOT / "build"
        if base.resolve() != base:
            parser.error("build 폴더의 실제 경로를 확인하세요.")
        base.mkdir(exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=base, prefix="portal-check-")).resolve()
    else:
        folder = args.output.absolute()
        if (
            folder.parent.resolve() != folder.parent
            or not folder.parent.is_dir()
            or os.path.lexists(folder)
        ):
            parser.error("실제 상위 폴더 아래에 아직 없는 출력 이름을 사용하세요.")
        folder.mkdir(mode=0o700)
    print(f"검사 결과 폴더 {folder}", flush=True)
    report = {"schema": "autograde.portal-checkout.v1", "passed": False, "steps": []}

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        with tempfile.TemporaryDirectory(prefix="autograde-source-") as tmp:
            check(ROOT, Path(tmp).resolve(), folder, report, args.worktree)
        report["passed"] = True
        review_page(folder, report)
        write_report(report, folder)
    except (
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        ElementTree.ParseError,
        KeyboardInterrupt,
    ) as error:
        reason = str(error) if isinstance(error, Failed) else type(error).__name__
        print(f"검사 중단 · {reason}", file=sys.stderr)
        report["passed"] = False
        try:
            write_report(report, folder)
            review_page(folder, report)
        except (OSError, ValueError, KeyError):
            print(
                "요약 화면을 만들 수 없습니다. 결과 폴더의 로그를 확인하세요.",
                file=sys.stderr,
            )
        return 1
    print(f"화면 비교와 단계별 결과 · {folder / 'index.html'}")
    print(
        f"서버 {report['python_passed']}건 · 웹 {report['web_passed']}건 · 브라우저 {len(report['screens'])}개 묶음 통과"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
