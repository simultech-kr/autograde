"""Check the exact recovery pair without booting guests or installing a service."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

pytest.importorskip("fcntl", reason="POSIX offline delivery")
from scripts import build_first_class_recovery as kit


@pytest.fixture(scope="module")
def binaries():
    return kit.tools()


def test_two_deterministic_isolated_apps_with_only_the_reviewed_release(binaries):
    profile = kit.resolve(kit.FIRST_CLASS)
    assert set(binaries) == {kit.NAME, kit.SETUP}
    assert binaries == kit.tools()
    for name, data in binaries.items():
        with ZipFile(BytesIO(data)) as z:
            assert len(z.namelist()) == len(set(z.namelist()))
            for path in z.namelist():
                assert path.endswith(".py") and not path.startswith("/") and ".." not in Path(path).parts
                compile(z.read(path), path, "exec", dont_inherit=True)
            main = z.read("__main__.py").decode()
            assert kit.FIRST_CLASS in main and kit.BOARD not in main
            if name == kit.SETUP:
                config = z.read("scripts/portal_installer/offline_inputs.py").decode()
                assert all(pin in main for pin in profile.manifests.values())
                assert all(pin in config for pin in (*profile.archives.values(), *profile.servers.values()))
                assert b"for_restore=True" in z.read("scripts/portal_installer/restore_setup.py")
            else:
                assert z.read("transfer_review.py") == (kit.ROOT / "scripts/portal_installer/transfer_review.py").read_bytes()
                for program in ("portal_boot.py", "reboot_check.py"):
                    rows = re.findall(r'^\s*"([0-9a-f]{64})": \("([0-9a-f]{12})", "(standard|google)"\),$',
                                      z.read(program).decode(), re.M)
                    assert sorted(rows) == sorted((pin, profile.release, key) for key, pin in profile.manifests.items())


@pytest.mark.parametrize("tool,flag", [(kit.SETUP, "--source-report"), (kit.NAME, "--confirm-changes-reviewed")])
def test_packed_commands_work_without_the_checkout(tmp_path, binaries, tool, flag):
    app = tmp_path / tool
    app.write_bytes(binaries[tool])
    cli = [sys.executable, "-ISB", app]
    help_result = subprocess.run([*cli, "--help"], cwd=tmp_path, capture_output=True, timeout=10)
    assert not help_result.returncode and flag.encode() in help_result.stdout
    if tool == kit.NAME:
        response = subprocess.run([*cli, "restore", "--archive", "sensitive-path", "--unknown", "private"],
                                  cwd=tmp_path, capture_output=True, timeout=10)
        assert response.returncode == 1 and not response.stderr
        assert not any(word in response.stdout for word in (b"sensitive-path", b"private"))
        answer = json.loads(response.stdout)
        assert answer["error"] == "input" and not answer["production_approved"] and not answer["ok"]
    assert list(tmp_path.iterdir()) == [app]


@pytest.mark.parametrize("kind", ["installer", "operations", "template"])
def test_changed_dependency_stops_assembly(monkeypatch, kind):
    if kind == "installer":
        real = kit.installer.build
        monkeypatch.setattr(kit.installer, "build", lambda **kw: real(**kw) + b"extra")
    elif kind == "operations":
        real = kit.operations.contents
        monkeypatch.setattr(kit.operations, "contents", lambda **kw: dict(real(**kw), extra=b"unapproved"))
    else:
        original = kit._read
        monkeypatch.setattr(kit, "_read", lambda path, size: original(path, size) + b"\n")
    with pytest.raises(ValueError):
        kit.tools()


@pytest.fixture
def media(tmp_path, monkeypatch):
    base = tmp_path.resolve() / "media"
    (base / ("Autograde-Portal-Review-" + kit.FIRST_CLASS)).mkdir(parents=True)

    def reviewed(folder, *, release):
        assert folder == base and release == kit.FIRST_CLASS

    monkeypatch.setattr(kit.operations, "reviewed", reviewed)
    return base


def test_only_public_tools_and_instructions_are_published(media, binaries):
    target = media / "output"
    pin = kit.publish(media, target)
    assert kit.publish(media, target, verify=True) == pin
    assert target.stat().st_mode & 0o777 == 0o700
    assert set(p.name for p in target.iterdir()) == {kit.SETUP, kit.NAME, "README.md", "SHA256SUMS"}
    listing = (target / "SHA256SUMS").read_bytes()
    assert pin == sha256(listing).hexdigest()
    expected = {**binaries, "README.md": kit.GUIDE.read_bytes()}
    assert listing == "".join(f"{sha256(b).hexdigest()}  {n}\n" for n, b in sorted(expected.items())).encode()
    for name, body in expected.items():
        assert (target / name).read_bytes() == body and (target / name).stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        kit.publish(media, target)
    assert kit.publish(media, target, verify=True) == pin


@pytest.mark.parametrize("change", ["extra", "missing", "corrupt", "alias", "hardlink", "replaced-list"])
def test_verification_never_repairs_untrusted_directory(media, change):
    target = media / "output"
    kit.publish(media, target)
    binary = target / kit.SETUP
    if change == "extra":
        (target / "unknown").touch()
    elif change == "missing":
        binary.unlink()
    elif change == "corrupt":
        binary.write_bytes(binary.read_bytes()[:-1] + b"?")
    elif change == "alias":
        original = binary.rename(media / "outside")
        binary.symlink_to(original)
    elif change == "hardlink":
        os.link(binary, media / "other")
    else:
        original = binary.read_bytes()
        binary.write_bytes(b"bad")
        listing = target / "SHA256SUMS"
        listing.write_text(listing.read_text().replace(sha256(original).hexdigest(), sha256(b"bad").hexdigest()))
    before = [(p, p.lstat()) for p in target.iterdir()]
    with pytest.raises((ValueError, OSError)):
        kit.publish(media, target, verify=True)
    assert all(os.path.samestat(p.lstat(), old) and p.lstat().st_mtime_ns == old.st_mtime_ns for p, old in before)


def test_failure_keeps_reviewed_source_and_does_not_publish_partial(media, monkeypatch):
    target = media / "output"
    source = media / ("Autograde-Portal-Review-" + kit.FIRST_CLASS)
    with pytest.raises(ValueError):
        kit.publish(media, source / "new")
    original = kit._write

    def interrupted(path, data):
        if path.name == "README.md":
            raise OSError("staging interrupted")
        original(path, data)

    monkeypatch.setattr(kit, "_write", interrupted)
    with pytest.raises(OSError):
        kit.publish(media, target)
    assert list(media.iterdir()) == [source] and not list(source.iterdir())


def test_documented_recovery_sequence_is_parseable_and_keeps_approval_separate():
    manual = kit.GUIDE.read_text()
    blocks = re.findall(r"```bash\n(.+?)```", manual, re.S)
    for command in blocks:
        subprocess.run(["bash", "-n"], check=True, text=True, input=command, timeout=5)
    shell = "\n".join(blocks)
    steps = (" backup ", " source ", " reserve ", " prepare ", " register-grader ", " preflight ",
             "check_autograde_replacement inspect", "check_autograde_replacement install",
             "check_autograde_recovery rehearse", "check_autograde_recovery restore",
             "--confirm-access-review", "--confirm-changes-reviewed", "check_autograde_recovery verify")
    assert [shell.index(step) for step in steps] == sorted(shell.index(step) for step in steps)
    assert shell.count("--confirm-changes-reviewed") == 1 and "--restored-sha256" in shell
    assert "init-admin" not in shell and "--compare-data-root" not in shell
    assert "Autograde-Install.pyz install" not in shell and "](" not in manual
