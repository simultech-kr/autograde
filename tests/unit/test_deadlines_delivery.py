"""Exercise both delivery profiles and staging layouts. Never sign or issue an order."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institution intake requires POSIX descriptors", allow_module_level=True)

from scripts import build_deadlines_delivery as current, build_history_delivery as prior
from test_assisted_delivery import invoke

ARCHIVE = "d2134958d0a791e5ce10e39fbb9c188538278fae07e64ffec17db1c6fbd10e91"


def test_independent_suppliers_and_embedded_receiver():
    assert current.FOLDER == "Autograde-Portal-Intake-3d1ca87cd4ba"
    assert current.intake.RELEASE == current.kit.release.COMMITS[2][:12]
    assert current.intake.COUNTS == {"standard": 503, "google": 504}
    assert prior.intake.COUNTS == {"standard": 501, "google": 502}
    assert prior.intake.RELEASE == current.kit.release.COMMITS[1][:12]
    assert current._engine is not prior._engine and current.maintenance is not prior.maintenance
    assert current.maintenance.kit is current.kit and prior.maintenance.kit is prior.kit
    assert current.kit.release.REVERSE is None
    text = current._receiver().decode()
    assert 'COUNTS = {"standard": 503, "google": 504}' in text
    for tool, present in ((current, True), (prior, False)):
        for value in (tool.intake.RELEASE, tool.CATALOG, *tool.intake.SERVER_PINS.values(), *tool.FILES.values()):
            assert (value in text) is present


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guide_selects_only_the_matching_forward_upgrade_or_fresh_install(edition):
    page = current._guide("1" * 64, current.CATALOG).decode()
    assert "<script" not in page and "운영 승인을 받지 않았습니다" in page
    assert all(label in page for label in ("Ubuntu 24.04 ARM64", "실물 Ubuntu AMD64 검증 대기", "Apple Silicon Mac"))
    assert all(stale not in page for stale in ("e0d6c0c18db4", "6927bcf50145", "7b9bba1fb0d4",
                                               "rollback", "복귀", "Ubuntu 24.04 설치 검증 대기"))
    assert "첫 학생만 마감을 연장" in page and "연장 사유는 보이지 않는지" in page
    assert current.INSTALLERS[edition, 1] == prior.INSTALLERS[edition, 2]
    for mode in ("new", "upgrade"):
        article = page.split(f'<article class="{mode} {edition}">')[1].split("</article>")[0]
        assert article.count(current.intake.ARCHIVE) == 1
        assert article.count("--expect " + edition) == 2
        if mode == "upgrade":
            assert "prepare --expect " in article and "prepare-new" not in article
            for notice in ("새 백업과 복원 연습", "교체 직후에는 DB가 28", "처음 기동하면 스키마 29",
                           "이전한 DB를 구판 프로그램으로 열 수 없습니다", "recover-upgrade", "3405e7cc80d5"):
                assert notice in article
        else:
            assert "prepare-new --expect " in article
            assert f"파일 {current.intake.COUNTS[edition]}개가" in article


@pytest.fixture(scope="module")
def media():
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    base = Path(location) if location else current.ROOT.parent / "output"
    if not location and not (base / current.intake.PORTAL).is_dir():
        pytest.skip("Supply reviewed institution installers and the maintenance package")
    return base.resolve(strict=True)


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="deadline-intake-") as root:
        folder = Path(root).resolve() / current.FOLDER
        options = ("--media", media, "--desk", folder)
        for verb in ("catalog", "--check", "verify", "bundle", "bundle"):
            archive = folder.with_suffix(".zip")
            before = archive.stat() if archive.exists() else None
            result = invoke(current.__file__, verb, *options)
            assert result["orders_created"] == 0 and result["production_approved"] is False
            assert result["manifest_sha256"] == current.CATALOG and result["sha256sums"] == current.SUMS
            if verb == "bundle":
                assert result["reused"] is bool(before) and result["archive_sha256"] == ARCHIVE
                if before:
                    assert before.st_mtime_ns == archive.stat().st_mtime_ns
        yield folder
    assert not os.path.lexists(root)


def test_reproducible_independent_handout(media, desk):
    files = current.handout(media)
    assert set(files) == {"delivery.json", "START.html", "SHA256SUMS", "Update-Intake.pyz"}
    archive = desk.with_suffix(".zip")
    assert sha256(archive.read_bytes()).hexdigest() == ARCHIVE
    with ZipFile(archive) as package:
        assert len(package.infolist()) == 4
        for name, body in files.items():
            assert package.read(desk.name + "/" + name) == body == (desk / name).read_bytes()
    for edition in current.intake.EDITIONS:
        with pytest.raises(ValueError):
            prior.intake.rows(files["delivery.json"], edition)
        server, upgrade = current.intake.rows(files["delivery.json"], edition)
        assert server["sha256"] == current.INSTALLERS[edition, 2]
        assert upgrade["name"] == current.intake.ARCHIVE
        assert upgrade["sha256"] == "929ab822bdd1945561f21bf8a1ce63cec1a523d128b2a9bc839d7b69c5739877"


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_reject_old_counts_before_publication(media, tmp_path, edition, monkeypatch):
    monkeypatch.setitem(current.intake.COUNTS, edition, prior.intake.COUNTS[edition])
    out = tmp_path.resolve() / current.FOLDER
    with pytest.raises(ValueError, match="파일 수"):
        current.publish(media, out)
    assert not out.exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_new_and_upgrade_layouts_from_verified_media(media, desk, edition):
    # Exercise staging separately from the authorization path. These are the
    # immutable source artifacts, never an institution's delivered order.
    server, update = current.intake.rows((desk / "delivery.json").read_bytes(), edition)
    archive = media / current.intake.PORTAL / server["name"]
    with TemporaryDirectory(prefix="deadline-materials-") as work:
        root = Path(work).resolve()
        fresh, switch = root / "fresh", root / "upgrade"
        fresh.mkdir(mode=0o700)
        switch.mkdir(mode=0o700)
        with archive.open("rb") as stream, (media / update["name"]).open("rb") as tool:
            current.intake._prepare_new(fresh, edition, stream)
            current.intake._prepare(switch, server, [stream, tool])
        base = fresh / current.intake.installer_reader.ROOT
        meta = json.loads((base / "RELEASE.json").read_bytes())
        assert meta["source_commit"] == current.kit.release.COMMITS[2] and meta["source_files"] == 489
        assert meta.get("google_client_available", False) is (edition == "google")
        assert sum(p.is_file() for p in fresh.rglob("*")) == current.intake.COUNTS[edition]
        for name in ("student_deadlines", "instructor_student_deadlines"):
            assert (base / "source/src/autograde" / (name + ".py")).is_file()
        assert sum(p.is_file() for p in switch.rglob("*")) == 5
        assert sha256((switch / current.intake.PORTAL / server["name"]).read_bytes()).hexdigest() == server["sha256"]
        current.kit.build(switch / current.intake.MAINTENANCE, check=True)
    assert not os.path.lexists(work)


@pytest.mark.parametrize("mode", ["prepare", "prepare-new"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_standalone_tool_requires_a_valid_publisher_before_preparation(desk, tmp_path, mode, edition):
    files = tmp_path.resolve() / "invalid"
    files.mkdir(mode=0o700)
    for name in [*current.intake.shared.HEADER, current.intake.server(edition), current.intake.ARCHIVE]:
        (files / name).write_bytes(b"invalid")
    out = tmp_path.resolve() / "new"
    row = invoke(desk / current.TOOL, mode, "--expect", edition, "--delivery", files,
                 "--fingerprint", "SHA256:" + "a" * 43, "--output", out, "--json", rc=1)
    assert row["stage"] == "publisher" and row["ok"] is False and not out.exists()


def test_preexisting_catalog_and_archive_are_never_overwritten(media, tmp_path):
    folder = tmp_path.resolve() / current.FOLDER
    current.publish(media, folder)
    archive = folder.with_suffix(".zip")
    archive.write_bytes(b"keep")
    with pytest.raises(ValueError):
        current.bundle(media, folder)
    assert archive.read_bytes() == b"keep"
    receipt = folder / "delivery.json"
    receipt.write_bytes(b"preserve")
    for verify in (True, False):
        with pytest.raises((OSError, ValueError)):
            current.publish(media, folder, verify=verify)
    assert receipt.read_bytes() == b"preserve"
