"""Reconcile offline handover trials without creating a new installation or institutional order."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated"), str(ROOT / "src")]
from scripts import build_opening_desk as kit
from scripts.build_history_site import MANIFESTS
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade202"
KEYS = "next external portal workers backup validation exports".split()
ROUTES = "api api_route instructor_login instructor_portal next student_bootstrap student_portal web".split()


def data(name):
    return json.loads(_read(PROOF / (name + ".json"), 128 << 10))


def pin(path):
    return sha256(_read(path, 4 << 20)).hexdigest()


def check_lesson(label, desk, media):
    summary = data(label + "-summary")
    row = data(label + "-verified")
    if summary["scratch_removed"]:
        assert summary == dict(row, scratch_removed=True)
    else:
        assert summary == dict(row, scratch_removed=False, retained_empty_directories=4)
    positive = label == "ready"
    edition = "standard" if positive else label
    assert row["operator_zip"] == edition and row["google_available"] is (edition == "google")
    assert row["release"] == desk["release"] and row["source_commit"].startswith(row["release"])
    assert not row["modified"] and row["platform"] == "macos"
    assert row["release_id"] == "classroom-" + MANIFESTS[edition][:16]
    if not positive:
        assert row["support_fingerprint"] == MANIFESTS[edition][:16]
    source = media / ("Autograde-Portal-Review-" + kit.RELEASE) / "candidate/portal"
    assert sha256(_read(source / f"Autograde-Portal-{edition}.zip", 34 << 20)).hexdigest() == row["archive_sha256"]
    assert row["prepared_files"] == (504 if edition == "google" else 503)
    assert row["production_approved"] is row["external_provider"] is False
    for k in ("passed synthetic stopped real_portal real_local_grading setup_create temporary_signer "
              "checked_both_signatures offline_verified offline_installed repeated_install mfa teacher_scoped "
              "privileged_status_denied").split():
        assert row[k] is True, k
    assert row["worker_count"] == 2 and row["python_validation"] == [100, 0]
    online = {k: True for k in ROUTES}
    assert row["routes"] == [dict(internal=online, https=online)] * (2 if positive else 1)
    ok = {k: "ok" for k in KEYS}
    trial = "check_opening_ready.py" if positive else "check_opening_mac.py"
    assert row["trial_sha256"] == pin(ROOT / "tests/isolated" / trial)
    if positive:
        assert row["desk_sha256"] == desk["zip_sha256"] and row["checks"] == ok
        assert row["verified_backup"] and row["offline_browser"] and row["teacher_passed_notice"]
        assert row["automatic_checks"] is True and row["manual_acceptance"] is False
        return
    assert row["checks"] == dict(ok, external="warning", backup="warning")
    assert row["operator_warning_visible"] and row["declined_before_prepare"]
    assert row["entry_sha256"] == pin(ROOT / "scripts/opening/entry.py")
    assert row["reader_sha256"] == pin(ROOT / "scripts/opening/readiness.js")
    assert row["tools"] == {name: desk["entries"][name] for name in
                            ("Receive.py", "site/Inspect.pyz", "intake/Offline-Intake.pyz")}
    assert row["setup_ready"] and row["setup_active"] and row["backup_receipts"] == 2
    assert row["latest"] == 60 and row["previous_best"] == 100
    assert row["report_progress"] == dict(enrolled=2, filters_checked=True, linked_scores=[100, 60],
                                          peer_isolated=True, saved=1, submitted=1, teacher_history=True, versions=3)
    parts = row["inspection"]
    assert parts["installed"]["ok"] and parts["installed"]["routes"] == "not_checked"
    assert parts["started"] == parts["after_class"] and parts["started"]["ok"]
    assert parts["started"]["routes"] == "passed" and parts["started"]["present"] == (79 if label == "standard" else 87)
    assert not parts["stopped"]["ok"] and parts["stopped"]["routes"] == "failed"
    assert parts["stopped"]["https"] == parts["stopped"]["internal"] == ROUTES


def check(media, browser=False):
    if not __debug__:
        raise RuntimeError("검사 시 Python 최적화를 해제하세요.")
    folder = media / kit.FOLDER
    desk = kit.build(media, folder, check=True)
    assert desk == data("desk") and desk["verified"] and desk["orders_created"] == 0
    assert desk["tool_files"] == 12 and not desk["includes_server"] and not desk["production_approved"]
    for label in ("standard", "google", "ready"):
        check_lesson(label, desk, media)
    tests = data("tests")
    assert tests["passed"] == 290 and tests["skipped"] == 0 and tests["temporary_removed"]
    for name, digest in tests["tests"].items():
        rel = Path(name)
        assert rel.parent == Path("tests/unit") and rel.name.startswith("test_") and rel.suffix == ".py"
        assert pin(ROOT / rel) == digest
    views = {"start": data("start"), "field": data("field")}
    assert views["start"]["layouts"] == 304 and views["start"]["restore_blocks"] == 4
    assert views["field"]["layouts"] == 32 and views["field"]["invalid_route_recoveries"] == 4
    assert views["field"]["rejected"] == 24 and views["field"]["five_minute_expiries"] == 4
    assert views["field"]["fifteen_minute_expiries"] == 4
    for name, view in views.items():
        assert view["screenshot_sha256"] == pin(PROOF / (name + ".png"))
        assert view["passed"] and view["offline"] and not view["production_approved"]
        assert view["profiles"] == 4 and not view["external_requests"] and view["client_storage_empty"]
    if browser:
        import check_opening_start
        import check_opening_field
        for name, module in (("start", check_opening_start), ("field", check_opening_field)):
            actual = json.loads(json.dumps(module.check(folder)))
            for key in ("chrome", "screenshot_sha256"):
                actual.pop(key)
            assert actual == {k: v for k, v in views[name].items() if k not in ("chrome", "screenshot_sha256")}
    return dict(verified=True, release=desk["release"], zip_sha256=desk["zip_sha256"],
                browser_repeated=browser, production_approved=False, synthetic_trials=3, recorded_tests=tests["passed"])


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    print(json.dumps(check(args.media, args.browser), sort_keys=True))
