"""Workstation CLI and its standalone release archive. No institution traffic."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_portal_station as builder
    import portal_station as cli
finally:
    sys.path.pop(0)


ARGS = ["--portal-url", "https://Seat.Private.test:20010/", "--api-url", "https://api.private.test:20000"]
ORIGINS = {"web_public_base_url": "https://seat.private.test:20010", "public_base_url": ARGS[3]}
LAB = ["--lab", "private-lab.zip"]
CHECKED = "2026-12-01T03:00:00Z"


@pytest.fixture
def probes(monkeypatch):
    results = dict(state="ok", checked_at=CHECKED, summary="private message", details=["private hostname"],
                   checks={key: dict(state="ok", code="ok", extra="private") for key in cli.PUBLIC})
    stubs = SimpleNamespace(public=Mock(return_value=results), routes=Mock(return_value=dict.fromkeys(
        cli.http.CHECKS, "ok")), browser=Mock(return_value="ok"))
    monkeypatch.setattr(cli, "check_public", stubs.public)
    monkeypatch.setattr(cli.http, "inspect", stubs.routes)
    monkeypatch.setattr(cli.browser, "check", stubs.browser)
    return stubs


def invoke(capsys, args, status):
    assert cli.main([*args, "--json"]) == status
    out, err = capsys.readouterr()
    assert not err and "private" not in out.lower() and len(out.splitlines()) == 1
    return json.loads(out)


def test_routes_report_is_minimal_private_and_explicit_about_its_scope(probes, tmp_path, capsys):
    path = tmp_path.resolve() / "private-seat.json"
    report = invoke(capsys, [*ARGS, "--report", str(path)], 0)
    assert report == dict(schema="autograde.station.v1", portal_release="R10.34", checked_at=CHECKED,
                          scope="routes", ok=True, production_approved=False,
                          checks=dict.fromkeys((*cli.PUBLIC, *cli.http.CHECKS), "ok"))
    assert json.loads(path.read_text()) == report
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    probes.public.assert_called_once_with(ORIGINS)
    probes.routes.assert_called_once_with(ORIGINS["web_public_base_url"], ORIGINS["public_base_url"])
    probes.browser.assert_not_called()
    assert cli.main(ARGS) == 0
    text, err = capsys.readouterr()
    assert not err and "private" not in text.lower()
    assert "Python 실행은 확인하지 않았습니다" in text and "공식 제출" in text


@pytest.mark.parametrize("args", [
    [], ["--json"], ARGS[:-1], ARGS + ["--portal-url", ARGS[1]], ARGS + ["--json"],
    ARGS + ["--lab", ""], ARGS + ["--report", "--help"], ARGS + ["--cookie", "private"],
    ARGS + ["--report", "private.txt"], ["--portal-url", "https://private@school.test", *ARGS[2:]],
    [*ARGS[:3], "http://api.private.test"], [*ARGS[:3], "https://api.private.test/key"],
])
def test_input_rejected_before_probing(args, probes, capsys):
    assert invoke(capsys, args, 1) == {"ok": False, "error": "invalid_arguments"}
    probes.public.assert_not_called()
    probes.routes.assert_not_called()
    probes.browser.assert_not_called()


@pytest.mark.parametrize("race", [False, True])
def test_report_cannot_overwrite_even_if_created_while_checking(race, probes, tmp_path, capsys):
    path = tmp_path.resolve() / "private.json"

    def plant_file(*_):
        path.write_bytes(b"previous report")
        return probes.public.return_value

    if race:
        probes.public.side_effect = plant_file
    else:
        plant_file()
    reason = "report_write_failed" if race else "invalid_arguments"
    assert invoke(capsys, [*ARGS, "--report", str(path)], 1) == {"ok": False, "error": reason}
    assert path.read_bytes() == b"previous report"
    assert probes.public.call_count == int(race)


@pytest.mark.skipif(os.name != "posix", reason="Requires symlink privileges")
def test_linked_parent_and_dangling_destination_rejected(probes, tmp_path, capsys):
    root = tmp_path.resolve()
    (root / "alias").symlink_to(root, target_is_directory=True)
    (root / "link.json").symlink_to(root / "missing.json")
    for path in [root / "alias/seat.json", root / "link.json", root / "missing/seat.json"]:
        assert invoke(capsys, [*ARGS, "--report", str(path)], 1)["error"] == "invalid_arguments"
    probes.public.assert_not_called()
    assert not (root / "missing.json").exists() and not (root / "seat.json").exists()


@pytest.mark.parametrize("case,expected,code", [
    ("success", "ok", 0), ("warning", "ok", 2), ("api_down", "ok", 2),
    ("web_down", "not_checked", 2), ("frame_digest", "not_checked", 2),
    ("api_mismatch", "not_checked", 2), ("missing_playwright", "missing_playwright", 2),
    ("private-browser-error", "invalid_response", 2),
])
def test_browser_gating_and_failure_status(case, expected, code, probes, capsys):
    common = probes.public.return_value
    if case == "warning":
        common["state"] = "warning"
    elif case in {"api_down", "web_down"}:
        common["state"] = "error"
        common["checks"]["public_api" if case == "api_down" else "public_web"] = dict(state="error", code="timeout")
    elif case in {"frame_digest", "api_mismatch"}:
        probes.routes.return_value["python_frame" if case == "frame_digest" else "student_bootstrap"] = case
    elif case != "success":
        probes.browser.return_value = case
    report = invoke(capsys, [*ARGS, *LAB], code)
    assert report["scope"] == "browser" and report["production_approved"] is False
    assert report["ok"] is (code == 0)
    assert report["checks"]["python_browser"] == expected
    if case == "warning":
        assert report["checks"]["certificate"] == "certificate_warning"
    if expected == "not_checked":
        probes.browser.assert_not_called()
    else:
        probes.browser.assert_called_once_with(ORIGINS["web_public_base_url"], Path(LAB[1]))


def test_unexpected_diagnostics_and_exceptions_never_echo_private_details(probes, capsys, tmp_path):
    probes.public.return_value["checks"]["public_web"]["code"] = "private message"
    probes.public.return_value["checks"]["public_api"]["state"] = "error"
    probes.routes.return_value["student_css"] = "private data"
    checks = invoke(capsys, ARGS, 2)["checks"]
    assert checks["public_web"] == checks["public_api"] == checks["student_css"] == "invalid_response"
    probes.public.side_effect = RuntimeError("private token")
    path = tmp_path.resolve() / "private.json"
    assert invoke(capsys, [*ARGS, "--report", str(path)], 2) == {"ok": False, "error": "check_failed"}
    assert not path.exists()


def test_help_and_all_remote_codes_have_guidance(probes, capsys):
    for args, status in [([], 1), (["--help"], 0), (["-h"], 0)]:
        assert cli.main(args) == status
        assert "--lab" in capsys.readouterr().out
    probes.public.assert_not_called()
    assert cli.http.CODES | cli.browser.CODES <= cli.TIPS.keys()


def test_builder_rejects_existing_and_invalid_targets_before_node(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    target = root / "station.pyz"
    target.write_bytes(b"previous build")
    run = Mock()
    monkeypatch.setattr(builder.subprocess, "run", run)
    for path in [target, root / "station.zip"]:
        with pytest.raises(ValueError):
            builder.build(path)
    assert target.read_bytes() == b"previous build"
    run.assert_not_called()


def test_builder_failure_leaves_no_partial_archive(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "station.pyz"
    monkeypatch.setattr(builder.subprocess, "run", Mock(side_effect=subprocess.CalledProcessError(1, "node")))
    with pytest.raises(subprocess.CalledProcessError):
        builder.build(target)
    assert not target.exists()


@pytest.mark.skipif(not shutil.which("node") or not (ROOT / "web/node_modules/typescript").is_dir(),
                    reason="Requires Node and the portal build dependencies")
def test_real_cli_build_is_reproducible_and_runs_with_isolated_python(tmp_path):
    root = tmp_path.resolve()
    output = root / "Autograde-Station.pyz"
    proc = subprocess.run([sys.executable, "-IB", str(ROOT / "scripts/build_portal_station.py"),
                           "--output", str(output)], cwd=root, capture_output=True, check=True, timeout=45)
    result = json.loads(proc.stdout)
    data = output.read_bytes()
    assert result == builder.build(root / "second.pyz")
    assert (root / "second.pyz").read_bytes() == data
    assert result["sha256"] == sha256(data).hexdigest() and result["bytes"] == len(data)
    assert result["runner_sha256"] == builder.LEGACY_RUNNER
    assert sha256(builder.source(ROOT / builder.RUNNER)).hexdigest() == builder.DECIMAL_RUNNER
    with ZipFile(output) as z:
        assert len(z.namelist()) == result["files"] == 8
        assert set(z.namelist()) == {"__main__.py", "station_runner.py", "public_check_entry.py",
                                    "portal_station_http.py", "portal_station_browser.py",
                                    "autograde/__init__.py", "autograde/operations_probe.py",
                                    "autograde/operations_public.py"}
        assert result["runner_sha256"].encode() in z.read("station_runner.py")
        assert b"async function runPublicExamples(" in z.read("station_runner.py")
        assert all(stat.S_IMODE(item.external_attr >> 16) == 0o600 for item in z.infolist())
    for args, status in [(["--help"], 0), (["--json", "--api-url", "private"], 1)]:
        trial = subprocess.run([sys.executable, "-ISB", str(output), *args], cwd=root,
                               capture_output=True, timeout=10)
        assert trial.returncode == status and not trial.stderr
        if status:
            assert json.loads(trial.stdout) == {"ok": False, "error": "invalid_arguments"}
        else:
            assert b"--portal-url" in trial.stdout and b"--lab" in trial.stdout
