"""AMD64 IDE update proofs and retry storage, without a VM, Docker or large kit copies."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu offline trials use private POSIX storage", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_connection_x86 as trial
    import check_seat_x86 as prior
    import connection_x86_inputs as stage
finally:
    sys.path[:] = saved


def report(edition):
    data = trial.seat.reference(edition)
    data.pop("retained_empty_directories")
    data.update(platform="ubuntu", scratch_removed=True, bytes=12345678, image=stage.IMAGE,
                guest=dict(ubuntu="24.04", architecture="x86_64", python="3.12.3", node=stage.NODE,
                           boot_id="ac350000-1234-4234-a345-01234567890" + ("1" if edition == "standard" else "2"),
                           network_interfaces=["lo"], containers_remaining=0, checker_sha256=stage.CHECKER),
                interruption=dict(after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                                  same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                                  submission_receipts=4, report_revisions=2))
    data["routes"].append(deepcopy(data["routes"][0]))
    return data


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_comparison_is_release_specific_and_immutable(edition):
    row = report(edition)
    trial.validate(row, edition)
    assert report(edition) == row
    for check in (prior.validate, trial.seat.validate):
        with pytest.raises(ValueError):
            check(row, edition)
    for key in ("ide_access_refused_after_rollback", "ide_refresh_refused_after_rollback",
                "pending_approval_refused_after_rollback", "unused_claim_refused_after_rollback"):
        with pytest.raises(ValueError):
            trial.validate(dict(row, **{key: False}), edition)
    for key, bad in (("architecture", "aarch64"), ("node", "v26.15.1"), ("checker_sha256", trial.seat.CHECKER),
                     ("network_interfaces", ["lo", "en0"])):
        with pytest.raises(ValueError):
            trial.validate(dict(row, guest=dict(row["guest"], **{key: bad})), edition)
    if edition == "google":
        row["google_connection"]["stale_callback_rejected"] = False
        with pytest.raises(ValueError):
            trial.validate(row, edition)


def test_port_refuses_unreviewed_source(monkeypatch):
    raw = stage.seat.guest()
    monkeypatch.setattr(stage.seat, "guest", lambda: raw + b"\n")
    with pytest.raises(ValueError):
        stage.guest()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_tar_carries_only_reviewed_release_and_full_driver(edition, tmp_path, monkeypatch):
    media = tmp_path.resolve()
    seat = trial.seat
    reference = seat.reference(edition)
    monkeypatch.setattr(seat, "reference", lambda ed: reference)
    paths = {}
    for i, name in enumerate(("old.zip", "new.zip"), 1):
        base = media / ("Autograde-Portal-Review-" + seat.COMMITS[i][:12])
        paths[name] = base / "candidate/portal" / f"Autograde-Portal-{edition}.zip"
    paths["update.pyz"] = media / ("Autograde-Portal-Update-" + seat.COMMITS[2][:12]) / seat.kit.NAME
    checker = media / ("Autograde-Ubuntu-Check-" + stage.build_retry_field.RELEASE)
    paths["checker.pyz"] = checker / "Autograde-Check-ubuntu-amd64.pyz"
    for name, path in paths.items():
        path.parent.mkdir(parents=True)
        path.write_bytes(name.encode())
    expected = {name: sha256(name.encode()).hexdigest() for name in paths}
    program = stage.guest()
    monkeypatch.setattr(seat, "INSTALLERS", {(edition, i): expected[key]
                                             for i, key in enumerate(("old.zip", "new.zip"), 1)})
    monkeypatch.setattr(seat.kit, "PIN", expected["update.pyz"])
    monkeypatch.setattr(stage, "CHECKER", expected["checker.pyz"])
    monkeypatch.setattr(stage, "guest", lambda: program)
    buffer = BytesIO()
    with tarfile.open(mode="w", fileobj=buffer) as archive:
        pins = stage.inputs(media, edition, archive)
    assert pins == stage.inputs(media, edition)
    buffer.seek(0)
    with tarfile.open(fileobj=buffer) as archive:
        assert archive.getnames() == [*pins, "SHA256SUMS"]
        assert all(m.isfile() and m.mode == 0o600 for m in archive)
        assert archive.extractfile("SHA256SUMS").read() == seat.vm.arm.run.sums(pins)
        data = {key: archive.extractfile(key).read() for key in pins}
    assert pins == {key: sha256(raw).hexdigest() for key, raw in data.items()}
    assert data["seat_update_guest.py"] == program
    for key in ("connection_update_ide", "installed_google_connection", "progress_release", "connection_release"):
        assert key + ".py" in data and key.encode() in program
    assert b"seat_release" not in program and "seat_release.py" not in pins
    assert stage.IMAGE.encode() in data["seat_lesson.py"]
    assert b"device.verify_rollback(" in data["seat_lesson.py"]
    assert b"installed_google_connection.exercise(" in data["seat_lesson.py"]
    for name, path in paths.items():
        path.write_bytes(b"changed")
        with pytest.raises(ValueError):
            stage.inputs(media, edition)
        path.write_bytes(name.encode())


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, output, work, node = (root / key for key in ("media", "output", "work", "node"))
    for folder in (media, work):
        folder.mkdir(mode=0o700)
    node.write_bytes(b"synthetic")
    pins = {"checker.pyz": stage.CHECKER}
    calls = []
    state = SimpleNamespace(fail=False, busy=False)
    files = trial.stable_run.verified_builds

    def engine(_work, scratch, paths):
        edition = scratch.parent.name
        calls.append(edition)
        if state.fail:
            raise RuntimeError("synthetic stop")
        raw = trial.host.canonical(report(edition))
        lines = ["QEMU emulator version 8", "Linux 6.8.0-generic x86_64", 'PRETTY_NAME="Ubuntu 24.04 LTS"',
                 "linux/amd64", stage.NODE, "checker.pyz: OK", "AG-START " + edition, "AG-CACHE verified",
                 "AG-REPORT " + sha256(raw).hexdigest(), "FINISHED", "[VM] trial result 0", "0", "[VM] complete",
                 "[VM] stopping engine", "[ 123.45] reboot: Power down"]
        (scratch / "guest.log").write_text("\n".join(lines) + "\n")
        with (scratch / "report.raw").open("xb") as disk:
            disk.write(b"1798302231\n")
            disk.seek(1 << 20)
            disk.write(raw)
            disk.truncate(4 << 20)

    def idle(_):
        if state.busy:
            raise files.StillOpen("synthetic busy")

    original = trial.receipt

    def tiny(edition, hashes, scripts, row, log, size):
        # No 220 MiB fixture. The actual bounds are still checked when reading the proofs.
        return original(edition, hashes, scripts, row, log, 220 << 20 if size < 5 << 20 else size)

    monkeypatch.setattr(trial, "receipt", tiny)
    monkeypatch.setattr(trial, "inputs", lambda *_: dict(pins))
    monkeypatch.setattr(trial.runner, "NODE_PIN", sha256(node.read_bytes()).hexdigest())
    monkeypatch.setattr(trial.runner, "NODE_SIZE", node.stat().st_size)
    monkeypatch.setattr(trial.runner.profile, "trusted", lambda _: "synthetic")
    monkeypatch.setattr(trial.runner.profile.engine, "system", engine)
    monkeypatch.setattr(files, "wait_idle", idle)
    monkeypatch.setattr(files, "idle", idle)
    state.run = lambda: trial.pair(media, output, work, node)
    state.verify = lambda: trial.pair(media, output, verify=True)
    state.calls, state.output, state.pins = calls, output, pins
    return state


def test_retry_preserves_failed_scratch_then_retires_it_and_reuses_both_editions(site):
    site.fail = True
    with pytest.raises(RuntimeError, match="synthetic stop"):
        site.run()
    folder = site.output / "standard"
    failed, = folder.glob("work-*")
    assert failed.is_dir()
    site.fail = False
    site.pins["extra"] = "0" * 64
    with pytest.raises(ValueError):
        site.run()
    assert site.calls == ["standard"] and failed.is_dir()
    site.pins.pop("extra")
    site.run()
    site.run()
    site.verify()
    assert site.calls == ["standard", "standard", "google"] and not failed.exists()
    assert set(os.listdir(folder)) == trial.COMPLETE
    row = json.loads((folder / "verified.json").read_bytes())
    assert row["mac_reference_sha256"] == trial.seat.MAC["standard"]
    assert row["emulated"] is True and row["physical_server"] is row["production_approved"] is False


def test_open_files_require_matching_cleanup_before_second_trial(site):
    site.busy = True
    with pytest.raises(trial.stable_run.verified_builds.StillOpen):
        site.run()
    waiting = site.output / "standard/waiting.json"
    with pytest.raises(ValueError):
        site.verify()
    assert site.calls == ["standard"] and waiting.is_file()
    site.busy = False
    site.run()
    assert site.calls == ["standard", "google"] and not waiting.exists()
    site.verify()


@pytest.mark.parametrize("key", ["mac_reference_sha256", "schema", "physical_server", "production_approved", "boot"])
def test_relabelled_or_replayed_records_blocked_without_rebuild(site, key):
    site.run()
    folder = site.output / "standard"
    row = json.loads((folder / "verified.json").read_bytes())
    if key == "boot":
        result = row["guest_result"]
        result["guest"]["boot_id"] = report("google")["guest"]["boot_id"]
        row["report_sha256"] = sha256(trial.host.canonical(result)).hexdigest()
    else:
        row[key] = "changed" if key in {"schema", "mac_reference_sha256"} else True
    (folder / "verified.json").write_bytes(trial.encode(row))
    (folder / "summary.json").write_bytes(trial.encode(dict(row, scratch_removed=True)))
    for action in (site.verify, site.run):
        with pytest.raises(ValueError):
            action()
    assert site.calls == ["standard", "google"]
