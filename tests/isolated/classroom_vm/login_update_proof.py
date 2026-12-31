"""Host-side, closed report schema for the isolated Ubuntu login update rehearsal."""
import re
from uuid import UUID

from scripts.build_operator_rehearsal import PIN as CHECKER
from scripts.check_login_update import STUDENTS, UPDATER, proof
from scripts.portal_installer.rehearsal import IMAGE
from scripts.portal_update.login_release import COMMITS, INSTALLERS


RELEASE_IDS = {"standard": "classroom-b12a251d2ec58051", "google": "classroom-e7354edbdf4fe40f"}
ORIGINAL = "c963854ad859be688e73636d62399fbc4bf99946c6c524089b8c5a5555a31878"
UPDATED = "5f730fda1ade2a10bf34ff2b34a7a7939c0d98c466ec5b1c9fd0e432566e7fb5"
ROUTES = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                        "student_bootstrap", "student_portal", "web"), True)
ERROR = "Incomplete or unexpected Ubuntu login update evidence"


def _exact(value, expected):
    """Python considers 1 == True and 40.0 == 40. Do not admit either substitution."""
    if type(value) is not type(expected):
        raise ValueError(ERROR)
    if isinstance(expected, dict):
        if value.keys() != expected.keys():
            raise ValueError(ERROR)
        for key in expected:
            _exact(value[key], expected[key])
    elif isinstance(expected, list):
        for item, wanted in zip(value, expected, strict=True):
            _exact(item, wanted)
    elif value != expected:
        raise ValueError(ERROR)


def _overlap(values):
    """The login burst starts while grading is running. The queue can drain by its end."""
    def number(item, key, low, high):
        value = item.get(key) if type(item) is dict else None
        if type(value) is not int or not low <= value <= high:
            raise ValueError(ERROR)
        return value

    def sample(key, min_running, limit):
        item = values.get(key) if type(values) is dict else None
        running = number(item, "running", min_running, 2)
        # At least one other receipt must still be waiting at the start of the burst.
        return dict(running=running, pending=number(item, "pending", running + min_running, limit))

    before = sample("before", 1, STUDENTS)
    after = sample("after", 0, before["pending"])
    longest = number(values, "max_ms", 1, 60_000)
    return dict(before=before, after=after, retries=0, login_successes=STUDENTS,
                operations_successes=STUDENTS * 2, p95_ms=number(values, "p95_ms", 1, longest),
                max_ms=longest, results_verified=STUDENTS)


def validate(report, edition):
    """Reject unknown or missing fields before a guest report may be retained.

    The caller checks the original files, console sequence and raw byte digest.
    Like these checks, this is a trial consistency check, not a signature.
    """
    if type(edition) is not str or edition not in RELEASE_IDS or type(report) is not dict:
        raise ValueError(ERROR)
    guest = report.get("guest")
    size = report.get("temporary_file_bytes")
    if type(guest) is not dict or type(size) is not int or not 0 < size < 1 << 63:
        raise ValueError(ERROR)
    python = guest.get("python")
    boot = guest.get("boot_id")
    if (type(python) is not str or not re.fullmatch(r"3\.12\.(0|[1-9][0-9]{0,2})", python)
            or type(boot) is not str or len(boot) != 36):
        raise ValueError(ERROR)
    try:
        identity = UUID(boot)
    except ValueError:
        raise ValueError(ERROR) from None
    if identity.version != 4:
        raise ValueError(ERROR)

    def switch(status, receipts):
        return dict(status=status, receipts=receipts, backup_checks=2, runtime_verified=True,
                    configuration_and_databases_unchanged=True)

    # Do not preserve free-form strings such as logs, account IDs or submission contents.
    _exact(report, dict(
        guest=dict(ubuntu="24.04", architecture="aarch64", python=python, node="v26.15.1",
                   boot_id=str(identity), network_interfaces=["lo"], containers_remaining=0,
                   instructor_status_denials=3, checker_sha256=CHECKER),
        platform="ubuntu", operator_zip=edition, google_available=edition == "google",
        archive_sha256=INSTALLERS[edition, 1], target_sha256=INSTALLERS[edition, 2],
        source_commit=COMMITS[1], modified=False, release_id=RELEASE_IDS[edition], source_files=459,
        wheel_sha256=ORIGINAL, target_wheel_sha256=UPDATED, updater_sha256=UPDATER, image=IMAGE,
        worker_count=2, routes=[dict(internal=ROUTES, https=ROUTES)] * 3, cli_help=True,
        login_successes=[STUDENTS] * 3, login_panel=[False, True, False], overlap=_overlap(report.get("overlap")),
        updated_counts=dict(succeeded=STUDENTS, rejected=0, limited=0, auth_busy=0, service_busy=0, failed=0),
        upgrade=switch("upgraded", STUDENTS), rollback=switch("rolled-back", STUDENTS * 2),
        stale_backup_rejected=True, up_to_date_verified=True, final_backup_receipts=STUDENTS * 2,
        students=STUDENTS, submissions=STUDENTS * 2, improved=STUDENTS // 2, regressed=STUDENTS // 2,
        instructor_exports=["latest", "best"], originals_matched=True, student_source_downloads=STUDENTS * 3,
        cross_student_denials=STUDENTS, stopped=True, passed=True, synthetic=True, production_approved=False,
        temporary_file_bytes=size, scratch_removed=True,
    ))
    proof(report, edition)
