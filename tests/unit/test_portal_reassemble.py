"""Reassembling the inspection ZIP never installs or extracts either input."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts.build_compact_portal import archive
from scripts.portal_compact import reassemble, rebuild


def pin(data):
    return sha256(data).hexdigest()


def example(tmp_path, *, corrupt=False):
    tmp_path = tmp_path.resolve()
    previous = tmp_path / "Autograde-Compact-standard-ubuntu-arm64.zip"
    update = tmp_path / "Autograde-Portal-Update-R10.49.53.zip"
    previous.write_bytes(archive({"packages.zip": b"kept", "server.tar.gz": b"old"}))
    update.write_bytes(archive({"server/standard.tar.gz": b"server", "../should-not-extract": b"secret"}))
    desired = b"prefixkeptmiddleserverend"
    manifest = {"update": pin(update.read_bytes()), "kits": {previous.name: {
        "edition": "standard", "input": pin(previous.read_bytes()), "output": pin(desired)
    }}}
    helper = archive({"index.json": json.dumps(manifest).encode(), previous.name + ".0": b"prefix",
                      previous.name + ".1": b"changed" if corrupt else b"middle", previous.name + ".2": b"end"})
    args = SimpleNamespace(previous=previous, update=update, output=tmp_path / "new")
    return ZipFile(BytesIO(helper)), args, desired


def test_reassemble_only_requested_content_and_no_overwrite(tmp_path):
    helper, args, desired = example(tmp_path)
    before = {p: p.read_bytes() for p in [args.previous, args.update]}
    with helper:
        report = reassemble.run(helper, args)
        assert report["sha256"] == pin(desired)
        assert not report["production_approved"] and not report["installation_changed"]
        with pytest.raises(ValueError):
            reassemble.run(helper, args)
    assert not (args.output.parent / "should-not-extract").exists()
    assert [f.name for f in args.output.iterdir()] == [args.previous.name]
    assert (args.output / args.previous.name).read_bytes() == desired
    assert all(f.read_bytes() == before[f] for f in before)
    if os.name == "posix":
        assert args.output.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("case", ["previous", "update", "renamed", "fragment", "previous-link",
                                  "update-link", "output-link", "parent-link", "relative", "occupied"])
def test_no_publication_or_change_on_failure(tmp_path, case):
    helper, args, _ = example(tmp_path, corrupt=case == "fragment")
    root = args.output.parent
    if case in ("previous", "update"):
        path = getattr(args, case)
        path.write_bytes(path.read_bytes() + b"tamper")
    if case == "renamed":
        args.previous = args.previous.rename(root / "other.zip")
    if case.endswith("-link"):
        if os.name != "posix":
            pytest.skip("Only POSIX hosts are supported")
        if case == "output-link":
            args.output.symlink_to(root / "no-such")
        elif case == "parent-link":
            (root / "link").symlink_to(root)
            args.output = root / "link" / "new"
        else:
            f = getattr(args, case.split("-")[0])
            f.rename(root / "file")
            f.symlink_to(root / "file")
    if case == "occupied":
        args.output.mkdir()
        (args.output / ".building").write_bytes(b"keep")
    if case == "relative":
        args.output = Path("new")
    original = {p: (p.read_bytes() if p.is_file() else None) for p in root.rglob("*")}
    with helper, pytest.raises(ValueError):
        reassemble.run(helper, args)
    assert {p: (p.read_bytes() if p.is_file() else None) for p in root.rglob("*")} == original


def test_range_requires_stored_payload():
    with ZipFile(BytesIO(data := archive({"a": b"data", "b.zip": b"XYZ"}))) as kit:
        with pytest.raises(ValueError):
            rebuild._range(data, kit.getinfo("a"))
        start, end = rebuild._range(data, kit.getinfo("b.zip"))
        assert data[start:end] == b"XYZ"


@pytest.mark.parametrize("number", tuple(rebuild.catalog.SERIES))
def test_published_rebuild_inputs_must_match_previous_and_current_catalog(number):
    release = rebuild.catalog.SERIES[number]
    old, new = (rebuild._pins(r) for r in (release.previous, release))
    assert len(old) == 6 and set(old) == set(new)
    assert not set(old.values()).intersection(new.values())
