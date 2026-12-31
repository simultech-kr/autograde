"""Two disposable installations. No real operator binaries, backups or credentials."""
from hashlib import sha256
import json
import os
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts.portal_installer import relocation as tool
from scripts.portal_update import progress_release


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX installation checks")
SNAPSHOT = "20261229T010203Z-aabbccddeeff"
PRIVATE = "synthetic-private-value"
COUNTS = {"receipts": 80, "results": 80, "published": 79}


def test_installer_pins_are_only_the_two_current_editions():
    assert progress_release.COMMITS[2].startswith("98d4db2c0858")
    assert tool.RELEASES == {key: ed for key, (ed, rev) in progress_release.RELEASES.items() if rev == 2}
    assert sorted(tool.RELEASES.values()) == ["google", "standard"]


def _write(path, value):
    path.write_text(json.dumps(value))


def _configure(trial, edition="standard", *, institution="campus", rubrics=True):
    manifest = {"src/portal.py": sha256(edition.encode()).hexdigest(), "web/config": "x"}
    fingerprint = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    tool.RELEASES[fingerprint] = edition
    key = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    trial.release = institution + "-" + key
    _write(trial.root / "deployment.json", dict(install_dir=str(trial.root), installation_id=institution,
                                                instructor_rubric_web_enabled=rubrics))
    _write(trial.root / "installation.json", dict(
        release_id=trial.release, source_manifest=manifest,
        status="restore-pending" if trial.phase == "target" else "installed"))


def _response(trial, name):
    if name == "status":
        return dict(running=False, restore_pending=True) if trial.phase == "target" else dict(running=False)
    if name == "verify-backup":
        return dict(release_id=trial.release, source_root=str(trial.root / "data"), snapshot_id=SNAPSHOT)
    assert name == "rehearse-restore"
    checks = {key + "_history_compared": True for key in ("submission", "identity", "closure", "rubric")}
    rows = {key: dict(backup=n, reference=n, missing=0, extra=0, changed=0) for key, n in COUNTS.items()}
    return dict(snapshot_id=SNAPSHOT, services_started=False, restored=False,
                offline_checks_passed=True, checks=checks, submission_comparison=rows)


