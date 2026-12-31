"""Verify both Ubuntu acceptance profiles. Historical fixtures never become evidence."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX Ubuntu delivery kit", allow_module_level=True)

from scripts import build_field_check as prior, build_retry_field as current
from scripts.portal_update.retry_release import COMMITS, INSTALLERS
from test_field_report import ASSETS, fixture

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_field_amd64 as x86
finally:
    sys.path[:] = saved


@pytest.mark.parametrize("profile,version,pin", [
    (prior, 1, "541330989e83ea13e3f4544b9a067a0a8bc3e24bd765aadfed6d2fb6f4e5aada"),
    (current, 2, "c9ef369c23630b1966cab3349c580cfd5830a5aa86349acd14f25a8fe66f6753"),
])
def test_delivery_bindings_do_not_leak_across_releases(profile, version, pin):
    metadata = profile.metadata()
    page = metadata["START.html"]
    assert sha256(page).hexdigest() == pin
    assert profile.FOLDER == "Autograde-Portal-Python-" + profile.RELEASE
    assert page.count(COMMITS[version][:12].encode()) == 2
    assert COMMITS[3 - version][:12].encode() not in page
    for ed in ("standard", "google"):
        assert INSTALLERS[ed, version] == profile.app.PINS[ed]
        assert INSTALLERS[ed, version].encode() in page
        assert INSTALLERS[ed, 3 - version].encode() not in page
    for cpu in ("arm64", "amd64"):
        assert profile.PINS[cpu].encode() in page
        assert f"{profile.PINS[cpu]}  {profile.app.PACKAGE.format(cpu)}".encode() in metadata["SHA256SUMS"]


@pytest.mark.parametrize("template", sorted(current.TEMPLATES))
def test_unknown_template_is_rejected_before_compilation(monkeypatch, template):
    monkeypatch.setattr(current, "_read", lambda *a: b"broken")
    with pytest.raises(ValueError, match="frozen"):
        current._bind(template)


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_changed_source_checker_is_rejected_before_unpacking(tmp_path, cpu):
    root = tmp_path.resolve()
    folder = root / ("Autograde-Ubuntu-Check-" + prior.RELEASE)
    folder.mkdir()
    source = folder / current.app.PACKAGE.format(cpu)
    source.write_bytes(b"unreviewed archive")
    with pytest.raises(ValueError, match="original Ubuntu checker"):
        current.build(root, cpu)
    assert source.read_bytes() == b"unreviewed archive"


@pytest.mark.parametrize("ed", ["standard", "google"])
@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_report_rejects_stale_release_and_incomplete_install(ed, cpu):
    old = fixture(ed, cpu)
    row = fixture(ed, cpu)
    facts = json.loads((ASSETS / f"seat119/install-{ed}.json").read_bytes())
    keys = ("archive_sha256", "source_commit", "source_files", "release_id", "wheel_sha256")
    row["trial"].update({key: facts[key] for key in keys})
    row.update(archive_sha256=facts["archive_sha256"], kit_sha256=current.PINS[cpu])
    assert current.RELEASE.encode() in current.report.render(row)
    assert prior.RELEASE.encode() in prior.app.report.render(old)
    with pytest.raises(ValueError):
        current.report.render(old)
    with pytest.raises(ValueError):
        prior.app.report.render(row)
    for key in keys:
        row["trial"][key] = old["trial"][key]
        with pytest.raises(ValueError):
            current.report.render(row)
        row["trial"][key] = facts[key]


@pytest.mark.parametrize("ed", ["standard", "google"])
def test_x86_requires_actual_installed_recovery_imports(ed):
    row = json.loads((ASSETS / "seat116/amd64.json").read_bytes())["editions"][ed]
    x86.validate(row, ed)
    with pytest.raises(ValueError):
        x86.validate(row, ed, checker=current)
    row.update(archive_sha256=current.app.PINS[ed], checker_sha256=current.PINS["amd64"],
               wheel_sha256=current.WHEEL)
    for change in ({}, {"installed_recovery_modules": False}, {"installed_recovery_modules": 1}):
        with pytest.raises(ValueError):
            x86.validate(dict(row, **change), ed, checker=current)
    row.update(installed_recovery_modules=True)
    x86.validate(row, ed, checker=current)
    with pytest.raises(ValueError):
        x86.validate(row, ed)
