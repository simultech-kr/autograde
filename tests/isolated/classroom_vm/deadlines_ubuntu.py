"""Rehearse the first-start SQLite migration and new installations on two isolated Ubuntu seats."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from uuid import UUID

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
import deadlines_guest
import history_ubuntu as history
from scripts import build_deadlines_update as kit, build_deadlines_site as site
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require

inputs = _private_module("gradebook_ubuntu_inputs")
base, EDITIONS, IMAGE, CHECKER = inputs.base, inputs.EDITIONS, inputs.IMAGE, inputs.CHECKER
COMMITS, INSTALLERS = kit.release.COMMITS, kit.release.INSTALLERS
ERROR = "학생별 마감판의 Ubuntu 수업 시험과 갱신·복구·현장 점검 기록을 확인하세요."
MAC = {
    "standard": "68c0b075a1d5edea56acd26944a68614665085dd5c9e7f1b63823dd53eef77f0",
    "google": "a1867050a8c82be096a575887426f95472ad45c1fb997ed0ca5a27f129a6da97",
}
ZIP = "929ab822bdd1945561f21bf8a1ce63cec1a523d128b2a9bc839d7b69c5739877"
WHEEL = "76abdf0045f46de819a5085bb590146e1220fb19723d35ba1a9f360b1e5f4572"


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    raw = _read(ROOT / "docs/testing/assets/grade209" / f"{edition}.json", 64 << 10)
    _require(sha256(raw).hexdigest() == MAC[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["source_commit"] == COMMITS[1] and row["archive_sha256"] == INSTALLERS[edition, 1]
             and row["target_commit"] == COMMITS[2] and row["target_sha256"] == INSTALLERS[edition, 2]
             and row["maintenance_sha256"] == ZIP and row["updater_sha256"] == kit.PIN
             and row["image"] == IMAGE and row["operator_zip"] == edition and row["platform"] == "macos"
             and row["support_fingerprint"] == site.MANIFESTS[edition][:16]
             and row["restart_schema"] == 29 and row["upgrade"]["rollback_supported"] is False
             and row["backup_receipts"] == 4 and row["deadline_grants"] == 1
             and row["production_approved"] is False
             and row["stopped"] is row["passed"] is row["synthetic"] is row["local_https"] is True, ERROR)
    return row


def fresh_reference(edition):
    # The fresh class has the same enrollment, report, backup and access checks
    # as the prior release. Only the installed version and its contents change.
    pin = site.MANIFESTS[edition][:16]
    return dict(history.fresh_reference(edition), archive_sha256=INSTALLERS[edition, 2],
                source_commit=COMMITS[2], source_files=489, wheel_sha256=WHEEL,
                support_fingerprint=pin, release_id="classroom-" + pin)


def field_reference(edition):
    return {key: dict(row, release=kit.LABEL) for key, row in history.field_reference(edition).items()}


def _commands():
    return {name: cmd.replace(history.site.COMMAND, site.COMMAND) for name, cmd in history._commands().items()}


def _diagnostics():
    stale, _, pending = inputs.expected("arm64")
    return [pending, stale]


def validate(report, edition, retry=False):
    _require(not retry and edition in EDITIONS and type(report) is dict and type(report.get("guest")) is dict, ERROR)
    guest = report["guest"]
    boot, python, size = guest.get("boot_id"), guest.get("python"), report.get("bytes")
    _require(type(boot) is str and len(boot) == 36 and UUID(boot).version == 4 and str(UUID(boot)) == boot
             and type(python) is str and re.fullmatch(r"3\.12\.(0|[1-9][0-9]{0,2})", python)
             and type(size) is int and 0 < size < 16 << 30, ERROR)
    expected = reference(edition)
    expected.pop("retained_empty_directories")
    expected.update(platform="ubuntu", bytes=size, scratch_removed=True,
                    guest=dict(ubuntu="24.04", architecture="aarch64", python=python, node="v26.15.1",
                               network_interfaces=["lo"], boot_id=boot, containers_remaining=0, checker_sha256=CHECKER),
                    interruption=dict(after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                                      same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                                      submission_receipts=2, report_revisions=2),
                    fresh_install=fresh_reference(edition), field_checks=field_reference(edition))
    expected["routes"].append(expected["routes"][0])
    rows = report.get("diagnostics")
    expected["diagnostics"] = _diagnostics()
    _require(type(rows) is list and len(rows) == len(expected["diagnostics"]), ERROR)
    for row, template in zip(rows, expected["diagnostics"], strict=True):
        elapsed = row.get("elapsed_seconds") if type(row) is dict else None
        _require(type(elapsed) is int and elapsed >= 0, ERROR)
        template["elapsed_seconds"] = elapsed
    _require(base.vm.encode(report) == base.vm.encode(expected), ERROR)


# Exercise recovery BEFORE the first successful switch. Once the new server
# starts the previous binary cannot read the migrated database.
_RECOVERY = '''
        upgrade = lesson._upgrade

        def recover_then_upgrade(instance, options):
            assert instance is app
            interrupted_switch(instance, options, lesson)
            check_server("after_recovery", instance, edition, False)
            return upgrade(instance, options)

        lesson._upgrade = recover_then_upgrade
        lesson.exercise(app, args)
'''


def payload(cpu, edition):
    _require(cpu == "arm64" and edition in EDITIONS, ERROR)
    parts = base.helpers()
    del parts["connection_release.py"]
    parts.update(deadlines_guest.helpers())
    parts[site.COMMAND] = site.files()[site.COMMAND]
    _require(sha256(parts[site.COMMAND]).hexdigest() == site.PIN, ERROR)
    field = (history._FIELD.replace("@COMMANDS@", repr(_commands())).replace("@RESULT@", repr(field_reference(edition)))
             .replace("@TOOL@", repr(site.COMMAND)).replace("@PIN@", repr(site.PIN)))
    fresh = history._FRESH.replace('        check_server("after_recovery", app, edition, False)\n', '')
    program = inputs.guest(cpu).decode()
    _require(program.count("receipts=4") == 3, ERROR)
    program = program.replace("receipts=4", "receipts=2")
    for before, after in (
        ('"progress_release", "gradebook_release"', '"progress_release", "deadlines_release"'),
        ("After resubmission and rollback", "Before the first schema upgrade"),
        # Before any upgrade app.profile points to the installation request.
        # The interrupted command must target the installed profile, just as the CLI does.
        ('"upgrade", "--profile", app.profile,', '"upgrade", "--profile", root / "deployment.json",'),
        ('proof["checks"]["submission_receipts"] == 4', 'proof["checks"]["submission_receipts"] == 2'),
        (repr(inputs.expected(cpu)), repr(_diagnostics())),
        ("        lesson.exercise(app, args)\n        interrupted_switch(app, args, lesson)", field + _RECOVERY),
        ("        check_ports()\n        assert log", fresh.replace("@ZIP@", repr(ZIP)) + "        check_ports()\n        assert log"),
        ('log["final_backup_receipts"] == 4', 'log["backup_receipts"] == 4'),
    ):
        _require(program.count(before) == 1, ERROR)
        program = program.replace(before, after)
    parts["seat_update_guest.py"] = program.encode()
    parts["fast_update_trial"] = base.vm.DRIVER.replace(
        b"login_update_guest.py", b"seat_update_guest.py").replace(b"@EDITION@", edition.encode("ascii"))
    parts["seat_lesson.py"] = deadlines_guest.lesson()
    for name, data in parts.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    return parts


inputs.kit, inputs.COMMITS, inputs.INSTALLERS = kit, COMMITS, INSTALLERS
inputs.MAC, inputs.reference, base.trial.reference = MAC, reference, reference
inputs.payload, inputs.ERROR = payload, ERROR


def manifest(media, edition, tar=None, *, retry=False):
    _require(not retry and edition in EDITIONS, ERROR)
    _require(site.build(media / site.FOLDER, check=True)["verified"], ERROR)
    return inputs.manifest(media, edition, tar, cpu="arm64")
