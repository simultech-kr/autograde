"""Verify a lab diagnostic without a live origin, accounts or a classroom install."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
import zipfile

import pytest

from autograde import operations_public


ROOT = Path(__file__).resolve().parents[2]
BUILDER = ROOT / "scripts/build_public_check.py"
API = "https://campus.invalid:20000"


def test_seat_kit_keeps_private_material_out_and_never_overwrites(tmp_path):
    build = runpy.run_path(str(BUILDER))["build_kit"]
    first, second = (tmp_path.resolve() / name for name in ("classroom.zip", "repeat.zip"))
    record = build(first, submission=True)
    assert build(second, submission=True) == record
    with pytest.raises(ValueError):
        build(first, submission=True)
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as kit:
        assert sorted(kit.namelist()) == ["SHA256SUMS", "START.html", "check-submission.pyz"]
        assert sha256(kit.read("START.html")).hexdigest() == record["guide_sha256"]
        assert sha256(kit.read("check-submission.pyz")).hexdigest() == record["diagnostic_sha256"]
        assert kit.read("SHA256SUMS").decode().splitlines() == [
            record["guide_sha256"] + "  START.html", record["diagnostic_sha256"] + "  check-submission.pyz"]


@pytest.fixture
def main(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return runpy.run_path(str(ROOT / "scripts/submission_check_entry.py"))["main"]


def test_portable_build_is_separate_reproducible_and_runs_without_site_packages(tmp_path):
    root = tmp_path.resolve()
    first, second = root / "실습실 PC/check-submission.pyz", root / "second.pyz"
    receipt = json.loads(subprocess.check_output(
        [sys.executable, "-ISB", BUILDER, "--submission", "--output", first], cwd=root, timeout=10))
    kit = runpy.run_path(str(BUILDER))
    assert kit["build"](second, submission=True) == receipt
    assert first.read_bytes() == second.read_bytes()
    assert receipt["sha256"] == sha256(first.read_bytes()).hexdigest()
    with zipfile.ZipFile(first) as archive:
        assert set(archive.namelist()) == {"__main__.py", "public_check_entry.py", "autograde/__init__.py",
                                          "autograde/operations_probe.py", "autograde/operations_public.py",
                                          "autograde/submission_guard.py"}
    with pytest.raises(ValueError):
        kit["build"](first, submission=True)
    with pytest.raises(ValueError):
        kit["build"](root / "mixed.pyz", submission=True, with_portal=True)
    (root / "public_check_entry.py").write_text("raise RuntimeError('must not load')", encoding="utf-8")
    before = set(root.rglob("*"))
    for args, code in [(["--help"], 0), (["--api", API + "/?secret", "--json"], 1)]:
        run = subprocess.run([sys.executable, "-ISB", first, *args], cwd=root, timeout=10,
                             capture_output=True, encoding="utf-8")
        assert run.returncode == code and not run.stderr
        assert "secret" not in run.stdout and "campus" not in run.stdout
        if code:
            assert json.loads(run.stdout)["error"] == "invalid_arguments"
        else:
            assert "최초 제출" in run.stdout and "재제출" in run.stdout
    assert before == set(root.rglob("*"))


@pytest.mark.parametrize("args", [
    ["--api", "http://campus.invalid"], ["--api", API + "/v1/healthz"], ["--api", "https://secret@campus.invalid"],
    ["--api", API + "#secret"], ["--api", API, "--api", API], ["--api", API, "--token", "secret"],
    ["--api", API, "--json"], ["--api", "https://[::1]secret"], ["--config", "secret.csv"],
])
def test_bad_input_never_connects_or_echoes_arguments(main, args, monkeypatch, capsys):
    monkeypatch.setitem(main.__globals__, "check_submission", lambda _: pytest.fail("unexpected probe"))
    assert main([*args, "--json"]) == 1
    output = capsys.readouterr()
    assert not output.err and "secret" not in output.out and "campus" not in output.out
    assert json.loads(output.out)["error"] == "invalid_arguments"


@pytest.mark.parametrize("fault", [False, True])
def test_two_fixed_checks_and_private_output(main, fault, monkeypatch, capsys):
    calls = []

    def probe(url, expected, timeout):
        calls.append((url, expected, timeout))
        if fault and expected == "submission_guard":
            return dict(state="error", code="http_error", http_status=400, body="secret")
        return dict(state="ok", code="ok", http_status=200, challenge="secret")

    monkeypatch.setattr(operations_public, "probe_health", probe)
    for options in ([], ["--json"]):
        calls.clear()
        assert main(["--api", API.upper() + "/", *options]) == (2 if fault else 0)
        output = capsys.readouterr()
        assert not output.err and "secret" not in output.out and "campus" not in output.out.lower()
        assert calls == [(API + "/v1/assignments/AutogradeReadiness/submissions", key, 3)
                         for key in ("submission_initial", "submission_guard")]
        assert ("Autograde-Expected-Latest" if fault else "최초 제출") in output.out
        if options:
            report = json.loads(output.out)
            assert report["ok"] is not fault and report["result"]["schema"] == "autograde-submission-check-v1"
