"""Build the compact internal R10.49.54 Ubuntu QA companion. Never modify signed or sealed media."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    from scripts import check_portal_classroom as station
    from scripts import classroom_station_guide as guide
    from scripts.delivery_signature.verify import _require
    from scripts.institution_receiving import receive
    from scripts.qa_files import _cli_path, _read
    from x86_inputs import QA
finally:
    del sys.path[:2]


PACKAGE = "Autograde-Station-R10.49.54.pyz"
COMPACT = "docs/testing/assets/compact54"
EXTRA = {
    "tests/isolated": ("check_access_release", "check_fit_release", "prepare_installed_ubuntu50"),
    "scripts": ("qa_files", "delivery_signature/verify", "institution_receiving/receive",
                "portal_setup/host", "classroom_trial", "check_portal_classroom", "classroom_trial_summary"),
}
METADATA = ("SHA256SUMS", "delivery.sha256", "build.json", "setup.json", "operations.json")


def source(server):
    # Use the exact reviewed .54 classroom sources, excluding mutable checkout files and QA credentials.
    archive = server / f"Autograde-Server-{station.release.VERSION}-standard-ubuntu-amd64.zip"
    target, members = station.installer(archive, "standard")
    with ZipFile(BytesIO(members[f"Autograde-Compact-standard-{target}.zip"])) as kit:
        raw = kit.read("server.tar.gz")
    _require(sha256(raw).hexdigest() == station.release.ARCHIVES["standard"], "Review .54 source")
    files = {}
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(mode="r:gz", fileobj=BytesIO(raw)) as stream:
        for entry in stream:
            if not entry.name.startswith(prefix + "src/"):
                continue
            name = entry.name[len(prefix):]
            _require(entry.isfile() and ".." not in Path(name).parts and name not in files, "Source layout")
            files[name] = stream.extractfile(entry).read()
    _require(len(files) == 281 and "src/autograde/instructor_sessions.py" in files, "Review .54 source inventory")
    return files


def bundle(server):
    station.fit._catalog()
    files = source(server)
    for group in (QA, EXTRA):
        for folder, names in group.items():
            for name in names:
                path = f"{folder}/{name}.py"
                _require(path not in files, path)
                files[path] = _read(ROOT / path, 2 << 20)
    for key in METADATA:
        path = f"{COMPACT}/{key}"
        files[path] = _read(ROOT / path, 64 << 10)
    pins = {k: sha256(v).hexdigest() for k, v in files.items()}
    files["inventory.json"] = json.dumps(pins, sort_keys=True, separators=(",", ":")).encode()
    files["__main__.py"] = _read(ROOT / "scripts/classroom_station_entry.py", 16 << 10)
    _require(sum(map(len, files.values())) <= 32 << 20, "Review QA size limit")
    output = BytesIO()
    with ZipFile(output, "w") as z:
        for name, contents in sorted(files.items()):
            entry = ZipInfo(name)
            entry.external_attr = 0o100600 << 16
            z.writestr(entry, contents, compress_type=ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user.")
    with receive.destination(args.output, args.server) as target:
        raw = bundle(args.server)
        fingerprint = sha256(raw).hexdigest()
        page = guide.render(fingerprint)
        receive._write(target / PACKAGE, raw)
        receive._write(target / "START.html", page)
        receive._write(target / "SHA256SUMS", (f"{fingerprint}  {PACKAGE}\n"
                       f"{sha256(page).hexdigest()}  START.html\n").encode())
    print(json.dumps(dict(package=PACKAGE, sha256=fingerprint, bytes=len(raw), production_approved=False,
                          release=station.release.VERSION, signed=False, internal_qa_only=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
