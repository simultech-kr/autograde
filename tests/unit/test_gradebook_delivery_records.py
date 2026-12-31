"""Replay and mutate public intake and field reports. No Docker, browser or customer data."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX receipts", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
previous = sys.path[:]
try:
    here = ROOT / "tests/isolated"
    sys.path[:0] = [str(here), str(here / "classroom_vm")]
    import check_gradebook_delivery as records
finally:
    sys.path[:] = previous


@pytest.mark.parametrize("arch", records.ARCH)
def test_signed_intake(arch):
    records.intake(records.read("intake-" + arch), arch)


@pytest.mark.parametrize("key,value", [
    ("publisher_verified", True), ("institutional_approval", True), ("temporary_removed", 1),
    ("production_approved", 0), ("machine", "arm64"), ("installed", True),
    ("bundle_sha256", "bad"), ("desk_sha256", "bad"), ("arch", "arm64"),
])
def test_misleading_intake_rejected(key, value):
    with pytest.raises(ValueError):
        records.intake({**records.read("intake-amd64"), key: value}, "amd64")


@pytest.mark.parametrize("key,value", [
    ("initial_manifest", "wrong"), ("initial_files", 499), ("overwrite_refused", False),
    ("wrong_fingerprint_refused", False), ("original_unchanged", False), ("prepared_files", 6),
])
def test_incomplete_handoff(key, value):
    data = records.read("intake-arm64")
    data["editions"]["google"][key] = value
    with pytest.raises(ValueError):
        records.intake(data, "arm64")


@pytest.mark.parametrize("invalid", [b'{"passed":true,"passed":true}', b'{"passed":NaN}', b'{"passed":Infinity}'])
def test_noncanonical_numbers_and_duplicates(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(records, "PROOF", tmp_path)
    (tmp_path / "a.json").write_bytes(invalid)
    with pytest.raises(ValueError):
        records.read("a")


@pytest.mark.parametrize("upgrade", [False, True])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_field_runs(upgrade, edition):
    row = records.read(("change-" if upgrade else "site-") + edition)
    assert records.field(row, edition, upgrade) > 0
    with pytest.raises(ValueError):
        records.field({**row, "temporary_file_bytes": 1}, edition, upgrade)


def resign_for_comparison(row):
    # A locally recalculated checksum must not make an impossible result valid.
    payload = {k: v for k, v in row.items() if k not in ("scratch_removed", "result_sha256")}
    row["result_sha256"] = sha256(records._encoded(payload)).hexdigest()


@pytest.mark.parametrize("path,value", [
    (("report_partial", "https"), []), (("report_partial", "internal"), ["api_route"]),
    (("report_previous", "installation"), "verified"), (("report_live", "production_approved"), True),
    (("report_recovered", "routes"), "not_checked"), (("kit", "cli_sha256"), "wrong"),
    (("upgrade", "backup_checks"), 1), (("https_api_status",), 200), (("partial_advice",), 1),
    (("active_unchanged",), False), (("scratch_removed",), False), (("trial",), "install"),
])
def test_site_failure_cannot_be_promoted(path, value):
    row = records.read("change-standard")
    obj = row
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    resign_for_comparison(row)
    with pytest.raises(ValueError):
        records.field(row, "standard", True)


def test_guides_and_images():
    records.guides()


def test_site_kit_rebuild_refusal_and_drift(tmp_path):
    folder = tmp_path.resolve() / records.site.FOLDER
    first = records.site.build(folder)
    assert first["zip_sha256"] == records.SITE
    assert records.site.build(folder, check=True) == first
    with pytest.raises(ValueError):
        records.site.build(folder)
    archive = folder.with_suffix(".zip")
    archive.write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        records.site.build(folder, check=True)
    assert archive.read_bytes() == b"unexpected"
    archive.unlink()
    with pytest.raises(OSError):
        records.site.build(folder, check=True)
    assert not archive.exists()


def test_ubuntu_saved_reports_without_a_vm():
    assert records.linux("arm64") > 48 << 30
