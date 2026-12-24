"""The classroom handoff only includes the reviewed public ZIP and locally built tool."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import tarfile
from zipfile import ZipFile

import pytest


builder = runpy.run_path(str(Path(__file__).parents[2] / "scripts/build_field_handoff.py"))
build = builder["build"]
field = builder["field"]


def test_reject_arbitrary_or_aliased_archive_before_unpack(monkeypatch, tmp_path):
    target = tmp_path / builder["OUTPUT"]
    kit = tmp_path / "bad.tar.gz"
    kit.write_bytes(b"unreviewed")
    monkeypatch.setattr(tarfile, "open", lambda *_a, **_k: pytest.fail("untrusted input opened"))
    with pytest.raises(ValueError, match="R10.46"):
        build(kit, output=target)
    alias = tmp_path / "alias"
    alias.symlink_to(kit)
    with pytest.raises(ValueError):
        build(alias, output=target)
    assert not target.exists()


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    package = io.BytesIO()
    data = dict(bridge="<script>function bridge(){}</script>", worker="test",
                version="preview", assets={}, notices=[], pyodide="public")
    with ZipFile(package, "w") as z:
        z.writestr("Autograde-Python-Lab.html", '<script type="application/json" id="data">' +
                   json.dumps(data).replace("<", r"\u003c") + "</script>")
    raw = package.getvalue()
    archive = tmp_path / "source.tar.gz"
    with tarfile.open(archive, mode="w:gz") as t:
        for name, payload in (("release/" + builder["LAB"][0], raw), ("private.zip", b"PRIVATE_SOLUTION")):
            entry = tarfile.TarInfo("Autograde-Institution-Python/source/" + name)
            entry.size = len(payload)
            t.addfile(entry, io.BytesIO(payload))

    def station(path, *, room):
        assert room is True
        path.write_bytes(b"station")
        return dict(runner_sha256=builder["RUNNER"], sha256=sha256(b"station").hexdigest())

    monkeypatch.setattr(builder["station"], "build", station)
    monkeypatch.setitem(build.__globals__, "ARCHIVE", sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setitem(build.__globals__, "LAB", (builder["LAB"][0], len(raw), sha256(raw).hexdigest()))
    return archive, raw, tmp_path / builder["OUTPUT"]


def test_packaging_scope_and_deterministic_rebuild(synthetic):
    archive, raw, target = synthetic
    report = build(archive, output=target)
    assert report == build(archive, check=target) and report["production_approved"] is False
    with ZipFile(target) as z:
        entries = {k:z.read(k) for k in z.namelist()}
    assert set(entries) == {"Autograde-Python-Lab.zip", "START.html", "Autograde-Station.pyz", "SHA256SUMS"}
    assert entries["Autograde-Python-Lab.zip"] == raw
    assert all(b"PRIVATE_SOLUTION" not in v for v in entries.values())
    assert entries.pop("SHA256SUMS").decode() == "".join(
        f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(entries.items()))
    page = entries["START.html"].decode()
    assert all(marker in page for marker in ("autograde.field.v3", "autograde.station.v2", "report.room !== room.id",
                                              "점검 요청서 받기", "--room ", "connect-src 'none'"))
    assert "기관 설치 ZIP의" not in page and "R10.39" not in page
    with pytest.raises(ValueError):
        build(archive, output=target)
    target.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build(archive, check=target)


@pytest.mark.parametrize("part", ["LAB", "RUNNER"])
def test_reject_nested_mismatch_even_in_valid_archive(synthetic, monkeypatch, part):
    archive, raw, target = synthetic
    monkeypatch.setitem(build.__globals__, part,
                        (builder["LAB"][0], len(raw), "b"*64) if part == "LAB" else "a"*64)
    with pytest.raises(ValueError, match="검토"):
        build(archive, output=target)
    assert not target.exists()
