"""Loopback-only .62 → .63 → fresh .63, with the original retained for comparison.

Pass the original media, an unpacked .63 replacement helper folder and a new
short --output on Apple Silicon. Only synthetic accounts are used. This does
not exercise a detached restore or an installation on a second computer.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from functools import partial
from hashlib import sha256
import os
from pathlib import Path
import secrets
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_ide_recovery as mac
import check_mac_lookup_release as lookup
from ide_recovery_inputs import read
from scripts.build_classroom62 import server_files
from scripts.build_server_delivery import Pages
from scripts.check_receipt_replacement import invoke
from scripts import classroom_trial
from scripts.maintenance import qa_run
from scripts.portal_setup import page
from scripts.portal_update import lookup_install as current, receipt_install as previous
from scripts.qa_files import _cli_path


def _compact(number, edition, target):
    assert target == "macos-arm64" and edition in ("standard", "google")
    spec = {62: previous, 63: current}[number]
    name = f"Autograde-Compact-{edition}-{target}.zip"
    sums = read(ROOT / f"docs/testing/assets/compact{number}/SHA256SUMS", 4096, spec.SUMS_PIN)
    pin, = (line.split("  ")[0] for line in sums.decode("ascii").splitlines() if line.endswith("  " + name))
    return name, pin


def _options(number, edition, kits):
    spec = {62: previous, 63: current}[number]
    return SimpleNamespace(release=number, edition=edition, kits=kits, tool=kits / "Autograde-Setup.pyz",
                           sha256=spec.SETUP_PIN, operations=kits / "Autograde-Operate.pyz",
                           operations_sha256=spec.OPERATIONS_PIN)


def _prior(media, work, number, edition, target):
    assert number == 62 and current.previous is previous
    name, pin = _compact(number, edition, target)
    kits = work / f"Autograde-Compact-{previous.VERSION}"
    kits.mkdir(mode=0o700)
    files = server_files(media, target, edition)
    for file, digest in ((name, pin), ("Autograde-Setup.pyz", previous.SETUP_PIN),
                         ("Autograde-Operate.pyz", previous.OPERATIONS_PIN)):
        assert sha256(files[file]).hexdigest() == digest
        with (kits / file).open("xb") as f:
            f.write(files[file])
    # server_files returns the pinned programs, not the standalone profile editor.
    args = _options(number, edition, kits)
    args.page = kits / "START.html"
    args.page.write_bytes(page.render(previous.VERSION, package=Pages(edition, target)))
    return args


def _replacement(media, helper, work, edition, target):
    name, pin = _compact(63, edition, target)
    source = work / f"Autograde-Compact-{previous.VERSION}" / name
    update = media / Path(current.UPDATE).stem / current.UPDATE
    kits = work / "rebuilt"
    tool = work / "Autograde-Replacement.pyz"
    with tool.open("xb") as f:
        f.write(read(helper / tool.name, 8 << 20, current.REPLACEMENT_PIN))
    receipt = invoke(tool, "--previous", source, "--update", update, "--output", kits)
    assert receipt == invoke(tool, "--verify", kits)
    assert receipt["ok"] and receipt["edition"] == edition and receipt["target"] == target
    assert receipt["release"] == current.VERSION
    pins = {"Autograde-Setup.pyz": current.SETUP_PIN, "Autograde-Operate.pyz": current.OPERATIONS_PIN, name: pin}
    assert {p.name for p in kits.iterdir()} == pins.keys()
    for file, digest in pins.items():
        read(kits / file, (160 if file == name else 16) << 20, digest)
    return _options(63, edition, kits)


@contextmanager
def _receipts(evidence):
    """Retain only counts and booleans. Never write request keys, IDs or digests of student work."""
    progress, history = lookup.installation._submit_with_progress, lookup.recovery._check_history
    keys = [secrets.token_hex(16) for _ in range(3)]
    uploaded, checked = [], []

    def keyed(client, assignment, index):
        request = client.request

        def send(path, **kwargs):
            if path != f"/v1/assignments/{assignment}/submissions":
                return request(path, **kwargs)
            assert "archive" in kwargs and "idempotency_key" not in kwargs and len(uploaded) == index
            reply = request(path, idempotency_key=keys[index], **kwargs)
            assert reply["replayed"] is False
            uploaded.append(reply["submission"]["submission_id"])
            return reply

        return send

    def before(submit, client, assignment, *args, **kwargs):
        if kwargs.get("web"):
            return progress(submit, client, assignment, *args, **kwargs)
        with patch.object(client, "request", keyed(client, assignment, 0)):
            sid, result = progress(submit, client, assignment, *args, **kwargs)
        assert uploaded == [sid] and result["score"] == 100
        lookup._lookup(client, assignment, keys[0], unsupported=True)
        return sid, result

    def restored(client, assignment, records):
        history(client, assignment, records)
        latest = records[0][0]
        if not checked:
            assert [r[1] for r in records] == [100, 60] and uploaded == [latest]
            lookup._lookup(client, assignment, keys[0], record=records[0], latest=latest)
            hooks.enter_context(patch.object(client, "request", keyed(client, assignment, 1)))
        else:
            assert len(checked) == 1 and records[1:] == checked[0] and records[0][1] == 60
            assert uploaded == [records[1][0], latest]
            lookup._lookup(client, assignment, keys[1], record=records[0], latest=latest)
            lookup._lookup(client, assignment, keys[0], record=records[1], latest=latest)
            lookup._lookup(client, assignment, keys[2])
            history(client, assignment, records)
        checked.append(list(records))

    with ExitStack() as hooks:
        hooks.enter_context(patch.object(lookup.installation, "_submit_with_progress", before))
        hooks.enter_context(patch.object(lookup.recovery, "_check_history", restored))
        yield
    assert len(checked) == len(uploaded) == 2
    evidence.update(confirmed=3, distinct_ide_uploads=2, missing_key_empty=True, unsupported_before=True,
                    older_and_latest_distinguished=True, history_unchanged=True, restored_original_id_preserved=True)


def trial(media, work, edition, replacement, *, detached=None):
    mac.require_lookup_tools(detached)
    if (not replacement.is_dir() or replacement.resolve(strict=True) != replacement
            or work.resolve(strict=True).is_relative_to(replacement)):
        raise ValueError("Use the original helper folder and a separate trial directory.")
    checks = {}
    materialize = partial(_replacement, media, replacement)
    with patch.object(mac.field.account, "inputs", _prior), _receipts(checks):
        result = mac.trial(media, work, edition, upgrade_first=True, replacement=materialize,
                           lookup=True, detached=detached)
    assert result["edition"] == edition and result["target"] == "macos-arm64"
    assert result["upgraded_from"] == previous.VERSION and result["release"] == current.VERSION
    assert result["upgrade_sha256"] == current.DELIVERIES[current.UPDATE]
    assert result["previous_kit_sha256"] == _compact(62, edition, result["target"])[1]
    assert result["kit_sha256"] == _compact(63, edition, result["target"])[1]
    assert result["server_sha256"] == current.ARCHIVES[edition]
    first, reopened = result["installed_starts"]
    assert first["release"] == previous.VERSION and first["lookup_enabled"] is False
    assert reopened["release"] == current.VERSION and reopened["lookup_enabled"] is True
    assert all(row["receipt_recovery_enabled"] for row in (first, reopened))
    assert result["guided_backup_restored"] and result["replacement_backup_verified"]
    assert result["original_installation_isolated"] and result["previous_ide_session_revoked"]
    assert result["mfa_login"] and result["ide_files_verified_after_reopening"]
    assert result["portal_and_api_history"] == [60, 100, 60]
    assert result["student_latest_and_previous_best"] == [60, 100]
    return dict(result, receipt_lookup=checks, rebuilt_replacement=True,
                reference_data_compared=detached is None, signed=False)


def main(*, exercise=trial, description=__doc__):
    parser = ArgumentParser(allow_abbrev=False, description=description)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--replacement", type=_cli_path, required=True, help="Autograde-Replacement.pyz가 있는 폴더")
    parser.add_argument("--output", type=_cli_path, required=True, help="예시 /private/tmp/ag63-r1")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use a regular account on Apple Silicon with python3.12 -IB.")
    if any(not p.is_dir() or p.resolve() != p or args.output.is_relative_to(p)
           for p in (args.media, args.replacement)):
        parser.error("Use two unlinked input directories and a new output outside both.")
    lookup._check_executables(parser)
    # A different node binary can shadow the intended runtime in PATH.
    # Follow the same stable release policy as the shipped installation check
    # before assembling either of the large server fixtures.
    try:
        classroom_trial.check_tools(args.output, {"PATH": os.environ.get("PATH", os.defpath)})
    except classroom_trial.Stop as error:
        parser.error(str(error))
    read(args.replacement / "Autograde-Replacement.pyz", 8 << 20, current.REPLACEMENT_PIN)
    read(args.media / Path(current.UPDATE).stem / current.UPDATE, 24 << 20, current.DELIVERIES[current.UPDATE])

    def check_path(work):
        if len(os.fsencode(work / "trial/s/run/control.sock")) > 100:
            parser.error("설치 경로가 깁니다. /private/tmp 아래의 짧은 새 --output 경로를 사용하세요.")

    check_path(args.output / "work-00000000")
    os.umask(0o077)
    with qa_run.attempt(args.output, args.media) as (work, summary):
        check_path(work)
        result = exercise(args.media, work, args.edition, args.replacement)
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(release=current.VERSION, passed=True, production_approved=False,
                       result=result, temporary_file_bytes=size, rebuilt_in_trial=True)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
