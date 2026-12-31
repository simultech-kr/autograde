"""Integrity and cleanup boundaries for the two-edition portal candidate builder."""
from hashlib import sha256
import json
import os
from types import SimpleNamespace

import pytest

from scripts import build_portal_candidate as builder


def tiny_candidate(path):
    pins = {}
    for name, members in (("source", builder.SOURCE), ("portal", builder.MEDIA)):
        folder = path / name
        folder.mkdir(parents=True)
        for member in members:
            (folder / member).write_bytes(member.encode())
        listing = builder._inventory(folder, members)
        (folder / "SHA256SUMS").write_bytes(listing)
        pins[name] = sha256(listing).hexdigest()
    return sha256(builder._json(pins)).hexdigest()


@pytest.mark.parametrize("defect", ("changed", "remove", "extra", "replace-list", "hardlink", "symlink",
                                     "source-link", "unexpected-dir", "wrong-pin"))
def test_check_requires_closed_files_and_independent_pin(tmp_path, defect):
    folder = tmp_path.resolve() / "candidate"
    pin = tiny_candidate(folder)
    assert set(builder.verify(folder, pin)) == {"source", "portal"}
    media = folder / "portal"
    file = media / "START.html"
    unrelated = folder.parent / "protected"
    unrelated.write_bytes(file.read_bytes())
    if defect == "changed":
        file.write_bytes(b"x" * file.stat().st_size)
    elif defect == "remove":
        file.unlink()
    elif defect == "extra":
        (media / "student.csv").write_bytes(b"not for release")
    elif defect == "replace-list":
        file.write_bytes(b"changed")
        (media / "SHA256SUMS").write_bytes(builder._inventory(media, builder.MEDIA))
    elif defect in ("hardlink", "symlink"):
        file.unlink()
        if defect == "hardlink":
            os.link(unrelated, file)
        else:
            file.symlink_to(unrelated)
    elif defect == "source-link":
        (folder / "source").rename(folder.parent / "elsewhere")
        (folder / "source").symlink_to(folder.parent / "elsewhere", target_is_directory=True)
    elif defect == "unexpected-dir":
        (folder / "extra").mkdir()
    else:
        pin = "0" * 64
    with pytest.raises((OSError, ValueError)):
        builder.verify(folder, pin)
    assert unrelated.read_bytes() == b"START.html"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    tools, lab, dest = parent / "tools", parent / "lab.zip", parent / "result"
    tools.mkdir()
    lab.write_bytes(b"lab")
    state = SimpleNamespace(output=dest, tools=tools, lab=lab, actual="a" * 64)

    def export(root, target, expected):
        assert expected == state.actual
        target.write_bytes(b"small")
        return {"source_commit": "b" * 40}

    def pair(work, stage, info, *_):
        (work / "cache").write_bytes(b"temporary")
        if getattr(state, "fail", False):
            raise RuntimeError("failed build")
        if getattr(state, "drift", False):
            state.actual = "f" * 64
        portal = stage / "portal"
        portal.mkdir()
        for name in builder.MEDIA:
            (portal / name).write_bytes(name.encode())
        (portal / "SHA256SUMS").write_bytes(builder._inventory(portal, builder.MEDIA))
        return {"editions": {key: {"zip_sha256": "1" * 64} for key in builder.EDITIONS}}

    monkeypatch.setattr(builder.source, "inspect", lambda root: ({"inputs_sha256": state.actual}, {}))
    monkeypatch.setattr(builder.source, "create", export)
    monkeypatch.setattr(builder, "_build_pair", pair)
    return state


def test_new_candidate_is_verified_before_private_cache_is_removed(setup):
    summary = builder.build(setup.output, setup.actual, setup.tools, setup.lab)
    assert summary["scratch_removed"] and not summary["production_approved"]
    assert summary == json.loads((setup.output / "summary.json").read_bytes())
    builder.verify(setup.output / "candidate", summary["candidate_sha256"])
    assert not list(setup.output.glob("work-*"))
    assert setup.lab.read_bytes() == b"lab"
    with pytest.raises(ValueError):
        builder.build(setup.output, setup.actual, setup.tools, setup.lab)
    builder.verify(setup.output / "candidate", summary["candidate_sha256"])


@pytest.mark.parametrize("cause", ("fail", "drift"))
def test_failed_or_mixed_checkout_never_looks_ready(setup, cause):
    setattr(setup, cause, True)
    with pytest.raises((ValueError, RuntimeError)):
        builder.build(setup.output, setup.actual, setup.tools, setup.lab)
    assert not (setup.output / "candidate").exists()
    assert not (setup.output / "summary.json").exists()
    remaining, = setup.output.glob("work-*/cache")
    assert remaining.read_bytes() == b"temporary"


def test_unreviewed_input_and_linked_or_existing_target_do_not_start_a_build(setup):
    parent = setup.output.parent
    alias = parent / "alias"
    alias.symlink_to(parent, target_is_directory=True)
    for output, pin in ((setup.output, "0" * 64), (setup.lab, setup.actual),
                        (setup.tools, setup.actual), (alias / "result", setup.actual)):
        with pytest.raises(ValueError):
            builder.build(output, pin, setup.tools, setup.lab)
    assert not setup.output.exists() and not list(setup.tools.iterdir())
    assert setup.lab.read_bytes() == b"lab"
