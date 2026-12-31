"""Mac loopback .62 → .63 → .62, then inspect and recover a real interrupted switch.

Run with python3.12 -IB, --media ORIGINALS --edition standard|google and a
short, new --output directory. No existing installation is an input.
"""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_lookup_release as baseline
from institution_guard import exclusive_rehearsal
from scripts.maintenance import qa_run
from scripts.portal_update import lookup_release as current
from scripts.qa_files import _cli_path


CHECKER = ROOT / "scripts/check_portal_switch.py"
BEFORE, AFTER = baseline.previous.VERSION, current.VERSION

# Match the existing _interrupt_practice_upgrade boundary, but only in this
# attempt's synthetic trial/server. Exit in the disposable child, after the
# transaction journal is durable and immediately after the first real rename.
INTERRUPT = """
import os, pathlib, sys
sys.path.insert(0, sys.argv.pop(1))
import deploy, upgrade_release
base = pathlib.Path(sys.argv[sys.argv.index("--profile") + 1]).parent
assert base == pathlib.Path.cwd().parent / "trial/server"
assert base.resolve(strict=True) == base
move = upgrade_release._move
def interrupt(source, target):
    move(source, target)
    if source == base / "source":
        os._exit(86)
upgrade_release._move = interrupt
raise SystemExit(deploy.main())
"""


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _observe(root, edition, env, phase, version):
    expected = "pending" if version is None else "installed"
    record = root / "installation.json"
    journal = root / "run/upgrade.json"
    assert journal.is_file() == (expected == "pending")
    watched = (record, journal) if version is None else (record,)
    before = [_digest(path) for path in watched]
    child = subprocess.run([sys.executable, "-ISB", CHECKER, "--root", root, "--json"],
                           cwd=root.parent, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
    reply = json.loads(child.stdout)
    assert child.returncode == (1 if version is None else 0), (phase, reply["status"], reply["reason"])
    assert reply["status"] == expected and reply["recorded_version"] == version, phase
    assert reply["edition"] == edition and reply["may_start"] is False and reply["data_verified"] is False
    pair = (BEFORE, AFTER) if version is None else (None, None)
    assert (reply["source_version"], reply["target_version"]) == pair
    assert [_digest(path) for path in watched] == before and journal.is_file() == (version is None)
    # Report only the bounded fields. Never copy the process output, paths, IDs or keys.
    return dict(phase=phase, status=expected, recorded_version=version, edition=edition,
                source_version=pair[0], target_version=pair[1],
                exit_code=child.returncode, may_start=False, data_verified=False)


def _command(command, cwd, env):
    child = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=720)
    assert child.returncode == 0, "Offline recovery command failed"
    reply = json.loads(child.stdout)
    assert reply["ok"] is True
    return reply["result"]


def _backup_comparison(root, archive, prepared, env):
    result = _command([root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
                       "rehearse-restore", archive, "--sha256", prepared["backup_sha256"],
                       "--compare-data-root", root / "data"], root, env)
    assert result["snapshot_id"] == prepared["snapshot_id"] and result["offline_checks_passed"] is True
    assert not result["services_started"] and not result["restored"] and not result["access_review_required"]
    checks = result["checks"]
    for group in ("identity", "seat", "closure", "assignment", "submission", "checkpoint", "extension"):
        assert checks[group + "_history_compared"] is True
    assert checks["submission_receipts"] == 3 and checks["learning_checkpoints"] == 2
    assert checks["ide_extension_releases"] == checks["ide_extensions_published"] == 1
    return checks


