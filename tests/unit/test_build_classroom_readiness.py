"""Only the verified CLI, instructions and an offline reader belong on a classroom server."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_readiness as desk, build_faculty_start as hub
finally:
    sys.path.pop(0)


def test_verified_tools_and_viewer_are_the_ones_opened_by_the_faculty_hub(tmp_path):
    archive = tmp_path.resolve() / desk.NAME
    assert desk.build(archive) == desk.build(archive, check=True) == hub.TOOLS[desk.NAME]
    with ZipFile(archive) as kit:
        names = set(hub.TOOLS) - {desk.NAME}
        assert sorted(kit.namelist()) == sorted(names)
        assert len(names) == 5
        for name in names:
            assert sha256(kit.read(name)).hexdigest() == hub.TOOLS[name]
        for line in kit.read("SHA256SUMS").decode().splitlines():
            pin, name = line.split("  ")
            assert pin == sha256(kit.read(name)).hexdigest()
    with pytest.raises(FileExistsError):
        desk.build(archive)
    archive.write_bytes(b"bad")
    with pytest.raises(ValueError):
        desk.build(archive, check=True)


def test_offline_page_binds_only_its_assets_and_includes_no_customer_results():
    html = desk.render().decode()
    assert "default-src 'none'" in html and "unsafe-inline" not in html and "@@" not in html
    assert "innerHTML" not in html and "localStorage" not in html and "sessionStorage" not in html
    assert re.findall(r'href="([^"]+)"', html) == ["README.md"]
    for tag in ("script", "style"):
        payload, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        key = b64encode(sha256(payload.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{key}'" in html
    source, = re.findall(r'^const cfg=(.*);$', html, re.M)
    doc = json.loads(source)["preview"]
    assert not doc["production_approved"] and not doc["ok"]
    assert doc["checked_at"] == "2000-01-01T00:00:00Z"
    assert len(doc["checks"]) == 22
    assert [c["key"] for c in doc["checks"] if c["code"] != "ok"] == ["instructor_portal", "student_portal"]


def test_unreviewed_checker_cannot_reach_the_installation_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(desk.build_guarded_acceptance, "payload", lambda: b"wrong edition")
    archive = tmp_path.resolve() / desk.NAME
    with pytest.raises(ValueError, match="Autograde-Rehearse"):
        desk.build(archive)
    assert not archive.exists()
