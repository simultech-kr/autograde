"""Internal trial assembly and verification fail closed without modifying a prior delivery."""
from pathlib import Path
import os
import sys

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Internal server distribution uses POSIX", allow_module_level=True)

from scripts import build_portal_trial as trial

MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", trial.ROOT.parent / "output")).resolve()


def test_reviewed_guide_and_manifest():
    assert trial.catalog.version(trial.NUMBER) == trial.spec.VERSION
    assert trial.verified(trial.GUIDE, trial.GUIDE_PIN, 64 << 10)
    assert trial.spec.VERSION.encode() in trial.GUIDE.read_bytes()
    assert trial.catalog.expected(trial.NUMBER) == trial.spec.DELIVERIES


@pytest.mark.parametrize("kind", ["old", "truncated", "unknown"])
def test_changed_server_input_never_unpacks_or_exposes_half_a_kit(tmp_path, kind):
    root = tmp_path.resolve()
    source = root / "input"
    source.mkdir()
    output = root / "delivery"
    update = source / (trial.spec.UPDATE if kind == "truncated" else
                       trial.catalog.update(53) if kind == "old" else "other.zip")
    update.write_bytes(b"bad")
    with pytest.raises(ValueError):
        trial.assemble(source, output, update=update)
    assert list(root.iterdir()) == [source]
    assert update.read_bytes() == b"bad"


def test_no_ambiguous_or_dangerous_destinations(tmp_path):
    root = tmp_path.resolve()
    source = root / "input"
    source.mkdir()
    update = source / trial.spec.UPDATE
    for options in ({}, dict(preview=source, update=update)):
        with pytest.raises(ValueError):
            trial.assemble(source, root / "output", **options)
    for target in (root, source, source / "nested"):
        with pytest.raises(ValueError):
            trial.assemble(source, target, update=update)
    assert not list(source.iterdir())


def test_failure_during_build_cannot_replace_existing_files(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    source = root / "source"
    source.mkdir()
    output = root / "new"

    def fail(media, preview, kits, release_number):
        assert release_number == trial.NUMBER
        kits.mkdir()
        (kits / "partial.zip").write_bytes(b"partial")
        raise ValueError("example failure")

    monkeypatch.setattr(trial.compact, "build", fail)
    with pytest.raises(ValueError, match="example failure"):
        trial.assemble(source, output, preview=source)
    assert list(root.iterdir()) == [source]
    output.mkdir()
    (output / "original").write_bytes(b"keep")
    with pytest.raises(ValueError):
        trial.assemble(source, output, preview=source)
    assert (output / "original").read_bytes() == b"keep"


@pytest.mark.parametrize("kind", ["Server", "Guide", "Portal-Update", "Intake", "Review"])
def test_incomplete_set_cannot_pass(tmp_path, kind):
    folder = trial.folder(tmp_path, kind)
    folder.mkdir()
    with pytest.raises((OSError, ValueError)):
        trial.check(tmp_path.resolve())


def test_actual_media_matches_the_same_reviewed_candidate(tmp_path):
    if not trial.folder(MEDIA, "Guide").exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply institutional .54 trial media")
    summary = trial.check(MEDIA)
    assert summary["verified_artifacts"] == 7 and summary["review_pending"] == 43
    assert not any(summary[k] for k in ("production_approved", "signed", "redistribution_approved"))
    trial.recover(trial.folder(MEDIA, "Portal-Update") / trial.spec.UPDATE, tmp_path.resolve())
    for edition, pin in trial.spec.ARCHIVES.items():
        assert trial.verified(tmp_path.resolve() / f"Autograde-Operations-{edition}-trial.tar.gz", pin, 16 << 20)
