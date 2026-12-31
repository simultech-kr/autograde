"""Offline guest disk tests. No VM, Docker daemon or real student data needed."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile

import pytest

from test_x86_fixtures import checked_artifact

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Ubuntu trial disk generation uses POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import x86_inputs as guest
finally:
    sys.path.pop(0)


def _zip(**entries):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return stream.getvalue()


@pytest.mark.parametrize("edition", [None, "standard", "google"])
def test_guest_only_uses_reviewed_x86_setup_and_slot_order(edition):
    raw = guest.guest(edition)
    subprocess.run(["bash", "-n"], input=raw, check=True)
    text = raw.decode()
    assert "arm64" not in text and "aarch64" not in text and "portal-pair" not in text
    assert "== x86_64" in text and "ubuntu-amd64.zip" in text and "AG_QA_X86_TCG=1" in text
    assert "offset=1" in text and 'seek="$offset"' in text and "offset=2" in text
    # Check only the edition guard. Do not start a guest or invoke the setup tools.
    loop = text[text.index("    editions="):text.index('        echo "START')] + 'echo "$edition"; done\n'
    for setting in ("", "standard", "google", "standard google", "*", "other", "standard standard"):
        proc = subprocess.run(["bash", "-c", loop], capture_output=True, text=True, env={"AG_VM_EDITIONS": setting})
        if setting in ("*", "other", "standard standard"):
            assert proc.returncode == 2 and not proc.stdout
        else:
            assert proc.returncode == 0 and proc.stdout.splitlines() == (setting or edition or "standard google").split()


@pytest.mark.parametrize("edition", ["", "*", "student", "google standard", "standard; echo"])
def test_unexpected_default_edition_refused(edition):
    with pytest.raises(ValueError):
        guest.guest(edition)


@pytest.mark.parametrize("target,release", [("ubuntu-amd64", 53), ("amd64", 54), ("macos-arm64", 54)])
def test_cross_architecture_or_legacy_input_never_selected(target, release):
    with pytest.raises(ValueError, match="platform"):
        guest.vm.setup_inputs(None, None, None, None, release=release, target=target)


def test_guest_refuses_ambiguous_template(monkeypatch):
    original = (guest.HERE / "fast_update_trial").read_bytes()
    monkeypatch.setattr(guest, "_read", lambda *_: original.replace(b"aarch64", b"unknown"))
    with pytest.raises(ValueError, match="fixture"):
        guest.guest()


def test_invalid_media_does_not_retain_partial_archive(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media = root / "media"
    server = media / f"Autograde-Server-{guest.release.VERSION}"
    server.mkdir(parents=True)
    name = server / f"{server.name}-standard-ubuntu-amd64.zip"
    name.write_bytes(b"bad")
    target = root / "input.tar"
    with pytest.raises(ValueError, match="server delivery"):
        guest.build(media, target)
    assert list(root.iterdir()) == [media]
    name.unlink()
    alias = root / "alias"
    alias.write_bytes(b"bad")
    name.symlink_to(alias)
    with pytest.raises(ValueError):
        guest.build(media, target)
    assert not target.exists()
    target.write_bytes(b"existing")
    with pytest.raises(ValueError, match="output"):
        guest.build(media, target)
    assert target.read_bytes() == b"existing"
    with pytest.raises(ValueError, match="output"):
        guest.build(media, media / "input.tar")


@pytest.mark.parametrize("bad", ["outer", "arch", "deps", "grader", None])
def test_field_archive_pin_arch_and_grader_checks(tmp_path, monkeypatch, bad):
    media = tmp_path.resolve()
    room = guest.vm.ROOM
    (media / room).mkdir()
    inventory = {"arch": "amd64", "os": "linux", "manifest_sha256": guest.GRADER if bad != "grader" else "bad"}
    grader = _zip(**{"inventory.json": json.dumps(inventory)})
    platform = _zip(**{"grader.pyz": grader})
    deps = b"test-deps"
    field = _zip(**{f"{room}/amd64/{room}-amd64.zip": platform, f"{room}/offline/google/ubuntu-amd64.zip": deps})
    (media / room / f"{room}.zip").write_bytes(field)
    for flag, module, key, raw in (("outer", guest.vm, "FIELD_SHA", field),
                                  ("arch", guest, "FIELD_ARCHIVE", platform), ("deps", guest, "FIELD_DEPS", deps)):
        if bad != flag:
            monkeypatch.setattr(module, key, sha256(raw).hexdigest())
    data = {}
    if bad:
        with pytest.raises(ValueError):
            guest.field_inputs(media, data.__setitem__)
        assert data == {}
    else:
        guest.field_inputs(media, data.__setitem__)
        assert data == {"amd64.zip": platform, "deps.zip": deps}


def test_real_x86_institution_disk_and_qa_inputs(tmp_path):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not all(
        (media / name).is_dir() for name in (guest.vm.ROOM, "Autograde-Server-R10.49.54")
    ):
        pytest.skip("Provide the .46 field and .54 server archives")
    target = tmp_path.resolve() / "input.tar"
    report = guest.build(media, target)
    with checked_artifact(target):
        _verify_real_disk(target, report)
    assert not target.exists()


def _verify_real_disk(target, report):
    assert report["production_approved"] is False and report["target"] == "ubuntu-amd64"
    assert set(report["expected"]) == {"standard", "google"}
    assert target.stat().st_nlink == 1 and target.stat().st_mode & 0o777 == 0o600
    with target.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == report["input_sha256"]
    with tarfile.open(target) as archive:
        assert archive.getnames()[-1] == "SHA256SUMS"
        index = archive.extractfile("SHA256SUMS").read()
        assert sha256(index).hexdigest() == report["staged_sha256"]
        sums = {name: pin for pin, name in (line.split("  ") for line in index.decode("ascii").splitlines())}
        assert len(sums) + 1 == len(archive.getnames()) == report["files"]
        assert set(sums) | {"SHA256SUMS"} == set(archive.getnames())
        assert all(info.isfile() and info.mode == 0o600 for info in archive.getmembers())
        allowed = {f"{prefix}/{name}.py" for prefix, names in guest.QA.items() for name in names}
        assert set(sums) == allowed | {
            "docs/testing/assets/compact54/SHA256SUMS", "kits/SHA256SUMS", "kits/START.html",
            "kits/Autograde-Compact-standard-ubuntu-amd64.zip", "kits/Autograde-Compact-google-ubuntu-amd64.zip",
            "setup.sha256", "operations.sha256", "Autograde-Setup.pyz", "Autograde-Operate.pyz", "amd64.zip",
            "deps.zip", "fast_update_trial",
        }
        for name, pin in sums.items():
            with archive.extractfile(name) as entry:
                assert file_digest(entry, "sha256").hexdigest() == pin
        for edition, row in report["expected"].items():
            assert sums[f"kits/Autograde-Compact-{edition}-ubuntu-amd64.zip"] == row["kit_sha256"]
            assert row["target"] == "ubuntu-amd64" and row["release"] == "R10.49.54"
            assert row["server_sha256"] == guest.release.ARCHIVES[edition]
            assert sums["Autograde-Setup.pyz"] == row["tool_sha256"] == guest.release.SETUP_PIN
            assert sums["Autograde-Operate.pyz"] == row["operations_sha256"] == guest.release.OPERATIONS_PIN
        assert sums["amd64.zip"] == guest.FIELD_ARCHIVE and sums["deps.zip"] == guest.FIELD_DEPS
        assert sums["kits/SHA256SUMS"] == guest.release.SUMS_PIN
