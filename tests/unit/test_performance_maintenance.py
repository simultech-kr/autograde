"""Confirm portable handoff, documentation and the behavior of the saved-record check."""
from hashlib import sha256
import os
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_performance_maintenance as pack, build_performance_start as guide
from test_performance_receipt import encode, replies

SERVER = pack.ROOT.parent / "output/Autograde-Python-Institution-R10.49.39/server"
pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="Institution CLI requires POSIX")


def test_result_template_change_cannot_publish(tmp_path, monkeypatch):
    if not SERVER.exists():
        pytest.skip("Requires the offline .39 server pair")
    dest = tmp_path.resolve() / "school"
    monkeypatch.setattr(pack.checks, "TEMPLATE_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="서식"):
        pack.build(SERVER, dest)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not SERVER.exists(), reason="Requires the offline .39 server pair")
def test_operator_kit_is_portable_and_guide_records_exactly_one_switch(tmp_path):
    base = tmp_path.resolve()
    package = base / "school"
    result = pack.build(SERVER, package)
    assert result["production_approved"] is False
    assert result["manifest_sha256"] == "4b9c50f91f663e7ef16f6dfc72b2e099ebd0b61fa179c88c440100bde54a1eca"
    assert result["zip_sha256"] == sha256((base / "school.zip").read_bytes()).hexdigest()
    assert package.joinpath(guide.ARCHIVE).stat().st_size == guide.ARCHIVE_BYTES
    with ZipFile(base / "school.zip") as z:
        assert set(z.namelist()) == {"REPORT.md", "SHA256SUMS", "START.html", guide.ARCHIVE,
                                     "receipt/performance_receipt.py", "receipt/performance_receipt.html"}
        dest = base / "전산 담당자"
        z.extractall(dest)
    with pytest.raises(ValueError, match="출력"):
        pack.build(SERVER, package)

    blocks = re.findall(r"(?ms)^```bash\n(.*?)\n^```$", (dest/"REPORT.md").read_text())
    assert len(blocks) == 8
    # The CLI outputs below are fixtures. Real switches and restoration run in
    # the isolated suite. Test actual shell syntax, paths and no-overwrite behavior.
    for name, raw in zip(("before", "upgrade", "after"), encode(replies()), strict=True):
        (base / name).write_bytes(raw)
    binary = base / "test bin"
    binary.mkdir()
    (binary / "python3.12").symlink_to(sys.executable)
    # Simulate only the two rehearsal calls, upgrade and plan. The bundled
    # Python checker, unzip, mktemp and checksum command are real.
    root = base / "mock installation"
    python = root / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("""#!/bin/sh
set -eu
test "$3" = autograde.operations_cli && test "$4" = rehearse-restore || exit 1
if test -f "$SAMPLES/changed"; then cat "$SAMPLES/after"; else cat "$SAMPLES/before"; fi
""")
    python.chmod(0o700)
    stub = """
set -eu
archive=unused
digest=unused
function python3.12() {
    if test "$2" = maintain.py; then
        if test "$5" = upgrade-plan; then return 0; fi
        test "$5" = upgrade
        test ! -e "$SAMPLES/changed"
        touch "$SAMPLES/changed"
        cat "$SAMPLES/upgrade"
    else
        command python3.12 "$@"
    fi
}
"""
    script = stub + "\nsleep 0.02\n".join(blocks) + '\ntest -s "$records/REPORT.html"\n'
    env = {"SAMPLES": str(base), "root": str(root), "PATH": f"{binary}:{os.environ['PATH']}"}
    subprocess.run(["bash", "-c", script], cwd=dest, capture_output=True, check=True, timeout=30, env=env)
    folder, = dest.glob("records.*")
    assert "표준판" in (folder / "REPORT.html").read_text()
    # Check noclobber independently; failure in the original run must never be mistaken for success.
    retried = subprocess.run(["bash", "-c", stub + blocks[4]], cwd=dest / "update",
                             capture_output=True, timeout=30, env=dict(env, records=str(folder)))
    assert retried.returncode and b"upgrade.json" in retried.stderr
    assert (folder / "upgrade.json").read_bytes() == (base / "upgrade").read_bytes()
