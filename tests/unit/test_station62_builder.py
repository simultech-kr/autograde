"""Only the .62 integrated classroom may supply the station grader and installation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The offline field trial uses POSIX file descriptors", allow_module_level=True)

from scripts import build_station62 as build
from scripts.station_one_entry import Stop


def trial(edition):
    raw = build.ROOT / f"docs/testing/assets/fresh79-arm/{edition}.json"
    entry = json.loads(raw.read_bytes())
    del entry["classroom"]["grader_checks"]
    return entry, dict(receipts={edition: build.expected(edition, "arm64")}, release=build.VERSION)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_fresh_classroom_results_and_local_reader(edition, tmp_path):
    entry, spec = trial(edition)
    assert build.field.receipt(build.encode(entry), spec, edition) == entry
    folder = tmp_path.resolve()
    pin = "b" * 64
    files = build.field.outputs(entry, spec, pin)
    assert b"R10.49.62" in files["RESULT.html"] and b"R10.49.61" not in files["RESULT.html"]
    for k, raw in files.items():
        (folder / k).write_bytes(raw)
    assert build.field.recheck(folder, spec, pin) == edition
    with pytest.raises(Stop):
        build.field.recheck(folder, spec, "c" * 64)
    for k, raw in files.items():
        (folder / k).write_bytes(raw + b" ")
        with pytest.raises(Stop):
            build.field.recheck(folder, spec, pin)
        (folder / k).write_bytes(raw)


@pytest.mark.parametrize("field, value", [
    ("elapsed_seconds", False), ("elapsed_seconds", 0), ("elapsed_seconds", float("nan")),
    ("target", "ubuntu-amd64"), ("edition", "google"), ("release", "R10.49.61"),
    ("production_approved", True), ("restored", False), ("previous_ide_session_revoked", False),
    ("mfa_login", False), ("signed", True), ("classroom", {}),
])
def test_refuse_other_sources_or_incomplete_first_class(field, value):
    entry, spec = trial("standard")
    entry[field] = value
    with pytest.raises(Stop):
        build.field.receipt(json.dumps(entry).encode(), spec, "standard")


@pytest.mark.parametrize("location", [build.room.BASENAME, build.fresh.CONTINUITY, build.station_media.station.FIELD])
def test_never_install_in_inputs(tmp_path, location):
    root = tmp_path.resolve()
    (root / location).mkdir()
    with pytest.raises(ValueError, match="원본과 분리"):
        build.build(root, root / location / "test", "both")


def test_stop_before_copy_on_corrupt_install_file(tmp_path):
    work = tmp_path.resolve()
    name = build.room.filename("ubuntu-amd64", "standard")
    installer = work / name
    installer.write_bytes(b"bad")
    spec = dict(release=build.VERSION, cpu="amd64",
                servers={name: dict(edition="standard", size=3, sha256="0" * 64)})
    with pytest.raises(Stop, match="server"):
        build.field.server(installer, spec, work)
    assert not (work / "media").exists()


def command(tool, *args, ok=True):
    trial = subprocess.run([sys.executable, "-ISB", tool, "--json", *args], check=False,
                           timeout=60, capture_output=True)
    result = json.loads(trial.stdout)
    assert (trial.returncode == 0) is result["ok"] is ok
    assert result["production_approved"] is result["signed"] is result["physical_hardware_verified"] is False
    return result


def test_published_files_and_real_installers(tmp_path):
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not path or sys.version_info[:2] != (3, 12) or not os.getuid():
        pytest.skip("Use the institution media with an unprivileged Python 3.12")
    media, root = Path(path), tmp_path.resolve()
    folder = root / "station"
    issued = build.build(media, folder, "both")
    assert build.build(media, folder, "both", check=True) == dict(issued, checked=True)
    assert not issued["checked"] and not issued["redistribution_approved"]
    assert not list(folder.rglob("*.zip"))
    sums = (folder / "SHA256SUMS").read_bytes()
    assert sha256(sums).hexdigest() == issued["checksums_sha256"]
    assert len(sums.splitlines()) == 9
    for line in sums.decode().splitlines():
        pin, name = line.split("  ")
        assert sha256((folder / name).read_bytes()).hexdigest() == pin
    start = (folder / "START.html").read_bytes()
    catalog = json.loads(re.search(rb"const catalog = (.*?);", start)[1])
    assert b"Autograde-Server-" not in start and b"R10.49.61" not in start
    for cpu, row in issued["kits"].items():
        tool = folder / cpu / row["file"]
        props = json.loads((tool.parent / "components.json").read_bytes())
        assert props["classroom_grader"]["included_in_tool"] is False
        assert len(props["wheels"]) == 25 and tool.stat().st_size < 12 << 20
        assert catalog[cpu]["tool"] == [row["file"], row["sha256"]]
        with ZipFile(tool) as z:
            assert "grader.pyz" not in z.namelist()
            assert "qa.zip" in z.namelist()
        for edition in ("standard", "google"):
            delivery = build.approved(edition, cpu)
            assert catalog[cpu][edition] == [delivery["name"], delivery["sha256"]]
            files = root / (cpu + "-" + edition)
            build.room.build(media, files, "ubuntu-" + cpu, edition)
            installer = files / delivery["name"]
            assert command(tool, "--verify-only", "--server", installer)["edition"] == edition
            other = "arm64" if cpu == "amd64" else "amd64"
            wrong = folder / other / issued["kits"][other]["file"]
            assert command(wrong, "--verify-only", "--server", installer, ok=False)["code"] == "server"
            # Only modify the temporary installer. Equal length is insufficient.
            with installer.open("r+b") as stream:
                stream.write(b"xx")
            assert command(tool, "--verify-only", "--server", installer, ok=False)["code"] == "server"
    with pytest.raises(ValueError, match="기존 폴더는 보존"):
        build.build(media, folder, "both")
    (folder / "START.html").write_text("broken")
    with pytest.raises(ValueError):
        build.build(media, folder, "both", check=True)
    assert (folder / "START.html").read_text() == "broken"
