"""Exercise the .61 TCG driver and receipt verifier. No guest is ever started."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from test_x86_fixtures import report_disk

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("POSIX VM host", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import account_x86 as trial
finally:
    sys.path[:] = saved


def test_final_is_exclusive_to_61_and_never_an_update():
    assert trial.suite(59)[1] == trial.REFRESH_INPUTS
    assert set(trial.suite(59)[1]) == {"install", "update"}
    assert set(trial.suite(61)[1]) == {"final"}
    for mode, number in (("install", 61), ("update", 61), ("final", 59), ("final", 60)):
        with pytest.raises(ValueError):
            trial.guest(mode, number)
        with pytest.raises(ValueError):
            trial.expected("standard", mode, number)
    shell = trial.guest("final", 61)
    subprocess.run(["bash", "-n"], input=shell, check=True)
    assert b"check_ubuntu_ide_release.py" in shell and b"R10.49.61" in shell
    assert b"linux/amd64" in shell and b"== x86_64" in shell and b"arm64" not in shell
    assert shell.count(b"AG_QA_X86_TCG") == 1
    assert b'AG_QA_X86_TCG=1 checks/bin/python -IB "$exercise" install --media' in shell


def test_final_media_matches_reviewed_guest_and_unmodified_server():
    kits = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not kits:
        pytest.skip("Requires reviewed .61 media")
    listing = trial.manifest(Path(kits).resolve(strict=True), "final", release=61)
    pins = trial.base._sums(listing)
    assert sha256(listing).hexdigest() == trial.FINAL_INPUTS["final"] != trial.first.FINAL_INPUT
    assert pins["amd64.zip"] == trial.x86.FIELD_ARCHIVE and pins["deps.zip"] == trial.x86.FIELD_DEPS
    release = trial.suite(61)[0].current
    server = "Autograde-Server-" + release.VERSION
    media = {"media/Autograde-Continuity.pyz": trial.first.FINAL_TOOL}
    for edition in ("standard", "google"):
        name = f"{server}-{edition}-ubuntu-amd64.zip"
        media[f"media/{server}/{name}"] = release.DELIVERIES[name]
    assert {k: v for k, v in pins.items() if k.startswith("media/")} == media
    assert "tests/isolated/final_guest.py" in pins


def test_tcg_waits_only_in_guest_harness_and_unreviewed_adapters_refused():
    source = dict(trial.accounts.qa_sources(61, arm64=True, mode="install"))
    install = "tests/isolated/ide_vm_install.py"
    helper = "tests/isolated/final_guest.py"
    raw = (ROOT / "tests/isolated/check_mac_final_backup.py").read_bytes()
    source[install], source[helper] = trial.shared.derive(source[install], raw)
    adapted = {k: trial.adapt(k, v) for k, v in source.items()}
    changed = {k for k in source if source[k] != adapted[k]}
    assert changed == {"tests/isolated/" + name + ".py" for name in (
        "check_ubuntu_ide_release", "ide_vm_install", "ide_vm_update", "ide_update_payload")}
    for path in changed:
        with pytest.raises(ValueError):
            trial.adapt(path, source[path] + b"\n")
    assert b"target == 'ubuntu-amd64' and upgrade.tcg_guest()" in adapted[install]
    assert b"args.mode == 'install' and account.upgrade.tcg_guest()" in adapted["tests/isolated/check_ubuntu_ide_release.py"]
    assert b"timeout=qa_timeout(60)" in adapted["tests/isolated/ide_update_payload.py"]
    assert b"timeout=field.account.upgrade.qa_timeout(20)" in adapted["tests/isolated/ide_vm_update.py"]
    assert b"timeout=qa_timeout(750)" in adapted[helper] and b"detached.restore(" in adapted[install]


def _record(edition):
    # The original ARM64 reports supply the test payload, independent of expected().
    path = ROOT / f"docs/testing/assets/ubuntu-dr71/{edition}.json"
    data = json.loads(path.read_bytes())
    pin = trial.x86.GRADER
    name = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
    data.update(target="ubuntu-amd64", tcg=True,
                grader=f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}",
                kit_sha256=trial.base._compact(trial.suite(61)[0].current)[name])
    return data


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    """Mock the expensive boot only. Exercise real archive preparation, collection and cleanup."""
    base = tmp_path.resolve()
    builder, home, media = (base / name for name in ("builder", "home", "media"))
    builder.mkdir(mode=0o700)
    media.mkdir(mode=0o700)
    inputs = {"amd64.zip": b"test guest"}
    listing = trial.run.sums({name: sha256(raw).hexdigest() for name, raw in inputs.items()})
    monkeypatch.setitem(trial.FINAL_INPUTS, "final", sha256(listing).hexdigest())
    monkeypatch.setattr(trial, "inventory", lambda *_: inputs.items())
    # Only emulate CLI prerequisites inside account_x86. Do not change the actual interpreter.
    monkeypatch.setattr(trial, "sys", SimpleNamespace(version_info=(3, 12), platform="darwin",
                        flags=SimpleNamespace(isolated=True, no_site=True), dont_write_bytecode=True))
    monkeypatch.setattr(trial, "os", SimpleNamespace(**(vars(os) | {"getuid": lambda: 501, "geteuid": lambda: 501})))
    argv = ["final", str(builder), str(home), "--media", str(media), "--release", "61"]
    actions = SimpleNamespace(rows={ed: _record(ed) for ed in ("standard", "google")}, booted=0,
                              argv=argv, builder=builder, on_boot=lambda: None,
                              run=lambda: trial.main([*argv, "--node", str(base / "unused")]),
                              verify=lambda: trial.main([*argv, "--verify"]), home=home, inputs=inputs)
    with ExitStack() as stack:
        def boot(work, dest, node):
            actions.booted += 1
            assert work == builder and dest == home and actions.booted == 1
            actions.on_boot()
            lines = ["QEMU emulator version 8.2.2", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"',
                     "Linux 6.8.0-163-generic x86_64", "amd64.zip: OK", "v26.15.1",
                     "Python 3.12.3", "Docker version 29.1.3", trial.ARCH_CHECK]
            payloads = []
            for ed, row in actions.rows.items():
                payload = json.dumps(row).encode()
                payloads.append(payload)
                lines.extend(["START " + ed, sha256(payload).hexdigest() + f"  {ed}.json", "CLEAN " + ed])
            lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine",
                          "[ 2450.00] reboot: Power down"])
            (home / "guest.log").write_bytes(("\r\n".join(lines) + "\r\n").encode())
            stack.enter_context(report_disk(home, payloads))

        monkeypatch.setattr(trial.run, "boot_x86", boot)
        yield actions


def test_successful_revalidation_removes_only_input_and_recheck_is_read_only(simulated):
    simulated.run()
    home = simulated.home
    assert not (home / "input.tar").exists()
    summary = json.loads((home / "verified.json").read_bytes())
    assert summary["mode"] == "final" and summary["release"] == "R10.49.61"
    assert summary["tcg"] is summary["synthetic"] is summary["virtual_machine"] is True
    assert summary["native_hardware"] is summary["external_google_account_tested"] is False
    assert summary["production_approved"] is summary["browser_tested"] is False
    assert summary["receipts"] == {p: sha256((home / p).read_bytes()).hexdigest()
                                   for p in ("standard.json", "google.json")}
    before = {p: p.stat().st_mtime_ns for p in home.iterdir()}
    simulated.verify()
    assert simulated.booted == 1 and before == {p: p.stat().st_mtime_ns for p in home.iterdir()}
    (home / "verified.json").write_text(json.dumps(dict(summary, native_hardware=True)))
    with pytest.raises(ValueError, match="verified.json differs"):
        simulated.verify()
    assert json.loads((home / "verified.json").read_bytes())["native_hardware"] is True


@pytest.mark.parametrize("denial", trial.first.FINAL_DENIALS)
def test_each_denial_is_mandatory_despite_matching_log_digest(simulated, denial):
    simulated.rows["google"]["detached"]["rejected"].remove(denial)
    with pytest.raises(ValueError, match="google.json"):
        simulated.run()
    assert (simulated.home / "input.tar").is_file() and not (simulated.home / "verified.json").exists()


@pytest.mark.parametrize("path,value", [
    ("native_hardware", True), ("tcg", 1), ("production_approved", True), ("student_latest_and_previous_best", [100, 60]),
    ("detached.original_unreadable_during_recovery", False), ("detached.latest_data_compared", True),
    ("detached.access_review_required", False), ("detached.synthetic_confirmation", False),
    ("detached.tool_sha256", "a" * 64), ("detached.seal_counts.official.receipts", True),
])
def test_false_claims_are_rejected_with_matching_guest_log(simulated, path, value):
    parent = simulated.rows["standard"]
    keys = path.split(".")
    for key in keys[:-1]:
        parent = parent[key]
    parent[keys[-1]] = value
    with pytest.raises(ValueError, match="standard.json"):
        simulated.run()


def test_altered_staging_input_detected_before_boot(simulated):
    simulated.inputs["amd64.zip"] = b"changed"
    with pytest.raises(ValueError, match="reviewed x86"):
        simulated.run()
    assert simulated.booted == 0


def test_forced_timeout_preserves_archive_and_cannot_pass_as_verified(simulated, monkeypatch):
    def timeout(*_):
        raise subprocess.TimeoutExpired("synthetic", 1)

    monkeypatch.setattr(trial.run, "boot_x86", timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        simulated.run()
    assert (simulated.home / "input.tar").is_file()
    assert not (simulated.home / "verified.json").exists()
    with pytest.raises(FileNotFoundError):
        simulated.verify()


@pytest.mark.parametrize("changed", ["input.tar", "report.raw", "verified.json"])
def test_changes_before_second_read_abort_cleanup(simulated, monkeypatch, changed):
    collect = trial.collect
    calls = []

    def replace(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            path = simulated.home / changed
            path.write_bytes(b"replacement")
        return collect(*args, **kwargs)

    monkeypatch.setattr(trial, "collect", replace)
    with pytest.raises(ValueError):
        simulated.run()
    assert len(calls) == 2 and (simulated.home / "input.tar").is_file()
    assert (simulated.home / changed).read_bytes() == b"replacement"


@pytest.fixture
def fresh(simulated, monkeypatch):
    """Give the existing synthetic guest its own disposable pair of image markers."""
    simulated.builder.rmdir()  # Only the empty fixture directory, before the CLI sees it.
    node = simulated.home.with_name("node.tar.gz")
    node.write_bytes(b"synthetic runtime")
    monkeypatch.setitem(trial.run.x86_host.NODE, "amd64", sha256(node.read_bytes()).hexdigest())
    markers = {"token": "a" * 32, "arm64": "sha256:" + "b" * 64, "amd64": "sha256:" + "c" * 64}
    simulated.markers, simulated.calls, simulated.node = markers, [], node
    simulated.reappeared = None
    simulated.fresh = lambda: trial.main([*simulated.argv, "--node", str(node), "--fresh-builder"])

    def setup(work):
        assert work == simulated.builder and not simulated.booted
        simulated.calls.append("setup")
        work.mkdir(mode=0o700)
        for name, value in markers.items():
            (work / name).write_text(value)

    def cleanup(work):
        assert work == simulated.builder and simulated.booted == 1
        assert all((simulated.home / name).is_file() for name in ("verified.json", "standard.json", "google.json"))
        simulated.calls.append("cleanup")
        for cpu in ("arm64", "amd64"):
            assert (work / cpu).read_text() == markers[cpu]
            (work / cpu).unlink()
        if simulated.reappeared:
            (work / simulated.reappeared).write_text("sha256:" + "d" * 64)

    monkeypatch.setattr(trial.run.x86_host, "setup", setup)
    monkeypatch.setattr(trial.run.x86_host, "cleanup", cleanup)
    return simulated


def test_new_builder_retires_only_owned_images_after_success_and_verify_needs_no_builder(fresh):
    fresh.fresh()
    assert not (fresh.home / "input.tar").exists()
    assert {p.name: p.read_text() for p in fresh.builder.iterdir()} == {"token": fresh.markers["token"]}
    fresh.verify()
    assert fresh.calls == ["setup", "cleanup"] and fresh.booted == 1


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_reappearing_marker_is_preserved_and_blocks_success(fresh, cpu):
    fresh.reappeared = cpu
    with pytest.raises(ValueError, match="incomplete builder cleanup"):
        fresh.fresh()
    assert fresh.calls == ["setup", "cleanup"]
    assert (fresh.builder / cpu).read_text() == "sha256:" + "d" * 64


@pytest.mark.parametrize("mode", ["verify", "check-inputs", "install", "update"])
def test_fresh_builder_requires_node_and_final_61(fresh, mode):
    args = list(fresh.argv)
    if mode in ("install", "update"):
        args[0], args[-1] = mode, "59"
        args.extend(("--node", str(fresh.node)))
    else:
        if mode == "check-inputs":
            del args[1:3]
        args.append("--" + mode)
    with pytest.raises(SystemExit) as exit_info:
        trial.main([*args, "--fresh-builder"])
    assert exit_info.value.code == 2 and not fresh.calls and not fresh.booted


@pytest.mark.parametrize("case", ["builder", "home", "node", "media"])
def test_stale_paths_or_unreviewed_inputs_never_create_images(fresh, case):
    if case in ("builder", "home"):
        directory = getattr(fresh, case)
        directory.mkdir(mode=0o700)
        (directory / "keep").write_bytes(b"existing")
    elif case == "node":
        fresh.node.write_bytes(b"changed")
    else:
        fresh.inputs["amd64.zip"] = b"changed"
    with pytest.raises(ValueError, match="new, separate|Node|reviewed x86"):
        fresh.fresh()
    assert not fresh.calls and not fresh.booted
    for name in ("builder", "home"):
        path = getattr(fresh, name)
        if case == name:
            assert (path / "keep").read_bytes() == b"existing"
        else:
            assert not path.exists()


@pytest.mark.parametrize("failure", ["duplicate", "timeout", "receipt"])
def test_fresh_builder_failure_preserves_diagnostics_and_both_images(fresh, failure):
    def timeout():
        raise subprocess.TimeoutExpired("synthetic", 1)

    if failure == "duplicate":
        fresh.markers["amd64"] = fresh.markers["arm64"]
    elif failure == "timeout":
        fresh.on_boot = timeout
    else:
        fresh.rows["google"]["detached"]["rejected"].pop()
    with pytest.raises(subprocess.TimeoutExpired if failure == "timeout" else ValueError):
        fresh.fresh()
    assert fresh.calls == ["setup"] and fresh.booted == int(failure != "duplicate")
    assert (fresh.home / "input.tar").exists() == bool(fresh.booted)
    assert {p.name: p.read_text() for p in fresh.builder.iterdir()} == fresh.markers


@pytest.mark.parametrize("case", ["token", "image", "replacement", "directory"])
def test_stale_builder_identity_aborts_cleanup_even_with_good_receipts(fresh, case):
    def change():
        work = fresh.builder
        if case == "token":
            (work / "token").write_text("e" * 32)
        elif case == "image":
            (work / "arm64").write_text("sha256:" + "f" * 64)
        elif case == "replacement":
            (work / "amd64").rename(work / "previous")
            (work / "amd64").write_text(fresh.markers["amd64"])
        else:
            old = work.rename(work.with_name("old"))
            work.mkdir(mode=0o700)
            for name in fresh.markers:
                (old / name).rename(work / name)

    fresh.on_boot = change
    with pytest.raises(ValueError, match="Builder changed"):
        fresh.fresh()
    assert fresh.calls == ["setup"] and (fresh.home / "input.tar").is_file()
    assert all((fresh.builder / name).is_file() for name in fresh.markers)
