"""Acceptance boundaries for the offline .46 grader and Ubuntu classroom."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

from scripts import build_fast_classroom as release, build_fast_classroom_room as room
from scripts import build_publication_room as media, build_recovery_room as previous
from scripts import field_briefing as briefing, python_source_4946 as recovery

HERE = Path(room.__file__).parent
helpers = runpy.run_path(str(Path(__file__).with_name("test_transfer_field_briefing.py")))
payload, policy, sample = helpers["payload"], helpers["check_policy"], helpers["sample"]


def test_canonical_source_and_build_use_the_same_edition_pair():
    engine = recovery.load_engine()
    assert list(engine.RELEASES) == [46]
    edition = engine.RELEASES[46]
    assert release.VERSION == edition.version == room.VERSION == "R10.49.46"
    assert release.ARCHIVES == {name: value[1] for name, value in edition.archives.items()}
    assert edition.counts == {"matched": 425, "missing": 0, "modified": 0}
    raw = (HERE / edition.baseline).read_bytes()
    prior = json.loads((HERE / "python_source_base_4945.json").read_bytes())
    assert sha256(raw).hexdigest() == recovery.BASE_HASH
    data = json.loads(raw)
    assert data["source_commit"] == engine.BASE
    assert recovery._git_id(b"commit", data["commit_object"].encode()) == engine.BASE
    assert data["commit_object"].splitlines()[1] == "parent " + release.PARENT
    assert prior["source_commit"] == release.PARENT
    assert prior["executable_files"] == data["executable_files"]
    assert prior["build_only_blobs"] == data["build_only_blobs"]
    assert release.CHANGES == {"src/autograde/fixed_stdio_grader.py", "src/autograde/platform_grader.py"}


@pytest.mark.parametrize("tamper", sorted(release.CHANGES))
def test_bad_patch_rejected_before_any_application(tmp_path, monkeypatch, tamper):
    originals = {name: (HERE.parent / name).read_bytes() for name in release.CHANGES}
    originals[tamper] += b"\n"
    monkeypatch.setattr(release.legacy, "_sources", lambda names: originals)
    with pytest.raises(ValueError, match="검토한 채점기"):
        release._patch(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("kind", ["unapproved", "symlink"])
def test_archive_verification_precedes_reading(tmp_path, kind):
    directory = tmp_path.resolve()
    path = directory / "standard.tar.gz"
    if kind == "unapproved":
        path.write_bytes(b"not a tarball")
    else:
        outside = directory / "alternate"
        outside.write_bytes(b"not a tarball")
        path.symlink_to(outside)
    with pytest.raises(ValueError):
        release.read_verified(directory, "standard")


@pytest.mark.parametrize("arch,prior_hash", [
    ("arm64", "1e024d40056971e888f59a1ac621b4914f939ec89dc14c9c055bf57ee1efaccd"),
    ("amd64", "49f5183d95e280bdf41777cbb2dc0f0215af19c346b99d0dda52bf0e8765abe0"),
])
def test_runner_and_both_cpu_entrypoints_are_bound_to_current_pair(arch, prior_hash):
    assert sha256(media.field.preparation(45, arch=arch)).hexdigest() == prior_hash
    assert media.field.RELEASES[46] == briefing.servers(46) == release.ARCHIVES
    assert room.RELEASE.prior_kits == previous.KITS and room.RELEASE.prior_name == previous.NAME
    for direct in [True, False]:
        cmd = media.command(direct=direct, release=room.RELEASE)
        assert room.KITS[arch].encode() in cmd and previous.KITS[arch].encode() not in cmd
        assert b"autograde-test-46-" in cmd
    with ZipFile(BytesIO(media.field.preparation(46, arch=arch))) as archive:
        for key in ("__main__.py", "classroom.py"):
            entry = archive.read(key)
            assert media.field.pack._literal(entry, "SERVERS") == release.ARCHIVES
            assert media.field.pack._literal(entry, "RUNNER") == media.RUNNER
        page = archive.read("START.html")
    policy(page)
    config = payload(page, "config")
    assert payload(page, "examples") == []
    assert config["servers"] == release.ARCHIVES
    assert config["ubuntu_arch"] == {"amd64": "x86_64", "arm64": "aarch64"}[arch]


@pytest.mark.parametrize("digest,old", [
    (None, "4080953a13edea23f5a1cc40f90f3ac23a03b5fe51d35855d1bb663fb7803c5c"),
    (room.PRIOR, "e6a9c01ae7aa11f928f7b412ee7b8e836c82e0554f198d3ab50d9d834376991c"),
])
def test_no_reference_to_old_rehearsal_or_separate_installer(digest, old):
    assert sha256(media.operator_page(release=previous.RELEASE, direct_hash=digest)).hexdigest() == old
    page = media.operator_page(release=room.RELEASE, direct_hash="d" * 64 if digest else None)
    policy(page)
    assert all(pin.encode() in page for pin in release.ARCHIVES.values())
    assert "최신 100점, 이전 최고 60점".encode() in page
    assert "파기 이력만".encode() in page
    for body in (page, room.RELEASE.guide("room"), room.measurement_page([])):
        assert b"R10.49.46" in body and b"R10.49.45" not in body
        assert all(marker not in body for marker in (b"BACKUP.html", b"CHECK.html", b"Python-Class.html"))


def test_reject_previous_runs_or_missing_choice(tmp_path):
    with pytest.raises(ValueError):
        room.measurement_page([HERE / "distribution_inputs/classroom-4945/workers4"])
    for opts in ({}, {"bootstrap": True, "records": [tmp_path]}):
        with pytest.raises(ValueError, match="--bootstrap"):
            room.handoff(tmp_path, tmp_path, tmp_path / "bad", **opts)
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("kind", ["earlier", "tamper", "swap", "duplicate", "missing", "valid"])
def test_comparison_is_only_allowed_for_pinned_complete_pairs(tmp_path, monkeypatch, kind):
    folders = []
    for workers in (4, 8):
        folder = tmp_path.resolve() / str(workers)
        folders.append(folder)
        hashes = []
        for edition in ("standard", "google"):
            target = 45 if kind == "earlier" and workers == 8 else 46
            row = sample("standard" if kind == "swap" else edition, workers, target=target)
            file = folder / edition / "report.json"
            file.parent.mkdir(parents=True)
            blob = json.dumps(row).encode()
            hashes.append(sha256(blob).hexdigest())
            file.write_bytes(blob + b" " if kind == "tamper" else blob)
        monkeypatch.setitem(room.MEASUREMENTS, tuple(hashes), workers)
    if kind == "valid":
        page = room.measurement_page(folders)
        policy(page)
        assert len(payload(page, "examples")) == 4
    else:
        with pytest.raises(ValueError):
            room.measurement_page({"duplicate": folders * 2, "missing": folders[:1]}.get(kind, folders))


@pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="macOS or Ubuntu host")
def test_archives_and_rebuilt_source_preserve_all_other_files(tmp_path):
    location = Path(os.environ.get("AUTOGRADE_FAST_TEST_KITS", HERE.parents[1] / "output")).absolute()
    server = location / f"Autograde-Python-Institution-{release.VERSION}/server"
    if "AUTOGRADE_FAST_TEST_KITS" not in os.environ and not server.exists():
        pytest.skip("Requires the paired .46 archives")
    engine = recovery.load_engine()
    kits = {}
    for edition in ("standard", "google"):
        raw, lab, digest = release.read_verified(server, edition)
        assert sha256(lab).hexdigest() == release.previous.LAB and sha256(raw).hexdigest() == digest
        _, sources = engine.archive(server / (edition + ".tar.gz"), edition)
        engine.baseline(sources)
        kits[edition] = sources
    assert kits["standard"] == kits["google"]
    hashes = {key: sha256(kits["standard"][key]).hexdigest() for key in release.CHANGES}
    assert sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == release.INPUTS
    restored = tmp_path.resolve() / "export"
    assert recovery.main(["--server", str(server), "--output", str(restored)]) == 0
    assert recovery.main(["--server", str(server), "--check", str(restored)]) == 0
    modified = restored / "source/src/autograde/platform_grader.py"
    modified.write_bytes(b"modified")
    for arg in ("--output", "--check"):
        assert recovery.main(["--server", str(server), arg, str(restored)]) == 1
    assert modified.read_bytes() == b"modified"


def test_observer_is_opt_in_and_keeps_the_issued_measurement_command(tmp_path):
    from tests.isolated.classroom_vm import observe
    target = tmp_path / "observer"
    observe.prepare(target)
    with pytest.raises(FileExistsError):
        observe.prepare(target)
    original = (observe.HERE / "ag-trial").read_bytes()
    observed = (target / "classroom_vm/ag-trial").read_bytes()
    assert sha256(observed).hexdigest() == observe.OBSERVER
    assert b"docker events" not in original and b"docker events" in observed
    assert all(line in observed.splitlines() for line in original.splitlines())
    assert b"{{.TimeNano}} {{.Actor.ID}} {{.Action}}" in observed
    for name in observe.FILES[1:]:
        assert (target / "classroom_vm" / name).read_bytes() == (observe.HERE / name).read_bytes()


def test_event_timing_does_not_expose_container_ids_or_measure_partial_lifetimes():
    from tests.isolated.classroom_vm import observe
    rows = []
    for cid, offsets in (("a", (0, 1, 3, 5)), ("b", (7, 9)), ("c", (12, 11, 16, 20)),
                         ("d", (1200, 1202, 1204, 1207))):
        for offset, event in zip(offsets, ("create", "start", "die", "destroy")):
            rows.append(f"ENGINE standard {10**18 + offset * 10**6} {cid*64} {event}")
    data = observe.events("\n".join(rows + ["ENGINE google malformed", "extra text"]), "standard")
    assert data["containers"] == 4
    assert data["ordered_completions"] == 2
    assert data["partial_records"] == data["out_of_order"] == 1
    assert data["create_to_destroy_ms"] == {"n": 2, "median": 6, "p95": 7, "max": 7}
    assert len(data["batches_separated_by_over_one_idle_second"]) == 2
    assert not any(token * 64 in json.dumps(data) for token in "abcd")
    for extra in (rows[0], "ENGINE standard invalid"):
        with pytest.raises(ValueError):
            observe.events("\n".join(rows + [extra]), "standard")
    with pytest.raises(ValueError):
        observe.events("", "standard")


def test_20_student_results_match_both_release_hashes_and_no_prior_results():
    folders = [HERE / "distribution_inputs/classroom-4946" / f"workers{count}" for count in (4, 8)]
    records = room.load_measurements(folders)
    page = room.measurement_page(folders)
    policy(page)
    expected = {(edition, "aarch64", count) for count in (4, 8) for edition in release.ARCHIVES}
    assert {briefing.identity(row, target=46) for row in records} == expected
    rendered = payload(page, "examples")
    assert len(rendered) == 4 and all(row in rendered for row in records)
    assert payload(page, "config")["servers"] == release.ARCHIVES
    for row in records:
        with pytest.raises(ValueError):
            briefing.identity(row, target=45)
        assert row["synthetic"] and row["passed"] and not row["production_approved"]
        tests = row["runs"][0]
        assert all(tests["checks"].values())
        data = tests["web_capacity"]
        assert data["students"] == data["previous_verified"] == data["verified_logouts"] == 20
        assert data["improved"] == data["regressed"] == 10
        assert data["web_submissions"] == data["portal_results"] == 40
        assert data["replays"] == 8 and data["cross_student_denials"] == 1