@pytest.fixture
def trial(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    root = base / "campus portal"
    data = root / "data"
    (data / "bundles").mkdir(parents=True)
    (data / "empty").mkdir()
    (data / "state.sqlite3").write_text("synthetic state")
    (data / "bundles/answer").write_text(PRIVATE)
    archive = base / ("autograde-backup-" + SNAPSHOT + ".tar.gz")
    archive.write_bytes(b"synthetic backup")
    case = SimpleNamespace(root=root, archive=archive, sha256=sha256(archive.read_bytes()).hexdigest(),
                           phase="source", reference=None, source_check=None, calls=[], change=None)
    monkeypatch.setattr(tool, "RELEASES", {})
    monkeypatch.setenv("AUTOGRADE_TEST_SECRET", PRIVATE)
    _configure(case)

    def run(argv, *, cwd, env, stdin, capture_output, timeout):
        assert cwd == case.root and stdin == subprocess.DEVNULL and capture_output and timeout > 0
        assert "AUTOGRADE_TEST_SECRET" not in env
        if "status" in argv:
            assert "--profile" in argv and cwd / "deployment.json" in argv
            name = "status"
        else:
            assert argv[:4] == [cwd / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli"]
            name = argv[4]
            assert name in ("verify-backup", "rehearse-restore")
            assert argv[5:8] == [case.archive, "--sha256", case.sha256]
            if name == "rehearse-restore":
                assert argv[8:] == ["--compare-data-root", case.reference or cwd / "data"]
        case.calls.append(name)
        result = _response(case, name)
        result["private"] = PRIVATE
        if case.change:
            case.change(name, result)
        return subprocess.CompletedProcess(argv, 0, json.dumps(dict(ok=True, result=result)).encode(), PRIVATE.encode())

    monkeypatch.setattr(tool.subprocess, "run", run)
    return case


def _target(case, edition="standard", *, rubrics=True):
    _configure(case, edition, rubrics=rubrics)
    original = tool.check(case)
    assert case.calls == ["status", "verify-backup", "rehearse-restore", "status"]
    case.calls.clear()
    case.phase, case.source_check = "target", original["source_check"]
    data = case.root / "data"
    case.reference = case.root.parent / "independent latest data"
    shutil.copytree(data, case.reference, copy_function=shutil.copyfile)
    for path in (case.reference, *case.reference.rglob("*")):
        os.utime(path, (946684800, 946684800))
    data.rename(case.root.parent / "original")
    data.mkdir()
    _configure(case, edition, rubrics=rubrics)
    return original


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_no_rubric_report_is_expected_only_for_an_unused_catalog(trial, edition):
    def no_rubrics(name, result):
        if name == "rehearse-restore":
            result["checks"].pop("rubric_history_compared")

    trial.change = no_rubrics
    original = _target(trial, edition, rubrics=False)
    assert tool.check(trial) == dict(original, phase="target", restore_pending=True)


@pytest.mark.parametrize("mode", ["enabled", "historical", "partial", "failed", "only_in_backup"])
def test_missing_rubric_comparison_does_not_mask_incomplete_history(trial, mode):
    def inconsistent(name, result):
        if name == "rehearse-restore":
            checks = result["checks"]
            checks.pop("rubric_history_compared")
            if mode == "partial":
                checks["rubric_versions"] = 0
            if mode == "failed":
                checks["rubric_history_compared"] = False
        if name == "verify-backup" and mode == "only_in_backup":
            result["checks"] = {"rubric_web_assessments": 0}

    _configure(trial, rubrics=mode == "enabled")
    if mode == "historical":
        (trial.root / "data/rubric-catalog.sqlite3").touch()
    trial.change = inconsistent
    with pytest.raises(tool.Stop, match="history"):
        tool.check(trial)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_same_contents_on_another_filesystem_keep_the_portable_check(trial, edition):
    first = _target(trial, edition)
    assert re.fullmatch("[a-f0-9]{64}", first["source_check"])
    assert first == dict(ok=True, edition=edition, phase="source", counts=COUNTS, restored=False,
                         running=False, restore_pending=False, production_approved=False,
                         source_check=trial.source_check)
    assert tool.check(trial) == dict(first, phase="target", restore_pending=True)
    assert trial.calls == ["status", "verify-backup", "rehearse-restore", "status"]
    assert not any((trial.root / "data").iterdir())


@pytest.mark.parametrize("case", [
    "content", "name", "missing", "added", "empty", "institution", "edition", "rubrics", "path", "archive",
    "source_check", "unsupported", "release", "stage", "nonempty", "in_root", "nested_archive",
    "scope", "source_reference", "source_key", "target_missing_reference", "target_missing_key",
])
def test_refuses_unrelated_incomplete_or_wrong_stage_before_rehearsal(trial, case):
    if case.startswith("source_") and case != "source_check":
        if case == "source_reference":
            trial.reference = trial.root / "data"
        else:
            trial.source_check = "1" * 64
    else:
        _target(trial)
    ref = trial.reference
    meta = trial.root / "installation.json"
    if case == "content":
        (ref / "bundles/answer").write_text("different")
    elif case == "name":
        (ref / "bundles/answer").rename(ref / "renamed")
    elif case == "missing":
        (ref / "state.sqlite3").unlink()
    elif case == "added":
        (ref / "unexpected").touch()
    elif case == "empty":
        (ref / "empty").rmdir()
    elif case == "institution":
        _configure(trial, institution="different")
    elif case == "edition":
        _configure(trial, "google")
    elif case == "rubrics":
        _configure(trial, rubrics=False)
    elif case == "path":
        trial.root = trial.root.rename(trial.root.with_name("different"))
        _configure(trial)
    elif case == "archive":
        trial.archive.write_text("new backup")
        trial.sha256 = sha256(trial.archive.read_bytes()).hexdigest()
    elif case == "source_check":
        trial.source_check = "0" * 64
    elif case == "unsupported":
        tool.RELEASES.clear()
    elif case in ("release", "stage"):
        field = {"release_id": "different"} if case == "release" else {"status": "installed"}
        _write(meta, dict(json.loads(meta.read_bytes()), **field))
    elif case == "nonempty":
        (trial.root / "data/initialized").touch()
    elif case == "in_root":
        trial.reference = ref.rename(trial.root / "copy")
    elif case == "nested_archive":
        trial.archive = trial.archive.rename(ref / "backup")
    elif case == "scope":
        trial.reference = trial.root.parent
    elif case == "target_missing_reference":
        trial.reference = None
    elif case == "target_missing_key":
        trial.source_check = None
    with pytest.raises(tool.Stop):
        tool.check(trial)
    assert "verify-backup" not in trial.calls


@pytest.mark.parametrize("case", [
    "bad_sha", "nonhex", "uppercase", "wrong_size", "archive_link", "root_link", "data_link",
    "hardlink", "file_link", "dir_link", "metadata_link", "fifo", "wal", "journal", "status", "running",
])
def test_unsafe_or_running_source_is_not_rehearsed(trial, case):
    data = trial.root / "data"
    if case in ("bad_sha", "nonhex", "uppercase", "wrong_size"):
        trial.sha256 = {"bad_sha": "0" * 64, "nonhex": "x" * 64, "uppercase": trial.sha256.upper(),
                        "wrong_size": trial.sha256[:-1]}[case]
    elif case in ("archive_link", "root_link", "data_link", "metadata_link"):
        item = {"archive_link": trial.archive, "root_link": trial.root, "data_link": data,
                "metadata_link": trial.root / "installation.json"}[case]
        item.symlink_to(item.rename(item.with_name("moved")))
    elif case == "hardlink":
        (data / "alias").hardlink_to(trial.archive)
    elif case in ("file_link", "dir_link"):
        (data / "alias").symlink_to(trial.archive if case == "file_link" else data)
    elif case == "fifo":
        os.mkfifo(data / "pipe")
    elif case in ("wal", "journal"):
        (data / ("state.sqlite3-" + case)).write_text("uncommitted")
    else:
        trial.change = lambda _, r: r.update({"running": True} if case == "running" else {"restore_pending": True})
    with pytest.raises(tool.Stop):
        tool.check(trial)
    assert "verify-backup" not in trial.calls


@pytest.mark.parametrize("case", ["data", "added", "restart", "archive", "deployment.json", "installation.json"])
def test_rechecks_after_rehearsal_even_when_replacement_bytes_match(trial, case):
    def mutate(name, result):
        if name == "rehearse-restore" and case != "restart":
            if case == "added":
                (trial.root / "data/new").touch()
                return
            path = {"data": trial.root / "data/state.sqlite3", "archive": trial.archive}.get(case, trial.root / case)
            other = path.with_name("replacement")
            shutil.copyfile(path, other)
            other.replace(path)
        if case == "restart" and trial.calls.count("status") == 2:
            result["running"] = True
    trial.change = mutate
    with pytest.raises(tool.Stop):
        tool.check(trial)
    assert "rehearse-restore" in trial.calls


@pytest.mark.parametrize("case", [
    "snapshot_id", "source_root", "release_id", "snapshot_type", "snapshot_format", "services_started",
    "restored", "offline_checks_passed", "submission", "identity", "closure", "rubric",
    "negative", "boolean", "reference_float", "missing_false", "reference", "extra", "changed", "missing",
])
def test_malformed_or_conflicting_subprocess_results_fail_closed(trial, case):
    def mutate(name, result):
        if name == "status":
            return
        if case in ("snapshot_type", "snapshot_format"):
            result["snapshot_id"] = 12 if case == "snapshot_type" else "not-a-snapshot"
        if name == "verify-backup":
            if case in ("source_root", "release_id"):
                result[case] = "elsewhere"
            return
        row = result["submission_comparison"]["published"]
        if case == "snapshot_id":
            result["snapshot_id"] = "20261229T010204Z-abcdef123456"
        elif case in ("services_started", "restored", "offline_checks_passed"):
            result[case] = int(result[case])
        elif case in ("submission", "identity", "closure", "rubric"):
            result["checks"][case + "_history_compared"] = 1
        elif case == "negative":
            row.update(backup=-1, reference=-1)
        elif case == "boolean":
            row.update(backup=True, reference=True)
        elif case == "reference_float":
            row["reference"] = float(row["reference"])
        elif case == "missing_false":
            row["missing"] = False
        elif case in ("reference", "extra", "changed", "missing"):
            row[case] += 1
    trial.change = mutate
    with pytest.raises(tool.Stop):
        tool.check(trial)


@pytest.mark.parametrize("case", ["invalid_json", "no_result", "not_ok", "bad_result", "failure",
                                   "oversized", "timeout", "missing"])
def test_private_child_errors_are_never_returned(tmp_path, monkeypatch, capsys, case):
    def child(*args, **kwargs):
        if case == "timeout":
            raise subprocess.TimeoutExpired(PRIVATE, 1)
        if case == "missing":
            raise FileNotFoundError(PRIVATE)
        payload = {"no_result": b'{"ok":true}', "not_ok": b'{"ok":1,"result":{}}',
                   "bad_result": b'{"ok":true,"result":[]}', "oversized": b'{"ok":true,"result":{}}' + b" " * (2 << 20),
                   "failure": b'{"ok":true,"result":{}}'}.get(case, PRIVATE.encode())
        return subprocess.CompletedProcess(args, int(case == "failure"), payload, PRIVATE.encode())

    monkeypatch.setattr(tool.subprocess, "run", child)
    with pytest.raises(tool.Stop) as err:
        tool.command(tmp_path.resolve(), "rehearse-restore")
    assert err.value.args == ("history",)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("success", [True, False])
def test_cli_outputs_only_public_summary_or_known_error(trial, monkeypatch, capsys, success):
    monkeypatch.setattr(sys, "argv", ["inspection", "source", "--root", str(trial.root), "--archive",
                                      str(trial.archive), "--sha256", trial.sha256])
    monkeypatch.setattr(tool, "sys", SimpleNamespace(flags=SimpleNamespace(isolated=1, no_site=1),
                                                     version_info=(3, 12), executable=sys.executable))
    # Simulate the CLI preflight without changing the test runner's real umask or UID.
    def set_mask(value):
        assert value == 0o077
        monkeypatch.setattr(tool, "os", os)

    monkeypatch.setattr(tool, "os", SimpleNamespace(name="posix", geteuid=lambda: 1000, umask=set_mask))
    if not success:
        trial.change = lambda name, result: result.update(running=True)
    assert tool.main() == (0 if success else 1)
    out, err = capsys.readouterr()
    assert not err and PRIVATE not in out and str(trial.root) not in out and SNAPSHOT not in out
    result = json.loads(out)
    if success:
        assert result["counts"] == COUNTS and result["ok"] is True
    else:
        assert result == dict(ok=False, error="stopped", message=tool.ERRORS["stopped"])
