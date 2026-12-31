"""Validate the school → attachment switch and the read-only checker used on both programs."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

import check_interruptions_update as prior
from scripts import build_attachment_update as tool, build_attachment_check as diagnostic
from scripts.delivery_signature.verify import _unique
from scripts.portal_update import attachment_release as release
from scripts.qa_files import _cli_path, _read

CURRENT = prior.history.snapshot.Snapshot(
    release.COMMITS[2], "9e990b0465057b64e0c6d73631716c7673591234ac34185c2ad2cca483dcafb7", 488,
    "dc76ded670491fcb624fa9de62f3310fe410dd8dca05e2d3770228def9f5cc95")
ASSETS = ROOT / "docs/testing/assets/grade226"
ARCHIVE = "95278ca3732d09bd892a8a3ba3cd6dee17fb26be0b784da500f9a07a0d62c24d"
MAINTENANCE = "5927684b7dde509e65de8ad0691d4963cde5df69cfaf09ce3512d311725b24a2"


def read(name):
    return json.loads(_read(ASSETS / name, 65536), object_pairs_hook=_unique)


def checker(media):
    path = media / (diagnostic.NAME + ".zip")
    expected = diagnostic.build(path, check=True)
    prior._exact(read("checker.json"), expected)
    raw = _read(path, 1 << 20)
    assert sha256(raw).hexdigest() == ARCHIVE == expected["archive_sha256"]
    with ZipFile(BytesIO(raw)) as z:
        payload = z.read(diagnostic.NAME + "/" + diagnostic.PROGRAM)
        assert sha256(payload).hexdigest() == expected["tool_sha256"]
    return payload


def material(media, maintenance=None):
    pins = {}
    for i, source in enumerate((prior.PREVIOUS, CURRENT), 1):
        root, _, editions = prior.history._candidate(media, source)
        assert source.revision == release.COMMITS[i]
        for edition in ("standard", "google"):
            assert editions[edition]["zip_sha256"] == release.INSTALLERS[edition, i]
            pins[edition, i] = root / "portal" / f"Autograde-Portal-{edition}.zip"
    folder = maintenance or media / tool.FOLDER
    assert folder.name == tool.FOLDER
    digest, name = tool.pack(folder, check=True)
    assert digest == MAINTENANCE
    updater = folder / tool.NAME
    assert sha256(_read(updater, 2 << 20)).hexdigest() == tool.PIN
    proof = dict(updater_sha256=tool.PIN, maintenance_sha256=digest, maintenance=name,
                 checker_sha256=sha256(checker(media)).hexdigest(),
                 source_commit=release.COMMITS[1], target_commit=release.COMMITS[2])
    return updater, pins, proof


def validate(row, proof, edition, *, interrupted=False):
    # Keep every previous classroom assertion. The same rehearsal driver and
    # schema are used by both releases, with distinct sealed target installers.
    values = dict(row)
    checks = values.pop("diagnostics")
    expected = [dict(release=release.COMMITS[index][:12], status="interrupted" if failed else "clear",
                     interrupted=int(failed), waiting=0, running=0, other_failures=0)
                for index, failed in [(1, interrupted), (2, interrupted), (2, interrupted),
                                      (1, interrupted), (1, interrupted), (2, interrupted), (2, False)]]
    prior._exact(checks, expected)
    # Scope the prior comparator to this release and restore it even on failure.
    original = prior.release
    try:
        prior.release = release
        (prior.verify_incident if interrupted else prior.verify_class)(values, proof, edition)
    finally:
        prior.release = original


def records(proof):
    prior._exact(read("package.json"), dict(proof, installed_now=False, media_verified=True))
    total = empty = 0
    for ed in ("standard", "google"):
        for prefix in ("", "incident-"):
            row = read(prefix + ed + ".json")
            validate(row, proof, ed, interrupted=bool(prefix))
            total += row["bytes"]
            empty += row.get("retained_empty_directories", 0)
    return dict(switches=12, diagnostic_runs=28, restored_installations=4, comparisons=28,
                temporary_file_bytes=total, retained_empty_directories=empty, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -ISB with assertions enabled")
    _, _, proof = material(args.media)
    if args.verify:
        proof.update(records(proof))
    print(json.dumps(dict(proof, installed_now=False, media_verified=True), sort_keys=True))
