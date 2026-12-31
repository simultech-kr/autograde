"""Unsubmitted IDE work must survive an offline restore, including earlier retained versions."""
from datetime import timedelta
from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from autograde import backup_checkpoints, deployment_backup as backup
from autograde.backup_integrity import SnapshotCheckError
from autograde.learning_checkpoints import LearningCheckpointStore
from autograde.platform_bundle import BundleStore
from autograde.platform_service import PlatformAPIError
from autograde.settings import AppPaths
from test_backup_health import _publish, classroom, enabled, lesson, publish  # noqa: F401
from test_python_web_submission import COURSE, KEY, RELEASE
from test_restore_rehearsal import inventory


@pytest.fixture
def ide(lesson, tmp_path):
    service = lesson.room.service
    credential = service.state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    _, claim = service.create_authenticated_assignment_claim(credential, RELEASE)
    device = service.create_device_authorization({"device_name": "synthetic IDE"})
    code = {"device_code": device["device_code"]}
    service.redeem_assignment_claim({"claim_code": claim, **code})
    token = service.exchange_device_authorization(code)["access_token"]
    source = tmp_path / "editor"
    source.mkdir()
    return SimpleNamespace(service=service, token=token, store=service._checkpoint_store(),
                           scope=service._checkpoint_owner(token, RELEASE), source=source,
                           uploads=BundleStore(tmp_path / "uploads"), root=lesson.paths.root,
                           backup=lesson.backup, start=service._aware_now())


def save(ide, number):
    (ide.source / "main.py").write_text(f"print('private marker {number}')\n")
    bundle = ide.uploads.create_from_directory(ide.source, kind="submission").path.read_bytes()
    ide.service._now = lambda: ide.start + timedelta(seconds=30 * number)
    reply = ide.service.save_learning_checkpoint(
        ide.token, f"synthetic-save-{number}", RELEASE, BytesIO(bundle), len(bundle))
    assert not reply["replayed"]
    return reply["checkpoint"], bundle


def rejected_first_upload(ide):
    data = b"invalid classroom upload"
    with pytest.raises(PlatformAPIError) as error:
        ide.service.save_learning_checkpoint(
            ide.token, "synthetic-rejected-upload", RELEASE, BytesIO(data), len(data))
    assert (error.value.status, error.value.code) == (422, "invalid_bundle")
    owner, = ide.store.root.iterdir()
    assert not (owner / "index.json").exists()
    archives = owner / "archives"
    assert archives.is_dir() and not archives.is_symlink() and not list(archives.iterdir())
    return archives


def test_backup_after_rejected_first_upload_preserves_an_empty_history(ide):
    archives = rejected_first_upload(ide)
    saved = ide.backup()
    trial = backup.rehearse_restore(saved["archive"], sha256=saved["sha256"], compare_data_root=ide.root)
    assert trial["checks"]["learning_checkpoints"] == 0
    assert trial["checks"]["checkpoint_history_compared"] is True
    assert archives.is_dir() and not list(archives.iterdir())
    first, _ = save(ide, 1)
    assert first["version"] == 1
    with pytest.raises(SnapshotCheckError) as error:
        backup.rehearse_restore(saved["archive"], sha256=saved["sha256"], compare_data_root=ide.root)
    assert error.value.code == "checkpoint_history_mismatch"


def damage_empty_owner(archives, damage, tmp_path):
    if damage == "symlink":
        archives.rmdir()
        target = tmp_path / "other-empty-folder"
        target.mkdir()
        archives.symlink_to(target, target_is_directory=True)
    elif damage == "file":
        archives.rmdir()
        archives.touch()
    elif damage == "git_ref":
        ref = archives.parent / "source.git" / "refs" / "checkpoints" / "orphan"
        ref.parent.mkdir(parents=True)
        ref.write_text("a" * 40)
    elif damage == "subfolder":
        (archives / "empty").mkdir()
    else:
        assert damage == "content"
        (archives / ".unexpected").touch()


@pytest.mark.parametrize("damage", ["symlink", "file", "git_ref", "subfolder", "content"])
def test_empty_history_rejects_untracked_work_and_aliases(ide, tmp_path, damage):
    archives = rejected_first_upload(ide)
    damage_empty_owner(archives, damage, tmp_path)
    with pytest.raises(SnapshotCheckError) as error:
        backup_checkpoints.inspect_checkpoints(AppPaths(ide.root), None)
    assert error.value.code == "checkpoint_history_invalid"


