"""Prepare the unsigned Windows lab evaluation with the WSL2 Linux editor.

This is only for the default 0.5.41 evaluation. Institution builds have different
origins, launcher metadata and handoff instructions. Do not reuse this guide.
"""
from __future__ import annotations

import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts.delivery_signature.verify import _regular, _require
from scripts.ide import package_wsl_seat as seat
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read

VERSION = seat.VERSION
CHECK = f"Autograde-Windows-Check-{VERSION}.zip"
PINS = {
    seat.LINUX: "7eb5a8e77f0d2c17007ab22ea079535f69f34edaccafad345ea5f56e5708165c",
    seat.WINDOWS: "46e3efa9be6728a6d379b1ae35e9a9e537eb3b817019a216723bb4460ff51a7b",
    CHECK: "efdaebcf2dca0418c29439a430bb860c5ef3787578390b41aec8536732e424ae",
    "RESULTS.html": "6cfc47b3c6c97631c0a870d8c7c0365cce2d0ca273aaf756c9f478ea6fdc45d7",
    "START.html": "88fcfac2555b11e53b846cb61bc87f257737b7c57d4411e35436c4230d5c00da",
}
NAME = f"Autograde-Windows-Lab-{VERSION}-{PINS[seat.LINUX][:8]}"
ERR = "검증된 기본 주소 시험판과 좌석별 종료 기록을 확인하세요."


def rotation(log, interrupted, image):
    events = [json.loads(line) for line in log.splitlines() if line.startswith(b"{")]
    expected = [dict(event="archive-verified", sha256=PINS[seat.LINUX], image=image)]
    for number in (1, 2):
        expected.extend([dict(event="seat-ready", seat=number, version=VERSION, gui="x11",
                              sandbox="user-namespace", terminal=True),
                         dict(event="session-cleaned", seat=number)])
    last = dict(event="rotation-verified", seats=2, lateHistoryWrite="rejected",
                outsideFile="preserved", payload="wsl2", display="ubuntu-x11", wslg=False)
    if interrupted:
        last.update(firstEditorExit="SIGKILL", localStudentBindings=2, staleBinding="rejected",
                    concurrentLaunch="blocked")
    _require(json.dumps(events, sort_keys=True) == json.dumps([*expected, last], sort_keys=True), ERR)
    return events


def sums(hashes):
    return "".join(f"{value}  {name}\n" for name, value in sorted(hashes.items())).encode()


def verify_zip(path, pins):
    with ZipFile(path) as z:
        _require(sorted(z.namelist()) == sorted(NAME + "/" + name for name in pins), ERR)
        for name, digest in pins.items():
            with z.open(NAME + "/" + name) as entry:
                _require(file_digest(entry, "sha256").hexdigest() == digest, ERR)


def collect(package, normal, interrupted, output):
    summary = json.loads(_read(package / "summary.json", 65536))
    _require(summary["passed"] is True and summary["scratch_removed"] is True
             and summary["production_approved"] is False and summary["extension"] == VERSION
             and summary["probe"]["pairing"]["institution"] is None
             and summary["files"] == {key: PINS[key] for key in (seat.LINUX, seat.WINDOWS)}, ERR)
    observations = dict(normal=rotation(_read(normal, 16384), False, summary["probe"]["image"]),
                        interrupted=rotation(_read(interrupted, 16384), True, summary["probe"]["image"]))
    with attempt(output, package) as (scratch, result):
        field = scratch / "field"
        checks = runpy.run_path(str(HERE / "package-windows-field.py"))["build"](field, archive0541=True)
        _require(checks["kit_verified"] is True and checks["revision"] == "R10.49.104"
                 and checks["extension"] == VERSION, ERR)
        contents = {seat.LINUX: package / seat.LINUX, seat.WINDOWS: package / seat.WINDOWS,
                    CHECK: field / CHECK, "RESULTS.html": field / "RESULTS.html",
                    "START.html": seat.ROOT / "docs/guide/windows-seat-0541.html"}
        for key, item in contents.items():
            with _regular(item) as (stream, _):
                _require(file_digest(stream, "sha256").hexdigest() == PINS[key], ERR)
        bundle = output / (NAME + ".zip")
        internal = sums(PINS)
        with ZipFile(bundle, "x") as z:
            for name in sorted(contents):
                entry = ZipInfo(NAME + "/" + name)
                entry.create_system, entry.external_attr = 3, 0o100644 << 16
                with _regular(contents[name]) as (stream, _), z.open(entry, "w") as dest:
                    shutil.copyfileobj(stream, dest, 1 << 20)
            entry = ZipInfo(NAME + "/SHA256SUMS")
            entry.create_system, entry.external_attr = 3, 0o100644 << 16
            z.writestr(entry, internal)
        verify_zip(bundle, {**PINS, "SHA256SUMS": sha256(internal).hexdigest()})
        for name in ("START.html", "RESULTS.html", CHECK):
            with (output / name).open("xb") as dest:
                dest.write(_read(contents[name], 512 << 10))
            _require(seat.base.recipe["digest"](output / name) == PINS[name], ERR)
        hashes = {name: seat.base.recipe["digest"](output / name)
                  for name in ("START.html", "RESULTS.html", CHECK, bundle.name)}
        with (output / "SHA256SUMS").open("xb") as dest:
            dest.write(sums(hashes))
        _require(_read(output / "SHA256SUMS", 1024) == sums(hashes), ERR)
        result.update(passed=True, production_approved=False, files=hashes, internal=PINS,
                      observations=observations, windows_native_included=False, wslg_tested=False,
                      temporary_file_bytes=sum(p.stat().st_size for p in field.iterdir()))
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("package", "normal", "interrupted", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    os.umask(0o077)
    try:
        print(json.dumps(collect(**vars(parser.parse_args()))))
    except (ValueError, TypeError, OSError, KeyError) as error:
        parser.error(f"{ERR} ({type(error).__name__})")
