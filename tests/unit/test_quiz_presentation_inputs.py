"""A source-only rebuild must not rely on the issuer's Python path or released slides."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import build_quiz_faculty as deck, build_quiz_room as room
from scripts import quiz_presentation_inputs as sources
from scripts.python_source_4930 import write_new


@pytest.fixture
def isolated(tmp_path):
    root = tmp_path.resolve() / "시연 자료"
    files = sources.collect()
    write_new(root, files)
    return root


def test_presentation_only_uses_reviewed_inputs(isolated, monkeypatch):
    files = sources.collect()
    assert len(files) == 30
    assert sum(path.endswith(".png") for path in files) == 6
    assert sum(path.endswith("/report.json") for path in files) == 4
    assert all(name.startswith(("scripts/", "docs/operations/evidence/")) for name in files)
    assert not any(name.endswith(("/CHECK.json", "/README.md", ".zip", ".tar.gz", ".whl", deck.NAME))
                   for name in files)
    (isolated / sources.MANIFEST).write_bytes((sources.ROOT / sources.MANIFEST).read_bytes())
    (isolated / "scripts/quiz_handoff/roster.csv").write_bytes(b"synthetic,not a build input")
    (isolated / "scripts/__init__.py").write_text("raise ValueError()")
    monkeypatch.setattr(sources, "ROOT", isolated)
    assert sources.collect() == files


@pytest.mark.parametrize("mutation", ["manifest", "code", "screen", "trace", "report", "symlink"])
def test_edited_inputs_rejected_even_if_other_sources_valid(isolated, monkeypatch, mutation):
    (isolated / sources.MANIFEST).write_bytes((sources.ROOT / sources.MANIFEST).read_bytes())
    changes = {
        "manifest": sources.MANIFEST,
        "code": "scripts/build_quiz_faculty.py",
        "screen": "docs/operations/evidence/python-compact-mac-113/student-score-100.png",
        "trace": "scripts/quiz_handoff/explore.js",
        "report": "scripts/distribution_inputs/classroom-4944/workers4/standard/report.json",
        "symlink": "scripts/quiz_handoff",
    }
    selected = isolated / changes[mutation]
    if mutation == "symlink":
        selected.rename(isolated / "moved")
        selected.symlink_to(isolated / "moved", target_is_directory=True)
    else:
        selected.write_bytes(selected.read_bytes() + b" ")
    monkeypatch.setattr(sources, "ROOT", isolated)
    with pytest.raises(ValueError):
        sources.collect()


def test_validate_both_pairs_before_parsing_any_report(isolated, monkeypatch):
    base = isolated / "scripts/distribution_inputs/classroom-4944"
    (base / "workers8/google/report.json").write_bytes((base / "workers8/standard/report.json").read_bytes())
    with monkeypatch.context() as patch:
        patch.setattr(json, "loads", lambda *_: pytest.fail("read an unverified set"))
        with pytest.raises(ValueError, match="원본"):
            deck._timings(base)


def test_lightweight_form_matches_full_ubuntu_validation(isolated):
    base = isolated / "scripts/distribution_inputs/classroom-4944"
    expected = {}
    for record in room.load_measurements([base / "workers4", base / "workers8"]):
        edition, arch, workers = room.field_briefing.identity(record, target=44)
        assert arch == "aarch64"
        metrics = record["runs"][0]["web_capacity"]
        expected[edition, workers] = [metrics["first_visible_seconds"]["max"], metrics["final_visible_seconds"]["max"]]
    assert deck._timings(base) == expected


def build(isolated, script, *args):
    # The current directory has neither builders nor imports from the checkout.
    return subprocess.run([sys.executable, "-ISB", isolated / "scripts" / script, *args],
                          cwd=isolated.parent, env={"PATH": os.environ["PATH"], "HOME": str(isolated.parent)},
                          capture_output=True, timeout=60)


def test_cli_generates_reviewed_handout_without_checkout_or_server(isolated):
    path = isolated.parent / deck.NAME
    result = build(isolated, "build_quiz_faculty.py", path)
    assert result.returncode == 0, result.stderr
    assert sha256(path.read_bytes()).hexdigest() == sources.FACULTY_SHA256
    before = path.read_bytes()
    assert build(isolated, "build_quiz_faculty.py", path).returncode
    assert path.read_bytes() == before


def test_packages_match_when_only_institution_folder_supplied(isolated):
    path = isolated.parent / (deck.tour.NAME + ".zip")
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", sources.ROOT.parent / "output"))
    folder = root / "Autograde-Python-Institution-R10.49.44"
    if not folder.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("The two institution archives are a separate verified input")
    output = isolated.parent / "별도 서버 빌드"
    files = {key: (folder / key).read_bytes() for key in deck.tour.PINS}
    write_new(output, files)
    result = build(isolated, "pack_quiz_classroom.py", "--server", output, "--output", path)
    assert result.returncode == 0, result.stderr
    assert sha256(path.read_bytes()).hexdigest() == sources.SETUP_SHA256
    stale = output / "server/google.tar.gz"
    stale.write_bytes((output / "server/standard.tar.gz").read_bytes())
    path.unlink()
    assert build(isolated, "pack_quiz_classroom.py", "--server", output, "--output", path).returncode
    assert not path.exists()
