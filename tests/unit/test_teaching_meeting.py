"""Faculty meeting handoff preserves the approved lab, correctly routes the two-pupil workbook."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from scripts import build_teaching_meeting as meeting


ISSUED = (Path(__file__).resolve().parents[3] / "output" / "Autograde-Python-Faculty-R10.49.41"
          / f"{meeting.NAME}.zip")
requires_release = pytest.mark.skipif(not ISSUED.is_file(), reason="needs the private .41 faculty ZIP")


def test_no_staging_before_pin_or_existing_destination_check(tmp_path):
    wrong = tmp_path / "unverified.zip"
    wrong.write_bytes(b"not the issued faculty handoff")
    out = tmp_path / "meeting"
    with pytest.raises(ValueError, match="R10.49.41"):
        meeting.build(wrong, out)
    assert not out.exists()
    out.mkdir()
    (out / "note").write_bytes(b"do not replace")
    with pytest.raises(FileExistsError):
        meeting.build(wrong, out)
    assert (out / "note").read_bytes() == b"do not replace"
    link = tmp_path / "alias"
    link.symlink_to(wrong)
    with pytest.raises(OSError):
        meeting.build(link, tmp_path / "another")


def test_meeting_does_not_rewrite_the_trial_measurements_or_relax_offline_policy():
    from scripts import build_teaching_demo

    source = build_teaching_demo._render_panel(
        41, {"first": {"visible": 31.654}, "final": {"visible": 29.011}}, count=2,
    )
    landing = meeting.landing(source).decode()
    assert re.search(r"const trials = (.*);", landing)[1] == re.search(
        r"const trials = (.*);", source.decode())[1]
    assert "default-src 'none'" in landing and "connect-src 'none'" in landing
    for tag in ("style", "script"):
        code = landing.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        assert "sha256-" + b64encode(sha256(code).digest()).decode() in landing
    assert "수업 점검 → 수업 시작" in landing
    assert "990004" in landing and "990003" in landing
    assert 'id="excel" hidden' in landing
    assert "byId('excel').hidden = lesson !== 'basic'" in landing
    with pytest.raises(ValueError):
        meeting.landing(source.replace("학생 관점".encode(), b"!"))


@requires_release
def test_issued_copy_only_changes_start_and_grade_guidance(tmp_path):
    out = tmp_path / "presentation"
    digest = meeting.build(ISSUED, out)
    package = out / f"{meeting.NAME}.zip"
    assert sha256(package.read_bytes()).hexdigest() == digest
    assert package.with_suffix(".zip.sha256").read_text() == f"{digest}  {package.name}\n"
    site = out / meeting.NAME
    with ZipFile(package) as new, ZipFile(ISSUED) as old:
        assert sorted(old.namelist()) == new.namelist()
        changed = set()
        for entry in new.namelist():
            data = new.read(entry)
            assert (out / entry).read_bytes() == data
            if data != old.read(entry):
                changed.add(Path(entry).name)
        assert changed == {"START.html", "scores.html", "SHA256SUMS"}
    for line in (site / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split("  ")
        assert sha256((site / name).read_bytes()).hexdigest() == expected
    guide = (site / "scores.html").read_text(encoding="utf-8")
    assert b64encode((site / "score-input.xlsx").read_bytes()).decode() in guide
    assert 'href="START.html#class-scores"' in guide
    assert all(k in guide for k in ("990001", "990002", "990003", "990004", "기본 수업"))
    assert sha256(ISSUED.read_bytes()).hexdigest() == meeting.ISSUED
