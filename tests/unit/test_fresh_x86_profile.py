"""Offline checks for the new guest profile without creating any images."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Ubuntu VM verification uses POSIX", allow_module_level=True)

from test_fresh_amd64 import simulated

ROOT = Path(__file__).resolve().parents[2]
_saved = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import fresh_amd64 as previous
    import fresh_x86_profile as trial
finally:
    sys.path[:] = _saved


def test_profile_isolated_and_pinned(monkeypatch):
    trial.check_profile()
    assert previous.transport is not trial.transport
    assert previous.transport.run.boot_x86 is previous.boot_serial
    assert previous.PIN != trial.PIN and previous.SERIAL != trial.MARK
    assert b"-cpu max -smp 1" in previous.assembler()
    assert trial.transport.run.boot_x86 is trial.boot
    for script in (trial.driver(), trial.assemble(), trial.init()):
        subprocess.run(["bash", "-n"], input=script, check=True)
    asm = trial.assemble()
    assert b"-cpu Nehalem-v1 -smp 2" in asm and b"-nic none" in asm
    assert b"tcg,thread=multi" in asm and b"-m 4864" in asm
    driver = trial.driver()
    assert b"grep -qx 0-1 /sys/devices/system/cpu/online" in driver
    assert b"lm cx16 lahf_lm popcnt pni ssse3 sse4_1 sse4_2" in driver
    assert trial.MARK.encode() in driver and previous.SERIAL.encode() not in driver
    assert b'$(ls /sys/class/net)" == lo' in driver
    monkeypatch.setattr(trial, "ASSEMBLER", "0" * 64)
    with pytest.raises(ValueError):
        trial.check_profile()


def test_exact_zip_and_unchanged_exercises():
    kits = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not kits:
        pytest.skip("Requires issued standard .62 ZIP")
    media = Path(kits)
    old = previous.host.base._sums(previous.transport.manifest(media, "standard"), previous.PIN)
    new = previous.host.base._sums(trial.transport.manifest(media, "standard"), trial.PIN)
    assert len(new) == 97 and new.keys() == old.keys()
    assert [key for key in new if old[key] != new[key]] == ["fast_update_trial"]
    assert new["media/" + previous.package()["name"]] == previous.package()["sha256"]
    assert new["media/Autograde-Continuity.pyz"] == previous.fresh.TOOL_PIN


def test_private_builder_and_both_checkpoints_required(tmp_path, monkeypatch):
    work = tmp_path / "private"
    work.mkdir()
    same = ("owner", 123)
    marker = json.dumps({"builder": sha256(repr(same).encode()).hexdigest()}).encode()
    pins = [("old" + n, sha256(marker).hexdigest()) for n in ("1", "2")]
    for name, _ in pins:
        (tmp_path / name).write_bytes(marker)
    checked = []
    monkeypatch.setattr(trial, "REFERENCES", pins)
    monkeypatch.setattr(trial.base.host, "builder_identity", lambda _: same)
    monkeypatch.setattr(trial, "engine", SimpleNamespace(stamp=lambda _: "test", Engine=lambda _, arch: arch,
                                                         image=lambda _, arch: checked.append(arch)))
    assert trial.trusted(work) == same
    assert checked == ["amd64", "arm64"]
    monkeypatch.setattr(trial.base.host, "builder_identity", lambda _: ("changed", 123))
    with pytest.raises(ValueError):
        trial.trusted(work)
    monkeypatch.setattr(trial.base.host, "builder_identity", lambda _: same)
    (tmp_path / "old2").write_bytes(b"{}")
    with pytest.raises(ValueError):
        trial.trusted(work)
    assert checked == ["amd64", "arm64"]


def test_fixed_kernel_counters_never_echo_log_values(tmp_path, capsys):
    trace = tmp_path / "tracing"
    trace.mkdir()
    (trace / "trace").write_text(
        "secret-101 [000] signal_generate: sig=11 errno=0 code=1 comm=next-server pid=5\n"
        "python3-102 [001] sys_exit_group(error_code: 0x1)\n"
        "student-103 [000] signal_generate: sig=9 errno=0 code=1 comm=secret\n")
    vmstat = tmp_path / "vmstat"
    vmstat.write_text("oom_kill 2\n")
    kernel = b"segfault in node secret\nOut of memory: Killed process 104 secret\n"
    paths = {"/sys/kernel/tracing": trace, "/proc/vmstat": vmstat}
    raw = trial.REPORT.split("<<'GUESTDIAG'\n", 1)[1].split("\nGUESTDIAG", 1)[0]
    # Substitute only the data providers. Never read a host kernel or change a host trace setting.
    code = raw.replace("from pathlib import Path", "").replace("import subprocess", "")
    fake = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(stdout=kernel))
    exec(code, {"Path": paths.__getitem__, "subprocess": fake})
    prefix = "QA kernel summary "
    out = capsys.readouterr().out
    assert out.startswith(prefix) and "secret" not in out
    assert json.loads(out[len(prefix):]) == {
        "web_signal_11": 1, "python_exit_1": 1, "oom_kill": 2,
        "kernel_web_segfault": 1, "kernel_other_oom": 1,
    }


def test_original_cpu_witness_is_not_interchangeable(simulated, monkeypatch):
    home, listing, row, boot = simulated
    monkeypatch.setitem(trial.transport.PINS, "standard", sha256(listing).hexdigest())
    with boot():
        with pytest.raises(ValueError):
            trial.collect(home, listing, "standard")
        log = home / "guest.log"
        log.write_text(log.read_text().replace(previous.SERIAL, trial.MARK))
        files = trial.collect(home, listing, "standard")
        report = json.loads(files["verified.json"])
        assert report["cpu_model"] == "Nehalem-v1" and report["vcpu"] == 2
        assert report["tcg_thread"] == "multi" and report["x86_64_v2_verified"] is True
        assert report["init_sha256"] == sha256(trial.init()).hexdigest()
        assert report["assembler_sha256"] == sha256(trial.assemble()).hexdigest()
        assert report["native_hardware"] is False and report["production_approved"] is False
        for name, data in files.items():
            (home / name).write_bytes(data)
        trial.transport.confirm(home, listing, "standard")


def test_retry_verdict_kept_for_this_profile(simulated, monkeypatch):
    home, listing, row, boot = simulated
    monkeypatch.setitem(trial.transport.PINS, "standard", sha256(listing).hexdigest())
    with boot():
        log = home / "guest.log"
        trace = ("Service failure restored StartupFailure\nQA observed stopped\n"
                 "QA retry restored stopped ports-free\nQA started restored")
        lines = log.read_text().replace(previous.SERIAL, trial.MARK)
        log.write_text(lines.replace("QA started restored", trace))
        files = trial.collect(home, listing, "standard")
        meta = json.loads(files["verified.json"])
        assert meta["completed"] and meta["restored_start_retried"] and not meta["ok"]
        for name, data in files.items():
            (home / name).write_bytes(data)
        with pytest.raises(trial.base.RestoredStartRetried):
            trial.transport.confirm(home, listing, "standard")
