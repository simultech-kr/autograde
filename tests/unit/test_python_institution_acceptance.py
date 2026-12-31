"""Acceptance records must describe executed, isolated tests and contain no classroom data."""
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check_python_institution.py"
qa = SimpleNamespace(**runpy.run_path(str(SCRIPT)))
IMAGE = 'example.school.edu/lab/private-grader@sha256:' + 'b' * 64


def junit(path, *, tests="1", skipped="0", failures="0", errors="0", name=qa.TEST, body=""):
    path.write_text(f'<testsuites><testsuite tests="{tests}" skipped="{skipped}" failures="{failures}" '
                    f'errors="{errors}"><testcase name="{name}">{body}</testcase></testsuite></testsuites>')


@pytest.mark.parametrize("changes", [
    dict(tests="0"), dict(tests="2"), dict(name="something_else"), dict(skipped="1"),
    dict(failures="1"), dict(errors="1"), dict(body="<skipped/>"), dict(body="<error/>"),
    dict(body="<failure/>"), dict(body='</testcase><testcase name="extra">'),
])
def test_zero_exit_code_is_not_enough_for_acceptance(tmp_path, changes):
    path = tmp_path / "junit.xml"
    junit(path)
    qa.verify_junit(path)
    junit(path, **changes)
    with pytest.raises(qa.Failure, match="evidence"):
        qa.verify_junit(path)


def kit(path, name="Autograde-Institution-Python/source/README.md", *, link=False):
    with tarfile.open(path, "w:gz") as archive:
        info = tarfile.TarInfo(name)
        if link:
            info.type = tarfile.SYMTYPE
            info.linkname = "/opt"
        else:
            info.size = 1
        archive.addfile(info, io.BytesIO(b"x"))
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("name,link", [
    ("Autograde-Institution-Python/source/README.md", True), ("other/file", False),
    ("Autograde-Institution-Python/../class.csv", False), ("/etc/example", False),
    ("Autograde-Institution-Python//name", False),
])
def test_unsafe_kit_rejected_before_running_anything(tmp_path, name, link):
    archive = tmp_path / "trial.tgz"
    kit(archive, name, link=link)
    with pytest.raises(qa.Failure, match="input"):
        qa.unpack(archive, tmp_path / "not-used", tmp_path)
    assert not (tmp_path / "class.csv").exists()


def test_runner_validates_external_checksum_and_never_replaces_existing_report(tmp_path):
    if sys.version_info[:2] != (3, 12) or not hasattr(os, "geteuid"):
        pytest.skip("Runner requires POSIX Python 3.12")
    archive = tmp_path / "never-print-this-name.tar.gz"
    runner = tmp_path.resolve() / "test.pyz"
    report = tmp_path / "results.json"
    kit(archive)
    subprocess.check_output([sys.executable, "-IB", ROOT / "scripts/build_python_acceptance.py",
                             "--output", runner], cwd=tmp_path)
    args = [sys.executable, "-IB", runner, "--kit", archive, "--sha256", "0" * 64,
            "--image", IMAGE, "--report", report]
    first = subprocess.run(args, cwd=tmp_path, capture_output=True)
    assert first.returncode == 1
    data = report.read_bytes()
    result = json.loads(data)
    assert result["passed"] is False and result["failed_stage"] == "input"
    assert result["production_approved"] is False and not result["runs"]
    assert report.stat().st_mode & 0o077 == 0
    assert archive.name.encode() not in data + first.stdout + first.stderr
    assert b"private-grader" not in data
    assert subprocess.run(args, cwd=tmp_path, capture_output=True).returncode != 0
    assert report.read_bytes() == data


@pytest.mark.parametrize("omit", [None, "delivery", "preview", "scores", "backup", "runtime", "mfa",
                                  "access_review", "grade_withdrawn"])
def test_fresh_install_requires_matching_preview_and_student_download(tmp_path, monkeypatch, omit):
    root = tmp_path / "kit/source"
    root.mkdir(parents=True)
    cli = root / "src/autograde/operations_cli.py"
    cli.parent.mkdir(parents=True)
    cli.write_text("--confirm-access-review")
    markers = {**qa.COMMON, **qa.PREVIEW,
               "access_review": "Restore rejected missing and wrong manual attestation and preserved hidden grade",
               "grade_withdrawn": "Restore blocked withdrawn grade in rehearsal and activation"}

    def pretend(command, **kwargs):
        junit(Path(command[command.index("--junitxml") + 1]))
        text = "\n".join(value for key, value in markers.items() if key != omit)
        return subprocess.CompletedProcess(command, 0, stdout=text.encode(), stderr=b"private teacher text")

    monkeypatch.setattr(qa.subprocess, "run", pretend)
    result = {}
    args = SimpleNamespace(image=IMAGE, role=None, sha256="1" * 64)
    call = (root, tmp_path / "python", args, tmp_path / "archive", None, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert not result["checks"][omit]
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert "private" not in json.dumps(result)


@pytest.mark.skipif(os.name != "posix", reason="Handover requires private POSIX files")
def test_handover_preflight_checks_private_inputs_without_consuming_them(tmp_path):
    base = tmp_path.resolve()
    site, transfer, report = base / "site", base / "private", base / "result.json"
    qa.check_handover_paths("source", site, transfer, report)
    assert not any(base.iterdir())
    with pytest.raises(ValueError):
        qa.check_handover_paths("source", site, transfer, site)
    for target in (site, site / "nested", base / "missing" / "nested", Path("relative")):
        with pytest.raises(ValueError):
            qa.check_handover_paths("source", site, target, report)
    transfer.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        qa.check_handover_paths("source", site, transfer, report)
    with pytest.raises(ValueError, match="expected.json"):
        qa.check_handover_paths("recover", site, transfer, report)
    for name in ("expected.json", "synthetic.json", "backup.tar.gz", "before-rotation.tar.gz"):
        (transfer / name).touch(mode=0o600)
    (transfer / "latest").mkdir(mode=0o700)
    qa.check_handover_paths("recover", site, transfer, report)
    with pytest.raises(ValueError):
        qa.check_handover_paths("recover", site, transfer, transfer / "report.json")
    transfer.chmod(0o755)
    with pytest.raises(ValueError):
        qa.check_handover_paths("recover", site, transfer, report)
    transfer.chmod(0o700)
    proof = transfer / "synthetic.json"
    proof.chmod(0o644)
    with pytest.raises(ValueError, match="synthetic.json"):
        qa.check_handover_paths("recover", site, transfer, report)
    proof.chmod(0o600)
    alias = base / "alias"
    alias.symlink_to(transfer, target_is_directory=True)
    with pytest.raises(ValueError):
        qa.check_handover_paths("recover", site, alias, report)
    backup = transfer / "backup.tar.gz"
    backup.unlink()
    backup.symlink_to(transfer / "before-rotation.tar.gz")
    with pytest.raises(ValueError, match="backup.tar.gz"):
        qa.check_handover_paths("recover", site, transfer, report)
    assert proof.is_file() and not report.exists() and not site.exists()


def test_recovery_requires_source_digest_and_final_logout(tmp_path, monkeypatch):
    root = tmp_path / "kit/source"
    root.mkdir(parents=True)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, role="recover", site=tmp_path / "new",
                           handover=tmp_path / "secret")
    status = dict(role="recover", synthetic=True, stopped=True, latest=True, sha256=args.sha256)
    lines = ["Readiness verified on 8 internal and 8 loopback TLS routes",
             "Verified rejection of backup predating seat token rotation",
             "Restore verified, bad checksum and second activation denied",
             "Recovered installation · MFA, gradebook, 3 verified sources, 60 -> 100 -> 60, previous 100, logout"]

    def pretend(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=("\n".join(lines + [receipt])).encode())

    monkeypatch.setattr(qa.subprocess, "run", pretend)
    call = (root, tmp_path / "python", args, tmp_path / "archive", None, {}, {})
    receipt = json.dumps(status)
    qa.run_tests(*call)
    for receipt in ("[]", "null", "{", json.dumps(dict(status, sha256="2" * 64)),
                    '{"stopped": false, ' + json.dumps(status)[1:]):
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
    receipt = json.dumps(status)
    lines.pop()
    with pytest.raises(qa.Failure, match="evidence"):
        qa.run_tests(*call)


