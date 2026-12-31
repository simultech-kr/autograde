"""Verify both editions independently with synthetic wheels and real RECORD checks."""
from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import readiness_native_evidence as native
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution transfer sets require POSIX files")
TARGETS = sorted(f"{edition}/{system}" for edition in native.EDITIONS for system in native.SYSTEMS)


def _wheel(name, system, corrupt):
    prefix = f"{name}-1.0.dist-info/"
    files = {
        prefix + "METADATA": f"Name: {name}\nVersion: 1.0\nLicense: MIT\nProject-URL: Source, https://example.org\n".encode(),
        prefix + "WHEEL": b"Tag: cp312-cp312-example\nGenerator: fixture\n",
        prefix + "LICENSE": b"Example",
        "module.so": (name + system).encode(),
    }
    record = prefix + "RECORD"
    rows = []
    for key, raw in files.items():
        pin = urlsafe_b64encode(sha256(raw).digest()).decode().rstrip("=")
        rows.append(f"{key},sha256={pin},{len(raw)}\n")
    files[record] = ("".join(rows) + record + ",,\n").encode()
    if corrupt:
        files["module.so"] += b"modified"
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for key, raw in files.items():
            archive.writestr(key, raw)
    return data.getvalue()


def _fixture(root, monkeypatch, *, changed=None, corrupt=False):
    # The binary loaders and SBOM reader have separate format-specific tests.
    monkeypatch.setattr(native.lineage, "_elf", lambda raw: dict(
        direct=["libc.so.6"], defined_ffi_samples=sorted(native.lineage.SAMPLES)))
    monkeypatch.setattr(native.lineage, "_mach", lambda raw: dict(direct=["/usr/lib/libffi.dylib"]))
    monkeypatch.setattr(native.lineage, "_sboms", lambda data, prefix, system, raw: (
        {"openssl": {"version": "1.2.3"}}, json.dumps({"platform": system}).encode()))
    transfers, components = {}, []
    for system in native.SYSTEMS:
        targets = [key for key in TARGETS if key.endswith("/" + system)]
        wheels = {}
        for name in sorted(native.NAMES):
            origin = f"{name}-1.0-cp312-cp312-{system.replace('-', '_')}.whl"
            raw = _wheel(name, system, corrupt)
            wheels["wheels/" + origin] = raw
            components.append(dict(group="python", name=name, version="1.0", origin=origin, declared="MIT",
                                   evidence=native.digest(raw), targets=targets.copy(),
                                   notices=[f"notices/{native.digest(b'Example')}.txt"]))
        for target in targets:
            baseline = "R10.49.18-" + target.split("/")[0]
            path = root / (target + ".zip")
            path.parent.mkdir(exist_ok=True)
            with ZipFile(path, "w") as archive:
                archive.writestr("fixture.txt", target)
                for key, raw in wheels.items():
                    archive.writestr(key, raw + b"changed" if target == changed else raw)
            pin = native.digest(path.read_bytes())
            monkeypatch.setitem(native.PACKS, f"{baseline}/{system}", pin)
            transfers[target] = dict(dependency_baseline=baseline, target=system, sha256=pin)
    return dict(schema="autograde.opening-inventory.v1", release=native.handoff.READINESS_RELEASE,
                opening_sha256=native.handoff.READINESS_PINS[native.handoff.READINESS][1],
                components=components, transfers=transfers)


def test_proof_files_bind_both_actual_archives_and_wheel_contents(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch)
    before = json.dumps(report)
    rows, files = native.collect(root, report)
    assert before == json.dumps(report)
    assert json.loads(json.dumps(rows)) == rows and len(rows) == 4
    assert len(files) == 6 and {path for row in rows for path in row["files"]} == files.keys()
    for row in rows:
        assert row["group"] == "python" and row["version"] == "1.0"
        assert row["verified_files"] == 4 and row["summary"] and row["remaining"]
        assert row["bundles"] == {t + ".zip": report["transfers"][t]["sha256"] for t in row["targets"]}
        path, *attachments = row["files"]
        assert path == f"native/{row['name']}-{row['platform']}.json"
        detail = json.loads(files[path])
        assert detail["files"] == attachments and detail["evidence"] == row["evidence"]
        assert str(root).encode() not in files[path]
        if row["name"] == "cryptography":
            assert attachments == [f"native/rust-{row['platform']}.json"]
            assert json.loads(files[attachments[0]])["platform"] == row["platform"]


@pytest.mark.parametrize("target", TARGETS)
def test_changed_wheel_in_one_pinned_transfer_is_not_collapsed(tmp_path, monkeypatch, target):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch, changed=target)
    with pytest.raises(ValueError, match="wheel 지문"):
        native.collect(root, report)


@pytest.mark.parametrize("change", ["zip", "pin", "opening", "scope", "version", "notices", "duplicate", "RECORD"])
def test_pinned_bundle_scope_metadata_and_internal_record(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch, corrupt=change == "RECORD")
    first = report["components"][0]
    if change == "zip":
        (root / (TARGETS[-1] + ".zip")).write_bytes(b"other release")
    elif change == "pin":
        report["transfers"][TARGETS[0]]["sha256"] = "0" * 64
    elif change == "opening":
        report["opening_sha256"] = "0" * 64
    elif change == "scope":
        first["targets"].pop()
    elif change == "version":
        first["version"] = "1.1"
    elif change == "notices":
        first["notices"] = []
    elif change == "duplicate":
        report["components"][1] = first.copy()
    with pytest.raises(ValueError, match="RECORD" if change == "RECORD" else None):
        native.collect(root, report)
