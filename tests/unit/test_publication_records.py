"""Negative tests for the lightweight cross-CPU receipt check. No Docker or signing credentials."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import sys

import pytest

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_publication_records as records
finally:
    sys.path[:] = saved


@pytest.fixture
def evidence(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = root / "proof"
    copytree(Path(__file__).resolve().parents[2] / "docs/testing/assets/seat128", folder,
             ignore=lambda parent, files: [file for file in files if not file.endswith(".json")
                                            and (Path(parent) / file).is_file()])
    catalog = root / "synthetic"
    catalog.mkdir()
    rows = []
    for file in sorted((folder / "signed").glob("*/summary.json")):
        report = records.read(file)
        rows.append(dict(audience="institution", name=report["archive"], release=report["release"],
                         size=report["size"], sha256=report["sha256"]))
    obj = dict(artifacts=rows, production_approved=False, schema="autograde.delivery.v1")
    files = records.kit.shared._files(json.dumps(obj).encode())
    for name, raw in files.items():
        (catalog / name).write_bytes(raw)
    profile = replace(records.kit.resolve(records.kit.RELEASE), verification=sha256(files["SHA256SUMS"]).hexdigest())
    monkeypatch.setattr(records.kit, "resolve", lambda release: profile)
    assert records.confirm(catalog, folder)["archives"] == 4
    return catalog, folder


@pytest.mark.parametrize("name,field,value", [
    ("signed/standard-amd64", "scratch_removed", False),
    ("signed/google-arm64", "size", 555),
    ("signed/google-amd64", "wrong_fingerprint_rejected", False),
    ("signed/standard-arm64", "sha256", "0" * 64),
    ("arm64", "base_disks_removed", False),
    ("arm64/vm", "production_approved", True),
    ("arm64/vm", "receipt_sha256", "0" * 64),
])
def test_modified_paired_receipts_cannot_override_other_evidence(evidence, name, field, value):
    catalog, proof = evidence
    for file in ("summary.json", "verified.json"):
        path = proof / name / file
        row = records.read(path)
        if field in row:
            row[field] = value
            path.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        records.confirm(catalog, proof)


def test_other_edition_and_unfinished_cleanup(evidence):
    catalog, folder = evidence
    path = folder / "amd64.json"
    row = records.read(path)
    row["handoff_sha256"]["google"] = row["handoff_sha256"]["standard"]
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        records.confirm(catalog, folder)
    (folder / "arm64/work-remaining").mkdir()
    with pytest.raises(ValueError):
        records.passed(folder / "arm64")


@pytest.mark.parametrize("issue", ["other-course", "first-attempt", "duplicate", "hidden", "stale", "restore",
                                   "counts", "identity", "release", "old-result"])
def test_course_records_do_not_overstate_recovery_or_submission_status(issue):
    profile = records.kit.resolve("ac34029ae9c2")
    proof = Path(__file__).resolve().parents[2] / "docs/testing/assets/seat130/arm64/update.json"
    editions = records.read(proof)["guest_result"]["editions"]
    item = editions["standard"]
    records.course_checks(profile, "standard", "arm64", item)
    edits = {
        "other-course": (item, "archive_sha256", editions["google"]["archive_sha256"]),
        "first-attempt": (item["lesson"], "latest_csv", 100),
        "duplicate": (item["lesson"], "official_counts", [0, 1, 2]),
        "hidden": (item["lesson"], "overview", [[0, 0], [1, 0], [1, 1]]),
        "stale": (item["lesson"], "previous_best", 60),
        "restore": (item["rehearsal"], "restored", True),
        "counts": (item["rehearsal"]["counts"], "receipts", 1),
        "identity": (item["rehearsal"], "identity_compared", False),
        "release": (item, "installer_sha256", records.kit.resolve(records.kit.RELEASE).installer),
        "old-result": (item["lesson"], "published_scores", [60, 100]),
    }
    row, key, value = edits[issue]
    row[key] = value
    with pytest.raises(ValueError):
        records.course_checks(profile, "standard", "arm64", item)
