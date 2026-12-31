"""Keep internal Mac classroom checks separate from release-signing decisions."""
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_sign as sign
finally:
    sys.path.pop(0)

TEAM = "ABCD012345"
KEY = "A9" * 20


def metadata(name=sign.SETUP):
    return (f"Identifier={sign._identifier(name)}\n"
            "CodeDirectory v=20500 size=1000 flags=0x10000(runtime) hashes=1+2 location=embedded\n"
            f"Authority=Developer ID Application: Test ({TEAM})\n"
            f"TeamIdentifier={TEAM}\nTimestamp=Dec 17, 2026 at 10:00:00\n")


def test_release_accepts_only_expected_node_jit():
    sign._policy(metadata(), b"", sign.SETUP, TEAM)
    sign._policy(metadata(sign.NODE), plistlib.dumps(sign.JIT), sign.NODE, TEAM)
    assert sign._identifier(sign.LAUNCHER) + ".setup" == sign._identifier(sign.SETUP)
    assert sign._identifier("lib/x") != sign._identifier("modules/x")


@pytest.mark.parametrize("replace", ["Identifier=", "Authority=", "Application:", "Timestamp=",
                                     "TeamIdentifier=", "runtime", "flags="])
def test_metadata_must_be_bound_to_team_timestamp_and_hardening(replace):
    with pytest.raises(ValueError):
        sign._policy(metadata().replace(replace, "invalid"), b"", sign.SETUP, TEAM)


@pytest.mark.parametrize("name,entitlements", [
    (sign.NODE, {}), (sign.SETUP, sign.JIT), (sign.NODE, {**sign.JIT, "com.apple.security.get-task-allow": True}),
    (sign.NODE, {"com.apple.security.cs.allow-jit": 1}),
    (sign.LAUNCHER, {"com.apple.security.cs.disable-library-validation": True}),
    ("other!playwright/driver/node", sign.JIT),
])
def test_extra_entitlements_are_rejected(name, entitlements):
    with pytest.raises(ValueError):
        sign._policy(metadata(name), plistlib.dumps(entitlements), name, TEAM)


def test_rehearsal_is_not_a_release():
    with pytest.raises(ValueError):
        sign._policy(metadata().split("Timestamp=")[0] + "Timestamp=none\n", b"", sign.SETUP, TEAM)
    details = metadata() + "Signature=adhoc\n"
    sign._policy(details, b"", sign.SETUP, None)
    with pytest.raises(ValueError):
        sign._policy(details, b"", sign.SETUP, TEAM)
    with pytest.raises(ValueError):
        sign._policy(metadata(), b"", sign.SETUP, None)


@pytest.mark.parametrize("team", ["", None, "ABCD", "0123456789\n", '12345678"Q'])
def test_public_verifier_never_falls_back_to_rehearsal(team):
    with pytest.raises(ValueError, match="Team ID"):
        sign.verify_setup(Path("unused"), team)


def test_only_valid_developer_id_identities_match(monkeypatch):
    def keychain(*args):
        assert args == ("/usr/bin/security", "find-identity", "-v", "-p", "codesigning")
        return SimpleNamespace(stdout=(f'  1) {KEY} "Developer ID Application: Test Org ({TEAM})"\n'
                                       f'  2) {"F"*40} "Apple Development: Test ({TEAM})"\n').encode())
    monkeypatch.setattr(sign, "_run", keychain)
    sign._identity(TEAM, KEY)
    for team, fingerprint in [(TEAM, "-"), (TEAM, "F"*40), (TEAM, None), ("1234567890", KEY)]:
        with pytest.raises(ValueError):
            sign._identity(team, fingerprint)


def test_signing_does_not_inherit_flags(monkeypatch):
    calls = []
    monkeypatch.setattr(sign, "_run", lambda *args: calls.append(args))
    sign._sign("app", sign.SETUP, KEY, "jit")
    sign._sign("node", sign.NODE, KEY, "jit")
    sign._sign("test", sign.LAUNCHER, None, "jit")
    for command in calls:
        assert "--preserve-metadata" not in command and "--deep" not in command
        assert "runtime" in command
    assert "--entitlements" not in calls[0] and "--timestamp" in calls[0]
    assert "--entitlements" in calls[1] and "jit" in calls[1]
    assert "--timestamp=none" in calls[2] and "-" in calls[2]


