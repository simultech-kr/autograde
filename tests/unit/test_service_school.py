"""Validate the reviewed school distribution at its two public entry points."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts.service_school import distribution as release


@pytest.fixture(scope="module")
def media():
    supplied = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(supplied or release.previous.ROOT.parent / "output").resolve()
    if not supplied and not (path / release.ZIP).exists():
        pytest.skip("The reviewed first-install medium is required")
    return path


def test_history_and_current_receiver_remain_distinct():
    older = release.previous
    assert older.VERSION == older.receipt.VERSION == "3d1ca87cd4ba"
    assert older.receipt.DESK == older.school.FOLDER
    assert release.receipt.VERSION == release.school.RELEASE == "81c570880dc0"
    assert release.receipt.DESK == release.school.FOLDER
    assert release.kit.receipt is release.receipt
    assert older.kit.receipt is older.receipt
    assert older.PIN != release.PIN
    assert release.receipt.offline is release.order.offline


def test_both_paths_use_the_same_profiles_and_current_status(media):
    base, extra, config, page, pin = release.inputs(media)
    tool, profile, main, addition = release.kit.inputs(media)
    assert release.digest(tool) == pin == release.PIN
    assert (base, extra, config) == (main, addition, profile)
    assert set(profile["pages"]) == {f"{edition}-{target}" for edition in ("standard", "google")
                                    for target in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")}
    assert set(profile["graders"]) == {"arm64", "amd64"}
    assert profile["school"]["sha256"] == release.school.ARCHIVE
    assert page.count("@@STATUS_AT@@") == 1 and "../status.json" in page
    assert "서명 4개" in page and "서명 3개" not in page
    with ZipFile(BytesIO(tool)) as app:
        assert b'snapshot["issued_at"]' in app.read("gate.py")
        assert all(not k.endswith((".sqlite", ".pem", ".sig")) for k in app.namelist())


def test_review_pin_rejects_changed_index(tmp_path, monkeypatch):
    different = tmp_path / "different.json"
    different.write_bytes(release.INDEX.read_bytes() + b" ")
    monkeypatch.setattr(release._engine, "INDEX", different)
    with pytest.raises(ValueError):
        release._engine._index()


def test_publish_is_exclusive_and_check_does_not_repair_changed_files(media):
    with TemporaryDirectory(prefix="ag-service-intake-") as tmp:
        output = Path(tmp).resolve() / release.ZIP
        assert release.build(media, output)["zip_sha256"] == release.digest(output.read_bytes())
        with ZipFile(output) as app:
            assert sorted(app.namelist()) == ["tool/SHA256SUMS", "tool/START.html", "tool/School-Intake.pyz"]
        with pytest.raises(ValueError):
            release.build(media, output)
        original = output.read_bytes()
        output.write_bytes(original + b"x")
        with pytest.raises(ValueError):
            release.build(media, output, check=True)
        assert output.read_bytes() == original + b"x"
        output.write_bytes(original)
        guide = output.with_suffix("") / "START.html"
        guide.write_bytes(b"local")
        with pytest.raises(ValueError):
            release.build(media, output, check=True)
        assert guide.read_bytes() == b"local"
