"""Rehearse .61 → .62 → replacement .62 entirely on loopback using synthetic data.

--media is the parent of the issued .61 server and .62 update folders.
--helper builds the necessary files inside the disposable trial using the
verified Autograde-Replacement.pyz. Alternatively, --replacement contains:
Autograde-Setup.pyz, Autograde-Operate.pyz and the rebuilt edition's compact ZIP.
The upgraded installation remains offline for history comparison. This does
not demonstrate recovery from the loss of the original data or a second Mac.
"""
from argparse import ArgumentParser
from functools import partial
import os
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_ide_recovery as mac
from ide_recovery_inputs import read
from scripts.check_receipt_replacement import invoke
from scripts.maintenance import qa_run
from scripts.portal_update import receipt_install as current
from scripts.qa_files import _cli_path


def _compact(edition, target):
    assert target == "macos-arm64" and edition in ("standard", "google")
    name = f"Autograde-Compact-{edition}-{target}.zip"
    sums = read(ROOT / "docs/testing/assets/compact62/SHA256SUMS", 4096, current.SUMS_PIN)
    pin, = (line.split("  ")[0] for line in sums.decode("ascii").splitlines() if line.endswith("  " + name))
    return name, pin


def _stage(replacement, work, edition, target, *, helper_media=None):
    # Only read the three expected files. Never execute directly from supplied storage.
    name, pin = _compact(edition, target)
    kits = work / "rebuilt"
    if helper_media is not None:
        tool = work / "Autograde-Replacement.pyz"
        with tool.open("xb") as stream:
            stream.write(read(replacement / tool.name, 8 << 20, current.REPLACEMENT_PIN))
        previous = f"Autograde-Server-{current.previous.VERSION}"
        source = helper_media / previous / f"{previous}-{edition}-{target}.zip"
        update = helper_media / Path(current.UPDATE).stem / current.UPDATE
        receipt = invoke(tool, "--previous", source, "--update", update, "--output", kits)
        assert receipt == invoke(tool, "--verify", kits)
        assert receipt["ok"] and receipt["edition"] == edition and receipt["target"] == target
        assert receipt["release"] == current.VERSION
    else:
        kits.mkdir(mode=0o700)
    for file, size, digest in (("Autograde-Setup.pyz", 16, current.SETUP_PIN),
                               ("Autograde-Operate.pyz", 16, current.OPERATIONS_PIN), (name, 160, pin)):
        if helper_media is None:
            with (kits / file).open("xb") as f:
                f.write(read(replacement / file, size << 20, digest))
        else:
            read(kits / file, size << 20, digest)
    return SimpleNamespace(release=62, edition=edition, kits=kits, tool=kits / "Autograde-Setup.pyz",
                           sha256=current.SETUP_PIN, operations=kits / "Autograde-Operate.pyz",
                           operations_sha256=current.OPERATIONS_PIN)


def trial(media, work, edition, replacement, *, from_helper=False, detached=None):
    if (not replacement.is_dir() or replacement.resolve(strict=True) != replacement
            or work.resolve(strict=True).is_relative_to(replacement)):
        raise ValueError("Use the original rebuilt files and a separate trial directory.")
    materialize = partial(_stage, replacement, helper_media=media if from_helper else None)
    result = mac.trial(media, work, edition, upgrade_first=True, replacement=materialize, detached=detached)
    assert result["edition"] == edition and result["target"] == "macos-arm64"
    assert result["upgraded_from"] == current.previous.VERSION and result["release"] == current.VERSION
    assert result["upgrade_sha256"] == current.DELIVERIES[current.UPDATE]
    assert result["kit_sha256"] == _compact(edition, result["target"])[1]
    assert result["server_sha256"] == current.ARCHIVES[edition]
    first, reopened = result["installed_starts"]
    assert first["release"] == current.previous.VERSION and first["receipt_recovery_enabled"] is False
    assert reopened["release"] == current.VERSION and reopened["receipt_recovery_enabled"] is True
    assert result["guided_backup_restored"] and result["replacement_backup_verified"]
    assert result["original_installation_isolated"] and result["previous_ide_session_revoked"]
    assert result["portal_and_api_history"] == [60, 100, 60]
    return dict(result, rebuilt_replacement=True, reference_data_compared=detached is None, signed=False)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--replacement", type=_cli_path)
    inputs.add_argument("--helper", type=_cli_path)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use a regular account on Apple Silicon with python3.12 -IB.")
    selected = args.helper or args.replacement
    if any(not p.is_dir() or p.resolve() != p or args.output.is_relative_to(p)
           for p in (args.media, selected)):
        parser.error("Use two unlinked input directories and a new output outside both.")
    # Refuse a known overlong socket before allocating a new scratch folder.
    if len(os.fsencode(args.output / "work-00000000/trial/s/run/control.sock")) > 100:
        parser.error("설치 경로가 깁니다. /private/tmp 아래의 짧은 새 --output 경로를 사용하세요.")
    os.umask(0o077)
    with qa_run.attempt(args.output, args.media) as (work, summary):
        # This is also checked by the installer. Report it before materialising
        # either kit, otherwise the form blocks download and Chrome times out.
        if len(os.fsencode(work / "trial/s/run/control.sock")) > 100:
            parser.error("설치 경로가 깁니다. /private/tmp 아래의 짧은 새 --output 경로를 사용하세요.")
        result = trial(args.media, work, args.edition, selected, from_helper=args.helper is not None)
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(release=current.VERSION, passed=True, production_approved=False,
                       result=result, temporary_file_bytes=size, rebuilt_in_trial=args.helper is not None)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
