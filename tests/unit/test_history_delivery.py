"""Exercise the history release's isolated publisher, verifier and both material layouts."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires POSIX", allow_module_level=True)

from scripts import build_gradebook_delivery as template
from scripts import build_history_delivery as publisher
from scripts import build_readiness_delivery as previous
from scripts.assisted_delivery.profile import bind
from test_assisted_delivery import invoke, sign


def test_private_profiles_and_current_operator_copy():
    assert publisher.FOLDER == "Autograde-Portal-Intake-3405e7cc80d5"
    assert publisher.intake.RELEASE == publisher.kit.release.COMMITS[2][:12]
    assert publisher.maintenance.kit is publisher.kit and previous.maintenance.kit is previous.kit
    assert publisher.intake.COUNTS == {"standard": 501, "google": 502}
    assert previous.intake.COUNTS == template.intake.COUNTS == {"standard": 499, "google": 500}
    assert len({id(v.intake) for v in (publisher, previous, template)}) == 3
    assert len({id(v._engine) for v in (publisher, previous, template)}) == 3
    for edition in publisher.intake.EDITIONS:
        assert previous.INSTALLERS[edition, 2] == publisher.INSTALLERS[edition, 1]
    page = publisher._guide("1" * 64, publisher.CATALOG).decode()
    for key in ("점검 이력", "학생별 보고서 저장", "코드 제출", "운영 승인을 받지 않았습니다"):
        assert key in page
    assert page.count("성적표 복원 초안을 공개하거나 삭제할 필요가 없습니다") == 2
    assert page.count(publisher.intake.ARCHIVE) == 4
    assert "<script" not in page
    assert previous.intake.RELEASE in page
    assert all(version not in page for version in ("abc69d6ee0b9", "7b9bba1fb0d4", "6927bcf50145"))
    for edition, count in publisher.intake.COUNTS.items():
        article = page.partition(f'<article class="new {edition}">')[2].partition("</article>")[0]
        assert f"파일 {count}개가" in article
        assert article.count("--expect " + edition) == 2


def test_installed_receiver_uses_only_new_catalog_and_inventory():
    text = publisher._receiver().decode()
    assert 'COUNTS = {"standard": 501, "google": 502}' in text
    for intake, expected in ((publisher.intake, True), (previous.intake, False), (template.intake, False)):
        for pin in [intake.RELEASE, intake.CATALOG, *intake.FILES.values(), *intake.SERVER_PINS.values()]:
            assert (pin in text) is expected


@pytest.mark.parametrize("counts", [{"standard": 501}, {"standard": 501, "google": False},
                                    {"standard": 0, "google": 502}])
def test_malformed_profile_rejected(counts):
    with pytest.raises(ValueError):
        bind(publisher.kit, counts=counts, catalog_pin=publisher.CATALOG, sums_pin=publisher.SUMS,
             files=publisher.FILES, notes=publisher._notes)


@pytest.fixture(scope="module")
def media():
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    if not location:
        pytest.skip("Set AUTOGRADE_ASSISTED_MEDIA to the local reviewed media root.")
    return Path(location).resolve(strict=True)


def test_review_kit_rebuilds_all_four_files_without_modifying_originals(media):
    desk = media / publisher.FOLDER
    archive = desk.with_suffix(".zip")
    before = archive.stat()
    assert sha256(archive.read_bytes()).hexdigest() == "fef27aacf03c92a1386bd97695bf2c7eb3d818c4f9445891ea28c54f2115f4e6"
    result = publisher.bundle(media, desk)
    assert result["reused"] and result["orders_created"] == 0 and result["production_approved"] is False
    assert result["sha256sums"] == publisher.SUMS and result["manifest_sha256"] == publisher.CATALOG
    with ZipFile(archive) as package:
        assert package.testzip() is None and len(package.infolist()) == 4
        for filename, data in publisher.handout(media).items():
            assert package.read(f"{desk.name}/{filename}") == (desk / filename).read_bytes() == data
    assert before.st_mtime_ns == archive.stat().st_mtime_ns


@pytest.mark.parametrize("edition", publisher.intake.EDITIONS)
def test_stale_installation_counts_stop_publication(media, edition, monkeypatch, tmp_path):
    monkeypatch.setitem(publisher.intake.COUNTS, edition, previous.intake.COUNTS[edition])
    out = tmp_path.resolve() / publisher.FOLDER
    with pytest.raises(ValueError, match="파일 수"):
        publisher.publish(media, out)
    assert not out.exists()


@pytest.fixture(scope="module", params=publisher.intake.EDITIONS)
def order(request, media):
    edition = request.param
    desk = media / publisher.FOLDER
    with TemporaryDirectory(prefix="history-order-") as folder:
        root = Path(folder).resolve()
        fingerprint = sign(root, (desk / "delivery.json").read_bytes())
        assert not (root / "publisher").exists()
        incoming = root / "시험용 수령 자료"
        flags = ["--expect", edition, "--fingerprint", fingerprint]
        command = [Path(publisher.__file__), "issue", "--media", media, "--desk", desk, *flags,
                   "--signature", root / "delivery.json.sig", "--public-key", root / "publisher.pub",
                   "--output", incoming]
        result = invoke(*command)
        assert result["signature_verified"] and result["orders_created"] == 1 and not result["production_approved"]
        assert not invoke(*command, rc=1)["ok"]
        assert {p.name for p in incoming.iterdir()} == {
            publisher.intake.server(edition), publisher.intake.ARCHIVE, *publisher.intake.shared.HEADER}
        yield desk / publisher.TOOL, incoming, edition, flags
        final = invoke(desk / publisher.TOOL, "check", *flags, "--delivery", incoming, "--json")
        assert final["signature_verified"] and final["manifest_sha256"] == publisher.CATALOG
    assert not os.path.lexists(folder)


@pytest.mark.parametrize("mode", ["prepare", "prepare-new"])
def test_exact_count_and_edition_in_signed_receipt(order, mode):
    tool, incoming, edition, flags = order
    with TemporaryDirectory(prefix="history-prepare-") as folder:
        target = Path(folder).resolve() / "새 준비 폴더"
        cmd = [tool, mode, *flags, "--delivery", incoming, "--output", target, "--json"]
        result = invoke(*cmd)
        assert result["signature_verified"] and not result["installed"]
        assert result["edition"] == edition and result["release"] == publisher.intake.RELEASE
        count = publisher.intake.COUNTS[edition] if mode == "prepare-new" else 5
        assert result["prepared_files"] == count == sum(path.is_file() for path in target.rglob("*"))
        assert invoke(*cmd, rc=1)["stage"] == "location"
        if mode == "prepare-new":
            base = target / publisher.intake.installer_reader.ROOT
            info = json.loads((base / "RELEASE.json").read_bytes())
            assert info["source_commit"] == publisher.kit.release.COMMITS[2]
            assert info.get("google_client_available", False) is (edition == "google")
            assert all((base / "source/src/autograde" / f"operations_{part}.py").is_file()
                       for part in ("history", "reasons"))
        else:
            publisher.kit.build(target / publisher.intake.MAINTENANCE, check=True)
            server = target / publisher.intake.PORTAL / publisher.intake.server(edition)
            assert sha256(server.read_bytes()).hexdigest() == publisher.INSTALLERS[edition, 2]
    assert not os.path.lexists(folder)


@pytest.mark.parametrize("change,step", [("older", "server"), ("tool", "maintenance"),
                                         ("edition", "server"), ("fingerprint", "publisher")])
def test_refuse_mixed_signed_order_without_extracting_files(order, media, change, step):
    tool, incoming, edition, flags = order
    flags = flags.copy()
    if change == "fingerprint":
        flags[-1] = "SHA256:" + "a" * 43
    with TemporaryDirectory(prefix="history-mix-") as folder:
        root = Path(folder).resolve()
        mixed = root / "mixed"
        mixed.mkdir(mode=0o700)
        for path in incoming.iterdir():
            source = path
            if path.name == publisher.intake.server(edition):
                if change == "older":
                    source = media / previous.intake.PORTAL / path.name
                if change == "edition":
                    other = "google" if edition == "standard" else "standard"
                    source = media / publisher.intake.PORTAL / publisher.intake.server(other)
            if change == "tool" and path.name == publisher.intake.ARCHIVE:
                source = media / previous.intake.ARCHIVE
            shutil.copyfile(source, mixed / path.name)
        for mode in ("prepare", "prepare-new"):
            failure = invoke(tool, mode, *flags, "--delivery", mixed, "--output", root / "missing", "--json", rc=1)
            assert failure["stage"] == step and failure["production_approved"] is False
            assert set(root.iterdir()) == {mixed}
    assert not os.path.lexists(folder)