@pytest.mark.parametrize("packed", [False, True])
def test_offline_restore_keeps_every_retained_ide_version(ide, monkeypatch, packed):
    monkeypatch.setattr(LearningCheckpointStore, "MAX_VERSIONS", 2)
    save(ide, 1)
    second = save(ide, 2)
    third = save(ide, 3)
    history = ide.service.list_learning_checkpoints(ide.token, RELEASE)
    assert history["checkpoints"] == [third[0], second[0]]
    if packed:
        loose = ide.backup()
        owner, = ide.store.root.iterdir()
        repo = owner / "source.git"
        ide.store._git(repo, "repack", "-ad")
        ide.store._git(repo, "pack-refs", "--all")
        assert list((repo / "objects" / "pack").glob("*.pack"))
        assert not (repo / "refs" / "checkpoints" / second[0]["checkpoint_id"]).exists()
        # Repacking does not change what a student can recover from the older backup.
        compared = backup.rehearse_restore(loose["archive"], sha256=loose["sha256"], compare_data_root=ide.root)
        assert compared["checks"]["checkpoint_history_compared"] is True
    saved = ide.backup()
    # A different seat looked for earlier work after the backup, without saving anything.
    assert ide.store.history(**(ide.scope | {"student_identity": "f" * 64}))["latest"] is None
    assert len(list(ide.store.root.glob("*/owner.json"))) == 2
    assert len(list(ide.store.root.glob("*/index.json"))) == 1
    reference = ide.root.rename(ide.root.with_name("preserved"))
    before = inventory(reference)
    options = dict(sha256=saved["sha256"], compare_data_root=reference)
    verified = backup.verify_snapshot(saved["archive"], sha256=saved["sha256"])
    trial = backup.rehearse_restore(saved["archive"], **options)
    assert not ide.root.exists()
    restored = backup.restore_snapshot(saved["archive"], ide.root, **options)
    for response, compared in ((verified, False), (trial, True), (restored, True)):
        assert response["checks"]["learning_checkpoints"] == 2
        assert response["checks"]["checkpoint_history_compared"] is compared
        assert all(secret not in json.dumps(response) for secret in (
            "private marker", ide.scope["student_identity"], third[0]["checkpoint_id"], second[0]["git_commit"]))
    assert inventory(reference) == before
    store = LearningCheckpointStore(ide.store.root, ide.uploads)
    assert store.history(**ide.scope) == history
    for item, bundle in (third, second):
        path, metadata = store.download(**ide.scope, checkpoint_id=item["checkpoint_id"])
        assert metadata == item and path.read_bytes() == bundle
        repo = path.parent.parent / "source.git"
        ref = "refs/checkpoints/" + item["checkpoint_id"]
        assert store._git(repo, "rev-parse", ref).decode().strip() == item["git_commit"]
        assert store._git(repo, "show", ref + ":main.py") == f"print('private marker {item['version']}')\n".encode()


def test_repeated_content_with_new_request_key_does_not_change_recoverable_work(ide):
    item, bundle = save(ide, 1)
    saved = ide.backup()
    repeated = ide.service.save_learning_checkpoint(
        ide.token, "another-autosave-request", RELEASE, BytesIO(bundle), len(bundle))
    assert repeated["replayed"] and repeated["checkpoint"] == item
    assert ide.service.list_learning_checkpoints(ide.token, RELEASE)["checkpoints"] == [item]
    owner, = ide.store.root.iterdir()
    assert len(json.loads((owner / "index.json").read_bytes())["keys"]) == 2
    trial = backup.rehearse_restore(saved["archive"], sha256=saved["sha256"], compare_data_root=ide.root)
    assert trial["checks"]["learning_checkpoints"] == 1
    assert trial["checks"]["checkpoint_history_compared"] is True


@pytest.mark.parametrize("change", ["first", "newer", "removed", "replaced", "retention"])
def test_restore_refuses_to_lose_or_reintroduce_work(ide, monkeypatch, change):
    if change == "retention":
        monkeypatch.setattr(LearningCheckpointStore, "MAX_VERSIONS", 1)
    if change != "first":
        save(ide, 1)
    saved = ide.backup()
    if change in ("removed", "replaced"):
        owner, = ide.store.root.iterdir()
        owner.rename(ide.root.parent / "previous-owner")
    if change != "removed":
        item, _ = save(ide, 2)
        if change == "replaced":
            # Same owner, version number, file count and length, different student work.
            assert item["version"] == 1
    reference = ide.root.rename(ide.root.with_name("preserved"))
    before = inventory(reference)
    for method, args in ((backup.rehearse_restore, ()), (backup.restore_snapshot, (ide.root,))):
        with pytest.raises(SnapshotCheckError) as error:
            method(saved["archive"], *args, sha256=saved["sha256"], compare_data_root=reference)
        assert error.value.code == "checkpoint_history_mismatch"
        assert not ide.root.exists() and inventory(reference) == before


