"""The offline path checks the data behind an otherwise valid manifest."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets

import pytest

from autograde import deployment_backup as backup
from autograde import operations_cli
from autograde.backup_integrity import SnapshotCheckError
from autograde.content_store import ContentService
from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


@pytest.fixture
def school(tmp_path):
    paths = AppPaths(tmp_path / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    backups = tmp_path / "safe"
    backups.mkdir(mode=0o700)
    return paths, courses, backups


def inventory(root):
    return {path.relative_to(root): hashlib.sha256(path.read_bytes()).digest()
            for path in root.rglob("*") if path.is_file()}


def test_rehearsal_cli_returns_only_counts_without_touching_a_live_path_or_running_uploaded_code(school, capsys):
    paths, _, backups = school
    sentinel = paths.root.parent / "never"
    (paths.root / "grade.py").write_text(f"from pathlib import Path\nPath({str(sentinel)!r}).touch()")
    snapshot = backup.create_snapshot(paths, backups, release_id="private-label")
    before = inventory(paths.root.parent)
    args = ["rehearse-restore", snapshot["archive"], "--sha256", snapshot["sha256"],
            "--compare-data-root", str(paths.root)]
    assert operations_cli.main(args) == 0
    output = capsys.readouterr().out
    assert "private-label" not in output and "come2201" not in output and str(paths.root) not in output
    result = json.loads(output)["result"]
    assert result["snapshot_id"] == snapshot["snapshot_id"]
    assert not result["access_review_required"] and not result["access_review_confirmed"]
    assert result["checks"]["submission_history_compared"] is True
    assert result["checks"]["closure_history_compared"] and not result["services_started"] and not result["restored"]
    assert inventory(paths.root.parent) == before and not sentinel.exists()
    assert operations_cli.main(["verify-backup", snapshot["archive"], "--sha256", "0" * 64]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "backup_digest_mismatch"
    assert operations_cli.main(["rehearse-restore", snapshot["archive"], "--sha256", snapshot["sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["checks"]["closure_history_compared"] is False


def test_restore_rejects_mismatched_external_digest_without_installing(school):
    paths, _, backups = school
    saved = backup.create_snapshot(paths, backups)
    paths.root.rename(paths.root.with_name("original"))
    with pytest.raises(SnapshotCheckError) as error:
        backup.restore_snapshot(saved["archive"], paths.root, sha256="f" * 64)
    assert error.value.code == "backup_digest_mismatch"
    assert not paths.root.exists()


def test_operator_must_compare_closures_or_record_independent_review(school, capsys):
    paths, _, backups = school
    saved = backup.create_snapshot(paths, backups)
    paths.root.rename(paths.root.with_name("original"))
    args = ["restore", saved["archive"], "--target", str(paths.root)]
    for partial in [[], ["--sha256", saved["sha256"]], ["--confirm-external-closure-review"]]:
        with pytest.raises(SystemExit) as error:
            operations_cli.main(args + partial)
        assert error.value.code == 2 and not paths.root.exists()
    options = ["--sha256", saved["sha256"], "--confirm-external-closure-review"]
    assert operations_cli.main(["rehearse-restore", saved["archive"], "--sha256", saved["sha256"]]) == 0
    trial = json.loads(capsys.readouterr().out)["result"]
    assert trial["snapshot_id"] == saved["snapshot_id"]
    assert trial["access_review_required"] and not trial["access_review_confirmed"]
    assert trial["checks"]["submission_history_compared"] is False
    before = inventory(paths.root.parent)
    for confirmation, code in [([], "access_review_required"),
                               (["--confirm-access-review", "private-value"], "access_review_mismatch")]:
        assert operations_cli.main(args + options + confirmation) == 1
        output = capsys.readouterr().out
        assert json.loads(output)["error"] == code and "private-value" not in output
        if code == "access_review_required":
            assert all(term in output for term in ("rehearse-restore", "--confirm-access-review", "snapshot_id",
                                                   "교수자", "동의", "성적", "학생별 자료", "좌석 토큰",
                                                   "IDE 작업 저장본", "확장 승인·철회"))
        assert not paths.root.exists() and inventory(paths.root.parent) == before
    assert operations_cli.main(args + options + ["--confirm-access-review", trial["snapshot_id"]]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["external_closure_review_confirmed"]
    assert result["access_review_required"] and result["access_review_confirmed"]
    assert result["checks"]["submission_history_compared"] is False
    assert "공식 제출·점수" in result["warning"]
    assert "자동 대조하지 않았습니다" in result["warning"]
    assert "성적·학생별 자료 공개 철회" in result["warning"]
    assert not result["checks"]["closure_history_compared"]


def test_direct_restore_cannot_skip_operator_checks(school):
    paths, _, backups = school
    saved = backup.create_snapshot(paths, backups)
    reference = paths.root.rename(paths.root.with_name("preserved"))
    for params, code in [
        ({}, "backup_digest_required"),
        ({"compare_data_root": reference}, "backup_digest_required"),
        ({"sha256": saved["sha256"]}, "closure_history_required"),
        ({"sha256": saved["sha256"], "confirm_access_review": saved["snapshot_id"]}, "closure_history_required"),
        ({"sha256": saved["sha256"], "confirm_external_closure_review": True}, "access_review_required"),
    ]:
        with pytest.raises(SnapshotCheckError) as exc:
            backup.restore_snapshot(saved["archive"], paths.root, **params)
        assert exc.value.code == code
        assert not paths.root.exists()


def test_failed_install_rolls_back_restored_config_too(school, monkeypatch):
    paths, _, backups = school
    config = paths.root.parent / "pilot.csv"
    config.write_text("key,value\n")
    saved = backup.create_snapshot(paths, backups, config=config)
    paths.root.rename(paths.root.with_name("original"))
    rename = backup.os.rename

    def failed(source, target):
        if target == paths.root:
            raise OSError("device error")
        rename(source, target)

    monkeypatch.setattr(backup.os, "rename", failed)
    with pytest.raises(OSError, match="device error"):
        backup.restore_snapshot(saved["archive"], paths.root, sha256=saved["sha256"],
                                compare_data_root=paths.root.with_name("original"))
    assert not paths.root.exists()
    assert not list(paths.root.parent.glob("*.restored-config-*"))


@pytest.mark.parametrize("deleted", [False, True])
def test_pre_erasure_snapshot_blocked_even_after_renaming_previous_installation(school, deleted):
    paths, courses, backups = school
    stale = backup.create_snapshot(paths, backups)
    courses.set_status("come2201", "archived")
    if deleted:
        review = courses.deletion_preview("come2201")
        courses.delete_course("come2201", confirm_course="come2201", expected_state=review["expected_state"])
    current = backup.create_snapshot(paths, backups)
    reference = paths.root.with_name("original")
    paths.root.rename(reference)
    before = inventory(reference)
    for method, args in [(backup.rehearse_restore, []), (backup.restore_snapshot, [paths.root])]:
        with pytest.raises(SnapshotCheckError) as error:
            method(stale["archive"], *args, sha256=stale["sha256"], compare_data_root=reference)
        assert error.value.code == "restore_would_revive_data"
        assert not paths.root.exists()
    result = backup.restore_snapshot(current["archive"], paths.root, sha256=current["sha256"], compare_data_root=reference)
    assert result["checks"]["reference_closures"] == 1
    assert inventory(reference) == before


@pytest.mark.parametrize("kind,code", [("wrong-key", "reference_mismatch"), ("wal", "offline_database_required"),
                                       ("pending", "cleanup_pending"), ("missing", "reference_incomplete")])
def test_unverifiable_history_never_means_clear(school, kind, code):
    paths, courses, backups = school
    snapshot = backup.create_snapshot(paths, backups)
    if kind == "wrong-key":
        paths.platform_auth_secret.write_bytes(secrets.token_bytes(32))
    elif kind == "wal":
        Path(str(paths.database) + "-wal").write_bytes(b"pending")
    elif kind == "pending":
        courses.set_status("come2201", "archived")
        with courses.state._write() as db:
            db.execute("UPDATE admin_course_privacy_archives SET cleanup_status='pending'")
        with pytest.raises(SnapshotCheckError):
            backup.create_snapshot(paths, backups)
    else:
        with courses.state._write() as db:
            db.execute("DROP TABLE admin_course_privacy_archives")
    with pytest.raises(SnapshotCheckError) as error:
        backup.rehearse_restore(snapshot["archive"], sha256=snapshot["sha256"], compare_data_root=paths.root)
    assert error.value.code == code


def test_restore_does_not_refresh_age_of_old_backup(school, monkeypatch):
    paths, _, backups = school
    with monkeypatch.context() as patch:
        patch.setattr(backup, "_now", lambda: "2022-09-01T16:23:45Z")
        snapshot = backup.create_snapshot(paths, backups)
    paths.root.rename(paths.root.with_name("previous"))
    backup.restore_snapshot(snapshot["archive"], paths.root, sha256=snapshot["sha256"],
                            compare_data_root=paths.root.with_name("previous"))
    status = json.loads((paths.root / ".operations/backup-status.json").read_text())
    assert status["last_success_at"] == "2022-09-01T16:23:45Z" and status["last_success_at"] != status["attempted_at"]


def test_already_corrupted_class_material_fails_before_backup_is_published(school):
    paths, courses, backups = school
    content = ContentService(courses.state, paths.root / "content")
    item = content.create("come2201", title="Private lesson", instructions="instructions", actor="demo")
    content.upload("come2201", item["collection_id"], revision=item["revision"],
                   path="exercise.py", data=b"print(1)", actor="demo")
    entry = content.object_path("come2201", hashlib.sha256(b"print(1)").hexdigest())
    entry.chmod(0o600)
    entry.write_bytes(b"print(2)")
    with pytest.raises(SnapshotCheckError) as error:
        backup.create_snapshot(paths, backups)
    assert error.value.code == "material_mismatch"
    assert not list(backups.iterdir())


def test_wrong_mfa_key_fails_backup_valid_one_restores_login_but_not_old_browser_session(school):
    paths, _, backups = school
    database = paths.root / "instructor-identities.sqlite3"
    password = secrets.token_hex(20)
    identities = InstructorIdentityStore(database, browser_auth=True)
    identities.initialize()
    identities.create("owner", "관리자", "admin", password)
    identities.check_ready()
    auth = identities.browser
    auth.clock = lambda: 1800000000
    token, _ = auth.login("owner", password)
    seed = auth.begin_enrollment(token)
    session, _ = auth.finish_enrollment(token, totp(seed, 60000000))
    valid = backup.create_snapshot(paths, backups)
    (paths.root / "instructor-mfa.key").write_bytes(secrets.token_bytes(32))
    with pytest.raises(SnapshotCheckError) as error:
        backup.create_snapshot(paths, backups)
    assert error.value.code == "mfa_key_mismatch"
    paths.root.rename(paths.root.with_name("previous"))
    backup.restore_snapshot(valid["archive"], paths.root, sha256=valid["sha256"],
                            confirm_external_closure_review=True, confirm_access_review=valid["snapshot_id"])
    identities = InstructorIdentityStore(database, browser_auth=True)
    identities.check_ready()
    auth = identities.browser
    auth.clock = lambda: 1800000030
    with pytest.raises(PlatformAPIError):
        auth.session(session)
    assert auth.login("owner", password, totp(seed, 60000001))[1] == "full"
