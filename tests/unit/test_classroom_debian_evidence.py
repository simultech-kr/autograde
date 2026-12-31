"""Verify installed metadata without launching the grader, Docker or a network client."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts.classroom55 import debian_evidence as audit


ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / "docs/testing/assets/classroom59/components.json"
STATUS = b"Package: tiny\nStatus: install ok installed\nArchitecture: all\nVersion: 1:2.3-4+b7\n"


@pytest.mark.parametrize("suffix,source,version,flags", [
    (b"", "tiny", "1:2.3-4+b7", (False, False)),
    (b"Source: tiny-common\n", "tiny-common", "1:2.3-4+b7", (True, False)),
    (b"Source: tiny-common (1:2.3-4)\n", "tiny-common", "1:2.3-4", (True, True)),
])
def test_source_absent_name_only_or_separate_version(suffix, source, version, flags):
    # Description body and Conffiles continuation lines are not control fields.
    record = STATUS + suffix + b"Conffiles:\n /etc/tiny 0\nDescription: sample\n Source: ignored\n"
    other = STATUS.replace(b"tiny", b"other")
    rows = audit._declarations(record + b"\n" + other, "amd64")
    assert rows["tiny"] == dict(source=source, source_version=version, source_field=flags[0],
                                source_version_field=flags[1], status_line=1)
    assert rows["other"]["status_line"] == record.count(b"\n") + 2


@pytest.mark.parametrize("status", [
    STATUS + b"Source:",
    STATUS + b"Source: ../outside",
    STATUS + b"Source: tiny (= 2)",
    STATUS + b"Source: tiny (1:2.3-4) more",
    STATUS + b"Source: tiny (missing)",
    STATUS + b"Source: tiny\nSource: tiny",
    STATUS + b"source: tiny",
    STATUS + b"Source: tiny\n (1:2.3-4)",
    STATUS + b"\n" + STATUS,
    STATUS.replace(b"all\n", b"arm64\n"),
    STATUS.replace(b"install ok installed", b"deinstall ok config-files"),
    STATUS.replace(b"Version:", b"Other:"),
])
def test_ambiguous_status_cannot_supply_a_default(status):
    with pytest.raises(ValueError, match="dpkg"):
        audit._declarations(status, "amd64")


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    builder = runpy.run_path(str(Path(__file__).with_name("test_build_python_runtime.py")))
    build, blobs, _ = builder["synthetic_builder"]()
    manifest, archive = build.__globals__["PINS"]["amd64"]
    with TemporaryDirectory(dir=tmp_path) as folder:
        source = Path(folder) / "source.tar"
        output = Path(folder) / "grader.pyz"
        source.write_bytes(builder["tar"](blobs.items()))
        build(source, "amd64", output)
        data = output.read_bytes()
    monkeypatch.setitem(audit.GRADERS, "amd64", sha256(data).hexdigest())
    monkeypatch.setitem(audit.IMAGES, "amd64", manifest)
    monkeypatch.setitem(audit.runtime.PINS, "amd64", (manifest, archive))
    with ZipFile(BytesIO(data)) as pyz:
        catalog = pyz.read("inventory.json")
    raw = json.loads(catalog)
    expected = {k: raw[k] for k in (
        "arch", "os", "upstream", "manifest_sha256", "archive_sha256", "python_version",
        "pip_version", "pip_vendored", "debian_packages", "debian_package_count", "notices", "notice_count",
    )}
    expected.update(path="grader/Autograde-Python-Grader-linux-amd64.pyz", sha256=sha256(data).hexdigest(),
                    size=len(data), inventory_sha256=sha256(catalog).hexdigest(), pip_vendored_count=1)
    return data, expected


def test_synthetic_layers_reconciled_with_shipped_text(synthetic):
    data, record = synthetic
    row, = audit.collect(data, "amd64", record)
    assert row["notice"] == "notices/debian/tiny.txt"
    assert row["notice_sha256"] == sha256(b"tiny notice").hexdigest()
    assert row["image_notice"] == "usr/share/doc/tiny/copyright"
    assert (row["source"], row["source_version"]) == ("tiny", "1")


@pytest.mark.parametrize("field", [
    "path", "size", "sha256", "arch", "manifest_sha256", "archive_sha256", "inventory_sha256",
    "debian_packages", "debian_package_count", "notices", "license_review_complete",
])
def test_record_drift_rejected(synthetic, field):
    data, record = synthetic
    with pytest.raises(ValueError, match="dpkg"):
        audit.collect(data, "amd64", {**record, field: True})


@pytest.mark.parametrize("entry", ["notices/debian/tiny.txt", "inventory.json", "python.tar"])
def test_repack_cannot_mask_modified_image_inventory_or_notice(synthetic, monkeypatch, entry):
    data, record = synthetic
    rewritten = BytesIO()
    with ZipFile(BytesIO(data)) as before, ZipFile(rewritten, "w") as after:
        for name in before.namelist():
            after.writestr(name, before.read(name) + (b" " if name == entry else b""))
    changed = rewritten.getvalue()
    with pytest.raises(ValueError, match="CPU"):
        audit.collect(changed, "amd64", record)
    # Even with a test-only replacement outer pin, compare against the OCI and its index.
    monkeypatch.setitem(audit.GRADERS, "amd64", sha256(changed).hexdigest())
    with pytest.raises(ValueError, match="고지 원문|내부 패키지|Archive SHA-256"):
        audit.collect(changed, "amd64", record)


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_actual_release_carriers_and_source_fields(cpu):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to compare the six classroom archives")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]) / "Autograde-Classroom-R10.49.59"
    components = json.loads(RECORD.read_bytes())
    grader = components["graders"][cpu]
    carriers = {name: info for name, info in components["packages"].items() if info["grader_cpu"] == cpu}
    assert len(carriers) == (4 if cpu == "arm64" else 2)
    rows = None
    for name, info in carriers.items():
        with (media / name).open("rb") as stream:
            assert file_digest(stream, "sha256").hexdigest() == info["zip_sha256"]
            stream.seek(0)
            with ZipFile(stream) as package:
                data = package.read(grader["path"])
        assert sha256(data).hexdigest() == info["files"][grader["path"]] == grader["sha256"]
        if rows is None:
            rows = audit.collect(data, cpu, grader)
    assert len(rows) == 105 and {row["arch"] for row in rows} == {"all", cpu}
    assert len({(row["source"], row["source_version"]) for row in rows}) == 73
    assert sum(row["source_field"] for row in rows) == 79
    assert sum(row["source_version_field"] for row in rows) == 13
    assert len({row["status_line"] for row in rows}) == len(rows)
    assert all(row["notice_sha256"] == grader["notices"][row["notice"]] for row in rows)
    mapped = {row["name"]: row for row in rows}
    assert mapped["bash"]["version"] == "5.2.15-2+b13"
    assert mapped["bash"]["source_version"] == "5.2.15-2"
    assert mapped["libgcc-s1"]["image_notice"] == "usr/share/doc/gcc-12-base/copyright"
    assert mapped["libncursesw6"]["image_notice"] == "usr/share/doc/libtinfo6/copyright"
