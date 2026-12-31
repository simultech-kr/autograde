"""Contract checks for the update-only .63 replacement tool, including its archived .62 input."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The installation tooling runs on Mac and Ubuntu", allow_module_level=True)

from scripts import build_lookup_replacement as build, check_lookup_replacement as check
from scripts import build_server_operations as operations, build_server_setup as setup
from scripts import check_receipt_replacement as previous
from scripts.portal_update import lookup_install as spec
from scripts.portal_compact import rebuild


def test_readers_keep_ide_checks_and_release_boundaries():
    for number, release in ((62, spec.previous), (63, spec)):
        installer = setup.tool(number)
        assert sha256(installer).hexdigest() == release.SETUP_PIN
        with ZipFile(BytesIO(installer)) as z:
            assert sha256(z.read("archives.sha256")).hexdigest() == release.SUMS_PIN
            assert release.VERSION.encode() in z.read("scripts/portal_setup/driver.py")
        operator = operations.tool(number)
        assert sha256(operator).hexdigest() == release.OPERATIONS_PIN
        with ZipFile(BytesIO(operator)) as z:
            assert z.read("scripts/portal_setup/ide_recovery.py")
            source = z.read("scripts/portal_setup/operations.py")
            assert all(pin.encode() in source for pin in release.MANIFESTS.values())


def test_unreviewed_template_cannot_change_the_recovery_entry():
    with pytest.raises(ValueError):
        build.entry(b"unverified path")
    template = build.ROOT / "scripts" / build.base.SOURCES["__main__.py"]
    entry = build.entry(template.read_bytes())
    assert b'outer.read("server/" + name)' in entry
    assert b"R10.49.63" in entry and b".61" not in entry


@pytest.mark.parametrize("fault", ("changed", "unavailable", "link"))
def test_invalid_material_is_never_accepted_at_replacement(tmp_path, fault):
    root = tmp_path.resolve()
    fixture = root / "untouched"
    fixture.write_bytes(b"keep these bytes")
    candidate = root / "copy"
    if fault == "changed":
        candidate.write_bytes(b"changed")
    if fault == "link":
        candidate.symlink_to(fixture)
    with pytest.raises((OSError, ValueError)):
        previous._pinned(candidate, sha256(fixture.read_bytes()).hexdigest(), 256)
    assert fixture.read_bytes() == b"keep these bytes"


@pytest.mark.parametrize("fault", ("error", "tamper", "missing"))
def test_incomplete_or_changed_trial_never_produces_a_matrix(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    media, output = root / "media", root / "attempt"
    media.mkdir()
    source = media / build.TOOL
    source.write_bytes(b"reviewed bytes")
    monkeypatch.setattr(spec, "REPLACEMENT_PIN", sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(build, "build", lambda *a, **kw: {"sha256": {build.NAME: spec.REPLACEMENT_ZIP_PIN}})

    calls = []

    def attempt(scratch, tool, media, ed, target, expected):
        assert tool != source and tool.read_bytes() == b"reviewed bytes"
        assert not any(d.exists() for d in calls)
        calls.append(scratch)
        if fault == "error":
            (scratch / "evidence").write_bytes(b"failed")
            raise ValueError("failed trial")
        if fault == "tamper":
            source.write_bytes(b"changed")
        name = f"Autograde-Compact-{ed}-{target}.zip"
        return dict(files={} if fault == "missing" else {name: expected[name]},
                    production_approved=False, temporary_file_bytes=0)

    monkeypatch.setattr(check, "check_one", attempt)
    with pytest.raises(ValueError):
        check.check(media, media, output)
    assert not (output / "summary.json").exists()
    if fault == "error":
        assert len(calls) == 1 and (calls[0] / "evidence").read_bytes() == b"failed"
    else:
        assert len(calls) == 6 and not any(d.exists() for d in calls)


def test_all_six_names_and_syntax_in_offline_guide():
    text = (build.ROOT / build.GUIDE).read_text()
    page = (build.ROOT / build.PAGE).read_text()
    for target in build.prior.TARGETS:
        for ed in build.prior.EDITIONS:
            assert build.prior.filename(target, ed) in text and build.prior.filename(target, ed) in page
            assert f"server/Autograde-Compact-{ed}-{target}.zip" in text
    assert spec.UPDATE in text and build.NAME in text
    assert "default-src 'none'" in page and "<script" not in page
    for group in text.split("```bash\n")[1:]:
        subprocess.run(["/bin/bash", "-n"], input=group.split("```")[0], text=True, check=True)


def test_archived_companion_from_two_independent_sources():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Use the institution archive directory")
    program = build.tool(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]))
    assert sha256(program).hexdigest() == spec.REPLACEMENT_PIN
    files = build.base.contents(program, build.GUIDE, build.PAGE)
    assert sha256(build.base.bundle.packages._archive(files)).hexdigest() == spec.REPLACEMENT_ZIP_PIN
    with ZipFile(BytesIO(program)) as z:
        index = json.loads(z.read("index.json"))
        assert index["release"] == spec.VERSION and index["update_pin"] == spec.DELIVERIES[spec.UPDATE]
        assert {name: row["input"] for name, row in index["kits"].items()} == rebuild._pins(spec.previous)
        assert {name: row["output"] for name, row in index["kits"].items()} == rebuild._pins(spec)
        assert not any(n.endswith(("packages.zip", ".tar.gz")) for n in z.namelist())
