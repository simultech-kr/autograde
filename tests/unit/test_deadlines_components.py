"""Keep prior publications intact while proving that all current profiles use the same source ZIPs."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institution delivery uses POSIX tools", allow_module_level=True)

from scripts import deadlines_components as current, deadlines_match as review
from scripts import history_components as prior, history_match, history_supplier
from scripts.installed_pack import sources
from scripts.portal_components import installed_reference, vips_inventory

PROFILES = {edition + "-" + target for edition in ("standard", "google")
            for target in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")}


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(path or current.ROOT.parent / "output").resolve()
    if not path and not (root / current.base.FOLDER).is_dir():
        pytest.skip("Supply reviewed institution deployment media")
    return root


def saved(name):
    return json.loads((review.EVIDENCE / (name + ".json")).read_bytes())


def test_archived_bindings_are_unchanged():
    assert current.VERSION == review.VERSION == "3d1ca87cd4ba"
    assert prior.VERSION == history_match.VERSION == history_supplier.VERSION == "3405e7cc80d5"
    assert sources.source is installed_reference.history is vips_inventory.history_components is prior
    assert review.installed_reference.history is review.vips_inventory.history_components is current
    assert review.markers is not history_match.markers
    assert review.match is not history_match.match and current.base is not prior.base
    assert current.notices.REVIEWED == current.SUMS != prior.notices.REVIEWED
    for profile in (current, prior):
        assert profile.base.VERSION == profile.release.COMMITS[2][:12] == profile.VERSION
        assert profile.base.ref is profile.base.dependency_sources.current is profile.ref
        assert profile.ref.release is profile.release and profile.notices.base is profile.base


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_old_and_new_installers_cannot_be_mixed(media, edition):
    def installer(package):
        intake = package.source.intake
        return (media / intake.PORTAL / intake.server(edition)).read_bytes()

    a, b = installer(prior), installer(current)
    prev, now = prior.ref.inventory(a, edition), current.ref.inventory(b, edition)
    assert prev["web"] == now["web"] and prev["python"] == now["python"]
    assert prev["wheel"]["sha256"] != now["wheel"]["sha256"]
    assert now["zip_sha256"] == current.release.INSTALLERS[edition, 2]
    with pytest.raises(ValueError):
        current.ref.inventory(a, edition)
    with pytest.raises(ValueError):
        prior.ref.inventory(b, edition)


@pytest.mark.parametrize("module", ["student_deadlines", "instructor_student_deadlines"])
def test_every_new_source_is_verified_against_both_manifests(media, module, monkeypatch):
    read = current.ref.verified_server

    def inconsistent(*args):
        result = read(*args)
        result["source/src/autograde/" + module + ".py"] += b" "
        return result

    monkeypatch.setattr(current.ref, "verified_server", inconsistent)
    with pytest.raises(ValueError, match=current.ERROR):
        current._inputs(media)


@pytest.mark.parametrize("filename", ["source/inputs.json", "portal/release.json"])
def test_changed_candidate_identity_fails_before_inventory(media, filename, monkeypatch):
    read = current._engine._read
    changed = media / current.source.intake.PORTAL.parent / filename
    monkeypatch.setattr(current._engine, "_read", lambda path, limit: read(path, limit) + (b" " if path == changed else b""))
    monkeypatch.setattr(current._engine, "_review", lambda _: pytest.fail("Read unverified candidate"))
    with pytest.raises(ValueError, match=current.ERROR):
        current.review(media)


def test_reject_overwrite_and_unrecognized_supplier_index(media, tmp_path):
    with pytest.raises(ValueError):
        current.run(media, check=False)
    with pytest.raises(ValueError):
        review.supplier.verify(media, index="create")
    folder = tmp_path.resolve()
    (folder / review.supplier.INDEX).write_bytes((media / history_supplier.INDEX).read_bytes())
    with pytest.raises(ValueError):
        review.prepare(folder)


def test_inventory_cannot_be_replaced_with_a_prior_one(media, tmp_path):
    folder = tmp_path.resolve()
    target = folder / current.base.FOLDER
    target.mkdir()
    (target / "inventory.json").write_bytes((media / prior.base.FOLDER / "inventory.json").read_bytes())
    with pytest.raises(ValueError):
        current.inventory(folder)


def test_catalog_matches_supplier_and_disclosure_evidence():
    components, notices, supplier, match = map(saved, ("components", "notices", "supplier", "match"))
    assert all(row["release"] == current.VERSION and row["production_approved"] is False
               and row["redistribution_approved"] is False for row in (components, notices, supplier, match))
    assert supplier["catalog_sha256"] == current.source.CATALOG and supplier["index_sha256"] == review.INDEX
    assert notices["reviewed_inputs_sha256"] == components["sums_sha256"] == current.SUMS
    assert match["inventory_sha256"] == current.INVENTORY and notices["sha256"] == current.NOTICE
    assert not match["delivery_signature_checked"] and supplier["orders_created"] == 0
    assert match["notice_receipt_sha256"] == sha256((review.EVIDENCE / "notices.json").read_bytes()).hexdigest()
    view, disclosure = saved("supplier-browser"), saved("disclosure-browser")
    for record in (view, disclosure):
        assert record["passed"] and record["production_approved"] is False and record["temporary_removed"]
        assert record["profiles"] == 6 and record["release"] == current.VERSION and not record["external_requests"]
    assert view["match"]["profiles"] == match["records"] and view["match"]["mismatches"] == 18
    assert view["supplier"]["desk_zip_sha256"] == supplier["desk_zip_sha256"] and view["supplier"]["links"] == 9
    school = saved("school")
    assert school["release"] == current.VERSION and school["catalog_sha256"] == current.source.CATALOG
    assert {key: entry["sha256"] for key, entry in school["profile"]["pages"].items()} == disclosure["page_sha256"]
    assert disclosure["synthetic_installed_reports"] == 6 and disclosure["installations"] == 0
    assert not disclosure["signed"] and disclosure["rejections"] == disclosure["recoveries"] == 96
    assert disclosure["downloads"] == 18 and disclosure["stale_reads"] == 12 and disclosure["client_storage_empty"]


@pytest.mark.parametrize("key", sorted(PROFILES))
def test_each_profile_selects_only_its_own_installation_and_notice(media, key):
    inv = current.inventory(media)
    row = inv["profiles"][key]
    assert inv["profiles"].keys() == PROFILES and len(inv["packages"]) == 98
    assert row["installer_sha256"] == current.release.INSTALLERS[row["edition"], 2]
    assert row["source_commit"] == current.release.COMMITS[2]
    assert (row["npm"], row["python"]) == (68, 20 if row["edition"] == "google" else 12)
    assert row["bom_sha256"] == saved("notices")["profiles"][key]["bom_sha256"]
    assert row["bom_sha256"] == saved("disclosure-browser")["download_sha256"][key]["bom"]
    assert len(row["missing_direct_notice"]) == 5 and not any(inv[flag] for flag in current.base.FLAGS)
    wrong = dict(inv, release=prior.VERSION)
    with pytest.raises(ValueError):
        review.installed_reference.reference(media, wrong, key)
    with pytest.raises(ValueError):
        review.vips_inventory.collect(media, wrong)