def test_second_slice_is_not_skipped(monkeypatch, tmp_path):
    calls = []

    def run(*argv):
        calls.append(argv)
        if argv[1] == "--verify":
            assert "--all-architectures" in argv and "--strict" in argv
            assert any("anchor apple generic" in arg and TEAM in arg and ".1.13]" in arg for arg in argv)
        elif argv[1] == "-archs":
            return SimpleNamespace(stdout=b"arm64 x86_64")
        else:
            details = metadata("library")
            if "x86_64" in argv:
                details = details.replace("Timestamp=", "bad=")
            return SimpleNamespace(stdout=b"", stderr=details.encode())
    monkeypatch.setattr(sign, "_run", run)
    with pytest.raises(ValueError, match="Developer ID"):
        sign._verify_code(tmp_path / "library", "library", TEAM)
    assert len(calls) == 4


def test_repack_checks_unchanged_bytes_index_and_bootstrap_mode(monkeypatch, tmp_path):
    payload = tmp_path / "Trial.pyz"
    private = sign.setup.runtime.RUNTIME + "bin/python3.12"
    original = {private: b"python", ".local/static.txt": b"reviewed"}
    monkeypatch.setattr(sign.setup.compat, "audit_payload", lambda *args: {private: "11.0"})
    monkeypatch.setattr(sign.setup.runtime, "verify", lambda index: None)

    def manifest(archive, root, profile):
        assert profile is sign.setup
        index = sign.install.inventory(archive, sha256(archive.read("index.json")).hexdigest())
        sign.install.transfer(archive, index, root)
        return index, {private: "11.0"}

    def repack(test_name, change):
        with ZipFile(payload, "w") as archive:
            for name, data in original.items():
                archive.writestr(name, data)
            index = {name: [sha256(data).hexdigest(), name == private] for name, data in original.items()}
            archive.writestr("index.json", json.dumps(index).encode())
            archive.writestr("__main__.py", b"stub")
        monkeypatch.setattr(sign, "_manifest", manifest)
        monkeypatch.setattr(sign, "_process", lambda root, *args, **kw: (root / change).write_bytes(b"new"))
        return sign._repack(payload, tmp_path / test_name, KEY)

    pin = repack("one", private)
    assert sign.setup.digest(payload) == pin == (tmp_path / "Trial.sha256").read_text()
    with ZipFile(payload) as archive:
        assert (archive.getinfo(private).external_attr >> 16) == 0o600
        new_pin = sha256(archive.read("index.json")).hexdigest()
        assert archive.read("__main__.py") == sign._entry(new_pin)
        index = sign.install.inventory(archive, new_pin)
        assert index[private] == [sha256(b"new").hexdigest(), True]
        sign.install.transfer(archive, index)
    with pytest.raises(ValueError, match="대상 외"):
        repack("two", ".local/static.txt")


@pytest.fixture
def simulated_mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sign.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(sign.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(sign.platform, "mac_ver", lambda: ("15.0",))
    monkeypatch.setattr(sign.sys, "version_info", (3, 12))
    source = tmp_path / "source.pyz"
    source.write_bytes(b"reviewed")
    return source


def test_rehearsal_never_exports_a_zip_or_overwrites_data(simulated_mac, tmp_path):
    for name in ("trial.zip", "existing.json"):
        output = tmp_path / name
        if output.suffix == ".json":
            output.write_bytes(b"original")
        with pytest.raises(ValueError, match="json"):
            sign.build(simulated_mac, "f"*64, output, rehearsal=True)
    assert not (tmp_path / "trial.zip").exists()
    assert (tmp_path / "existing.json").read_bytes() == b"original"


def test_interrupted_release_never_publishes(simulated_mac, monkeypatch, tmp_path):
    def interrupt(stage, installer, pin):
        (stage / "partial.zip").touch()
        raise subprocess.TimeoutExpired("codesign", 240)
    monkeypatch.setattr(sign, "_identity", lambda t, k: None)
    monkeypatch.setattr(sign.setup, "assemble", interrupt)
    with pytest.raises(subprocess.TimeoutExpired):
        sign.build(simulated_mac, "f"*64, tmp_path / "trial.zip", rehearsal=False, team=TEAM, fingerprint=KEY)
    assert list(tmp_path.iterdir()) == [simulated_mac]


def test_no_identity_no_release(simulated_mac, tmp_path):
    with pytest.raises(ValueError):
        sign.build(simulated_mac, "a"*64, tmp_path / "new.zip", rehearsal=False, team=TEAM)
    with pytest.raises(ValueError):
        sign.build(simulated_mac, "a"*64, tmp_path / "new.json", rehearsal=True, team=TEAM)
    assert list(tmp_path.iterdir()) == [simulated_mac]
