"""Only the reviewed school and attachment installers may enter the rehearsal command."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional build rehearsal requires macOS or Linux", allow_module_level=True)

from tests.isolated import check_attachment_rehearsal as check
from scripts import build_attachment_rehearsal as kit
from scripts.portal_update import attachment_release as release


@pytest.fixture(scope="module")
def media():
    location = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    source = Path(location or kit.ROOT.parent / "output").resolve()
    if not location and not (source / kit.NAME).is_file():
        pytest.skip("Supply reviewed portal media")
    return source


@pytest.fixture(scope="module")
def catalog(media):
    return kit.profiles(media)


def test_reuses_runtime_and_changes_only_checked_installer_identities(media, catalog):
    previous = kit.base.profiles(media)
    assert previous["packages"] == catalog["packages"]
    assert previous["kits"] == catalog["kits"]
    assert len(catalog["packages"]) == len(catalog["kits"]) == 6
    assert set(catalog["installers"]) == set(release.INSTALLERS.values())
    assert len(catalog["installers"].keys() & previous["installers"].keys()) == 2
    assert {v["release"] for v in catalog["installers"].values()} == {"3d1ca87cd4ba", "81c570880dc0"}
    path = media / kit.NAME
    assert sha256(path.read_bytes()).hexdigest() == kit.PIN
    with ZipFile(path) as new, ZipFile(media / kit.base.NAME) as old:
        assert new.namelist() == old.namelist()
        assert [n for n in new.namelist() if old.read(n) != new.read(n)] == ["verified_catalog.py"]
        assert new.read("verified_catalog.py") == ("INPUTS = " + repr(catalog) + "\n").encode()
        assert all(b"e27cbae6b282" not in new.read(name) for name in new.namelist())


@pytest.mark.parametrize("problem", ["school", "damaged", "inventory", "swapped", "inconsistent"])
def test_catalog_rejects_substitution_before_build(media, monkeypatch, problem):
    read = kit._read
    current = release.COMMITS[2][:12]

    def changed(path, limit):
        if problem == "inventory" and path.name == "inventory.json":
            return b"{}"
        if path.name == "Autograde-Portal-standard.zip" and current in str(path):
            if problem == "swapped":
                path = path.with_name("Autograde-Portal-google.zip")
            elif problem == "school":
                path = Path(str(path).replace(current, release.COMMITS[1][:12]))
            elif problem == "damaged":
                return read(path, limit)[:-1]
        return read(path, limit)

    monkeypatch.setattr(kit, "_read", changed)
    if problem == "inconsistent":
        normal = kit.base.profiles(media)
        normal["packages"]["standard-ubuntu-amd64"].clear()
        monkeypatch.setattr(kit.base, "profiles", lambda _: normal)
    with pytest.raises(ValueError):
        kit.profiles(media)


def test_checker_refuses_to_clobber_existing_output(tmp_path, monkeypatch, media):
    target = tmp_path.resolve() / kit.NAME
    target.write_bytes(b"existing")
    monkeypatch.setattr(kit, "package", lambda _: b"candidate")
    with pytest.raises(ValueError):
        kit.build(media, target)
    with pytest.raises(ValueError):
        kit.build(media, target, check=True)
    assert target.read_bytes() == b"existing"


def test_read_only_check_does_not_run_rehearsals(media, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("verification must not extract, build on the host, start a service or write output")

    monkeypatch.setattr(check.prior.school, "build", deny)
    monkeypatch.setattr(check.prior.rehearsal, "_target", deny)
    monkeypatch.setattr(check.prior.rehearsal, "_extract", deny)
    monkeypatch.setattr(check, "run", deny)
    monkeypatch.setattr(check.subprocess, "Popen", deny)
    monkeypatch.setattr(kit, "_write", deny)
    result = check.verify_builds(media)
    assert result["verified"] is True and result["recorded_builds"] == 6
    assert result["recorded_target"] == "macos-arm64"
    assert result["inputs_only"] == [f"{ed}-ubuntu-{cpu}" for ed in ("google", "standard") for cpu in ("amd64", "arm64")]
    assert all(result[name] is False for name in ("built_now", "installed", "services_started", "production_approved"))


@pytest.mark.parametrize(("key", "value"), [
    ("profiles.standard-ubuntu-amd64.live", True),
    ("profiles.google-ubuntu-arm64.packages", 80),
    ("profiles.standard-macos-arm64.prior_review_rejected", False),
    ("profiles.standard-macos-arm64.reused.installer_sha256", "other"),
    ("profiles.standard-macos-arm64.new.temporary_removed", False),
    ("profiles.google-macos-arm64.new.cache_created", False),
    ("profiles.google-macos-arm64.reused.cache_created", True),
    ("profiles.google-macos-arm64.previous.release", "81c570880dc0"),
    ("profiles.google-macos-arm64.new.timings.python_check.calls", 12),
    ("profiles.google-macos-arm64.reused.timings.next_build.total_ms", 0),
    ("profiles.google-macos-arm64.bytes", True),
    ("target", "ubuntu-amd64"), ("services_started", 0), ("production_approved", True),
    ("scratch_removed", False), ("argv", ["private path"]),
])
def test_inconsistent_reports_fail(media, monkeypatch, tmp_path, catalog, key, value):
    original = check.ASSETS
    path = tmp_path.resolve()
    tool = json.loads((original / "build-tool.json").read_bytes())
    (path / "build-tool.json").write_text(json.dumps(tool))
    data = json.loads((original / "build-tests.json").read_bytes())
    target = data
    parts = key.split(".")
    for item in parts[:-1]:
        target = target[item]
    target[parts[-1]] = value
    (path / "build-tests.json").write_text(json.dumps(data))
    monkeypatch.setattr(kit, "build", lambda *_, check: tool if check else None)
    monkeypatch.setattr(kit, "profiles", lambda _: catalog)
    monkeypatch.setattr(check, "ASSETS", path)
    with pytest.raises(ValueError):
        check.verify_builds(media)


@pytest.mark.parametrize(("key", "value"), [
    ("tests", 53), ("skipped", 1), ("scratch_removed", False), ("modules", ["rehearsal_tool"])
])
def test_incomplete_regression_record_fails(media, monkeypatch, tmp_path, key, value):
    path = tmp_path.resolve()
    data = dict(modules=check.PROBES, tests=check.PROBE_COUNT, passed=True, skipped=0,
                scratch_removed=True, production_approved=False)
    data[key] = value
    (path / "probe-tests.json").write_text(json.dumps(data))
    monkeypatch.setattr(check, "ASSETS", path)
    monkeypatch.setattr(check, "verify_builds", lambda _: {})
    with pytest.raises(ValueError):
        check.verify(media)
