"""First-install media and standalone receipt with temporary test signatures."""
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institution receipt requires POSIX descriptors", allow_module_level=True)

from scripts import build_service_delivery as service, build_deadlines_delivery as school
from test_assisted_delivery import invoke, sign

ARCHIVE = "25c93c20bd99090ff8f6e7af4121698a817aad914fa7178b89c5cd99d21224bb"


def test_first_install_receiver_is_distinct_from_school_upgrade():
    assert service.FOLDER == "Autograde-Portal-Intake-81c570880dc0"
    assert service.intake.COUNTS == {"standard": 505, "google": 506}
    assert school.intake.COUNTS == {"standard": 503, "google": 504}
    assert service._engine is not school._engine and service.maintenance.kit is service.kit
    assert school.maintenance.kit is school.kit
    source = service._receiver().decode()
    assert '("check", "prepare-new")' in source
    for profile, present in ((service, True), (school, False)):
        for pin in (profile.intake.RELEASE, profile.CATALOG, *profile.intake.SERVER_PINS.values(), *profile.FILES.values()):
            assert (pin in source) is present


@pytest.mark.parametrize("edition", service.intake.EDITIONS)
def test_guide_never_offers_older_versions_or_a_transition(edition):
    page = service._guide("1" * 64, service.CATALOG).decode()
    assert "운영 승인을 받지 않았습니다" in page and "이전 버전은 필요 없습니다" in page
    assert "Autograde-Offline-Intake-" + service.intake.RELEASE in page
    assert not any(word in page for word in ("<script", "갱신", "upgrade", "rollback", "prepare --expect",
                                              "복귀", "6927bcf50145", "7b9bba1fb0d4", school.intake.RELEASE))
    assert page.count("<article") == 2 and page.count('type="radio"') == 2
    article = page.split(f'<article class="new {edition}">')[1].split("</article>")[0]
    assert article.count(service.intake.ARCHIVE) == article.count(service.intake.server(edition)) == 1
    assert f"파일 {service.intake.COUNTS[edition]}개" in article and article.count("--expect " + edition) == 2
    command = unescape(article.split("<pre><code>")[1].split("</code></pre>")[0])
    assert "check --expect " in command and "prepare-new --expect " in command
    subprocess.run(["/bin/bash", "-n"], input=command, check=True, text=True)


@pytest.fixture(scope="module")
def media():
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    base = Path(location) if location else service.ROOT.parent / "output"
    if not location and not (base / service.intake.PORTAL).is_dir():
        pytest.skip("Supply the two verified service installers and their maintenance kit")
    return base.resolve(strict=True)


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="ag-service-intake-") as temp:
        path = Path(temp).resolve() / service.FOLDER
        args = ("--media", media, "--desk", path)
        for verb in ("catalog", "--check", "bundle", "bundle"):
            result = invoke(service.__file__, verb, *args)
            assert result["orders_created"] == 0 and result["production_approved"] is False
            assert result["manifest_sha256"] == service.CATALOG and result["sha256sums"] == service.SUMS
            if verb == "bundle":
                assert result["archive_sha256"] == ARCHIVE
        yield path
    assert not os.path.lexists(temp)


def test_independent_handout_contains_no_order_or_signing_material(desk):
    archive = desk.with_suffix(".zip")
    assert sha256(archive.read_bytes()).hexdigest() == ARCHIVE
    with ZipFile(archive) as packed:
        names = {service.TOOL, "delivery.json", "START.html", "SHA256SUMS"}
        assert len(packed.infolist()) == len(names) and {path.name for path in desk.iterdir()} == names
        for name in names:
            assert packed.read(desk.name + "/" + name) == (desk / name).read_bytes()
    raw = (desk / "delivery.json").read_bytes()
    for edition in service.intake.EDITIONS:
        server, diagnosis = service.intake.rows(raw, edition)
        assert server["sha256"] == service.INSTALLERS[edition, 2] != school.INSTALLERS[edition, 2]
        assert diagnosis["sha256"] == "5927684b7dde509e65de8ad0691d4963cde5df69cfaf09ce3512d311725b24a2"
        with pytest.raises(ValueError):
            school.intake.rows(raw, edition)


@pytest.mark.parametrize("edition", service.intake.EDITIONS)
def test_incorrect_installer_counts_fail_before_publication(media, edition, monkeypatch, tmp_path):
    monkeypatch.setitem(service.intake.COUNTS, edition, school.intake.COUNTS[edition])
    folder = tmp_path.resolve() / service.FOLDER
    with pytest.raises(ValueError, match="파일 수"):
        service.publish(media, folder)
    assert not folder.exists()


@pytest.mark.parametrize("edition", service.intake.EDITIONS)
def test_signed_first_install_refuses_bad_delivery_then_prepares_new_tree(media, desk, edition):
    with TemporaryDirectory(prefix="ag-new-school-") as temp:
        root = Path(temp).resolve()
        output, order = root / "새 준비 폴더", root / "모의 학교"
        fingerprint = sign(root, (desk / "delivery.json").read_bytes())
        result = invoke(service.__file__, "issue", "--media", media, "--desk", desk, "--expect", edition,
                        "--signature", root / "delivery.json.sig", "--public-key", root / "publisher.pub",
                        "--fingerprint", fingerprint, "--output", order)
        assert result["signature_verified"] and result["edition"] == edition and result["orders_created"] == 1
        tool = desk / service.TOOL
        args = ("--delivery", order, "--fingerprint", fingerprint, "--json")
        prepare = ("--expect", edition, *args, "--output", output)
        invoke(tool, "prepare", *prepare, rc=2)
        other = next(name for name in service.intake.EDITIONS if name != edition)
        assert invoke(tool, "check", "--expect", other, *args, rc=1)["stage"] == "delivery"
        for name, stage in (("delivery.json.sig", "publisher"),
                            (service.intake.server(edition), "server"), (service.intake.ARCHIVE, "maintenance")):
            with (order / name).open("r+b") as stream:
                start = stream.read(1)
                stream.seek(0)
                stream.write(bytes([start[0] ^ 1]))
                stream.flush()
                assert invoke(tool, "prepare-new", *prepare, rc=1)["stage"] == stage
                assert not os.path.lexists(output)
                stream.seek(0)
                stream.write(start)
        assert invoke(tool, "check", "--expect", edition, *args)["prepared_files"] == 0
        receipt = invoke(tool, "prepare-new", *prepare)
        assert receipt["signature_verified"] and receipt["production_approved"] is receipt["installed"] is False
        assert receipt["prepared_files"] == service.intake.COUNTS[edition]
        folder = output / service.intake.installer_reader.ROOT
        assert sum(path.is_file() for path in output.rglob("*")) == receipt["prepared_files"]
        assert (folder / "START-HERE.md").is_file()
        meta = json.loads((folder / "RELEASE.json").read_bytes())
        assert meta["source_commit"] == service.kit.release.COMMITS[2] and meta["source_files"] == 491
        assert meta.get("google_client_available", False) is (edition == "google")
        before = (folder / "SHA256SUMS").read_bytes()
        assert invoke(tool, "prepare-new", *prepare, rc=1)["stage"] == "location"
        assert (folder / "SHA256SUMS").read_bytes() == before
    assert not os.path.lexists(temp)
