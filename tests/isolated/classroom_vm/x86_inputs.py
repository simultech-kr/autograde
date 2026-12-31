"""Prepare a fresh offline x86-64 VM input disk for the .54 institution trial.

python3.12 -ISB tests/isolated/classroom_vm/x86_inputs.py --media ../output --output /absolute/new-input.tar
Run as a regular user. Only reviewed archives and the QA source allowlist enter
the guest. The output is QA media containing private reference answers.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import fast_update as vm
    from scripts.build_cohort_receiving import _read
    from scripts.build_operations_update import _cli_path
    from scripts.delivery_signature.verify import _regular, _require
    from scripts.portal_compact import catalog
    from scripts.portal_update import fit_release as release
finally:
    del sys.path[:2]

TARGET = "ubuntu-amd64"
EDITIONS = ("standard", "google")
FIELD_ARCHIVE = "9ac5f8cbc0920cf41ad836faacda8eafb8dbb64ba88b796c1a16ef7196b9b8b8"
FIELD_DEPS = "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5"
GRADER = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
COMPACT = ROOT / "docs/testing/assets/compact54"
QA = {
    "tests/isolated": (*vm.TESTS, "check_setup_first_class", "operations_round_trip", "check_menu_fit_assets"),
    "scripts": vm.SCRIPTS,
    "scripts/portal_update": ("release", "next_release", "lab_release", "ux_release", "ops_release",
                              "menu_release", "access_release", "fit_release"),
}


def field_inputs(media, put):
    field = media / vm.ROOM / (vm.ROOM + ".zip")
    with _regular(field) as (stream, size):
        _require(0 < size < 600 << 20 and file_digest(stream, "sha256").hexdigest() == vm.FIELD_SHA,
                 "Use the reviewed Ubuntu field .46 archive")
        with ZipFile(stream) as bundle:
            platform = bundle.read(f"{vm.ROOM}/amd64/{vm.ROOM}-amd64.zip")
            deps = bundle.read(f"{vm.ROOM}/offline/google/ubuntu-amd64.zip")
    _require(sha256(platform).hexdigest() == FIELD_ARCHIVE and sha256(deps).hexdigest() == FIELD_DEPS,
             "Unexpected .46 amd64 field archive or dependencies")
    with ZipFile(BytesIO(platform)) as kit, ZipFile(BytesIO(kit.read("grader.pyz"))) as grader:
        inventory = json.loads(grader.read("inventory.json"))
        _require((inventory["os"], inventory["arch"], inventory["manifest_sha256"]) == ("linux", "amd64", GRADER),
                 "Unexpected x86-64 Python grader")
    put("amd64.zip", platform)
    put("deps.zip", deps)


def setup(media, work, put):
    sums = _read(COMPACT / "SHA256SUMS", 4096)
    _require(sha256(sums).hexdigest() == release.SUMS_PIN, "Check the .54 compact catalog")
    (work / "SHA256SUMS").write_bytes(sums)
    rows = json.loads(_read(COMPACT / "build.json", 64 << 10))["results"]
    (work / "START.html").write_bytes(catalog.render(rows, version=release.VERSION))
    tools = {"Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN}
    folder = f"Autograde-Server-{release.VERSION}"
    for edition in EDITIONS:
        name = f"{folder}-{edition}-{TARGET}.zip"
        path = media / folder / name
        with _regular(path) as (stream, size):
            _require(0 < size < 160 << 20 and file_digest(stream, "sha256").hexdigest() == release.DELIVERIES[name],
                     "Unexpected .54 server delivery for " + edition)
            with ZipFile(stream) as z:
                compact = f"Autograde-Compact-{edition}-{TARGET}.zip"
                (work / compact).write_bytes(z.read(compact))
                for tool, pin in tools.items():
                    raw = z.read(tool)
                    _require(sha256(raw).hexdigest() == pin, "Unexpected .54 " + tool)
                    if edition == EDITIONS[0]:
                        (work / tool).write_bytes(raw)
    return vm.setup_inputs(work, work / "Autograde-Setup.pyz", release.SETUP_PIN, put,
                           operations=(work / "Autograde-Operate.pyz", release.OPERATIONS_PIN),
                           release=54, target=TARGET)


def guest(edition=None):
    """Keep only the shared fresh-install case and run it under emulation."""
    _require(edition is None or edition in EDITIONS, "Unknown trial edition")
    source = _read(HERE / "fast_update_trial", 24 << 10).decode()
    marker = "# END COMPACT SETUP\n"
    _require(source.count(marker) == 1, "Review the compact guest script")
    source = source.split(marker)[0]
    default = edition or " ".join(EDITIONS)
    loop = ('editions="${AG_VM_EDITIONS:-' + default + '}"\n'
            '    case "$editions" in standard|google|"standard google") ;; *) exit 2 ;; esac\n'
            '    for edition in $editions; do')
    for old, new in (("== aarch64", "== x86_64"), ("arm64.zip", "amd64.zip"),
                     ("cd \"$HOME\"", "export AG_QA_X86_TCG=1\ncd \"$HOME\""),
                     ("for edition in standard google; do", loop)):
        _require(source.count(old) == (2 if old == "arm64.zip" else 1), "Check the shared install fixture")
        source = source.replace(old, new)
    return (source + 'echo "Missing setup tool" >&2\nexit 1\n').encode()


def build(media, output, edition=None):
    """Publish only complete archives and never overwrite an earlier test."""
    _require(media.resolve(strict=True) == media and media.is_dir(), "Use a real media directory")
    _require(output.parent.resolve(strict=True) == output.parent and not output.is_relative_to(media)
             and not os.path.lexists(output), "Specify a fresh output outside the media directory")
    trial = guest(edition)
    with TemporaryDirectory(dir=output.parent, prefix=".ag-vm-input-") as temporary:
        work = Path(temporary)
        target = work / "input.tar"
        checks = {}
        with tarfile.open(target, "x", format=tarfile.USTAR_FORMAT) as tar:
            def put(name, data):
                _require(name not in checks and name != "SHA256SUMS", "Duplicate guest file")
                entry = tarfile.TarInfo(name)
                entry.mode = 0o600
                entry.size = len(data)
                tar.addfile(entry, BytesIO(data))
                checks[name] = sha256(data).hexdigest()

            expected = setup(media, work, put)
            field_inputs(media, put)
            for folder, names in QA.items():
                for name in names:
                    path = f"{folder}/{name}.py"
                    put(path, _read(ROOT / path, 2 << 20))
            put("fast_update_trial", trial)
            listing = "".join(f"{pin}  {name}\n" for name, pin in checks.items()).encode("ascii")
            index = tarfile.TarInfo("SHA256SUMS")
            index.mode = 0o600
            index.size = len(listing)
            tar.addfile(index, BytesIO(listing))
        target.chmod(stat.S_IRUSR | stat.S_IWUSR)
        with target.open("rb") as stream:
            pin = file_digest(stream, "sha256").hexdigest()
        os.link(target, output)
    return dict(release=release.VERSION, target=TARGET, default_editions=[edition] if edition else list(EDITIONS),
                expected=expected, input_sha256=pin, staged_sha256=sha256(listing).hexdigest(),
                grader_sha256=GRADER, files=len(checks) + 1, production_approved=False)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=EDITIONS)
    args = parser.parse_args()
    if os.geteuid() == 0 or os.getuid() != os.geteuid():
        parser.error("Use an ordinary local account")
    try:
        print(json.dumps(build(args.media, args.output, args.edition), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
