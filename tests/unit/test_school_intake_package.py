"""The guided school archive never collects an order or the supplier's state."""
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School intake requires POSIX", allow_module_level=True)

from scripts.school_intake import package as desk


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media = root / "prepared"
    media.mkdir()
    tool = desk.bundle.kit._bundle({"__main__.py": b"from gate import main\n", "gate.py": b"def main(): pass\n"})
    archive = desk.bundle.kit._bundle({"tool/" + desk.bundle.NAME: tool})
    original = media / desk.bundle.ZIP
    original.write_bytes(archive)
    (media / "orders.sqlite3").write_bytes(b"private-order")

    def build(path, file, *, check):
        assert path == media and original == file and check is True
        return dict(zip_sha256=desk.digest(archive), tool_sha256=desk.digest(tool))

    monkeypatch.setattr(desk.bundle, "build", build)
    monkeypatch.setattr(desk, "SOURCE", desk.digest(archive))
    monkeypatch.setattr(desk, "TOOL", desk.digest(tool))
    return media, root / "guided.zip"


def test_repeatable_exact_contents_and_pins(source):
    media, out = source
    result = desk.build(media, out)
    assert result["ok"] and not result["includes_ledger"] and not result["includes_order"]
    assert not result["service_started"] and not result["installed"] and not result["production_approved"]
    assert result == desk.build(media, out, check=True)
    with ZipFile(out) as archive:
        names = ["tool/SHA256SUMS", "tool/" + desk.NAME, "tool/START.html"]
        assert sorted(archive.namelist()) == sorted(names)
        files = {k: archive.read(k) for k in names}
    raw = files[names[1]]
    assert desk.digest(raw) == result["tool_sha256"] != desk.TOOL
    assert desk.digest(files[names[2]]) == result["guide_sha256"]
    assert result["tool_sha256"].encode() in files[names[2]]
    assert b"private-order" not in out.read_bytes()
    assert files[names[0]].decode().splitlines() == [
        f"{desk.digest(files[n])}  {Path(n).name}" for n in sorted(names[1:])]
    with ZipFile(BytesIO(raw)) as tool:
        assert tool.read("gate.py") == b"def main(): pass\n"
        assert tool.read("desk.py") == (desk.HERE / "desk.py").read_bytes()
        assert tool.read("__main__.py") == b"from desk import main\n"


@pytest.mark.parametrize("which", ["TOOL", "SOURCE", "earlier_zip"])
def test_cannot_repackage_changed_source(source, which, monkeypatch):
    media, out = source
    if which == "earlier_zip":
        (media / desk.bundle.ZIP).write_bytes(b"incomplete")
    else:
        monkeypatch.setattr(desk, which, "0" * 64)
    with pytest.raises(ValueError):
        desk.build(media, out)
    assert not out.exists()


@pytest.mark.parametrize("kind", ["existing", "different_zip", "symlink_parent", "unknown_media_name", "receipt"])
def test_refuses_overwrite_and_unexpected_destinations(source, kind):
    media, out = source
    if kind == "existing":
        out.write_bytes(b"preserve")
    if kind == "different_zip":
        out.write_bytes(b"different")
    if kind == "symlink_parent":
        alias = out.parent / "other"
        alias.symlink_to(out.parent, target_is_directory=True)
        out = alias / "guided.zip"
    if kind == "unknown_media_name":
        out = media / "original.zip"
    if kind == "receipt":
        out = out.with_suffix(".json")
    before = out.read_bytes() if out.exists() else None
    with pytest.raises((ValueError, OSError)):
        desk.build(media, out, check=kind == "different_zip")
    assert (out.read_bytes() if out.exists() else None) == before
