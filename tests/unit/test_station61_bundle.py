"""Check a real two-CPU package in a new private directory without starting Docker."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The field publisher uses POSIX file descriptors", allow_module_level=True)

from scripts import build_station61 as builder


def test_real_bundle_has_synchronized_instructions_and_no_server_copies(tmp_path):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media or sys.version_info[:2] != (3, 12) or not os.getuid():
        pytest.skip("Use the private source kits on an unprivileged Python 3.12 host")
    media, out = Path(media), tmp_path.resolve() / "new"
    cmd = [sys.executable, "-ISB", builder.__file__, "--cpu", "both", "--media", media, "--output", out]
    made = json.loads(subprocess.check_output(cmd, timeout=120))
    checked = json.loads(subprocess.check_output([*cmd, "--check"], timeout=120))
    assert made["checked"] is False and checked == made | {"checked": True}
    assert made["production_approved"] is made["redistribution_approved"] is made["signed"] is False
    assert sorted(made["kits"]) == ["amd64", "arm64"]
    sums = (out / "SHA256SUMS").read_bytes()
    assert sha256(sums).hexdigest() == made["checksums_sha256"]
    rows = {file: pin for pin, file in (line.split("  ") for line in sums.decode().splitlines())}
    assert len(rows) == 9 and not list(out.rglob("*.zip"))
    assert set(rows) == {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p != out / "SHA256SUMS"}
    assert rows["START.html"] == made["start_sha256"]
    for name, pin in rows.items():
        assert sha256((out / name).read_bytes()).hexdigest() == pin
    for cpu, row in made["kits"].items():
        assert rows[f"{cpu}/{row['file']}"] == row["sha256"]
        details = json.loads((out / cpu / "components.json").read_bytes())
        assert details["qa_sha256"] == row["runtime_sha256"] != row["qa_zip_sha256"]
        assert row["checked"] and len(details["wheels"]) == 25
    with pytest.raises(FileExistsError):
        builder.build(media, out, "both")
    (out / "START.html").write_text("changed")
    with pytest.raises(ValueError):
        builder.index(out, made["kits"], check=True)
    assert (out / "START.html").read_text() == "changed"


@pytest.mark.parametrize("location", [builder.SERVER, builder.station_media.station.FIELD])
@pytest.mark.parametrize("cpu", ["both", "amd64", "arm64"])
def test_reject_output_inside_original_packages(tmp_path, location, cpu):
    root = tmp_path.resolve()
    (root / location).mkdir()
    out = root / location / "check"
    with pytest.raises(ValueError, match="outside"):
        builder.build(root, out, cpu)
    assert not out.exists()
