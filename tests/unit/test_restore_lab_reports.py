"""Offline recovery must keep the student's history, not just formal submissions."""
import json

import pytest

from autograde import deployment_backup as backup, lab_reports, report_git
from autograde.backup_integrity import SnapshotCheckError
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from test_backup_health import _publish, publish  # noqa: F401
from test_lab_reports import (  # noqa: F401
    COURSE, RELEASE, SOURCE, call, classroom, configure, form, grant, login, result, room, save, submit,
)
from test_quiz_restore_integrity import reject
from test_restore_submission_history import compare, copy, mismatch


@pytest.fixture
def lab(room, tmp_path):
    create_or_load_auth_secret(room.admin.paths.platform_auth_secret)
    folder = tmp_path / "vault"
    folder.mkdir(mode=0o700)
    room.backup = lambda: backup.create_snapshot(room.admin.paths, folder)
    return room


def draft(lab, text, *, sid=None):
    current = result(call(lab))
    blocks = current["blocks"]
    blocks[0]["markdown"] = text
    blocks[1]["evidence"] = dict(kind="browser", source="print(input())", stdin="private marker",
                                 stdout="private marker\n")
    if sid:
        blocks[2]["evidence"] = dict(kind="submission", submission_id=sid)
    return result(save(lab, blocks, base=current["head"]))


@pytest.mark.parametrize("change", ["first", "revision", "template", "disable", "object"])
def test_restore_refuses_lost_student_work_and_disabled_template(lab, change):
    if change != "first":
        draft(lab, "private marker")
    saved = lab.backup()
    if change in ("first", "revision"):
        draft(lab, "latest text")
    elif change == "object":
        with lab.admin.state._write() as db:
            db.execute("UPDATE lab_report_objects SET compressed=X'1234'")
    else:
        configure(lab, enabled=change != "disable", title="Revised instructions")
    reject(lab.admin, saved, "report_history_mismatch")


def test_offline_verification_rejects_damaged_older_revision(lab, monkeypatch):
    first = draft(lab, "private marker")
    draft(lab, "latest text")
    with lab.admin.state._write() as db:
        db.execute("UPDATE lab_report_objects SET compressed=X'1234' WHERE oid=?", (first["commit"],))
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    with pytest.raises(SnapshotCheckError) as error:
        lab.backup()
    assert error.value.code == "report_history_invalid"
    assert "private marker" not in str(error.value)
    with monkeypatch.context() as previous:
        previous.setattr(backup, "verify_snapshot", lambda *_: None)
        old = lab.backup()
    with pytest.raises(SnapshotCheckError) as error:
        backup.verify_snapshot(old["archive"], sha256=old["sha256"])
    assert error.value.code == "report_history_invalid"


def test_restored_disabled_report_keeps_all_versions_and_exact_evidence(lab):
    grant(lab)
    sid = submit(lab, form(lab)).body["result"]["submission_id"]
    first = draft(lab, "first value", sid=sid)
    configure(lab, title="Changed after first draft")
    last = draft(lab, "second value", sid=sid)
    configure(lab, enabled=False)
    state, root = lab.admin.state, lab.admin.paths.root
    with state._connection() as db:
        student, scope = db.execute("SELECT student_id, scope FROM lab_report_revisions").fetchone()
        export = report_git.export_zip(db, scope, last["commit"])
    saved = lab.backup()
    reference = root.rename(root.with_name("reference"))
    opts = dict(sha256=saved["sha256"], compare_data_root=reference)
    alone = backup.verify_snapshot(saved["archive"], sha256=saved["sha256"])
    assert alone["checks"]["report_history_compared"] is False
    trial = backup.rehearse_restore(saved["archive"], **opts)
    restored = backup.restore_snapshot(saved["archive"], root, **opts)
    for response in (trial, restored):
        assert response["checks"]["report_history_compared"] is True
        assert response["checks"]["report_templates"] == 3
        assert response["checks"]["report_revisions"] == 2
        assert all(secret not in json.dumps(response) for secret in ("private marker", sid, first["commit"], scope))
    after = PlatformStateStore(state.database)
    assert lab_reports.setting(after, COURSE, RELEASE)["enabled"] is False
    for before in (first, last):
        report = lab_reports.inspect_report(after, COURSE, RELEASE, student, before["commit"])
        assert report["blocks"] == before["blocks"]
        assert report["template_version"] == 1
        assert report["blocks"][2]["evidence"]["source"].encode() == SOURCE
    with after._connection() as db:
        assert export == report_git.export_zip(db, scope, last["commit"])


@pytest.mark.parametrize("file", ["blocks/part_1.md", "evidence/part_2.in", "evidence/part_2.out",
                                  "evidence/part_3.py", "report.md", "report.json", "extra.py"])
