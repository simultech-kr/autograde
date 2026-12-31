"""Check the pinned school handout without ever writing into the source media."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires POSIX", allow_module_level=True)

from scripts import build_assisted_delivery as prior, build_gradebook_delivery as supplier
from scripts.assisted_delivery import intake as old
from scripts.build_gradebook_delivery import intake
from test_assisted_delivery import invoke, sign


def test_supplier_uses_isolated_profiles():
    assert prior.intake is old and old is not intake
    assert intake.RELEASE == supplier.kit.LABEL == "abc69d6ee0b9"
    assert old.RELEASE == supplier.kit.release.COMMITS[1][:12] == "6927bcf50145"
    assert old.CATALOG != intake.CATALOG
    assert prior.INSTALLERS is not supplier.INSTALLERS
    assert old.FILES.keys().isdisjoint({supplier.kit.NAME})
    assert prior.FOLDER == "Autograde-Portal-Intake-" + old.RELEASE
    assert supplier.FOLDER == "Autograde-Portal-Intake-" + intake.RELEASE
    assert supplier.maintenance.kit.PIN != prior.maintenance.kit.PIN
    for key in intake.EDITIONS:
        assert prior.INSTALLERS[key, 2] == supplier.INSTALLERS[key, 1]
        assert intake.SERVER_PINS[key] != old.SERVER_PINS[key]


def test_standalone_code_and_instructions_share_exactly_the_new_release():
    receiver = supplier._receiver()
    for value in (old.RELEASE, old.CATALOG, *old.SERVER_PINS.values(), *old.FILES.values()):
        assert value.encode() not in receiver
    for value in (intake.RELEASE, intake.CATALOG, *intake.SERVER_PINS.values(), *intake.FILES.values()):
        assert value.encode() in receiver
    html = supplier._guide("a" * 64, intake.CATALOG).decode()
    assert "7b9bba1fb0d4" not in html and old.RELEASE in html and intake.RELEASE in html
    assert html.count("복귀를 위해 점수를 공개하지 마세요.") == 2
    assert html.count(intake.ARCHIVE) == 4
    assert html.count("prepare-new --expect ") == html.count("prepare --expect ") == 2
    assert "서버 설치나 갱신은 실행하지 않습니다." in html


@pytest.fixture
def scratch():
    # Orders contain ~10 MiB each. Retire these transient copies immediately,
    # including on assertion failures, rather than retaining pytest temp trees.
    with TemporaryDirectory(prefix="ag-gradebook-case-") as folder:
        yield Path(folder).resolve()
    assert not os.path.lexists(folder)


@pytest.fixture(scope="module")
def media():
    folder = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    if not folder:
        pytest.skip("Set AUTOGRADE_ASSISTED_MEDIA to the verified local review media")
    return Path(folder).resolve(strict=True)


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="ag-gradebook-catalog-") as here:
        root = Path(here).resolve()
        desk = root / supplier.FOLDER
        cli = Path(supplier.__file__).resolve()
        args = ["--media", media, "--desk", desk]
        summary = invoke(cli, "catalog", *args)
        assert summary["orders_created"] == 0 and summary["production_approved"] is False
        assert summary["sha256sums"] == supplier.SUMS and summary["manifest_sha256"] == intake.CATALOG
        assert invoke(cli, "verify", *args) == dict(summary, action="verify")
        assert not invoke(cli, "catalog", *args, rc=1)["ok"]
        yield desk
        assert invoke(cli, "verify", *args) == dict(summary, action="verify")
    assert not os.path.lexists(here)


def test_only_public_handout_in_the_reproducible_zip(media, desk):
    output = supplier.bundle(media, desk)
    assert not output["reused"]
    assert output["archive_sha256"] == "55bf23b99ae00d48772cfae08d0d90b42487a5a34140a8772e943245064e6950"
    assert supplier.bundle(media, desk) == dict(output, reused=True)
    assert set(p.name for p in desk.iterdir()) == {"SHA256SUMS", "START.html", supplier.TOOL, "delivery.json"}
    with ZipFile(desk.with_suffix(".zip")) as archive:
        assert len(archive.infolist()) == 4 and archive.testzip() is None
        for path in desk.iterdir():
            assert archive.read(desk.name + "/" + path.name) == path.read_bytes()
    with ZipFile(BytesIO((desk / supplier.TOOL).read_bytes())) as tool:
        assert tool.read("intake.py") == supplier._receiver()
    rows = json.loads((desk / "delivery.json").read_bytes())["artifacts"]
    assert len(rows) == 3 and {row["release"] for row in rows} == {intake.RELEASE}
    assert {row["name"]: row["sha256"] for row in rows} == {
        intake.ARCHIVE: "61d457a4fdfe1afeec05c3fda5dabed0155973590d59298e6205bf9711935e25",
        **{intake.server(ed): supplier.INSTALLERS[ed, 2] for ed in intake.EDITIONS},
    }


@pytest.fixture(scope="module", params=intake.EDITIONS)
def order(request, desk, media):
    edition = request.param
    with TemporaryDirectory(prefix="ag-gradebook-intake-") as here:
        root = Path(here).resolve()
        raw = (desk / "delivery.json").read_bytes()
        pin = sign(root, raw)
        assert not (root / "publisher").exists()
        cli = Path(supplier.__file__).resolve()
        delivery = root / "test order"
        flags = ["--expect", edition, "--fingerprint", pin]
        args = ["issue", "--media", media, "--desk", desk, *flags, "--signature", root / "delivery.json.sig",
                "--public-key", root / "publisher.pub", "--output", delivery]
        assert invoke(cli, *args, "--expect", edition, rc=2) is None
        assert not delivery.exists()
        reply = invoke(cli, *args)
        assert reply["signature_verified"] and reply["orders_created"] == 1 and not reply["production_approved"]
        assert not invoke(cli, *args, rc=1)["ok"]
        assert {p.name for p in delivery.iterdir()} == {intake.server(edition), intake.ARCHIVE, *intake.shared.HEADER}
        assert b"disposable-test-only" not in (delivery / "publisher.pub").read_bytes()
        yield SimpleNamespace(app=desk / supplier.TOOL, edition=edition, delivery=delivery, flags=flags,
                              other="google" if edition == "standard" else "standard")
        checked = invoke(desk / supplier.TOOL, "check", *flags, "--delivery", delivery, "--json")
        assert checked["signature_verified"] and checked["manifest_sha256"] == intake.CATALOG
    assert not os.path.lexists(here)


@pytest.mark.parametrize("mode", ["prepare", "prepare-new"])
def test_issued_order_prepares_new_or_matching_update_without_installation(order, scratch, mode):
    args = [*order.flags, "--delivery", order.delivery, "--json"]
    checked = invoke(order.app, "check", *args)
    assert checked["release"] == intake.RELEASE and checked["edition"] == order.edition
    assert checked["installed"] is checked["production_approved"] is False and checked["prepared_files"] == 0
    dest = scratch / "학교 준비 자료"
    count = 5 if mode == "prepare" else intake.COUNTS[order.edition]
    assert invoke(order.app, mode, *args, "--output", dest) == dict(checked, action=mode, prepared_files=count)
    assert invoke(order.app, mode, *args, "--output", dest, rc=1)["stage"] == "location"
    files = {p for p in dest.rglob("*") if p.is_file()}
    assert len(files) == count and all(not p.is_symlink() and not p.stat().st_mode & 0o077 for p in files)
    if mode == "prepare":
        supplier.kit.build(dest / intake.MAINTENANCE, check=True)
        setup = dest / intake.PORTAL / intake.server(order.edition)
        assert sha256(setup.read_bytes()).hexdigest() == supplier.INSTALLERS[order.edition, 2]
    else:
        root = dest / intake.installer_reader.ROOT
        assert (root / "START-HERE.md").is_file()
        info = json.loads((root / "RELEASE.json").read_bytes())
        assert info.get("google_client_available", False) is (order.edition == "google")
        assert info["trial"] and info["production_approved"] is False


@pytest.mark.parametrize("change,stage", [
    ("expect", "delivery"), ("wrong-pin", "publisher"), ("old-server", "server"),
    ("cross-edition", "server"), ("old-updater", "maintenance"), ("extra", "delivery"),
])
def test_stale_and_cross_edition_material_never_published(order, media, scratch, change, stage):
    root = scratch
    incoming = root / "mixed"
    incoming.mkdir(mode=0o700)
    flags = order.flags.copy()
    for p in order.delivery.iterdir():
        other = p
        if change == "expect":
            flags[1] = order.other
        elif change == "wrong-pin":
            flags[-1] = "SHA256:" + "a" * 43
        elif change == "old-server" and p.name == intake.server(order.edition):
            other = media / old.PORTAL / p.name
        elif change == "cross-edition" and p.name == intake.server(order.edition):
            other = media / intake.PORTAL / intake.server(order.other)
        elif change == "old-updater" and p.name == intake.ARCHIVE:
            other = media / old.ARCHIVE
        shutil.copyfile(other, incoming / p.name)
    if change == "extra":
        (incoming / "unrequested").touch()
    dest = root / "prohibited"
    for mode in ("check", "prepare", "prepare-new"):
        more = [] if mode == "check" else ["--output", dest]
        rejection = invoke(order.app, mode, *flags, "--delivery", incoming, "--json", *more, rc=1)
        assert rejection["stage"] == stage and rejection["production_approved"] is False
        assert not dest.exists() and not list(root.glob(".ag-receive-*"))


@pytest.mark.parametrize("change", ["cross-edition", "old-server", "old-updater", "old-guide"])
def test_supplier_never_generates_a_catalog_from_mixed_inputs(media, scratch, change):
    source = scratch / "source"
    selected = source / intake.PORTAL
    selected.mkdir(parents=True, mode=0o700)
    for edition in intake.EDITIONS:
        relative = intake.PORTAL / intake.server(edition)
        if edition == "standard" and change == "cross-edition":
            relative = intake.PORTAL / intake.server("google")
        elif edition == "standard" and change == "old-server":
            relative = old.PORTAL / intake.server(edition)
        shutil.copyfile(media / relative, selected / intake.server(edition))
    shutil.copytree(media / intake.MAINTENANCE, source / intake.MAINTENANCE)
    if change == "old-guide":
        shutil.copyfile(media / old.MAINTENANCE / "Mac.html", source / intake.MAINTENANCE / "Mac.html")
    shutil.copyfile(media / (old.ARCHIVE if change == "old-updater" else intake.ARCHIVE), source / intake.ARCHIVE)
    desk = scratch / supplier.FOLDER
    with pytest.raises(ValueError):
        supplier.publish(source, desk)
    assert not desk.exists() and not list(scratch.glob(".ag-receive-*"))
