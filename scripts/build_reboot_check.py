"""Create or verify the offline classroom handover kit. No network or service changes."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_public_check as seat, build_ubuntu_boot as server
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot import reboot_check as check

TOOL = "Autograde-Portal-Check.pyz"
SEAT_PIN = "d92cfafd657783c088611129335d28085ee3776b1a8b662d867762e1f46e50c1"


def reviewed(media, program):
    """Check the installed script identities and the actual login policy in all four server archives."""
    _require(check.MANIFESTS == server.boot.MANIFESTS and tuple(server.boot.ROUTES) == check.ROUTES,
             "Review the supported versions and routes.")
    for path, pin in check.PINS.items():
        _require(sha256(_read(server.SOURCES / path.name, 65536)).hexdigest() == pin, "Review the boot service.")
    with ZipFile(BytesIO(program)) as tool:
        shared = {path: sha256(tool.read(key)).hexdigest() for key, path in seat.PORTAL_SOURCES.items()
                  if path.startswith("src/autograde/")}
    _require(len(shared) == 4, "Review the portable check.")
    for release, (folder, standard, google) in server.MEDIA.items():
        for edition, pin in (("standard", standard), ("google", google)):
            blob = _read(media / folder / f"Autograde-Portal-{edition}.zip", 16 << 20)
            _require(sha256(blob).hexdigest() == pin, "Check the original portal ZIP.")
            with ZipFile(BytesIO(blob)) as archive:
                source = archive.read(edition + ".tar.gz")
            with tarfile.open(fileobj=BytesIO(source)) as bundle:
                entry, = [m for m in bundle if m.name.endswith("/source/.autograde-source-manifest.json")]
                manifest = json.load(bundle.extractfile(entry))
            digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
            _require(check.MANIFESTS.get(digest) == (release, edition)
                     and all(manifest.get(key) == value for key, value in shared.items()),
                     "Do not ship a different portal diagnostic.")


def files(media):
    with tempfile.TemporaryDirectory() as tmp:
        tool = Path(tmp).resolve() / TOOL
        seat.build(tool, with_portal=True)
        program = _read(tool, 65536)
    _require(sha256(program).hexdigest() == SEAT_PIN, "Review the diagnostic before packaging.")
    reviewed(media, program)
    contents = {TOOL: program, "reboot_check.py": _read(server.SOURCES / "reboot_check.py", 65536),
                "START.html": _read(server.SOURCES / "reboot_start.html", 65536),
                "README.md": _read(ROOT / "docs/operations/ubuntu-reboot-check.md", 65536)}
    contents["SHA256SUMS"] = "".join(f"{sha256(body).hexdigest()}  {name}\n"
                                       for name, body in sorted(contents.items())).encode()
    return contents


def publish(media, path, *, verify):
    _require(path.name.endswith(".zip") and path.parent.resolve(strict=True) == path.parent,
             "Specify a ZIP in a real directory.")
    contents = files(media)
    # The original handover media may be mounted read-only. Only publication
    # needs a private directory on the destination volume for the exclusive link.
    with tempfile.TemporaryDirectory(dir=None if verify else path.parent) as temp:
        candidate = Path(temp).resolve(strict=True) / "field.zip"
        result = seat._write_zip(candidate, contents)
        expected = _read(candidate, 256 << 10)
        with ZipFile(BytesIO(expected)) as bundle:
            _require(bundle.namelist() == sorted(contents) and
                     all(bundle.read(name) == data for name, data in contents.items()), "Corrupt staging area.")
        if not verify:
            os.link(candidate, path)
    _require(_read(path, 256 << 10) == expected, "The handover ZIP is different.")
    return dict(result, sums=sha256(contents["SHA256SUMS"]).hexdigest(), production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    operation = cli.add_mutually_exclusive_group(required=True)
    operation.add_argument("--verify", type=_cli_path)
    operation.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    print(json.dumps(publish(args.media, args.verify or args.output, verify=bool(args.verify)), sort_keys=True))
