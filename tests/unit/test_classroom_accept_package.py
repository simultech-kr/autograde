"""Verify the actual two pinned input ZIPs. All writes stay under pytest's temporary root."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

from scripts.classroom_accept import package

SOURCE = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
pytestmark = pytest.mark.skipif(not SOURCE or sys.platform not in ("darwin", "linux"),
                                reason="Set AUTOGRADE_ASSISTED_MEDIA to the reviewed POSIX media folder.")
ORIGINALS = (package.intake.ZIP, package.kit.receipt.DESK + ".zip")
ENTRIES = {"tool/START.html", "tool/School-Intake.pyz", "tool/SHA256SUMS",
           "tool/lab/START.html", "tool/lab/Lab.pyz", "tool/lab/Seat.pyz"}


@pytest.fixture
def media(tmp_path):
    source = Path(SOURCE)
    assert source.is_absolute()
    local = tmp_path.resolve() / "inputs"
    local.mkdir(mode=0o700)
    for name, pin in zip(ORIGINALS, (package.PIN, package.SCHOOL), strict=True):
        body = (source / name).read_bytes()
        assert sha256(body).hexdigest() == pin
        (local / name).write_bytes(body)
    return local


def test_build_and_compare_are_reproducible_and_preserve_intake(media):
    first = media.parent / "first.zip"
    second = media.parent / "second.zip"
    record = package.build(media, first)
    before = first.stat()
    assert package.build(media, first, check=True) == record == package.build(media, second)
    assert first.stat().st_ctime_ns == before.st_ctime_ns
    raw = first.read_bytes()
    assert raw == second.read_bytes()
    assert record["zip_sha256"] == sha256(raw).hexdigest() and record["zip_bytes"] == len(raw)
    assert record["ok"] is True and record["release"] == "3405e7cc80d5"
    assert record["includes_order"] is record["production_approved"] is record["redistribution_approved"] is False
    with ZipFile(first) as z:
        assert len(z.namelist()) == len(ENTRIES) and set(z.namelist()) == ENTRIES
        files = {path: z.read(path) for path in ENTRIES}
    sums = files.pop("tool/SHA256SUMS")
    assert sums == b"".join(f"{sha256(files[name]).hexdigest()}  {name[5:]}\n".encode() for name in sorted(files))
    with ZipFile(media / ORIGINALS[0]) as z:
        assert files["tool/School-Intake.pyz"] == z.read("tool/School-Intake.pyz")
    assert b'href="lab/START.html"' in files["tool/START.html"]
    page = files["tool/lab/START.html"]
    for label, name in (("lab", "lab/Lab"), ("seat", "lab/Seat"), ("intake", "School-Intake")):
        digest = sha256(files["tool/" + name + ".pyz"]).hexdigest()
        assert record[label + "_sha256"] == digest
        assert digest.encode() in (files["tool/START.html"] if label == "intake" else page)
    for tag in (b"style", b"script"):
        block, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(block).digest()) + b"'" in page
    with ZipFile(BytesIO(files["tool/lab/Seat.pyz"])) as seat:
        assert set(seat.namelist()) == set(package.CLIENT) | {
            "__main__.py", "scripts/classroom_accept/__init__.py", "scripts/classroom_accept/seat.py"}
    assert not any(p.name.startswith(".status-") for p in media.parent.iterdir())


@pytest.mark.parametrize("name", ORIGINALS)
@pytest.mark.parametrize("change", ("edited", "symlink", "hardlink"))
def test_rejects_changed_or_aliased_sources_before_publish(media, name, change):
    source = media / name
    output = media.parent / "new.zip"
    if change == "edited":
        source.write_bytes(source.read_bytes() + b"changed")
    elif change == "symlink":
        original = source.rename(media.parent / "original.zip")
        source.symlink_to(original)
    else:
        os.link(source, media.parent / "copy.zip")
    with pytest.raises(ValueError):
        package.build(media, output)
    assert not output.exists()


def test_check_neither_creates_nor_repairs_and_build_never_replaces(media):
    target = media.parent / "kit.zip"
    with pytest.raises((FileNotFoundError, ValueError)):
        package.build(media, target, check=True)
    assert not target.exists()
    package.build(media, target)
    with pytest.raises(ValueError):
        package.build(media, target)
    damaged = target.read_bytes() + b"unexpected"
    target.write_bytes(damaged)
    for check in (True, False):
        with pytest.raises(ValueError):
            package.build(media, target, check=check)
        assert target.read_bytes() == damaged


@pytest.mark.parametrize("path", ("source", "other-media-name", "alias", "dangling", "parent-link", "extension"))
def test_safe_output_paths(media, path):
    target = media.parent / "result.zip"
    if path == "source":
        target = media / ORIGINALS[0]
    elif path == "other-media-name":
        target = media / "other.zip"
    elif path == "alias":
        target.symlink_to(media / ORIGINALS[1])
    elif path == "dangling":
        target.symlink_to(media.parent / "missing.zip")
    elif path == "parent-link":
        real = media.parent / "real"
        real.mkdir()
        alias = media.parent / "alias"
        alias.symlink_to(real, target_is_directory=True)
        target = alias / "result.zip"
    else:
        target = target.with_suffix(".pyz")
    for check in (False, True):
        with pytest.raises(ValueError):
            package.build(media, target, check=check)
    if path in ("alias", "dangling"):
        assert target.is_symlink()
    elif path != "source":
        assert not os.path.lexists(target)
    assert not (media.parent / "missing.zip").exists()
    assert [sha256((media / n).read_bytes()).hexdigest() for n in ORIGINALS] == [package.PIN, package.SCHOOL]
