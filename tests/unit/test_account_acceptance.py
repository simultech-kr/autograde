"""The institutional trial must not treat a weaker or different workflow as a pass."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("The institutional trial uses POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
gate = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/check_account_acceptance.py")))
evidence = ROOT / "docs/testing/assets/portal55"
base, current = gate.base, gate.current


def read(name):
    return gate.fit._object(base._read(evidence / name))


delivered = read("delivery-checked.json")
pages = {name: doc["files"]["START.html"] for name, doc in delivered["results"].items()}


def test_verified_delivery_pairs_every_artifact_and_role_guide():
    compact = base._compact(current)
    assert delivered["checksums_sha256"] == current.DELIVERY_PIN and delivered["checked"] is True
    assert len(pages) == 6 and set(pages) == set(current.DELIVERIES) - {current.UPDATE}
    rebuilt = read("intake-cli.json")
    assert rebuilt["publisher_verified"] is False and rebuilt["synthetic_signer"] is True
    assert rebuilt["manifest_sha256"] == current.INTAKE_MANIFEST_PIN
    assert rebuilt["rebuilt_sha256"] == {name: pin for name, pin in compact.items() if name.endswith(".zip")}
    for name, row in delivered["results"].items():
        kit = f"Autograde-Compact-{row['edition']}-{row['target']}.zip"
        assert row["sha256"] == current.DELIVERIES[name]
        assert row["files"][kit] == compact[kit]
        assert row["files"]["Autograde-Setup.pyz"] == current.SETUP_PIN
        assert row["files"]["Autograde-Operate.pyz"] == current.OPERATIONS_PIN
    assert read("update-ui/guide.json")["update_sha256"] == current.DELIVERIES[current.UPDATE]
    guide = sha256((ROOT / "docs/guide/first-class-55.html").read_bytes()).hexdigest()
    assert guide == read("delivery-reproduced.json")["guide_sha256"] == read("handbook/report.json")["sha256"]


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_build_only_cannot_claim_live_tests(arch):
    data = read(f"compact-linux/{arch}.json")
    expected = gate._build(arch)
    base._exact(data, expected, arch)
    data["started"] = True
    with pytest.raises(ValueError, match="started"):
        base._exact(data, expected, arch)


@pytest.mark.parametrize("edition", base.EDITIONS)
@pytest.mark.parametrize("mode", ["install", "update"])
def test_chrome_trials_match_released_archives_and_account_history(edition, mode):
    base._exact(read(f"mac-{mode}/{edition}.json"), gate._mac(edition, mode, pages), mode)


@pytest.mark.parametrize("path,value", [
    (["account_checks", "starts", 2, "cookie", "split"], False),
    (["account_checks", "starts", 2, "cookie", "path"], "/"),
    (["account_checks", "starts", 2, "cookie", "http_only"], 1),
    (["account_checks", "starts", 2, "wheel_sha256"], gate.prior.WHEEL),
    (["account_checks", "starts", 2, "deploy_sha256"], gate.vm.DEPLOY[gate.prior.VERSION]),
    (["account_checks", "starts", 3, "release"], current.VERSION),
    (["account_checks", "admin", "browser", "stable_menu"], False),
    (["account_checks", "admin", "browser", "reauth_error"], 200),
    (["account_checks", "admin", "browser", "secrets_cleared"], False),
    (["account_checks", "admin", "browser", "selected_fields_preserved"], False),
    (["account_checks", "admin", "grant_from_backup"], False),
    (["account_checks", "faculty_history_denied"], 200),
    (["account_checks", "extra"], "not recorded"),
    (["navigation", "installed_menu", "access", "max_main_movement_px"], 1),
    (["routes", 2, "https", "instructor_login"], False),
    (["operator_status", "upgraded", "operations_sha256"], gate.prior.OPERATIONS_PIN),
    (["missing_css_recovery"], False),
    (["interruption_recovery"], False),
    (["resubmission"], 100),
    (["rollback", "previous_best"], 60),
    (["rollback", "resubmission_preserved"], False),
    (["external_google_account_tested"], True),
    (["production_approved"], True),
])
def test_modified_observation_cannot_pass(path, value):
    report = read("mac-update/google.json")
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        base._exact(report, gate._mac("google", "update", pages), "google")


def test_reject_duplicate_authorization_decision():
    with pytest.raises(ValueError):
        gate.fit._object(b'{"faculty_history_denied":200,"faculty_history_denied":403}')


@pytest.mark.parametrize("mode", ["install", "update"])
def test_arm64_and_mac_have_distinct_receipts(mode):
    report = read(f"mac-{mode}/standard.json")
    with pytest.raises(ValueError):
        base._exact(report, gate.vm.expected("standard", mode), "arm64")


@pytest.mark.parametrize("mode", ["install", "update"])
def test_cross_check_arm64_guest_binds_both_edition_digests_and_test_inputs(mode):
    pins = {ed + ".json": sha256(ed.encode()).hexdigest() for ed in base.EDITIONS}
    expected = gate._guest(mode, pins)
    fixture = dict(expected, guest_log_sha256=sha256(b"fixture").hexdigest())
    base._exact(fixture, expected, mode)
    with pytest.raises(ValueError, match="inputs_sha256"):
        base._exact(dict(fixture, inputs_sha256=gate.vm.INPUTS["update" if mode == "install" else "install"]),
                    expected, mode)
    with pytest.raises(ValueError, match="receipts"):
        base._exact(dict(fixture, receipts=dict.fromkeys(pins, pins["google.json"])), expected, mode)


@pytest.mark.parametrize("mode", ["install", "update"])
def test_both_offline_vm_receipts_match_the_pinned_input_set(mode):
    expected = {}
    for edition in base.EDITIONS:
        name = edition + ".json"
        src = base._read(evidence / f"ubuntu-{mode}" / name)
        base._exact(gate.fit._object(src), gate.vm.expected(edition, mode), name)
        expected[name] = sha256(src).hexdigest()
    base._exact(read(f"ubuntu-{mode}/verified.json"), gate._guest(mode, expected), mode)


def test_checked_matrix_reports_only_trial_scope(monkeypatch):
    def reviewed_pages(server, update, spec):
        assert spec is current
        return pages, gate.vm.TOOLS

    monkeypatch.setattr(base, "_read_media", reviewed_pages)
    report = gate.check(evidence, None, None)
    assert report == read("acceptance.json")
    assert report["installed_targets"] == ["macos-arm64", "ubuntu-arm64"]
    assert report["compact_services_started"] is report["production_approved"] is False
    assert report["external_google_account_tested"] is report["external_network_tested"] is False
