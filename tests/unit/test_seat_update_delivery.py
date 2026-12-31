"""Operator files and instructions remain bound to the same transition."""
from hashlib import sha256
from html import unescape
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Offline portal tooling requires POSIX", allow_module_level=True)

from scripts import build_seat_update as kit
from scripts.portal_update import seat_release as release


def test_delivered_instructions_and_cli_are_consistent(tmp_path):
    output = tmp_path.resolve() / "portal update"
    run = [sys.executable, "-ISB", Path(kit.__file__).resolve(), "--output", output]
    subprocess.run(run, check=True, cwd=tmp_path)
    subprocess.run([*run, "--check"], check=True, cwd=tmp_path)
    assert subprocess.run(run, cwd=tmp_path, capture_output=True).returncode != 0
    delivered = {f.name: f.read_bytes() for f in output.iterdir()}
    assert delivered == kit.files()
    page = delivered["START.html"].decode()
    assert sha256(delivered[kit.NAME]).hexdigest() == kit.PIN and page.count(kit.PIN) == 2
    assert sha256(delivered["START.html"]).hexdigest() == kit.GUIDE
    for edition in ("standard", "google"):
        assert release.INSTALLERS[edition, 2] in page and release.INSTALLERS[edition, 1] not in page
    assert "individual_material_files" in page and "exam_paper_files" in page
    # Use the actual shell definitions in a private directory. Stub the
    # programs and check argument boundaries for paths with spaces.
    commands = [unescape(code) for code in re.findall(r"<pre><code>(.*?)</code></pre>", page, re.S)]
    assert len(commands) == 12
    entry = """set -eu
python3.12() { printf '%s\\0' "$@"; }
shasum() { :; }
"""
    for i, edition in enumerate(("standard", "google")):
        home = str(output)
        proc = subprocess.run(["/bin/bash", "--norc", "--noprofile", "-c", entry + commands[i] + "\n" + commands[2]],
                              env={"HOME": home, "PATH": "/usr/bin:/bin"}, cwd=tmp_path, capture_output=True, check=True)
        base = home + "/Autograde/Autograde-Portal-"
        assert proc.stdout.decode().split("\0") == [
            "-ISB", base + "Update-2dd0e0b5835f/" + kit.NAME, "--root", home + "/autograde-server",
            "--installer", base + f"Review-2dd0e0b5835f/candidate/portal/Autograde-Portal-{edition}.zip",
            "upgrade-plan", ""]


@pytest.mark.parametrize("filename", [kit.NAME, "START.html", "SHA256SUMS"])
@pytest.mark.parametrize("mutation", ["alias", "edit"])
def test_changed_files_never_replaced(tmp_path, filename, mutation):
    folder = tmp_path.resolve() / "trial"
    kit.build(folder)
    file = folder / filename
    if mutation == "alias":
        other = folder.parent / "outside"
        file.rename(other)
        file.symlink_to(other)
    else:
        file.write_text("changed")
    before = file.read_bytes()
    with pytest.raises((OSError, ValueError)):
        kit.build(folder, check=True)
    assert file.read_bytes() == before


@pytest.mark.parametrize("part", ["tool", "guide"])
def test_unreviewed_tool_and_guide_rejected_before_publication(tmp_path, monkeypatch, part):
    folder = tmp_path.resolve() / "trial"
    if part == "tool":
        monkeypatch.setattr(kit.builder, "package", lambda release: b"wrong")
    else:
        monkeypatch.setattr(kit.seat_guide, "render", lambda pin, release: "wrong")
    with pytest.raises(ValueError):
        kit.build(folder)
    assert not folder.exists()
