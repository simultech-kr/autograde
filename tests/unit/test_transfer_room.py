"""A field observation, a measured server run and an institutional sign-off are separate."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_faculty_brief as brief, build_performance_room as previous
from scripts import build_publication_room as issued, build_transfer_room as room
from scripts.classroom_transfer_policy import TRANSFER

INPUTS = Path(room.__file__).parent / "distribution_inputs"
CURRENT = [INPUTS / "classroom-4940" / name for name in ("trial40", "repeat40")]
PRIOR = [INPUTS / "classroom-4939" / name for name in ("trial39", "repeat39")]


def payload(page, key):
    return json.loads(page.split(f'id="{key}">'.encode())[1].split(b"</script>")[0])


@pytest.mark.parametrize("direct", [True, False])
def test_operator_panel_and_command_are_bound_to_the_same_release(tmp_path, direct):
    path = tmp_path / "check.py"
    path.write_bytes(issued.command(direct=direct, release=room.RELEASE))
    program = runpy.run_path(str(path))
    assert program["VERSION"] == room.VERSION == "R10.49.40"
    assert program["BUNDLES"] == issued.room.BUNDLES
    assert program["KITS"] == room.KITS
    assert previous.VERSION.encode() not in path.read_bytes()
    assert b"autograde-test-40-" in path.read_bytes()
    assert not set(room.KITS.values()).intersection(previous.KITS.values())
    page = issued.operator_page(direct_hash="a" * 64 if direct else None, release=room.RELEASE)
    assert b"@@" not in page and b"default-src 'none'" in page
    assert room.VERSION.encode() in page and previous.VERSION.encode() not in page
    assert ((room.NAME + ".zip").encode() in page) == direct
    assert b'production_approved: false' in page and b'id="field"' in page
    assert b'localStorage' not in page and b'sessionStorage' not in page
    assert b'id="field"' not in issued.operator_page(release=previous.RELEASE)
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page


@pytest.mark.parametrize("arch", ("amd64", "arm64"))
def test_both_editions_use_the_release_archives_for_each_platform(arch):
    guide = room.RELEASE.guide(arch).decode()
    assert "field-40" in guide and "autograde-test-40-" in guide
    assert "START.html#field" in room.RELEASE.guide("room").decode()
    assert all(pin in guide for pin in (*TRANSFER.values(), *issued.room.BUNDLES[arch].values()))
    with ZipFile(BytesIO(issued.field.preparation(40, arch=arch))) as kit:
        for file in ("classroom.py", "__main__.py"):
            assert issued.field.pack._literal(kit.read(file), "SERVERS") == TRANSFER
            assert issued.field.pack._literal(kit.read(file), "RUNNER") == issued.RUNNER
        assert previous.VERSION.encode() not in kit.read("START.html")


def test_empty_handout_has_no_previous_or_developer_results():
    page = room.measurement_page([])
    assert payload(page, "examples") == []
    assert b'<details id="instructions" hidden>' in page
    assert previous.VERSION.encode() not in page
    with pytest.raises(ValueError):
        room.measurement_page([], PRIOR)


def test_room_keeps_prior_timings_out_of_the_new_results_and_faculty_sheet():
    page = room.measurement_page(CURRENT, PRIOR)
    current = room.load_measurements(CURRENT)
    assert payload(page, "examples") == sorted(current, key=lambda r: r["started_utc"])
    refs = payload(page, "config")["baseline"]
    assert set(refs) == {"standard-4", "google-4"} and all(len(group) == 2 for group in refs.values())
    handout = brief.handout(CURRENT, target=40)
    assert handout == brief.handout(CURRENT[::-1], target=40)
    assert "80건 중 80건" in handout and "새 분반" in handout
    assert previous.VERSION not in handout and room.VERSION in handout
    for stage in ("receipt", "visible"):
        waits = [r["runs"][0]["web_capacity"][f"{wave}_{stage}_seconds"]["max"]
                 for r in current if r["kit_sha256"] == TRANSFER["standard"]
                 for wave in ("first", "final")]
        assert len(waits) == 4 and f"{max(waits):.3f}초" in handout


def test_rejects_a_mixed_boot_changed_worker_count_and_modified_raw_bytes(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    for index, edition in enumerate(("standard", "google")):
        (folder / edition).mkdir()
        (folder / edition / "report.json").write_bytes((CURRENT[index] / edition / "report.json").read_bytes())
    with pytest.raises(ValueError, match="승인"):
        room.load_measurements([folder])
    original = (CURRENT[0] / "google/report.json").read_bytes()
    (folder / "google/report.json").write_bytes(original + b" ")
    with pytest.raises(ValueError, match="승인"):
        room.load_measurements([folder])
    (folder / "google/report.json").write_bytes(original)
    with pytest.raises(ValueError, match="승인"):
        room.load_measurements([folder, CURRENT[0]])
    monkeypatch.setattr(room, "MEASUREMENTS", {k: 8 for k in room.MEASUREMENTS})
    with pytest.raises(ValueError, match="작업자"):
        room.load_measurements([folder])


def test_old_measurements_cannot_be_labeled_as_current_or_used_as_a_new_baseline():
    with pytest.raises(ValueError, match="승인"):
        brief.handout(PRIOR, target=40)
    with pytest.raises(ValueError, match="승인"):
        room.measurement_page(CURRENT, CURRENT)
    with pytest.raises(ValueError, match="승인"):
        room.measurement_page(PRIOR)


def test_only_operating_notes_and_checksums_may_change_after_trial():
    compare = runpy.run_path(str(Path(__file__).parents[1] / "isolated/check_transfer_media.py"))["compare"]
    results = room.NAME + "/RESULTS.html"
    for name in ("__main__.py", room.NAME + "/check-lab.py", room.NAME + "/amd64/START.html",
                 room.NAME + "/offline/standard/ubuntu-arm64.zip"):
        before = {name: "same", results: "empty"}
        assert compare(before, {name: "same", results: "measured"}) == [results]
        for wrong in ({name: "modified", results: "empty"}, {results: "empty"}, {**before, "extra": "new"}):
            with pytest.raises(ValueError, match="구성품"):
                compare(before, wrong)
