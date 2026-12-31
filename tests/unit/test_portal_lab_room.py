"""Small, offline checks for the .49 Ubuntu classroom builder. No VM or large media rebuild."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_portal_room as room, publication_field_runner as qa


issued = room.issued
ROOT = Path(__file__).resolve().parents[2]
PRIOR_RECORDS = [ROOT / "scripts/distribution_inputs/classroom-4948" / f"workers{n}" for n in (4, 8)]


def pin(data):
    return sha256(data).hexdigest()


def payload(page, key):
    return json.loads(page.split(f'id="{key}">'.encode())[1].split(b"</script>")[0])


def test_default_48_entrypoints_and_measurements_still_match_the_issued_bytes():
    # Digests of individual .48 delivery members, independent of the builder.
    prior = room.RELEASE
    assert room.VERSION == "R10.49.48" and room.LAB.prior_name == room.NAME == prior.name
    assert room.LAB.prior == "5988d3fe5d9dc5c806d492e454d898d63a1e3babe240ff05055fb915b04c253e"
    assert room.LAB.prior_kits == room.KITS == prior.kits
    assert pin(issued.command(direct=True, release=prior)) == "0db782af3db4e02b43767b20b77d87ac4a3455ea06efbdcb318698bb7a4d2888"
    assert pin(issued.command(direct=False, release=prior)) == "ae8fd753969cf0473ddc91505b959056ca28d8e2d0e05950e974c3c0d46cf713"
    assert pin(prior.guide("room")) == "13c10c7b4e4ee4fe23a9d06c3e013668cdcbfd01fbc66d6b1fdebc5012a1ddef"
    assert pin(issued.operator_page(release=prior)) == "7375e4461c17eaf8fb07c1337b37437402981bd18c27e7315e6dd96b84e1ccf2"
    direct = issued.operator_page(release=prior, direct_hash=room.LAB.prior)
    assert pin(direct) == "ce8484e180159e4ae16081475a6738620bf4c7ee2ef3963504ea4173bdddeff2"
    assert pin(room.measurement_page(PRIOR_RECORDS)) == "8f7aef085189cc26410b01cb3849ec045491bc3bf37e31fb4c995d65f57ab9a3"


@pytest.mark.parametrize("cpu,machine,previous", [
    ("arm64", "aarch64", "eb3441fb8465b3f72192ac5c8de5f349d4de845fc2317aba348d8ae7d388245d"),
    ("amd64", "x86_64", "ff42d17944a89902d6d00744b38825b5bfd496374730d9a20b9adc90c2fbacb5"),
])
def test_host_and_guest_select_lab_cpu_servers_and_active_checker(cpu, machine, previous):
    assert room.LAB.version == room.lab.VERSION == "R10.49.49"
    assert room.LAB.kits == room.LAB_KITS
    assert len(set(room.LAB_KITS.values()) | set(room.KITS.values())) == 4
    assert pin(issued.field.preparation(48, arch=cpu)) == previous
    assert issued.field.runner_hash(48) == qa.RUNNER != qa.LAB_RUNNER
    for direct in (True, False):
        launch = issued.command(direct=direct, release=room.LAB)
        assert issued.field.pack._literal(launch, "KITS") == room.LAB_KITS
        assert b"autograde-test-49-" in launch
    with ZipFile(BytesIO(issued.field.preparation(49, arch=cpu))) as tool:
        for name in ("__main__.py", "classroom.py"):
            body = tool.read(name)
            assert issued.field.pack._literal(body, "RUNNER") == qa.LAB_RUNNER
            assert issued.field.pack._literal(body, "SERVERS") == room.lab.ARCHIVES
        config = payload(tool.read("START.html"), "config")
    assert config["tool"] == qa.LAB_RUNNER and config["servers"] == room.lab.ARCHIVES
    assert config["ubuntu_arch"] == machine and config["transfers"] == issued.room.BUNDLES[cpu]


def test_bootstrap_cannot_present_earlier_measurements_as_current():
    page = room.measurement_page([], target=49)
    assert payload(page, "examples") == []
    assert payload(page, "config")["servers"] == room.lab.ARCHIVES
    assert payload(page, "config")["tool"] == qa.LAB_RUNNER
    assert room.LAB_MEASUREMENTS is not room.MEASUREMENTS
    with pytest.raises(ValueError):
        room.load_measurements([], target=49)
    with pytest.raises(ValueError):
        room.measurement_page(PRIOR_RECORDS, target=49)


def test_bootstrap_passes_only_issued_49_servers_to_the_media_builder(tmp_path, monkeypatch):
    kits = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    operators = kits / "Autograde-Portal-R10.49.49"
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not operators.exists():
        pytest.skip("Supply the .49 portal operators to exercise extraction")
    work = tmp_path.resolve()
    previous, dest = work / "prior.zip", work / "output"
    staged = []

    def capture(source, server, output, *, release, report):
        assert (source, output, release) == (previous, dest, room.LAB)
        assert report == room.measurement_page([], target=49)
        assert {p.name: pin(p.read_bytes()) for p in server.iterdir()} == {
            name + ".tar.gz": value for name, value in room.lab.ARCHIVES.items()}
        staged.append(server)

    monkeypatch.setattr(issued, "handoff", capture)
    room.handoff(previous, operators, dest, bootstrap=True, target=49)
    assert len(staged) == 1 and not staged[0].exists() and not dest.exists()


@pytest.mark.parametrize("fault", [
    "neither", "both", "version", "missing-cpu", "missing-edition", "outer", "inner", "swap", "prior",
])
def test_bad_bootstrap_or_input_fails_before_publication(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    source, dest = root / "prior.zip", root / "output"
    source.write_bytes(b"unapproved prior")
    servers = {"standard": b"standard", "google": b"google"}
    operators = {}
    for edition, body in servers.items():
        if fault == "inner" and edition == "google":
            body = servers["standard"]
        data = issued.field.pack._archive({edition + ".tar.gz": body})
        (root / f"Autograde-Portal-{edition}.zip").write_bytes(data)
        operators[edition] = pin(data)
    # Keep the real checker and its reviewed server identifiers untouched.
    package = SimpleNamespace(VERSION=room.VERSION if fault == "version" else room.lab.VERSION,
                              OPERATORS=operators, ARCHIVES={edition: pin(body) for edition, body in servers.items()})
    release = room.LAB._replace(kits={"arm64": room.LAB.kits["arm64"]}) if fault == "missing-cpu" else room.LAB
    monkeypatch.setitem(room.TARGETS, 49, (release, package))
    if fault == "missing-edition":
        del operators["google"]
    elif fault == "outer":
        operators["google"] = room.portal.OPERATORS["google"]
    elif fault == "swap":
        (root / "Autograde-Portal-google.zip").write_bytes((root / "Autograde-Portal-standard.zip").read_bytes())
    if fault != "prior":
        monkeypatch.setattr(issued, "handoff", lambda *a, **kw: pytest.fail("Invalid input reached media publication"))
    with pytest.raises(ValueError, match=room.NAME if fault == "prior" else None):
        room.handoff(source, root, dest, target=49, bootstrap=fault != "neither",
                     records=PRIOR_RECORDS if fault == "both" else ())
    assert not dest.exists()


@pytest.mark.parametrize("fault", ["cpu", "checker", "standard", "google"])
def test_field_members_reject_crossed_cpu_checker_or_edition(tmp_path, monkeypatch, fault):
    # Tiny CPU archive with controlled outer hash. Never touch real grader images or dependency bundles.
    root = tmp_path.resolve()
    cpu = next(iter(room.LAB.kits))
    servers = {"standard": b"standard", "google": b"google"}
    monkeypatch.setitem(issued.field.RELEASES, 49, {name: pin(data) for name, data in servers.items()})
    files = {"QA3.pyz": qa.program() if fault == "checker" else qa.lab_program()}
    for edition, data in servers.items():
        files[f"server/{edition}.tar.gz"] = b"other edition" if fault == edition else data
    data = issued.field.pack._archive(files)
    (root / f"{cpu}.zip").write_bytes(data)
    expected = room.LAB.kits["amd64" if cpu == "arm64" else "arm64"] if fault == "cpu" else pin(data)
    release = room.LAB._replace(kits={cpu: expected})
    with pytest.raises(ValueError, match=cpu):
        list(issued.members(root, root, b"bootstrap", release=release))


@pytest.mark.parametrize("target,code", [(47, 2), (49, 1)])
def test_cli_checks_target_and_rejects_unverified_operators(tmp_path, target, code):
    root = tmp_path.resolve()
    dest = root / "out"
    (root / "Autograde-Portal-standard.zip").write_bytes(b"unapproved")
    cmd = [sys.executable, "-ISB", room.__file__, "--target", str(target), "--bootstrap",
           "--portal", root, "--source", root / "prior.zip", "--output", dest]
    run = subprocess.run(cmd, capture_output=True, timeout=15)
    assert run.returncode == code and not dest.exists()
    assert (b"--target" if target == 47 else "제작 중단".encode()) in run.stderr
