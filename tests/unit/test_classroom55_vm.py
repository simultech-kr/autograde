"""Synthetic grading-kit receipts. No VM boot or Docker calls."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if os.name != "posix":
    pytest.skip("POSIX VM harness", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("classroom55_vm", ROOT / "tests/isolated/classroom_vm/practice/deploy55.py")
run = module_from_spec(SPEC)
SPEC.loader.exec_module(run)
vm = run.vm


def digest(data):
    return sha256(data).hexdigest()


def archive(path, ed, bad=None):
    files = {"START.html": ed.encode(), "classroom/START.html": b"guide", run.GRADER: b"grader",
             "seats/START.html": b"seats", "seats/Autograde-Seats-R10.49.55.pyz": b"tool"}
    for name in (f"Autograde-Compact-{ed}-ubuntu-arm64.zip", "Autograde-Setup.pyz", "Autograde-Operate.pyz",
                 "START.html", "OPERATE.html", "OPERATE.md", "NOTICES.txt", "README.md", "review.json"):
        files["server/" + name] = name.encode()
    if bad == "extra":
        files["../outside"] = b"unexpected"
    if bad == "grader":
        files[run.GRADER] += b"other"

    def sums(prefix):
        return vm.sums({k.removeprefix(prefix): digest(v) for k, v in sorted(files.items()) if k.startswith(prefix)})

    for prefix in ("server/", "seats/"):
        files[prefix + "SHA256SUMS"] = sums(prefix)
    if bad == "nested":
        files["server/SHA256SUMS"] = b"changed"
    spec = dict(target=run.TARGET, edition=ed, release=run.VERSION, grader=run.GRADER, runner_image=run.RUNNER,
                files={k: [len(v), digest(v)] for k, v in sorted(files.items())})
    source = (ROOT / "scripts/classroom55/check.py").read_bytes()
    files["check.py"] = source.replace(b"SPEC = None", b"SPEC = " + repr(spec).encode())
    if bad == "command":
        files["check.py"] += b"# changed"
    files["SHA256SUMS"] = sums("")
    with ZipFile(path, "w") as out:
        for key, data in sorted(files.items()):
            entry = ZipInfo(key)
            entry.external_attr = 0o100600 << 16
            out.writestr(entry, data)


@pytest.fixture
def args(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    work = root / "work"
    work.mkdir(mode=0o700)
    (work / "path").write_text("synthetic")
    kits = root / "kits"
    kits.mkdir()
    index = {}
    compact = {}
    for ed in vm.EDITION:
        name = f"Autograde-Compact-{ed}-ubuntu-arm64.zip"
        compact[name] = digest(name.encode())
        archive(kits / run.kit(ed), ed)
        index[run.kit(ed)] = digest((kits / run.kit(ed)).read_bytes())
        for target in ("ubuntu-amd64", "macos-arm64"):
            index[run.kit(ed, target)] = digest(run.kit(ed, target).encode())
    for name in ("START.html", "manifest.json", "Autograde-Intake-R10.49.55.zip", "Autograde-Portal-Update-R10.49.55.zip"):
        index[name] = digest(name.encode())
    (kits / "SHA256SUMS").write_bytes(vm.sums(index))
    (kits / "private").write_text("never stage")
    monkeypatch.setattr(run.base, "_compact", lambda _: compact)
    monkeypatch.setitem(vm.station.GRADERS, "arm64", digest(b"grader"))
    monkeypatch.setattr(run.release, "SETUP_PIN", digest(b"Autograde-Setup.pyz"))
    monkeypatch.setattr(run.release, "OPERATIONS_PIN", digest(b"Autograde-Operate.pyz"))
    return SimpleNamespace(work=work, kits=kits, output=root / "evidence", verify=False, sha256=digest(vm.sums(index)))


def test_only_two_pinned_arm_kits_and_guest_script_cross_boundary(args):
    script = run.trial_bytes()
    subprocess.run(["bash", "-n"], input=script, check=True)
    assert b"@RUNNER@" not in script and b"@PLAN@" not in script
    assert b"init=/usr/sbin/ag-init" in script and b"DOCKER_HOST" in script
    pins = run.input_pins(args.kits, args.sha256)
    vm.stage(args.output, args.kits, pins, script)
    with tarfile.open(args.output / "input.tar") as payload:
        assert payload.getnames() == ["media55/" + run.kit(e) for e in vm.EDITION] + ["fast_update_trial", "SHA256SUMS"]
        assert payload.extractfile("SHA256SUMS").read() == vm.sums(pins)
        for name in pins:
            assert digest(payload.extractfile(name).read()) == pins[name]
    with pytest.raises(FileExistsError):
        vm.stage(args.output, args.kits, pins, script)


@pytest.mark.parametrize("bad", ["index", "missing", "stale", "extra", "nested", "grader", "command"])
def test_bad_kits_fail_before_staging(args, bad):
    selected = args.kits / run.kit("google")
    path = args.kits / "SHA256SUMS"
    if bad == "index":
        args.sha256 = digest(b"other index")
    elif bad == "stale":
        selected.write_bytes(b"changed")
    elif bad == "missing":
        args.sha256 = None
    else:
        old = digest(selected.read_bytes())
        archive(selected, "google", bad)
        path.write_bytes(path.read_bytes().replace(old.encode(), digest(selected.read_bytes()).encode()))
        args.sha256 = digest(path.read_bytes())
    with pytest.raises(ValueError):
        run.input_pins(args.kits, args.sha256)
    assert not args.output.exists()


IDENTITY = "sha256:" + digest(b"installed image")


def report():
    return dict(steps=[row[:] for row in run.PLAN], initial_images=0, image_id=IDENTITY, runner_image=run.RUNNER,
                image_set_unchanged=True, final_containers=0, staging_removed=True)


@pytest.mark.parametrize("bad", [None, "preloaded", "unexpected-load", "warm-install", "mismatch", "containers", "engine"])
def test_guest_script_calls_exact_commands_against_fake_engine(args, monkeypatch, bad):
    folder = args.kits.parent
    monkeypatch.chdir(folder)
    args.kits.rename(folder / "media55")
    calls = []
    phase = ["verified", "missing", "verified", "missing", "installed", "ready", "ready", "ready", "ready"]

    def fake(command, **options):
        if command[0] == "sha256sum":
            assert options["check"] and command[1:] == ["--quiet", "-c", "SHA256SUMS"]
            return
        if command[0] == "docker":
            if command[1] == "version":
                output = "linux/arm64"
            elif command[1] == "ps":
                output = "leftover" if bad == "containers" and len(calls) == 9 else ""
            elif command[1:3] == ["image", "ls"]:
                output = IDENTITY if (len(calls) >= 5 or bad == "preloaded"
                                     or (len(calls) and bad == "unexpected-load")) else ""
            else:
                assert command[1:] == ["image", "inspect", "--format", "{{.Id}}", run.RUNNER]
                output = "sha256:" + digest(b"other") if bad == "mismatch" and len(calls) > 7 else IDENTITY
            return SimpleNamespace(stdout=output.encode(), returncode=int(bad == "engine" and command[1] == "ps"))
        assert command[0] == run.sys.executable and command[1] == "-ISB" and command[-1] == "--json"
        assert command[2] == options["cwd"] / "check.py"
        edition = options["cwd"].name
        code = phase[len(calls)]
        if bad == "warm-install" and len(calls) == 8:
            code = "installed"
        calls.append([edition, command[-2], code])
        if code == "missing":
            data = dict(ok=False, code=code, message="not retained", production_approved=False)
        else:
            data = dict(ok=True, code=code, production_approved=False, release=run.VERSION,
                        edition=edition, target=run.TARGET, runner_image=run.RUNNER)
        return SimpleNamespace(stdout=json.dumps(data).encode(), returncode=2 if code == "missing" else 0)

    script = run.trial_bytes().split(b"<<'PY'\n", 1)[1].split(b"\nPY\n", 1)[0]
    monkeypatch.setattr(subprocess, "run", fake)
    original_glob = Path.glob
    monkeypatch.setattr(Path, "glob", lambda path, pattern: iter(()) if path == Path("/tmp")
                        and pattern == "ag55-*" else original_glob(path, pattern))
    if bad:
        with pytest.raises(SystemExit, match="CLASSROOM55 FAILED"):
            exec(script, {})
        assert not Path("grader.json").exists()
    else:
        exec(script, {})
        assert calls == run.PLAN
        assert json.loads(Path("grader.json").read_bytes()) == report()


def simulate(home, data):
    pins = run.base._sums((home / "staged.sha256").read_bytes())
    raw = (json.dumps(data, sort_keys=True) + "\n").encode()
    disk = bytearray(vm.DISK_SIZE)
    disk[:10] = b"1800000000"
    disk[vm.SLOT:vm.SLOT + len(raw)] = raw
    (home / "report.raw").write_bytes(disk)
    lines = ["VZ OK", "Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04 LTS"']
    lines.extend(name + ": OK" for name in pins)
    lines += ["Python 3.12.4", "CLASSROOM55 OFFLINE linux/arm64 EMPTY"]
    lines.extend("CLASSROOM55 " + " ".join(row) for row in run.PLAN)
    lines += [digest(raw) + "  grader.json", "FINISHED", "[VM] trial result 0", "0", "[VM] complete",
              "[VM] stopping engine", "STOP"]
    (home / "guest.log").write_text("\n".join(lines) + "\n")


def test_busy_base_is_rejected_before_staging(args, monkeypatch):
    monkeypatch.setattr(vm, "boot_arm", lambda *_: pytest.fail("unexpected VM"))
    with (args.work / "path").open("rb") as active:
        run.fcntl.flock(active, run.fcntl.LOCK_EX | run.fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            run.execute(args)
    assert not args.output.exists()


def test_dry_recheck_does_not_require_work_or_start_any_vm(args, monkeypatch):
    def boot(work, home):
        assert work == args.work and home == args.output
        assert (home / "input.tar").exists()
        for name in vm.ASSETS:
            (home / name).write_text("clone")
        simulate(home, report())

    monkeypatch.setattr(vm, "boot_arm", boot)
    run.execute(args)
    assert {p.name for p in args.output.iterdir()} == {"guest.log", "report.raw", "verified.json", "staged.sha256"}
    receipt = args.output / "verified.json"
    observed = json.loads(receipt.read_bytes())
    assert observed["report"] == report() and observed["clean_vm_stop"] and observed["offline_grader_passed"]
    assert not (observed["production_approved"] or observed["student_submission_tested"] or observed["services_started"])
    args.verify, args.work = True, None
    monkeypatch.setattr(vm, "boot_arm", lambda *_: pytest.fail("unexpected VM"))
    monkeypatch.setattr(vm, "stage", lambda *_: pytest.fail("unexpected stage"))
    run.execute(args)
    receipt.write_bytes(receipt.read_bytes() + b" ")
    with pytest.raises(ValueError):
        run.execute(args)


@pytest.mark.parametrize("bad", ["engine", "halt", "missing_stop", "duplicate", "leftover", "sha", "trial", "warm",
                                 "image", "boot", "data", "staged", "extra", "reordered"])
def test_evidence_omissions_and_changes_are_rejected(args, bad):
    pins = run.input_pins(args.kits, args.sha256)
    home = args.output
    vm.stage(home, args.kits, pins, run.trial_bytes())
    data = report()
    if bad == "warm":
        data["steps"][-1][2] = "installed"
    elif bad == "image":
        data["runner_image"] += "extra"
    elif bad == "extra":
        data["name"] = "unexpected"
    elif bad == "leftover":
        data["final_containers"] = False
    simulate(home, data)
    if bad == "data":
        with (home / "report.raw").open("r+b") as disk:
            disk.seek(-1, 2)
            disk.write(b"x")
    elif bad == "staged":
        (home / "staged.sha256").write_text("changed")
    elif bad in ("engine", "halt", "missing_stop", "duplicate", "trial", "sha", "boot", "reordered"):
        path = home / "guest.log"
        before, after = {"engine": ("0\n[VM] complete", "1\n[VM] complete"), "halt": ("STOP", "HALT error\nSTOP"),
                         "missing_stop": ("STOP", ""), "duplicate": ("FINISHED", "FINISHED\nFINISHED"),
                         "trial": ("trial result 0", "trial result 1"), "sha": ("  grader.json", "  other.json"),
                         "boot": ("aarch64", "x86_64"), "reordered": ("google --check ready", "standard --check ready")}[bad]
        path.write_text(path.read_text().replace(before, after))
    with pytest.raises(ValueError):
        run.collect(home, pins, args.sha256)
