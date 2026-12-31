"""The reviewed screenshots and synthetic exercises must be for the exact delivered bytes."""
import json
from pathlib import Path

import pytest

from scripts import build_site55 as kit


EVIDENCE = Path(__file__).resolve().parents[2] / "docs/testing/assets/campus73"
VERSION, APP = kit.identify(61)
ALLOWED = {"browser.json", "classroom.png", "detail.png", "files.json", "mac-standard.json",
           "mac-google.json", "room-apple.json", "room-linux.json", "regression.json"}


def report(name):
    record = json.loads((EVIDENCE / name).read_bytes())
    assert record["production_approved"] is False
    return record


def test_inventory_matches_standalone_candidate(tmp_path):
    assert {item.name for item in EVIDENCE.iterdir()} == ALLOWED | {"SHA256SUMS"}
    expected = "".join(f"{kit.digest((EVIDENCE / name).read_bytes())}  {name}\n" for name in sorted(ALLOWED))
    assert expected.encode() == (EVIDENCE / "SHA256SUMS").read_bytes()
    release = report("files.json")
    assert release["signed"] is False
    assert release == kit.build(tmp_path.resolve() / "seats", release=61)
    regression = report("regression.json")
    assert regression["passed"] is regression["scratch_removed"] is True
    assert regression["tests"] == 380 and {"site61_room", "site61_guide", "qa_run"} <= set(regression["modules"])


def same_tool(data):
    assert data["release"] == VERSION
    assert data["synthetic"] is True and data["physical_seats"] is False
    pin = report("files.json")["files"][APP]["sha256"]
    assert data.get("tool_sha256", data.get("sha256")) == pin


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_installation_and_replacement_are_bound_to_delivered_server(edition):
    observation = report(f"mac-{edition}.json")
    assert observation["passed"] is observation["scratch_removed"] is True
    result = observation["result"]
    same_tool(result)
    pins = (EVIDENCE.parent / "compact61" / "delivery.sha256").read_text().splitlines()
    server = f"Autograde-Server-{VERSION}-{edition}-macos-arm64.zip"
    assert f'{result["server_sha256"]}  {server}' in pins
    assert result["edition"] == edition and result["platform"] == "macos-arm64"
    assert result["restored"] and result["clean_stops"] == 2 and result["loopback"]
    assert result["new_visit_required"] and result["pair_checked"]
    assert result["external_google_account_tested"] is False
    assert (result["latest"], result["previous_best"]) == (60, 100)
    for key, n in (("fresh", 20), ("replacement", 40)):
        row = result[key]
        assert row["checks_per_seat"] == 10 and row["seats"] == row["passed"] == n
        assert row["missing_detected"] and row["duplicate_refused"] and row["offline_comparison"] and row["number_retry"]


@pytest.mark.parametrize("host, guest", [("apple", False), ("linux", True)])
def test_two_https_layouts_are_local(host, guest):
    r = report(f"room-{host}.json")
    same_tool(r)
    assert r["local_container"] is guest
    assert [e["topology"] for e in r["exercises"]] == ["two-hosts", "two-ports"]
    assert [e["ports"] for e in r["exercises"]] == ([[443, 443], [20010, 20000]] if guest else ["ephemeral"] * 2)
    for exercise in r["exercises"]:
        room = exercise["room"]
        for row in (exercise, room):
            assert row["exercise_passed"] and row["checked_after_shutdown"] and row["no_cookie_replay"]
            assert row["host_headers_verified"] and row["missing_cookie_rejected"] and row["wrong_ide_route_rejected"]
            assert row["duplicate_refused"]
        assert exercise["requests"] == 33 and room["requests"] == 55
        assert room["room_size"] == 3 and room["retests_verified"] == 2
        assert room["prompted_seat_verified"] and room["missing_detected"]


def test_browser_shows_partial_retest_and_resumed_room():
    r = report("browser.json")
    same_tool(r)
    assert r["start_sha256"] == report("files.json")["files"]["START.html"]["sha256"]
    assert r["browser_offline"] and r["external_requests"] == 0 and r["loopback"]
    assert r["passed"] and r["scratch_removed"] and r["duplicate_refused"]
    assert r["print_verified"] and r["resume_verified"]
    assert r["affected"] == [37, 38, 39] and r["missing"] == [40]
    assert r["corrected"] == r["total"] == 40 and r["healthy"] == 36 and r["observed"] == 43
    assert r["images"] == {name: kit.digest((EVIDENCE / name).read_bytes()) for name in ("classroom.png", "detail.png")}
