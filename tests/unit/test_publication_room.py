"""The Ubuntu field ZIP is executable only after a separate, trusted SHA-256 check."""
from hashlib import sha256
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, Path as ArchivePath, ZIP_DEFLATED

import pytest

from scripts import build_publication_room as delivery
from scripts import ubuntu_publication_archive as reader


def _write(archive, name, raw, *, mode=0o100600, method=0):
    info = ZipInfo(name)
    info.external_attr = mode << 16
    info.compress_type = method
    archive.writestr(info, raw)


@pytest.mark.parametrize("direct", [True, False])
def test_both_commands_require_the_reviewed_media(direct, tmp_path):
    cli = tmp_path / "check-lab.py"
    cli.write_bytes(delivery.command(direct=direct))
    app = runpy.run_path(str(cli))
    assert app["KITS"] == delivery.KITS
    assert app["VERSION"] == "R10.49.38"
    assert app["BUNDLES"] == delivery.room.BUNDLES
    assert b"autograde-test-38-" in cli.read_bytes()
    assert b"R10.49.31" not in cli.read_bytes()
    source = str(cli)
    if direct:
        source = str(tmp_path / "실습실 시험.zip")
        with ZipFile(source, "x") as media:
            _write(media, "__main__.py", cli.read_bytes())
    for option in ("--install-grader", "--workers=8", "--workers=3", "--edition=other"):
        result = subprocess.run([sys.executable, "-ISB", source, option], capture_output=True)
        assert result.returncode == 2 and b"Traceback" not in result.stderr
    result = subprocess.run([sys.executable, "-ISB", source, "--help"], check=True, capture_output=True)
    assert b"--rehearse" in result.stdout and b"--install-grader" in result.stdout


@pytest.mark.parametrize("mode,method", [(0o120600, 0), (0o100600, ZIP_DEFLATED), (0o100666, 0)])
def test_archive_member_must_be_a_stored_regular_file(tmp_path, mode, method):
    path = tmp_path / "kit.zip"
    with ZipFile(path, "x") as media:
        _write(media, "file", b"ok", mode=mode, method=method)
    with ZipFile(path) as media, pytest.raises(ValueError):
        reader.checked(ArchivePath(media, "file"), sha256(b"ok").hexdigest(), 2)


@pytest.mark.parametrize("bad", ["duplicate", "oversize", "missing", "altered"])
def test_non_matching_bytes_are_rejected(tmp_path, bad):
    path = tmp_path / "kit.zip"
    with ZipFile(path, "x") as media:
        _write(media, "file", b"ok")
        if bad == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate"):
                _write(media, "file", b"ok")
    with ZipFile(path) as media:
        item = ArchivePath(media, "other" if bad == "missing" else "file")
        digest = sha256(b"no" if bad == "altered" else b"ok").hexdigest()
        with pytest.raises(ValueError):
            reader.checked(item, digest, 1 if bad == "oversize" else 2)


@pytest.mark.parametrize("invalid", ["short", "g" * 64, "b" * 63 + ";", "a" * 64 + "\n"])
def test_only_an_exact_digest_is_rendered_in_commands(invalid):
    with pytest.raises(ValueError):
        delivery.operator_page(direct_hash=invalid)


def test_cannot_replace_an_existing_handoff_or_reuse_a_wrong_cache(tmp_path):
    path = tmp_path.resolve()
    src = path / "changed"
    src.write_bytes(b"invalid")
    server = path / "no-server"
    with pytest.raises(ValueError, match="없는 배포"):
        delivery.handoff(src, server, src)
    target = path / "new"
    with pytest.raises(ValueError, match="R10.49.31"):
        delivery.handoff(src, server, target)
    assert not target.exists() and list(path.iterdir()) == [src]


def test_live_measurements_must_cover_the_entire_matrix():
    records = delivery.load_records()
    assert len(records) == 4
    for bad in ([], records[1:], [records[0]] * 4):
        with pytest.raises(ValueError):
            delivery.measurement_page(bad)
    page = delivery.measurement_page(records)
    assert b"Ubuntu 24.04 ARM64" in page and b"R10.49.38" in page
    assert b"R10.49.31" not in page


def test_published_pair_is_reproducible(tmp_path):
    out = Path(__file__).resolve().parents[3] / "output"
    server = out / "Autograde-Python-Institution-R10.49.38/server"
    previous = out / "Autograde-Ubuntu-Field-R10.49.31.zip"
    if not previous.is_file() or not server.is_dir():
        pytest.skip("requires original offline dependency bundle and .38 servers")
    folder = tmp_path.resolve() / "transfer"
    digest = delivery.handoff(previous, server, folder)
    archive = folder / (delivery.NAME + ".zip")
    assert digest == sha256(archive.read_bytes()).hexdigest()
    assert digest in (folder / "START.html").read_text(encoding="utf-8")
    with ZipFile(archive) as z:
        root = delivery.NAME + "/"
        assert z.read("__main__.py") == delivery.command(direct=True)
        assert z.read(root + "check-lab.py") == delivery.command(direct=False)
        checks = z.read(root + "SHA256SUMS").decode().splitlines()
        assert len(checks) == len(z.namelist()) - 2 == 14
        for line in checks:
            pin, name = line.split("  ")
            assert sha256(z.read(root + name)).hexdigest() == pin
        assert z.read(root + "RESULTS.html") == (folder / "RESULTS.html").read_bytes()
