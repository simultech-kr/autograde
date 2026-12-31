"""Detect mislabelled sample files, cross-edition trials and stale operator screens."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import runpy
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
old_path = sys.path[:]
try:
    proof = runpy.run_path(str(ROOT / "tests/isolated/check_draft_delivery.py"))
finally:
    sys.path[:] = old_path
room = proof["room"]
issued = proof["issued"]


def test_two_trial_pairs_have_separate_faculty_totals():
    records = room.load_measurements(proof["CURRENT"])
    result = proof["actual_measures"](records)
    assert result["all_editions"]["portal_results"] == 160
    assert result["all_editions"]["replays"] == 32
    assert result["faculty_standard_only"]["portal_results"] == 80
    for stage in ("visible", "receipt"):
        assert result["faculty_standard_only"]["longest_" + stage] == max(
            r["runs"][0]["web_capacity"][w + "_" + stage + "_seconds"]["max"]
            for r in (records[0], records[2]) for w in ("first", "final"))
    for mixed in (records[:2], records[::-1], records[:2] * 2, [records[i] for i in (1,0,2,3)]):
        with pytest.raises(ValueError):
            proof["actual_measures"](mixed)


def test_no_forged_boot_pairs(tmp_path):
    first, second = proof["CURRENT"]
    root = tmp_path.resolve()
    for edition, src in (("google", first), ("standard", second)):
        (root / edition).mkdir()
        shutil.copyfile(src / edition / "report.json", root / edition / "report.json")
    for paths in ([root], [first,first], proof["PRIOR"]):
        with pytest.raises(ValueError):
            room.load_measurements(paths)


@pytest.mark.parametrize("direct_hash", [None, "1" * 64])
def test_trial_reader_limited_to_start_html_of_new_room(direct_hash):
    def screen(release):
        return issued.operator_page(release=release, direct_hash=direct_hash).decode()
    page = screen(room.RELEASE)
    assert page.count('id="trial-file"') == 1
    assert 'id="trial-file"' not in screen(room.previous.RELEASE)
    assert "R10.49.41" in page and "/* VALIDATE_REPORT */" not in page
    for tag in ("script", "style"):
        source = page.split("<" + tag + ">")[1].split("</" + tag + ">")[0]
        assert "'sha256-" + b64encode(sha256(source.encode()).digest()).decode() + "'" in page
    for pin in proof["DRAFT"].values():
        assert pin in page


def test_leaked_instructor_file_is_rejected(tmp_path):
    base = ROOT.parent / "output"
    bundle = base / "Autograde-Python-Score-Exercises-1.0"
    tool = base / proof["demo"].WORKSHOP[0]
    if not bundle.is_dir() or not tool.is_file():
        pytest.skip("Requires delivered .41 Python exercise files")
    fixtures = {"workshop.html": tool.read_bytes()}
    assert proof["check_exercises"](bundle, fixtures)["downloads"] == 66
    copy = tmp_path / "kit"
    shutil.copytree(bundle, copy)
    extra = copy / "student" / "instructor.zip"
    shutil.copyfile(next((copy / "instructor").glob("*.zip")), extra)
    with pytest.raises(ValueError, match="student files"):
        proof["check_exercises"](copy, fixtures)
    extra.unlink()
    starter = next((copy / "student").glob("*-starter.zip"))
    starter.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Starter mismatch"):
        proof["check_exercises"](copy, fixtures)
