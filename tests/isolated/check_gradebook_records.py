"""Recheck saved Mac installation results without running another lab or building packages."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]
import check_gradebook_release as release
from scripts import build_gradebook_update as kit
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade175"
ROUTES = {"web", "next", "student_bootstrap", "instructor_login", "instructor_portal",
          "api", "api_route", "student_portal"}
ERROR = "성적표 검토판의 설치 기록과 검증한 배포 파일을 대조하세요."


def _load(name):
    row = json.loads(_read(PROOF / (name + ".json"), 65536), object_pairs_hook=_unique)
    _require(row["production_approved"] is False, ERROR)
    return row


def _all(row, keys):
    _require(all(row[key] is True for key in keys.split()), ERROR)


def verify(row, mode, edition):
    upgraded = mode == "upgrade"
    google = edition == "google"
    _require(mode in {"replace", "upgrade"} and row["mode"] == mode and edition in release.EDITIONS
             and row["operator_zip"] == edition and row["google_available"] is google
             and row["platform"] == "macos" and row["modified"] is False and row["production_approved"] is False, ERROR)
    _require(row["worker_count"] == 2, ERROR)
    _all(row, "passed synthetic stopped local_https original_report_link previous_student_cookies_rejected "
              "ide_revocation_preserved premature_start_blocked no_spurious_lock")
    _require(row["source_commit"] == kit.release.COMMITS[1 if upgraded else 2]
             and row["archive_sha256"] == kit.release.INSTALLERS[edition, 1 if upgraded else 2]
             and row["candidate_sha256"] == release.PROFILE.candidate
             and row["target_sha256"] == kit.release.INSTALLERS[edition, 2], ERROR)
    _require(row["current"] == [60, 100] and row["previous_best"] == [100, 60]
             and row["checked_exports"] == ["latest", "best"] and row["final_backup_receipts"] == 4, ERROR)
    grade = row["gradebook_recovery"]
    _require(grade["versions"] == [1, 2, 3] and grade["students"] == 2, ERROR)
    _all(grade, "hidden_columns_excluded percent_verified private_draft_preserved republished")
    _all(grade, "unchanged_after_rollback" if upgraded else "unchanged_after_restart")
    _require(len(row["routes"]) == (4 if upgraded else 3), ERROR)
    for cycle in row["routes"]:
        for side in ("internal", "https"):
            _require(set(cycle[side]) == ROUTES and all(v is True for v in cycle[side].values()), ERROR)
    _require(("google_connection" in row) == google, ERROR)
    if google:
        _all(row["google_connection"], "synthetic_provider installed_wheel session_bound_courses both_callback_orders "
             "disconnect student_remains_active stale_callback_rejected stale_disconnect_rejected scoped_cookies scratch_removed")
    if not upgraded:
        _all(row, "replacement_restore full_gradebook_compared")
    else:
        _require(row["updater_sha256"] == kit.PIN and row["pending_draft_refusals"] == ["rollback-plan", "rollback"], ERROR)
        for op, status, receipts in (("upgrade", "upgraded", 2), ("rollback", "rolled-back", 4)):
            action = row[op]
            before, after = (1, 2) if op == "upgrade" else (2, 1)
            _require(action["before"] == kit.release.COMMITS[before][:12]
                     and action["after"] == kit.release.COMMITS[after][:12], ERROR)
            _require(action["status"] == status and action["proxy_changed"] is False
                     and action["backup_checks"] == 2 and action["unchanged_files"] > 0, ERROR)
            _all(action, "stopped stale_backup_rejected restore_rehearsal fresh_backup_rehearsed_before_restart")
            saved = action["preservation"]
            _require(saved["submission_receipts"] == receipts and saved["individual_material_files"] == 2
                     and saved["report_revisions"] == 2 and saved["report_templates"] == 1, ERROR)
    count = row.get("retained_empty_directories", 0)
    _require(type(row["bytes"]) is int and row["bytes"] > 0 and count in (0, 4, 7)
             and row["scratch_removed"] is (count == 0), ERROR)
    return row["bytes"], count


def check(media=None):
    candidate = _load("candidate")
    guide = _load("guide")
    _require(candidate["source_commit"] == release.PROFILE.revision and candidate["previous"] == kit.release.COMMITS[1]
             and candidate["candidate_sha256"] == release.PROFILE.candidate and candidate["changed"] == sorted(release.CHANGED)
             and candidate["passed"] is True and candidate["inputs_sha256"] == release.PROFILE.inputs_sha256, ERROR)
    _require(guide["updater_sha256"] == kit.PIN and guide["layouts"] == 64 and guide["external_requests"] == 0
             and guide["gradebook_links"] == sorted(kit.ADVICE), ERROR)
    _all(guide, "passed print_checked")
    if media is not None:
        _require(release.check(media) == candidate and kit.pack(media / kit.FOLDER, check=True)[0] == guide["archive_sha256"], ERROR)
    results = []
    for edition in release.EDITIONS:
        _require(candidate["editions"][edition]["installer_sha256"] == kit.release.INSTALLERS[edition, 2], ERROR)
        for mode in ("replace", "upgrade"):
            results.append(verify(_load(mode + "-" + edition), mode, edition))
    return dict(passed=True, production_approved=False, live_install=False, media_checked=media is not None,
                reviewed_installations=len(results), logical_scratch_bytes=sum(n for n, _ in results),
                retained_empty_directories=sum(n for _, n in results), source_commit=release.PROFILE.revision)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    try:
        print(json.dumps(check(parser.parse_args().media), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        parser.error(ERROR)
