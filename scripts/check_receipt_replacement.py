"""Check the distributed .62 utility with all issued .61 packages and both permitted input formats."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_receipt_replacement as builder
from scripts.maintenance import qa_run
from scripts.portal_update import receipt_install as current
from scripts.qa_files import _cli_path, _read, _require


def invoke(tool, *args, denied=False):
    proc = subprocess.run([sys.executable, "-ISB", tool, *args], stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=120, cwd=tool.parent)
    if denied:
        _require(proc.returncode in (1, 2) and proc.stderr and not proc.stdout and b"Traceback" not in proc.stderr,
                 "Malformed input was accepted or failed without a diagnostic")
        return
    _require(proc.returncode == 0 and not proc.stderr, "Replacement command failed")
    return json.loads(proc.stdout)


def _pinned(path, pin, limit):
    data = _read(path, limit)
    _require(sha256(data).hexdigest() == pin, "Unexpected input digest")
    return data


def _mutate_copy(candidate):
    # Only called on this trial's newly created files.
    with candidate.open("r+b") as stream:
        stream.seek(-1, 2)
        octet = stream.read(1)
        stream.seek(-1, 2)
        stream.write(bytes([octet[0] ^ 1]))


def check_one(home, tool, media, name, previous, expected):
    compact = name.replace(f"Server-{previous.VERSION}-", "Compact-")
    target = compact[:-4].split("-", 3)[3]
    edition = compact.split("-")[2]
    original = media / f"Autograde-Server-{previous.VERSION}" / name
    update = media / Path(current.UPDATE).stem / current.UPDATE
    inner = home / compact
    with ZipFile(BytesIO(_pinned(original, previous.DELIVERIES[name], 160 << 20))) as archive:
        with inner.open("xb") as stream:
            stream.write(archive.read(compact))
    return check_pair(home, tool, current, original, inner, update, edition, target, expected)


def check_pair(home, tool, release, original, inner, update, edition, target, expected):
    """Mutate only disposable test copies, never the supplied outer ZIP or update."""
    _require(inner.parent == home and inner.resolve(strict=True) == inner and inner.stat().st_nlink == 1
             and original.parent != home and update.parent != home, "Use separate media and disposable copies")
    name, compact = original.name, inner.name
    pins = {compact: expected[compact], "Autograde-Setup.pyz": release.SETUP_PIN,
            "Autograde-Operate.pyz": release.OPERATIONS_PIN}
    total = inner.stat().st_size
    receipt = dict(ok=True, installation_changed=False, production_approved=False, edition=edition,
                   target=target, files=pins, release=release.VERSION)
    for label, source in (("outer", original), ("inner", inner)):
        folder = home / label
        args = ("--previous", source, "--update", update, "--output", folder)
        _require(invoke(tool, *args) == receipt and invoke(tool, "--verify", folder) == receipt,
                 "Unexpected result or recheck")
        invoke(tool, *args, denied=True)
        _require({f.name for f in folder.iterdir()} == set(pins), "Unexpected files")
        for file in folder.iterdir():
            with file.open("rb") as stream:
                _require(file_digest(stream, "sha256").hexdigest() == pins[file.name], "Incorrect program")
            total += file.stat().st_size
        _mutate_copy(folder / (compact if label == "inner" else "Autograde-Operate.pyz"))
        invoke(tool, "--verify", folder, denied=True)
    missing = home / "absent"
    wrong = home / release.UPDATE
    wrong_outer = home / name
    with wrong.open("xb") as stream:
        stream.write(b"not the update")
    with wrong_outer.open("xb") as stream:
        stream.write(b"not the original")
    for bad_source, bad_update in ((inner, wrong), (wrong, update), (wrong_outer, update)):
        invoke(tool, "--previous", bad_source, "--update", bad_update, "--output", missing, denied=True)
        _require(not os.path.lexists(missing), "Partial output")
    _mutate_copy(inner)
    invoke(tool, "--previous", inner, "--update", update, "--output", missing, denied=True)
    _require(not os.path.lexists(missing), "Partial output")
    total += wrong.stat().st_size + wrong_outer.stat().st_size
    return dict(**receipt, input_formats=2, rejected=8, temporary_file_bytes=total)


def check(media, kit, output):
    # No more than one platform's reconstructed files survive at any point.
    manifest = builder.build(media, kit, check=True)
    old = current.previous
    expected = builder.rebuild._pins(current)
    results = {}
    with qa_run.attempt(output, media) as (work, summary):
        tool = work / builder.TOOL
        with tool.open("xb") as stream:
            stream.write(_pinned(kit / tool.name, current.REPLACEMENT_PIN, 8 << 20))
        tool.chmod(0o400)
        for name in sorted(old.DELIVERIES):
            if not name.startswith(f"Autograde-Server-{old.VERSION}-"):
                continue
            directory = output / Path(name).stem
            with qa_run.attempt(directory, media) as (scratch, report):
                report.update(check_one(scratch, tool, media, name, old, expected), passed=True)
            item = json.loads(_read(directory / "summary.json", 16384))
            _require(item == dict(report, scratch_removed=True), "Incomplete cleanup")
            results[name] = item
        _require(len(results) == 6 and set(expected) == {
            key for item in results.values() for key in item["files"] if key.endswith(".zip")
        }, "Incomplete matrix")
        summary.update(release=current.VERSION, archive_sha256=manifest["sha256"][builder.NAME],
                       passed=True, production_approved=False, inputs=results,
                       temporary_file_bytes=tool.stat().st_size + sum(v["temporary_file_bytes"] for v in results.values()))
    return output / "summary.json"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for label in ("media", "kit", "output"):
        cli.add_argument("--" + label, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
            and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.getuid() == os.geteuid() != 0
            and all(p.is_dir() and p.resolve() == p and not args.output.is_relative_to(p) for p in (args.media, args.kit))):
        cli.error("Use python3.12 -ISB as an ordinary user, with separate media, kit and output folders")
    os.umask(0o077)
    print(check(**vars(args)))
