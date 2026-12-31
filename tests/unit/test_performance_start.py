"""R10.49.39 administrator guide must only display instructions from the reviewed release."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

import pytest

from scripts import build_classroom_update as update, build_performance_start as guide

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/operations/python-classroom-update-1049-39.md"
SERVER = ROOT.parent / "output/Autograde-Python-Institution-R10.49.39/server"
PAGE = "7be69051336790e5f142c0d5812501ba06505d4a0daf510924d4465033c54388"


def test_operator_page_pins_csp_and_manual_sections():
    manual = SOURCE.read_text(encoding="utf-8")
    data = guide.render(manual)
    assert sha256(data).hexdigest() == PAGE
    doc = data.decode("utf-8")
    assert "%%" not in doc and "connect-src 'none'" in doc and "default-src 'none'" in doc
    for tag in ("script", "style"):
        blocks = re.findall(f"<{tag}>(.*?)</{tag}>", doc, re.S)
        assert len(blocks) == 1
        pin = b64encode(sha256(blocks[0].encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in doc
    commands = guide.instructions(manual)
    assert all(value in manual for value in commands.values())
    assert 'maintain.py --root "$root" upgrade-plan' in commands["plan"]
    assert 'proxy-review.py --root "$root"' in commands["proxy"]
    assert "--backup" not in doc and "--candidate" not in doc


@pytest.mark.parametrize("heading", ["## 준비", "## A.", "### B1.", "### B4."])
def test_changed_manual_must_not_pull_commands_from_another_section(heading):
    manual = SOURCE.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="README.md"):
        guide.instructions(manual.replace(heading, "## removed"))
    with pytest.raises(ValueError, match="README.md"):
        guide.instructions(manual + "\n" + heading + " duplicate\n")


def test_never_overwrites_or_accepts_altered_zip(tmp_path):
    kit = tmp_path / guide.ARCHIVE
    file = tmp_path / "START.html"
    file.write_text("keep")
    with pytest.raises(ValueError, match="파일명"):
        guide.build(kit, file)
    assert file.read_text() == "keep"
    dest = tmp_path / "empty.html"
    kit.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="크기"):
        guide.build(kit, dest)
    with kit.open("wb") as stream:
        stream.truncate(guide.ARCHIVE_BYTES)
    with pytest.raises(ValueError, match="SHA-256"):
        guide.build(kit, dest)
    assert not dest.exists()


@pytest.mark.skipif(not SERVER.is_dir(), reason="Needs the original .39 server pair")
def test_reviewed_server_pair_produces_exact_release_page(tmp_path):
    kit = tmp_path.resolve() / guide.ARCHIVE
    assert update.build(SERVER, kit, target=39) == guide.ARCHIVE_SHA256
    assert kit.stat().st_size == guide.ARCHIVE_BYTES
    assert guide.build(kit, tmp_path / "START.html") == PAGE
