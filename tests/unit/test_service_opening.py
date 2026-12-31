"""Check post-receipt support folder layout, provenance and guarded publication."""
from html import unescape
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("The first-installation desk is built on Mac or Ubuntu", allow_module_level=True)

from scripts import build_service_opening as kit
from scripts.service_school import distribution


@pytest.fixture(scope="module")
def media():
    supplied = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(supplied or kit.ROOT.parent / "output").resolve()
    if not supplied and not (path / kit.lab.ZIP).exists():
        pytest.skip("Supply the reviewed lab ZIP and offline installer receiver")
    return path


@pytest.fixture
def scratch():
    with TemporaryDirectory(prefix="ag-school-open-") as tmp:
        yield Path(tmp).resolve()


def test_zip_and_private_school_extraction(media, scratch):
    folder = scratch / kit.FOLDER
    assert kit.RELEASE == distribution.receipt.VERSION == "81c570880dc0"
    assert kit.FOLDER == distribution.receipt.DESK == "Autograde-School-81c570880dc0"
    before = kit.writer.FOLDER
    result = kit.build(media, folder)
    assert result == kit.build(media, folder, check=True) and kit.writer.FOLDER == before
    assert result["verified"] and result["tool_files"] == 5 and not result["orders_created"]
    assert not any(result[k] for k in ("production_approved", "redistribution_approved",
                                       "includes_server", "installed", "delivery_signature_checked"))
    archive = folder.with_suffix(".zip")
    raw = archive.read_bytes()
    assert len(raw) == result["zip_bytes"] <= 512 << 10
    assert kit.digest(raw) == kit.ARCHIVE == result["zip_sha256"]
    expected = {"Lab.pyz", "Seat.pyz", "Offline-Intake.pyz", "START.html", "SHA256SUMS"}
    assert set(result["entries"]) == expected
    with ZipFile(BytesIO(raw)) as z:
        assert z.namelist() == sorted(kit.FOLDER + "/" + k for k in expected)
        assert all((e.external_attr >> 16) == 0o100600 for e in z.infolist())
        assert all(z.read(kit.FOLDER + "/" + k) == (folder / k).read_bytes() for k in expected)
    assert result["entries"]["Offline-Intake.pyz"] == kit.first.TOOL_PIN
    for key in ("Lab.pyz", "Seat.pyz"):
        assert result["entries"][key] == kit.lab.PINS[key]
    config = dict(school=distribution.receipt.item(raw), entries=result["entries"])
    distribution.receipt.school(archive, config, scratch)
    school = scratch / "school"
    assert not school.stat().st_mode & 0o077
    assert all(not p.stat().st_mode & 0o077 for p in school.iterdir())
    kit.writer.verify(school, kit.files(media))


def test_desk_links_and_instructions():
    page = kit._page().decode()
    assert all(name in page for name in ("81c570880dc0", "복원 대기", "설치 후 수업 준비",
                                          "setup-status", "Offline-Intake.pyz inspect", "교체", "정리"))
    assert not any(x in page for x in ("receive.py", "3d1ca87cd4ba", "3405e7cc80d5", "http:", "https:",
                                        "<script", "localStorage", "sessionStorage", "실제 수업용"))
    assert "default-src 'none'" in page and "base-uri 'none'" in page
    links = re.findall(r'href="([^"]+)"', page)
    assert {n for n in links if not n.startswith("#")} == {
        "../START.html", "../components.html", "../receipt.json", "../ready/portal-offline.html",
        "../ready/Autograde-Institution-Python/START-HERE.md"}
    assert all(page.count('id="' + n[1:] + '"') == 1 for n in links if n.startswith("#"))
    commands = [unescape(x) for x in re.findall(r"<pre[^>]*>(.+?)</pre>", page, re.S)]
    assert len(commands) == 7
    for body in commands:
        subprocess.run(["/bin/bash", "-n"], input=body.encode(), timeout=5, check=True)
    assert all(x in commands[-3] for x in ("Lab.pyz", "--expect", "--target", "--ticket", "--save"))
    assert 'Seat.pyz "$seat" --match "$room"' in commands[-2]
    assert "--release " + kit.RELEASE in commands[-1] and "pwd -P" in commands[-1]


@pytest.mark.parametrize("key", ["LAB", "ARCHIVE", "STYLE", "TOOL", "FIELD"])
def test_pin_drift_leaves_no_artifact(media, scratch, key, monkeypatch):
    if key == "TOOL":
        monkeypatch.setattr(kit.first, "TOOL_PIN", "0" * 64)
    elif key == "LAB":
        monkeypatch.setitem(kit.lab.PINS, "Lab.pyz", "0" * 64)
    else:
        monkeypatch.setattr(kit, key, "0" * 64)
    with pytest.raises(ValueError):
        kit.build(media, scratch / kit.FOLDER)
    assert not list(scratch.iterdir())


@pytest.mark.parametrize("selected", ["archive", "tool", "extra", "link"])
def test_changed_file_or_extra_refused(media, scratch, selected):
    folder = scratch / kit.FOLDER
    kit.build(media, folder)
    tool, archive = folder / "Lab.pyz", folder.with_suffix(".zip")
    if selected == "extra":
        (folder / ".extra").write_bytes(b"extra")
    elif selected == "link":
        tool.rename(scratch / "untouched")
        tool.symlink_to(scratch / "untouched")
    else:
        path = archive if selected == "archive" else tool
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    before = {p: p.lstat() for p in scratch.rglob("*")}
    for check in (False, True):
        with pytest.raises(ValueError):
            kit.build(media, folder, check=check)
    assert before.keys() == set(scratch.rglob("*"))
    assert all(p.lstat().st_mtime_ns == s.st_mtime_ns for p, s in before.items())


def test_read_only_tool_interface(media, scratch):
    path = scratch / kit.FOLDER
    kit.build(media, path)
    cases = (("Offline-Intake.pyz", "inspect", "--help"), ("Lab.pyz", "--help"))
    for command in cases:
        help_text = subprocess.check_output([sys.executable, "-ISB", *command], cwd=path,
                                            stdin=subprocess.DEVNULL, timeout=10, text=True)
        assert "--expect" in help_text
    response = subprocess.run([sys.executable, "-ISB", "Seat.pyz"], cwd=path,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert response.returncode == 2 and b"--match" in response.stderr
    assert not list(path.glob("*.json"))
