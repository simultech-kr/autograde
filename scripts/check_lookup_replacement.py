"""Rebuild six .63 replacements from both .62 input formats. Retire one trial before staging the next."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_lookup_replacement as builder
from scripts import check_receipt_replacement as previous
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.portal_update import lookup_install as current
from scripts.qa_files import _cli_path, _read, _require


def check_one(scratch, tool, media, ed, target, expected):
    prior = builder.prior
    name = prior.filename(target, ed)
    source = scratch / "reference"
    source.mkdir(mode=0o700)
    original = source / name
    # Regenerate the exact issued outer ZIP for this profile, even if only
    # the base media are available. The delivery index pins the full bytes.
    files = prior.assemble(media, target, ed)
    item = prior.describe(target, ed, files)
    prior.approved_bytes(item)
    prior.common.output_zip(original, files)
    with original.open("rb") as stream:
        _require(file_digest(stream, "sha256").hexdigest() == item["sha256"], "Wrong .62 classroom archive")
    compact = scratch / Path(item["server"]).name
    inner = files[item["server"]]
    _require(sha256(inner).hexdigest() == builder.rebuild._pins(current.previous)[compact.name],
             "Wrong .62 Compact archive")
    _write(compact, inner)
    del inner, files
    update = media / Path(current.UPDATE).stem / current.UPDATE
    result = previous.check_pair(scratch, tool, current, original, compact, update, ed, target, expected)
    result.update(previous_classroom_sha256=item["sha256"], previous_compact_sha256=item["server_sha256"])
    result["temporary_file_bytes"] += original.stat().st_size
    _require(result["temporary_file_bytes"] == sum(p.stat().st_size for p in scratch.rglob("*")
                                                   if p.is_file() and not p.is_symlink()),
             "Unexpected temporary files")
    return result


def check(media, kit, output):
    _require(all(p.is_dir() and p.resolve(strict=True) == p for p in (media, kit))
             and not output.is_relative_to(kit), "Keep verification outside original media")
    manifest = builder.build(media, kit, check=True)
    expected = builder.rebuild._pins(current)
    evidence = {}
    with qa_run.attempt(output, media) as (work, report):
        tool = work / builder.TOOL
        _write(tool, previous._pinned(kit / tool.name, current.REPLACEMENT_PIN, 8 << 20))
        tool.chmod(0o400)
        for target in builder.prior.TARGETS:
            for edition in builder.prior.EDITIONS:
                key = f"{edition}-{target}"
                folder = output / key
                with qa_run.attempt(folder, media) as (scratch, row):
                    row.update(check_one(scratch, tool, media, edition, target, expected), passed=True)
                evidence[key] = json.loads(_read(folder / "summary.json", 16384))
                _require(evidence[key] == dict(row, scratch_removed=True), "Unconfirmed trial cleanup")
        _require(len(evidence) == 6 and {f for r in evidence.values() for f in r["files"] if f.endswith(".zip")}
                 == set(expected), "Incomplete replacement matrix")
        _require(previous._pinned(tool, current.REPLACEMENT_PIN, 8 << 20)
                 == previous._pinned(kit / tool.name, current.REPLACEMENT_PIN, 8 << 20), "Tool changed")
        report.update(release=current.VERSION, passed=True, production_approved=False,
                      archive_sha256=manifest["sha256"][builder.NAME], inputs=evidence,
                      temporary_file_bytes=tool.stat().st_size + sum(v["temporary_file_bytes"] for v in evidence.values()))
    return output / "summary.json"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for label in ("media", "kit", "output"):
        cli.add_argument("--" + label, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
            and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.getuid() == os.geteuid() != 0):
        cli.error("Run as a regular user with Python 3.12 -ISB.")
    os.umask(0o077)
    print(check(**vars(args)))
