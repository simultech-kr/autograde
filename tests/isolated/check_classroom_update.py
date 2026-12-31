"""Recheck compatibility on all .25–.27 or .25–.28 archive pairs, without executing them."""
import argparse
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import classroom_maintenance as desk
    from scripts.deploy import upgrade_compatibility as policy
finally:
    sys.path.pop(0)


def check(bundle25, server26, server27, server28=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory() as temp:
        inputs = {}
        data = desk.checked(bundle25, "89a347d4b937a7f292e4f4bfdfaf78141c4bd303c1f0874c58db9678947d78e1", 24 << 20)
        versions = desk.PRIOR | {27: desk.CURRENT}
        if server28 is not None:
            versions[28] = desk.RECEIPT
        for (version, pins), edition in product(versions.items(), desk.CURRENT):
            if version == 25:
                with ZipFile(BytesIO(data)) as archive:
                    raw = archive.read(edition + "/Autograde-Institution-Python.tar.gz")
            else:
                source = {26: server26, 27: server27, 28: server28}[version]
                raw = desk.read_file(source / (edition + ".tar.gz"), 16 << 20)
            assert desk.sha256(raw).hexdigest() == pins[edition]
            folder = Path(temp).resolve() / (edition + str(version))
            with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as kit:
                kit.extractall(folder, filter="data")
            source = folder / "Autograde-Institution-Python/source"
            manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
            assert desk.identify(manifest) == (edition, version)
            assert all(desk.sha256((source / name).read_bytes()).hexdigest() == pin for name, pin in manifest.items())
            inputs[version, edition] = source
        count = {"transition": 0, "unchanged": 0, "rejected": 0}
        for (v, a), (w, b), op in product(inputs, inputs, ("upgrade-plan", "upgrade", "rollback-plan", "rollback")):
            # Same edition only. Keep the legacy .25 no-op check independent
            # of what the current maintenance tool allows as its target.
            routes = {(25, 25), (25, 27), (26, 27), (27, 27), (27, 28), (28, 28)}
            allowed = a == b and op.startswith("upgrade") and (v, w) in routes
            try:
                result = policy.check_compatibility(inputs[v, a], inputs[w, b], op)
            except ValueError:
                if allowed:
                    raise
                count["rejected"] += 1
            else:
                assert allowed, (v, a, w, b, op)
                assert result["migration_required"] is result["rollback_supported"] is False
                assert result["platform_schema"] == result["source_platform_schema"] == 28
                assert result["edition"] == a
                prefix = "receipt-recovery" if w == 28 else "points"
                expected = None if v == w else f"{prefix}-r10.49.{v}-r10.49.{w}"
                assert result.get("reviewed_transition") == expected
                count["unchanged" if v == w else "transition"] += 1
        assert count == (dict(transition=8, unchanged=8, rejected=128) if server28 is None
                         else dict(transition=12, unchanged=12, rejected=232))
        return count


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("bundle25", "server26", "server27"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--server28", type=Path, help="Include R10.49.28 receipt recovery archives")
    print(json.dumps(check(**vars(cli.parse_args()))))
