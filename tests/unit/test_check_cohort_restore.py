"""Prevent an offline restore drill becoming a release, recovery or disclosure shortcut."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import check_cohort_restore as tool
finally:
    sys.path.pop(0)


def test_offline_checker_only_recognizes_the_two_cohort_manifests():
    catalog = runpy.run_path(str(ROOT / "scripts/prepare_python_readiness_update.py"))
    assert {pin: (edition, 24) for pin, edition in tool.MANIFESTS.items()} == catalog["COHORT_MANIFESTS"]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "installation"
    root.mkdir(mode=0o700)
    for name in ("run", "data"):
        (root / name).mkdir(mode=0o700)
    manifest = {"foo": "pinned"}
    digest = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    release = "synthetic-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    monkeypatch.setitem(tool.MANIFESTS, digest, "standard")
    profile = dict(deployment="institution", schema="autograde.deployment.v1", install_dir=str(root),
                   platform="macos" if sys.platform == "darwin" else "ubuntu", installation_id="synthetic")
    state = dict(status="installed", release_id=release, source_manifest=manifest)
    (root / "deployment.json").write_text(json.dumps(profile))
    (root / "installation.json").write_text(json.dumps(state))
    (root / "pilot.csv").write_text("sensitive")
    (root / "run/supervisor.lock").touch()
    (root / "data/.autograde-platform-service-a.lock").touch()
    return root


@pytest.mark.parametrize("field", ["release", "path", "changed", "duplicate", "other", "status", "ok"])
def test_exact_installation_and_release_are_required(folder, field):
    path = folder / ("deployment.json" if field in {"path", "other"} else "installation.json")
    data = json.loads(path.read_bytes())
    if field == "release":
        data["release_id"] = "reuse-stale-release"
    if field == "path":
        data["install_dir"] += "-other"
    if field == "changed":
        data["source_manifest"]["foo"] = "unverified"
    if field == "other":
        data["deployment"] = "cloud"
    if field == "status":
        data["status"] = "installing"
    if field == "ok":
        assert tool.installation(folder)[2] == "standard"
    else:
        raw = json.dumps(data)
        path.write_text('{"status":"installed",' + raw[1:] if field == "duplicate" else raw)
        with pytest.raises(tool.Failure):
            tool.installation(folder)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="POSIX maintenance locks")
@pytest.mark.parametrize("name", ["run/supervisor.lock", "deployment.json", "installation.json",
                                  "pilot.csv", "data/.autograde-platform-service-a.lock"])
def test_every_maintenance_lock_is_respected_and_not_replaced(folder, name):
    import fcntl

    file = folder / name
    saved = file.stat().st_ino
    with file.open("rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(tool.Failure, match="busy"), tool.maintenance(folder):
            pytest.fail("A writer was active")
    assert file.stat().st_ino == saved


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="POSIX maintenance locks")
@pytest.mark.parametrize("name", ["upgrade.json", "control.sock"])
def test_interrupted_upgrade_or_running_control_socket_blocks_checks(folder, name):
    (folder / "run" / name).touch()
    with pytest.raises(tool.Failure, match="busy"), tool.maintenance(folder):
        pytest.fail("Checked an active installation")


def test_only_regular_private_archive_and_directory(tmp_path):
    root = tmp_path.resolve()
    file = root / "private"
    file.write_bytes(b"sample")
    file.chmod(0o600)
    assert tool.regular(file, mask=0o077).st_size == 6
    file.chmod(0o644)
    with pytest.raises(tool.Failure):
        tool.regular(file, mask=0o077)
    file.chmod(0o600)
    os.link(file, root / "second-link")
    with pytest.raises(tool.Failure):
        tool.regular(file, mask=0o077)
    root.chmod(0o755)
    with pytest.raises(tool.Failure):
        tool.private(root)


def test_unverified_checker_and_wheel_never_load(folder, monkeypatch):
    site = folder / ".venv/lib/python3.12/site-packages"
    site.mkdir(parents=True)
    monkeypatch.delitem(sys.modules, "autograde", raising=False)
    for file in (tool.WHEEL, tool.CHECKER):
        path = folder / "source" / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"example")
    pinned = {file: sha256(b"example").hexdigest() for file in (tool.WHEEL, tool.CHECKER)}
    monkeypatch.setattr(tool.runpy, "run_path", lambda *a: pytest.fail("Unverified executable ran"))
    for file in pinned:
        with pytest.raises(tool.Failure):
            tool.rehearse(folder, None, None, {**pinned, file: "0"*64}, "id")
        assert not list(folder.glob(".check-restore-*"))


@pytest.mark.parametrize("code, safe", [
    ("backup_not_latest", "backup_not_latest"), ("backup_not_current", "backup_not_current"),
    ("submission_history_mismatch", "history"), ("restore_would_revive_data", "deletion"),
    ("seat_authority_mismatch", "authority"), ("consent_history_mismatch", "authority"),
    ("ok", "failed"), ("secret", "failed")])
def test_unknown_backup_codes_never_pass_or_echo_private_details(code, safe):
    assert tool.checked_error(code) == safe


@pytest.mark.parametrize("outcome", ["good", "secret", "stale"])
def test_private_receipts_never_claim_production_approval_or_restore(folder, monkeypatch, outcome, capsys):
    def inspect(*_):
        if outcome == "secret":
            raise ValueError("A_SECRET_IN_A_FAILURE")
        if outcome == "stale":
            raise tool.Failure("backup_not_latest")
        return "google"

    monkeypatch.setattr(tool, "check", inspect)
    report = folder.parent / "report.json"
    args = ["--root", str(folder), "--backup", str(folder.parent / "secret-archive"),
            "--backup-sha256", "1"*64, "--report", str(report)]
    assert tool.main(args) == (0 if outcome == "good" else 2)
    saved = report.read_bytes()
    doc = json.loads(saved)
    assert doc["ok"] is (outcome == "good")
    assert doc["code"] == {"good": "ok", "secret": "failed", "stale": "backup_not_latest"}[outcome]
    assert report.stat().st_mode & 0o777 == 0o600
    assert doc["production_approved"] is doc["restored"] is doc["services_started"] is False
    assert tool.main(args) == 1 and report.read_bytes() == saved
    out, err = capsys.readouterr()
    for value in ("A_SECRET_IN_A_FAILURE", "secret-archive", str(folder), "1"*64):
        assert value not in saved.decode() + out + err


@pytest.mark.parametrize("error", ["report", "digest", "unknown"])
def test_invalid_arguments_never_reach_the_checker(folder, error, monkeypatch, capsys):
    monkeypatch.setattr(tool, "check", lambda *a: pytest.fail("Ran against invalid arguments"))
    report = (folder if error == "report" else folder.parent) / "report.json"
    args = ["--root", str(folder), "--backup", str(folder.parent / "backup"),
            "--backup-sha256", "secret" if error == "digest" else "1"*64, "--report", str(report)]
    if error == "unknown":
        args.extend(["--start", "secret"])
    assert tool.main(args) == 1
    out, err = capsys.readouterr()
    assert not report.exists() and "secret" not in out+err


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="POSIX filesystem links")
def test_alias_into_the_installation_cannot_be_used_for_evidence(folder):
    alias = folder.parent / "alias"
    alias.symlink_to(folder / "data", target_is_directory=True)
    assert not tool.outside(folder, alias / "report.json")
    assert not tool.outside(folder, folder / "run/../report.json")
    assert tool.outside(folder, folder.parent / "report.json")
    existing = folder / "pilot.csv"
    linked = folder.parent / "outside"
    linked.symlink_to(existing)
    with pytest.raises(tool.Failure):
        tool.regular(linked)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="POSIX maintenance locks")
def test_occupied_listener_does_not_replace_or_retain_locks(folder, monkeypatch):
    import fcntl

    class Busy:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def setsockopt(self, *_):
            pass

        def bind(self, *_):
            raise OSError("private socket")

    monkeypatch.setattr(tool.socket, "socket", Busy)
    with pytest.raises(tool.Failure, match="busy"), tool.maintenance(folder):
        pytest.fail("Ignored a busy address")
    with (folder / "run/supervisor.lock").open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
