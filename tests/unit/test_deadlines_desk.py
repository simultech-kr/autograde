"""Publication, temporary storage and evidence boundaries for the deadline edition."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile, copytree
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institution staging requires POSIX descriptors", allow_module_level=True)

from scripts import build_deadlines_desk as review
from test_deadlines_delivery import media

RECORDS = review.ROOT / "docs/testing/assets/grade211"


def record(name):
    return json.loads((RECORDS / (name + ".json")).read_text())


def inventory(folder):
    return {path.relative_to(folder): (path.stat().st_mtime_ns, sha256(path.read_bytes()).hexdigest())
            for path in folder.rglob("*") if path.is_file()}


@pytest.fixture()
def inputs(tmp_path, media, monkeypatch):
    root = tmp_path.resolve(strict=True)
    raw = root / "media"
    intake = review.supplier.intake
    (raw / intake.PORTAL).mkdir(parents=True)
    for edition in intake.EDITIONS:
        member = intake.PORTAL / intake.server(edition)
        copyfile(media / member, raw / member)
    copytree(media / intake.MAINTENANCE, raw / intake.MAINTENANCE)
    copyfile(media / intake.ARCHIVE, raw / intake.ARCHIVE)
    # Force a distinct scratch area and inspect it after both success and exceptions.
    staging = root / "staging"
    staging.mkdir()
    original = review.TemporaryDirectory
    monkeypatch.setattr(review, "TemporaryDirectory", lambda **kw: original(dir=staging, **kw))
    yield raw, raw / review.FOLDER
    assert list(staging.iterdir()) == []


def test_from_installers_publishes_only_reviewed_tool_and_removes_work(inputs):
    raw, out = inputs
    before = inventory(raw)
    result = review.build(raw, out, from_installers=True)
    assert result["staged_kits"] == 3 and result["temporary_removed"]
    assert result["zip_sha256"] == review.ARCHIVE
    assert not any(result[k] for k in ("delivery_signature_checked", "includes_server", "installed",
                                        "orders_created", "production_approved", "rollback_supported"))
    bundle = out.with_suffix(".zip")
    with ZipFile(bundle) as z:
        names = {out.name + "/" + name for name in (
            "Start.py", "START.html", "SHA256SUMS", "intake/Update-Intake.pyz", "intake/delivery.json",
            "site/START.html", "site/check_deadlines_site.pyz", "help/START-HERE.md", "help/Install-Check.pyz")}
        assert set(z.namelist()) == names and len(z.infolist()) == 9
        for item in names:
            assert z.read(item) == (raw / item).read_bytes()
    after = inventory(raw)
    assert {key: val for key, val in after.items() if key.parts[0] not in (out.name, bundle.name)} == before
    assert review.build(raw, out, check=True, from_installers=True) == result
    # Do not silently rebuild missing intermediates in default audit mode.
    with pytest.raises((OSError, ValueError)):
        review.build(raw, out, check=True)
    with pytest.raises(ValueError):
        review.build(raw, out, from_installers=True)
    assert inventory(raw) == after
    (out / "Start.py").write_text("changed")
    with pytest.raises(ValueError):
        review.build(raw, out, check=True, from_installers=True)
    assert (out / "Start.py").read_text() == "changed"


def test_compact_check_never_repairs_a_missing_output(inputs):
    raw, out = inputs
    before = inventory(raw)
    with pytest.raises((OSError, ValueError)):
        review.build(raw, out, check=True, from_installers=True)
    assert inventory(raw) == before and not out.exists()


@pytest.mark.parametrize("kind", ["server", "maintenance", "template"])
def test_compact_rejects_changed_input_before_publication(inputs, kind, monkeypatch):
    raw, out = inputs
    intake = review.supplier.intake
    if kind == "template":
        monkeypatch.setattr(review, "ARCHIVE", "0" * 64)
    else:
        target = raw / (intake.ARCHIVE if kind == "maintenance" else intake.PORTAL / intake.server("google"))
        target.write_bytes(b"invalid")
    before = inventory(raw)
    with pytest.raises(ValueError):
        review.build(raw, out, from_installers=True)
    assert inventory(raw) == before and not out.exists()


def test_compact_does_not_write_under_candidate_or_alias(tmp_path):
    raw = tmp_path.resolve() / "original"
    raw.mkdir()
    nested = raw / "candidate"
    nested.mkdir()
    alias = raw.parent / "alias"
    alias.symlink_to(nested, target_is_directory=True)
    for parent in (alias, nested):
        with pytest.raises(ValueError, match=review.ERROR):
            review.build(raw, parent / review.FOLDER, from_installers=True)
    assert list(nested.iterdir()) == []


def test_same_archive_and_catalog_were_exercised():
    ui, commands, helpkit = (record(name) for name in ("desk", "commands", "inspect"))
    assert ui["zip_sha256"] == commands["desk_sha256"] == review.ARCHIVE
    assert ui["sums_sha256"] == commands["sums_sha256"]
    assert ui["catalog_sha256"] == review.supplier.CATALOG
    assert ui["tasks"] == {"standard": 16, "google": 17}
    assert ui["checked_existing_reports"] and ui["layouts"] == 400 and ui["external_requests"] == 0
    assert helpkit["zip_sha256"] == review.KITS["help"][1] and helpkit["cli_sha256"] == review.helpkit.PIN
    assert all(r["release"] == review.VERSION and not r["production_approved"] for r in (ui, commands, helpkit))
    assert commands["synthetic"] and not commands["installed"] and not commands["publisher_verified"]
    assert len(commands["commands"]) == 8
    assert record("archived")["release"] == review.PREVIOUS == ui["previous"]
    for key, count in review.supplier.intake.COUNTS.items():
        result = commands["editions"][key]
        assert result["new_files"] == count and result["upgrade_files"] == 5
        assert all(result[k] for k in ("originals_unchanged", "overwrite_rejected", "wrong_edition_rejected",
                                      "wrong_publisher_rejected", "site_rejected_incomplete"))


@pytest.mark.parametrize("arch", ["macos", "arm64", "amd64"])
def test_handoff_bound_to_both_installer_hashes(arch):
    run = record("intake-" + arch)
    assert run["arch"] == arch and run["intake_release"] == review.VERSION
    assert run["synthetic"] and run["passed"] and run["temporary_removed"] and not run["installed"]
    assert run["bundle_sha256"] == review.KITS["intake"][1] == record("intake-guide")["bundle_sha256"]
    assert run["desk_sha256"] == review.supplier.SUMS
    if arch != "macos":
        assert not run["host_mounts"] and not run["intake_network"] and run["temporary_image_removed"]
    for key, count in review.supplier.intake.COUNTS.items():
        result = run["editions"][key]
        assert result["initial_files"] == count and result["prepared_files"] == 5
        assert result["server_sha256"] == review.supplier.INSTALLERS[key, 2]
        assert result["updater_sha256"] == review.supplier.kit.PIN
        assert result["wrong_fingerprint_refused"] and result["original_unchanged"] and result["overwrite_refused"]
