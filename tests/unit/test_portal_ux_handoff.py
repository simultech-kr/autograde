"""Small offline fixtures exercise the production handoff before copying any large media."""
from hashlib import sha256
from pathlib import Path
import os
import sys
import subprocess

import pytest

from scripts import build_portal_ux_handoff as kit
from scripts import build_portal_evidence as evidence
from scripts.portal_inventory import medium


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    files = base / "input"
    files.mkdir()
    for item, name in kit.NAMES.items():
        parent = files if item == "OPERATOR" else files / Path(name).stem
        parent.mkdir(exist_ok=True)
        data = item.encode()
        (parent / name).write_bytes(data)
        monkeypatch.setitem(kit.PINS, item, digest(data))
    (files / "private-notes.txt").write_bytes(b"never copy")
    stubs = "".join(f'<a href="@@{key}@@"></a>' for key in (*kit.NAMES, "SUMS"))
    template = base / "landing.html"
    template.write_text(kit.UX_RELEASE + stubs)
    monkeypatch.setattr(kit, "TEMPLATE", template)
    monkeypatch.setattr(kit, "TEMPLATE_SHA", digest(template.read_bytes()))
    return files, base / "review"


def test_desk_collects_only_five_pinned_archives_and_instructions(sample):
    src, out = sample
    sig = kit.assemble(src, out)
    assert {f.name for f in out.iterdir()} == {"START.html", "SHA256SUMS", *kit.NAMES.values()}
    assert sig == kit.check(out) == digest((out / "SHA256SUMS").read_bytes())
    assert (out / kit.UX_OPERATOR).stat().st_ino != (src / kit.UX_OPERATOR).stat().st_ino
    assert all(f.stat().st_nlink == 1 for f in out.iterdir())
    assert all(not f.stat().st_mode & 0o077 for f in out.glob("*.zip"))
    with pytest.raises(ValueError):
        kit.assemble(src, out)
    assert sig == kit.check(out)


@pytest.mark.parametrize("fault", ["extra", "missing", "changed", "wrong_edition", "guide", "sums", "alias", "hard"])
def test_recheck_validates_manifest_and_files_against_independent_values(sample, fault):
    src, out = sample
    kit.assemble(src, out)
    operator = out / kit.UX_OPERATOR
    if fault == "extra":
        (out / "report.json").write_text("{}")
    elif fault == "missing":
        operator.unlink()
    elif fault == "changed":
        operator.write_bytes(b"0PERATOR")
        # Even a recomputed local checksum cannot authorize a new package.
        sums = out / "SHA256SUMS"
        sums.write_text(sums.read_text().replace(kit.PINS["OPERATOR"], digest(b"0PERATOR")))
    elif fault == "wrong_edition":
        operator.rename(out / kit.UX_OPERATOR.replace(".50", ".49"))
    elif fault == "guide":
        (out / "START.html").write_text("unreviewed")
    elif fault == "sums":
        (out / "SHA256SUMS").write_bytes(b"")
    else:
        operator.unlink()
        (operator.symlink_to if fault == "alias" else operator.hardlink_to)(src / kit.UX_OPERATOR)
    with pytest.raises(ValueError):
        kit.check(out)


@pytest.mark.parametrize("fault", ["link", "wrong_edition", "missing", "template", "resource"])
def test_incomplete_handoff_is_never_published(sample, monkeypatch, fault):
    src, out = sample
    operator = src / kit.UX_OPERATOR
    template = kit.TEMPLATE
    if fault == "link":
        operator.rename(src / "alias")
        operator.symlink_to(src / "alias")
    elif fault == "wrong_edition":
        operator.write_bytes(b"earlier release")
    elif fault == "missing":
        name = kit.NAMES["EVIDENCE"]
        (src / Path(name).stem / name).unlink()
    else:
        template.write_text(template.read_text() + '<img src="https://example.invalid/demo">')
        if fault == "resource":
            monkeypatch.setattr(kit, "TEMPLATE_SHA", digest(template.read_bytes()))
    with pytest.raises((OSError, ValueError)):
        kit.assemble(src, out)
    assert not out.exists()
    assert sorted(f.name for f in src.parent.iterdir()) == ["input", "landing.html"]


def test_review_does_not_join_different_field_and_inventory_releases(tmp_path):
    with pytest.raises(ValueError, match="버전"):
        medium.collect(tmp_path, {"release": "R10.49.49"}, [], {}, version="R10.49.50")
    with pytest.raises(ValueError):
        evidence.assemble({"release": "R10.49.50"}, {"release": "R10.49.49"}, {}, {}, {})
    with pytest.raises(ValueError):
        evidence._validate([evidence.ARCHIVE], target="R10.49.50")


@pytest.mark.parametrize("script,options", [
    ("build_portal_evidence", ["--target", "R10.49.49", "--target", "R10.49.50", "--folder", "."]),
    ("build_portal_room", ["--target", "49", "--target", "50", "--source", "old", "--portal", ".", "--bootstrap"]),
])
def test_duplicate_version_is_never_last_wins(tmp_path, script, options):
    dest = tmp_path / "out"
    cmd = [sys.executable, "-ISB", kit.ROOT / "scripts" / f"{script}.py", *options, "--output", dest]
    result = subprocess.run(cmd, capture_output=True, timeout=15)
    assert result.returncode == 2 and "한 번만" in result.stderr.decode()
    assert not dest.exists()


def test_issued_handoff():
    parent = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output")).resolve()
    out = parent / ("Autograde-Institution-" + kit.UX_RELEASE)
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not out.exists():
        pytest.skip("Requires local operator, field and review files")
    assert kit.check(out) == digest((out / "SHA256SUMS").read_bytes())
    assert kit.PINS["FIELD"] == medium.MEDIA[kit.UX_RELEASE][1]
    assert kit.PINS["OPERATOR"] == kit.UX_PACKAGES[kit.UX_OPERATOR][3]
    assert len(set(kit.PINS.values())) == len(kit.NAMES) == 5
