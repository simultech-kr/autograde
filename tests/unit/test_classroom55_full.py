"""Offline Classroom install QA. All engine and guest operations are simulated."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX VM runner", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("classroom55_full", ROOT / "tests/isolated/classroom_vm/practice/classroom55_full.py")
app = module_from_spec(SPEC)
SPEC.loader.exec_module(app)
vm, grader = app.vm, app.grader


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def args(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for path in ("base", "kits", "field"):
        (root / path).mkdir(mode=0o700)
    (root / "base/path").write_text("fake")
    cache = BytesIO()
    with ZipFile(cache, "w") as dependencies:
        for n in range(25):
            dependencies.writestr(f"wheels/fake{n}.whl", str(n))
        dependencies.writestr("npm/server.tgz", "do not use")
    name = vm.station.FIELD
    directory = root / "field" / name
    directory.mkdir()
    archive = directory / (name + ".zip")
    with ZipFile(archive, "w") as field:
        field.writestr(name + "/offline/google/ubuntu-arm64.zip", cache.getvalue())
        field.writestr(name + "/arm64/grader.pyz", "not included")
    # Pin just the synthetic fixture. The source manifest is independently checked below.
    monkeypatch.setattr(vm.station, "FIELD_PIN", digest(archive.read_bytes()))
    sources = app.qa_files()
    monkeypatch.setattr(app, "qa_files", lambda: sources)
    monkeypatch.setitem(vm.station.QA_DEPS, "arm64", digest(cache.getvalue()))
    pins = {}
    for ed in vm.EDITION:
        (root / "kits" / grader.kit(ed)).write_bytes(ed.encode())
        pins["media55/" + grader.kit(ed)] = digest(ed.encode())
    monkeypatch.setattr(grader, "input_pins", lambda *args: pins)
    return SimpleNamespace(work=root / "base", output=root / "result", kits=root / "kits", media=root / "field",
                           sha256=digest(b"test"), verify=False)


def test_only_the_two_classroom_kits_reviewed_qa_and_wheels_enter_vm(args):
    script = app.trial_bytes()
    subprocess.run(["bash", "-n"], input=script, check=True)
    assert script.startswith(grader.trial_bytes().removesuffix(b"echo FINISHED\n"))
    assert script.count(b"echo FINISHED") == 1
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        listing = app.manifest(args, tar)
    assert listing == app.manifest(args)
    stream.seek(0)
    with tarfile.open(fileobj=stream) as tar:
        names = tar.getnames()
        assert [n for n in names if n.endswith(".zip")] == ["media55/" + grader.kit(ed) for ed in vm.EDITION]
        assert len([n for n in names if n.endswith(".whl")]) == 25
        assert not any(n.startswith(("media/", "npm/")) or n.endswith((".tgz", ".pyz")) for n in names)
        assert tar.extractfile("SHA256SUMS").read() == listing
        assert tar.extractfile("fast_update_trial").read() == script
        assert all(digest(tar.extractfile(n).read()) == h for n, h in app.base._sums(listing).items())


@pytest.mark.parametrize("wrong", ["field", "wheels", "kit"])
def test_changed_input_prevents_boot(args, monkeypatch, wrong):
    if wrong == "field":
        monkeypatch.setattr(vm.station, "FIELD_PIN", digest(b"wrong"))
    elif wrong == "wheels":
        monkeypatch.setitem(vm.station.QA_DEPS, "arm64", digest(b"wrong"))
    else:
        (args.kits / grader.kit("standard")).write_bytes(b"changed")
    monkeypatch.setattr(vm, "boot_arm", lambda *_: pytest.fail("unexpected boot"))
    with pytest.raises(ValueError):
        app.execute(args)


def test_unreviewed_qa_sources_are_rejected(monkeypatch):
    monkeypatch.setattr(app.accounts, "SCRIPTS", app.accounts.SCRIPTS[:-1])
    with pytest.raises(ValueError, match="Unreviewed"):
        app.qa_files()


@pytest.mark.parametrize("edition", vm.EDITION)
def test_guest_passes_only_server_directory_to_original_installer(tmp_path, monkeypatch, edition):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "grader.json").write_text(json.dumps({"runner_image": grader.RUNNER}))
    before = sys.path[:]
    server = tmp_path / edition / "server"

    def exercise():
        selected = mock.inputs(tmp_path / edition, tmp_path, 55, edition, "ubuntu-arm64")
        assert selected.kits == server and selected.edition == edition and selected.page is None
        assert selected.tool == server / "Autograde-Setup.pyz" and selected.sha256 == app.release.SETUP_PIN
        assert selected.operations == server / "Autograde-Operate.pyz"
        assert selected.operations_sha256 == app.release.OPERATIONS_PIN
        with pytest.raises(AssertionError):
            mock.inputs(tmp_path / edition, tmp_path, 55, edition, "ubuntu-amd64")
        return 0

    mock = SimpleNamespace(main=exercise, current=app.release, inputs=None,
                           install=SimpleNamespace(grader_for=lambda _: grader.RUNNER))
    monkeypatch.setitem(sys.modules, "check_account_release", mock)
    script = app.trial_bytes().rsplit(b"<<'PY'\n", 1)[1].split(b"\nPY\n", 1)[0]
    try:
        with pytest.raises(SystemExit) as error:
            exec(script, {})
        assert error.value.code == 0 and mock.inputs is None
    finally:
        sys.path[:] = before


def simulate(home, bad=None):
    pins = app.base._sums((home / "staged.sha256").read_bytes())
    disk = bytearray(vm.DISK_SIZE)
    disk[:10] = b"1800000000"
    lines = ["VZ OK", "Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04 LTS"']
    lines.extend(path + ": OK" for path in pins)
    lines.extend(["Python 3.12.4", "CLASSROOM55 OFFLINE linux/arm64 EMPTY"])
    lines.extend("CLASSROOM55 " + " ".join(row) for row in grader.PLAN)

    def save(name, offset, obj):
        raw = json.dumps(obj).encode()
        disk[offset:offset + len(raw)] = raw
        lines.append(digest(raw) + "  " + name)

    save("grader.json", vm.SLOT, dict(steps=grader.PLAN, initial_images=int(bad == "warm"), image_set_unchanged=True,
         runner_image=grader.RUNNER, image_id="sha256:" + digest(b"image"), final_containers=0, staging_removed=True))
    lines.append("v26.15.1")
    for i, ed in enumerate(vm.EDITION, 1):
        lines.append("START " + ed)
        trial = json.loads((ROOT / f"docs/testing/assets/portal55/ubuntu-install/{ed}.json").read_bytes())
        if i == 2:
            if bad == "restore":
                trial["restored"] = False
            elif bad == "score":
                trial["portal_and_api_history"][-1] = 100
            elif bad == "best":
                trial["previous_best"] = 60
            elif bad == "kit":
                trial["kit_sha256"] = digest(b"other")
            elif bad == "approved":
                trial["production_approved"] = True
            elif bad == "identity":
                trial["account_checks"]["faculty_history_denied"] = 200
        save(ed + ".json", i << 20, trial)
        if bad != "cleanup":
            lines.append("CLEAN " + ed)
    lines += ["FINISHED", "[VM] trial result 0", "1" if bad == "container" else "0", "[VM] complete",
              "[VM] stopping engine", "HALT" if bad == "stop" else "STOP"]
    if bad == "padding":
        disk[vm.SLOT - 1] = 1
    (home / "guest.log").write_text("\r\n".join(lines))
    (home / "report.raw").write_bytes(disk)


def test_paired_results_rechecked_without_boot_or_docker(args, monkeypatch):
    def boot(work, home):
        for name in vm.ASSETS:
            (home / name).write_text("clone")
        simulate(home)

    monkeypatch.setattr(vm, "boot_arm", boot)
    app.execute(args)
    assert {p.name for p in args.output.iterdir()} == {
        "guest.log", "report.raw", "staged.sha256", "grader.json", "standard.json", "google.json", "verified.json"}
    result = json.loads((args.output / "verified.json").read_bytes())
    assert result["ok"] and result["clean_vm_stop"] and not result["production_approved"]
    assert not result["external_google_account_tested"]
    monkeypatch.setattr(vm, "boot_arm", lambda *_: pytest.fail("unexpected boot"))
    args.verify, args.work = True, None
    app.execute(args)
    (args.output / "google.json").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed"):
        app.execute(args)


@pytest.mark.parametrize("bad", ["warm", "restore", "score", "best", "kit", "identity", "approved", "cleanup",
                                 "container", "stop", "padding"])
def test_partial_or_different_receipts_never_pass(args, bad):
    args.output.mkdir(mode=0o700)
    listing = app.manifest(args)
    (args.output / "staged.sha256").write_bytes(listing)
    simulate(args.output, bad)
    with pytest.raises(ValueError):
        app.collect(args.output, listing, args.sha256)
