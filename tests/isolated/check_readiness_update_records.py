"""Compare the readiness review pair, its offline tool and two Mac upgrade rehearsals."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

from check_gradebook_records import ROUTES
from scripts import build_portal_candidate as candidate, build_readiness_update as kit
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade179"
CANDIDATES = {
    1: "08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb",
    2: "8ace802cfd512ea53d153d081f3be16247d383f07d5c834dafd883bf7a792b2e",
}
ARCHIVE = "6446e9d92a2cfb0766ed8b5a6f32edcc7ae7fc0e66b34ec345153af9c9348e95"
VERSION = {k: v[:12] for k, v in kit.release.COMMITS.items()}
ERROR = "수업 준비 점검판의 갱신·복귀 기록과 설치판을 대조하세요."


def _load(path):
    item = json.loads(_read(path, 65536), object_pairs_hook=_unique)
    _require(item["production_approved"] is False and item["passed"] is True, ERROR)
    return item


def _all(row, names):
    _require(all(row[key] is True for key in names.split()), ERROR)


def _transition(action, *, reverse):
    start, end, receipts, status = (2, 1, 4, "rolled-back") if reverse else (1, 2, 2, "upgraded")
    _require(action["before"] == VERSION[start] and action["after"] == VERSION[end]
             and action["status"] == status and action["proxy_changed"] is False
             and action["backup_checks"] == 2 and action["unchanged_files"] > 0, ERROR)
    _all(action, "stopped stale_backup_rejected restore_rehearsal fresh_backup_rehearsed_before_restart")
    saved = action["preservation"]
    _require(saved["submission_receipts"] == receipts and saved["individual_material_files"] == 2
             and saved["report_revisions"] == 2 and saved["report_templates"] == 1, ERROR)
    _all(saved, "assignment_history_compared submission_history_compared identity_history_compared "
                "report_history_compared external_digest_checked")


def verify(row, edition):
    google = edition == "google"
    _require(edition in ("standard", "google") and row["operator_zip"] == edition
             and row["google_available"] is google and row["platform"] == "macos"
             and row["production_approved"] is False and row["modified"] is False
             and row["updater_sha256"] == kit.PIN and row["maintenance_sha256"] == ARCHIVE
             and row["archive_sha256"] == kit.release.INSTALLERS[edition, 1]
             and row["target_sha256"] == kit.release.INSTALLERS[edition, 2]
             and row["source_commit"] == kit.release.COMMITS[1]
             and row["target_commit"] == kit.release.COMMITS[2], ERROR)
    _all(row, "passed synthetic local_https mfa stopped teacher_scoped ttl_present external_certificate_warning "
              "privileged_status_denied other_downloads_denied ide_revocation_preserved same_report_head "
              "original_report_link draft_identical_both_switches previous_student_cookies_rejected")
    _require(row["latest"] == [60, 100] and row["previous_best"] == [100, 60]
             and row["python_validation"] == [100, 0] and row["worker_card"] == "ok"
             and row["worker_count"] == 2 and row["final_backup_receipts"] == 4
             and row["checked_exports"] == ["latest", "best"], ERROR)
    book = row["gradebook"]
    _require(book["students"] == 2 and book["versions"] == [1, 2, 3], ERROR)
    _all(book, "hidden_columns_excluded percent_verified private_draft_preserved republished republished_after_rollback")
    _require(("google_connection" in row) is google, ERROR)
    if google:
        _all(row["google_connection"], "synthetic_provider installed_wheel both_callback_orders session_bound_courses "
             "disconnect student_remains_active stale_callback_rejected stale_disconnect_rejected scoped_cookies scratch_removed")
    _require(len(row["routes"]) == 3, ERROR)
    for cycle in row["routes"]:
        for name in ("internal", "https"):
            _require(set(cycle[name]) == ROUTES and all(v is True for v in cycle[name].values()), ERROR)
    _transition(row["upgrade"], reverse=False)
    _transition(row["rollback"], reverse=True)
    empty = row.get("retained_empty_directories", 0)
    _require(type(row["bytes"]) is int and row["bytes"] > 0 and type(empty) is int
             and empty in (0, 4) and row["scratch_removed"] is (empty == 0), ERROR)
    return row["bytes"], empty


def check(media=None):
    guide = _load(PROOF / "guide.json")
    _all(guide, "print_checked direct_code_link")
    _require(guide["archive_sha256"] == ARCHIVE and guide["updater_sha256"] == kit.PIN
             and guide["previous"] == VERSION[1] and guide["target"] == VERSION[2]
             and guide["platforms"] == ["Ubuntu 24.04", "Mac"] and guide["layouts"] == 64
             and guide["external_requests"] == 0 and guide["javascript"] is False
             and guide["bash_blocks_per_page"] == 12 and guide["keyboard_links_per_page"] == 18, ERROR)
    sizes = [verify(_load(PROOF / (ed + ".json")), ed) for ed in ("standard", "google")]
    if media is not None:
        for index, pin in CANDIDATES.items():
            root = media / ("Autograde-Portal-Review-" + VERSION[index]) / "candidate"
            candidate.verify(root, pin)
        _require(kit.pack(media / kit.FOLDER, check=True)[0] == ARCHIVE, ERROR)
    return dict(passed=True, production_approved=False, live_install=False, media_checked=media is not None,
                previous=VERSION[1], target=VERSION[2], mac_upgrade_and_rollback=len(sizes),
                logical_scratch_bytes=sum(n for n, _ in sizes),
                retained_empty_directories=sum(n for _, n in sizes))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Python 3.12 -ISB를 일반 계정으로 실행하세요.")
    try:
        print(json.dumps(check(parser.parse_args().media), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        parser.error(ERROR)
