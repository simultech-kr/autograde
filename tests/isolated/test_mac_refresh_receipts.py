"""Recheck .59 trial evidence without running the delivered Mac installers."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("The installation checks require POSIX file semantics", allow_module_level=True)

HERE = Path(__file__).resolve().parent
gate = SimpleNamespace(**run_path(str(HERE / "check_mac_refresh_receipts.py")))
base, current = gate.base, gate.current
assets = HERE.parents[1] / "docs/testing/assets"
evidence = assets / "refresh-mac59"


def read(path):
    return gate.fit._object(base._read(path))


@pytest.fixture(scope="module")
def pages():
    release = read(assets / "refresh59/delivery-checked.json")
    assert release["checked"] is True
    assert release["release"] == current.VERSION
    assert release["checksums_sha256"] == current.DELIVERY_PIN
    assert release["results"].keys() == set(current.DELIVERIES) - {current.UPDATE}
    result = {}
    for name, row in release["results"].items():
        assert row["sha256"] == current.DELIVERIES[name]
        result[name] = row["files"]["START.html"]
    return result


@pytest.mark.parametrize("edition", base.EDITIONS)
@pytest.mark.parametrize("mode", ["install", "update"])
def test_installed_mac_preserves_scores_and_role_boundaries(edition, mode, pages):
    name = f"mac-{mode}/{edition}.json"
    result = read(evidence / name)
    base._exact(result, gate.expected(edition, mode, pages, gate.vm.REFRESH_TOOLS), name)
    points = [60, 100] if mode == "install" else [100, 60]
    assert result["operations_board"]["student_scores"] == result["course_start"]["scoped_results"] == points
    assert result["navigation"]["installed_menu"]["scores"] == [60, 100]
    assert result["operations_board"]["browser"]["widths"][-1] == 320
    assert read(evidence / "acceptance.json")["evidence_sha256"][name] == sha256(base._read(evidence / name)).hexdigest()


@pytest.mark.parametrize("path,value", [
    (("operations_board", "browser", "flow_status"), False),
    (("operations_board", "browser", "grouped_controls"), 1),
    (("operations_board", "browser", "score_refresh"), False),
    (("operations_board", "browser", "widths"), [1366, 1100, 768, 375]),
    (("operations_board", "browser", "scheduled_refresh"), False),
    (("operations_board", "teacher"), 200),
    (("operations_board", "anonymous"), 200),
    (("operations_board", "logged_out"), 200),
    (("operations_board", "cookie"), "unexpected"),
    (("operations_board", "student_scores"), [60, 100]),
    (("course_start", "scoped_results"), [60, 100]),
    (("course_start", "old_score_controls_restored"), False),
    (("account_checks", "starts", 2, "wheel_sha256"), gate.prior.WHEEL),
    (("account_checks", "starts", 3, "release"), current.VERSION),
    (("account_checks", "starts", 3, "cookie", "secure"), False),
    (("operator_status", "upgraded", "operations_sha256"), gate.prior.OPERATIONS_PIN),
    (("interruption_recovery",), False),
    (("missing_css_recovery",), False),
    (("external_google_account_tested",), True),
    (("production_approved",), True),
])
def test_rejects_incomplete_or_misleading_upgrade_evidence(path, value):
    result = read(evidence / "mac-update/standard.json")
    parent = result
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    expected = gate.expected("standard", "update", {}, gate.vm.REFRESH_TOOLS)
    with pytest.raises(ValueError):
        base._exact(result, expected, "update")


def test_does_not_accept_previous_reports_or_maintenance_tools():
    prior = read(assets / "ops-mac58/mac-update/google.json")
    with pytest.raises(ValueError):
        base._exact(prior, gate.expected("google", "update", {}, gate.vm.REFRESH_TOOLS), "update")
    with pytest.raises(ValueError, match="maintenance scripts"):
        gate.expected("google", "update", {}, gate.vm.BOARD_TOOLS)


def test_summary_binds_all_four_results(monkeypatch, pages):
    previous = {name: digest for name, digest in gate.prior.DELIVERIES.items() if name.endswith("-macos-arm64.zip")}
    monkeypatch.setitem(gate.check.__globals__, "previous_installers", lambda _: previous)
    monkeypatch.setattr(base, "_read_media", lambda *_: (pages, gate.vm.REFRESH_TOOLS))
    report = gate.check(evidence, None, None)
    assert report == read(evidence / "acceptance.json")
    assert report["grouped_control_layouts"] == len(report["operations_widths"]) * report["score_refresh_trials"]
    assert report["restored_previous_score_controls"] == report["program_rollbacks"] == 2
    assert report["external_google_account_tested"] is report["production_approved"] is False
