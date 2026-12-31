"""Check the .62 classroom x86-64 offline inputs and report verification without booting a guest."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Ubuntu x86-64 VM verification needs POSIX", allow_module_level=True)

from test_x86_fixtures import report_disk

ROOT = Path(__file__).resolve().parents[2]
_saved = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import fresh_amd64 as trial
    import receipt_amd64 as update
finally:
    sys.path[:] = _saved


def test_driver_isolated_and_consumes_only_the_published_standard_classroom():
    inputs = dict(trial.fixtures())
    script = inputs["fast_update_trial"].decode()
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    assert 'AG_QA_X86_TCG=1 checks/bin/python -IB "$exercise" install' in script
    assert '$(ls /sys/class/net)" == lo' in script and '$(uname -m)" == x86_64' in script
    assert 'for edition in standard; do' in script and trial.package()["name"] in script
    assert all(name not in script for name in ("Autograde-Server-", "arm64", "Portal-Update", "field/prepare.pyz"))
    exercise = inputs["tests/isolated/fresh_amd64_guest.py"].decode()
    assert 'account.upgrade.tcg_guest()' in exercise
    assert 'args.edition == "standard"' in exercise
    assert '("--verify-only", "--install-grader", "--check")' in exercise
    assert 'Autograde-Python-Grader-linux-amd64.pyz' in exercise
    assert b"trial=trial" in inputs["tests/isolated/fresh_amd64_guest.py"]
    assert b"detached.restore(" in inputs["tests/isolated/ide_vm_install.py"]
    assert b"timeout=qa_timeout(60)" in inputs["tests/isolated/ide_update_payload.py"]


def test_reviewed_upgrade_inventory_does_not_change():
    assert trial.transport is not update and update.PINS.keys() == {"standard", "google"}
    assert trial.transport.run.boot_x86 is trial.boot_serial
    assert update.run.boot_x86 is not trial.boot_serial
    assert update.PINS["standard"] != trial.PIN and update.collect is not trial.transport.collect
    assert update.expected("standard")["rollback"]["resubmission_preserved"]
    assert "rollback" not in trial.expected("standard")
    with pytest.raises(ValueError):
        trial.expected("google")


def test_serial_guest_settings_and_cpu_witness():
    assembler = trial.assembler()
    subprocess.run(["bash", "-n"], input=assembler, check=True)
    assert b"-accel tcg,thread=single," in assembler
    assert b"-cpu max -smp 1 -m 4864" in assembler
    assert b"-nic none" in assembler and b"truncate -s 16G system.raw" in assembler
    assert b"grep -qx 0 /sys/devices/system/cpu/online" in trial.driver()
    assert trial.SERIAL.encode() in trial.driver()


def test_redacted_vm_build_stage_and_oom_counter(tmp_path):
    inputs = dict(trial.fixtures())
    probe = {}
    exec(inputs["tests/isolated/receipt_amd64_probe.py"], probe)
    state = probe["build_state"]
    root = tmp_path.resolve()
    vmstat = root / "vmstat"
    assert state(root, vmstat) == {"oom_kill": None, "next_build_stage": None}
    vmstat.write_text("pgfault 64\noom_kill 2\n")
    diagnostics = root / "source/web/.next/diagnostics/build-diagnostics.json"
    diagnostics.parent.mkdir(parents=True)
    diagnostics.write_text('{"buildStage":"compile","configuration":{"email":"private"}}')
    assert state(root, vmstat) == {"oom_kill": 2, "next_build_stage": "compile"}
    diagnostics.write_text('{"buildStage":"private"}')
    assert state(root, vmstat) == {"oom_kill": 2, "next_build_stage": "other"}
    diagnostics.unlink()
    diagnostics.symlink_to(vmstat)
    assert state(root, vmstat) == {"oom_kill": 2, "next_build_stage": None}


def test_failed_setup_reports_only_fixed_error_classifications():
    inputs = dict(trial.fixtures())
    probe = {}
    exec(inputs["tests/isolated/receipt_amd64_probe.py"], probe)
    classify = probe["classify_setup"]
    reply = {"ok": False, "checks": [
        {"code": "docker", "status": "pass", "message": "로컬 Docker 소켓을 선택했습니다."},
        {"code": "install", "status": "error", "message": "웹 빌드에 실패했습니다. private"},
        {"code": "secret/student", "status": "error", "message": "person@example.invalid"},
        {"code": [], "status": "error", "message": {}},
        None,
    ]}
    assert classify(json.dumps(reply).encode()) == [
        ["install", "web-build"], ["other", "other"], ["other", "other"]]
    for invalid in (b"private", b"{}", b"[]", None, json.dumps(dict(reply, ok=True))):
        assert classify(invalid) == []
    setup = inputs["tests/isolated/check_setup_first_class.py"]
    assert b'classify_setup(child.stdout)' in setup


def test_actual_classroom_and_no_old_server():
    media = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Requires .62 classroom standard, continuity and pinned QA dependencies")
    listing = trial.transport.manifest(Path(media), "standard")
    entries = trial.host.base._sums(listing, trial.PIN)
    assert len(entries) == 97
    assert {name: pin for name, pin in entries.items() if name.startswith("media/")} == {
        "media/" + trial.package()["name"]: trial.package()["sha256"],
        "media/Autograde-Continuity.pyz": trial.fresh.TOOL_PIN,
    }
    assert "deps.zip" not in entries and "amd64.zip" not in entries
    assert any(name.startswith("qa-cache/wheels/pytest-") for name in entries)
    assert entries["fast_update_trial"] == sha256(trial.driver()).hexdigest()


def test_no_fallback_for_other_edition_or_invalid_kit(tmp_path):
    kit = tmp_path / trial.build.BASENAME
    kit.mkdir()
    (kit / trial.package()["name"]).write_bytes(b"invalid")
    for choice in ("google", "standard"):
        with pytest.raises(ValueError):
            trial.transport.manifest(tmp_path, choice)


@pytest.fixture
def runtime():
    probe = {}
    exec(dict(trial.fixtures())["tests/isolated/receipt_amd64_probe.py"], probe)
    return SimpleNamespace(**probe)


def test_readiness_retry_classification_is_exact(runtime):
    child = SimpleNamespace(returncode=1)
    reply = dict(ok=False, error="RuntimeError",
                 message="startup failed; inspect logs/portal.log, web.log and supervisor.log")
    child.stderr = json.dumps(reply).encode()
    assert runtime.readiness_failed(child)
    child.returncode = 2
    assert not runtime.readiness_failed(child)
    child.returncode = 1
    for bad in (None, b"error", json.dumps(dict(reply, message="unexpected")), json.dumps(dict(reply, ok=True))):
        child.stderr = bad
        assert not runtime.readiness_failed(child)


def test_failed_cleanup_does_not_hide_failed_probe(runtime, tmp_path, capsys):
    private = "original probe failure private data"
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "web.log").write_text(private + " Error: SIGSEGV")

    def run(command):
        if command == "start":
            return {"checks": {"local": True}}
        return {"running": False}

    with pytest.raises(AssertionError, match=private):
        with runtime.service_trial(run, lambda: pytest.fail("must not retry"), True, tmp_path.resolve()):
            raise AssertionError(private)
    output = capsys.readouterr().out
    assert private not in output and "SIGSEGV" in output
    assert "QA observed stopped" in output and "Service failure cleanup RuntimeError" in output
    assert "QA retry" not in output


@pytest.mark.parametrize("restored,state,attempts", [
    (False, {"running": False}, 1), (True, {"running": True}, 1),
    (True, {"running": False, "control_unavailable": True}, 1),
    (True, {"running": 0}, 1), (True, {"running": False}, 2),
])
def test_one_retry_only_after_verified_idle_replacement(runtime, tmp_path, restored, state, attempts):
    starts, checks = [], []

    def run(command):
        if command == "status":
            return state
        assert command == "start"
        starts.append(1)
        raise runtime.StartupFailure()

    with pytest.raises(runtime.StartupFailure):
        with runtime.service_trial(run, lambda: checks.append(1), restored, tmp_path):
            pytest.fail("unexpected start")
    assert len(starts) == attempts and len(checks) == attempts - 1


def _events(phase):
    return [f"QA start {phase}", f"QA started {phase}", "QA stage internal-status", "QA stage proxy",
            "QA stage external-status", "QA stage health", "QA stage ready", f"QA stopped {phase}"]


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    home.chmod(0o700)
    listing = trial.transport.run.sums({"fast_update_trial": sha256(b"test entry").hexdigest()})
    monkeypatch.setitem(trial.transport.PINS, "standard", sha256(listing).hexdigest())
    (home / "staged.sha256").write_bytes(listing)
    row = trial.expected("standard")
    row["elapsed_seconds"] = 80.1

    def boot():
        payload = json.dumps(row, sort_keys=True).encode()
        lines = ["QEMU emulator version 8.2.2", "Linux 6.8.0-163-generic x86_64",
                 'PRETTY_NAME="Ubuntu 24.04.5 LTS"', "fast_update_trial: OK", "v26.15.1",
                 "Python 3.12.3", "Docker version 29", trial.host.ARCH_CHECK, trial.SERIAL, "START standard",
                 *_events("initial"), *_events("restored"),
                 sha256(payload).hexdigest() + "  standard.json", "CLEAN standard", "FINISHED",
                 "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "[19] reboot: Power down"]
        (home / "guest.log").write_text("\n".join(lines) + "\n")
        return report_disk(home, [payload])

    return home, listing, row, boot


def test_fresh_restore_contract_and_recheck(simulated):
    home, listing, row, boot = simulated
    assert row["target"] == "ubuntu-amd64" and row["tcg"] is True
    assert row["classroom"]["sha256"] == trial.package()["sha256"]
    assert row["portal_and_api_history"] == [60, 100, 60] and row["student_latest_and_previous_best"] == [60, 100]
    assert row["detached"]["original_unreadable_during_recovery"] is True
    assert len(row["detached"]["rejected"]) == 7
    with boot():
        files = trial.collect(home, listing, "standard")
        metadata = json.loads(files["verified.json"])
        assert metadata["ok"] and metadata["completed"] and not metadata["restored_start_retried"]
        assert metadata["vcpu"] == 1 and metadata["tcg_thread"] == "single"
        assert metadata["assembler_sha256"] == sha256(trial.assembler()).hexdigest()
        assert metadata["malformed_reports_rejected"] == 44 and metadata["mode"] == "fresh-final"
        assert metadata["synthetic"] and metadata["virtual_machine"]
        assert all(metadata[k] is False for k in ("browser_tested", "native_hardware", "production_approved",
                                                  "external_google_account_tested", "interruption_recovery_tested"))
        for name, data in files.items():
            (home / name).write_bytes(data)
        trial.transport.confirm(home, listing, "standard")
        (home / "standard.json").write_bytes(b"{}")
        with pytest.raises(ValueError):
            trial.transport.confirm(home, listing, "standard")


def test_restart_does_not_turn_first_failure_into_a_pass(simulated):
    home, listing, row, boot = simulated
    with boot():
        path = home / "guest.log"
        trace = ("Service failure restored StartupFailure\nQA observed stopped\n"
                 "QA retry restored stopped ports-free\n")
        path.write_text(path.read_text().replace("QA started restored", trace + "QA started restored"))
        meta = json.loads(trial.collect(home, listing, "standard")["verified.json"])
        assert meta["completed"] and meta["restored_start_retried"]
        assert not meta["ok"] and not meta["first_start_passed"]
        for wrong in (trace * 2, "QA retry restored stopped ports-free\n", "Service failure cleanup RuntimeError\n"):
            with pytest.raises(ValueError):
                trial.lifecycle(path.read_text().replace(trace, wrong).splitlines())


def test_retry_evidence_stops_transport_before_tar_and_builder_retirement(simulated, monkeypatch):
    parent, listing, row, boot = simulated
    media, work, target = (parent / name for name in ("media", "builder", "output"))
    media.mkdir()
    node = parent / "node.tgz"
    node.write_bytes(b"fake runtime")
    transport = trial.transport

    def prepare(folder):
        folder.mkdir(mode=0o700)
        (folder / "amd64").write_bytes(b"private image")

    def fake_guest(builder, output, archive):
        assert builder == work and output == target and archive == node
        with boot():
            trace = ("Service failure restored StartupFailure\nQA observed stopped\n"
                     "QA retry restored stopped ports-free\nQA started restored")
            log = (parent / "guest.log").read_text().replace("QA started restored", trace)
            (output / "guest.log").write_text(log)
            (output / "report.raw").write_bytes((parent / "report.raw").read_bytes())

    # Run the actual transport and CLI without a VM, privileged account or Docker.
    engine = SimpleNamespace(NODE={"amd64": sha256(node.read_bytes()).hexdigest()},
                             private=transport.run.x86_host.private, setup=prepare,
                             cleanup=lambda *_: pytest.fail("Retired a failed trial's builder"))
    monkeypatch.setattr(transport.run, "x86_host", engine)
    monkeypatch.setattr(transport.run, "boot_x86", fake_guest)
    monkeypatch.setattr(transport.host, "builder_identity", lambda p: (p / "amd64").read_bytes())
    monkeypatch.setattr(transport, "inventory", lambda *_: [("fast_update_trial", b"test entry")])
    monkeypatch.setattr(transport, "sys", SimpleNamespace(platform="darwin"))
    env = dict(vars(os), uname=lambda: SimpleNamespace(machine="arm64"), getuid=lambda: 1000, geteuid=lambda: 1000)
    monkeypatch.setattr(transport, "os", SimpleNamespace(**env))
    monkeypatch.setattr(trial, "os", SimpleNamespace(**env))
    flags = SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)
    monkeypatch.setattr(trial, "sys", SimpleNamespace(flags=flags, version_info=(3, 12)))
    base = ["--media", str(media), "--output", str(target)]
    for extra in (["--fresh-builder", "--work", str(work), "--node", str(node)], ["--verify"]):
        with pytest.raises(SystemExit) as failed:
            trial.main(base + extra)
        assert failed.value.code == 2
        assert (target / "input.tar").stat().st_size > 0
        assert (work / "amd64").read_bytes() == b"private image"
        assert (target / "staged.sha256").read_bytes() == listing
        assert json.loads((target / "standard.json").read_bytes()) == row
        evidence = json.loads((target / "verified.json").read_bytes())
        assert evidence["completed"] and not evidence["ok"] and evidence["restored_start_retried"]


@pytest.mark.parametrize("field,wrong", [
    (("classroom", "sha256"), "0" * 64),
    (("classroom", "grader_checks", 1), "ready"),
    (("tcg",), 1),
    (("target",), "ubuntu-arm64"),
    (("kit_sha256",), "0" * 64),
    (("previous_ide_session_revoked",), False),
    (("account_checks", "starts", 1, "release"), "R10.49.61"),
    (("student_latest_and_previous_best", 0), 100),
    (("detached", "original_unreadable_during_recovery"), False),
    (("detached", "seal_counts", "official", "published"), 0),
    (("production_approved",), True),
])
def test_invalid_vm_result_with_matching_disk_digest_is_rejected(simulated, field, wrong):
    home, listing, row, boot = simulated
    target = row
    for name in field[:-1]:
        target = target[name]
    target[field[-1]] = wrong
    with boot(), pytest.raises(ValueError):
        trial.collect(home, listing, "standard")


@pytest.mark.parametrize("missing", ["QEMU emulator version", "CLEAN standard", "Power down", "trial result 0",
                                     trial.SERIAL])
def test_incomplete_boot_or_cleanup_is_rejected(simulated, missing):
    home, listing, row, boot = simulated
    with boot():
        log = home / "guest.log"
        log.write_text(log.read_text().replace(missing, ""))
        with pytest.raises(ValueError):
            trial.collect(home, listing, "standard")


def test_noise_in_unused_edition_slot_rejected(simulated):
    home, listing, row, boot = simulated
    with boot():
        with (home / "report.raw").open("r+b") as image:
            image.seek(2 << 20)
            image.write(b"unrelated")
        with pytest.raises(ValueError):
            trial.collect(home, listing, "standard")
