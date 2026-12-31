"""R10.49.49 wheel evidence must be bound to samples and leave scope decisions open."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import wheel_evidence as wheels


OUTPUT = Path(__file__).resolve().parents[3] / "output"
REPORT = OUTPUT / "Autograde-Portal-Inventory-R10.49.49" / "report.json"


def test_reference_pin_checked_before_parsing(tmp_path, monkeypatch):
    monkeypatch.setattr(wheels, "ZipFile", lambda *_: pytest.fail("opened an unverified archive"))
    size = wheels.inventory.INPUTS[wheels.inventory.REFERENCE][2]
    with pytest.raises(ValueError, match="검토 원본"):
        wheels.collect([], tmp_path, b"x" * size)
    with pytest.raises(ValueError, match="다섯"):
        list(wheels._rows([], {}))


def _sample_zip(payload=b"wheel bytes"):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("wheels/" + wheels.ASN1, payload)
    return stream.getvalue()


@pytest.mark.parametrize("fault", ["corrupt_archive", "corrupt_wheel", "symlink", "missing", "wrong_edition"])
def test_local_archive_must_be_bound_before_analyzing_wheel(tmp_path, monkeypatch, fault):
    valid = _sample_zip()
    root = tmp_path.resolve()
    bundle = root / wheels.SAMPLES / "google/ubuntu-amd64.zip"
    bundle.parent.mkdir(parents=True)
    sample = _sample_zip(b"changed wheel") if fault == "corrupt_wheel" else valid
    if fault == "symlink":
        (root / "actual").write_bytes(valid)
        bundle.symlink_to(root / "actual")
    elif fault != "missing":
        bundle.write_bytes(b"not a zip" if fault == "corrupt_archive" else sample)
    monkeypatch.setattr(wheels, "ARCHIVES", {"google/ubuntu-amd64": wheels.digest(sample)})
    if fault in ("corrupt_archive", "symlink", "missing"):
        monkeypatch.setattr(wheels, "ZipFile", lambda *_: pytest.fail("opened an unverified archive"))
    row = dict(evidence=wheels.digest(b"wheel bytes"), targets=["google/ubuntu-amd64"])
    if fault == "wrong_edition":
        row["targets"] = ["standard/ubuntu-amd64"]
    with pytest.raises(ValueError):
        wheels._samples(root, [("component-0252", row, dict(origin=wheels.ASN1), "any")])


def test_clause_count_alone_cannot_identify_the_license():
    with pytest.raises(ValueError, match="BSD"):
        wheels._asn1({"metadata_license": "BSD"}, {"licenses/LICENSE.txt": b"  * Redistributions " * 2}, "")


@pytest.fixture(scope="module")
def originals():
    if not REPORT.is_file() or not (OUTPUT / wheels.inventory.REFERENCE).is_file() or not all(
        (OUTPUT / wheels.SAMPLES / (name + ".zip")).is_file() for name in wheels.ARCHIVES
    ):
        pytest.skip("Provide .49 inventory, .32 reference and historical transfer originals")
    return json.loads(REPORT.read_bytes())["components"], (OUTPUT / wheels.inventory.REFERENCE).read_bytes()


@pytest.mark.parametrize("field", ["targets", "version", "name", "reference_id", "evidence", "note"])
def test_swapped_row_fails_before_reading_bundles(originals, field, monkeypatch):
    components, reference = originals
    copied = deepcopy(components)
    first, second, *_ = [r for r in copied if r["group"] == "python" and r["issues"]]
    first[field] = "0.0" if field == "version" else "other" if field == "name" else second[field]
    monkeypatch.setattr(wheels, "_samples", lambda *_: pytest.fail("read bundle after row change"))
    with pytest.raises(ValueError):
        wheels.collect(copied, OUTPUT, reference)


def test_mismatched_server_notice_fails(originals):
    components, reference = originals
    copied = deepcopy(components)
    next(r for r in copied if r["name"] == "pyasn1-modules")["notices"] = []
    with pytest.raises(ValueError, match="고지 원문"):
        wheels.collect(copied, OUTPUT, reference)


def test_exact_five_wheels_and_candidate_documents(originals):
    components, reference = originals
    rows = wheels.collect(components, OUTPUT)
    encoded = json.dumps(rows)
    assert "/Users/" not in encoded and "/home/" not in encoded
    assert rows == json.loads(encoded)
    assert rows.keys() == wheels.EXPECTED.keys()
    with ZipFile(BytesIO(reference)) as ref:
        for row in rows.values():
            assert not row["live_host_inspected"] and not row["license_review_complete"]
            assert len(row["sample_archives"]) == 2
            for path, pin in row.get("native_notice_sha256", {}).items():
                assert wheels.digest(ref.read(path)) == pin

    mac = rows["component-0235"]
    assert mac["native"]["format"] == "Mach-O arm64" and len(mac["libffi_imports"]) == 18
    assert "/usr/lib/libffi.dylib" in mac["native"]["direct"] and not mac["native_notice_files"]
    assert "workflow_libffi_version" not in mac
    linux = rows["component-0236"]
    assert linux["native"]["format"] == "ELF64 x86-64"
    assert linux["defined_build_symbol"] == "cffistatic_ffi_call"
    assert linux["workflow_libffi_version"] == "3.4.6" and not linux["producer_build_attested"]
    assert (len(linux["matching_file_notices"]), len(linux["native_notice_files"])) == (6, 18)
    for key in ("component-0239", "component-0240"):
        crypto = rows[key]
        assert crypto["openssl"]["version"] == "4.0.3" and crypto["openssl"]["binary_version_marker"]
        assert len(crypto["rust_source_markers"]) == 9 and len(crypto["native_notice_files"]) == 65
        assert crypto["supplier_scope"] == {"excluded": 7, "required": 33, "unspecified": 1}
        assert crypto["verified_files"] == 119
    py = rows["component-0252"]
    assert py["metadata_license"] == "BSD" and py["candidate_expression"] == "BSD-2-Clause"
    assert py["redistribution_conditions"] == 2 and py["verified_files"] == 137
    assert py["notice_sha256"] == wheels.ASN1_NOTICE and "native" not in py
