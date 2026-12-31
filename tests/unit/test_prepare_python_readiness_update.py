"""Exercise the generated instructor-studio update tool outside any live installation."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
import tarfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/prepare_python_readiness_update.py"
STEP = "bulk-studio-r10.49.24-r10.49.25"
EDITIONS = ("standard", "google")


def test_bulk_generator_keeps_older_installers_independent(tmp_path):
    catalog = runpy.run_path(str(SCRIPT))
    source = catalog["source"]
    program = tmp_path / "prepare.py"
    program.write_bytes(source(bulk=True))
    tool = runpy.run_path(str(program))
    assert tool["MANIFESTS"] == catalog["COHORT_MANIFESTS"] | catalog["BULK_MANIFESTS"]
    assert sorted(tool["MANIFESTS"].values()) == sorted((ed, version) for ed in EDITIONS for version in (24, 25))
    assert tool["TARGETS"] == {25: catalog["BULK"]}
    assert tool["TRANSITIONS"] == {25: STEP}
    assert set(tool["TARGETS"][25]) == set(EDITIONS)
    assert catalog["BULK_TRANSITION"] == STEP
    assert b"R10.49.24~" in program.read_bytes()
    pins = (*catalog["BULK_MANIFESTS"], *catalog["BULK"].values())
    assert len(set(pins)) == 4
    for pin in pins:
        assert len(bytes.fromhex(pin)) == 32
        for old in (source(), source(delivery=True), source(cohort=True)):
            assert pin.encode() not in old and STEP.encode() not in old
    for switches in (dict(delivery=True), dict(cohort=True), dict(cohort=True, delivery=True)):
        with pytest.raises(ValueError):
            source(bulk=True, **switches)


@pytest.mark.parametrize("edition", EDITIONS)
def test_bulk_preparer_checks_both_editions_before_staging(tmp_path, monkeypatch, edition):
    base = tmp_path.resolve()
    path = base / "prepare.py"
    path.write_bytes(runpy.run_path(str(SCRIPT))["source"](bulk=True))
    tool = runpy.run_path(str(path))
    root = base / "installed"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps(dict(install_dir=str(root))))
    filename = "source/.autograde-source-manifest.json"
    active = root / filename
    selected = base / edition / (tool["KIT"] + ".tar.gz")
    selected.parent.mkdir()
    target = base / "staged"
    prepare = tool["prepare"]
    other = next(ed for ed in EDITIONS if ed != edition)

    def manifest(ed, version):
        content = json.dumps(dict(edition=ed, version=version), separators=(",", ":")).encode()
        tool["MANIFESTS"][sha256(content).hexdigest()] = (ed, version)
        return content

    def package(ed):
        data = manifest(ed, 25)
        with tarfile.open(selected, "w:gz") as archive:
            entry = tarfile.TarInfo(tool["KIT"] + "/" + filename)
            entry.size = len(data)
            archive.addfile(entry, BytesIO(data))
        tool["TARGETS"][25][edition] = sha256(selected.read_bytes()).hexdigest()

    monkeypatch.setitem(prepare.__globals__, "plan", lambda *_: pytest.fail("invalid kit reached the planner"))
    active.write_bytes(b"{}")
    with pytest.raises(ValueError, match="R10.49.24"):
        prepare(root, base, target)
    original = manifest(edition, 24)
    active.write_bytes(original)
    package(other)
    with pytest.raises(ValueError, match="설치된 판"):
        prepare(root, base, target)
    package(edition)
    verified = selected.read_bytes()
    selected.write_bytes(verified + b"after signing")
    with pytest.raises(ValueError, match="압축 파일"):
        prepare(root, base, target)
    assert not target.exists()
    selected.write_bytes(verified)

    report = dict(will_change=False, started=False, backup_required=True, status="upgrade-available",
                  compatibility=dict(edition=edition, migration_required=False, source_platform_schema=28,
                                     platform_schema=28, rollback_supported=False, reviewed_transition=STEP))
    monkeypatch.setitem(prepare.__globals__, "plan", lambda *_: report)
    for field, bad in (("edition", other), ("reviewed_transition", "unreviewed"), ("source_platform_schema", 27),
                       ("platform_schema", 29), ("migration_required", True), ("rollback_supported", True)):
        with monkeypatch.context() as patch:
            patch.setitem(report["compatibility"], field, bad)
            with pytest.raises(ValueError, match="전환 계획"):
                prepare(root, base, target)
        assert not target.exists()
    assert prepare(root, base, target) == (edition, 24, report)
    assert tool["identify"](target / tool["KIT"]) == (edition, 25)
    assert active.read_bytes() == original
    active.write_bytes((target / tool["KIT"] / filename).read_bytes())
    report.update(backup_required=False, status="up-to-date")
    del report["compatibility"]["reviewed_transition"]
    assert prepare(root, base, base / "repeat") == (edition, 25, report)
    assert not (base / "repeat").exists()
