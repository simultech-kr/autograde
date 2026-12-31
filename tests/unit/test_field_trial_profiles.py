"""Offline Ubuntu proof selection. Synthetic receipts here never serve as trial evidence."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu proof verification requires POSIX file identities", allow_module_level=True)

from scripts.portal_update import retry_release

saved = sys.path[:]
try:
    qa = Path(__file__).resolve().parents[1] / "isolated"
    sys.path[:0] = [str(qa / "classroom_vm"), str(qa)]
    import check_field_trial as arm
    from tests.isolated.field_profiles import profile, select_release
finally:
    sys.path[:] = saved


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
NEW = "08ca712571a0"


def test_release_is_explicit_and_never_inferred_from_media(tmp_path):
    parser = ArgumentParser(allow_abbrev=False)
    select_release(parser)
    previous = profile(parser.parse_args([]).release)
    assert previous.RELEASE == "d833beb51633" and arm.protocol().guest.CHECKER_PIN == previous.PINS["arm64"]
    current = profile(parser.parse_args(["--release", NEW]).release)
    folder, kit = arm.inputs(tmp_path, tmp_path, kit=current)
    assert folder.name == "Autograde-Portal-Python-" + NEW
    assert kit.name == current.app.PACKAGE.format("arm64")
    with pytest.raises(ValueError):
        profile("latest")
    with pytest.raises(SystemExit):
        parser.parse_args(["--release", "../other"])


def test_both_clients_keep_independent_anchors():
    old = arm.protocol().guest
    current = profile(NEW)
    new = arm.protocol(current).guest
    assert old.PINS != new.PINS == {ed: retry_release.INSTALLERS[ed, 2] for ed in old.EDITIONS}
    assert old.CHECKER_PIN != new.CHECKER_PIN == current.PINS["arm64"] != current.PINS["amd64"]
    assert old.rehearsal_report is not new.rehearsal_report
    assert old.PINS == arm.protocol().guest.PINS
    assert new._pins(new.CHECKER_PIN)["Autograde-Portal-standard.zip"] == new.PINS["standard"]
    assert old._pins(old.CHECKER_PIN)["Autograde-Portal-standard.zip"] == old.PINS["standard"]


def _schema_sample(edition, checker):
    # Simulate only a JSON shape from historical synthetic reports. Never use
    # a real ZIP or nominate an arbitrary digest for a reusable checker.
    row = json.loads((ASSETS / f"seat116/arm64/{edition}/summary.json").read_bytes())
    package = json.loads((ASSETS / f"seat119/install-{edition}.json").read_bytes())
    for key in ("archive_sha256", "wheel_sha256", "source_commit", "source_files", "release_id"):
        row["trial"][key] = package[key]
    row.update(kit_sha256=checker, archive_sha256=package["archive_sha256"])
    return row


@pytest.mark.parametrize("change", ["older", "unrestored", "one_missing", "physical", "other_cpu", "edited_html"])
def test_retry_receipt_check_is_read_only_and_rejects_mixed_evidence(tmp_path, monkeypatch, change):
    current = profile(NEW)
    client = arm.protocol(current)
    guest = client.guest
    listing = guest.arm.run.sums(guest._pins(guest.CHECKER_PIN))
    monkeypatch.setattr(guest, "manifest", lambda *_: listing)
    monkeypatch.setattr(guest, "boot", lambda *_: pytest.fail("read-only checks must not boot a guest"))
    monkeypatch.setattr(arm, "protocol", lambda kit: client if kit is current else pytest.fail("wrong profile"))
    root = tmp_path.resolve()
    digests = {}
    for edition in guest.EDITIONS:
        row = _schema_sample(edition, guest.CHECKER_PIN)
        parts = guest.files(row)
        folder = root / edition
        folder.mkdir()
        for name, raw in parts.items():
            (folder / name).write_bytes(raw)
        digests[edition] = {k: sha256(v).hexdigest() for k, v in parts.items()}
    receipt = client._receipt(listing, digests)
    (root / "host.json").write_bytes(client._encode(receipt))
    assert arm.verify(root, root, root, kit=current) == receipt
    if change == "one_missing":
        (root / "standard/verified.json").unlink()
    elif change == "edited_html":
        (folder / "RESULT.html").write_text("Changed")
    else:
        if change == "older":
            row = json.loads((ASSETS / "seat116/arm64/google/summary.json").read_bytes())
        elif change == "unrestored":
            row["trial"]["replacement"]["replacement_backup_receipts"] = 80
        elif change == "physical":
            row["trial"]["replacement"]["separate_physical_host"] = True
        else:
            row["architecture"] = "amd64"
        (folder / "summary.json").write_bytes(client._encode(row))
    def existing():
        return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    snapshot = existing()
    with pytest.raises((OSError, ValueError)):
        arm.verify(root, root, root, kit=current)
    assert existing() == snapshot
