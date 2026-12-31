"""Offline WSL packaging guardrails, with small synthetic records and no Docker."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from scripts.ide import package_wsl_seat as seat


def fixture(monkeypatch):
    buf = BytesIO()
    with ZipFile(buf, 'w') as z:
        z.writestr(seat.MEMBER, b"linux")
    monkeypatch.setattr(seat, "ZIP_PIN", sha256(buf.getvalue()).hexdigest())
    monkeypatch.setattr(seat, "TAR_PIN", sha256(b"linux").hexdigest())
    return buf


def test_both_checks_start_from_beginning_and_recheck_inner_archive(monkeypatch):
    stream = fixture(monkeypatch)
    seat.verified_archive(stream)
    stream.seek(3)
    seat.verified_archive(stream)
    monkeypatch.setattr(seat, "TAR_PIN", "0" * 64)
    with pytest.raises(ValueError):
        seat.verified_archive(stream)


def test_changed_outer_zip_never_creates_output(tmp_path, monkeypatch):
    stream = fixture(monkeypatch)
    source = tmp_path / "media"
    source.mkdir()
    archive = source / "base.zip"
    archive.write_bytes(stream.getvalue() + b"after")
    output = tmp_path / "out"
    with pytest.raises(ValueError):
        seat.build(archive, output, "sha256:" + "a" * 64)
    assert not output.exists()


@pytest.mark.parametrize("entry", ["launcher.json", "../outside", "device.json", "Install-Shortcut.ps1"])
def test_launcher_is_an_exact_allowlist(entry):
    with pytest.raises(ValueError):
        seat.launcher_files({"launcher": [entry]})


def test_noclobber_launcher(tmp_path):
    name = tmp_path / "launcher.zip"
    seat.write_launcher(name, {"launcher-version.json": b"original"})
    with pytest.raises(FileExistsError):
        seat.write_launcher(name, {"launcher-version.json": b"changed"})
    with ZipFile(name) as z:
        assert z.namelist() == ["wsl/launcher-version.json"]
        assert z.read("wsl/launcher-version.json") == b"original"


def probe_data():
    return [dict(extension=seat.VERSION, institution=None, pairing=True),
            dict(code="kit_verified", ok=True, extension=seat.VERSION),
            dict(extension=seat.VERSION, package="wsl", arch="x64", check="local-python",
                 python="3.12.1", ok=True, stdin=True, siblingImport=True, unicode=True,
                 freshRun=True, practiceExamples=True),
            dict(event="error", code="wsl_missing")]


@pytest.mark.parametrize("index, key, replacement", [
    (0, "institution", "b" * 64), (0, "pairing", False), (1, "extension", "0.5.38"),
    (1, "ok", 1), (2, "stdin", False), (2, "siblingImport", False), (2, "freshRun", False),
    (2, "practiceExamples", False), (2, "arch", "arm64"), (2, "python", "3.14.1"),
    (2, "package", "windows-native"), (3, "code", "invalid_package"),
])
def test_incomplete_package_never_passes_probe(index, key, replacement, tmp_path, monkeypatch):
    reports = probe_data()
    archive = tmp_path / "fixture"
    archive.write_bytes(b"test")

    def run(command, *, stdin, timeout):
        assert "--network=none" in command and "--user=1000:1000" in command
        assert "--rm" in command and not any("mount" in arg for arg in command[:10])
        assert stdin.read() == b"test"
        return "\n".join(map(json.dumps, reports)).encode()

    monkeypatch.setattr(seat.subprocess, "check_output", run)
    assert seat.linux_probe(archive, "sha", "image", None)["checker"] == "kit_verified"
    reports[index][key] = replacement
    with pytest.raises(ValueError):
        seat.linux_probe(archive, "sha", "image", None)
