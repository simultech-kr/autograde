"""Cross-check public Linux QA records against the private runners' contracts without a VM."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu institutional testing uses POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/testing/assets/portal57"
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import account_x86 as x86
    import accounts
    import amd64_grading56 as grader
    import check_compact_ubuntu as compact
    import first_class as vm
    import first_class_verify as gate
    from scripts.portal_update import session_release as spec
finally:
    sys.path[:] = paths


def record(folder, name):
    raw = (DATA / f"ubuntu-{folder}" / f"{name}.json").read_bytes()
    return json.loads(raw, object_pairs_hook=gate._unique)


@pytest.mark.parametrize("mode", ["install", "update"])
def test_ubuntu_arm64_verified_pair_and_input_only_x86_have_distinct_receipts(mode):
    validated = record(mode, "verified")
    assert validated["inputs_sha256"] == gate.input_pin(57, mode)
    assert validated["release"] == spec.VERSION and validated["mode"] == mode
    assert validated["ok"] is validated["virtual_machine"] is True
    assert validated["production_approved"] is validated["browser_tested"] is False
    assert validated["target"] == "ubuntu-arm64" and validated["external_google_account_tested"] is False
    assert set(validated["receipts"]) == {"standard.json", "google.json"}
    malformed = record(mode, "negative")
    assert malformed["count"] == len(set(malformed["rejected"])) == (56 if mode == "install" else 64)
    for edition in ("standard", "google"):
        blob = (DATA / ("ubuntu-" + mode) / (edition + ".json")).read_bytes()
        assert sha256(blob).hexdigest() == validated["receipts"][edition + ".json"]
        gate.base._exact(record(mode, edition), gate.expected(edition, mode, 57), edition)
        for item in ("polling-keeps-login-alive", "stale-login-visible", "wrong-installed-guard"):
            assert edition + "/" + item in malformed["rejected"]
    x86_report = record("amd64", mode)
    assert x86_report["inputs_sha256"] == x86.SEAT_INPUTS[mode] != validated["inputs_sha256"]
    assert x86_report["release"] == spec.VERSION and x86_report["stage"] == "inputs"
    assert x86_report["target"] == "ubuntu-amd64" and x86_report["guest_started"] is False
    assert x86_report["production_approved"] is False


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_ubuntu_session_assets_and_installed_guard(cpu):
    report = record("compact", cpu)
    assert report["architecture"] == cpu and report["release"] == spec.VERSION
    assert report["ubuntu_image"] == compact.BASE and report["node_sha256"] == compact.NODE[cpu]
    assert report["install_network"] is report["started"] is report["production_approved"] is False
    kits = gate.base._compact(spec)
    for edition in ("standard", "google"):
        row = report["editions"][edition]
        assert row["machine"] == compact.MACHINE[cpu] and row["ubuntu"] == "24.04"
        assert row["kit_sha256"] == kits[f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip"]
        assert row["server_sha256"] == spec.ARCHIVES[edition] and row["wheel_sha256"] == spec.WHEEL
        assert row["checked_files"] == gate.expected(edition, "install", 57)["checked_files"]
        assert row["native_imports"] is row["menu_css_checked"] is row["login_cookie_checked"] is True
        compact.require_fit_assets(row["fit_assets"])
        gate.base._exact(row["faculty_seat"], dict(faculty_routes=2, student_separate=True, synthetic_clock=True,
                                                  idle_seconds=1800, wrong_csrf=403, expired=401, revoked=401), edition)


def test_emulated_grading_is_bound_to_actual_classroom_binaries():
    report = record("amd64", "grading")
    assert report["classroom_files"] == grader.SEAT_CLASS and report["wheel_sha256"] == spec.WHEEL
    assert report["archive_sha256"] == grader.ARCHIVE and report["manifest_sha256"] == grader.MANIFEST
    assert report["host"] == "darwin-arm64" and report["grading"] == "linux/amd64"
    assert report["emulated"] is report["temporary_tag_removed"] is True
    assert report["installed_ubuntu_tested"] is report["native_x86_tested"] is report["production_approved"] is False
    assert report["restored_mfa"] is report["old_session_rejected"] is report["archive_revival_refused"] is True
    rows = report["before_restore"] + report["after_restore"]
    assert [(row["score"], row["previous_best"]) for row in rows] == [
        (60, None), (100, 60), (60, None), (100, 60), (60, 100),
    ]


@pytest.mark.parametrize("mode", ["install", "update"])
def test_reviewed_arm_media_when_available(mode):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply archived institutional media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    for number in (55, 56, 57):
        listing = accounts.manifest(media, mode) if number == 55 else vm.manifest(media, mode, release=number)
        table = gate.base._sums(listing)
        assert len(table) == (53 if mode == "install" else 57) + (number - 55) * 2
        assert ("tests/isolated/check_seat_release.py" in table) == (number == 57)
        assert ("scripts/portal_update/session_release.py" in table) == (number == 57)


@pytest.mark.parametrize("release", [55.0, 60, True, None, "57"])
def test_unrecognized_sources_fail_closed(release):
    with pytest.raises(ValueError):
        dict(accounts.qa_sources(release))


def test_historical_guest_fixture_cannot_mask_a_changed_deploy_helper(monkeypatch):
    path = "scripts/deploy/deploy.py"
    old_read = accounts._read
    old = accounts.legacy_qa_source(path)
    assert sha256(old).hexdigest() == accounts.DEPLOY["R10.49.55"]
    monkeypatch.setattr(accounts, "_read", lambda path, size: old)
    assert accounts.legacy_qa_source(path) == old
    monkeypatch.setattr(accounts, "_read", lambda path, size: old_read(path, size) + b"\n")
    with pytest.raises(ValueError, match="Unrecognized input"):
        accounts.legacy_qa_source(path)
