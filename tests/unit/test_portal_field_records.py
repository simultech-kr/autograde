"""Validate the four reviewed .49 guest records, including both school entry points."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_portal_room as room
    from scripts.publication_field_runner import LAB_RUNNER
    from scripts.field_briefing import identity
    from scripts.portal_update import lab_release
    media = run_path(str(ROOT / "tests/isolated/check_transfer_media.py"))
finally:
    sys.path.pop(0)

ASSETS = ROOT / "docs/testing/assets/field49"
PAIRS = [ROOT / f"scripts/distribution_inputs/classroom-4949/workers{count}" for count in (4, 8)]


def test_measurements_are_for_this_build_with_both_editions_and_pool_sizes():
    page = room.measurement_page(PAIRS, target=49)
    assert page == room.measurement_page(PAIRS[::-1], target=49)
    assert "Ubuntu 24.04 ARM64 가상 머신".encode() in page
    assert b"R10.49.49" in page and b"R10.49.48" not in page
    rows = room.load_measurements(PAIRS, target=49)
    assert {row["started_utc"] for row in rows} == set(room.LAB_SAMPLE_TIMES)
    assert len(set(room.LAB_SAMPLE_TIMES)) == 4
    assert {identity(row, target=49) for row in rows} == {
        (edition, "aarch64", workers) for edition in ("standard", "google") for workers in (4, 8)}
    for row in rows:
        assert row["runner_sha256"] == LAB_RUNNER
        assert row["passed"] and row["synthetic"] and row["production_approved"] is False
        assert all(row["runs"][0]["checks"].values())
        m = row["runs"][0]["web_capacity"]
        assert m["students"] == m["previous_verified"] == m["verified_logouts"] == 20
        assert m["web_submissions"] == m["portal_results"] == m["submissions"] == 40
        assert m["improved"] == m["regressed"] == 10
        assert m["guidance"]["retained"] == m["restore"]["verified_latest"] == 20
        assert m["replays"] == 8 and m["practice_downloads"] == 20 and m["cross_student_denials"] == 1
        assert m["retries"] == {"web_429": 0, "web_busy": 0}
        assert all(0 < m[f"{wave}_receipt_seconds"]["max"] <= m[f"{wave}_visible_seconds"]["max"] <= 30
                   for wave in ("first", "final"))


def test_guest_reports_and_offline_comparison_are_the_recorded_samples():
    for pool, directory in zip((4, 8), PAIRS, strict=True):
        lines = (ASSETS / f"ubuntu-{pool}.txt").read_text().splitlines()
        assert lines[-3:] == ["FINISHED", "[VM] trial result 0", "STOP"]
        for edition in ("standard", "google"):
            source = directory / edition / "report.json"
            assert f"START {edition} workers={pool}" in lines
            assert f"{sha256(source.read_bytes()).hexdigest()}  {edition}/report.json" in lines
    comparison = json.loads((ASSETS / "comparison.json").read_bytes())
    assert comparison["first_and_final"] and comparison["workers"] == [4, 8]
    assert comparison["print_pages"] == 1 and comparison["external_requests"] == 0
    assert not comparison["production_approved"]


def test_cannot_issue_the_same_pair_twice_or_an_unrecognized_example(monkeypatch):
    with pytest.raises(ValueError):
        room.measurement_page([PAIRS[0]] * 2, target=49)
    with pytest.raises(ValueError):
        room.measurement_page(PAIRS, target=48)
    monkeypatch.setattr(room, "LAB_SAMPLE_TIMES", room.LAB_SAMPLE_TIMES[1:])
    with pytest.raises(ValueError, match="예시 시각"):
        room.measurement_page(PAIRS, target=49)


def test_operator_readiness_is_separate_from_the_manual_checklist_and_earlier_kit():
    old = room.issued.operator_page(release=room.RELEASE)
    assert b'roomReadiness' not in old
    for pin in (None, "a" * 64):
        html = room.issued.operator_page(release=room.LAB, direct_hash=pin).decode()
        assert html.count('id="readiness"') == 1 and "@@" not in html
        assert html.count("roomReadiness.time(delay, data.started_utc);") == 1
        assert html.count("roomReadiness.time(null);") == 1
        assert all(html.count(stamp) == 1 for stamp in room.LAB_SAMPLE_TIMES)
        assert "production_approved: false" in html
        assert "개발팀 예시입니다" in html and "현재 시험 분반과 두 좌석" in html


def test_released_media_matches_real_workload_and_all_local_website_inputs():
    proof = json.loads((ASSETS / "matching.json").read_bytes())
    assert proof["version"] == room.LAB.version and proof["production_approved"] is False
    assert {Path(p).name for p in proof["changed"]} == {"README.md","START.html","RESULTS.html","SHA256SUMS"}
    name = room.LAB.name
    files = proof["members"]
    assert files[name + "/START.html"] == sha256(room.issued.operator_page(release=room.LAB)).hexdigest()
    assert files[name + "/README.md"] == sha256(room.LAB.guide("room")).hexdigest()
    assert files[name + "/RESULTS.html"] == sha256(room.measurement_page(PAIRS, target=49)).hexdigest()
    for cpu in ("amd64","arm64"):
        payload = proof["components"][cpu]
        assert files[f"{name}/{cpu}/{name}-{cpu}.zip"] == room.LAB_KITS[cpu]
        assert payload["QA3.pyz"] == LAB_RUNNER
        for ed, pin in lab_release.ARCHIVES.items():
            assert payload[f"server/{ed}.tar.gz"] == pin
        before = dict(files)
        before[f"{name}/{cpu}/{name}-{cpu}.zip"] = room.KITS[cpu]
        with pytest.raises(ValueError):
            media["compare"](before, files, release=room.LAB)
    desk = json.loads((ASSETS / "desk.json").read_bytes())
    assert desk["embedded"] == files[name + "/START.html"]
    assert desk["direct"] == sha256(room.issued.operator_page(release=room.LAB, direct_hash=proof["final_sha256"])).hexdigest()
    assert desk["operator_zip"] and not desk["official_approval"] and desk["samples_excluded"]
    assert desk["revoked_after_change"] and desk["late_blocked"] and not desk["external_requests"]


def test_amd64_restored_both_editions_of_the_issued_media_without_claiming_hardware_use():
    record = json.loads((ASSETS / "restore.json").read_bytes())
    proof = json.loads((ASSETS / "matching.json").read_bytes())
    assert record["field_sha256"] == proof["final_sha256"]
    assert record["release"] == room.LAB.version
    assert record["amd64_kit_sha256"] == room.LAB_KITS["amd64"]
    assert record["runner_sha256"] == LAB_RUNNER
    assert record["ok"] and record["synthetic"] and record["emulated"]
    assert not any(record[key] for key in (
        "production_approved", "native_amd64_tested", "external_google_account_tested"))
    lines = (ASSETS / "emulated.txt").read_text().splitlines()
    payloads = [json.loads(line) for line in lines if line.startswith("{")]
    assert {p["edition"] for p in payloads} == set(lab_release.ARCHIVES)
    assert "Rejected Google bundle in standard edition" in lines
    for p in payloads:
        ed = p["edition"]
        assert p["release"] == record["release"] and p["mode"] == "verify-only"
        assert p["target"] == "ubuntu-amd64" and p["sha256"] == record["offline_sha256"][ed]
        run = record["editions"][ed]
        assert run["archive"] == lab_release.ARCHIVES[ed]
        assert run["host"]["submissions"] == run["ubuntu"]["scores"] == [60, 100]
        assert run["host"]["previous_best"] == run["ubuntu"]["previous_best"] == 60
        assert run["host"]["teacher_score_delta"] == 40
        assert run["ubuntu"]["restored"] and run["ubuntu"]["submission_ids_erased"]
        assert run["ubuntu"]["peer_refusals"] == 2 and run["ubuntu"]["network"] == "none"
