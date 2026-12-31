"""Confirm independent intake versions and exercise both signed readiness orders offline."""
from hashlib import sha256
from io import BytesIO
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

from scripts import build_gradebook_delivery as old, build_readiness_delivery as supplier
from scripts.build_readiness_delivery import intake
from test_assisted_delivery import invoke, sign


def test_versions_are_independent_and_have_different_rollback_advice():
    assert supplier.FOLDER == "Autograde-Portal-Intake-e0d6c0c18db4"
    assert supplier.maintenance.kit is supplier.kit and old.maintenance.kit is old.kit
    assert old.intake is not intake and old.intake.RELEASE == "abc69d6ee0b9"
    assert old.intake.ARCHIVE != intake.ARCHIVE
    assert old.INSTALLERS is not supplier.INSTALLERS
    for edition in intake.EDITIONS:
        assert supplier.INSTALLERS[edition, 1] == old.INSTALLERS[edition, 2]
    pins = "a" * 64, supplier.CATALOG
    page = supplier._guide(*pins).decode()
    assert "6927bcf50145" not in page and "7b9bba1fb0d4" not in page
    assert page.count("성적표 복원 초안을 공개하거나 삭제할 필요가 없습니다.") == 2
    assert page.count("서버 설치나 갱신은 실행하지 않습니다.") == 1
    assert page.count(intake.ARCHIVE) == 4
    assert "이전 프로그램으로 돌아갈 수 없습니다" not in page
    assert "이전 프로그램으로 돌아갈 수 없습니다" in old._guide(*pins).decode()


def test_bundled_receiver_is_pinned_to_current_maintenance_and_both_editions():
    receiver = supplier._receiver()
    assert all(p.encode() in receiver for p in
               (intake.CATALOG, intake.RELEASE, *intake.SERVER_PINS.values(), *intake.FILES.values()))
    prior = old.intake
    assert not any(p.encode() in receiver for p in
                   (prior.CATALOG, prior.RELEASE, *prior.SERVER_PINS.values(), *prior.FILES.values()))


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    if not path:
        pytest.skip("Provide AUTOGRADE_ASSISTED_MEDIA for the reviewed installation kits.")
    return Path(path).resolve(strict=True)


def test_actual_intake_catalog_and_executable_are_reproducible(media):
    desk = media / supplier.FOLDER
    assert supplier.publish(media, desk, verify=True)["sha256sums"] == supplier.SUMS
    assert desk.with_suffix(".zip").is_file()
    payload = desk.with_suffix(".zip").read_bytes()
    assert sha256(payload).hexdigest() == "77155c4bc42ef3919dbbdf8b72490961180c18e69bde420146071779b5f17540"
    with ZipFile(BytesIO(payload)) as archive:
        assert len(archive.infolist()) == 4 and archive.testzip() is None
        assert set(archive.namelist()) == {desk.name + "/" + f for f in
                                         ("SHA256SUMS", "START.html", "delivery.json", supplier.TOOL)}
        for name, content in supplier.handout(media).items():
            assert archive.read(desk.name + "/" + name) == (desk / name).read_bytes() == content
    rows = json.loads(supplier.catalog(media))["artifacts"]
    assert len(rows) == 3 and all(row["release"] == intake.RELEASE for row in rows)
    assert {row["name"]: row["sha256"] for row in rows} == {
        intake.ARCHIVE: "6446e9d92a2cfb0766ed8b5a6f32edcc7ae7fc0e66b34ec345153af9c9348e95",
        **{intake.server(ed): supplier.INSTALLERS[ed, 2] for ed in intake.EDITIONS}}


@pytest.fixture(scope="module", params=intake.EDITIONS)
def order(request, media):
    desk = media / supplier.FOLDER
    edition = request.param
    with TemporaryDirectory(prefix="ag-readiness-order-") as stage:
        root = Path(stage).resolve()
        pin = sign(root, (desk / "delivery.json").read_bytes())
        assert not (root / "publisher").exists()
        incoming = root / "기관 시험"
        flags = ["--expect", edition, "--fingerprint", pin]
        cmd = [Path(supplier.__file__), "issue", "--media", media, "--desk", desk, *flags,
               "--signature", root / "delivery.json.sig", "--public-key", root / "publisher.pub",
               "--output", incoming]
        answer = invoke(*cmd)
        assert answer["signature_verified"] and answer["orders_created"] == 1 and not answer["production_approved"]
        assert not invoke(*cmd, rc=1)["ok"]
        assert {p.name for p in incoming.iterdir()} == {intake.server(edition), intake.ARCHIVE, *intake.shared.HEADER}
        yield desk / supplier.TOOL, incoming, flags, edition
        assert invoke(desk / supplier.TOOL, "check", *flags, "--delivery", incoming,
                      "--json")["manifest_sha256"] == supplier.CATALOG
    assert not os.path.lexists(stage)


@pytest.mark.parametrize("mode", ["prepare", "prepare-new"])
def test_prepare_only_requested_materials(order, mode):
    tool, incoming, flags, edition = order
    with TemporaryDirectory(prefix="ag-readiness-prepare-") as scratch:
        target = Path(scratch).resolve() / "자료 준비"
        cmd = [tool, mode, *flags, "--delivery", incoming, "--output", target, "--json"]
        result = invoke(*cmd)
        assert result["edition"] == edition and result["release"] == intake.RELEASE
        assert result["signature_verified"] and not result["installed"]
        assert result["prepared_files"] == (5 if mode == "prepare" else intake.COUNTS[edition])
        assert invoke(*cmd, rc=1)["stage"] == "location"
        if mode == "prepare":
            supplier.kit.build(target / intake.MAINTENANCE, check=True)
            assert sha256((target / intake.PORTAL / intake.server(edition)).read_bytes()).hexdigest() == (
                supplier.INSTALLERS[edition, 2])
        else:
            report = json.loads((target / intake.installer_reader.ROOT / "RELEASE.json").read_bytes())
            assert report["source_commit"] == supplier.kit.release.COMMITS[2]
            assert report.get("google_client_available", False) is (edition == "google")
    assert not os.path.lexists(scratch)


@pytest.mark.parametrize("change,stage", [("old-program", "server"), ("old-tool", "maintenance"),
                                          ("other-edition", "server"), ("wrong-key", "publisher")])
def test_mismatched_orders_are_rejected_without_preparing_files(order, media, change, stage):
    tool, incoming, flags, edition = order
    other = "google" if edition == "standard" else "standard"
    flags = list(flags)
    if change == "wrong-key":
        flags[-1] = "SHA256:" + "a" * 43
    with TemporaryDirectory(prefix="ag-readiness-mix-") as scratch:
        root = Path(scratch).resolve()
        mixed = root / "delivery"
        mixed.mkdir(mode=0o700)
        for path in incoming.iterdir():
            source = path
            if path.name == intake.server(edition):
                if change == "old-program":
                    source = media / old.intake.PORTAL / path.name
                if change == "other-edition":
                    source = media / intake.PORTAL / intake.server(other)
            if path.name == intake.ARCHIVE and change == "old-tool":
                source = media / old.intake.ARCHIVE
            shutil.copyfile(source, mixed / path.name)
        for verb in ("prepare", "prepare-new"):
            result = invoke(tool, verb, *flags, "--delivery", mixed, "--json", "--output", root / "missing", rc=1)
            assert result["stage"] == stage and result["production_approved"] is False
            assert set(root.iterdir()) == {mixed}
    assert not os.path.lexists(scratch)
