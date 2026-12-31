"""The portable companion is QA-only. Invalid or narrowly scoped media never invoke a service."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The station runner uses POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
paths = sys.path[:]
try:
    sys.path.insert(0, str(ROOT))
    from scripts import build_classroom_station as builder
    from scripts import classroom_station_entry as entry
    from scripts.build_fast_classroom_room import KITS
    from scripts.build_portal_room import PRIOR
finally:
    sys.path[:] = paths


def test_no_build_chain_at_the_site():
    assert builder.station.FIELD_KITS == KITS
    assert builder.station.FIELD_PIN == PRIOR
    assert "scripts/build_operations_update.py" not in {
        f"{k}/{n}.py" for package in (builder.QA, builder.EXTRA) for k, names in package.items() for n in names}


def test_reproducible_and_standalone(tmp_path, monkeypatch):
    monkeypatch.setattr(builder, "source", lambda *_: {"src/autograde/__init__.py": b""})
    package = tmp_path / builder.PACKAGE
    payload = builder.bundle(tmp_path)
    assert payload == builder.bundle(tmp_path)
    package.write_bytes(payload)
    with ZipFile(package) as z:
        assert z.testzip() is None
        assert not any(n.endswith((".pem", ".csv", ".key", ".sqlite3", ".log", ".tar.gz", ".zip", ".whl"))
                       for n in z.namelist())
        assert all(not n.startswith("docs/") or n.startswith("docs/testing/assets/compact54/") for n in z.namelist())
    if sys.version_info[:2] != (3, 12) or os.getuid() == 0:
        return
    command = [sys.executable, "-ISB", package]
    help_output = subprocess.run([*command, "--help"], cwd=tmp_path, capture_output=True)
    assert help_output.returncode == 0 and b"--rehearse" in help_output.stdout
    error = subprocess.run([*command, "--archive", "missing.zip", "--edition", "google", "--verify-only", "--json"],
                           cwd=tmp_path, capture_output=True)
    assert error.returncode == 1 and json.loads(error.stdout)["code"] == "media"
    assert list(tmp_path.iterdir()) == [package]


@pytest.mark.parametrize("name", ["../secrets", "scripts/../x", "src//x", "scripts\\x",
                                  "/tmp/x", "payload.py", "scripts/./new", "scripts/bad.py"])
def test_wrong_hash_and_unsafe_member_names_rejected(tmp_path, name):
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("__main__.py", "pass")
        pin = sha256(b"ok").hexdigest()
        z.writestr("inventory.json", json.dumps({name: pin}))
        z.writestr(name, b"bad" if name == "scripts/bad.py" else b"ok")
    with pytest.raises(ValueError):
        entry.unpack(archive, tmp_path)
    assert not list(tmp_path.rglob("*"))


@pytest.mark.parametrize("name", ["unrelated.py", "tests/extra.py"])
def test_unlisted_files_rejected_before_extraction(tmp_path, name):
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("__main__.py", "pass")
        z.writestr("inventory.json", "{}")
        z.writestr(name, b"other")
    with pytest.raises(ValueError):
        entry.unpack(archive, tmp_path)
    assert not list(tmp_path.iterdir())
