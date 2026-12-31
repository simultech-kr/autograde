"""Synthetic .55 guest evidence only. These tests never boot a VM or contact Docker."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import tarfile
from types import SimpleNamespace

import pytest


if os.name != "posix":
    pytest.skip("The receipt reader requires POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("practice_vm55", ROOT / "tests/isolated/classroom_vm/practice/run55.py")
run = module_from_spec(SPEC)
SPEC.loader.exec_module(run)
vm = run.vm


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def media(tmp_path):
    path = tmp_path.resolve() / "media"
    path.mkdir()
    names = ["START.html", "manifest.json", "components-amd64.json", "components-arm64.json"]
    for cpu in ("arm64", "amd64"):
        names += [f"Autograde-Practice-R10.49.55-{ed}-ubuntu-{cpu}.pyz" for ed in ("standard", "google")]
    for name in names:
        (path / name).write_text(name)
    (path / "private.txt").write_text("not for staging")
    checksums = vm.sums({name: digest(name.encode()) for name in sorted(names)})
    (path / "SHA256SUMS").write_bytes(checksums)
    return path, digest(checksums)


@pytest.mark.parametrize("cpu", run.CPU)
@pytest.mark.parametrize("editions", [run.EDITION, ("standard",), ("google",)])
@pytest.mark.parametrize("full", [True, False])
def test_staged_profiles_are_closed_and_normal_waits_are_kept(media, cpu, editions, full):
    path, pin = media
    script = run.trial_bytes(cpu, editions, full)
    subprocess.run(["bash", "-n"], input=script, check=True)
    assert b"AG_QA_X86_TCG" not in script and b"ag-account-*" in script
    assert b"media54/" not in script and b"R10.49.54" not in script
    assert vm.RELEASE == "R10.49.54" and b"media54/" in vm.trial_bytes(cpu, editions, full)
    selections = run.input_pins(path, pin, cpu, editions, script)
    home = path.parent / "guest"
    vm.stage(home, path, selections, script)
    with tarfile.open(home / "input.tar") as staged:
        files = [f"media55/Autograde-Practice-R10.49.55-{ed}-ubuntu-{cpu}.pyz" for ed in editions]
        assert staged.getnames() == [*files, "fast_update_trial", "SHA256SUMS"]
        assert staged.extractfile("SHA256SUMS").read() == vm.sums(selections)
        for name, expected in selections.items():
            assert digest(staged.extractfile(name).read()) == expected
    with pytest.raises(FileExistsError):
        vm.stage(home, path, selections, script)


@pytest.mark.parametrize("issue", ["missing_pin", "wrong_pin", "legacy", "duplicate", "extra", "content",
                                  "symlink", "hardlink", "cpu", "script", "after_check"])
def test_unknown_or_changed_inputs_do_not_stage(media, issue):
    path, pin = media
    index = path / "SHA256SUMS"
    selected = path / run.filenames("arm64", run.EDITION)[0]
    script = run.trial_bytes("arm64", run.EDITION, True)
    if issue == "missing_pin":
        pin = None
    elif issue == "wrong_pin":
        pin = digest(b"other")
    elif issue in {"legacy", "duplicate", "extra"}:
        data = index.read_bytes()
        if issue == "legacy":
            data = data.replace(b"R10.49.55", b"R10.49.54")
        elif issue == "duplicate":
            data += data.splitlines(keepends=True)[0]
        else:
            data += vm.sums({"extra.pyz": digest(b"other")})
        index.write_bytes(data)
        pin = digest(data)
    elif issue == "content":
        selected.write_bytes(b"changed")
    elif issue == "symlink":
        selected.symlink_to(selected.rename(path / "other.pyz"))
    elif issue == "hardlink":
        os.link(selected, path / "other.pyz")
    elif issue == "cpu":
        script = run.trial_bytes("amd64", run.EDITION, True)
    elif issue == "script":
        script += b"echo other\n"
    elif issue == "after_check":
        pins = run.input_pins(path, pin, "arm64", run.EDITION, script)
        selected.write_bytes(b"changed")
        with pytest.raises(ValueError):
            vm.stage(path.parent / "guest", path, pins, script)
        return
    with pytest.raises(ValueError):
        run.input_pins(path, pin, "arm64", run.EDITION, script)


def guest(media, cpu="arm64", full=True, editions=run.EDITION, corrupt=None):
    """Build a fake report disk and corresponding guest console, including valid hashes for bad data."""
    path, pin = media
    home = path.parent / "evidence"
    home.mkdir(mode=0o700)
    pins = run.input_pins(path, pin, cpu, editions, run.trial_bytes(cpu, editions, full))
    (home / "staged.sha256").write_bytes(vm.sums(pins))
    disk = bytearray(vm.DISK_SIZE)
    disk[:11] = b"1234567890" + (b"\n" if cpu == "amd64" else b"\0")
    lines = ['PRETTY_NAME="Ubuntu 24.04 LTS"', "Linux 6.8 " + ("x86_64" if cpu == "amd64" else "aarch64")]
    lines.extend(k + ": OK" for k in pins)
    lines.extend(["v26.15.1", "Python 3.12.3", "linux/" + cpu, "OFFLINE local-engine " + cpu])
    slot = 0

    def save(name, data):
        nonlocal slot
        slot += 1
        if isinstance(data, dict):
            data = (json.dumps(data) + "\n").encode()
            lines.append(data.decode().rstrip("\n"))
        lines.append(f"{digest(data)}  {name}")
        start = slot * vm.SLOT
        disk[start:start + len(data)] = data

    target = "ubuntu-" + cpu
    common = dict(ok=True, release="R10.49.55", target=target, synthetic=True, message="fixture",
                  production_approved=False, external_google_account_tested=False)
    for ed in editions:
        lines.append("PREFLIGHT " + ed)
        status = dict(common, action="preflight", edition=ed, ready=False, code="needs_grader", rehearsal_passed=False)
        if corrupt == "preflight" and ed == "google":
            status.update(ready=True)
        save(f"preflight-{ed}.json", status)
        lines.append("COLD OK " + ed)
    if full:
        receipts = run.receipts
        for i, ed in enumerate(editions):
            lines.append("START " + ed)
            archive = f"Autograde-Server-R10.49.55-{ed}-{target}.zip"
            status = dict(common, edition=ed, action="rehearse", ready=True, code="passed", scores=[60, 100, 60],
                          previous_best=100, grader_installed=i == 0, rehearsal_passed=True, clean_stops=2,
                          services_started=True, restored=True, archive_sha256=run.release.DELIVERIES[archive])
            # Start with the independent ARM install records. Only x86 kit and image identities differ.
            record = json.loads((ROOT / f"docs/testing/assets/portal55/ubuntu-install/{ed}.json").read_bytes())
            if cpu == "amd64":
                record.update(target=target, grader=vm.station.image_for(cpu),
                              kit_sha256=run.base._compact(run.release)[f"Autograde-Compact-{ed}-{target}.zip"])
            html = receipts.render(record)
            if ed == "google":
                if corrupt == "cookie":
                    record["account_checks"]["starts"][1]["cookie"]["path"] = "/"
                elif corrupt == "permissions":
                    record["account_checks"]["faculty_history_denied"] = 200
                elif corrupt == "history":
                    record["portal_and_api_history"][-1] = 100
                elif corrupt == "extended":
                    record["tcg"] = True
                elif corrupt == "marker":
                    status.update(grader_installed=True)
                elif corrupt == "legacy":
                    status.update(release="R10.49.54")
                elif corrupt == "archive":
                    status.update(archive_sha256=digest(b"other"))
                elif corrupt == "google":
                    status.update(external_google_account_tested=True)
                elif corrupt == "approved":
                    status.update(production_approved=True)
                elif corrupt == "html":
                    html += b" "
            raw = json.dumps(record).encode()
            if corrupt == "duplicate" and ed == "google":
                raw = b'{"ok":true,' + raw[1:]
            save(f"summary-{ed}.json", status)
            save(f"result-{ed}/rehearsal.json", raw)
            save(f"result-{ed}/RESULT.html", html)
            lines.append("CLEAN " + ed)
    lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"])
    lines.extend(["QEMU emulator version test", "reboot: Power down"] if cpu == "amd64" else ["VZ OK", "STOP"])
    (home / "guest.log").write_bytes("\r\n".join(lines).encode())
    (home / "report.raw").write_bytes(disk)
    return home, pins, cpu, editions, full


@pytest.mark.parametrize("cpu", run.CPU)
@pytest.mark.parametrize("editions", [run.EDITION, ("google",)])
@pytest.mark.parametrize("full", [True, False])
def test_paired_cold_start_and_install_results_are_distinct(media, cpu, editions, full):
    result = run.collect(*guest(media, cpu, full, editions))
    assert result["target"] == "ubuntu-" + cpu and result["release"] == "R10.49.55"
    assert result["tcg"] is (cpu == "amd64")
    assert result["rehearsal_passed"] is full
    assert result["native_hardware"] is False
    assert result["production_approved"] is result["external_google_account_tested"] is False
    assert list(result["preflights"]) == list(editions)
    assert list(result["trials"]) == (list(editions) if full else [])
    for i, ed in enumerate(editions):
        assert result["preflights"][ed]["ready"] is result["preflights"][ed]["grader_created"] is False
        if full:
            entry = result["trials"][ed]
            assert entry["grader_installed"] is (i == 0)
            assert "tcg" not in entry["trial"]
            assert entry["trial"]["portal_and_api_history"] == [60, 100, 60]


@pytest.mark.parametrize("issue", ["preflight", "cookie", "permissions", "history", "extended", "marker", "legacy",
                                  "archive", "google", "approved", "html", "duplicate"])
def test_a_consistently_hashed_but_incorrect_second_receipt_fails_the_pair(media, issue):
    args = guest(media, "amd64", corrupt=issue)
    with pytest.raises(ValueError):
        run.collect(*args)


@pytest.mark.parametrize("before,after", [
    (b"STOP", b"HALT"), (b"Python 3.12.3", b"Python 3.13.0"), (b"CLEAN google", b""),
    (b"OFFLINE", b"ONLINE"), (b"trial result 0", b"trial result 1"), (b"\n0\r", b"\n2\r"),
    (b"fixture", b"changed"), (b"result-google/RESULT.html", b"result-standard/RESULT.html")
])
def test_unfinished_or_mismatched_transcripts_fail(media, before, after):
    args = guest(media)
    log = args[0] / "guest.log"
    data = log.read_bytes()
    assert before in data
    log.write_bytes(data.replace(before, after))
    with pytest.raises(ValueError):
        run.collect(*args)


@pytest.mark.parametrize("offset", [0, 11, vm.SLOT, 5 * vm.SLOT, 6 * vm.SLOT, 7 * vm.SLOT, 8 * vm.SLOT, -1])
def test_extra_or_changed_disk_data_fails(media, offset):
    args = guest(media)
    disk = args[0] / "report.raw"
    data = bytearray(disk.read_bytes())
    data[offset] ^= 0x80
    disk.write_bytes(data)
    with pytest.raises(ValueError):
        run.collect(*args)


@pytest.mark.parametrize("marker,after", [
    ("PREFLIGHT google", "preflight-google.json"), ("START standard", "summary-standard.json"),
    ("CLEAN standard", "result-standard/rehearsal.json"),
])
def test_each_digest_must_belong_to_its_own_trial(media, marker, after):
    args = guest(media)
    transcript = args[0] / "guest.log"
    lines = transcript.read_text().splitlines()
    lines.remove(marker)
    lines.insert(1 + next(i for i, line in enumerate(lines) if line.endswith("  " + after)), marker)
    transcript.write_text("\n".join(lines))
    with pytest.raises(ValueError):
        run.collect(*args)


@pytest.fixture
def cli(monkeypatch):
    def blocked(*args):
        pytest.fail("Do not run a VM in unit tests")

    for operation in ("boot_x86", "boot_arm"):
        monkeypatch.setattr(vm, operation, blocked)
    monkeypatch.setattr(run, "sys", SimpleNamespace(platform="linux", version_info=(3, 12), dont_write_bytecode=True,
                                                   flags=SimpleNamespace(isolated=True, no_site=True)))
    monkeypatch.setattr(run, "os", SimpleNamespace(getuid=lambda: 1000, geteuid=lambda: 1000))
    return blocked


@pytest.mark.parametrize("cpu,full", [("arm64", True), ("amd64", True), ("amd64", False)])
def test_verify_only_never_stages_launches_or_writes(media, cpu, full, monkeypatch, cli):
    args = guest(media, cpu, full)
    home = args[0]
    receipt = home / "verified.json"
    receipt.write_text(json.dumps(run.collect(*args), indent=2, sort_keys=True) + "\n")
    monkeypatch.setattr(vm, "stage", cli)
    path, pin = media
    command = [cpu, str(path.parent / "unused"), str(home), "--media", str(path), "--sha256", pin, "--verify"]
    if full:
        command.append("--full")
    snapshot = {p.name: p.read_bytes() for p in home.iterdir()}
    run.main(command)
    assert {p.name: p.read_bytes() for p in home.iterdir()} == snapshot
    with pytest.raises(SystemExit):
        run.main(command + ["--node", "unused"])
    receipt.write_text("{}")
    with pytest.raises(ValueError):
        run.main(command)
    assert receipt.read_text() == "{}"


@pytest.mark.parametrize("cpu", run.CPU)
@pytest.mark.parametrize("corrupt", [None, "html"])
def test_only_verified_pairs_get_a_receipt_and_clean_up_the_guest_copy(media, cpu, corrupt, monkeypatch, cli):
    path, pin = media
    evidence = guest(media, cpu, corrupt=corrupt)[0]
    home = path.parent / "fresh"
    work = path.parent / "unused"
    node = path.parent / "node.tgz"
    command = [cpu, str(work), str(home), "--media", str(path), "--sha256", pin, "--full"]
    assets = vm.ASSETS if cpu == "arm64" else ()

    def fake_guest(prepared, folder, *archives):
        assert (prepared, folder) == (work, home)
        assert archives == ((node,) if cpu == "amd64" else ())
        assert (folder / "staged.sha256").read_bytes() == (evidence / "staged.sha256").read_bytes()
        for name in assets:
            (folder / name).touch()
        for name in ("report.raw", "guest.log"):
            (evidence / name).rename(folder / name)

    run.sys.platform = "darwin"
    monkeypatch.setattr(vm, "boot_x86" if cpu == "amd64" else "boot_arm", fake_guest)
    if cpu == "amd64":
        with pytest.raises(SystemExit):
            run.main(command)
        command.extend(["--node", str(node)])
    if corrupt:
        with pytest.raises(ValueError, match="Mismatched result view"):
            run.main(command)
        assert not (home / "verified.json").exists()
    else:
        run.main(command)
        assert json.loads((home / "verified.json").read_bytes())["rehearsal_passed"] is True
    for name in ("input.tar", *assets):
        assert (home / name).exists() is bool(corrupt)
    for name in ("staged.sha256", "guest.log", "report.raw"):
        assert (home / name).is_file()


def test_only_public_failure_codes_and_fixed_diagnostics_are_reported(media):
    args = guest(media, "amd64")
    home = args[0]
    transcript = home / "guest.log"
    problem = dict(ok=False, release="R10.49.55", edition="standard", target="ubuntu-amd64", ready=False,
                   synthetic=True, production_approved=False, external_google_account_tested=False,
                   rehearsal_passed=False, code="reinstall_timeout", message="private guest details")
    lines = ['PRETTY_NAME="Ubuntu 24.04 LTS"', "Linux 6.8 x86_64", json.dumps(problem),
             "[VM] trial result 1", "[VM] complete"]
    for code, message in (run.ERRORS | run.GUIDANCE).items():
        lines[2] = json.dumps(dict(problem, code=code))
        transcript.write_text("\r\n".join(lines))
        with pytest.raises(ValueError) as failure:
            run.collect(*args)
        assert str(failure.value) == f"Ubuntu amd64 · standard · 모의 수업 실패 [{code}] · {message}"
        assert "private" not in str(failure.value)
    assert "reinstall_timeout" in run.GUIDANCE and "restore" in run.ERRORS
    for changed in (dict(ready=True), dict(code="private guest details"), dict(extra=True), dict(synthetic=1),
                    dict(target="ubuntu-arm64"), dict(edition="other"), dict(release="R10.49.54")):
        lines[2] = json.dumps(dict(problem, **changed))
        transcript.write_text("\n".join(lines))
        with pytest.raises(ValueError, match="offline guest sequence"):
            run.collect(*args)
    assert not (home / "verified.json").exists()
