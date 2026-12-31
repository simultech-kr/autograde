"""Build each offline kit twice, one at a time. No installation, network or guest needed."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_portal_offline as supplier
from scripts.delivery_signature.verify import _unique
from scripts.installed_pack.sources import inventory
from scripts.qa_files import _cli_path

CPUS = {"macos-arm64": "arm64", "ubuntu-arm64": "aarch64", "ubuntu-amd64": "x86_64"}
# SHA256SUMS of each verified installer for the reviewed release.
SUMS = {
    "standard": "614eb2b26d4af03b8730c3a7755c6ebce4af5314fd79046e3b1faff876b67a62",
    "google": "18e4f45dfbd318f7459c7dba196ba25fde46e76159c4558f3ec41597e2445f81",
}


def inspect(path, expected, dependencies, packages):
    with ZipFile(path) as kit:
        assert kit.namelist() == ["__main__.py", "meta.json", *("data/" + pin for pin in sorted(dependencies))]
        assert all(item.compress_type == ZIP_STORED for item in kit.infolist())
        rows = {}
        for pin in dependencies:
            entry = kit.getinfo("data/" + pin)
            with kit.open(entry) as stream:
                assert file_digest(stream, "sha256").hexdigest() == pin == packages[pin]["sha256"]
            rows[pin] = dict(member=packages[pin]["member"], size=entry.file_size)
        assert json.loads(kit.read("meta.json"), object_pairs_hook=_unique) == dict(expected, packages=rows)


def probe(path, expected, *, mismatch=False):
    home, tmp = path.parent / "home", path.parent / "temp"
    for folder in (home, tmp):
        folder.mkdir(mode=0o700, exist_ok=True)
        assert not list(folder.iterdir())
    args = ["build-check", "--prepared", home] if mismatch else ["verify"]
    child = subprocess.run([sys.executable, "-ISB", path, *args], timeout=120, cwd=home, capture_output=True,
                           env=dict(PATH=os.defpath, TMPDIR=str(tmp), HOME=str(home)), stdin=subprocess.DEVNULL)
    assert len(child.stdout.splitlines()) == 1 and not child.stderr
    row = json.loads(child.stdout, object_pairs_hook=_unique)
    assert expected.items() <= row.items() and row["action"] == args[0] and row["temporary_removed"] is True
    assert row["production_approved"] is row["redistribution_approved"] is row["service_started"] is False
    if mismatch:
        assert child.returncode == 1 and row["ok"] is False and row["code"] == "host"
    else:
        assert child.returncode == 0 and row["ok"] is True and row["status"] == "verified"
    assert not list(home.iterdir()) and not list(tmp.iterdir())


def check(media):
    index = inventory(media)
    assert index["release"] == "3405e7cc80d5"
    assert set(index["profiles"]) == {edition + "-" + target for edition in SUMS for target in CPUS}
    results = {}
    for key, profile in sorted(index["profiles"].items()):
        edition, target = profile["edition"], profile["target"]
        assert key == edition + "-" + target
        meta = dict(release=index["release"], edition=edition, target=target, sums_sha256=SUMS[edition],
                    installer_sha256=profile["installer_sha256"])
        expected = dict(meta, python=12 if edition == "standard" else 20, npm=68)
        mismatch = platform.machine() != CPUS[target]
        for attempt in range(2):
            with TemporaryDirectory(prefix="ag-offline-test-") as scratch:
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
            and sys.dont_write_bytecode and os.geteuid() == os.getuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(args.media), sort_keys=True, separators=(",", ":")))