def test_consistent_git_objects_are_insufficient_if_report_or_source_disagree(lab, file):
    grant(lab)
    sid = submit(lab, form(lab)).body["result"]["submission_id"]
    draft(lab, "private marker", sid=sid)
    with lab.admin.state._write() as db:
        scope, head, saved_at = db.execute("SELECT scope,commit_id,saved_at FROM lab_report_revisions").fetchone()
        files = report_git.read(db, scope, head)
        if file == "report.json":
            doc = json.loads(files[file])
            doc["blocks"][2]["evidence"]["score"] = 88
            files[file] = lab_reports._json(doc).encode()
        else:
            files[file] = b"changed"
        db.execute("DELETE FROM lab_report_objects")
        changed = report_git.write(db, scope, files, parent=None, timestamp=saved_at, message="Save report v1")
        db.execute("UPDATE lab_report_revisions SET commit_id=?", (changed,))
        assert report_git.read(db, scope, changed) == files
    with pytest.raises(SnapshotCheckError) as error:
        lab.backup()
    assert error.value.code == "report_history_invalid"
    assert all(value not in str(error.value) for value in ("private marker", scope, head, sid, file))


@pytest.mark.parametrize("change", [
    "UPDATE lab_report_revisions SET template_version=8",
    "UPDATE lab_report_templates SET enabled=0",
    "UPDATE lab_report_templates SET blocks_json='invalid JSON'",
    "UPDATE lab_report_revisions SET content_id='not-the-content'",
    "DELETE FROM lab_report_revisions WHERE version=1",
    "DELETE FROM lab_report_revisions",
    "DROP TABLE lab_report_templates",
    "INSERT INTO lab_report_objects VALUES ('orphan','orphan',X'0102')",
])
def test_invalid_report_must_not_be_backed_up(lab, change):
    draft(lab, "first")
    draft(lab, "second")
    with lab.admin.state._write() as db:
        db.execute(change)
    with pytest.raises(SnapshotCheckError) as error:
        lab.backup()
    assert error.value.code == "report_history_invalid"


def test_upgrade_with_empty_tables_preserves_the_original_receipt(lab, tmp_path):
    state = lab.admin.state
    with state._write() as db:
        db.execute("DELETE FROM lab_report_templates")
    saved = lab.backup()
    assert "report_templates" not in backup.verify_snapshot(saved["archive"])["checks"]
    empty = copy(state.database, tmp_path / "empty")
    with state._write() as db:
        for table in ("lab_report_templates", "lab_report_revisions", "lab_report_objects"):
            db.execute(f"DROP TABLE {table}")
    compare(empty, state.database)
    compare(state.database, empty)
    old = copy(state.database, tmp_path / "original")
    with state._write() as db:
        lab_reports.initialize(db)
    configure(lab)
    draft(lab, "private marker")
    mismatch(old, state.database, "report_history_mismatch")


def test_another_enrolled_student_cannot_inherit_exact_submission_evidence(lab):
    grant(lab)
    sid = submit(lab, form(lab)).body["result"]["submission_id"]
    draft(lab, "first", sid=sid)
    login(lab.portal, key="990002")
    with lab.admin.state._write() as db:
        student = db.execute("SELECT id FROM platform_students WHERE student_key='990002'").fetchone()[0]
        assert db.execute("SELECT 1 FROM platform_enrollments WHERE student_id=? AND course_key=?",
                          (student, COURSE)).fetchone()
        db.execute("UPDATE platform_enrollments SET active=0 WHERE student_id<>?", (student,))
    # A legitimate account suspension does not discard the original work.
    lab.backup()
    with lab.admin.state._write() as db:
        db.execute("UPDATE lab_report_revisions SET student_id=?", (student,))
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    with pytest.raises(SnapshotCheckError) as error:
        lab.backup()
    assert error.value.code == "report_history_invalid" and sid not in str(error.value)


def test_preserved_content_cannot_mask_a_broken_parent_link(lab):
    draft(lab, "first")
    draft(lab, "second")
    with lab.admin.state._write() as db:
        scope, head, when = db.execute(
            "SELECT scope,commit_id,saved_at FROM lab_report_revisions WHERE version=2").fetchone()
        files = report_git.read(db, scope, head)
        db.execute("DELETE FROM lab_report_objects WHERE oid=?", (head,))
        changed = report_git.write(db, scope, files, parent=None, timestamp=when, message="Save report v2")
        db.execute("UPDATE lab_report_revisions SET commit_id=? WHERE version=2", (changed,))
        assert report_git.read(db, scope, changed) == files
    with pytest.raises(SnapshotCheckError) as error:
        lab.backup()
    assert error.value.code == "report_history_invalid"
