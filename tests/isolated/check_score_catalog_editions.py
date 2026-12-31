"""Run the same Chrome and Docker classroom against both shipped .44 wheels."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def check(server: Path, wheelhouse: Path, output: Path):
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts"))
    import build_bicycle_institution as provider
    import build_score_catalog_institution as release

    output.mkdir(mode=0o700)
    results = {}
    for edition in release.ARCHIVES:
        data, lab, pin = release.read_verified(server, edition)
        # Install the bytes we just verified. Keep the distribution read-only.
        with TemporaryDirectory() as temp:
            archive = Path(temp).resolve() / (edition + ".tar.gz")
            archive.write_bytes(data)
            with provider.installed_site(provider.builder(), archive, wheelhouse) as (site, _):
                resource = site.parent / "Autograde-Python-Lab.zip"
                resource.write_bytes(lab)
                subprocess.run([sys.executable, "-IB", root / "tests/isolated/check_score_catalog.py",
                                "--installed", site, "--lab", resource, output / edition],
                               timeout=255, check=True)
        results[edition] = json.loads((output / edition / "check.json").read_text(encoding="utf-8"))
        assert results[edition]["backend"] == "wheel"
        print(edition, pin, flush=True)
    assert results["standard"] == results["google"], "Classroom outcomes differ across editions"


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run Python 3.12 with assertions enabled")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.server.absolute(), args.wheelhouse.resolve(strict=True), args.output.absolute())
