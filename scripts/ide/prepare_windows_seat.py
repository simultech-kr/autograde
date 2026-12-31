"""Build and exercise the default WSL2 evaluation. Keep only a checked delivery and evidence on success."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts.delivery_signature.verify import _regular, _require
from scripts.ide import collect_windows_seat as delivery
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read

seat = delivery.seat
BUNDLE = delivery.NAME + ".zip"
EXPECTED = "6052783eb1dc375352689d6a39c48266ab5f7a64a53fe2f7e77ab2c49b260cbd"


def _hash(path):
    with _regular(path) as (f, _):
        return file_digest(f, "sha256").hexdigest()


def _exercise(archive, image, profile, log, interrupted):
    args = [sys.executable, "-IB", HERE / "check-linux-workbench-container.py", archive,
            "--image", image, "--sha256", delivery.PINS[seat.LINUX], "--rotation",
            "--wsl-payload", "--qa-namespace-profile", profile]
    if interrupted:
        args.append("--interrupt-first")
    with log.open("xb") as stream:
        subprocess.run(args, stdout=stream, check=True, timeout=480)


def prepare(ubuntu_zip, ubuntu_image, qa_namespace_profile, output):
    # Only the package this call builds in its private scratch tree can retire.
    # In particular, collect_windows_seat.py never removes an existing package.
    with attempt(output, ubuntu_zip.parent) as (scratch, result):
        package, kit = scratch / "package", output / "delivery"
        seat.build(ubuntu_zip, package, ubuntu_image)
        snapshot = {p.name: _hash(p) for p in package.iterdir()}
        _require(set(snapshot) == {seat.LINUX, seat.WINDOWS, "summary.json", "verified.json"}
                 and all(snapshot[k] == delivery.PINS[k] for k in (seat.LINUX, seat.WINDOWS)), delivery.ERR)
        logs = [output / "normal.log", output / "interrupted.log"]
        for log, interrupted in zip(logs, (False, True)):
            _exercise(package / seat.LINUX, ubuntu_image, qa_namespace_profile, log, interrupted)
        files = delivery.collect(package, *logs, kit)
        expected = {BUNDLE: EXPECTED, **{k: delivery.PINS[k] for k in ("START.html", "RESULTS.html", delivery.CHECK)}}
        _require(files == expected and all(_hash(kit / k) == pin for k, pin in expected.items())
                 and _read(kit / "SHA256SUMS", 1024) == delivery.sums(expected), delivery.ERR)
        pins = dict(delivery.PINS, SHA256SUMS=sha256(delivery.sums(delivery.PINS)).hexdigest())
        delivery.verify_zip(kit / BUNDLE, pins)
        _require(_hash(ubuntu_zip) == seat.ZIP_PIN and list(scratch.iterdir()) == [package]
                 and {p.name: _hash(p) for p in package.iterdir()} == snapshot, delivery.ERR)
        details = json.loads(_read(package / "summary.json", 65536))
        _require(details["passed"] is True and details["scratch_removed"] is True, delivery.ERR)
        result.update(passed=True, production_approved=False, package=details, files=files,
                      temporary_file_bytes=sum(p.stat().st_size for p in package.iterdir()))
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("ubuntu-zip", "qa-namespace-profile", "output"):
        parser.add_argument("--" + key, required=True, type=_cli_path)
    parser.add_argument("--ubuntu-image", required=True)
    os.umask(0o077)
    try:
        print(json.dumps(prepare(**vars(parser.parse_args()))))
    except (KeyError, ValueError, OSError, BadZipFile, subprocess.SubprocessError) as error:
        parser.error(f"제작을 중단했습니다. 시험에 사용한 중간 파일을 보존합니다. ({type(error).__name__})")
