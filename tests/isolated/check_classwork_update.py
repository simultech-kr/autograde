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

import check_operations_candidate as history
from scripts.delivery_signature.verify import _unique
from scripts.portal_update import classwork_release as release
from scripts.qa_files import _cli_path, _read

IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45"
         "@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
PREVIOUS = history.snapshot.Snapshot(
    "3d1ca87cd4bab7af79e563882b7354489ce38dfb",
    "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e", 486,
    "3b43aa59560d9988d792988849eba406474aa143440c1a1aead4c8559600763a")
CURRENT = history.snapshot.Snapshot(
    "7e38d1d20d87abd2196773b41fe089cbe69626a9",
    "18e91402b22861c2127b9fb6192ffd8db8bd142c2c17e7ae8cc5e4029d542580", 487,
    "9ea0049a8b0c4546049d54083843d698b5a033539747a908871cdccc5d70d3fe")
SCHEMA = dict(verified=True, from_schema=29, to_schema=29, data_changed=False)


def material(media, maintenance=None):
    from scripts import build_classwork_update as tool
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


def _saved(row, proof, edition):
    """Verify the classroom events, independently of its changing trial directory and byte size."""
    for key, value in proof.items():
        assert row[key] == value
    expected = dict(platform="macos", operator_zip=edition, google_available=edition == "google",
                    archive_sha256=release.INSTALLERS[edition, 1], target_sha256=release.INSTALLERS[edition, 2],
                    modified=False, image=IMAGE, worker_count=2, worker_card="ok", python_validation=[100, 0],
                    production_approved=False, source_files=489,
                    release_id={"standard": "classroom-3448a0899a955335", "google": "classroom-5b6dce664de9ddc3"}[edition],
                    wheel_sha256="76abdf0045f46de819a5085bb590146e1220fb19723d35ba1a9f360b1e5f4572")
    for key, value in expected.items():
        assert row[key] == value and type(row[key]) is type(value)
    for key in ("passed", "local_https", "synthetic", "stopped", "superseded_backup_rejected",
                "stale_report_rejected", "replacement_restore", "restored_to_new_install", "teacher_scoped",
                "mfa", "privileged_status_denied", "ttl_present", "external_certificate_warning"):
        assert row[key] is True
    assert type(row["bytes"]) is int and row["bytes"] > 0
    if row["scratch_removed"] is not True:
        assert row["scratch_removed"] is False and row["retained_empty_directories"] in (4, 7)
    health = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    assert row["routes"] == [dict(internal=health, https=health)] * 5
    assert row["comparisons"] == [dict(receipts=n, revisions=m, offline_match=True)
                                  for n, m in [(2, 2)] * 2 + [(2, 3)] + [(4, 3)] * 5]
    for key, receipts, revisions, grants in (("initial", 2, 2, 1), ("report_state", 2, 3, 1),
                                             ("final_state", 4, 3, 2)):
        assert row[key] == dict(schema=29, integrity_checked=True, migration_verified=True,
                                receipts=receipts, report_revisions=revisions, deadline_grants=grants)
    checks = dict(gradebook_preserved=True, withdrawn_consent_preserved=True, personal_material_verified=True,
                  report_evidence_preserved=True, other_downloads_denied=True)
    before = dict(checks, receipts=2, report_revisions=2, deadline_grants=1)
    after = dict(checks, receipts=4, report_revisions=3, deadline_grants=2)
    assert row["report_update"] == dict(preserved=before, previous_student_cookies_rejected=True,
                                        readiness_checked=True, report_only_warning=True, submission_delta=0,
                                        report_revisions=3, receipts=2)
    assert row["resubmissions"] == dict(after, previous_best=[100, 60], latest=[60, 100],
                                        checked_exports=["latest", "best"], stale_archive_rejected=True,
                                        deadline_students_checked=2)
    assert row["after_rollback"] == row["after_restore"] == after
    actions = (("upgrade", "upgraded"), ("rollback", "rolled-back"), ("upgrade", "upgraded"))
    for (action, status), event in zip(actions, row["switches"], strict=True):
        count = event["unchanged_files"]
        assert type(count) is int and count > 0
        assert event == dict(action=action, status=status, backup_checks=2, schema_verification=SCHEMA,
                             installed_tree_matched=True, unchanged_files=count, proxy_changed=False,
                             no_pending=True)


def records(proof):
    data = ROOT / "docs/testing/assets/grade218"

    def read(name):
        return json.loads(_read(data / name, 65536), object_pairs_hook=_unique)

    assert read("package.json") == dict(proof, installed_now=False, media_verified=True)
    for ed in ("standard", "google"):
        _saved(read(ed + ".json"), proof, ed)
    guide = read("guide.json")
    for key in ("maintenance", "maintenance_sha256", "updater_sha256"):
        assert guide[key] == proof[key]
    assert guide["bash"] == {page + "/" + ed: 12 for ed in ("standard", "google")
                             for page in ("START.html", "Mac.html")}
    ui = guide["browser"]
    assert ui["widths"] == [320, 390, 620, 621, 820, 821, 1024, 1366] and ui["themes"] == ["light", "dark"]
    assert ui["layouts"] == 64 and ui["external_requests"] == 0
    assert all(ui[k] is True for k in ("copy_intercepted", "fallback", "keyboard", "print"))
    tests = read("regression.json")
    assert tests["passed"] is tests["scratch_removed"] is True and tests["skipped"] == 0
    assert tests["production_approved"] is False and tests["tests"] == 208 and len(set(tests["modules"])) == 11
    assert {"classwork_update", "classwork_update_recovery"} <= set(tests["modules"])
    return dict(rehearsals=["standard", "google"], switches_per_edition=3, comparisons_per_edition=8,
                guide_layouts=64, regression_cases=tests["tests"], production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--verify", action="store_true", help="Also verify both saved installation records")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -ISB with assertions enabled")
    _, _, proof = material(args.media)
    if args.verify:
        proof.update(records(proof))
    print(json.dumps(dict(proof, media_verified=True, installed_now=False), sort_keys=True))
