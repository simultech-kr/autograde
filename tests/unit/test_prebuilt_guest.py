"""Guest CLI boundary tests without starting a VM, installing, or accessing a classroom."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu host checks use POSIX tooling", allow_module_level=True)

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import prebuilt_guest as trial
finally:
    sys.path[:] = old


@pytest.fixture(params=["standard", "google"])
def guest(request):
    edition = request.param
    body = trial.original.common.boot_program(edition)
    body = trial.original.change(body, "aarch64", "x86_64")
    body = trial.original.change(body, "arm64", "amd64", 2)
    raw = trial.candidate(body, edition)
    code = trial.original.instrument({"boot_candidate.py": raw})["boot_candidate.py"]
    space = {"__name__": "synthetic_test"}
    exec(compile(code, "boot_candidate.py", "exec"), space)
    assert space["EDITION"] == edition
    return space


def response(guest, status="installed"):
    restore = status == "restore-pending"
    applied = status != "already-installed"
    return dict(ok=True, release=trial.RELEASE, edition=guest["EDITION"], arch="amd64",
                node="v26.15.1", npm="11.21.3", status=status, action="restore-setup" if restore else "install",
                payload_applied=applied, payload_sha256=trial.PAYLOADS[guest["EDITION"]] if applied else None,
                http=dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True)
                if applied else {}, temporary_removed=True, compiled_here=False, production_approved=False,
                service_started=False, grading_verified=False, **({"restored": False} if restore else {}))


def receipt(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False) + "\n").encode()


@pytest.mark.parametrize("status", ["installed", "already-installed", "restore-pending"])
def test_guest_checks_the_exact_invocation_and_completion(guest, status, tmp_path):
    temp = tmp_path / "scratch"
    temp.mkdir()
    report = tmp_path / "report"
    report.write_bytes(b"source")
    pin = sha256(report.read_bytes()).hexdigest()
    calls = []

    def invoke(args, *, deny):
        assert not deny
        calls.append(args)
        return receipt(response(guest, status))

    guest["command"] = invoke
    expected = ["/usr/bin/taskset", "-c", "0", sys.executable, "-ISB", guest["HOME"] / trial.NAME]
    if status == "restore-pending":
        guest["prebuilt"](status, temp, report, pin)
        expected += ["restore-setup", "--kit", guest["KIT"], "--source-report", report, "--source-sha256", pin]
    else:
        guest["prebuilt"](status, temp)
        expected += ["install", "--kit", guest["KIT"]]
    assert calls == [expected]


@pytest.mark.parametrize("change", [
    {"status": "already-installed"}, {"compiled_here": True}, {"payload_sha256": "0" * 64},
    {"payload_applied": 1}, {"http": {"health": True}}, {"temporary_removed": False},
    {"service_started": True}, {"grading_verified": True}, {"production_approved": True},
])
def test_guest_rejects_weakened_prebuilt_evidence(guest, tmp_path, change):
    guest["command"] = lambda *a, **kw: receipt({**response(guest), **change})
    with pytest.raises(AssertionError):
        guest["prebuilt"]("installed", tmp_path)


def test_restore_does_not_mean_restored_and_requires_correct_source_report(guest, tmp_path):
    report = tmp_path / "source"
    report.write_bytes(b"source")
    pin = sha256(report.read_bytes()).hexdigest()
    temp = tmp_path / "scratch"
    temp.mkdir()
    row = response(guest, "restore-pending")
    guest["command"] = lambda *a, **kw: receipt(row)
    with pytest.raises(AssertionError):
        guest["prebuilt"]("restore-pending", temp, report, "a" * 64)
    row["restored"] = True
    with pytest.raises(AssertionError):
        guest["prebuilt"]("restore-pending", temp, report, pin)


def test_existing_install_does_not_claim_web_replacement(guest, tmp_path):
    row = response(guest, "already-installed")
    row["payload_sha256"] = trial.PAYLOADS[guest["EDITION"]]
    guest["command"] = lambda *a, **kw: receipt(row)
    with pytest.raises(AssertionError):
        guest["prebuilt"]("already-installed", tmp_path)


def test_restore_negative_requires_denial_during_restore(guest, tmp_path):
    def reject(args, *, deny):
        assert deny
        return receipt(dict(ok=False, stage="restore", production_approved=False, message="확인하세요."))

    guest["command"] = reject
    guest["prebuilt"](None, tmp_path, guest["HOME"] / "source.json", "0" * 64, deny=True)
    (tmp_path / "residue").touch()
    with pytest.raises(AssertionError):
        guest["prebuilt"](None, tmp_path, guest["HOME"] / "source.json", "0" * 64, deny=True)
