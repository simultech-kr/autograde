"""An offline host check for the integrated delivery must not point to a direct ZIP install."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu tooling", allow_module_level=True)

from scripts import build_guided_delivery as kit, ubuntu_course_review as reader
from scripts.ubuntu_release import COURSE, BOARD, DEFAULT, resolve


@pytest.fixture
def media():
    source = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not source:
        pytest.skip("Reviewed independent Ubuntu catalogs and board preflight are required")
    return Path(source).resolve(strict=True)


def test_original_page_is_unchanged(media):
    catalog = media / resolve(COURSE).catalog
    legacy = reader.render(catalog)
    assert legacy == reader.render(catalog, release=COURSE)
    assert sha256(legacy).hexdigest() == "e29649d3349edaf2d1b93493caa21bc01e1615f4ed96e0a8e4ad064ac6fd9d17"


def test_download_matches_preflight_and_signed_kit(media):
    catalog = media / resolve(BOARD).catalog
    raw = reader.render(catalog, release=BOARD)
    assert len(raw) < 65536
    page = raw.decode()
    blob, = re.findall(r"octet-stream;base64,([A-Za-z0-9+/=]+)", page)
    checked = b64decode(blob, validate=True)
    assert checked == (media / f"Autograde-Ubuntu-Preflight-{BOARD}.py").read_bytes()
    assert checked == kit.preflight(media, release=BOARD)
    assert sha256(checked).hexdigest() == kit.BOARD_PINS[reader.PROGRAM.name]
    assert sha256(checked).hexdigest() in page
    assert "connect-src 'none'" in page and "default-src 'none'" in page and "@@" not in page
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert b64encode(sha256(script.encode()).digest()).decode() in page
    assert COURSE not in page and BOARD in page
    assert "검증 도구로 ZIP 서명을 확인한 후" not in page
    assert all(text in page for text in ("RECEIVE.html", "Receive.pyz prepare", "autograde-new/START.html",
                                         "delivery.json.sig", "publisher.pub", kit._tool_name(BOARD)))
    assert page.index("RECEIVE.html") < page.index("Receive.pyz prepare") < page.index("START.html")
    packages = json.loads((catalog / "delivery.json").read_bytes())["artifacts"]
    assert len(packages) == 4
    assert all(page.count(item["name"]) == 1 for item in packages)


@pytest.mark.parametrize("problem", ("prior", "changed", "missing", "alias"))
def test_reject_other_or_unreviewed_probe_before_writing(media, tmp_path, problem):
    root = tmp_path.resolve()
    catalog = root / resolve(BOARD).catalog
    shutil.copytree(media / catalog.name, catalog)
    target = root / f"Autograde-Ubuntu-Preflight-{BOARD}.py"
    source = media / target.name
    if problem == "prior":
        target.write_bytes(reader.PROGRAM.read_bytes())
    if problem == "changed":
        target.write_bytes(source.read_bytes() + b"\n")
    if problem == "alias":
        target.symlink_to(source)
    before = set(root.iterdir())
    with pytest.raises((ValueError, OSError)):
        reader.render(catalog, release=BOARD)
    assert set(root.iterdir()) == before


@pytest.mark.parametrize("catalog,release", [(BOARD, COURSE), (COURSE, BOARD), (BOARD, DEFAULT), (BOARD, "latest")])
def test_reject_cross_release_catalog(media, catalog, release):
    with pytest.raises(ValueError):
        reader.render(media / resolve(catalog).catalog, release=release)


def test_cli_checks_each_release_without_overwriting(media, tmp_path):
    root = tmp_path.resolve()
    dest = root / "ready.html"
    command = [sys.executable, "-ISB", reader.__file__, "--catalog", media / resolve(BOARD).catalog,
               "--release", BOARD]

    def run(*options):
        return subprocess.run(command + list(options), capture_output=True, timeout=12).returncode

    assert run("--release", COURSE, "--output", dest) == 2 and not dest.exists()
    assert run("--output", dest) == run("--verify", dest) == 0
    assert run("--output", dest) != 0
    assert dest.read_bytes() == reader.render(media / resolve(BOARD).catalog, release=BOARD)
