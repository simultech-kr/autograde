"""Compare saved schema 29 installation evidence. No server or database is opened."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

from check_classwork_update import history, PREVIOUS, IMAGE, SCHEMA
from scripts.delivery_signature.verify import _unique
from scripts.portal_update import interruptions_release as release
from scripts.qa_files import _cli_path, _read

CURRENT = history.snapshot.Snapshot(
    "e27cbae6b2823a8b7250ffa010e7726a0f7cca09",
    "92ce111a2bd04af64af0ea5b66c944480a70aadb87063a06d703100f153d63f6", 488,
    "6006bb7c206548407d98eb2536dcd3da3b50733c23563af6c8de4977ba15d33c")
ASSETS = ROOT / "docs/testing/assets/grade223"
CLEAR = dict(interrupted=0, waiting=0, running=0, other_failures=0)


def material(media, maintenance=None):
    from scripts import build_interruptions_update as tool
    pins = {}
    for number, source in enumerate((PREVIOUS, CURRENT), 1):
        root, _, editions = history._candidate(media, source)
        assert source.revision == release.COMMITS[number]
        for edition in ("standard", "google"):
            assert release.INSTALLERS[edition, number] == editions[edition]["zip_sha256"]
            pins[edition, number] = root / "portal" / f"Autograde-Portal-{edition}.zip"
    folder = maintenance or media / tool.FOLDER
    assert folder.name == tool.FOLDER
    digest, name = tool.pack(folder, check=True)
    updater = folder / tool.NAME
    assert sha256(_read(updater, 2 << 20)).hexdigest() == tool.PIN
    proof = dict(updater_sha256=tool.PIN, maintenance_sha256=digest, maintenance=name,
                 source_commit=release.COMMITS[1], target_commit=release.COMMITS[2])
    return updater, pins, proof


def _contract(row, proof, edition, interrupted):
    """Whitelist all fields. Only file counts, byte sizes and empty mount counts vary by run."""
    health = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    assert type(row["bytes"]) is int and 0 < row["bytes"] < 1 << 34
    scratch = dict(scratch_removed=True)
    if row["scratch_removed"] is False:
        assert type(row["retained_empty_directories"]) is int and row["retained_empty_directories"] in (4, 7)
        scratch = dict(scratch_removed=False, retained_empty_directories=row["retained_empty_directories"])
    switches = []
    actions = (("upgrade", "upgraded"), ("rollback", "rolled-back"), ("upgrade", "upgraded"))
    for (action, status), event in zip(actions, row["switches"], strict=True):
        count = event["unchanged_files"]
        assert type(count) is int and 0 < count < 1 << 30
        switches.append(dict(action=action, status=status, backup_checks=2, schema_verification=SCHEMA,
                             installed_tree_matched=True, unchanged_files=count, proxy_changed=False,
                             no_pending=True, grading_at_switch=dict(CLEAR, interrupted=int(interrupted))))
    return dict(proof, platform="macos", operator_zip=edition, google_available=edition == "google",
                archive_sha256=release.INSTALLERS[edition, 1], target_sha256=release.INSTALLERS[edition, 2],
                modified=False, image=IMAGE, worker_count=2, production_approved=False, source_files=489,
                release_id={"standard": "classroom-3448a0899a955335", "google": "classroom-5b6dce664de9ddc3"}[edition],
                wheel_sha256="76abdf0045f46de819a5085bb590146e1220fb19723d35ba1a9f360b1e5f4572",
                passed=True, local_https=True, synthetic=True, stopped=True, replacement_restore=True,
                restored_to_new_install=True, switches=switches, routes=[dict(internal=health, https=health)] * 5,
                bytes=row["bytes"], **scratch)


def _exact(row, expected):
    # JSON numbers, booleans and strings must remain distinct. No extra fields.
    assert json.dumps(row, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True, allow_nan=False)


def verify_class(row, proof, edition):
    expected = _contract(row, proof, edition, False)
    expected.update(worker_card="ok", python_validation=[100, 0], superseded_backup_rejected=True,
                    stale_report_rejected=True, teacher_scoped=True, mfa=True, privileged_status_denied=True,
                    ttl_present=True, external_certificate_warning=True)
    expected["comparisons"] = [dict(receipts=n, revisions=m, offline_match=True)
                               for n, m in [(2, 2)] * 2 + [(2, 3)] + [(4, 3)] * 5]
    for key, receipts, revisions, grants in (("initial", 2, 2, 1), ("report_state", 2, 3, 1),
                                             ("final_state", 4, 3, 2)):
        expected[key] = dict(schema=29, integrity_checked=True, migration_verified=True,
                             receipts=receipts, report_revisions=revisions, deadline_grants=grants)
    checks = dict(gradebook_preserved=True, withdrawn_consent_preserved=True, personal_material_verified=True,
                  report_evidence_preserved=True, other_downloads_denied=True)
    before = dict(checks, receipts=2, report_revisions=2, deadline_grants=1)
    after = dict(checks, receipts=4, report_revisions=3, deadline_grants=2)
    expected["report_update"] = dict(preserved=before, previous_student_cookies_rejected=True,
                                     readiness_checked=True, report_only_warning=True, submission_delta=0,
                                     report_revisions=3, receipts=2)
    expected["resubmissions"] = dict(after, previous_best=[100, 60], latest=[60, 100],
                                     checked_exports=["latest", "best"], stale_archive_rejected=True,
                                     deadline_students_checked=2)
    expected["after_rollback"] = expected["after_restore"] = after
    _exact(row, expected)


def verify_incident(row, proof, edition):
    expected = _contract(row, proof, edition, True)
    expected.update(comparisons=[dict(receipts=1, offline_match=True, report_assigned=False, restored=False)] * 6,
                    unresolved=[1, 1, 0, 0], receipts=1, published=1, retries=1, synthetic_result=100,
                    recovery=dict(same_receipt=True, same_failure=True, earlier_score_absent=True,
                                  retry_count=1, duplicate_status=409, teacher_denied=403,
                                  stale_backup_rejected=True, restored_score=100, source_verified=True))
    _exact(row, expected)


def read(name):
    return json.loads(_read(ASSETS / name, 65536), object_pairs_hook=_unique)


def records(proof):
    _exact(read("package.json"), dict(proof, installed_now=False, media_verified=True))
    total = directories = 0
    for ed in ("standard", "google"):
        for prefix, check in (("", verify_class), ("incident-", verify_incident)):
            row = read(prefix + ed + ".json")
            check(row, proof, ed)
            total += row["bytes"]
            directories += row.get("retained_empty_directories", 0)
    pins = {name: proof[name] for name in ("maintenance", "maintenance_sha256", "updater_sha256")}
    commands = {page + "/" + ed: 12 for page in ("Mac.html", "START.html") for ed in ("standard", "google")}
    ui = dict(chrome="159.0.8154.113", copy_intercepted=True, external_requests=0, fallback=True, keyboard=True,
              layouts=64, print=True, themes=["light", "dark"], widths=[320, 390, 620, 621, 820, 821, 1024, 1366])
    _exact(read("guide.json"), dict(pins, bash=commands, browser=ui))
    result = read("regression.json")
    modules = """interruptions_update interruptions_update_recovery classwork_update classwork_update_recovery
                 deadlines_guide deadlines_update deadlines_recovery operations_history_update operations_history
                 backup_report_health deadline_lifecycle portal_student_deadlines portal_update operations_check
                 operations_guidance operations_records grading_events grading_report grading_check grading_recovery
                 operations_interruptions interruption_board current_portal restore_lab_reports""".split()
    _exact(result, dict(modules=modules, tests=500, passed=True, scratch_removed=True, skipped=0,
                        production_approved=False))
    return dict(rehearsals=["standard", "incident-standard", "google", "incident-google"],
                switches=12, comparisons=28, restored_installations=4, guide_layouts=64,
                temporary_file_bytes=total, retained_empty_directories=directories,
                regression_cases=result["tests"], production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--verify", action="store_true", help="Also verify all four saved installation records")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -ISB with assertions enabled")
    _, _, proof = material(args.media)
    if args.verify:
        proof.update(records(proof))
    print(json.dumps(dict(proof, media_verified=True, installed_now=False), sort_keys=True))
