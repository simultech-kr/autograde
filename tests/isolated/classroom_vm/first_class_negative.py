"""Check that the Ubuntu VM validator refuses incomplete and inconsistent receipts."""
from argparse import ArgumentParser
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import first_class as runner
import first_class_verify as gate
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require


def check(home, mode, release=56):
    runner.run.x86_host.private(home)
    listing = _read(home / "staged.sha256", 16384)
    # collect compares the input listing itself with the independently pinned
    # value, as well as matching every receipt against the original raw disk.
    gate.verify(home, mode, listing, True, release)
    current = gate.pair(release)[1]
    tested = []

    def refuse(name, compare):
        try:
            compare()
        except ValueError:
            tested.append(name)
        else:
            raise ValueError(f"Validator accepted {name}")

    with TemporaryDirectory() as tmp:
        # No original result file or VM disk is modified.
        root = Path(tmp).resolve()
        originals = {"staged.sha256": listing, "guest.log": _read(home / "guest.log", 256 << 10),
                     "report.raw": _read(home / "report.raw", runner.run.DISK_SIZE)}
        for name, raw in originals.items():
            (root / name).write_bytes(raw)
        gate.collect(root, mode, listing, release)
        if release >= 57:
            refuse("mismatched-release", lambda: gate.collect(root, mode, listing, release - 1))
        lines = originals["guest.log"].splitlines(keepends=True)
        disk = originals["report.raw"]
        for name, path, invalid in (
            ("wrong-staged-payload", "staged.sha256", listing + b"\n"),
            ("incomplete-cleanup", "guest.log", b"".join(line for line in lines if not line.startswith(b"CLEAN google"))),
            ("incomplete-boot", "guest.log", b"".join(line for line in lines if line.strip() != b"STOP")),
            ("missing-input-check", "guest.log", b"".join(line for line in lines if not line.startswith(b"arm64.zip:"))),
            ("bad-trial-hash", "guest.log", originals["guest.log"].replace(b"  google.json", b"  other.json")),
            ("excess-payload", "report.raw", disk[:-1] + b"x"),
            ("missing-edition", "report.raw", disk[:2 << 20] + bytes(len(disk) - (2 << 20))),
        ):
            _require(invalid != originals[path], name)
            (root / path).write_bytes(invalid)
            refuse(name, lambda: gate.collect(root, mode, listing, release))
            (root / path).write_bytes(originals[path])

    # Exercise the exact report schema and values separately from disk integrity.
    fields = {
        "instructor-access": ("account_checks.faculty_history_denied", 200),
        "missing-grant": ("account_checks.admin.grant_from_backup", False),
        "broad-cookie": ("account_checks.starts.0.cookie.path", "/"),
        "wrong-deploy-probe": ("account_checks.starts.0.deploy_sha256", "0" * 64),
        "wrong-previous-best": ("previous_best", 60),
        "missing-student-route": ("routes.0.https.student_portal", False),
        "production-claim": ("production_approved", True),
        "external-claim": ("external_google_account_tested", True),
        "extra-private-field": ("unrequested_user_data", "synthetic"),
        "double-counted-receipt": ("course_start.after_restore_or_upgrade", 2),
        "boolean-as-count": ("course_start.after_restore_or_upgrade", True),
    }
    if release >= 57:
        fields.update({
            "wrong-installed-guard": ("faculty_seat.installed_guard_matched", False),
            "anonymous-seat-access": ("faculty_seat.anonymous_status", 200),
            "missing-protected-state": ("faculty_seat.authenticated_status", 401),
            "cacheable-session": ("faculty_seat.no_store", False),
            "polling-keeps-login-alive": ("faculty_seat.nonrenewing_reads", False),
            "unguarded-renewal": ("faculty_seat.renewal_csrf_required", False),
            "stale-login-visible": ("faculty_seat.stale_session", 200),
            "wrong-bootstrap-scope": ("faculty_seat.bootstrap_scope_matched", False),
            "old-scope-survives": ("faculty_seat.old_scope_rejected", False),
            "unverified-browser-claim": ("faculty_seat.browser", True),
        })
    if release >= 58:
        fields.update({
            "unauthenticated-board": ("operations_board.anonymous", 200),
            "unprivileged-board": ("operations_board.teacher", 200),
            "absent-board": ("operations_board.administrator", 404),
            "revoked-board": ("operations_board.logged_out", 200),
            "board-keeps-login-alive": ("operations_board.nonrenewing", False),
            "cacheable-board": ("operations_board.no_store", False),
            "policy-changed-on-read": ("operations_board.read_only", False),
            "scope-not-checked": ("operations_board.session_scope", False),
            "incorrect-menu": ("operations_board.student_navigation", False),
            "swapped-scores": ("operations_board.student_scores", [60, 100] if mode == "update" else [100, 60]),
            "unverified-board-browser": ("operations_board.browser", True),
        })
    if release >= 60:
        fields.update({
            "unverified-backup": ("operations_board.verified_backup_baseline", False),
            "missing-faculty-caption": ("operations_board.faculty_caption", False),
        })
    if release == 63 and mode == "update":
        fields.update({
            "unverified-lookup": ("account_checks.starts.2.lookup_enabled", False),
            "wrong-lookup-module-count": ("account_checks.starts.2.lookup_modules_checked", 3),
            "lookup-after-rollback": ("account_checks.starts.3.lookup_enabled", True),
            "lookup-in-old-release": ("account_checks.starts.0.lookup_enabled", True),
            "older-receipt-confused": ("receipt_lookup.older_and_latest_distinguished", False),
            "lookup-altered-history": ("receipt_lookup.history_unchanged", False),
            "missing-receipt-misreported": ("receipt_lookup.missing_key_empty", False),
            "unexpected-api": ("receipt_lookup.unsupported_before_and_after", False),
            "new-id-after-rollback": ("receipt_lookup.rollback_original_ids_preserved", False),
            "unchecked-receipt": ("receipt_lookup.confirmed", 2),
            "duplicate-ide-upload": ("receipt_lookup.distinct_ide_uploads", 3),
        })
    if release in (62, 63) and mode == "update":
        fields.update({
            "missing-receipt-recovery": ("account_checks.starts.2.receipt_recovery_enabled", False),
            "feature-after-rollback": ("account_checks.starts.3.receipt_recovery_enabled", release == 62),
            "unverified-operator": ("operator_status_tested", True),
            "missing-diagnostics": ("submission_diagnostics.admin_visible", False),
            "lost-original-ide-history": ("restore_readers.0.extension_history_compared", False),
            "lost-returned-ide-history": ("restore_readers.5.checkpoint_history_compared", False),
        })
    if release in (61, 62, 63) and mode in ("install", "update", "final"):
        fields.update({
            "unknown-checkpoint-status": ("ide_backup_status.checkpoints", "unknown"),
            "missing-extension-status": ("ide_backup_status.extensions", None),
        })
        if mode == "update":
            fields.update({
                "lost-revision": ("ide_files_preserved.versions", 1),
                "unchecked-rollback-bytes": ("ide_files_preserved.verified_after_both_switches", False),
                "missing-rehearsal": ("restore_readers.2.checkpoint_history_compared", False),
                "stale-archive": ("restore_readers.3.submission_receipts", 2),
                "wrong-rollback-reader": ("restore_readers.5.reader", current.VERSION),
                "incorrect-latest": ("student_latest_and_previous_best.1.0", 100),
            })
        else:
            fields.update({
                "using-original": ("original_installation_isolated", False),
                "missing-ide-review": ("ide_history.0.checkpoint_history_compared", False),
                "incorrect-official-count": ("ide_history.1.official.published", 1),
                "lost-enrollment": ("ide_history.1.roster.platform_enrollments", 0),
                "missing-archive": ("ide_history.1.learning_checkpoints", 1),
                "boolean-vsix-count": (f"ide_history.{1 if mode == 'final' else 2}.ide_extensions_published", True),
                "unchecked-bytes": ("ide_files_verified_after_reopening", False),
                "missing-download": ("student_pdf_and_download_history", False),
                "incorrect-best": ("student_latest_and_previous_best.1", 60),
            })
        if mode == "final":
            fields.update({
                "readable-original": ("detached.original_unreadable_during_recovery", False),
                "false-latest-comparison": ("detached.latest_data_compared", True),
                "unchecked-closure": ("detached.proof_and_closure_hashes_checked", False),
                "missing-access-review": ("detached.access_review_required", False),
                "missing-confirmation": ("detached.synthetic_confirmation", False),
                "incomplete-rehearsal": ("detached.rehearse_passed", False),
                "wrong-continuity-tool": ("detached.tool_sha256", "0" * 64),
                "invented-online-restore": ("ide_history.1.action", "restore"),
                "unchecked-extension-history": ("ide_history.1.extension_history_compared", False),
                "wrong-sealed-official": ("detached.seal_counts.official.published", 1),
                "wrong-sealed-roster": ("detached.seal_counts.roster_counts.platform_students", 0),
                "wrong-sealed-checkpoints": ("detached.seal_counts.ide_history.learning_checkpoints", 1),
                "boolean-sealed-vsix": ("detached.seal_counts.ide_history.ide_extensions_published", True),
                "wrong-sealed-closures": ("detached.seal_counts.history_counts.reference_closures", 1),
                "wrong-sealed-receipts": ("detached.seal_counts.history_counts.submission_receipts", 1),
                "incomplete-denials": ("detached.rejected", list(gate.FINAL_DENIALS[:-1])),
            })
            for index, denial in enumerate(gate.FINAL_DENIALS):
                fields["unproven-" + denial] = (f"detached.rejected.{index}", "unknown")
    if mode == "update":
        rollback = {56: ("missing-overview-rollback", "old_overview_restored"),
                    57: ("missing-session-rollback", "old_session_behavior_restored"),
                    58: ("missing-board-rollback", "old_board_behavior_restored"),
                    59: ("missing-score-controls-rollback", "old_score_controls_restored"),
                    60: ("missing-faculty-menu-rollback", "prior_faculty_menu_restored"),
                    61: ("missing-faculty-menu-rollback", "prior_faculty_menu_restored"),
                    62: ("missing-faculty-menu-rollback", "prior_faculty_menu_restored"),
                    63: ("missing-faculty-menu-rollback", "prior_faculty_menu_restored")}[release]
        fields.update({
            rollback[0]: ("course_start." + rollback[1], False),
            "wrong-rollback-probe": ("account_checks.starts.3.release", current.VERSION),
            "missing-recovery": ("interruption_recovery", False),
            "missing-css-recovery": ("missing_css_recovery", False),
            **({"wrong-dependency-cache": ("offline_sha256", "0" * 64)} if release in (62, 63) else
               {"wrong-kit-passed": ("operator_status.upgraded.rejected_code", "ready")}),
            "lost-resubmission": ("rollback.resubmission_preserved", False),
            "lost-grades": ("rollback.latest_score", 100),
        })
    else:
        fields.update({
            "missing-restore": ("restored", False),
            "unrevoked-ide-session": ("previous_ide_session_revoked", False),
        })
        if mode == "final":
            fields["false-online-comparison"] = ("restore_history_verified", True)
        else:
            fields["unverified-history"] = ("restore_history_verified", False)
    if mode in gate.CLASS_SIZES:
        students = gate.CLASS_SIZES[mode]
        fields = {
            "wrong-platform": ("target", "macos-arm64"),
            "unverified-production": ("production_approved", True),
            "unverified-seats": ("physical_seats", True),
            "external-account-claim": ("external_google_account_tested", True),
            "unexpected-size": ("students", students + 1),
            "wrong-worker-count": ("workers", 3),
            "client-version-mismatch": ("client_wheel_sha256", "0" * 64),
            "unclean-stop": ("clean_stop", False),
            "missing-submission": ("metrics.submissions", 2 * students - 1),
            "missing-export": ("metrics.verified_exports", 1),
            "previous-score-skipped": ("metrics.previous_verified", students - 1),
            "incomplete-logout": ("metrics.verified_logouts", students - 1),
            "lost-student-file": ("restore.verified_latest", students - 1),
            "missing-privacy-check": ("guidance.other_student_denied", 0),
            "missing-feedback": ("guidance.retained", students - 1),
            "partial-second-wave": ("waves.final.submissions", students - 1),
            "impossible-concurrency": ("waves.first.timeline.0.2", 5),
            "missing-publication": ("portal_reads.states.published", students * 2 - 1),
            "extra-private-field": ("unrequested_user_data", "synthetic"),
        }
        if release >= 59:
            fields.update({
                "untested-timer": ("refresh.timer_checks", 0),
                "partial-lag-sample": ("refresh.samples", 2 * students - 1),
                "unexpected-cadence": ("refresh.pauses.7", 1),
                "unexpected-long-tail": ("refresh.pauses_after_minute.7", 1),
                "invalid-publication-delay": ("refresh.publication_to_visible_seconds.max", -1),
                "excess-late-samples": ("refresh.published_after_minute", 2 * students + 1),
            })
    if release == 62 and mode == "capacity40":
        fields.update({
            "wrong-update": ("update_sha256", "0" * 64),
            "wrong-package": ("archive_sha256", "0" * 64),
            "unissued-setup": ("setup_sha256", "0" * 64),
        })
    for edition in runner.run.EDITION:
        good = json.loads(_read(home / (edition + ".json"), runner.run.PAYLOAD_LIMIT), object_pairs_hook=_unique)

        def compare(row):
            if mode in gate.CLASS_SIZES:
                gate.validate_capacity(row, edition, mode, release)
            else:
                gate.base._exact(row, gate.expected(edition, mode, release), edition)

        compare(good)
        if mode == "capacity40" and release in (61, 62):
            bad = deepcopy(good)
            maxima = [wave["receipt_to_publication_seconds"]["max"] for wave in good["waves"].values()]
            if max(maxima) > 60:
                bad["refresh"].update(published_after_minute=0, late_publication_to_visible_seconds=None)
            elif min(maxima) < 60:
                bad["refresh"].update(published_after_minute=2 * students,
                                      late_publication_to_visible_seconds=good["refresh"]["publication_to_visible_seconds"])
            if good != bad:
                refuse(edition + "/inconsistent-delayed-count", lambda: compare(bad))
        for name, (suffix, value) in fields.items():
            bad = deepcopy(good)
            keys = suffix.split(".")
            parent = bad
            for key in keys[:-1]:
                parent = parent[int(key) if isinstance(parent, list) else key]
            parent[int(keys[-1]) if isinstance(parent, list) else keys[-1]] = value
            refuse(edition + "/" + name, lambda: compare(bad))
    return {"mode": mode, "release": current.VERSION, "count": len(tested), "rejected": tested}


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("mode", choices=("install", "update", "final", *gate.CLASS_SIZES))
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--release", choices=(56, 57, 58, 59, 60, 61, 62, 63), type=int, default=56)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    verified = check(args.home, args.mode, args.release)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(verified, indent=2, sort_keys=True) + "\n")
    print(f"Rejected {verified['count']} malformed {args.mode} receipts and incomplete runs.")
