"""Recreate all six offline cache fingerprints without an installation, service or guest."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_portal_offline_profiles import inspect, probe
from scripts import build_service_offline as supplier
from scripts.qa_files import _cli_path, _read


def verify(media):
    """Recheck source ZIPs and the saved metadata only. Do not recreate large caches."""
    rows = supplier.profiles()
    current = supplier.lab.input_boms(media)
    assert len({row["sha256"] for row in rows.values()}) == len(current) == 6
    for key, row in rows.items():
        assert supplier.lab._sha(current[key]) == row["bom_sha256"]
        assert len(bytes.fromhex(row["sha256"])) == 32 and 90 << 20 < row["bytes"] < 120 << 20
    raw = _read(supplier.PROFILES, 32 << 10)
    assert supplier.lab._sha(raw) == supplier.PROFILES_PIN
    return json.loads(raw)


def check(media, work):
    assert work.is_absolute() and work.resolve(strict=True) == work and not work.is_relative_to(media)
    results = {}
    for key in sorted(supplier.lab.BOM_PINS):
        edition, target = key.split("-", 1)
        packages, profile = supplier._selection(media, edition, target)
        meta = dict(release=supplier.VERSION, edition=edition, target=target, sums_sha256=supplier.SUMS[edition],
                    installer_sha256=supplier.release.INSTALLERS[edition, 2])
        expected = dict(meta, python=12 if edition == "standard" else 20, npm=68)
        for attempt in range(2):
            with TemporaryDirectory(prefix="cache-", dir=work) as scratch:
                path = Path(scratch) / "Portal Offline.pyz"
                receipt = supplier._produce(media, edition, target, path, results.get(key))
                assert expected.items() <= receipt.items() and receipt["bytes"] == path.stat().st_size
                with path.open("rb") as stream:
                    assert receipt["sha256"] == file_digest(stream, "sha256").hexdigest()
                if not attempt:
                    results[key] = receipt
                    inspect(path, meta, profile["dependencies"], packages)
                    with ZipFile(path) as archive:
                        runtime = archive.read("__main__.py")
                    assert supplier.VERSION.encode() in runtime and supplier.release.COMMITS[1][:12].encode() not in runtime
                    help_run = subprocess.run([sys.executable, "-ISB", path, "--help"], capture_output=True,
                                              stdin=subprocess.DEVNULL, cwd=scratch, timeout=10)
                    assert help_run.returncode == 0 and not help_run.stderr and b"build-check" in help_run.stdout
                else:
                    assert receipt == results[key]
                # Only inspect the independent ZIP and package bytes, even on a matching host.
                probe(path, expected)
            assert not os.path.lexists(scratch)
    assert len(results) == len({row["sha256"] for row in results.values()}) == 6
    return dict(release=supplier.VERSION, profiles=results, builds=12, passed=True, verified=12, help_checks=6,
                temporary_removed=True, service_started=False, live_installations=0, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--work", type=_cli_path, help="Existing scratch directory for the full rebuild")
    action.add_argument("--verify", action="store_true", help="Read the recorded proof and recheck input BOMs")
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and os.geteuid() == os.getuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user.")
    os.umask(0o077)
    result = verify(args.media) if args.verify else check(args.media, args.work)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
