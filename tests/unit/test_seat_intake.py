"""Check-only and interrupted supplier preparation, without issuing any delivery ZIP."""
from hashlib import sha256
import os
from pathlib import Path
import shutil

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu supplier preparation", allow_module_level=True)

from scripts import build_seat_intake as prepare


@pytest.fixture
def target(tmp_path):
    return tmp_path.resolve() / "readiness.html"


def test_verification_never_creates_a_missing_file(target):
    with pytest.raises(ValueError):
        prepare._component(target, b"expected", True)
    assert not target.exists()


@pytest.mark.parametrize("existing", ["changed", "dangling", "link", "folder"])
@pytest.mark.parametrize("check", [True, False])
def test_no_existing_material_can_be_replaced(target, check, existing):
    raw = b"reviewed"
    other = target.with_name("private")
    if existing == "changed":
        target.write_bytes(b"changed")
    elif existing == "folder":
        target.mkdir()
    else:
        if existing == "link":
            other.write_bytes(raw)
        target.symlink_to(other)
    before = target.lstat()
    with pytest.raises((ValueError, OSError)):
        prepare._component(target, raw, check)
    assert os.path.samestat(target.lstat(), before)
    if existing == "changed":
        assert target.read_bytes() == b"changed"
    if existing == "link":
        assert other.read_bytes() == raw
    else:
        assert not other.exists()


def test_existing_identical_step_is_read_only(target):
    pin = sha256(b"page").hexdigest()
    assert prepare._component(target, b"page", False) == pin
    stat = target.stat()
    for check in (False, True):
        assert prepare._component(target, b"page", check) == pin
        assert target.stat().st_ctime_ns == stat.st_ctime_ns


def test_fresh_intake_resumes_without_repacking_customer_orders(tmp_path):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Offline source and runtime archives required")
    original = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    media = tmp_path.resolve() / "fresh"
    media.mkdir()
    version = prepare.SEAT
    review = f"Autograde-Portal-Review-{version}"
    runtime = "Autograde-Ubuntu-Check-08ca712571a0"
    # Only copy reviewed inputs to this private trial, never answer from the published catalog.
    shutil.copytree(original / review / "candidate", media / review / "candidate", symlinks=True)
    (media / runtime).mkdir()
    for cpu in ("amd64", "arm64"):
        name = f"Autograde-Check-ubuntu-{cpu}.pyz"
        shutil.copyfile(original / runtime / name, media / runtime / name, follow_symlinks=False)

    def identities():
        return {path: (path.stat().st_ino, path.stat().st_ctime_ns)
                for path in media.rglob("*") if path.is_file()}

    start = identities()
    with pytest.raises(ValueError):
        prepare.prepare(media, check=True)
    assert identities() == start
    result = prepare.prepare(media)
    assert result["production_approved"] is False and result["orders_created"] == 0
    assert result["intake_sha256"] == prepare.guided.SEAT_CATALOG_PIN
    page = media / f"Autograde-Ubuntu-Handover-{version}.html"
    assert page.is_file()
    assert not list(media.rglob("Autograde-Classroom-*.zip"))
    page.unlink()
    previous = identities()
    assert sum(p.stat().st_size for p in previous if p not in start) < 1 << 20
    assert prepare.prepare(media) == result
    complete = identities()
    assert all(complete[p] == info for p, info in previous.items())
    assert prepare.prepare(media, check=True) == result
    assert identities() == complete
    probe = media / f"Autograde-Ubuntu-Preflight-{version}.py"
    probe.write_bytes(b"changed")
    with pytest.raises(ValueError):
        prepare.prepare(media)
    assert probe.read_bytes() == b"changed"
