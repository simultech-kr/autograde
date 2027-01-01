"""Verify the school lab archive and sanitized Mac evidence without a new installation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_service_school_ui as ui
from scripts import build_service_school_lab as lab
from scripts.classroom_accept.seat import LABELS
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

FOLDER = ROOT / "docs/testing/assets/grade230"
LIVE = HERE / "check_service_school_live.py"
ERROR = "기관 평가판 ZIP, 실행 시험과 페이지별 점검 기록을 대조하세요."
EDITIONS = ("standard", "google")
CHECKED = """deadlines_private distinct_seat_runs first_receipt_unchanged grader_reused local_docker local_https
mfa offline_browser offline_installed offline_verified passed privileged_diagnostics_denied real_portal
recipient_matched repeated_install replacement_restore restored_current_code restored_deadlines
restored_peer_isolated restored_scores seat_folders_removed setup_active setup_create setup_ready stopped
student_and_ide_agree synthetic tls_rejected_and_recovered unapproved_export_blocked verified_status""".split()
EXCLUDED = "approval_exported external_provider modified physical_seats production_approved redistribution_approved".split()


def read(path):
    return json.loads(_read(path, 128 << 10), object_pairs_hook=_unique)


def same(actual, expected):
    # In Python a JSON number 1 compares equal to true even inside a dict.
    return json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


def validate(row, edition, kit, ui_result):
    """Match both seats, all three service starts and the restored course with the same kit."""
    _require(edition in EDITIONS, ERROR)
    prior = read(FOLDER.parent / "grade227/live" / f"{edition}.json")
    approved = read(FOLDER.parent / "grade225/final/freshness.json")
    _require(approved["release"] == lab.RELEASE and approved["reviewed_inputs_match"] is True, ERROR)
    _require(prior["release"] == lab.RELEASE and prior["passed"] is True, ERROR)
    _require(all(row[name] is True for name in CHECKED) and all(row[name] is False for name in EXCLUDED), ERROR)
    _require(row["google_available"] is (edition == "google"), ERROR)
    _require(type(row["bytes"]) is int and 0 < row["bytes"] < 1 << 34
             and type(row["practice_bytes"]) is int and 0 < row["practice_bytes"] < 24 << 20, ERROR)
    cleanup = row.get("retained_empty_directories", 0)
    _require(type(cleanup) is int and cleanup in (0, 4, 7) and row["scratch_removed"] is (cleanup == 0), ERROR)
    _require(row["archive_sha256"] == lab.intake.order.original.INSTALLERS[edition, 2]
             and row["installed_bom_sha256"] == prior["installed_bom_sha256"]
             and row["source_commit"] == lab.field.tools.release.COMMITS[2]
             and row["source_commit"].startswith(lab.RELEASE)
             and row["wheel_sha256"] == approved["editions"][edition]["wheel_sha256"], ERROR)
    _require(row["image"] == lab.intake.kit.school_grader.IMAGES["arm64"]
             and row["trial_sha256"] == sha256(_read(LIVE, 64 << 10)).hexdigest()
             and row["chrome"] == ui_result["chrome"] and row["zip_sha256"] == kit["zip_sha256"], ERROR)
    routes = dict.fromkeys(LABELS, True)
    _require(len(routes) == 8 and same(row["routes"], [{"internal": routes, "https": routes}] * 3), ERROR)
    _require(row["seat_checks"] == dict.fromkeys(("A", "B"), dict.fromkeys(LABELS, "ok")), ERROR)
    report = dict(enrolled=2, saved=1, submitted=1, versions=3, linked_scores=[100, 60],
                  filters_checked=True, peer_isolated=True, teacher_history=True)
    expected = dict(operator_zip=edition, target="macos-arm64", platform="macos", release=lab.RELEASE,
                    verified_signatures=4, signed_files=11, prepared_files=507 + int(edition == "google"), source_files=491,
                    packages=prior["fixtures"]["report"]["present"], worker_count=2, manual_checks=0,
                    readiness_passed=7, python_validation=[100, 0], individual_deadline_minutes=45,
                    public_examples=3, practice_downloads=2, schema=29, latest=60, previous_best=100,
                    report_progress=report, verified_backups=2, restored_receipts=2, restored_versions=3,
                    peer_source_denials=2, source_versions_checked=2)
    _require(same({k: row.get(k) for k in expected}, expected), ERROR)
    return dict(edition=edition, signatures=row["verified_signatures"], files=row["prepared_files"],
                packages=row["packages"], latest=row["latest"], previous_best=row["previous_best"],
                report_versions=row["restored_versions"], paired_seats=len(row["seat_checks"]),
                setup_runs=len(row["routes"]), restored_receipts=row["restored_receipts"],
                restored_sources=row["source_versions_checked"], practice_downloads=row["practice_downloads"],
                temporary_bytes_removed=row["bytes"], retained_empty_directories=cleanup)


def verify(media):
    kit = lab.build(media, media / lab.ZIP, check=True)
    _require(kit == read(FOLDER / "kit.json") and kit["orders_created"] == 0, ERROR)
    screens = ui.verify(ui.sources(media)[1])
    _require(screens["layouts"] == 504 and screens["worksheet_rejections"] == 84
             and screens["incomplete_blocked"] == screens["complete_flows"] == 6
             and screens["external_requests"] == screens["browser_errors"] == 0, ERROR)
    tests = read(FOLDER / "regression.json")
    _require(tests["passed"] is True and tests["skipped"] == 0 and tests["scratch_removed"] is True
             and tests["production_approved"] is False and tests["tests"] == 240
             and len(tests["modules"]) == len(set(tests["modules"])) == 15
             and {"service_school_lab", "service_school_page", "service_school"} <= set(tests["modules"]), ERROR)
    records = [validate(read(FOLDER / f"{ed}.json"), ed, kit, screens) for ed in EDITIONS]
    return dict(release=lab.RELEASE, zip_sha256=kit["zip_sha256"], mac=records,
                verified=True, tests=tests["tests"], synthetic_profiles=screens["complete_flows"],
                browser_layouts=screens["layouts"], production_approved=False, real_orders=0,
                physical_seats=False, external_provider=False, redistribution_approved=False, ubuntu_installed=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use isolated Python 3.12 -ISB without -O")
    print(json.dumps(verify(args.media), sort_keys=True, indent=2))
