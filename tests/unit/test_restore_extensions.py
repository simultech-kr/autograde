"""Offline recovery must preserve exactly which VSIX packages each course approved."""
import json
from types import SimpleNamespace

import pytest

from autograde import deployment_backup as backup, extension_distribution
from autograde.backup_integrity import SnapshotCheckError
from autograde.extension_distribution import ExtensionDistribution
from autograde.platform_state import PlatformNotFound, PlatformStateStore
from test_extension_distribution import vsix
from test_restore_rehearsal import inventory, school  # noqa: F401


ACTOR = "synthetic-extension-teacher"


@pytest.fixture
def site(school):
    paths, courses, output = school

    def active(code):
        course = courses.create_course(code=code, name="Synthetic IDE class", year=2026, semester="1")
        return courses.set_status(course["course_key"], "active")["course_key"]

    return SimpleNamespace(
        paths=paths, first=active("ide101"), second=active("ide102"),
        service=ExtensionDistribution(courses.state, paths.root / "ide-extensions"),
        backup=lambda: backup.create_snapshot(paths, output),
    )


def upload(site, course, data, *, publish=False):
    row = site.service.upload(course, data, "synthetic-package.vsix", ACTOR)
    if publish:
        site.service.publish(course, row["release_id"], ACTOR)
    return row["release_id"]


def test_restored_catalog_keeps_shared_packages_separate_approvals_and_drafts(site):
    service, first, second = site.service, site.first, site.second
    shared = vsix()
    old = upload(site, first, shared, publish=True)
    current = upload(site, first, vsix("1.1.0"), publish=True)
    service.withdraw(first, current, ACTOR)
    service.publish(first, current, ACTOR)
    draft = upload(site, first, vsix("1.2.0"))
    linux = upload(site, first, vsix("1.1.0", target="linux-x64"), publish=True)
    other = upload(site, second, shared, publish=True)
    assert len(list(service.root.glob("*.vsix"))) == 4  # Five releases share four files.
    courses = (first, second)
    teacher = {key: service.list_for_instructor(key) for key in courses}
    student = {key: service.list_for_student(key) for key in courses}
    assert {row["release_id"] for row in student[first]} == {current, linux}
    assert [row["release_id"] for row in student[second]] == [other]
    saved = site.backup()
    root = site.paths.root
    reference = root.rename(root.with_name("preserved"))
    before = inventory(reference)
    options = dict(sha256=saved["sha256"], compare_data_root=reference)
    verified = backup.verify_snapshot(saved["archive"], sha256=saved["sha256"])
    trial = backup.rehearse_restore(saved["archive"], **options)
    assert not root.exists()
    restored = backup.restore_snapshot(saved["archive"], root, **options)
    assert inventory(reference) == before
    for reply, compared in ((verified, False), (trial, True), (restored, True)):
        assert reply["checks"]["ide_extension_releases"] == 5
        assert reply["checks"]["ide_extensions_published"] == 3
        assert reply["checks"]["extension_history_compared"] is compared
        assert all(secret not in json.dumps(reply) for secret in (
            ACTOR, first, current, "synthetic-package.vsix", student[first][0]["sha256"]))
    after = ExtensionDistribution(PlatformStateStore(site.paths.database), service.root)
    for key in courses:
        assert after.list_for_instructor(key) == teacher[key]
        assert after.list_for_student(key) == student[key]
    assert after.package_for_student(second, other)[0].read_bytes() == shared
    for denied in (old, draft, other):
        with pytest.raises(PlatformNotFound):
            after.package_for_student(first, denied)


@pytest.mark.parametrize("change", ["first", "approval", "withdraw", "reapprove", "replace", "draft", "course"])
def test_both_restore_paths_refuse_changed_distribution_history(site, change, monkeypatch):
    # Equal clocks ensure withdrawal and reapproval cannot hide behind an unchanged publication row.
    monkeypatch.setattr(extension_distribution, "utc_iso", lambda: "2026-03-02T10:00:00.000000Z")
    service, first, second = site.service, site.first, site.second
    data = vsix()
    if change != "first":
        original = upload(site, first, data, publish=change != "approval")
    if change == "replace":
        replacement = upload(site, first, vsix("1.1.0"))
    if change == "course":
        other = upload(site, second, data)
    saved = site.backup()
    if change in ("withdraw", "reapprove", "course"):
        service.withdraw(first, original, ACTOR)
    if change in ("approval", "reapprove"):
        service.publish(first, original, ACTOR)
    elif change == "first":
        upload(site, first, data, publish=True)
    elif change == "replace":
        service.publish(first, replacement, ACTOR)
    elif change == "draft":
        upload(site, first, vsix("1.1.0"))
    elif change == "course":
        service.publish(second, other, ACTOR)
    root = site.paths.root
    reference = root.rename(root.with_name("preserved"))
    before = inventory(reference)
    for method, args in ((backup.rehearse_restore, ()), (backup.restore_snapshot, (root,))):
        with pytest.raises(SnapshotCheckError) as error:
            method(saved["archive"], *args, compare_data_root=reference, sha256=saved["sha256"])
        assert error.value.code == "extension_history_mismatch"
        assert all(secret not in str(error.value) for secret in (first, second, ACTOR, str(reference)))
        assert not root.exists() and inventory(reference) == before


@pytest.mark.parametrize("damage", [
    "missing", "checksum", "missing_draft", "course", "target", "extension", "absent_approval", "last_action",
])
def test_snapshot_rejects_invalid_package_or_approval_even_with_valid_foreign_keys(site, damage, monkeypatch):
    service, first = site.service, site.first
    release = upload(site, first, vsix(), publish=True)
    path, _ = service.package_for_student(first, release)
    if damage == "missing":
        path.unlink()
    elif damage == "checksum":
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
    elif damage == "missing_draft":
        draft = service.upload(first, vsix("2.0.0"), "draft.vsix", ACTOR)
        (service.root / (draft["sha256"] + ".vsix")).unlink()
    else:
        with service.state._write() as db:
            if damage == "course":
                db.execute("UPDATE ide_extension_desired SET course_key=?", (site.second,))
            elif damage == "target":
                db.execute("UPDATE ide_extension_desired SET target_platform='linux-x64'")
            elif damage == "extension":
                db.execute("UPDATE ide_extension_desired SET extension_id='school.other'")
            elif damage == "absent_approval":
                db.execute("DELETE FROM ide_extension_desired")
            else:
                db.execute("""INSERT INTO ide_extension_audit(release_id, action, actor, recorded_at)
                    SELECT release_id, 'withdrawn', ?, published_at FROM ide_extension_desired""", (ACTOR,))
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(SnapshotCheckError) as error:
        site.backup()
    assert error.value.code == "extension_history_invalid"
    # Simulate an older backup writer so the reader checks a valid outer manifest independently.
    with monkeypatch.context() as previous:
        previous.setattr(backup, "verify_snapshot", lambda *_: None)
        saved = site.backup()
    with pytest.raises(SnapshotCheckError) as error:
        backup.verify_snapshot(saved["archive"], sha256=saved["sha256"])
    assert error.value.code == "extension_history_invalid"
    assert all(secret not in str(error.value) for secret in (first, release, ACTOR, path.name))
