"""Strict acceptance schema for the Ubuntu ARM64 classroom recovery rehearsal."""
import re
from uuid import UUID

from scripts.build_operator_rehearsal import PIN as CHECKER
from scripts.build_retry_update import PIN as UPDATER
from scripts.portal_installer.rehearsal import IMAGE
from scripts.portal_update.retry_release import COMMITS, INSTALLERS

if __package__:
    from .login_update_proof import ROUTES, UPDATED as ORIGINAL, _exact
else:
    from login_update_proof import ROUTES, UPDATED as ORIGINAL, _exact


RELEASE_IDS = {"standard": "classroom-17251deeb2f8ea41", "google": "classroom-7ca1c1bff0fa3a87"}
UPDATED = "36162376565246adf73be929d889c98c27b87b146c8b37650d7233ed6a9b98f6"
STUDENTS = 40
ERROR = "Incomplete or unexpected Ubuntu recovery update evidence"


def _guest(guest):
    if type(guest) is not dict:
        raise ValueError(ERROR)
    python, boot = guest.get("python"), guest.get("boot_id")
    if (type(python) is not str or not re.fullmatch(r"3\.12\.(0|[1-9][0-9]{0,2})", python)
            or type(boot) is not str or len(boot) != 36):
        raise ValueError(ERROR)
    try:
        identity = UUID(boot)
    except ValueError:
        raise ValueError(ERROR) from None
    if identity.version != 4:
        raise ValueError(ERROR)
    return dict(ubuntu="24.04", architecture="aarch64", python=python, node="v26.15.1",
                boot_id=str(identity), network_interfaces=["lo"], containers_remaining=0,
                instructor_status_denials=3, checker_sha256=CHECKER)


def _switch(status, receipts):
    return dict(status=status, receipts=receipts, backup_checks=2, runtime_verified=True,
                configuration_and_databases_unchanged=True)


def validate(report, edition):
    """Check the complete record before archival. The host also checks input and console hashes."""
    if type(edition) is not str or edition not in RELEASE_IDS or type(report) is not dict:
        raise ValueError(ERROR)
    size, recovery = report.get("temporary_file_bytes"), report.get("recovery")
    if type(size) is not int or not 0 < size < 1 << 63 or type(recovery) is not dict:
        raise ValueError(ERROR)
    # check_retry_update._recover polls immediately, then every three seconds for up to 360s.
    snapshots = recovery.get("snapshots")
    if type(snapshots) is not int or not 1 <= snapshots <= 121:
        raise ValueError(ERROR)
    expected = dict(
        guest=_guest(report.get("guest")), platform="ubuntu", operator_zip=edition,
        google_available=edition == "google", archive_sha256=INSTALLERS[edition, 1],
        target_sha256=INSTALLERS[edition, 2], source_commit=COMMITS[1], modified=False,
        release_id=RELEASE_IDS[edition], source_files=459, wheel_sha256=ORIGINAL,
        target_wheel_sha256=UPDATED, updater_sha256=UPDATER, image=IMAGE,
        worker_count=2, routes=[dict(internal=ROUTES, https=ROUTES)] * 3, cli_help=True,
        login_successes=[STUDENTS] * 3, login_panel=[True] * 3,
        recovery=dict(fault="temporary_local_socket_alias_unavailable", interrupted=STUDENTS,
                      published=STUDENTS, receipt_checks=STUDENTS, rollback_audits=STUDENTS,
                      snapshots=snapshots, stale_rejected=True, duplicate_rejected=True),
        upgrade=_switch("upgraded", STUDENTS), rollback=_switch("rolled-back", STUDENTS * 2),
        stale_backup_rejected=True, up_to_date_verified=True, final_backup_receipts=STUDENTS * 2,
        students=STUDENTS, submissions=STUDENTS * 2, improved=STUDENTS // 2, regressed=STUDENTS // 2,
        instructor_exports=["latest", "best"], originals_matched=True, student_source_downloads=STUDENTS * 3,
        cross_student_denials=STUDENTS, stopped=True, passed=True, synthetic=True, production_approved=False,
        temporary_file_bytes=size, scratch_removed=True,
    )
    try:
        _exact(report, expected)
    except ValueError:
        # Suppress data-bearing errors and reject extra fields, including nested lists and mappings.
        raise ValueError(ERROR) from None
