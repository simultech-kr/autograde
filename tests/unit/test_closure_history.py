"""A lost server can still reject backups taken before a course was erased."""
import hashlib
import json
import os
from pathlib import Path
import tarfile

import pytest

from autograde import deployment_backup as backup
from autograde import operations_cli
from autograde.backup_integrity import SnapshotCheckError
from autograde.closure_history import issue_history
from autograde.course_admin import CourseAdminService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


@pytest.fixture
def school(tmp_path):
    paths = AppPaths(tmp_path / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    destination = tmp_path / "vault"
    destination.mkdir(mode=0o700)
    return paths, courses, destination


def record(school, filename="history.json"):
    paths, _, destination = school
    data, receipt = issue_history(paths)
    path = destination / filename
    path.write_bytes(data)
    assert receipt["sha256"] == hashlib.sha256(data).hexdigest()
    assert b"come2201" not in data and b"come3105" not in data
    assert paths.platform_auth_secret.read_bytes().hex().encode() not in data
    return {"closure_history": path, "closure_sha256": receipt["sha256"]}


def test_loss_of_original_server_and_subsequent_deletion(school, capsys):
    paths, courses, dest = school
    record(school, "initial.json")
    old = backup.create_snapshot(paths, dest)
    courses.set_status("come2201", "archived")
    archived = backup.create_snapshot(paths, dest)
    claim = record(school, "archived.json")
    preview = courses.deletion_preview("come2201")
    courses.delete_course("come2201", confirm_course="come2201", expected_state=preview["expected_state"])
    final = record(school)
    current = backup.create_snapshot(paths, dest)
    paths.root.rename(paths.root.with_name("not-available"))
    # A deletion also fulfills the earlier archive. The inverse must never work.
    checks = backup.rehearse_restore(current["archive"], sha256=current["sha256"], **claim)["checks"]
    assert checks["reference_closures"] == 1
    options = ["--closure-history", str(final["closure_history"]), "--closure-sha256", final["closure_sha256"]]
    for saved in (old, archived, current):
        for command in ("rehearse-restore", "restore"):
            args = [command, saved["archive"], "--sha256", saved["sha256"], *options]
            if command == "restore":
                args.extend(["--target", str(paths.root)])
                if saved is current:
                    assert operations_cli.main(args) == 1
                    assert json.loads(capsys.readouterr().out)["error"] == "access_review_required"
                    assert operations_cli.main(args + ["--confirm-access-review", old["snapshot_id"]]) == 1
                    assert json.loads(capsys.readouterr().out)["error"] == "access_review_mismatch"
                    assert not paths.root.exists()
                    args.extend(["--confirm-access-review", trial_id])
            status = operations_cli.main(args)
            reply = json.loads(capsys.readouterr().out)
            if saved is not current:
                assert status == 1 and reply["error"] == "restore_would_revive_data"
                assert not paths.root.exists()
            else:
                assert status == 0
                if command == "rehearse-restore":
                    trial_id = reply["result"]["snapshot_id"]
                    assert trial_id == current["snapshot_id"]
                assert reply["result"]["access_review_required"]
                assert reply["result"]["access_review_confirmed"] is (command == "restore")
                checks = reply["result"]["checks"]
                assert checks["closure_history_source"] == "record"
                assert checks["closure_history_compared"] and checks["reference_closures"] == 1
                assert not checks["identity_history_compared"]
                assert paths.root.exists() == (command == "restore")


@pytest.mark.parametrize("fault", ["digest", "payload", "key", "link", "empty", "malformed", "ambiguous"])
def test_damaged_unrelated_or_incomplete_history_is_rejected(school, fault):
    paths, courses, dest = school
    courses.set_status("come2201", "archived")
    current = backup.create_snapshot(paths, dest)
    if fault == "key":
        paths.platform_auth_secret.write_bytes(os.urandom(32))
    claim = record(school)
    file = claim["closure_history"]
    code = "closure_history_invalid"
    if fault == "digest":
        claim["closure_sha256"] = "0" * 64
        code = "closure_digest_mismatch"
    elif fault == "payload":
        obj = json.loads(file.read_bytes())
        obj["events"] = {}
        file.write_bytes(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        claim["closure_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    elif fault == "link":
        file.rename(dest / "external")
        file.symlink_to(dest / "external")
    elif fault in ("empty", "malformed"):
        file.write_bytes(b"" if fault == "empty" else b"[]\n")
        claim["closure_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    elif fault == "ambiguous":
        claim["compare_data_root"] = paths.root
        code = "closure_history_arguments"
    with pytest.raises(SnapshotCheckError) as exc:
        backup.rehearse_restore(current["archive"], sha256=current["sha256"], **claim)
    assert exc.value.code == code


def test_pending_cleanup_cannot_issue_a_record_or_export_by_cli(school):
    paths, courses, _ = school
    courses.set_status("come2201", "archived")
    with courses.state._write() as db:
        db.execute("UPDATE admin_course_privacy_archives SET cleanup_status='pending'")
    with pytest.raises(SnapshotCheckError) as exc:
        issue_history(paths)
    assert exc.value.code == "cleanup_pending"


def test_cli_requires_independent_digest_and_one_reference(tmp_path):
    for group in (["--closure-history", "history.json"], ["--closure-sha256", "0"*64],
                  ["--closure-history", "history.json", "--closure-sha256", "0"*64,
                   "--compare-data-root", str(tmp_path)]):
        for command in ("restore", "rehearse-restore"):
            target = ["--target", str(tmp_path / "new")] if command == "restore" else []
            with pytest.raises(SystemExit) as exc:
                operations_cli.main([command, "backup.tar.gz", "--sha256", "f"*64, *group, *target])
            assert exc.value.code == 2


@pytest.mark.parametrize("location", ["outside", "root", "nested"])
def test_bootstrap_passwords_are_excluded_without_changing_original_or_course_files(school, location):
    paths, _, dest = school
    folder = {"outside": paths.root.parent, "root": paths.root, "nested": paths.root / "private"}[location]
    folder.mkdir(exist_ok=True)
    config = folder / "pilot.csv"
    config.write_text("key,value\ndata_root," + str(paths.root))
    roster = folder / "student_roster.csv"
    roster.write_text("course_key,student_key,password\ncome2201,990001,synthetic-passphrase\n")
    original = roster.read_bytes()
    other = paths.root / "content" / "student_roster.csv"
    other.parent.mkdir(exist_ok=True)
    other.write_text("An intentionally unrelated course file.")
    saved = backup.create_snapshot(paths, dest, config=config)
    with tarfile.open(saved["archive"]) as archive:
        assert "config/student_roster.csv" not in archive.getnames()
        assert all(b"synthetic-passphrase" not in archive.extractfile(m).read() for m in archive if m.isfile())
    assert roster.read_bytes() == original
    reference = paths.root.rename(paths.root.with_name("old"))
    restored = backup.restore_snapshot(saved["archive"], paths.root, sha256=saved["sha256"],
                                        compare_data_root=reference)
    assert not (Path(restored["configuration"]) / roster.name).exists()
    assert (Path(restored["configuration"]) / "pilot.csv").is_file()
    assert other.read_text() == "An intentionally unrelated course file."
    if location != "outside":
        assert not roster.exists()


def test_legacy_backup_checks_roster_digest_but_does_not_install_plaintext(school, tmp_path):
    paths, _, dest = school
    config = tmp_path / "pilot.csv"
    config.write_text("key,value\n")
    saved = backup.create_snapshot(paths, dest, config=config)
    private = tmp_path / "legacy"
    with tarfile.open(saved["archive"]) as archive:
        for member in archive:
            if member.isfile():
                target = private / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
    data = b"student_key,password\n990003,old-test-password\n"
    manifest = json.loads((private / "manifest.json").read_text())
    for name in ["config/student_roster.csv", "data/student_roster.csv"]:
        (private / name).write_bytes(data)
        manifest["files"][name] = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest(), executable=False)
    (private / "manifest.json").write_text(json.dumps(manifest))
    legacy = dest / "legacy.tar.gz"
    with tarfile.open(legacy, "w:gz") as tar:
        for directory in manifest["directories"]:
            (private / directory).mkdir(parents=True, exist_ok=True)
        for name in ["manifest.json", *manifest["directories"], *manifest["files"]]:
            tar.add(private / name, name, recursive=False)
    digest = hashlib.sha256(legacy.read_bytes()).hexdigest()
    reference = paths.root.rename(tmp_path / "previous")
    result = backup.restore_snapshot(legacy, paths.root, sha256=digest, compare_data_root=reference)
    assert result["checks"]["legacy_roster_omitted"] is True
    assert not (Path(result["configuration"]) / "student_roster.csv").exists()
    assert not (paths.root / "student_roster.csv").exists()
    assert hashlib.sha256(legacy.read_bytes()).hexdigest() == digest
