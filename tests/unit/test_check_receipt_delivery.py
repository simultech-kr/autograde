"""The delivery checker reads a trusted record separately and never extracts a kit."""
from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

from scripts.ide import check_receipt_delivery as tool


def _manifest(folder):
    rows = {f.relative_to(folder).as_posix(): sha256(f.read_bytes()).hexdigest()
            for f in folder.rglob("*") if f.is_file() and f.name != "SHA256SUMS"}
    text = "".join(f"{digest}  {name}\n" for name, digest in sorted(rows.items()))
    (folder / "SHA256SUMS").write_bytes(text.encode())


def _kits(tmp_path, monkeypatch, *, mismatch=False, version="0.5.46"):
    root = tmp_path.resolve()
    media = root / "media"
    for kind, (name, archive, _, prefix, extras) in tool.KITS.items():
        folder = media / name
        folder.mkdir(parents=True)
        for extra in extras:
            p = folder / extra
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(b"offline")
        with ZipFile(folder / archive, "x") as z:
            z.writestr(prefix + "package.json", json.dumps({"version": version}))
            for n in range(79):
                z.writestr(prefix + f"out/{n}.js", b"js")
            z.writestr(prefix + "out/submissionResultMonitor.js", kind if mismatch else b"monitor")
            for n in range(165):
                z.writestr(prefix + f"media/{n}.svg", b"image")
        _manifest(folder)
        pin = sha256((folder / archive).read_bytes()).hexdigest()
        monkeypatch.setitem(tool.KITS, kind, (name, archive, pin, prefix, extras))
    record = root / "trusted.sha256"
    record.write_text("".join(f"{sha256(f.read_bytes()).hexdigest()}  {f.relative_to(media).as_posix()}\n"
                              for f in media.rglob("*") if f.is_file()))
    monkeypatch.setattr(tool, "RECORD", record)
    return media


@pytest.mark.parametrize("edition", ["mac", "vscode", "both"])
def test_read_only_for_one_or_both_kits(tmp_path, monkeypatch, edition):
    media = _kits(tmp_path, monkeypatch)
    if edition != "both":
        other = tool.VS.parent.name if edition == "mac" else tool.MAC
        (media / other).rename(tmp_path / "not-present")
    before = {p:p.stat().st_mtime_ns for p in media.rglob("*")}
    result = tool.verify(media, edition)
    assert result["compared"] is (edition == "both")
    assert result["verified"] == (["mac", "vscode"] if edition == "both" else [edition])
    assert set(result["runtime_files"].values()) == {245} and not result["production_approved"]
    assert before == {p:p.stat().st_mtime_ns for p in media.rglob("*")}


@pytest.mark.parametrize("problem", ["swapped", "edited", "relisted", "wrong_version", "missing", "alias",
                                      "hardlink", "external_path", "mismatch", "record"])
def test_block_incomplete_and_mixed_sets(tmp_path, monkeypatch, problem):
    media = _kits(tmp_path, monkeypatch, mismatch=problem == "mismatch",
                  version="0.5.45" if problem == "wrong_version" else "0.5.46")
    folder = media / tool.MAC
    guide = folder / "START.html"
    if problem == "swapped":
        (media / tool.VS).write_bytes((folder / tool.ZIP).read_bytes())
    if problem in ("edited", "relisted"):
        guide.write_text("replacement")
    if problem == "relisted":
        _manifest(folder)
    if problem == "missing":
        guide.unlink()
    if problem == "alias":
        guide.unlink()
        guide.symlink_to(media / tool.VS.parent / "README.txt")
    if problem == "hardlink":
        (tmp_path / "linked").hardlink_to(media / tool.VS)
    if problem == "external_path":
        (folder / "SHA256SUMS").write_text("0" * 64 + "  ../../outside\n")
    if problem == "record":
        tool.RECORD.write_text("untrusted")
    with pytest.raises(ValueError):
        tool.verify(media, "both")
