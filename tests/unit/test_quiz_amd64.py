"""No Docker required for import isolation and negative tests."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
import tarfile

import pytest


recipe = runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated/check_quiz_amd64.py"))
alias = recipe["private_tag"]
name = "autograde-smoke-" + "a" * 24


def test_temporary_docker_alias_preserves_manifest_and_layers(monkeypatch):
    members = {"index.json": recipe["ORIGINAL"], "manifest.json": recipe["ORIGINAL"],
               "blobs/sha256/manifest": b"unchanged manifest", "blobs/sha256/layer": recipe["ORIGINAL"]}
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as out:
        for member, raw in members.items():
            info = tarfile.TarInfo(member)
            info.size = len(raw)
            out.addfile(info, BytesIO(raw))
    raw = buf.getvalue()
    monkeypatch.setitem(alias.__globals__, "TAR", sha256(raw).hexdigest())
    with tarfile.open(fileobj=BytesIO(alias(raw, name))) as result:
        assert result.getnames() == list(members)
        for key in members:
            expected = members[key] if key.startswith("blobs/") else f"docker.io/library/{name}:offline".encode()
            assert result.extractfile(key).read() == expected
    with pytest.raises(AssertionError):
        alias(raw + b"changed", name)
    with pytest.raises(AssertionError):
        alias(raw, "existing:latest")


def test_existing_docker_image_never_overwritten_or_removed(monkeypatch):
    calls = []

    def occupied(command, **kwargs):
        calls.append(command)
        return recipe["subprocess"].CompletedProcess(command, 0, b"existing-id")

    monkeypatch.setattr(recipe["subprocess"], "run", occupied)
    with pytest.raises(AssertionError):
        with recipe["grader"](["docker"], b"untrusted"):
            pytest.fail("unexpected image import")
    assert len(calls) == 1 and calls[0][1:3] == ["image", "ls"]


def test_unknown_grader_rejected_before_import(monkeypatch):
    calls = []

    def empty(command, **kwargs):
        calls.append(command)
        return recipe["subprocess"].CompletedProcess(command, 0, b"")

    monkeypatch.setattr(recipe["subprocess"], "run", empty)
    with pytest.raises(AssertionError):
        with recipe["grader"](["docker"], b"untrusted"):
            pytest.fail("unexpected image import")
    assert calls and all(c[1:3] == ["image", "ls"] for c in calls)
