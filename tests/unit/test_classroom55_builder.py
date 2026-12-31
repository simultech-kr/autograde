"""Single-device selection, immutable transfers and integration across the .55 handoff."""

import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_classroom55 as build
from scripts.classroom55 import pages, selector
from scripts.portal_intake import catalog


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    target, edition = "macos-arm64", "standard"
    build.catalog.install(edition, target, 55)
    folder = root / f"Autograde-Server-{build.VERSION}"
    folder.mkdir()
    monkeypatch.setattr(
        build, "assemble", lambda *args: {"a": b"content", "other/example": b"test-1"}
    )
    return root, root / "product", {"target": target, "edition": edition}


def test_single_bundle_needs_no_extra_update_files(sample):
    media, out, opts = sample
    first = build.build(media, out, **opts)
    checked = build.build(media, out, **opts, check=True)
    assert dict(first, checked=True) == checked
    assert (
        not first["signed"]
        and not first["production_approved"]
        and first["internal_only"]
    )
    assert len(first["files"]) == 1
    file = next(out.glob("*.zip"))
    assert build.digest(file.read_bytes()) == first["files"][file.name]["sha256"]
    text = (out / "START.html").read_text()
    assert build.release.UPDATE not in text and "갱신 파일이 없습니다" in text
    assert not (out / "Autograde-Receive.pyz").exists()
    assert json.loads((out / "manifest.json").read_bytes())["files"] == first["files"]
    with pytest.raises(ValueError):
        build.build(media, out, **opts)
    assert build.build(media, out, **opts, check=True) == checked


@pytest.mark.parametrize(
    "mode",
    [
        "stray",
        "trailing",
        "symlink",
        "hardlink",
        "checksum",
        "manifest",
        "page",
        "rename",
    ],
)
def test_review_rejects_mutation(sample, mode):
    media, out, opts = sample
    build.build(media, out, **opts)
    file = next(out.glob("*.zip"))
    if mode == "stray":
        (out / "private.csv").write_text("dummy")
    if mode == "trailing":
        with file.open("ab") as stream:
            stream.write(b"unreviewed")
    if mode == "symlink":
        file.symlink_to(file.rename(media / "alias"))
    if mode == "hardlink":
        os.link(file, media / "outside")
    if mode == "checksum":
        (out / "SHA256SUMS").write_text("changed")
    if mode == "manifest":
        (out / "manifest.json").write_text("{}")
    if mode == "page":
        (out / "START.html").write_text("changed")
    if mode == "rename":
        file.rename(out / "wrong.zip")
    with pytest.raises((OSError, ValueError)):
        build.build(media, out, **opts, check=True)


@pytest.mark.parametrize(
    "target,edition",
    [
        ("windows", "standard"),
        ("ubuntu-amd64", "admin"),
        ("../", "google"),
        ("", "google"),
    ],
)
def test_reject_invalid_device(tmp_path, target, edition):
    with pytest.raises(ValueError):
        build.build(tmp_path, tmp_path / "output", target=target, edition=edition)
    assert not (tmp_path / "output").exists()


def test_failing_update_dependency_does_not_publish_partial_files(sample):
    media, out, opts = sample
    with pytest.raises((ValueError, OSError)):
        build.build(media, out, with_update=True, **opts)
    assert not out.exists() and not list(media.glob(".ag-receive-*"))


def test_source_zip_verifies_before_reading(tmp_path):
    file = tmp_path.resolve() / "server.zip"
    files = {"setup": b"a"}
    files["SHA256SUMS"] = build.sums(files)
    build.output_zip(file, files)
    digest = build.digest(file.read_bytes())
    assert build.members(file, digest, files, 4096) == files
    for pin, names in [("0" * 64, files), (digest, {"setup"})]:
        with pytest.raises(ValueError):
            build.members(file, pin, names, 4096)
    file.unlink()
    files["SHA256SUMS"] = b"wrong"
    build.output_zip(file, files)
    with pytest.raises(ValueError):
        build.members(file, build.digest(file.read_bytes()), files, 4096)


def test_selector_never_links_an_incomplete_pair():
    data = {
        f"{build.NAME}-standard-macos-arm64.zip": {
            "target": "macos-arm64",
            "edition": "standard",
            "kind": "install",
            "bytes": 100,
            "sha256": "e" * 64,
        }
    }
    assert selector.render(data)
    other = {"update.zip": {"kind": "update", "bytes": 100, "sha256": "d" * 64}}
    with pytest.raises(ValueError):
        selector.render(data | other)
    with pytest.raises(ValueError):
        selector.render({"unexpected.zip": next(iter(data.values()))})


def test_pinned_templates_refuse_changed_structure():
    with pytest.raises(ValueError):
        pages.setup(b"<html></html>", "a")
    with pytest.raises(ValueError):
        pages.first_class(b"irrelevant", "standard")
    with pytest.raises(ValueError):
        pages.once("xxy", "x", "y")


@pytest.mark.parametrize("edition", ["google", "standard"])
def test_first_class_does_not_export_operator_controls(edition):
    doc = build.checked(
        build.ROOT / "docs/guide/first-class-55.html", build.CLASS_PIN, 64 << 10
    )
    content = pages.first_class(doc, edition).decode()
    assert 'id="ide"' in content and 'id="ide-instructions"' in content
    assert ('<option value="google">' in content) == (edition == "google")
    assert (
        "unsafe-inline" not in content
        and "connect-src" not in content
        and "default-src 'none'" in content
    )
    assert (
        "api" in content
        and "canonical(" in content
        and "../START.html#classroom" in content
    )


@pytest.mark.parametrize("target", build.guide.TARGETS)
@pytest.mark.parametrize("edition", build.guide.EDITIONS)
def test_real_release_source_pins(target, edition):
    if not os.getenv("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Internal release media not mounted")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    pieces = build.assemble(media, target, edition)
    name = catalog.install(edition, target, 55)
    with ZipFile(catalog.source(media, name, 55)) as archive:
        for original in archive.namelist():
            if original not in ("SHA256SUMS", "START.html"):
                assert pieces["server/" + original] == archive.read(original)
    assert len(pieces) == 18
    assert not any(
        "wheels/" in k or k.endswith(".json") and "review" not in k for k in pieces
    )
    assert b"readonly" in pieces["server/START.html"]
    assert b"Autograde-Setup.pyz install" not in pieces["server/START.html"]
    assert pieces["SHA256SUMS"] == build.sums(pieces)
    assert len([k for k in pieces if k.startswith("grader/")]) == 1
    assert b"SPEC = None" not in pieces["check.py"]
    assert b"../START.html#install" in pieces["server/START.html"]
