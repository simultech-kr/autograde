"""Exercise the internal review screen, leaving the supplier's media read-only."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("Institutional packaging requires POSIX", allow_module_level=True)

from scripts import check_portal_supplier as review


@pytest.fixture(scope="module")
def media():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(supplied or Path(__file__).resolve().parents[3] / "output").resolve()
    if not supplied and not (root / review.desk.FOLDER).is_dir():
        pytest.skip("Provide the reviewed media and institution desk.")
    return root


@pytest.fixture(scope="module")
def checked(media):
    return review.inspect(media)


def test_supplier_reference_is_consistent_and_contains_no_approval(checked):
    summary, items = checked
    assert summary["media_verified"] and summary["orders_created"] == 0
    assert all(summary[key] is False for key in ("delivery_signature_checked", "full_sbom", "license_review_complete",
                                                 "production_approved", "redistribution_approved"))
    assert len(summary["packages"]) == 3
    assert summary["inventory_sha256"] == {
        "standard": "0d60955a361b2f6a7aa23a9783e85712b1acd60f9245a9bbe18135724cca384a",
        "google": "76a287184de3644f143054d808507a61a63a19a698c4f05800b92565f5a8a442",
    }
    for ed, entry in items.items():
        assert sha256(review.data(entry)).hexdigest() == summary["inventory_sha256"][ed]
        assert entry["zip_sha256"] == summary["packages"]["Autograde-Portal-" + ed + ".zip"]


def test_only_current_tool_and_seat_guides_are_linked(checked, media):
    pages = review.seats(media)
    page = review.render(*checked, pages).decode()
    assert "<script" not in page and "default-src 'none'" in page and "출하 보류" in page
    css, = re.findall("<style>(.*?)</style>", page, re.S)
    assert b64encode(sha256(css.encode()).digest()).decode() in page
    assert set(re.findall('href="([^"]+)"', page)) == set(pages) | {
        review.desk.FOLDER + ".zip", review.desk.FOLDER + "/START.html"}
    assert len(pages) == 4 and "00-Autograde.html" not in page
    assert page.count(">연동판 전용<") == 8 and page.count(">공통<") == 24
    assert page.count(">제외<") == 4 and "98건" in page and "14건" in page
    for pin in checked[0]["packages"].values():
        assert pin in page
    assert "semver@7.3.2" in page and "semver@7.8.6" in page


def test_index_never_rewrites_a_prior_or_edited_screen(checked, media, monkeypatch):
    # Use only the small, pinned seat inputs here. Full media are checked in the fixture.
    monkeypatch.setattr(review, "inspect", lambda root: (checked[0].copy(), checked[1]))
    with TemporaryDirectory(prefix="ag-supplier-") as tmp:
        work = Path(tmp).resolve()
        for link in review.seats(media):
            source = media / link
            (work / link).parent.mkdir()
            for name in (source.name, "SHA256SUMS"):
                dst = (work / link).parent / name
                shutil.copyfile(source.parent / name, dst)
        legacy = work / "00-Autograde.html"
        legacy.write_bytes(b"prior")
        index = work / review.INDEX
        with pytest.raises(FileNotFoundError):
            review.verify(work, index="check")
        assert not index.exists()
        proof = review.verify(work, index="create")
        assert proof["seat_guides_checked"] == 4 and proof["seat_binaries_checked"] is False
        assert review.verify(work, index="check") == proof
        assert sha256(index.read_bytes()).hexdigest() == proof["index_sha256"]
        index.write_bytes(b"edited")
        for action in ("create", "check"):
            with pytest.raises(ValueError):
                review.verify(work, index=action)
        assert index.read_bytes() == b"edited"
        index.unlink()
        index.symlink_to(legacy)
        for action in ("create", "check"):
            with pytest.raises(ValueError):
                review.verify(work, index=action)
        index.unlink()
        dst.write_bytes(b"other version")
        with pytest.raises(ValueError):
            review.verify(work, index="create")
        assert legacy.read_bytes() == b"prior" and not index.exists()
        assert not list(work.glob(".ag-*"))


@pytest.mark.parametrize("field", ["DESK_ZIP", "DESK_SUMS"])
def test_incompatible_desk_blocks_inventory(media, monkeypatch, field):
    monkeypatch.setattr(review, field, "0" * 64)
    with pytest.raises(ValueError, match="검토판"):
        review.verify(media, edition="standard")


def test_cannot_create_an_index_during_inventory(media):
    with pytest.raises(ValueError):
        review.verify(media, index="create", edition="google")
