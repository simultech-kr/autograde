"""Check actual loader metadata, release binding and native evidence without executing wheels."""
from base64 import urlsafe_b64encode
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_wheel_lineage as evidence
finally:
    sys.path.pop(0)


def test_macho_dependencies_ignore_own_name_and_decoy_strings():
    def command(kind, name):
        entry = (name + b"\0").ljust(32, b"\0")
        return struct.pack("<6I", kind, 24 + len(entry), 24, 0, 0, 0) + entry

    records = command(13, b"not-a-dependency.dylib") + command(12, b"/usr/lib/libffi.dylib")
    header = struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 6, 2, len(records), 0, 0)
    data = header + records
    assert evidence._mach(data + b"/fake.dylib\0")["direct"] == ["/usr/lib/libffi.dylib"]
    for damaged in [data[:-1], data[:36] + b"\0\0\0\0" + data[40:], b"!" + data[1:]]:
        with pytest.raises(ValueError):
            evidence._mach(damaged)


def elf():
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HH", header, 16, 3, 62)
    struct.pack_into("<Q", header, 40, 64)
    struct.pack_into("<HH", header, 58, 64, 4)
    strings = b"\0libc.so.6\0libffi.so.9\0ffi_prep_cif\0ffi_prep_closure_loc\0"
    dynamic = struct.pack("<4Q", 1, 1, 0, 0)
    definitions = struct.pack("<IBBHQQ", strings.index(b"ffi_prep_cif"), 0x12, 0, 3, 0, 20)
    definitions += struct.pack("<IBBHQQ", strings.index(b"ffi_prep_closure_loc"), 0x12, 0, 0, 0, 20)
    sections = bytes(64)
    payload = b""
    for kind, blob, step in ((3, strings, 0), (6, dynamic, 16), (11, definitions, 24)):
        sections += struct.pack("<IIQQQQIIQQ", 0, kind, 0, 0, 320 + len(payload), len(blob), 1, 0, 1, step)
        payload += blob
    return header + sections + payload


def test_elf_needs_direct_reference_and_defined_symbol():
    data = elf()
    observed = evidence._elf(data)
    assert observed["direct"] == ["libc.so.6"]
    assert observed["defined_ffi_samples"] == ["ffi_prep_cif"]
    with pytest.raises(ValueError):
        evidence._elf(data[:-1])
    struct.pack_into("<I", data, 192 + 40, 99)
    with pytest.raises(ValueError):
        evidence._elf(data)


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for key, value in files.items():
            z.writestr(key, value)
    return stream.getvalue()


def test_record_compares_all_members_including_zero_length():
    sign = urlsafe_b64encode(hashlib.sha256(b"").digest()).decode().rstrip("=")
    entry = f"test.py,sha256={sign},0\n"
    data = {"test.py": b"", "m/RECORD": (entry + "m/RECORD,,\n").encode()}
    assert evidence._contents(archive(data), "m/") == data
    for patch in [{"test.py": b"tampered"}, {"m/RECORD": (entry * 2).encode()}, {"extra.so": b""}]:
        with pytest.raises(ValueError, match="RECORD"):
            evidence._contents(archive({**data, **patch}), "m/")


def test_sanitized_sbom_preserves_excluded_rows_and_crosschecks_target():
    def sbom(rows):
        return json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": rows}).encode()
    rust = [dict(name=f"mod{i}", licenses=[], version="4.0", scope="required" if i < 32 else "excluded",
                 author="not for output", purl="file:///private") for i in range(39)]
    ssl = dict(name="openssl", version="1.2.3", externalReferences=[], hashes=[],
               properties=[{"name": f"build:{k}", "value": v} for k, v in
                           (("operating-system", "linux"), ("architecture", "x86_64"), ("flags", "no-shared"))])
    contents = {"sboms/sbom.json": sbom([ssl]), "sboms/cryptography-rust.cyclonedx.json": sbom(rust)}
    marker = b"OpenSSL 1.2.3 date"
    facts, doc = evidence._sboms(contents, "", "ubuntu-amd64", marker)
    assert facts["openssl"]["source_verified"] is False
    assert facts["rust"]["declared"] == {"required": 32, "excluded": 7}
    assert len(json.loads(doc)["components"]) == 39
    assert b"not for output" not in doc and b"/private" not in doc
    for platform, binary in [("macos-arm64", marker), ("ubuntu-amd64", marker + b"OpenSSL 2.3.4 ")]:
        with pytest.raises(ValueError, match="OpenSSL"):
            evidence._sboms(contents, "", platform, binary)


def test_four_archives_required_before_reporting_both_editions(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    report = dict(release="R10.49.16", dependency_archives={}, components=[])
    for system, label in evidence.SYSTEMS.items():
        members = {}
        for name in ("cffi", "cryptography"):
            filename = f"{name}-{system}.whl"
            data = filename.encode()
            members["wheels/" + filename] = data
            report["components"].append(dict(name=name, group="python", origin=filename, evidence=evidence.digest(data),
                                             targets=[f"{e} · {label}" for e in evidence.EDITIONS.values()]))
        for ed in evidence.EDITIONS:
            dest = f"{ed}/{system}.zip"
            (folder / dest).parent.mkdir(exist_ok=True)
            payload = archive(members)
            (folder / dest).write_bytes(payload)
            report["dependency_archives"][dest] = evidence.digest(payload)

    def publish():
        raw = json.dumps(report).encode()
        (folder / "report.json").write_bytes(raw)
        monkeypatch.setitem(evidence.pins.REPORTS, evidence.pins.DEFAULT, evidence.digest(raw))

    def inspect(item, system, raw, bundles, extra):
        return {"evidence": item["evidence"], "copies": len(bundles)}

    monkeypatch.setattr(evidence, "_row", inspect)
    publish()
    rows, _ = evidence.collect(folder, folder, folder)
    assert len(rows) == 4 and all(row["copies"] == 2 for row in rows)
    key = "google/macos-arm64.zip"
    bad = archive({"wheels/cffi-macos-arm64.whl": b"different"})
    (folder / key).write_bytes(bad)
    with pytest.raises(ValueError, match="ZIP"):
        evidence.collect(folder, folder, folder)
    report["dependency_archives"][key] = evidence.digest(bad)
    publish()
    with pytest.raises(ValueError, match="wheel"):
        evidence.collect(folder, folder, folder)
    (folder / "report.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="R10.49.16"):
        evidence.collect(folder, folder, folder)
