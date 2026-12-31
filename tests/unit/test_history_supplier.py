"""Verify the history supplier's edition, local links and independent prior release."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("Institutional packaging requires POSIX", allow_module_level=True)

from scripts import build_history_delivery, check_portal_supplier as prior, history_supplier as current
from scripts.portal_components import readiness_inventory
from scripts.portal_update import operations_history_release, readiness_release

PROOF = Path(__file__).resolve().parents[2] / "docs/testing/assets"
INDEX = "00-Autograde-3405e7cc80d5.html"
PIN = "6558fe0d7522a1be4900f3c8f1884f47b81b87a38205f97d4117541a316e32d2"
FLAGS = ("full_sbom", "license_review_complete", "redistribution_approved", "production_approved")


@pytest.fixture(scope="module")
def media():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(supplied or Path(__file__).resolve().parents[3] / "output").resolve()
    if not supplied and not (root / current.desk.FOLDER).is_dir():
        pytest.skip("Provide both history release installers and the reviewed desk.")
    return root


@pytest.fixture(scope="module")
def checked(media):
    return current.inspect(media)


def test_release_bindings_are_isolated():
    assert current.ref is not readiness_inventory
    assert current.ref.release is operations_history_release
    assert current.source is build_history_delivery and current.intake is build_history_delivery.intake
    assert current.VERSION == current.intake.RELEASE == current.desk.VERSION == "3405e7cc80d5"
    assert current.INDEX == INDEX
    assert prior.inventory is readiness_inventory.inventory
    assert readiness_inventory.release is readiness_release
    assert prior.desk.VERSION == prior.supplier.intake.RELEASE == current.PREVIOUS == "e0d6c0c18db4"
    assert prior.INDEX == "00-Autograde-e0d6c0c18db4.html"


def test_history_summary_matches_three_archives_and_current_desk(checked):
    summary, inventories = checked
    lines = (PROOF / "grade190/media.sha256").read_text().splitlines()
    pins = {path: pin for pin, path in (line.split("  ", 1) for line in lines)}
    assert summary["release"] == current.VERSION and summary["media_verified"] is True
    assert summary["orders_created"] == 0 and summary["delivery_signature_checked"] is False
    assert all(summary[key] is False for key in FLAGS)
    assert summary["desk_zip_sha256"] == pins[current.desk.FOLDER + ".zip"]
    assert summary["desk_sums_sha256"] == pins[current.desk.FOLDER + "/SHA256SUMS"]
    assert summary["catalog_sha256"] == pins[current.desk.FOLDER + "/intake/delivery.json"]
    assert summary["packages"] == {
        **{current.intake.server(ed): operations_history_release.INSTALLERS[ed, 2] for ed in ("standard", "google")},
        current.intake.ARCHIVE: pins["Autograde-Portal-Maintenance-3405e7cc80d5.zip"],
    }
    assert set(inventories) == {"standard", "google"}
    for edition, item in inventories.items():
        assert item["edition"] == edition and item["source_commit"] == operations_history_release.COMMITS[2]
        assert item["zip_sha256"] == summary["packages"][current.intake.server(edition)]
        assert item["server_sha256"] == operations_history_release.ARCHIVES[edition]
        assert current.digest(current.data(item)) == summary["inventory_sha256"][edition]
        assert all(item[key] is False for key in FLAGS)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_wrong_release_or_edition_rejected(media, edition):
    installer = (media / current.intake.PORTAL / current.intake.server(edition)).read_bytes()
    other = "google" if edition == "standard" else "standard"
    with pytest.raises(ValueError):
        current.ref.inventory(installer, other)
    with pytest.raises(ValueError):
        prior.inventory(installer, edition)
    with pytest.raises(ValueError):
        current.ref.inventory(installer[:-1], edition)


def test_supplier_links_and_verification_command_are_current(media, checked):
    guides = current.seats(media)
    raw = current.render(*checked, guides)
    assert current.digest(raw) == PIN
    page = raw.decode()
    assert len(guides) == 4
    links = re.findall('href="([^"]+)"', page)
    assert len(links) == 9 and set(links) == set(guides) | {
        "Autograde-Portal-Desk-3405e7cc80d5/START.html", "Autograde-Portal-Desk-3405e7cc80d5.zip",
        "Autograde-File-Match-3405e7cc80d5.html", "Autograde-Notice-Review-3405e7cc80d5.html",
        "Autograde-Components-3405e7cc80d5/index.html",
    }
    assert "출하 보류" in page and "점검 이력" in page and "보고서 저장과 코드 제출" in page
    assert "python3.12 -ISB scripts/history_supplier.py --media ../output --check" in page
    assert "scripts/check_portal_supplier.py" not in page and "abc69d6ee0b9" not in page
    assert page.count("e0d6c0c18db4") == 1 and "<code>e0d6c0c18db4</code>에서 같은 판" in page
    assert all(pin in page for pin in checked[0]["packages"].values())
    assert page.count(">연동판 전용<") == 8 and "98건" in page and "14건" in page
    css, = re.findall("<style>(.*?)</style>", page, re.S)
    assert b64encode(sha256(css.encode()).digest()).decode() in page
    assert "<script" not in page and "default-src 'none'" in page


def test_check_never_creates_and_create_never_overwrites(media, checked, monkeypatch):
    # Reuse the verified inputs. All publication exercises stay in a private temporary directory.
    guides = current.seats(media)
    monkeypatch.setattr(current._engine, "inspect", lambda root: (checked[0].copy(), checked[1]))
    monkeypatch.setattr(current._engine, "seats", lambda root: guides)
    with TemporaryDirectory(prefix="ag-history-index-") as temp:
        root = Path(temp).resolve()
        index, previous = root / INDEX, root / prior.INDEX
        previous.write_bytes(b"prior")
        with pytest.raises(FileNotFoundError):
            current.verify(root, index="check")
        with pytest.raises(ValueError):
            current.verify(root, index="create", edition="google")
        assert not index.exists()
        created = current.verify(root, index="create")
        assert created == current.verify(root, index="check")
        assert created["index_sha256"] == PIN and created["seat_guides_checked"] == 4
        assert created["seat_binaries_checked"] is False
        index.write_bytes(b"edited")
        for action in ("create", "check"):
            with pytest.raises(ValueError):
                current.verify(root, index=action)
        assert index.read_bytes() == b"edited"
        index.unlink()
        index.symlink_to(previous)
        for action in ("create", "check"):
            with pytest.raises(ValueError):
                current.verify(root, index=action)
        assert index.is_symlink() and previous.read_bytes() == b"prior"
        assert set(root.iterdir()) == {index, previous}


def test_original_page_still_matches_its_saved_record(media):
    if not (media / prior.INDEX).is_file():
        pytest.skip("Provide the prior review index to compare the two supplier releases.")
    expected = json.loads((PROOF / "grade183/supplier.json").read_bytes())
    assert prior.verify(media, index="check") == expected
