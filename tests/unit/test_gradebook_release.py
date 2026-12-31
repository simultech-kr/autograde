"""Release boundaries and proof reuse for the on-premise gradebook review."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The offline school-server kit requires POSIX.", allow_module_level=True)

from scripts import build_gradebook_update as kit


@pytest.fixture
def records(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_gradebook_records
    return check_gradebook_records


@pytest.mark.parametrize("alter", ["build", "rename", "extra", "missing", "unchanged"])
def test_only_the_reviewed_gradebook_sources_may_change(records, alter):
    release = records.release
    old = {"installation": dict.fromkeys(release.CHANGED | {"unchanged.py"}, "old"), "build": {"tool.py": "same"}}
    now = deepcopy(old)
    now["installation"].update(dict.fromkeys(release.CHANGED, "new"))
    assert release._delta(old, now) == sorted(release.CHANGED)
    left = now["installation"]
    if alter == "build":
        now["build"]["tool.py"] = "modified"
    elif alter == "rename":
        left["moved.py"] = left.pop("unchanged.py")
    elif alter == "extra":
        left["unchanged.py"] = "modified"
    elif alter == "missing":
        left.pop("unchanged.py")
    else:
        left[sorted(release.CHANGED)[0]] = "old"
    with pytest.raises(ValueError):
        release._delta(old, now)


def test_offline_zip_uses_the_four_reviewed_files_and_never_overwrites(tmp_path):
    folder = tmp_path / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    out = tmp_path / name
    before = out.read_bytes()
    assert sha256(before).hexdigest() == digest and kit.pack(folder, check=True) == (digest, name)
    with ZipFile(out) as package:
        assert package.namelist() == sorted(kit.FOLDER + "/" + f for f in ("START.html", "Mac.html", kit.NAME, "SHA256SUMS"))
        for path in folder.iterdir():
            assert package.read(kit.FOLDER + "/" + path.name) == path.read_bytes()
    with pytest.raises((OSError, ValueError)):
        kit.pack(folder)
    assert before == out.read_bytes()
    out.write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    out.write_bytes(before)
    (folder / "notes.txt").write_text("do not distribute")
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    assert before == out.read_bytes()


@pytest.mark.parametrize("path,value", [
    ("operator_zip", "standard"), ("mode", "upgrade"), ("archive_sha256", "0" * 64),
    ("previous_best", [60, 100]), ("checked_exports", ["latest"]), ("production_approved", True),
    ("gradebook_recovery.versions", [1, 2]), ("gradebook_recovery.hidden_columns_excluded", False),
    ("gradebook_recovery.private_draft_preserved", False), ("ide_revocation_preserved", False),
    ("google_connection.student_remains_active", False), ("scratch_removed", None), ("routes", []),
])
def test_reject_incomplete_or_mixed_records(records, path, value):
    row = records._load("replace-google")
    assert records.verify(row, "replace", "google")[0] > 0
    target = row
    *parents, name = path.split(".")
    for key in parents:
        target = target[key]
    target[name] = value
    with pytest.raises(ValueError):
        records.verify(row, "replace", "google")


def test_reject_non_unique_proof_and_release_approval(tmp_path, monkeypatch, records):
    monkeypatch.setattr(records, "PROOF", tmp_path)
    for payload in ('{"production_approved":true}', '{"production_approved":false,"passed":false,"passed":true}'):
        (tmp_path / "sample.json").write_text(payload)
        with pytest.raises(ValueError):
            records._load("sample")


@pytest.mark.parametrize("path,value", [
    ("pending_draft_refusals", ["rollback-plan"]), ("updater_sha256", "0" * 64),
    ("upgrade.after", kit.release.COMMITS[1][:12]), ("upgrade.proxy_changed", True),
    ("rollback.before", kit.release.COMMITS[1][:12]), ("rollback.stale_backup_rejected", False),
    ("rollback.preservation.submission_receipts", 2), ("rollback.preservation.report_revisions", 0),
])
def test_reject_partial_upgrade_or_wrong_rollback(records, path, value):
    row = records._load("upgrade-standard")
    assert records.verify(row, "upgrade", "standard")[0] > 0
    target = row
    *parents, name = path.split(".")
    for key in parents:
        target = target[key]
    target[name] = value
    with pytest.raises(ValueError):
        records.verify(row, "upgrade", "standard")
