"""Exercise the .62 x86 staging contract and synthetic report disks without booting a VM."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Isolated Ubuntu VM requires POSIX", allow_module_level=True)

from test_x86_fixtures import report_disk

ROOT = Path(__file__).resolve().parents[2]
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import receipt_amd64 as trial
    import receipt_amd64_probe
finally:
    sys.path[:] = paths


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guest_is_single_edition_and_no_real_network(edition):
    shell = trial.guest(edition).decode()
    subprocess.run(["bash", "-n"], input=shell, text=True, check=True)
    assert "R10.49.61" in shell and "R10.49.62" not in shell
    assert f"$base-{edition}-ubuntu-amd64.zip" in shell
    assert f"for edition in {edition}; do" in shell
    assert "ls /sys/class/net" in shell and "== lo" in shell and "== x86_64" in shell
    assert 'AG_QA_X86_TCG=1 checks/bin/python -IB "$exercise" update --media' in shell
    assert "receipt_vm_update.py" in shell and "arm64" not in shell


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_real_archives_match_reviewed_inventory(edition):
    media = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Needs reviewed server, .46 Ubuntu field and .62 update ZIPs")
    listing = trial.manifest(Path(media).resolve(strict=True), edition)
    entries = trial.host.base._sums(listing, trial.PINS[edition])
    current = trial.current
    folder = "Autograde-Server-" + current.previous.VERSION
    previous = f"{folder}-{edition}-ubuntu-amd64.zip"
    assert {k: v for k, v in entries.items() if k.startswith("media/")} == {
        f"media/{folder}/{previous}": current.previous.DELIVERIES[previous],
        f"media/{Path(current.UPDATE).stem}/{current.UPDATE}": current.DELIVERIES[current.UPDATE],
    }
    assert entries["amd64.zip"] == trial.x86.FIELD_ARCHIVE and entries["deps.zip"] == trial.x86.FIELD_DEPS
    assert entries["fast_update_trial"] == sha256(trial.guest(edition)).hexdigest()
    assert len(entries) == 70


def test_other_edition_or_changed_trial_is_refused(monkeypatch):
    with pytest.raises(ValueError):
        trial.guest("standard google")
    monkeypatch.setattr(trial, "inventory", lambda *_: [("fast_update_trial", b"other")])
    with pytest.raises(ValueError, match="inventory"):
        trial.manifest(None, "google")


def test_diagnostic_adapter_requires_reviewed_parent_and_keeps_exit_gate():
    raw = (ROOT / "tests/isolated/check_fast_classroom_upgrade.py").read_bytes()
    updated = trial.diagnostics(raw)
    assert b"print('QA CLI stage'," in updated
    assert b'assert not child.returncode and reply["ok"]' in updated
    with pytest.raises(ValueError):
        trial.diagnostics(raw + b"\n")


@pytest.mark.parametrize("problem", [
    b'{"error":"secret","message":"secret"}',
    b'{"error":"RuntimeError","message":"secret npm failed (exit 1); check its output."}',
    b'not JSON secret',
    b'{"error":["secret"],"message":{"detail":"secret"}}',
])
def test_no_cli_messages_credentials_or_local_paths_in_diagnostics(tmp_path, problem):
    root = tmp_path / "secret"
    reply = SimpleNamespace(stdout=b"password secret", stderr=problem, returncode=1)
    outcome = receipt_amd64_probe.explain(reply, root)
    assert "secret" not in json.dumps(outcome)
    assert outcome["component"] is None and outcome["error"] in ["RuntimeError", "unknown"]


def test_identifies_known_npm_failure_and_furthest_stage(tmp_path):
    root = tmp_path / "server"
    (root / "source/web/.next").mkdir(parents=True)
    reply = SimpleNamespace(stdout=b"No broken requirements found.",
                            stderr=b'npm error ENOTCACHED\n{"error":"RuntimeError","message":"npm failed (exit 1); check its output."}',
                            returncode=1)
    outcome = receipt_amd64_probe.explain(reply, root)
    assert outcome["component"] == "npm" and outcome["component_status"] == 1
    assert "offline_cache" in outcome["indicators"] and "pip_check" in outcome["indicators"]
    assert outcome["milestones"] == [False, False, True, False, False]


def _boot_log(raw, edition, name):
    return "\n".join((
        "QEMU emulator version 8.2.2", "Linux 6.8.0-163-generic x86_64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"',
        name + ": OK", "v26.15.1", "Python 3.12.3", "Docker version 28", trial.host.ARCH_CHECK,
        "START " + edition, sha256(raw).hexdigest() + "  " + edition + ".json", "CLEAN " + edition,
        "FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine",
        "[100] reboot: Power down", "",
    ))


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    home.chmod(0o700)
    name = "fast_update_trial"
    listing = trial.run.sums({name: sha256(b"sample").hexdigest()})
    monkeypatch.setitem(trial.PINS, "standard", sha256(listing).hexdigest())
    (home / "staged.sha256").write_bytes(listing)
    # Test doubles are only for parser and rejection checks. No sample disk is retained.
    data = trial.expected("standard")
    data["elapsed_seconds"] = 123.0

    def boot():
        raw = json.dumps(data, sort_keys=True).encode()
        (home / "guest.log").write_text(_boot_log(raw, "standard", name))
        return report_disk(home, [raw])
    return home, listing, data, boot


def test_emulated_coverage_is_explicit_and_archived_files_are_rechecked(simulated):
    home, listing, data, boot = simulated
    assert data["student_latest_and_previous_best"] == [[100, 60], [60, 100]]
    assert data["target"] == "ubuntu-amd64" and data["tcg"] and data["grader"].endswith(trial.x86.GRADER)
    assert not data["operator_status_tested"] and not data["missing_css_recovery"]
    with boot():
        files = trial.collect(home, listing, "standard")
        result = json.loads(files["verified.json"])
        assert not any(result[k] for k in ("production_approved", "native_hardware", "interruption_recovery_tested",
                                            "external_google_account_tested", "browser_tested"))
        for name, payload in files.items():
            (home / name).write_bytes(payload)
        trial.confirm(home, listing, "standard")
        (home / "standard.json").write_bytes(b"{}")
        with pytest.raises(ValueError, match="differs"):
            trial.confirm(home, listing, "standard")


@pytest.mark.parametrize("path,value", [
    (("target",), "ubuntu-arm64"),
    (("grader",), "different grader"),
    (("update_sha256",), "d" * 64),
    (("tcg",), 1),
    (("operator_status_tested",), True),
    (("interruption_recovery",), True),
    (("restore_readers", 5, "submission_receipts"), 2),
    (("restore_readers", 3, "learning_checkpoints"), 0),
    (("rollback", "resubmission_preserved"), False),
    (("rollback", "previous_best"), 60),
    (("account_checks", "starts", 3, "receipt_recovery_enabled"), True),
    (("student_latest_and_previous_best", 1, 0), 100),
    (("submission_diagnostics", "admin_visible"), False),
])
def test_hash_consistent_but_wrong_report_rejected(simulated, path, value):
    home, listing, data, boot = simulated
    obj = data
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    with boot(), pytest.raises(ValueError):
        trial.collect(home, listing, "standard")


@pytest.mark.parametrize("event", ["QEMU emulator version", "CLEAN standard", "Power down", "trial result 0"])
def test_incomplete_emulation_or_shutdown_rejected(simulated, event):
    home, listing, _, boot = simulated
    with boot():
        log = home / "guest.log"
        log.write_text(log.read_text().replace(event, "missing"))
        with pytest.raises(ValueError):
            trial.collect(home, listing, "standard")


def test_extra_result_slot_is_rejected(simulated):
    home, listing, _, boot = simulated
    with boot():
        with (home / "report.raw").open("r+b") as disk:
            disk.seek(2 << 20)
            disk.write(b"unexpected")
        with pytest.raises(ValueError, match="result disk"):
            trial.collect(home, listing, "standard")


@pytest.mark.parametrize("event", ["verified", "new-input", "failed", "changed-result", "changed-media", "changed-node"])
def test_only_verified_temporary_inputs_are_removed(tmp_path, monkeypatch, event):
    base = tmp_path.resolve()
    work, media, home, node = (base / k for k in ("builder", "media", "report", "node.tgz"))
    work.mkdir(mode=0o700)
    media.mkdir(mode=0o700)
    node.write_bytes(b"sample")
    name = "fast_update_trial"
    listing = trial.run.sums({name: sha256(b"sample").hexdigest()})
    monkeypatch.setitem(trial.PINS, "standard", sha256(listing).hexdigest())
    monkeypatch.setattr(trial, "inventory", lambda *_: [(name, b"sample")])
    monkeypatch.setattr(trial, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(trial, "os", SimpleNamespace(**(vars(os) | {
        "uname": lambda: SimpleNamespace(machine="arm64"),
    })))
    monkeypatch.setitem(trial.run.x86_host.NODE, "amd64", sha256(node.read_bytes()).hexdigest())
    archive = home / "input.tar"

    def boot(builder, dest, engine):
        assert (builder, dest, engine) == (work, home, node) and archive.is_file()
        if event == "failed":
            raise ValueError("Guest failed")
        if event == "new-input":
            archive.rename(home / "original")
            archive.write_bytes(b"new input")
        if event == "changed-media":
            monkeypatch.setattr(trial, "inventory", lambda *_: [(name, b"replacement")])
        if event == "changed-node":
            node.write_bytes(b"changed")
        data = trial.expected("standard")
        data["elapsed_seconds"] = 2.5
        raw = json.dumps(data, sort_keys=True).encode()
        (home / "guest.log").write_text(_boot_log(raw, "standard", name))
        disks.enter_context(report_disk(home, [raw]))

    monkeypatch.setattr(trial.run, "boot_x86", boot)
    if event == "changed-result":
        original = trial.confirm

        def changed(*args):
            (home / "standard.json").write_bytes(b"{}")
            original(*args)

        monkeypatch.setattr(trial, "confirm", changed)
    with ExitStack() as disks:
        if event == "verified":
            trial.rehearse(home, media, "standard", work, node)
            assert not archive.exists()
            trial.confirm(home, listing, "standard")
        else:
            with pytest.raises(ValueError):
                trial.rehearse(home, media, "standard", work, node)
            assert archive.is_file()
            if event == "new-input":
                assert archive.read_bytes() == b"new input"
        assert node.read_bytes() == (b"changed" if event == "changed-node" else b"sample")
        assert work.is_dir() and media.is_dir()
    assert not (home / "report.raw").exists()


@pytest.mark.parametrize("scenario", ["pass", "existing", "failed", "changed-evidence", "changed-builder"])
def test_disposable_images_only_retired_after_independent_check(tmp_path, monkeypatch, scenario):
    root = tmp_path.resolve()
    home, media, work, node = (root / name for name in ("result", "media", "builder", "node.tgz"))
    media.mkdir()
    node.write_bytes(b"sample")
    events = []
    monkeypatch.setattr(trial, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(trial, "os", SimpleNamespace(**(vars(os) | {
        "uname": lambda: SimpleNamespace(machine="arm64"),
    })))
    monkeypatch.setitem(trial.run.x86_host.NODE, "amd64", sha256(node.read_bytes()).hexdigest())
    monkeypatch.setattr(trial, "manifest", lambda *_: events.append("inputs"))

    def setup(folder):
        assert folder == work and not work.exists()
        events.append("prepare")
        folder.mkdir(mode=0o700)
        (folder / "token").write_text("a" * 32)
        for arch, char in (("amd64", "b"), ("arm64", "c")):
            (folder / arch).write_text("sha256:" + char * 64)

    def run(*_):
        events.append("run")
        if scenario == "failed":
            raise ValueError("guest failed")
        if scenario == "changed-builder":
            (work / "amd64").write_text("sha256:" + "e" * 64)

    def confirm(*_):
        events.append("check")
        if scenario == "changed-evidence":
            raise ValueError("report changed")

    def cleanup(folder):
        events.append("cleanup")
        for arch in ("amd64", "arm64"):
            (folder / arch).unlink()

    monkeypatch.setattr(trial.run.x86_host, "setup", setup)
    monkeypatch.setattr(trial, "rehearse", run)
    monkeypatch.setattr(trial, "confirm", confirm)
    monkeypatch.setattr(trial.run.x86_host, "cleanup", cleanup)
    if scenario == "pass":
        trial.disposable(home, media, "standard", work, node)
        assert events == ["inputs", "prepare", "run", "inputs", "check", "cleanup"]
    else:
        if scenario == "existing":
            work.mkdir()
        with pytest.raises(ValueError):
            trial.disposable(home, media, "standard", work, node)
        assert "cleanup" not in events
        if scenario == "existing":
            assert events == []
        else:
            assert all((work / arch).exists() for arch in ("arm64", "amd64"))
