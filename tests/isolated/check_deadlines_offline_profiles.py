"""Rebuild and verify the six deadline offline kits twice. Keep only their metadata."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_portal_offline_profiles import CPUS, inspect, probe
from scripts import build_deadlines_offline as supplier
from scripts.qa_files import _cli_path


def check(media):
    index = supplier.history.inventory(media)
    assert index["release"] == supplier.VERSION
    assert set(index["profiles"]) == {edition + "-" + target for edition in supplier.SUMS for target in CPUS}
    results = {}
    for key, profile in sorted(index["profiles"].items()):
        edition, target = profile["edition"], profile["target"]
        assert key == edition + "-" + target
        meta = dict(release=index["release"], edition=edition, target=target, sums_sha256=supplier.SUMS[edition],
                    installer_sha256=profile["installer_sha256"])
        expected = dict(meta, python=12 if edition == "standard" else 20, npm=68)
        mismatch = platform.machine() != CPUS[target]
        for attempt in range(2):
            with TemporaryDirectory(prefix="ag-deadlines-cache-") as scratch:
                path = Path(scratch).resolve(strict=True) / "Portal Offline.pyz"
                receipt = supplier.build(media, edition, target, path)
                assert expected.items() <= receipt.items() and receipt["bytes"] == path.stat().st_size
                with path.open("rb") as stream:
                    assert receipt["sha256"] == file_digest(stream, "sha256").hexdigest()
                if not attempt:
                    first = receipt
                    inspect(path, meta, profile["dependencies"], index["packages"])
                else:
                    assert receipt == first
                probe(path, expected)
                if mismatch and not attempt:
                    probe(path, expected, mismatch=True)
            assert not os.path.lexists(scratch)
        results[key] = dict(receipt, wrong_cpu_rejected=mismatch)
    return dict(release=index["release"], profiles=results, builds=len(results) * 2, passed=True,
                wrong_cpu_rejections=sum(r["wrong_cpu_rejected"] for r in results.values()),
                temporary_removed=True, service_started=False, live_installations=0, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and os.geteuid() == os.getuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(args.media), sort_keys=True, separators=(",", ":")))
