"""Install a single verified .61 Mac classroom archive, restore it, and recheck seats.

Use a dedicated test account with the approved ARM64 Docker image already present.
The archive is created and unpacked inside this attempt, then removed only on success.
"""
from argparse import ArgumentParser
from functools import partial
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_classroom55_install as original
import check_site61_install as classroom
from scripts import build_classroom61 as kit
from scripts.delivery_signature.verify import _regular
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

TARGET = "macos-arm64"


def unpack(folder, dest, record, pins):
    """Use only the bytes just checked by the reproducible builder. No extractall."""
    dest.mkdir(mode=0o700)
    with _regular(folder / record["archive"]) as (source, size):
        _require(size == record["bytes"] and size < 200 << 20 and
                 file_digest(source, "sha256").hexdigest() == record["sha256"], "Wrong archive")
        source.seek(0)
        with ZipFile(source) as archive:
            _require(archive.namelist() == sorted(pins), "Unexpected members")
            for name, pin in pins.items():
                path = dest / name
                _require(path.is_relative_to(dest) and ".." not in path.parts and not path.is_symlink(),
                         "Unexpected path")
                path.parent.mkdir(mode=0o700, exist_ok=True)
                raw = archive.read(name)
                _require(sha256(raw).hexdigest() == pin, "Changed file")
                kit.receive._write(path, raw)


def trial(media, work, edition):
    product, dest = work / "product", work / "unpacked"
    record = kit.build(media, product, TARGET, edition)
    assert kit.build(media, product, TARGET, edition, check=True) == dict(record, checked=True)
    row = json.loads(_read(product / "manifest.json", 64 << 10))["archive"]
    assert row["sha256"] == record["sha256"] and row["name"] == kit.filename(TARGET, edition)
    pins = row["members"]
    unpack(product, dest, record, pins)
    preflight = original._kit_commands(dest, work, edition, pins, kit.VERSION)
    assert preflight == {"verify-only": "verified", "check": "ready", "install-grader": "ready"}
    account = classroom.mac.field.account
    server = dest / "server"
    history = []

    def inputs(folder, stage, number, variant, target):
        assert (folder, number, variant, target) == (dest, 61, edition, TARGET)
        return SimpleNamespace(
            kits=server, edition=edition, release=61, page=server / "START.html",
            tool=server / "Autograde-Setup.pyz", sha256=kit.release.SETUP_PIN,
            operations=server / "Autograde-Operate.pyz", operations_sha256=kit.release.OPERATIONS_PIN,
        )

    def installed(report):
        assert report["page_sha256"] == pins["server/START.html"]
        assert report["kit_sha256"] == pins[f"server/Autograde-Compact-{edition}-{TARGET}.zip"]
        assert report["ide_files_verified_after_reopening"] and report["content_commit_preserved"]
        assert report["student_pdf_and_download_history"] and report["faculty_operations_denied"] == 403
        history.append(dict(locked_setup_verified=True, compact_sha256=report["kit_sha256"],
                            operations_denied_for_faculty=403, ide_history_restored=True,
                            content_and_download_history_preserved=True))

    with (patch.object(account, "inputs", inputs),
          patch.object(account.install, "browser_profile", partial(original._browser, expected=kit.VERSION))):
        observed = classroom.rehearse(dest, work, dest / "seats" / (kit.SEATS + ".pyz"),
                                       edition, installed=installed)
    assert len(history) == 1
    for name, pin in pins.items():
        original._integrity(dest / name, pin)
    return dict(archive=record["archive"], sha256=record["sha256"], checked_members=len(pins),
                preflight=preflight, classroom=observed, **history[0])


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=kit.EDITIONS, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    opts = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.getuid() == os.geteuid() != 0 and sys.platform == "darwin"
             and original.app.install.host() == TARGET, "Use Python 3.12 -IB on Apple Silicon")
    with qa_run.attempt(opts.output, opts.media) as (scratch, report):
        result = trial(opts.media, scratch, opts.edition)
        size = sum(p.stat().st_size for p in scratch.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(release=kit.VERSION, result=result, passed=True, production_approved=False,
                      temporary_file_bytes=size)
    print(f"{kit.VERSION} {opts.edition} classroom installation and restoration verified")


if __name__ == "__main__":
    os.umask(0o077)
    main()
