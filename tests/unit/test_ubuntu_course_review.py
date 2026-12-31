"""The portable preflight, its four ZIPs and the reviewed catalog must travel together."""
from base64 import b64decode, b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu tooling", allow_module_level=True)

from scripts import ubuntu_course_review as review, ubuntu_course_preflight as tool


@pytest.fixture
def catalog():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("No source kits")
    return Path(media).resolve(strict=True) / review.resolve(review.COURSE).catalog


def test_portable_review_matches_script_catalog_and_csp(catalog):
    raw = review.render(catalog)
    assert raw == review.render(catalog) and len(raw) < 65536
    html = raw.decode()
    blob, = re.findall("octet-stream;base64,([A-Za-z0-9+/=]+)", html)
    data = b64decode(blob, validate=True)
    assert data == review.PROGRAM.read_bytes() and sha256(data).hexdigest() in html
    assert "connect-src 'none'" in html and "default-src 'none'" in html and "@@" not in html
    script, = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert b64encode(sha256(script.encode()).digest()).decode() in html
    assert len(tool.KITS) == 4
    for edition, arch in tool.KITS:
        name = review.delivery.filename(edition, arch, release=review.COURSE)
        assert html.count(name) == 1


@pytest.mark.parametrize("ed,arch", tool.KITS)
def test_wrong_kit_rejected(catalog, monkeypatch, ed, arch):
    monkeypatch.setitem(tool.KITS, (ed, arch), (0, "a"*64))
    with pytest.raises(ValueError):
        review.render(catalog)


def test_existing_file_never_overwritten(catalog, tmp_path):
    dest = tmp_path.resolve() / "review.html"
    command = [sys.executable, "-ISB", review.__file__, "--catalog", str(catalog)]
    def run(mode):
        return subprocess.run(command+[mode, str(dest)], capture_output=True, timeout=12).returncode
    assert run("--output") == run("--verify") == 0
    dest.write_bytes(b"saved")
    assert run("--output") != 0 and run("--verify") != 0 and dest.read_bytes() == b"saved"
