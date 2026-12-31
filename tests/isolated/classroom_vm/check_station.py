"""Rehearse the offline station checker itself in a disposable Ubuntu 24.04 ARM64 guest."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts import check_portal_classroom as station
from scripts import classroom_station_guide as guide
from scripts.build_classroom_station import PACKAGE, bundle
from scripts.qa_files import _read, _require, _cli_path
from scripts.delivery_signature.verify import _regular


def replay(fingerprint):
    """Exercise the exact copy buttons on a fresh machine with no existing engine data."""
    start = """#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000
test -b /dev/vdb && test -b /dev/vdc
test "$(ls /sys/class/net)" = lo
test -z "$(docker image ls -q)" && test -z "$(docker ps -aq)"
test "$(dpkg --print-architecture)" = arm64
export LANG=C.UTF-8 TERM=dumb
"""
    example = guide.commands(fingerprint, "standard", "arm64", "02")
    checks = []
    for cpu, pin, reason in [("amd64", fingerprint, "cpu"), ("arm64", "0" * 64, "digest")]:
        # A separate process keeps set -e active in the copied command.
        snippet = guide.commands(pin, "standard", cpu, "01")["prepare-code"]
        checks.append("if bash <<'END_STAGE'\n" + snippet + "\nEND_STAGE\nthen exit 1; fi\n"
                      f'test ! -e "$HOME/qa54-standard-{cpu}-01"\necho "wrong {reason} rejected"\n')
    finish = r"""
test -z "$(docker ps -aq)"
test -z "$(find /tmp \( -name 'ag-tools-*' -o -name 'ag-station-*' -o -name 'ag-setup-*' -o -name 'ag-first-*' \) -print -quit)"
offset=1
for name in rehearsal.json RESULT.html; do
    file="qa54-standard-arm64-02/result/$name"
    test "$(stat -c %s "$file")" -lt 64000
    sha256sum "$file"
    dd if="$file" of=/dev/vdb seek="$offset" bs=128K conv=notrunc
    offset=$((offset+1))
done
sync
echo FINISHED
"""
    commands = "".join(example[which + "-code"] + "\n" for which in ("prepare", "engine", "classroom"))
    return (start + "".join(checks) + commands + finish).encode()


def stage(vm, media, tool, home, *, from_guide=False):
    release = station.release
    field = station.FIELD
    server = f"Autograde-Server-{release.VERSION}"
    raw = _read(tool, 4 << 20)
    _require(tool.name == PACKAGE and raw == bundle(media / server), "Rebuild the portable tool")
    inputs = {f"{server}-{ed}-ubuntu-arm64.zip": media / server for ed in ("standard", "google")}
    inputs[field + ".zip"] = media / field
    known = {**release.DELIVERIES, field + ".zip": station.FIELD_PIN}
    assets = [vm / key for key in ("boot", "Image", "initrd", "root.img")]
    _require(all(f.is_file() and not f.is_symlink() for f in assets)
             and vm.resolve(strict=True) == vm and vm.stat().st_uid == os.getuid()
             and vm.stat().st_mode & 0o077 == 0 and home.parent.resolve(strict=True) == home.parent
             and not home.is_relative_to(media), "Use a fresh path and a private test VM")
    home.mkdir(mode=0o700)
    checks = {}
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
        def add(name, size, stream, pin):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o600
            entry.size = size
            archive.addfile(entry, stream)
            checks[name] = pin

        for filename, folder in inputs.items():
            with _regular(folder / filename) as (stream, size):
                _require(0 < size < 600 << 20 and file_digest(stream, "sha256").hexdigest() == known[filename],
                         "Unexpected input media")
                stream.seek(0)
                add("media54/" + filename, size, stream, known[filename])
        trial = replay(sha256(raw).hexdigest()) if from_guide else _read(HERE / "station_trial", 16384)
        for name, data in (("media54/" + PACKAGE, raw), ("fast_update_trial", trial)):
            add(name, len(data), BytesIO(data), sha256(data).hexdigest())
        staged = "".join(f"{pin}  {name}\n" for name, pin in checks.items()).encode()
        add("SHA256SUMS", len(staged), BytesIO(staged), sha256(staged).hexdigest())
        (home / "staged.sha256").write_bytes(staged)
    subprocess.run(["cp", "-c", *assets, home], check=True)
    with (home / "report.raw").open("xb") as stream:
        stream.write(str(int(time.time())).encode("ascii"))
        stream.truncate(4 << 20)
    with (home / "guest.log").open("xb") as log:
        subprocess.run(["./boot"], cwd=home, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                       timeout=2400, check=True)
    data = collect(home, from_guide=from_guide)
    (home / "verified.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    for name in ("input.tar", "report.raw", *(f.name for f in assets)):
        (home / name).unlink()
    return data


def collect(home, *, from_guide=False):
    log = _read(home / "guest.log", 65536).decode().splitlines()
    evidence = ["wrong cpu rejected", "wrong digest rejected"] if from_guide else ["missing grader rejected"]
    _require("FINISHED" in log and all(token in log for token in evidence) and "[VM] trial result 0" in log
             and "[VM] complete" in log and any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in log)
             and any(line.startswith("Linux ") and line.endswith(" aarch64") for line in log),
             "Check the guest log")
    raw = _read(home / "report.raw", 4 << 20)
    results = {}
    for i, ed in enumerate(("standard",) if from_guide else ("standard", "google")):
        parts = {}
        directory = "qa54-standard-arm64-02/result" if from_guide else f"result-{ed}"
        for j, name in enumerate(("rehearsal.json", "RESULT.html")):
            offset = (1 + 2 * i + j) << 17
            part = raw[offset:offset + 64000].rstrip(b"\0")
            _require(part and log.count(f"{sha256(part).hexdigest()}  {directory}/{name}") == 1,
                     "Guest result mismatch")
            parts[name] = part
        data = station.receipt(parts["rehearsal.json"], ed, "ubuntu-arm64")
        _require(station.render_summary(data) == parts["RESULT.html"], "Wrong station view")
        results[ed] = dict(trial=data, html_sha256=sha256(parts["RESULT.html"]).hexdigest())
    return dict(trials=results, target="ubuntu-arm64", virtual_machine=True, external_google_account_tested=False,
                synthetic=True, production_approved=False, negative_controls=evidence, guide_commands=from_guide,
                tool_sha256=station.fit.base._sums(_read(home / "staged.sha256", 2048))["media54/" + PACKAGE])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--from-guide", action="store_true", help="Exercise the copied standard ARM64 recipe")
    for name in ("vm", "media", "tool", "output"):
        parser.add_argument("--" + name, required=True, type=_cli_path)
    args = parser.parse_args()
    if not (sys.platform == "darwin" and os.getuid() == os.geteuid() != 0 and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode):
        parser.error("Use python3.12 -ISB on Apple Silicon.")
    os.umask(0o077)
    print(stage(args.vm, args.media, args.tool, args.output, from_guide=args.from_guide)["tool_sha256"])
