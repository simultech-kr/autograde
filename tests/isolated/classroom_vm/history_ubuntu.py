"""Offline Ubuntu release rehearsal against both verified Mac lessons and the operator's field CLI."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
import history_guest
from scripts import build_operations_history_update as kit, build_history_site as site
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require

inputs = _private_module("gradebook_ubuntu_inputs")
base, EDITIONS, IMAGE, CHECKER = inputs.base, inputs.EDITIONS, inputs.IMAGE, inputs.CHECKER
COMMITS, INSTALLERS = kit.release.COMMITS, kit.release.INSTALLERS
ERROR = "운영 이력판의 Ubuntu 수업 시험과 갱신·복구·현장 점검 기록을 확인하세요."
MAC = {
    "standard": "a1ca4a920599b58ced60e9edb35b9c905a5226b3431d96f375d4b3bd9ed8e5b8",
    "google": "1e832bdf860560f205194dd409b628e418b2c460b911b9c42a1998cf92289e9a",
}
FRESH = {
    "standard": "d8fc474896d4148584036376278b3faf5d47455c32e356c28c8834631b97d60d",
    "google": "d354ec1c604e678671d91965a4f03bbc5f974b2fa5f5e8d118cc3d461dee613b",
}
ZIP = "fb9df992246e6ea84db2b416ed557971bea65788d6440739a9fdf82b60e9b62a"
GUIDE = "e3d91ffe825c4c3ae2a002ec869616558934400323d36375c47e70b06ab02249"


def _mac(edition, fresh):
    _require(edition in EDITIONS, ERROR)
    index, suffix, pins = (2, "", FRESH) if fresh else (1, "-switch", MAC)
    raw = _read(ROOT / "docs/testing/assets/grade188" / f"{edition}{suffix}.json", 64 << 10)
    _require(sha256(raw).hexdigest() == pins[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["source_commit"] == COMMITS[index] and row["archive_sha256"] == INSTALLERS[edition, index]
             and row["image"] == IMAGE and row["operator_zip"] == edition and row["production_approved"] is False
             and row["support_fingerprint"] == site.MANIFESTS[edition][:16]
             and row["history_download"] is row["history_read_only"] is row["history_teacher_denied"] is True
             and row["teacher_scoped"] is row["passed"] is row["synthetic"] is row["local_https"] is True, ERROR)
    return row


def reference(edition):
    row = _mac(edition, False)
    _require(row["target_commit"] == COMMITS[2] and row["maintenance_sha256"] == ZIP
             and row["target_sha256"] == INSTALLERS[edition, 2] and row["updater_sha256"] == kit.PIN
             and row["draft_identical_both_switches"] is True and row["report_score_after_resubmission"] == 100
             and row["backup_receipts"] == 4, ERROR)
    return row


def fresh_reference(edition):
    row = _mac(edition, True)
    _require(row["history_scope_change"] and row["report_progress"]["linked_scores"] == [100, 60], ERROR)
    # Both installations share one outer scratch directory on the guest.
    for key in ("bytes", "retained_empty_directories", "scratch_removed", "local_https",
                "passed", "synthetic", "production_approved"):
        del row[key]
    return dict(row, platform="ubuntu")


def _commands():
    """Require byte identity with the four commands actually displayed in the offline browser."""
    raw = _read(ROOT / "docs/testing/assets/grade189/site-guide.json", 4096)
    _require(sha256(raw).hexdigest() == GUIDE, ERROR)
    guide = json.loads(raw, object_pairs_hook=_unique)
    _require(guide["release"] == site.VERSION == kit.LABEL and guide["cli_sha256"] == site.PIN, ERROR)
    commands = {}
    for ed in EDITIONS:
        tool = f'python3.12 -ISB ./{site.COMMAND} --root "$root" --expect {ed}'
        start = ["(", "  set -o pipefail", "  IFS= read -r -p '설치 폴더 전체 경로: ' root || exit 1",
                 '  [[ "$root" == /* ]] || exit 1']
        live = [f"  if local_result=$({tool}); then",
                '    python3.12 -B "$root/source/scripts/deploy/deploy.py" check --profile "$root/deployment.json" |',
                '      ' + tool + ' --routes-stdin', '  else', '    printf \'%s\\n\' "$local_result"',
                '    exit 1', '  fi']
        for scope, lines in (("local", ["  " + tool]), ("live", live)):
            commands[ed + "-" + scope] = "\n".join(start + lines + [")"])
    _require(guide["commands"] == {key: sha256(cmd.encode()).hexdigest() for key, cmd in commands.items()}, ERROR)
    return commands


def field_reference(edition):
    other = "google" if edition == "standard" else "standard"

    def record(key, installation, passed=False):
        return dict(ok=installation == "verified", release=kit.LABEL, edition=key, installation=installation,
                    routes="passed" if passed else "not_checked", internal=[] if passed else None,
                    https=[] if passed else None, production_approved=False)

    return dict(upgraded=record(edition, "verified", True), fresh=record(edition, "verified", True),
                wrong_edition=record(other, "edition"), after_recovery=record(edition, "release"),
                stopped_files=record(edition, "verified"))


def validate(data, edition, retry=False):
    _require(type(data) is dict and not retry and edition in EDITIONS, ERROR)
    main = dict(data)
    for key, expected in (("field_checks", field_reference(edition)), ("fresh_install", fresh_reference(edition))):
        _require(base.vm.encode(main.pop(key, None)) == base.vm.encode(expected), ERROR)
    inputs.validate(main, edition, retry, cpu="arm64")


# Run the exact instructions inside the VM. Keep the raw paths, profile, class
# and HTTP payloads there. Only allow the checker's fixed result schema out.
_FIELD = '''
        commands, field = @COMMANDS@, {}
        command_file = HOME / @TOOL@
        assert digest(command_file) == @PIN@

        def check_server(key, instance, chosen, live):
            assert key not in field and digest(command_file) == @PIN@
            command = commands[chosen + ("-live" if live else "-local")]
            run = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command],
                                 cwd=HOME, env=instance.env, input=(str(instance.root) + "\\n").encode(),
                                 capture_output=True, timeout=160)
            row = json.loads(run.stdout)
            assert run.returncode == (0 if row["ok"] else 1)
            assert run.stdout == (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\\n").encode()
            assert row == expected_field[key]
            field[key] = row
            print("field verified", key, flush=True)

        expected_field = @RESULT@
        history = lesson._history

        def inspect_server(instance, admin, teacher, total):
            history(instance, admin, teacher, total)
            if total == 1:
                if instance is app:
                    other = "google" if edition == "standard" else "standard"
                    check_server("wrong_edition", instance, other, False)
                check_server("upgraded" if instance is app else "fresh", instance, edition, True)

        lesson._history = inspect_server
'''

_FRESH = '''
        check_server("after_recovery", app, edition, False)
        log.update(target_commit=lesson.connection_release.COMMITS[2], maintenance_sha256=@ZIP@)
        clean = work / "ag-setup-history"
        clean.mkdir(mode=0o700)
        fresh_args = SimpleNamespace(**dict(vars(args), archive=args.target, sha256=expected[args.target]))
        fresh = lesson.kit.Installation(clean, fresh_args, {})
        assert fresh.root != app.root and not os.path.lexists(fresh.root)
        lesson._lesson(fresh)
        assert fresh.log["stopped"] and not fresh.invoke("status")["running"]
        assert fresh.log["source_commit"] == log["target_commit"] and fresh.log["backup_receipts"] == 2
        check_server("stopped_files", fresh, edition, False)
        assert field == expected_field
        log.update(fresh_install=fresh.log, field_checks=field)
        print("new installation, report history and backup verified", flush=True)
'''


def payload(cpu, edition):
    _require(cpu == "arm64" and edition in EDITIONS, ERROR)
    parts = base.helpers()
    del parts["connection_release.py"]
    parts.update(history_guest.helpers())
    parts[site.COMMAND] = site.files()[site.COMMAND]
    _require(sha256(parts[site.COMMAND]).hexdigest() == site.PIN, ERROR)
    field = (_FIELD.replace("@COMMANDS@", repr(_commands())).replace("@RESULT@", repr(field_reference(edition)))
             .replace("@TOOL@", repr(site.COMMAND)).replace("@PIN@", repr(site.PIN)))
    program = inputs.guest(cpu).decode()
    for before, after in (
        ('"progress_release", "gradebook_release"', '"progress_release", "operations_history_release"'),
        ("        lesson.exercise(app, args)", field + "\n        lesson.exercise(app, args)"),
        ("        check_ports()\n        assert log", _FRESH.replace("@ZIP@", repr(ZIP)) + "        check_ports()\n        assert log"),
        ('log["final_backup_receipts"] == 4', 'log["backup_receipts"] == 4'),
    ):
        _require(program.count(before) == 1, ERROR)
        program = program.replace(before, after)
    parts["seat_update_guest.py"] = program.encode()
    parts["fast_update_trial"] = base.vm.DRIVER.replace(
        b"login_update_guest.py", b"seat_update_guest.py").replace(b"@EDITION@", edition.encode("ascii"))
    parts["seat_lesson.py"] = history_guest.lesson()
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