@pytest.mark.parametrize("damage", [
    "missing_index", "invalid_index", "missing_archive", "altered_archive", "missing_ref", "wrong_ref",
    "missing_blob", "invalid_owner", "wrong_assignment", "alternates", "different_tree",
])
def test_damaged_history_rejected_even_if_outer_archive_matches(ide, monkeypatch, damage):
    earlier, _ = save(ide, 1)
    latest, _ = save(ide, 2)
    owner, = ide.store.root.iterdir()
    index = owner / "index.json"
    archive = owner / "archives" / (earlier["archive_sha256"] + ".tar.gz")
    repo = owner / "source.git"
    ref = repo / "refs" / "checkpoints" / earlier["checkpoint_id"]
    if damage == "missing_index":
        index.unlink()
    elif damage == "invalid_index":
        ledger = json.loads(index.read_bytes())
        ledger["checkpoints"][-1]["version"] = ledger["version"]
        index.write_text(json.dumps(ledger))
    elif damage == "missing_archive":
        archive.unlink()
    elif damage == "altered_archive":
        payload = bytearray(archive.read_bytes())
        payload[-1] ^= 1
        archive.chmod(0o600)
        archive.write_bytes(payload)
    elif damage == "missing_ref":
        ref.unlink()
    elif damage == "wrong_ref":
        ref.write_text(latest["git_commit"] + "\n")
    elif damage == "different_tree":
        # Plausible commit and ref, but its source no longer matches the older TAR.
        tree = ide.store._git(repo, "rev-parse", latest["git_commit"] + "^{tree}").decode().strip()
        message = ("Learning checkpoint " + earlier["checkpoint_id"] + "\n").encode()
        commit = ide.store._git(repo, "commit-tree", tree, data=message).decode().strip()
        ref.write_text(commit + "\n")
        ledger = json.loads(index.read_bytes())
        ledger["checkpoints"][-1]["git_commit"] = commit
        index.write_text(json.dumps(ledger))
    elif damage == "missing_blob":
        # Keep both Git commits, refs, and the archives intact. Lose only the older source.
        oid = ide.store._git(repo, "rev-parse", earlier["git_commit"] + ":main.py").decode().strip()
        (repo / "objects" / oid[:2] / oid[2:]).unlink()
    elif damage == "invalid_owner":
        (owner / "owner.json").write_text('{"course_key":')
    elif damage == "wrong_assignment":
        (owner / "owner.json").write_text(json.dumps(dict(course_key=COURSE, assignment_id="another-exercise")))
    elif damage == "alternates":
        other = ide.root.parent / "other-synthetic-objects"
        other.mkdir()
        info = repo / "objects" / "info"
        info.mkdir(exist_ok=True)
        (info / "alternates").write_text(str(other) + "\n")
    with pytest.raises(SnapshotCheckError) as error:
        ide.backup()
    assert error.value.code == "checkpoint_history_invalid"
    # Simulate an older writer that validated the outer inventory alone.
    with monkeypatch.context() as previous:
        previous.setattr(backup, "verify_snapshot", lambda *_: None)
        saved = ide.backup()
    with pytest.raises(SnapshotCheckError) as error:
        backup.verify_snapshot(saved["archive"], sha256=saved["sha256"])
    assert error.value.code == "checkpoint_history_invalid"
    assert all(value not in str(error.value) for value in (
        owner.name, earlier["checkpoint_id"], earlier["archive_sha256"], earlier["git_commit"], "private marker"))


def test_legacy_ledger_and_nested_executable_tree_can_be_verified(ide):
    folder = ide.source / "과제"
    folder.mkdir()
    executable = folder / "run.py"
    executable.write_text("print('local fixture')\n")
    executable.chmod(0o755)
    (ide.source / "과제.txt").write_text("fixture\n")
    save(ide, 1)
    owner, = ide.store.root.iterdir()
    (owner / "owner.json").unlink()
    saved = ide.backup()
    trial = backup.rehearse_restore(saved["archive"], sha256=saved["sha256"], compare_data_root=ide.root)
    assert trial["checks"]["checkpoint_history_compared"] is True
    assert trial["checks"]["learning_checkpoints"] == 1


def test_rehearsal_reports_distinguish_lost_code_and_revoked_extension(ide, lesson, tmp_path, capsys):
    from autograde.extension_distribution import ExtensionDistribution
    from test_extension_distribution import vsix
    from test_recovery_report import run

    catalog = ExtensionDistribution(ide.service.state, ide.root / "ide-extensions")
    release = catalog.upload(COURSE, vsix(), "private.vsix", "staff")["release_id"]
    catalog.publish(COURSE, release, "staff")
    first, _ = save(ide, 1)
    old = ide.backup()
    save(ide, 2)
    assert run(capsys, lesson, old, tmp_path / "lost.html")["error"] == "checkpoint_history_mismatch"
    approved = ide.backup()
    catalog.withdraw(COURSE, release, "staff")
    assert run(capsys, lesson, approved, tmp_path / "revoked.html")["error"] == "extension_history_mismatch"
    latest = ide.backup()
    target = tmp_path / "current.html"
    run(capsys, lesson, latest, target, ok=True)
    run(capsys, lesson, latest, tmp_path / "uncompared.html", ok=True, compare=False)
    html = target.read_text()
    assert "검증한 버전 2건" in html and "등록 VSIX 1건 중 배포 승인 0건" in html
    for page in tmp_path.glob("*.html"):
        assert all(secret not in page.read_text() for secret in (
            first["checkpoint_id"], first["git_commit"], "private.vsix", release, ide.token))
    assert "대조 미확인" in (tmp_path / "uncompared.html").read_text()