def capacity(n=21):
    return dict(students=n, workers=4, submissions=2 * n, replays=2 * ((n + 4) // 5),
                improved=(n + 1) // 2, regressed=n // 2, verified_exports=2, portal_results=2 * n,
                previous_verified=n, verified_logouts=n,
                retries=dict(web_429=n * 100, api_429=2, api_busy=1, result=0, catalog=0),
                **{name: {"p95": 0.25, "max": 1} for name in (
                    "setup_seconds", "first_receipt_seconds", "first_result_seconds",
                    "final_receipt_seconds", "final_result_seconds")})


def web_capacity(n=21):
    return dict(capacity(n), web_submissions=2*n, practice_downloads=n, ide_claims=0,
                cross_student_denials=1, retries=dict(web_429=0, web_busy=1),
                **{k: {"p95": 3, "max": 5} for k in (
                    "practice_seconds", "first_visible_seconds", "final_visible_seconds")})


@pytest.fixture
def classroom(tmp_path, monkeypatch):
    """Exercise the CLI through the report writer with simulated pytest output."""
    root = tmp_path / "kit/source"
    ops = root / "src/autograde"
    ops.mkdir(parents=True)
    (ops / "operations_cli.py").write_text("--confirm-access-review")
    (ops / "operations_public.py").touch()
    markers = [*qa.COMMON.values(), *qa.PREVIEW.values(),
               "Restore rejected missing and wrong manual attestation and preserved hidden grade",
               "Restore blocked withdrawn grade in rehearsal and activation",
               "Short-lived TLS warning verified across four HTTPS routes",
               "Administrator TLS warning matches the two short-lived listeners"]
    report = tmp_path / "result.json"
    state = SimpleNamespace(lines=markers, junit={}, exit=0, timeout=False, command=None)
    argv = [str(SCRIPT), "--kit", "trial.tgz", "--sha256", "f" * 64, "--image", IMAGE,
            "--report", str(report)]
    monkeypatch.setattr(sys, "argv", argv)
    fake_sys = SimpleNamespace(argv=argv, version_info=(3, 12), platform="darwin", float_info=sys.float_info)
    monkeypatch.setitem(qa.main.__globals__, "sys", fake_sys)
    monkeypatch.setattr(qa.os, "umask", lambda mask: 0)
    monkeypatch.setattr(qa.os, "geteuid", lambda: 1000, raising=False)
    for name, value in (("verified_copy", tmp_path), ("unpack", root),
                        ("host_checks", "linux/arm64"), ("environment", tmp_path / "python")):
        monkeypatch.setitem(qa.main.__globals__, name, lambda *args, value=value: value)

    def pretend(command, **kwargs):
        state.command = command
        state.timing = kwargs["env"].get("AUTOGRADE_CAPACITY_TIMING")
        stdout = "\n".join(["private local path", *state.lines]).encode()
        if state.timeout:
            raise subprocess.TimeoutExpired(command, 1800, output=stdout)
        junit(Path(command[command.index("--junitxml") + 1]), **state.junit)
        return subprocess.CompletedProcess(command, state.exit, stdout=stdout, stderr=b"private local errors")

    def run(*flags):
        argv.extend(flags)
        code = qa.main()
        result = json.loads(report.read_bytes())
        assert (code == 0) == result["passed"]
        assert "private" not in json.dumps(result)
        return result

    monkeypatch.setattr(qa.subprocess, "run", pretend)
    state.run = run
    return state


@pytest.mark.skipif(os.name != "posix", reason="The installed server rehearsal requires POSIX")
@pytest.mark.parametrize("failure,marker", [
    (None, ""), (1, "INSTALL_TIMEOUT initial 900"), (2, "INSTALL_TIMEOUT repeat 120"),
])
def test_install_pair_has_independent_deadlines_and_sanitized_output(monkeypatch, capsys, failure, marker):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    from test_python_institution_install import _verify_install_pair

    calls = []

    def run(command, limit):
        calls.append((command, limit))
        if len(calls) == failure:
            raise subprocess.TimeoutExpired(["private command"], limit, output=b"private output")
        return {"status": "installed" if len(calls) == 1 else "already-installed"}

    if failure:
        with pytest.raises(AssertionError, match="time limit") as error:
            _verify_install_pair(run)
        assert "private" not in str(error.value)
    else:
        _verify_install_pair(run)
    assert calls == [("install", 900), ("install", 120)][:failure]
    output = capsys.readouterr()
    assert output.out.strip() == marker and not output.err


@pytest.mark.skipif(os.name != "posix", reason="The installed server rehearsal requires POSIX")
@pytest.mark.parametrize("start_ok,stop,expected", [
    (False, {"running": False}, subprocess.CalledProcessError),
    (False, {"running": True}, AssertionError),
    (False, {"running": False, "portal_shutdown": "unknown"}, AssertionError),
    (True, {"running": False}, AssertionError),
    (True, {"running": False, "portal_shutdown": "forced"}, AssertionError),
    (True, {"running": False, "portal_shutdown": "clean"}, None),
])
def test_installed_portal_cleanup_after_start(monkeypatch, tmp_path, start_ok, stop, expected):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    from test_python_institution_install import _running_installation

    marker = tmp_path / "src/autograde/workshops/faculty/author_draft.js"
    marker.parent.mkdir(parents=True)
    marker.touch()
    deployment = tmp_path / "scripts/deploy"
    deployment.mkdir(parents=True)
    (deployment / "deployment_config.py").write_text("ASGI_PORTAL_GRACE = 75")
    (deployment / "supervisor.py").write_text("supports_stop_report = True")
    refused = subprocess.CalledProcessError(2, "start", output=b"port in use")
    calls = []

    def run(command):
        calls.append(command)
        if command == "start":
            if not start_ok:
                raise refused
            return {"checks": {"portal": True}}
        return stop

    if expected is None:
        with _running_installation(run, tmp_path):
            calls.append("active")
    else:
        with pytest.raises(expected) as error, _running_installation(run, tmp_path):
            calls.append("active")
        if expected is subprocess.CalledProcessError:
            assert error.value is refused
    assert calls == (["start", "active", "stop"] if start_ok else ["start", "stop"])


@pytest.mark.parametrize("marker,stage", [
    ("INSTALL_TIMEOUT initial 900", "install_timeout"),
    ("INSTALL_TIMEOUT repeat 120", "repeat_install_timeout"),
])
@pytest.mark.parametrize("outer_timeout", [True, False])
def test_install_timeout_report_uses_only_the_verified_stage(classroom, capsys, marker, stage, outer_timeout):
    classroom.lines = [marker]
    classroom.exit, classroom.timeout = 1, outer_timeout
    result = classroom.run("--web-class-size", "20")
    assert not result["passed"] and result["failed_stage"] == stage
    assert result["guidance"] == qa.HELP[stage] and marker.split()[-1] in result["guidance"]
    assert "web_capacity" not in result["runs"][0]
    out = capsys.readouterr()
    assert result["guidance"] in out.out and "private" not in out.out + out.err


@pytest.mark.parametrize("lines,stage", [
    (["elapsed 900 s", "TimeoutExpired"], "install"),
    ([" INSTALL_TIMEOUT initial 900"], "install"),
    (["INSTALL_TIMEOUT initial 900 private"], "evidence"),
    (["INSTALL_TIMEOUT repeat 900"], "evidence"),
    (["INSTALL_TIMEOUT initial 900", "INSTALL_TIMEOUT repeat 120"], "evidence"),
    ([qa.COMMON["runtime"], "INSTALL_TIMEOUT initial 900"], "evidence"),
])
def test_install_timeout_is_not_guessed_from_ambiguous_output(classroom, lines, stage):
    classroom.lines, classroom.exit = lines, 1
    result = classroom.run()
    assert not result["passed"] and result["failed_stage"] == stage


def test_install_timeout_marker_cannot_be_accepted_after_success(classroom):
    classroom.lines.append("INSTALL_TIMEOUT repeat 120")
    result = classroom.run()
    assert not result["passed"] and result["failed_stage"] == "evidence"


@pytest.mark.skipif(os.name != "posix", reason="Handover requires private POSIX files")
def test_handover_cli_reports_incomplete_transfer_before_install_or_report(classroom, tmp_path, capsys):
    qa.main.__globals__["sys"].platform = "linux"
    transfer = tmp_path.resolve() / "credentials"
    transfer.mkdir(mode=0o700)
    with pytest.raises(SystemExit) as exc:
        classroom.run("--role", "recover", "--site", str(transfer.parent / "site"), "--handover", str(transfer))
    assert exc.value.code == 2
    message = capsys.readouterr().err
    assert "expected.json" in message and str(transfer) not in message
    assert classroom.command is None and not (tmp_path / "result.json").exists()


@pytest.mark.parametrize("outcome", ["missing", "interrupted", "passed"])
def test_checker_download_evidence_is_required_on_new_servers(classroom, tmp_path, outcome):
    (tmp_path / "kit/source/src/autograde/semester_check.py").touch()
    classroom.lines.append("Semester verification started · fresh")
    if outcome == "passed":
        classroom.lines.append("Semester verification · fresh HTTPS grade, source and checker digests for both policies")
    if outcome == "interrupted":
        classroom.exit = 1
    report = classroom.run()
    assert report["passed"] is (outcome == "passed")
    assert report["runs"][0]["checks"]["semester_checker"] is report["passed"]
    if outcome != "passed":
        assert report["failed_stage"] == ("semester_exports" if outcome == "interrupted" else "evidence")


@pytest.mark.parametrize("kind", ["web", "ide"])
def test_roster_preview_throttle_distinguished_from_invalid_csv(classroom, kind):
    classroom.lines.extend([("WEB_" if kind == "web" else "") + "CLASS_STAGE enroll", "ROSTER_PREVIEW_LIMITED"])
    classroom.exit = 1
    result = classroom.run("--web-class-size" if kind == "web" else "--class-size", "60")
    assert result["failed_stage"] == "roster_rate_limit"
    assert "HTTP 429" in result["guidance"] and "등록 확정 전" in result["guidance"]


@pytest.mark.parametrize("flags", [
    ("19",), ("61",), ("20.5",), ("20", "--previous", "old", "--previous-sha256", "2" * 64),
    ("20", "--role", "source"), ("20", "--role", "recover"),
])
def test_capacity_cli_keeps_load_separate_from_upgrade_and_transfer(classroom, flags, tmp_path):
    with pytest.raises(SystemExit) as exc:
        classroom.run("--class-size", *flags)
    assert exc.value.code == 2 and classroom.command is None and not (tmp_path / "result.json").exists()


@pytest.mark.parametrize("flags", [
    ("--workers", "8"), ("--phases",), ("--workers", "4", "--role", "source"),
    ("--workers", "0", "--class-size", "60"), ("--web-class-size", "20", "--workers", "17"),
])
def test_capacity_tuning_only_on_sized_disposable_hosts(classroom, tmp_path, flags):
    with pytest.raises(SystemExit) as exc:
        classroom.run(*flags)
    assert exc.value.code == 2 and classroom.command is None and not (tmp_path / "result.json").exists()


def _sample_phases():
    return dict(submissions=21,
                receipt_to_running_seconds={"p95": .15, "max": .8},
                running_to_graded_seconds={"p95": .09, "max": .23},
                graded_to_publication_seconds={"p95": .01, "max": .04},
                receipt_to_publication_seconds={"p95": .25, "max": 1})


@pytest.mark.parametrize("web", [False, True])
@pytest.mark.parametrize("workers", [None, 1, 8, 16])
def test_capacity_confirmed_workers_and_observed_phases(classroom, capsys, workers, web):
    prefix = "WEB_" if web else ""
    actual = workers or 4
    metrics = dict(web_capacity() if web else capacity(), workers=actual)
    phases = _sample_phases()
    classroom.lines += [f"Installed grading workers verified at startup · {actual}",
                        prefix + "CLASS_TIMING first " + json.dumps(phases),
                        prefix + "CLASS_TIMING final " + json.dumps(phases),
                        prefix + "CLASS_METRICS " + json.dumps(metrics)]
    extra = ["--workers", str(workers)] if workers else []
    report = classroom.run("--web-class-size" if web else "--class-size", "21", "--phases", *extra)
    assert report["passed"] and classroom.timing == "1"
    if workers:
        assert classroom.command[classroom.command.index("--institution-workers") + 1] == str(workers)
    else:
        assert "--institution-workers" not in classroom.command
    run, = report["runs"]
    assert run["checks"]["worker_count"] and run["checks"]["phases"]
    assert run["web_capacity" if web else "capacity"] == metrics
    assert run["phases"] == {"first": phases, "final": phases}
    text = capsys.readouterr().out
    assert f"작업자 {actual}개" in text and "대기 0.15초" in text


@pytest.mark.parametrize("chosen, reported, observed", [
    (1, 1, [10]), (8, 4, [8]), (8, 8, []), (8, 8, [8, 8]), (4, 4, [8]), (4, 4, [4]),
])
def test_capacity_worker_report_requires_one_matching_startup(classroom, monkeypatch, chosen, reported, observed):
    monkeypatch.setenv("AUTOGRADE_CAPACITY_TIMING", "1")
    classroom.lines.extend(f"Installed grading workers verified at startup · {n}" for n in observed)
    classroom.lines.append("CLASS_METRICS " + json.dumps(dict(capacity(), workers=reported)))
    result = classroom.run("--class-size", "21", "--workers", str(chosen))
    assert classroom.timing is None
    record, = result["runs"]
    assert "phases" not in record
    if observed == [chosen] and reported == chosen:
        assert result["passed"] and record["capacity"]["workers"] == chosen
    else:
        assert not result["passed"] and result["failed_stage"] == "capacity_evidence"
        assert "capacity" not in record


@pytest.mark.parametrize("error", [
    "unknown", "extra", "duplicate", "malformed", "wrong-route", "swapped", "partial", "wrong-count",
    "total", "infinity", "negative", "phase-over-total", "missing", "short-max", "unrounded", "duplicate-field",
])
def test_phase_reporting_does_not_publish_inconsistent_or_partial_evidence(classroom, error):
    first = _sample_phases()
    if error == "unknown":
        first["student_id"] = "private"
    if error == "wrong-count":
        first["submissions"] = 20
    if error == "total":
        first["receipt_to_publication_seconds"]["max"] = .9
    if error == "missing":
        del first["running_to_graded_seconds"]
    if error in ("negative", "infinity", "phase-over-total", "unrounded", "short-max"):
        first["receipt_to_running_seconds"]["max"] = {
            "negative": -1, "infinity": float("inf"), "phase-over-total": 1.1,
            "unrounded": .8011, "short-max": .2}[error]
    a = "CLASS_TIMING first " + json.dumps(first)
    b = "CLASS_TIMING final " + json.dumps(_sample_phases())
    lines = {"duplicate": [a, a, b], "partial": [a], "extra": [a, b, "CLASS_TIMING third {}"],
             "swapped": [b, a], "malformed": ["CLASS_TIMING first {private", b],
             "duplicate-field": [a.replace('{"submissions"', '{"submissions": 21, "submissions"'), b],
             "wrong-route": [a, "WEB_" + b]}.get(error, [a, b])
    classroom.lines.extend(["Installed grading workers verified at startup · 4", *lines,
                            "CLASS_METRICS " + json.dumps(capacity())])
    result = classroom.run("--class-size", "21", "--phases")
    run, = result["runs"]
    assert result["failed_stage"] == "capacity_evidence" and not result["passed"]
    assert "phases" not in run and "capacity" not in run


@pytest.mark.parametrize("n", [None, 20, 21, 60])
def test_capacity_success_keeps_every_standard_check_and_only_aggregates(classroom, capsys, n):
    classroom.lines.append("CLASS_METRICS " + json.dumps(capacity(n or 20)))
    report = classroom.run(*(["--class-size", str(n)] if n else []))
    assert report["passed"] and not report["production_approved"]
    record, = report["runs"]
    assert record["scenario"] == "fresh" and record["passed"]
    out = capsys.readouterr()
    assert "private" not in out.out + out.err
    assert all(record["checks"].values()) and len(record["checks"]) == 16 + bool(n)
    if n:
        command = classroom.command
        assert command[command.index("--institution-class-size") + 1] == str(n)
        assert record["capacity"] == capacity(n) and record["checks"]["capacity"]
        assert f"합성 학생 {n}명" in out.out and "자동 재시도" in out.out
        assert "접수부터 결과 공개까지(p95)" in out.out
    else:
        assert "capacity" not in record and "--institution-class-size" not in classroom.command


@pytest.mark.parametrize("observed", (True, False))
def test_teaching_install_needs_real_projection_marker(classroom, tmp_path, observed):
    (tmp_path / "kit/source/src/autograde/instructor_teaching.py").touch()
    if observed:
        classroom.lines.append("HTTPS classroom · instructor example, hidden tests and student denial verified")
    report = classroom.run()
    assert report["passed"] is observed
    assert report["runs"][0]["checks"]["teaching"] is observed


@pytest.mark.parametrize("phase", ("fresh", "upgrade", "interrupted"))
def test_syntax_lesson_needs_matching_fresh_evidence(classroom, tmp_path, phase):
    (tmp_path / "kit/source" / qa.TEACHING_MODULE).write_bytes(qa.PRECHECK_MARKER)
    classroom.lines.append("HTTPS classroom · instructor example, hidden tests and student denial verified")
    if phase == "interrupted":
        classroom.lines.remove(qa.COMMON["backup"])
        classroom.lines.append("Syntax lesson started · fresh")
        classroom.exit = 1
    else:
        classroom.lines.append(f"Syntax lesson verified · {phase} zero score, four examples and student denial")
    report = classroom.run()
    assert report["passed"] is (phase == "fresh")
    assert report["runs"][0]["checks"]["precheck_lesson"] is (phase == "fresh")
    if phase == "interrupted":
        assert report["failed_stage"] == "syntax" and "문법" in report["guidance"]


@pytest.mark.parametrize("phase", ("fresh", "upgrade", "interrupted"))
def test_table_saves_need_matching_fresh_evidence(classroom, tmp_path, phase):
    (tmp_path / "kit/source" / qa.TABLE_MODULE).touch()
    if phase == "interrupted":
        classroom.lines.append("Table draft started · fresh")
        classroom.exit = 1
    else:
        classroom.lines.append(f"Table draft verified · {phase} two tests, private grader and student preview")
    report = classroom.run()
    assert report["passed"] is (phase == "fresh")
    assert report["runs"][0]["checks"]["table_authoring"] is (phase == "fresh")
    if phase == "interrupted":
        assert report["failed_stage"] == "table" and "채점" in report["guidance"]


@pytest.mark.parametrize("mode", ("ok", "missing", "failed"))
def test_cafe_fresh_needs_all_evidence_and_identifies_failures(classroom, tmp_path, mode):
    bank = tmp_path / "kit/source" / qa.CAFE_BANK
    bank.parent.mkdir(parents=True)
    bank.touch()
    classroom.lines.append("Cafe review started · fresh")
    if mode == "ok":
        classroom.lines.append("Cafe review verified · fresh private preview, four ZIPs, selected comparison and student denial")
    elif mode == "failed":
        classroom.exit = 1
    result = classroom.run()
    assert result["passed"] is (mode == "ok")
    assert result["runs"][0]["checks"]["cafe_fresh"] is (mode == "ok")
    if mode != "ok":
        assert result["failed_stage"] == ("cafe" if mode == "failed" else "evidence")


@pytest.mark.parametrize("mode", ("complete", "missing", "interrupted"))
def test_import_needs_selected_private_drafts_over_https(classroom, tmp_path, mode):
    module = tmp_path / "kit/source" / qa.TERM_IMPORT
    module.touch()
    classroom.lines.append("Term import started · fresh")
    if mode == "complete":
        classroom.lines.append("Term import verified · fresh two private drafts, eight ZIPs and student denial")
    elif mode == "interrupted":
        classroom.exit = 1
    result = classroom.run()
    assert result["passed"] is (mode == "complete")
    if mode != "complete":
        assert result["failed_stage"] == ("term_import" if mode == "interrupted" else "evidence")


@pytest.mark.parametrize("mode", ("complete", "missing", "interrupted"))
def test_term_schedule_fresh_needs_dates_and_changed_retry_check(classroom, tmp_path, mode):
    (tmp_path / "kit/source" / qa.TERM_IMPORT).write_bytes(qa.TERM_SCHEDULE)
    classroom.lines.extend(["Term import started · fresh", "Term schedule started · fresh",
                            "Term import verified · fresh two private drafts, eight ZIPs and student denial"])
    if mode == "complete":
        classroom.lines.append("Term schedule verified · fresh two KST windows and changed replay rejected")
    elif mode == "interrupted":
        classroom.exit = 1
    result = classroom.run()
    assert result["passed"] is (mode == "complete")
    assert result["runs"][0]["checks"]["term_schedule_fresh"] is (mode == "complete")
    if mode != "complete":
        assert result["failed_stage"] == ("term_schedule" if mode == "interrupted" else "evidence")


@pytest.fixture
def grade_transition(classroom, tmp_path, monkeypatch):
    """Keep the archive, packaged grader and portal checks active with small synthetic pins."""
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    previous = tmp_path / "previous.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    source = root / "src/autograde/platform_grader.py"
    source.write_bytes(b"def _shorten_rubric(): pass")
    student = root / "web/src/features/student/StudentPortal.tsx"
    student.parent.mkdir(parents=True)
    student.write_bytes(b"renewal preserves drafts")
    wheel = root / "release/school_autograde-0.1.0-py3-none-any.whl"
    wheel.parent.mkdir()
    with zipfile.ZipFile(wheel, "w") as package:
        package.write(source, "autograde/platform_grader.py")
    monkeypatch.setitem(qa.main.__globals__, "R1047_GRADER", hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setitem(qa.main.__globals__, "R1047_PORTAL", hashlib.sha256(student.read_bytes()).hexdigest())
    monkeypatch.setitem(qa.main.__globals__, "verified_copy", lambda *args: previous)
    classroom.lines.extend(qa.SWITCH.values())
    return SimpleNamespace(source=source, student=student, wheel=wheel, run=lambda digest=qa.R1046_KIT:
                           classroom.run("--previous", str(previous), "--previous-sha256", digest))


@pytest.mark.parametrize("case", (None, "wrong-pair", "reversed", "repeated", "partial", *qa.GRADING_BUDGET))
def test_budget_checks_require_both_verified_archives_and_all_milestones(classroom, grade_transition, case):
    assert qa.R1047_KIT == "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d"
    assert qa.R1048_KIT == "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895"
    if case != "wrong-pair":
        sys.argv[sys.argv.index("--sha256") + 1] = qa.R1048_KIT
    rows = [v for k, v in qa.GRADING_BUDGET.items() if k != case]
    if case == "reversed":
        rows.reverse()
    if case == "repeated":
        rows.append(rows[0])
    if case == "partial":
        rows[3] += " skipped"
    classroom.lines.extend(rows)
    report = grade_transition.run(qa.R1047_KIT)
    assert report["passed"] is (case is None)
    fresh, upgrade = report["runs"]
    assert fresh["passed"] and not (fresh["checks"].keys() & qa.GRADING_BUDGET.keys())
    if case == "wrong-pair":
        assert report["failed_stage"] == "input"
    else:
        assert upgrade["scenario"] == "upgrade"
        assert all(upgrade["checks"][k] for k in qa.GRADING_BUDGET) is (case is None)
        if case is not None:
            assert report["failed_stage"] == "evidence"


@pytest.mark.parametrize("case", (None, "transition", "upgrade", "rollback", "suffix", "duplicate", "reversed"))
def test_grade_continuity_markers_required_once_in_order_only_in_upgrade(classroom, grade_transition, case):
    assert qa.R1046_KIT == "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f"
    markers = {"transition": "Reviewed transition verified · grade-continuity-r10.46-r10.47",
               "upgrade": "Grade continuity verified · upgrade", "rollback": "Grade continuity verified · rollback"}
    if case == "suffix":
        markers["upgrade"] += " skipped"
    rows = [line for key, line in markers.items() if key != case]
    if case == "duplicate":
        rows.append(rows[-1])
    if case == "reversed":
        rows.reverse()
    classroom.lines.extend(rows)
    report = grade_transition.run()
    assert report["passed"] is (case is None)
    fresh, switch = report["runs"]
    assert fresh["passed"] and not any(k.startswith("grade_continuity_") for k in fresh["checks"])
    assert switch["scenario"] == "upgrade"
    checks = {key: switch["checks"]["grade_continuity_" + key] for key in markers}
    if case is None:
        assert all(checks.values())
    else:
        assert report["failed_stage"] == "evidence" and not all(checks.values())
        if case in markers:
            assert not checks[case]


@pytest.mark.parametrize("change", ("ui", "source", "wheel", "missing", "multiple", "invalid", "no_sources"))
def test_grade_continuity_rejects_mixed_candidate_even_with_all_markers(classroom, grade_transition, change):
    files = grade_transition
    if change == "ui":
        files.student.write_bytes(b"previous portal")
    elif change == "source":
        files.source.write_bytes(b"previous grader")
    elif change == "wheel":
        with zipfile.ZipFile(files.wheel, "w") as package:
            package.writestr("autograde/platform_grader.py", b"X" * files.source.stat().st_size)
    elif change == "multiple":
        (files.wheel.parent / "old.whl").write_bytes(files.wheel.read_bytes())
    elif change == "invalid":
        files.wheel.write_bytes(b"truncated")
    elif change == "no_sources":
        files.student.unlink()
        files.source.unlink()
    else:
        files.wheel.unlink()
    classroom.lines.extend(qa.GRADE_CONTINUITY.values())
    report = files.run()
    assert not report["passed"] and report["failed_stage"] == "input"
    assert report["runs"][0]["passed"] and not report["runs"][1]["passed"]


@pytest.mark.parametrize("prior", (True, False))
def test_grade_continuity_not_recorded_for_unrelated_pair(grade_transition, prior):
    if prior:
        grade_transition.student.write_bytes(b"earlier portal")
        grade_transition.source.write_bytes(b"earlier grader")
        with zipfile.ZipFile(grade_transition.wheel, "w") as package:
            package.write(grade_transition.source, "autograde/platform_grader.py")
    report = grade_transition.run(qa.R1046_KIT if prior else "2" * 64)
    assert report["passed"]
    assert all(qa.GRADE_CONTINUITY.keys().isdisjoint(run["checks"]) for run in report["runs"])


@pytest.mark.parametrize("omit", (None, "term_schedule_transition", "term_upgrade", "term_rollback",
                                  "term_schedule_upgrade", "term_schedule_rollback", "interrupted"))
def test_term_schedule_requires_both_dates_and_original_archives_across_switch(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in (qa.TERM_IMPORT, "src/autograde/instructor_student_preview.py",
                     "src/autograde/operations_public.py", "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    (root / qa.TERM_IMPORT).write_bytes(qa.TERM_SCHEDULE)
    markers = dict(qa.SWITCH,
                   term_schedule_transition="Reviewed transition verified · term-schedule-r10.43-r10.44",
                   term_schedule_upgrade="Term schedule verified · upgrade two KST windows and changed replay rejected",
                   term_schedule_rollback="Term schedule verified · rollback two KST windows and receipt retained")
    classroom.lines.extend(["Term import started · fresh",
                            "Term import verified · fresh two private drafts, eight ZIPs and student denial"])
    for step in ("upgrade", "rollback"):
        markers["term_" + step] = f"Term import verified · {step} two private drafts, eight ZIPs and student denial"
    classroom.lines.extend(line for key, line in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit == "interrupted":
        classroom.lines.remove(markers["term_schedule_rollback"])
        classroom.lines.remove(markers["term_rollback"])
        classroom.lines.extend(["Term import started · rollback", "Term schedule started · rollback"])
        classroom.exit = 1
        with pytest.raises(qa.Failure, match="term_schedule"):
            qa.run_tests(*call)
    elif omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert not result["checks"][omit]
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
        assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("label,stage", [("Table draft", "table"), ("Syntax lesson", "syntax"),
                                         ("Semester verification", "semester_exports")])
def test_old_installation_failure_before_backup_reports_the_interrupted_lesson(classroom, tmp_path, label, stage):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    classroom.exit = 1
    classroom.lines = [f"{label} started · fresh"]
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    with pytest.raises(qa.Failure, match=stage):
        qa.run_tests(root, tmp_path / "python", args, tmp_path / "archive", previous, {}, {})


@pytest.mark.parametrize("omit", (None, "term_transition", "term_upgrade", "term_rollback", "interrupted"))
def test_import_upgrade_requires_rollback_and_distinguishes_prior_cafe_check(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    (root / qa.CAFE_BANK).parent.mkdir(parents=True)
    (root / qa.TERM_IMPORT).touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in (qa.CAFE_BANK, "src/autograde/instructor_student_preview.py",
                     "src/autograde/operations_public.py", "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH, term_transition="Reviewed transition verified · python-term-import-r10.42-r10.43")
    classroom.lines.extend(["Cafe review started · fresh",
        "Cafe review verified · fresh private preview, four ZIPs, selected comparison and student denial"])
    for step in ("upgrade", "rollback"):
        markers["term_" + step] = f"Term import verified · {step} two private drafts, eight ZIPs and student denial"
    classroom.lines.extend(line for key, line in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit == "interrupted":
        classroom.lines.remove(markers["term_rollback"])
        classroom.lines.append("Term import started · rollback")
        classroom.exit = 1
        with pytest.raises(qa.Failure, match="term_import"):
            qa.run_tests(*call)
    elif omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert not result["checks"][omit]
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
        assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", (None, "cafe_transition", "cafe_upgrade", "cafe_rollback",
                                  "schedule_fresh", "schedule_upgrade", "schedule_rollback", "schedule_test"))
def test_cafe_rehearsal_requires_the_new_draft_and_previous_schedule(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    bank = root / qa.CAFE_BANK
    bank.parent.mkdir(parents=True)
    bank.touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH, cafe_transition="Reviewed transition verified · cafe-review-r10.41-r10.42")
    for phase in ("fresh", "upgrade", "rollback"):
        markers["schedule_" + phase] = f"Private semester · {phase} two dates, drafts and selected validation verified"
        if phase != "fresh":
            markers["cafe_" + phase] = (
                f"Cafe review verified · {phase} private preview, four ZIPs, selected comparison and student denial")
    classroom.lines.extend(value for key, value in markers.items() if key != omit)
    if omit != "schedule_test":
        classroom.junit["name"] = qa.SCHEDULE_TEST
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256=qa.R1041_KIT, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        if omit != "schedule_test":
            assert not result["checks"][omit]
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert "tests/isolated/test_institution_semester_upgrade.py::test_semester_schedule_round_trip" in classroom.command
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", (None, "table_authoring", "table_transition", "table_revert"))
def test_rollback_needs_evidence_of_checked_table_in_both_versions(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    (root / qa.TABLE_MODULE).touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH,
        table_authoring="Table draft verified · upgrade two tests, private grader and student preview",
        table_transition="Reviewed transition verified · python-table-r10.8-r10.10",
        table_revert="Table rollback verified · draft, preview and private grading files preserved")
    classroom.lines.append("Table draft verified · fresh two tests, private grader and student preview")
    classroom.lines.extend(value for key, value in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", (None, "precheck_lesson", "precheck_transition", "precheck_revert"))
def test_syntax_lesson_switch_requires_the_new_submission_after_rollback(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    module = root / qa.TEACHING_MODULE
    module.write_bytes(b"def render_lesson(): pass")
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py", qa.TEACHING_MODULE):
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    module.write_bytes(qa.PRECHECK_MARKER)
    markers = dict(qa.SWITCH,
        teaching="HTTPS classroom · instructor example, hidden tests and student denial verified",
        precheck_lesson="Syntax lesson verified · upgrade zero score, four examples and student denial",
        precheck_transition="Reviewed transition verified · python-precheck-r10.4-r10.8",
        precheck_revert="Syntax lesson rollback verified · old view, original file and zero score")
    classroom.lines.append("Syntax lesson verified · fresh zero score, four examples and student denial")
    classroom.lines.extend(value for key, value in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("observed", (True, False))
def test_fresh_classroom_needs_executed_direct_claim_check(classroom, tmp_path, observed):
    root = tmp_path / "kit/source"
    (root / "src/autograde/instructor_teaching.py").touch()
    (root / "config").mkdir()
    template = Path("config/nginx-autograde-portal.conf.example")
    (root / template).write_bytes((ROOT / template).read_bytes())
    classroom.lines.append("HTTPS classroom · instructor example, hidden tests and student denial verified")
    if observed:
        classroom.lines.append("HTTPS classroom · direct claim route and login limits verified")
    classroom.lines.append("CLASS_METRICS " + json.dumps(capacity(60)))
    report = classroom.run("--class-size", "60")
    assert report["passed"] is observed
    checks = report["runs"][0]["checks"]
    assert checks["direct_claim_route"] is observed and "teaching_continuity" not in checks
    if observed:
        assert len(checks) == 19 and checks["capacity"] is True


@pytest.mark.parametrize("observed", [True, False])
@pytest.mark.parametrize("n", [None, 40])
def test_practice_install_needs_its_own_evidence_before_accepting_capacity(classroom, tmp_path, observed, n):
    root = tmp_path / "kit/source"
    for name in ("instructor_teaching.py", "instructor_check_feedback.py"):
        (root / "src/autograde" / name).touch()
    (root / "config").mkdir()
    template = Path("config/nginx-autograde-portal.conf.example")
    (root / template).write_bytes((ROOT / template).read_bytes())
    classroom.lines.extend(("HTTPS classroom · instructor example, hidden tests and student denial verified",
                            "HTTPS classroom · direct claim route and login limits verified"))
    if observed:
        classroom.lines.append("HTTPS classroom · pre-submission practice, hidden tests and student denial verified")
    if n:
        classroom.lines.append("CLASS_METRICS " + json.dumps(capacity(n)))
    report = classroom.run(*(["--class-size", str(n)] if n else []))
    assert report["passed"] is observed
    record, = report["runs"]
    checks = record["checks"]
    assert checks["practice"] is observed and checks["teaching"] and checks["direct_claim_route"]
    assert "practice_transition" not in checks and "practice_revert" not in checks
    assert ("capacity" in record) == (observed and bool(n))


@pytest.mark.parametrize("observed", [True, False])
def test_queue_install_needs_its_own_receipt_and_publication_evidence(classroom, tmp_path, observed):
    root = tmp_path / "kit/source"
    (root / qa.PROGRESS_MODULE).write_text("progress_only")
    phase = "fresh" if observed else "upgrade"
    classroom.lines.append(f"Grading progress verified · {phase} receipt, publication, student denial and portal assets")
    report = classroom.run()
    assert report["passed"] is observed
    assert report["runs"][0]["checks"]["grading_progress"] is observed


@pytest.mark.parametrize(("has_catalog", "observed"), [(False, False), (True, False), (True, True)])
def test_workshop_catalog_fresh_install_needs_private_draft_evidence(classroom, tmp_path, has_catalog, observed):
    if has_catalog:
        catalog = tmp_path / "kit/source/src/autograde/workshops/python_lessons.json"
        catalog.parent.mkdir()
        catalog.write_text("[]")
    phase = "fresh" if observed else "upgrade"
    classroom.lines.append(f"Workshop catalog verified · {phase} private signal draft")
    report = classroom.run()
    assert report["passed"] is (observed or not has_catalog)
    checks = report["runs"][0]["checks"]
    assert checks.get("workshop_catalog") is (observed if has_catalog else None)
    assert "catalog_transition" not in checks and "catalog_revert" not in checks


@pytest.mark.parametrize("phase", ["fresh", "upgrade"])
def test_installed_receipt_feedback_requires_fresh_evidence(classroom, tmp_path, phase):
    (tmp_path / "kit/source" / qa.RECEIPT_FEEDBACK).touch()
    classroom.lines.append(f"Receipt feedback verified · {phase} selected scores, hints, private cases and student denial")
    report = classroom.run()
    assert report["passed"] is (phase == "fresh")
    assert report["runs"][0]["checks"]["receipt_feedback"] is (phase == "fresh")


@pytest.mark.parametrize("count,size", [(2, None), (3, None), (2, 20), (4, 20)])
def test_student_attempts_need_fresh_html_and_api_after_logout(classroom, tmp_path, count, size):
    (tmp_path / "kit/source" / qa.STUDENT_ATTEMPTS).touch()
    classroom.lines.extend([
        f"HTTPS classroom · {count} student attempts verified after IDE logout · HTML and API",
        "HTTPS classroom · 2 student attempts verified after IDE logout · prior API without new HTML",
    ])
    if size:
        classroom.lines.append("CLASS_METRICS " + json.dumps(capacity(size)))
    report = classroom.run(*(["--class-size", str(size)] if size else []))
    assert report["passed"] is (count == 2)
    checks = report["runs"][0]["checks"]
    assert checks["student_attempts"] is (count == 2)
    assert "student_attempts_transition" not in checks and "rollback_plan" not in checks


def test_new_kit_requires_web_grading_evidence_even_without_a_browser(classroom, tmp_path):
    root = tmp_path / "kit/source"
    (root / qa.WEB_SUBMISSION).touch()
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", None, {}, result)
    with pytest.raises(qa.Failure, match="evidence"):
        qa.run_tests(*call)
    assert not result["checks"]["web_submission"]
    classroom.lines.append("Web submission verified · fresh, replay, withdrawal and IDE result")
    qa.run_tests(*call)
    assert result["checks"]["web_submission"]
    frame = root / qa.BROWSER_PRACTICE
    frame.parent.mkdir(parents=True, exist_ok=True)
    frame.touch()
    with pytest.raises(qa.Failure, match="evidence"):
        qa.run_tests(*call)
    assert not result["checks"]["browser_practice"]
    classroom.lines.append("Browser practice verified · fresh portal, isolated frame and script digest")
    qa.run_tests(*call)
    assert result["checks"]["browser_practice"]


def test_handover_source_requires_two_attempts_only_when_supported(tmp_path, monkeypatch):
    root = tmp_path / "kit/source"
    (root / qa.STUDENT_ATTEMPTS).parent.mkdir(parents=True)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, role="source", site=tmp_path / "new",
                           handover=tmp_path / "secret")
    status = dict(role="source", synthetic=True, stopped=True, latest=True, sha256=args.sha256)
    lines = ["Readiness verified on 8 internal and 8 loopback TLS routes", *qa.PREVIEW.values(),
             qa.COMMON["scores"], qa.COMMON["mfa"], "Source stopped, synthetic backup and closure history ready"]

    def pretend(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=("\n".join(lines + [json.dumps(status)])).encode())

    monkeypatch.setattr(qa.subprocess, "run", pretend)
    call = (root, tmp_path / "python", args, tmp_path / "archive", None, {}, {})
    qa.run_tests(*call)
    (root / qa.STUDENT_ATTEMPTS).touch()
    with pytest.raises(qa.Failure, match="evidence"):
        qa.run_tests(*call)
    lines.append("HTTPS classroom · 2 student attempts verified after IDE logout · HTML and API")
    qa.run_tests(*call)


@pytest.mark.parametrize("prior_attempts,plan,omit", [
    *[(False, True, key) for key in (None, "student_attempts", "student_attempts_transition",
                                     "student_attempts_revert", "catalog_rollback", "rollback_plan")],
    *[(True, True, key) for key in (None, "student_attempts_rollback", "catalog_rollback", "rollback_plan")],
    (False, False, None), (False, False, "student_attempts_revert"), (True, False, None),
])
def test_switch_requires_receipt_history_matching_each_release_and_retained_catalog(
        classroom, tmp_path, prior_attempts, plan, omit):
    root = tmp_path / "kit/source"
    deploy = root / "scripts/deploy"
    deploy.mkdir(parents=True)
    (deploy / "upgrade_release.py").touch()
    (deploy / "deploy.py").write_text("rollback-plan" if plan else "rollback")
    (root / qa.STUDENT_ATTEMPTS).touch()
    (root / qa.WORKSHOP_CATALOG).parent.mkdir()
    previous = tmp_path / "prior.tar.gz"
    names = ["src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
             "src/autograde/operations_cli.py", qa.WORKSHOP_CATALOG]
    if prior_attempts:
        names.append(qa.STUDENT_ATTEMPTS)
    with tarfile.open(previous, "w:gz") as archive:
        for name in names:
            (root / name).touch()
            archive.add(root / name, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH,
        student_attempts="HTTPS classroom · 3 student attempts verified after IDE logout · HTML and API",
        workshop_catalog="Workshop catalog verified · upgrade private signal draft",
        catalog_rollback="Workshop catalog rollback verified · private signal draft and files preserved")
    if plan:
        markers["rollback_plan"] = "Read-only rollback plan verified · saved release and backup requirement"
    rollback = "HTTPS classroom · 4 student attempts verified after IDE logout · "
    # Neither the fresh scenario nor the opposite rollback mode can fill in missing evidence.
    classroom.lines.append("HTTPS classroom · 2 student attempts verified after IDE logout · HTML and API")
    if prior_attempts:
        markers["student_attempts_rollback"] = rollback + "HTML and API"
        classroom.lines.append(rollback + "prior API without new HTML")
    else:
        markers["student_attempts_transition"] = "Reviewed transition verified · student-feedback-r10.23-r10.27"
        markers["student_attempts_revert"] = rollback + "prior API without new HTML"
        classroom.lines.append(rollback + "HTML and API")
    classroom.lines.extend(value for key, value in markers.items() if key != omit)
    result = {}
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize(("prior_catalog", "prior_feedback", "omit"), [
    *[(False, None, key) for key in (None, "workshop_catalog", "catalog_transition", "catalog_revert")],
    (True, None, None), (True, None, "workshop_catalog"),
    *[(True, False, key) for key in (None, "receipt_feedback", "feedback_transition", "feedback_revert")],
    (True, True, None), (True, True, "feedback_rollback"),
])
def test_upgrade_requires_private_draft_and_receipt_viewer_evidence_on_both_releases(
        classroom, tmp_path, prior_catalog, prior_feedback, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    catalog = root / "src/autograde/workshops/python_lessons.json"
    catalog.parent.mkdir()
    catalog.write_text("[]")
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            path = root / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/" + name)
        if prior_catalog:
            archive.add(catalog, arcname=qa.ROOT + "/source/" + catalog.relative_to(root).as_posix())
        if prior_feedback is not None:
            (root / qa.RECEIPT_FEEDBACK).touch()
            if prior_feedback:
                archive.add(root / qa.RECEIPT_FEEDBACK, arcname=qa.ROOT + "/source/" + qa.RECEIPT_FEEDBACK)
    markers = {**qa.SWITCH, "workshop_catalog": "Workshop catalog verified · upgrade private signal draft"}
    if prior_feedback is not None:
        template = "Receipt feedback verified · {} selected scores, hints, private cases and student denial"
        classroom.lines.append(template.format("fresh"))
        markers["receipt_feedback"] = template.format("upgrade")
        if prior_feedback:
            markers["feedback_rollback"] = template.format("rollback")
        else:
            markers["feedback_transition"] = "Reviewed transition verified · receipt-feedback-r9.3-r9.5"
            markers["feedback_revert"] = (
                "Receipt feedback rollback verified · prior viewer, original scores and sources, student denied")
    if not prior_catalog:
        markers["catalog_transition"] = "Reviewed transition verified · workshop-catalog-r9.2-r9.3"
        markers["catalog_revert"] = "Workshop catalog rollback verified · private signal draft and files preserved"
    classroom.lines.append("Workshop catalog verified · fresh private signal draft")
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    result = {}
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("observed", [False, True])
def test_results_screen_needs_admin_form_and_navigation_evidence(classroom, tmp_path, observed):
    (tmp_path / "kit/source" / qa.RESULTS_SETTINGS).touch()
    if observed:
        classroom.lines.append(
            "HTTPS classroom · admin settings switched scoped Next.js results on, off and on with navigation verified")
    report = classroom.run()
    assert report["passed"] is observed
    assert report["runs"][0]["checks"]["web_results_scope"] is observed


@pytest.mark.parametrize("phase", ["fresh", "upgrade", "rollback"])
def test_portal_practice_fresh_needs_its_own_student_zip_evidence(classroom, tmp_path, phase):
    (tmp_path / "kit/source" / qa.PORTAL_PRACTICE).touch()
    classroom.lines.append(f"Portal practice verified · {phase} grant, public ZIP, unchanged grades and withdrawal")
    report = classroom.run()
    assert report["passed"] is (phase == "fresh")
    assert report["runs"][0]["checks"]["portal_practice"] is (phase == "fresh")


@pytest.mark.parametrize("supported,omit", [
    (False, None), (False, "portal_practice"), (False, "portal_practice_transition"),
    (False, "portal_practice_revert"), (True, None), (True, "portal_practice_rollback"),
])
def test_portal_practice_upgrade_requires_grade_safe_grant_and_matching_rollback(classroom, tmp_path, supported, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    (root / qa.PORTAL_PRACTICE).touch()
    (root / qa.RESULTS_SETTINGS).touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        names = ["src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                 "src/autograde/operations_cli.py", qa.RESULTS_SETTINGS]
        if supported:
            names.append(qa.PORTAL_PRACTICE)
        for name in names:
            path = root / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH, portal_practice=(
        "Portal practice verified · upgrade grant, public ZIP, unchanged grades and withdrawal"))
    if supported:
        markers["portal_practice_rollback"] = (
            "Portal practice verified · rollback grant, public ZIP, unchanged grades and withdrawal")
    else:
        markers["portal_practice_transition"] = "Reviewed transition verified · python-portal-practice-r9.8-r10.4"
        markers["portal_practice_revert"] = (
            "Portal practice rollback verified · prior portal and denied student ZIP despite prior grant")
    classroom.lines.append("Portal practice verified · fresh grant, public ZIP, unchanged grades and withdrawal")
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", [None, "scope_transition", "scope_revert"])
def test_results_screen_upgrade_needs_exact_transition_and_rollback(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    (root / qa.RESULTS_SETTINGS).touch()
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py"):
            path = root / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/" + name)
    markers = dict(qa.SWITCH,
                   scope_transition="Reviewed transition verified · results-scope-r9.6-r9.8",
                   scope_revert="HTTPS classroom · settings rollout and rollback preserved scoped results navigation")
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", [None, "recipe_transition", "recipe_guard", "recipe_revert"])
def test_recipe_upgrade_needs_guard_and_legacy_rollback_evidence(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    previous = tmp_path / "prior.tar.gz"
    driver = root / qa.GRADING_DRIVER
    driver.write_text("legacy")
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py", qa.GRADING_DRIVER):
            path = root / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/" + name)
    driver.write_text("python_first")
    markers = dict(qa.SWITCH,
                   recipe_transition="Reviewed transition verified · python-first-case-r9.5-r9.6",
                   recipe_guard="Newer grading recipe blocked rollback before switching",
                   recipe_revert="Legacy grading recipe verified across upgrade and rollback")
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    result = {}
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize(("prior_progress", "omit"), [
    *[(False, key) for key in (None, "grading_progress", "progress_transition", "progress_revert")],
    (True, None), (True, "progress_rollback"),
])
def test_queue_upgrade_requires_post_switch_and_matching_rollback_evidence(
        classroom, tmp_path, prior_progress, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").touch()
    previous = tmp_path / "prior.tar.gz"
    query = root / qa.PROGRESS_MODULE
    query.write_text("progress_only" if prior_progress else "legacy")
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("src/autograde/instructor_student_preview.py", "src/autograde/operations_public.py",
                     "src/autograde/operations_cli.py", qa.PROGRESS_MODULE):
            path = root / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/" + name)
    query.write_text("progress_only")
    markers = {**qa.SWITCH, "grading_progress":
               "Grading progress verified · upgrade receipt, publication, student denial and portal assets"}
    if prior_progress:
        markers["progress_rollback"] = (
            "Grading progress verified · rollback receipt, publication, student denial and portal assets")
    else:
        markers.update(progress_transition="Reviewed transition verified · grading-progress-r9.1-r9.2",
                       progress_revert="Grading progress rollback verified · old table, query rejection and portal assets")
    classroom.lines.append("Grading progress verified · fresh receipt, publication, student denial and portal assets")
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    result = {}
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize(("same_practice", "comparison", "omit"), [
    *[(False, None, omit) for omit in (None, "practice", "practice_transition", "practice_revert",
                                       "teaching", "rollback")],
    (True, None, None), (True, None, "practice"),
    *[(True, "added", omit) for omit in (None, "case_resolved", "case_regressed", "case_transition", "case_revert")],
    (True, "both", None), (True, "both", "case_repeated"),
])
def test_practice_upgrade_needs_reversible_check_results(classroom, tmp_path, same_practice, comparison, omit):
    root = tmp_path / "kit/source"
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").write_text("def _verify_installed_package(")
    (root / "config").mkdir()
    template = Path("config/nginx-autograde-portal.conf.example")
    (root / template).write_bytes((ROOT / template).read_bytes())
    previous = tmp_path / "prior.tar.gz"
    practice = root / "src/autograde/instructor_check_feedback.py"
    practice.write_text("def score_breakdown(): pass")
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("instructor_student_preview.py", "operations_public.py", "instructor_teaching.py",
                     "operations_cli.py"):
            path = root / "src/autograde" / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/src/autograde/" + name)
        archive.add(root / template, arcname=qa.ROOT + "/source/" + template.as_posix())
        if same_practice:
            archive.add(practice, arcname=qa.ROOT + "/source/src/autograde/instructor_check_feedback.py")
        if comparison:
            module = root / qa.COMPARISON_MODULE
            implementation = b"def _comparison(): pass"
            module.write_bytes(implementation if comparison == "both" else b"# previous release")
            archive.add(module, arcname=qa.ROOT + "/source/" + qa.COMPARISON_MODULE)
            module.write_bytes(implementation)
    markers = {
        **qa.SWITCH,
        "damage": "Missing installed lesson blocked planning and upgrade before switching",
        "teaching": "HTTPS classroom · instructor example, hidden tests and student denial verified",
        "practice": "HTTPS classroom · pre-submission practice, hidden tests and student denial verified",
    }
    if not same_practice:
        markers.update(
            practice_transition="Reviewed transition verified · instructor-practice-r8.9-r9.0",
            practice_revert="HTTPS classroom · prior version restored without practice and newer check record preserved",
        )
    if comparison:
        markers.update(
            case_resolved="Adjacent results verified · resolved and latest code, student denied",
            case_regressed="Adjacent results verified · regressed and latest code, student denied",
        )
        if comparison == "added":
            markers.update(
                case_transition="Reviewed transition verified · case-comparison-r9.0-r9.1",
                case_revert="Adjacent results rollback verified · old filter preserved and new filter rejected",
            )
        else:
            markers["case_repeated"] = "Adjacent results verified · repeated and latest code, student denied"
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    result = {}
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("omit", (None, "classroom_start_transition", "teaching_continuity"))
def test_classroom_start_requires_transition_and_rollback_with_old_proxy(classroom, tmp_path, omit):
    root = tmp_path / "kit/source"
    (root / "src/autograde/instructor_teaching.py").touch()
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/upgrade_release.py").write_text("def _verify_installed_package(")
    (root / "config").mkdir()
    template = Path("config/nginx-autograde-portal.conf.example")
    (root / template).write_bytes((ROOT / template).read_bytes())
    previous = tmp_path / "prior.tar.gz"
    with tarfile.open(previous, "w:gz") as archive:
        for name in ("instructor_student_preview.py", "operations_public.py", "instructor_teaching.py",
                     "operations_cli.py"):
            path = root / "src/autograde" / name
            path.touch()
            archive.add(path, arcname=qa.ROOT + "/source/src/autograde/" + name)
        previous_template = b"zone=portal_course:2m rate=10r/s;"
        info = tarfile.TarInfo(qa.ROOT + "/source/" + template.as_posix())
        info.size = len(previous_template)
        archive.addfile(info, io.BytesIO(previous_template))
    markers = {
        **qa.SWITCH,
        "damage": "Missing installed lesson blocked planning and upgrade before switching",
        "teaching": "HTTPS classroom · instructor example, hidden tests and student denial verified",
        "classroom_start_transition": "Reviewed transition verified · classroom-start-r8.6-r8.9",
        "teaching_continuity": "HTTPS classroom · projection and student retry assets verified across upgrade and rollback",
    }
    classroom.lines.extend(msg for key, msg in markers.items() if key != omit)
    result = {}
    args = SimpleNamespace(image=IMAGE, sha256="1" * 64, previous_sha256="2" * 64, role=None)
    call = (root, tmp_path / "python", args, tmp_path / "archive", previous, {}, result)
    if omit:
        with pytest.raises(qa.Failure, match="evidence"):
            qa.run_tests(*call)
        assert result["checks"][omit] is False
    else:
        qa.run_tests(*call)
        assert all(result["checks"].values())
    assert set(result["checks"]) == {*qa.COMMON, *markers, "tls_cli"}


@pytest.mark.parametrize("change", [
    {"students": 22}, {"students": 21.0}, {"workers": 1}, {"submissions": 43}, {"replays": 8},
    {"improved": 10}, {"regressed": 11}, {"verified_exports": 1}, {"portal_results": 21},
    {"previous_verified": 20}, {"verified_logouts": 20}, {"student_id": "private"},
    {"setup_seconds": {"p95": True, "max": 1}}, {"first_receipt_seconds": {"p95": -1, "max": 1}},
    {"first_result_seconds": {"p95": 2, "max": 1}}, {"final_receipt_seconds": {"p95": .1}},
    {"final_result_seconds": {"p95": 1, "max": float("inf")}},
    {"final_result_seconds": {"p95": float("nan"), "max": 1}},
    {"setup_seconds": {"p95": 1, "max": 1, "student": "private"}},
    {"retries": {}}, *({"retries": {**capacity()["retries"], **item}} for item in (
        {"result": -1}, {"web_429": 2101}, {"catalog": True}, {"api_busy": 1.5}, {"path": "private"})),
])
def test_capacity_invalid_aggregates_cannot_enter_the_report(change):
    with pytest.raises(qa.Failure, match="capacity_evidence"):
        qa.validate_capacity({**capacity(), **change}, 21)


@pytest.mark.parametrize("case", [
    "absent", "prefixed", "malformed", "repeated", "duplicate_key", "extra", "skipped", "missing_check",
])
def test_capacity_requires_full_junit_normal_checks_and_single_metrics_marker(classroom, case, capsys):
    marker = "CLASS_METRICS " + json.dumps(capacity())
    if case == "skipped":
        classroom.junit["skipped"] = "1"
    elif case == "missing_check":
        classroom.lines.remove(qa.COMMON["scores"])
    classroom.lines.extend({
        "absent": [], "prefixed": [" " + marker], "malformed": ["CLASS_METRICS {private"],
        "repeated": [marker, marker], "extra": [marker[:-1] + ', "private": true}'],
        "duplicate_key": [marker.replace('"max": 1', '"max": 5, "max": 1')],
    }.get(case, [marker]))
    result = classroom.run("--class-size", "21")
    assert not result["passed"] and result["failed_stage"].endswith("evidence")
    assert "capacity" not in result["runs"][0]
    out = capsys.readouterr()
    assert "private" not in out.out + out.err


@pytest.mark.parametrize("stage", ["enroll", "login", "first", "final", "export", "logout"])
@pytest.mark.parametrize("timeout", [False, True])
def test_capacity_reports_only_recognized_failure_stages(classroom, stage, timeout, capsys):
    classroom.lines += ["CLASS_STAGE enroll", "CLASS_STAGE " + stage, "CLASS_STAGE private"]
    classroom.exit, classroom.timeout = 1, timeout
    result = classroom.run("--class-size", "20")
    assert not result["passed"] and result["failed_stage"] == "capacity_" + stage
    assert result["guidance"] == qa.CLASS_STAGES[stage]
    assert "capacity" not in result["runs"][0]
    out = capsys.readouterr()
    assert result["guidance"] in out.out and "private" not in out.out + out.err


def test_capacity_does_not_mask_later_backup_failure(classroom):
    classroom.lines.remove(qa.COMMON["backup"])
    classroom.lines.extend(["CLASS_STAGE logout", "CLASS_METRICS " + json.dumps(capacity())])
    classroom.exit = 1
    result = classroom.run("--class-size", "21")
    assert result["failed_stage"] == "backup" and "capacity" not in result["runs"][0]


@pytest.mark.parametrize("flags", [
    ("20", "--class-size", "20"), ("20", "--previous", "old", "--previous-sha256", "2" * 64),
    ("20", "--role", "source"), ("0",), ("61",),
])
def test_web_class_requires_separate_fresh_run(classroom, flags):
    with pytest.raises(SystemExit) as exc:
        classroom.run("--web-class-size", *flags)
    assert exc.value.code == 2 and classroom.command is None


@pytest.mark.parametrize("n", [20, 21, 60])
def test_web_class_evidence_is_distinct_from_ide(classroom, capsys, n):
    data = web_capacity(n)
    classroom.lines.append("WEB_CLASS_METRICS " + json.dumps(data))
    result = classroom.run("--web-class-size", str(n))
    record, = result["runs"]
    assert result["passed"] and not result["production_approved"]
    assert "capacity" not in record and record["web_capacity"] == data
    assert record["checks"]["web_capacity"] and all(record["checks"].values())
    assert "--institution-web-class-size" in classroom.command
    assert "--institution-class-size" not in classroom.command
    out = capsys.readouterr().out
    assert "IDE 수령 0건" in out and "제출 요청부터 점수 확인까지" in out


@pytest.mark.parametrize("case", ["ok", "missing", "duplicate", "stale", "owner", "count",
                                  "unexpected", "bool", "delay", "nonfinite", "oversize"])
def test_current_install_requires_one_complete_private_restore_wave(classroom, tmp_path, case, capsys):
    (tmp_path / "kit/source" / qa.WEB_SUBMISSION).write_text("def restore(): pass")
    classroom.lines.append("Web submission verified · fresh, replay, withdrawal and IDE result")
    data = dict(verified_latest=20, stale_denied=1, other_student_denied=1,
                restore_seconds=dict(p95=.20, max=.25))
    data.update({"stale": dict(stale_denied=0), "owner": dict(other_student_denied=0),
                 "count": dict(verified_latest=19), "unexpected": dict(answer="private"),
                 "bool": dict(stale_denied=True), "delay": dict(restore_seconds=dict(p95=2, max=1)),
                 "nonfinite": dict(restore_seconds=dict(p95=1, max=float("inf")))}.get(case, {}))
    marker = "WEB_RESTORE_METRICS " + json.dumps(data) + (" " * 512 if case == "oversize" else "")
    classroom.lines.extend([marker] * {"missing": 0, "duplicate": 2}.get(case, 1))
    classroom.lines.append("WEB_CLASS_METRICS " + json.dumps(web_capacity(20)))
    result = classroom.run("--web-class-size", "20")
    out = capsys.readouterr().out
    if case == "ok":
        assert result["passed"] and result["runs"][0]["web_capacity"]["restore"] == data
        assert "최신 제출본 20건 복원" in out
    else:
        assert not result["passed"] and result["failed_stage"] == "web_capacity_restore"
        assert "private" not in out and "web_capacity" not in result["runs"][0]


@pytest.mark.parametrize("change", [
    {"practice_downloads": 20}, {"ide_claims": False}, {"ide_claims": 1}, {"web_submissions": 21},
    {"cross_student_denials": 0}, {"first_visible_seconds": {"max": 1, "p95": 3}},
    {"retries": {"web_429": 0, "web_busy": 1, "private": 1}}, {"student": "private"},
])
def test_web_class_rejects_incomplete_or_personal_evidence(classroom, change):
    classroom.lines.append("WEB_CLASS_METRICS " + json.dumps({**web_capacity(), **change}))
    result = classroom.run("--web-class-size", "21")
    assert not result["passed"] and result["failed_stage"] == "capacity_evidence"
    assert "web_capacity" not in result["runs"][0]


def test_ide_evidence_cannot_qualify_a_web_class(classroom):
    classroom.lines.append("CLASS_METRICS " + json.dumps(capacity()))
    assert classroom.run("--web-class-size", "21")["failed_stage"] == "capacity_evidence"


@pytest.mark.parametrize("stage", qa.WEB_CLASS_STAGES)
def test_web_class_failure_points_to_the_correct_stage(classroom, stage):
    classroom.lines.extend(["WEB_CLASS_STAGE " + stage, "CLASS_STAGE login", "WEB_CLASS_STAGE private"])
    classroom.exit = 1
    result = classroom.run("--web-class-size", "21")
    assert result["failed_stage"] == "web_capacity_" + stage
    assert result["guidance"] == qa.WEB_CLASS_STAGES[stage]


def test_web_retry_counts_by_stage_survive_the_cli(classroom, capsys):
    data = web_capacity(20)
    data["retries"]["web_429"] = 19
    stages = {name: dict(web_429=0, web_busy=0) for name in "login practice first final export logout".split()}
    stages["login"]["web_429"] = 19
    stages["final"]["web_busy"] = 1
    data["retry_stages"] = stages
    classroom.lines.append("WEB_CLASS_METRICS " + json.dumps(data))
    result = classroom.run("--web-class-size", "20")
    assert result["passed"] and result["runs"][0]["web_capacity"] == data
    output = capsys.readouterr().out
    assert "로그인·수업 열기 · 요청 제한(429) 19회" in output
    assert "재제출·점수 확인 · 요청 제한(429) 0회 · 제출 서버 지연 1회" in output


@pytest.mark.parametrize("previous,candidate", qa.CASE_UPDATES.items())
@pytest.mark.parametrize("fault", (None, "cross-edition", "wrong-order", "duplicate", "partial", *qa.CASE_REVIEW))
def test_case_upgrade_requires_both_drafts_and_revert(classroom, grade_transition, previous, candidate, fault):
    if fault == "cross-edition":
        candidate, = set(qa.CASE_UPDATES.values()) - {candidate}
    sys.argv[sys.argv.index("--sha256") + 1] = candidate
    evidence = [line for key, line in qa.CASE_REVIEW.items() if key != fault]
    if fault == "wrong-order":
        evidence.reverse()
    if fault == "duplicate":
        evidence.append(evidence[-1])
    if fault == "partial":
        evidence[-1] += " skipped"
    classroom.lines.extend(evidence)
    report = grade_transition.run(previous)
    fresh, upgrade = report["runs"]
    assert fresh["passed"] and qa.CASE_REVIEW.keys().isdisjoint(fresh["checks"])
    assert report["passed"] is (fault is None)
    if fault == "cross-edition":
        assert report["failed_stage"] == "input"
    else:
        assert all(upgrade["checks"][key] for key in qa.CASE_REVIEW) is (fault is None)
        if fault:
            assert report["failed_stage"] == "evidence"
