"""Exercise and interrupt both directions of one reviewed schema-29 update in isolated Ubuntu."""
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
import classwork_guest
import history_ubuntu as history
from scripts import build_classwork_update as kit, build_classwork_site as site
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require

inputs = _private_module("gradebook_ubuntu_inputs")
base, EDITIONS, IMAGE, CHECKER = inputs.base, inputs.EDITIONS, inputs.IMAGE, inputs.CHECKER
amd = inputs.prior.amd
COMMITS, INSTALLERS = kit.release.COMMITS, kit.release.INSTALLERS
ERROR = "과제·보고서 보호판의 설치 원본, 갱신과 복귀 시점의 시험 기록을 확인하세요."
MAC = {
    "standard": "167973f31399565f18f767aaa9421e15e7f67e89196de913f0d7080a63b1f9b9",
    "google": "6480a107c0d164cfbd5fadf6ee4e0288a4ca6db0ade44e5df1561b8d091bee73",
}
ZIP = "5fde58ee110ad1d7081947386f5cef530a873c5ab19776252e20b87f4d2fbc71"
CPUS = {"arm64": ("aarch64", "v26.15.1", IMAGE, CHECKER),
        "amd64": ("x86_64", "v24.18.0", amd.IMAGE, amd.CHECKER)}


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    raw = _read(ROOT / "docs/testing/assets/grade218" / f"{edition}.json", 65536)
    _require(sha256(raw).hexdigest() == MAC[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["source_commit"] == COMMITS[1] and row["archive_sha256"] == INSTALLERS[edition, 1]
             and row["target_commit"] == COMMITS[2] and row["target_sha256"] == INSTALLERS[edition, 2]
             and row["maintenance_sha256"] == ZIP and row["updater_sha256"] == kit.PIN
             and row["image"] == IMAGE and row["operator_zip"] == edition and row["platform"] == "macos"
             and row["production_approved"] is False
             and row["stopped"] is row["passed"] is row["synthetic"] is row["local_https"] is True
             and row["final_state"]["receipts"] == 4 and row["final_state"]["deadline_grants"] == 2
             and row["stale_report_rejected"] and row["restored_to_new_install"]
             and [r["action"] for r in row["switches"]] == ["upgrade", "rollback", "upgrade"], ERROR)
    return row


def _commands():
    return {name: cmd.replace(history.site.COMMAND, site.COMMAND) for name, cmd in history._commands().items()}


def field_reference(edition):
    rows = {key: dict(row, release=kit.LABEL) for key, row in history.field_reference(edition).items()}
    rows["restored"] = rows.pop("fresh")
    rows["rollback_recovered"] = rows["stopped_files"]
    rows["rolled_back"] = rows["after_recovery"]
    return rows


def _diagnostics(cpu):
    stale, reverse, pending = inputs.expected(cpu)
    return [stale, pending, reverse, pending.copy()]


def interruption(action):
    return dict(action=action, after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                submission_receipts=2 if action == "upgrade" else 4,
                report_revisions=2 if action == "upgrade" else 3)


def validate(report, edition, retry=False, *, cpu="arm64"):
    """Only accept a closed VM's exact, aggregate result. Any unexpected field is a failure."""
    _require(not retry and cpu in CPUS and edition in EDITIONS and type(report) is dict
             and type(report.get("guest")) is dict, ERROR)
    arch, node, image, checker = CPUS[cpu]
    guest = report["guest"]
    boot, python, size = guest.get("boot_id"), guest.get("python"), report.get("bytes")
    _require(type(boot) is str and len(boot) == 36 and UUID(boot).version == 4 and str(UUID(boot)) == boot
             and type(python) is str and re.fullmatch(r"3\.12\.(0|[1-9][0-9]{0,2})", python)
             and type(size) is int and 0 < size < 16 << 30, ERROR)
    expected = reference(edition)
    expected.pop("retained_empty_directories")
    expected.update(platform="ubuntu", bytes=size, scratch_removed=True, image=image,
                    guest=dict(ubuntu="24.04", architecture=arch, python=python, node=node,
                               network_interfaces=["lo"], boot_id=boot, containers_remaining=0, checker_sha256=checker),
                    interruptions=[interruption("upgrade"), interruption("rollback")],
                    field_checks=field_reference(edition), diagnostics=_diagnostics(cpu))
    # Two additional starts check the recovered, unchanged installation in both directions.
    expected["routes"] += expected["routes"][:2]
    rows = report.get("diagnostics")
    _require(type(rows) is list and len(rows) == len(expected["diagnostics"]), ERROR)
    for row, template in zip(rows, expected["diagnostics"], strict=True):
        elapsed = row.get("elapsed_seconds") if type(row) is dict else None
        _require(type(elapsed) is int and elapsed >= 0, ERROR)
        template["elapsed_seconds"] = elapsed
    _require(base.vm.encode(report) == base.vm.encode(expected), ERROR)


def _once(text, old, new):
    _require(text.count(old) == 1, ERROR)
    return text.replace(old, new)


# The failure injector is installed only in the guest test client. The regular
# updater executes all plans, refusals, recoveries and successful switches.
_RUN = '''
        from contextlib import contextmanager
        log["interruptions"] = []
        switch_program = lesson.replace
        serve = app.serving

        @contextmanager
        def observed_start():
            with serve():
                if log.get("replacement_restore"):
                    check_server("restored", app, edition, True)
                elif len(log["switches"]) == 1 and "upgraded" not in field:
                    other = "google" if edition == "standard" else "standard"
                    check_server("wrong_edition", app, other, False)
                    check_server("upgraded", app, edition, True)
                yield

        def exercise_switch(instance, options, manifest, snapshot, *, rollback=False):
            assert instance is app
            if len(log["switches"]) < 2:
                action = "rollback" if rollback else "upgrade"
                snapshot = interrupted_switch(instance, options, lesson, action)
                key = "rollback_recovered" if rollback else "after_recovery"
                check_server(key, instance, edition, False)
            switch_program(instance, options, manifest, snapshot, rollback=rollback)
            if rollback:
                check_server("rolled_back", instance, edition, False)

        lesson.replace = exercise_switch
        app.serving = observed_start
        lesson.exercise(app, args)
        check_server("stopped_files", app, edition, False)
        assert field == expected_field and len(log["switches"]) == 3
        log.update(field_checks=field, target_commit=lesson.connection_release.COMMITS[2],
                   maintenance_sha256=@ZIP@, maintenance=@FILE@)
'''


def _program(cpu, edition):
    field = history._FIELD.split("        history = lesson._history")[0]
    field = (field.replace("@COMMANDS@", repr(_commands())).replace("@RESULT@", repr(field_reference(edition)))
             .replace("@TOOL@", repr(site.COMMAND)).replace("@PIN@", repr(site.PIN)))
    apply = _RUN.replace("@ZIP@", repr(ZIP)).replace("@FILE@", repr(kit.FOLDER + ".zip"))
    program = inputs.guest(cpu).decode()
    for old, new in (
        ('"progress_release", "gradebook_release"', '"progress_release", "classwork_release"'),
        (repr(inputs.expected(cpu)), repr(_diagnostics(cpu))),
        ("def interrupted_switch(app, args, lesson):", "def interrupted_switch(app, args, lesson, action):"),
        ("After resubmission and rollback,", "Before a program switch,"),
        ("    backup = app.backup(0, receipts=4)",
         '    reverse = action == "rollback"\n    count, reports = (4, 3) if reverse else (2, 2)\n'
         '    backup = app.backup(0, receipts=count)'),
        ('folder = app.stage / "interruption"', 'folder = app.stage / ("interruption-" + action)'),
        ('"upgrade", "--profile", app.profile,', 'action, "--profile", root / "deployment.json",'),
        ('lesson.connection_release.COMMITS[1][:12]', 'lesson.connection_release.COMMITS[2 if reverse else 1][:12]'),
        ('fresh = app.backup(0, receipts=4)', 'fresh = app.backup(0, receipts=count)'),
        ('proof["checks"]["submission_receipts"] == 4 and proof["checks"]["report_revisions"] == 2',
         'proof["checks"]["submission_receipts"] == count and proof["checks"]["report_revisions"] == reports'),
        ('app.log["interruption"] = dict(after_source_move=True,',
         'app.log["interruptions"].append(dict(action=action, after_source_move=True,'),
        ('restore_rehearsal=True, submission_receipts=4, report_revisions=2)',
         'restore_rehearsal=True, submission_receipts=count, report_revisions=reports))\n'
         '    fresh = app.backup(0, receipts=count)\n'
         '    repeat = app.invoke("rehearse-restore", *fresh, "--compare-data-root", root / "data", ops=True)\n'
         '    assert repeat["offline_checks_passed"] and not repeat["restored"] and not repeat["services_started"]\n'
         '    assert repeat["checks"]["report_history_compared"] is True\n'
         '    return fresh'),
        ("        lesson.exercise(app, args)\n        interrupted_switch(app, args, lesson)", field + apply),
        ('log["final_backup_receipts"] == 4', 'log["final_state"]["receipts"] == 4'),
    ):
        program = _once(program, old, new)
    return program.encode()


def payload(cpu, edition):
    _require(cpu in CPUS and edition in EDITIONS and site.VERSION == kit.LABEL, ERROR)
    parts = base.helpers()
    del parts["connection_release.py"]
    parts.update(classwork_guest.helpers())
    parts[site.COMMAND] = site._command()
    _require(sha256(parts[site.COMMAND]).hexdigest() == site.PIN, ERROR)
    parts["seat_update_guest.py"] = _program(cpu, edition)
    lesson = classwork_guest.lesson().decode()
    if cpu == "amd64":
        # Allow extra time for emulation in the test client only.
        for old, new in ((IMAGE, amd.IMAGE), ("deadline = time.monotonic() + 100\n", "deadline = time.monotonic() + 600\n"),
                         ("until = time.monotonic() + 40\n", "until = time.monotonic() + 180\n"),
                         ("timeout=10)", "timeout=90)")):
            lesson = _once(lesson, old, new)
    else:
        parts["fast_update_trial"] = base.vm.DRIVER.replace(
            b"login_update_guest.py", b"seat_update_guest.py").replace(b"@EDITION@", edition.encode("ascii"))
    parts["seat_lesson.py"] = lesson.encode()
    for name, data in parts.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    return parts


inputs.kit, inputs.COMMITS, inputs.INSTALLERS = kit, COMMITS, INSTALLERS
inputs.MAC, inputs.reference, base.trial.reference = MAC, reference, reference
inputs.payload, inputs.ERROR = payload, ERROR


def manifest(media, edition, tar=None, *, retry=False, cpu="arm64"):
    _require(not retry and edition in EDITIONS and cpu in CPUS, ERROR)
    _require(site.build(media / site.FOLDER, check=True)["verified"], ERROR)
    _require(kit.pack(media / kit.FOLDER, check=True)[0] == ZIP, ERROR)
    return inputs.manifest(media, edition, tar, cpu=cpu)