def _interrupt(work, edition, stopped, observed, check_release):
    import runpy

    root, prior, release, env = stopped
    kit = work / "kit"
    assert root == work / "trial/server" and root.resolve(strict=True) == root
    assert kit.resolve(strict=True) == kit and work.resolve(strict=True) == work
    assert not os.path.lexists(root / "run/upgrade.json")
    vault = work / "before-interruption"
    prepared = _command([sys.executable, "-ISB", kit / "classroom.py", "prepare", "--root", root,
                         "--vault", vault], kit, env)
    assert prepared["status"] == "prepared" and prepared["version"] == BEFORE and prepared["edition"] == edition
    archive, = vault.glob("*.tar.gz")
    assert _digest(archive) == prepared["backup_sha256"]
    checks = _backup_comparison(root, archive, prepared, env)
    names = ["installation.json", "deployment.json", "pilot.csv", "config/nginx.conf",
             "config/nginx-next.locations.conf", "data/state.sqlite3", "data/instructor-identities.sqlite3"]
    if edition == "google":
        names.append("google-oauth.local.json")
    fingerprints = [_digest(root / name) for name in names]
    original = {name: (root / name).stat() for name in ("source", ".venv")}

    # The baseline already checked the complete update ZIP and its members.
    # Stage the same issued engine outside both the installation and its vault.
    stage = work / "interruption"
    stage.mkdir(mode=0o700)
    maintenance = kit / "maintain.py"
    tool, source, target = runpy.run_path(str(maintenance))["stage"](kit, edition, stage)
    assert target == 63
    child = subprocess.run([sys.executable, "-ISB", "-c", INTERRUPT, tool.parent, "upgrade",
                            "--profile", root / "deployment.json", "--source-root", source,
                            "--backup", archive, "--backup-sha256", prepared["backup_sha256"]],
                           cwd=stage, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    assert child.returncode == 86 and not os.path.lexists(root / "source") and (root / ".venv").is_dir()
    assert json.loads((root / "installation.json").read_bytes())["status"] == "switching"
    observed.append(_observe(root, edition, env, "interrupted", None))

    command = [sys.executable, "-ISB", maintenance, "--root", root, "recover-upgrade"]
    recovered = _command(command, kit, env)
    assert recovered["status"] == "previous-restored" and recovered["started"] is False
    assert recovered["release"] == release and recovered["installed_version"] == recovered["inspected_version"] == BEFORE
    assert _command(command, kit, env)["status"] == "no-pending-upgrade"
    assert not os.path.lexists(root / "run/upgrade.json")
    observed.append(_observe(root, edition, env, "recovered", BEFORE))
    assert all(os.path.samestat(info, (root / name).stat()) for name, info in original.items())
    assert fingerprints == [_digest(root / name) for name in names]
    check_release(root, prior, release, env)
    assert _backup_comparison(root, archive, prepared, env) == checks
    return dict(interrupted_after_source_move=True, official_recovery=True, no_pending_on_recheck=True,
                prior_runtime_restored=True, databases_and_config_unchanged=True, backup_histories_compared=True,
                submission_receipts=3, learning_checkpoints=2, published_extensions=1)


def trial(media, update, work, edition):
    upgrade = baseline.ide.field.account.upgrade
    check_release = upgrade._check_release
    phases = (("before", BEFORE), ("updated", AFTER), ("rolled-back", BEFORE))
    observed, stopped = [], []

    def after_check(root, expected, release, env):
        check_release(root, expected, release, env)
        assert root == work / "trial/server"
        phase, version = phases[len(observed)]
        observed.append(_observe(root, edition, env, phase, version))
        stopped.append((root, expected, release, env))

    with patch.object(upgrade, "_check_release", after_check):
        result = baseline.trial(media, update, work, edition, with_ide_data=True)
    assert len(stopped) == 3 and result["rollback"]["submission_sources_verified"] == 3
    assert result["receipt_lookup"]["confirmed"] == 3 and result["receipt_lookup"]["history_unchanged"]
    # Complete every baseline assertion and clean shutdown before fault injection.
    with exclusive_rehearsal():
        recovery = _interrupt(work, edition, stopped[-1], observed, check_release)
    assert [row["status"] for row in observed] == ["installed"] * 3 + ["pending", "installed"]
    return dict(result, switch_observations=observed, switch_recovery=recovery)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "darwin"
            and os.uname().machine == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("일반 계정의 Apple Silicon Mac에서 python3.12 -IB로 실행하세요.")
    update = args.media / Path(current.UPDATE).stem / current.UPDATE
    if (not args.media.is_dir() or args.media.resolve() != args.media or not update.is_file()
            or update.resolve() != update or not CHECKER.is_file() or CHECKER.resolve() != CHECKER):
        parser.error("이전 설치 원본, 갱신 ZIP과 점검 프로그램을 확인하세요.")
    baseline._check_socket_path(args.output / "work-00000000", parser)
    baseline._check_executables(parser)
    pin = _digest(CHECKER)
    with qa_run.attempt(args.output, args.media) as (work, report):
        baseline._check_socket_path(work, parser)
        result = trial(args.media, update, work, args.edition)
        assert _digest(CHECKER) == pin
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(release=AFTER, passed=True, production_approved=False, verifier_sha256=pin,
                      result=result, temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
