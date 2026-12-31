"""The .48 field builder must keep the .46 media, portal installers and measurements distinct."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_portal_room as room, field_briefing as briefing
    from scripts.portal_update import next_release as portal
    helpers = runpy.run_path(str(Path(__file__).with_name("test_transfer_field_briefing.py")))
finally:
    sys.path.pop(0)

payload = helpers["payload"]
issued = room.issued
RECORDS = ROOT / "scripts/distribution_inputs/classroom-4948"
PAIRS = [RECORDS / f"workers{workers}" for workers in (4, 8)]


def test_release_pins_match_the_issued_portal_and_prior_media():
    receipt = json.loads((ROOT / "docs/testing/assets/portal-classroom/release.json").read_bytes())
    assert room.NAME == "Autograde-Ubuntu-Field-R10.49.48"
    assert room.VERSION == portal.VERSION == "R10.49.48"
    assert room.RELEASE.prior_name == room.previous.NAME == "Autograde-Ubuntu-Field-R10.49.46"
    assert room.RELEASE.prior_kits == room.previous.KITS
    assert room.RELEASE.prior == "63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4"
    assert room.RELEASE.kits == room.KITS == {
        "arm64": "d3fab2adf13d67ba6f066e79640870dd1a7089fcc304e04bc6b0c43df8d8e009",
        "amd64": "d34b677c993c3d23bfcaa3c6186e0407ffb5fd298451b53dc13c335d4e4399ca",
    }
    assert len(set(room.KITS.values()) | set(room.previous.KITS.values())) == 4
    assert set(receipt["editions"]) == {"standard", "google"}
    assert portal.OPERATORS == {ed: row["zip_sha256"] for ed, row in receipt["editions"].items()}
    assert portal.ARCHIVES == {ed: row["server_sha256"] for ed, row in receipt["editions"].items()}
    assert issued.field.RELEASES[48] == briefing.servers(48) == portal.ARCHIVES
    assert not set(briefing.servers(46).values()).intersection(portal.ARCHIVES.values())


@pytest.mark.parametrize("arch,machine,prior", [
    ("amd64", "x86_64", "6b654c76a0703771c919c9d070b2fd9c7fc223a09eda445bd2c2b34b83cd6553"),
    ("arm64", "aarch64", "da7f05e19b8270e6074fbf6811cd8efa085b2b81b69cf0aa5e8fe724e6981933"),
])
def test_both_entrypoints_select_the_right_cpu_and_leave_46_reproducible(arch, machine, prior):
    assert sha256(issued.field.preparation(46, arch=arch)).hexdigest() == prior
    for direct in (True, False):
        command = issued.command(direct=direct, release=room.RELEASE)
        assert issued.field.pack._literal(command, "KITS") == room.KITS
        assert b"autograde-test-48-" in command and b"R10.49.46" not in command
    with ZipFile(BytesIO(issued.field.preparation(48, arch=arch))) as archive:
        for key in ("__main__.py", "classroom.py"):
            source = archive.read(key)
            assert issued.field.pack._literal(source, "SERVERS") == portal.ARCHIVES
            assert issued.field.pack._literal(source, "RUNNER") == issued.RUNNER
        page = archive.read("START.html")
    config = payload(page, "config")
    assert config["ubuntu_arch"] == machine and config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
    assert config["transfers"] == issued.room.BUNDLES[arch]
    assert config["servers"] == portal.ARCHIVES and payload(page, "examples") == []
    guide = room.RELEASE.guide(arch)
    assert all(pin.encode() in guide for pin in (*portal.ARCHIVES.values(), *config["transfers"].values()))


def test_bootstrap_has_no_measurements_and_refers_to_the_current_installer():
    page = room.measurement_page([])
    assert payload(page, "examples") == [] and payload(page, "config")["servers"] == portal.ARCHIVES
    assert b'<details id="instructions" hidden>' in page
    guide = room.RELEASE.guide("room")
    assert b"Autograde-Portal-Check.zip" in guide and b"START-HERE.md" in guide
    for pin in (None, "a" * 64):
        start = issued.operator_page(release=room.RELEASE, direct_hash=pin)
        helpers["check_policy"](start)
        assert b"START-HERE.md" in start and b"production_approved: false" in start
        assert all(value.encode() in start for value in portal.ARCHIVES.values())
        assert ((room.NAME + ".zip").encode() in start) == bool(pin)
        for body in (start, guide, page):
            assert b"R10.49.48" in body and b"R10.49.46" not in body
            assert not any(item in body for item in (b"BACKUP.html", b"CHECK.html", b"Python-Class.html"))


def test_only_reviewed_archives_reach_the_packager(tmp_path, monkeypatch):
    location = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    operators = location / "Autograde-Portal-R10.49.48"
    prior = location / room.previous.NAME / (room.previous.NAME + ".zip")
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (operators.exists() and prior.exists()):
        pytest.skip("Provide the issued .48 operator directory and .46 Ubuntu field ZIP")
    with prior.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == room.PRIOR
    out = tmp_path.resolve() / "unused"
    captured = []

    def inspect(source, server, output, *, release, report):
        assert (source, output, release) == (prior, out, room.RELEASE)
        assert {p.name: sha256(p.read_bytes()).hexdigest() for p in server.iterdir()} == {
            edition + ".tar.gz": pin for edition, pin in portal.ARCHIVES.items()}
        assert report == room.measurement_page([])
        captured.append(server)

    monkeypatch.setattr(issued, "handoff", inspect)
    room.handoff(prior, operators, out, bootstrap=True)
    assert len(captured) == 1 and not captured[0].exists() and not out.exists()


@pytest.mark.parametrize("change", ["outer", "inner", "swap", "symlink", "source", "release", "no-mode", "both"])
def test_bad_inputs_stop_before_output(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    out = root / "unused"
    source = root / "old.zip"
    source.write_bytes(b"unapproved media")
    servers = {"standard": b"std", "google": b"google"}
    monkeypatch.setattr(portal, "ARCHIVES", {k: sha256(v).hexdigest() for k, v in servers.items()})
    pins = {}
    files = {ed: root / f"Autograde-Portal-{ed}.zip" for ed in servers}
    for edition, data in servers.items():
        if change == "inner" and edition == "google":
            data = servers["standard"]
        path = files[edition]
        path.write_bytes(issued.field.pack._archive({edition + ".tar.gz": data}))
        pins[edition] = sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(portal, "OPERATORS", pins)
    google = files["google"]
    if change == "outer":
        google.write_bytes(b"changed")
    elif change == "swap":
        google.write_bytes(files["standard"].read_bytes())
    elif change == "symlink":
        original = google.rename(root / "copy.zip")
        google.symlink_to(original)
    elif change == "release":
        monkeypatch.setattr(portal, "VERSION", "R10.49.47")
    if change != "source":
        monkeypatch.setattr(issued, "handoff", lambda *a, **kw: pytest.fail("Invalid inputs reached the packager"))
    with pytest.raises(ValueError, match=room.previous.NAME if change == "source" else None):
        room.handoff(source, root, out, records=PAIRS if change == "both" else (), bootstrap=change != "no-mode")
    assert not out.exists()


def test_issued_pairs_render_all_four_48_measurements_in_a_stable_order():
    assert sorted(room.MEASUREMENTS.values()) == [4, 8]
    page = room.measurement_page(PAIRS)
    assert room.measurement_page(PAIRS[::-1]) == page
    helpers["check_policy"](page)
    examples = payload(page, "examples")
    expected = [(edition, workers) for edition in ("standard", "google") for workers in (4, 8)]
    assert "Ubuntu 24.04 ARM64 가상 머신".encode() in page
    for row, (edition, workers) in zip(examples, expected, strict=True):
        assert briefing.identity(row, target=48) == (edition, "aarch64", workers)
        assert row == json.loads((RECORDS / f"workers{workers}" / edition / "report.json").read_bytes())
        assert row["passed"] is row["synthetic"] is True and row["production_approved"] is False
        run, = row["runs"]
        assert run["passed"] and all(run["checks"].values())
        measured = run["web_capacity"]
        assert measured["students"] == measured["verified_logouts"] == measured["previous_verified"] == 20
        assert measured["submissions"] == measured["portal_results"] == measured["web_submissions"] == 40
        assert measured["improved"] == measured["regressed"] == 10
        assert measured["restore"]["verified_latest"] == 20


@pytest.mark.parametrize("change", ["old", "missing", "duplicate", "tamper", "crossed", "wrong-pool"])
def test_measurement_failures_cannot_be_presented_as_portal_trials(tmp_path, monkeypatch, change):
    pairs = PAIRS.copy()
    if change == "old":
        pairs[1] = RECORDS.parent / "classroom-4946/workers8"
    elif change == "missing":
        pairs.pop()
    elif change == "duplicate":
        pairs[1] = pairs[0]
    elif change == "wrong-pool":
        monkeypatch.setattr(room, "MEASUREMENTS", {pair: 8 if workers == 4 else 4
                                                   for pair, workers in room.MEASUREMENTS.items()})
    else:
        pairs[1] = tmp_path.resolve()
        for edition in ("standard", "google"):
            path = Path(edition) / "report.json"
            original = PAIRS[0] if change == "crossed" and edition == "google" else PAIRS[1]
            data = (original / path).read_bytes()
            (pairs[1] / path).parent.mkdir()
            (pairs[1] / path).write_bytes(data + b" " if change == "tamper" else data)
    with pytest.raises(ValueError):
        room.measurement_page(pairs)
