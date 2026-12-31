"""Coverage of the browser-specific provenance bridge for portal .49."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import browser_evidence as evidence


def test_unreviewed_inputs_rejected_before_opening_any_zip(monkeypatch):
    monkeypatch.setattr(evidence, "ZipFile", lambda *_: pytest.fail("read an unverified archive"))
    with pytest.raises(ValueError, match="설치 원본"):
        evidence.collect([], {"google": b"", "standard": b""}, b"unverified reference")
    kits = {"standard": b"a", "google": b"b"}
    monkeypatch.setattr(evidence.lab_release, "ARCHIVES", {k: evidence.digest(v) for k, v in kits.items()})
    with pytest.raises(ValueError, match="검토 ZIP"):
        evidence.collect([], kits, b"unverified reference")


def test_wrong_sysconfig_is_rejected_before_parsing(monkeypatch):
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        archive.writestr(evidence._CONFIG, "raise SystemExit(1)")
    monkeypatch.setattr(evidence.ast, "parse", lambda *_: pytest.fail("parsed mismatched Python source"))
    with pytest.raises(ValueError, match="빌드 설정 파일"):
        evidence._config({"assets": {"python_stdlib.zip": b64encode(raw.getvalue())}})


@pytest.mark.parametrize("change", [
    {"evidence": "0" * 64}, {"notices": []}, {"reference_id": "part-0"}, {"version": "1.0"},
    {"targets": ["google/ubuntu-amd64"]}, {"issues": []},
])
def test_inventory_drift_cannot_relabel_pending_components(change):
    names = list(evidence.lineage.SELECTED) + [f"known-{i}" for i in range(7)]
    before = [dict(group="browser", name=name, code=f"component-{i}", evidence="e" * 64,
                   notices=["notices/sample.txt"], targets=["standard/ubuntu-amd64"],
                   version="", issues=["검토"] if name in evidence.lineage.SELECTED else [])
              for i, name in enumerate(names)]
    current = [dict(item, reference_id=item["code"]) for item in before]
    assert set(evidence._match(list(reversed(current)), before)) == set(names)
    current[0].update(change)
    with pytest.raises(ValueError, match="브라우저 구성품"):
        evidence._match(current, before)


def test_current_archives_reproduce_observations_without_claiming_versions():
    root = Path(__file__).resolve().parents[3] / "output"
    inventory = root / "Autograde-Portal-Inventory-R10.49.49" / "report.json"
    reference = root / evidence.inventory.REFERENCE
    packages = {ed: root / "Autograde-Portal-R10.49.49" / f"Autograde-Portal-{ed}.zip"
                for ed in evidence.lab_release.ARCHIVES}
    if not all(p.is_file() for p in (inventory, reference, *packages.values())):
        pytest.skip("Needs the pinned .49 installers, inventory and .32 source comparison on the packaging host")
    kits = {}
    for edition, path in packages.items():
        raw = path.read_bytes()
        assert evidence.digest(raw) == evidence.lab_release.OPERATORS[edition]
        with ZipFile(BytesIO(raw)) as package:
            kits[edition] = package.read(edition + ".tar.gz")
    components = json.loads(inventory.read_bytes())["components"]
    rows = evidence.collect(components, kits, reference.read_bytes())
    assert set(rows) == {f"component-{n:04}" for n in (1, 6, 7, 8, 10, 12)}
    assert json.loads(json.dumps(rows)) == rows
    for row in rows.values():
        assert row["independent_version"] is None and row["review_required"] is True
        assert row["sources"] and row["remaining"] and row["summary"]
        assert row["parent_version"] == {"CPython": "3.12.7", "Emscripten": "3.1.58", "Pyodide": "0.27.7"}[
            row["parent_name"]]
    assert len(rows["component-0001"]["build_settings"]["fields"]["MODULE__BLAKE2_DEPS_c_files"]) == 4
    assert "Modules/_hacl/Hacl_Hash_SHA3.o" in rows["component-0006"]["build_settings"]["fields"]["MODOBJS"]
    assert "target.h" in rows["component-0007"]["observed"]["cpython"]["url"]
    assert len(rows["component-0008"]["observed"]["offsets"]) == 14
    assert rows["component-0010"]["observed"]["file"] == "pyodide.js"
    assert rows["component-0012"]["observed"]["literal_musl_count"] == 0
