"""The Mac receipts cannot silently substitute a weaker check or a different instructor session."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("The installation checks require POSIX file semantics", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
gate = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/check_seat_acceptance.py")))
evidence = ROOT / "docs/testing/assets/portal57"
base, current = gate.base, gate.current


def read(path):
    return gate.fit._object(base._read(evidence / path))


def pages():
    delivery = read("delivery-checked.json")
    assert delivery["checksums_sha256"] == current.DELIVERY_PIN and delivery["checked"] is True
    assert set(delivery["results"]) == set(current.DELIVERIES) - {current.UPDATE}
    result = {}
    for name, row in delivery["results"].items():
        assert row["sha256"] == current.DELIVERIES[name]
        result[name] = row["files"]["START.html"]
    return result


@pytest.mark.parametrize("edition", base.EDITIONS)
@pytest.mark.parametrize("mode", ["install", "update"])
def test_mac_trial_matches_installed_kit_and_both_web_interfaces(edition, mode):
    name = f"mac-{mode}/{edition}.json"
    report = read(name)
    base._exact(report, gate.expected(edition, mode, pages(), gate.vm.SEAT_TOOLS), name)
    seat = report["faculty_seat"]["browser"]
    assert seat["chrome"] == report["navigation"]["installed_menu"]["chrome"]
    assert seat["chrome"] == report["account_checks"]["admin"]["browser"]["chrome"]
    assert not {"scope", "csrf", "username", "cookie", "password", "student_key"}.intersection(seat)
    assert read("acceptance.json")["evidence_sha256"][name] == sha256(base._read(evidence / name)).hexdigest()


@pytest.mark.parametrize("path,value", [
    (["faculty_seat", "installed_guard_matched"], False),
    (["faculty_seat", "authenticated_status"], 401),
    (["faculty_seat", "anonymous_status"], 200),
    (["faculty_seat", "old_scope_rejected"], False),
    (["faculty_seat", "stale_session"], 200),
    (["faculty_seat", "no_store"], 1),
    (["faculty_seat", "nonrenewing_reads"], False),
    (["faculty_seat", "renewal_csrf_required"], False),
    (["faculty_seat", "bootstrap_scope_matched"], False),
    (["faculty_seat", "browser"], None),
    (["faculty_seat", "browser", "delayed_status_returns"], 3),
    (["faculty_seat", "browser", "classroom_dialog"], False),
    (["faculty_seat", "browser", "history_after_logout"], False),
    (["faculty_seat", "browser", "same_account_new_scope_refused"], False),
    (["faculty_seat", "browser", "offline_retry"], False),
    (["faculty_seat", "browser", "online_recovery"], False),
    (["faculty_seat", "browser", "paused_results"], False),
    (["faculty_seat", "browser", "repeated_escape_covered"], False),
    (["faculty_seat", "browser", "logout_from_html"], False),
    (["faculty_seat", "browser", "logout_from_next"], False),
    (["faculty_seat", "browser", "login_control_desktop_and_phone"], False),
    (["faculty_seat", "browser", "cookie"], "never store this"),
    (["course_start", "old_session_behavior_restored"], False),
    (["operator_status", "upgraded", "operations_sha256"], gate.prior.OPERATIONS_PIN),
    (["account_checks", "starts", 2, "wheel_sha256"], gate.prior.WHEEL),
    (["account_checks", "starts", 3, "release"], current.VERSION),
    (["account_checks", "starts", 3, "cookie", "secure"], False),
    (["navigation", "installed_menu", "access", "max_heading_movement_px"], 1),
    (["production_approved"], True),
])
def test_seat_trial_rejects_missing_or_weakened_evidence(path, value):
    sample = read("mac-update/standard.json")
    parent = sample
    for field in path[:-1]:
        parent = parent[field]
    parent[path[-1]] = value
    with pytest.raises(ValueError):
        base._exact(sample, gate.expected("standard", "update", pages(), gate.vm.SEAT_TOOLS), "review")


def test_old_update_tools_do_not_satisfy_this_trial():
    with pytest.raises(ValueError, match="maintenance scripts"):
        gate.expected("google", "update", pages(), gate.vm.TOOLS)


def test_verified_matrix_is_scoped_to_local_macos_receipts(monkeypatch):
    def checked_pages(server, update, spec):
        assert spec is current
        return pages(), gate.vm.SEAT_TOOLS

    monkeypatch.setattr(base, "_read_media", checked_pages)
    summary = gate.check(evidence, None, None)
    assert summary == read("acceptance.json")
    assert summary["physical_seats"] is summary["production_approved"] is False
    assert summary["external_network_tested"] is summary["external_google_account_tested"] is False
    assert summary["installed_targets"] == ["macos-arm64"]
    assert summary["offline_classroom_recoveries"] == summary["rejected_prior_scope_trials"] == 4


@pytest.mark.parametrize("defect", ("user_agent", "layout", "extra_fields", "missing_logout"))
def test_mixed_or_incomplete_browser_matrix_is_not_accepted(monkeypatch, tmp_path, defect):
    monkeypatch.setattr(base, "_read_media", lambda *_: (pages(), gate.vm.SEAT_TOOLS))
    for mode in ("install", "update"):
        folder = tmp_path / f"mac-{mode}"
        folder.mkdir()
        for edition in base.EDITIONS:
            name = f"{edition}.json"
            report = read(folder.name + "/" + name)
            if mode == "install" and edition == "standard":
                if defect == "user_agent":
                    report["faculty_seat"]["browser"]["chrome"] = "0.0.0.1"
                elif defect == "layout":
                    report["navigation"]["installed_menu"]["teacher_layout_sha256"] = sha256(b"other").hexdigest()
                elif defect == "extra_fields":
                    report["faculty_seat"]["session"] = "unexpected"
                else:
                    del report["faculty_seat"]["browser"]["logout_from_html"]
            (folder / name).write_text(json.dumps(report))
    with pytest.raises(ValueError):
        gate.check(tmp_path, None, None)
