"""Check deterministic, private delivery and the real standalone command line."""
from hashlib import sha256
import json
import os
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_switch_check as tool


pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="POSIX installation")


@pytest.fixture(autouse=True)
def isolated_checkout(tmp_path, monkeypatch):
    # The project can put pytest's basetemp under build/. Keep the release
    # outside the simulated checkout even in that case.
    root = tmp_path.resolve() / "repo"
    for name in ("scripts/" + tool.CHECKER, "docs/operations/switch-check-63.md"):
        path = root / name
        path.parent.mkdir(parents=True)
        path.write_bytes((tool.ROOT / name).read_bytes())
    monkeypatch.setattr(tool, "ROOT", root)


def test_reproducible_archive_and_no_sensitive_error_output(tmp_path):
    home = tmp_path.resolve()
    output = home / "release"
    first = tool.build(output)
    verified = tool.build(output, check=True)
    assert verified == dict(first, checked=True)
    assert verified["publisher_verified"] is verified["production_approved"] is False
    with ZipFile(output / tool.TOOL) as arc:
        assert sorted(arc.namelist()) == ["README.md", "SHA256SUMS", tool.CHECKER]
        for name in arc.namelist():
            assert arc.read(name) == (output / name).read_bytes()
            assert sha256(arc.read(name)).hexdigest() == verified["sha256"][name]
    private = home / "private-course-name"
    command = [sys.executable, "-ISB", output / tool.CHECKER]
    for args, code in ((["--root", private, "--json"], 1), (["--unknown", private], 2)):
        reply = subprocess.run([*command, *args], cwd=home, timeout=10, capture_output=True)
        assert reply.returncode == code
        assert os.fsencode(private) not in reply.stdout + reply.stderr and not private.exists()
        if code == 1:
            assert json.loads(reply.stdout)["status"] == "review"


@pytest.mark.parametrize("name", ["README.md", tool.CHECKER, tool.TOOL, "SHA256SUMS", "unrelated"])
def test_check_never_repairs_or_overwrites(tmp_path, name):
    output = tmp_path.resolve() / "release"
    tool.build(output)
    (output / name).write_bytes(b"altered")
    for check in (True, False):
        with pytest.raises(ValueError):
            tool.build(output, check=check)
        assert (output / name).read_bytes() == b"altered"
