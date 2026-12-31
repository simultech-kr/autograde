"""Build one offline Ubuntu site checker per architecture, separate from the .61 server ZIP."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
_original = sys.path[:]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    import accounts
    import first_class
    import first_class_verify as gate
    from scripts import build_station_one as package, station_media
    from scripts.build_compact_portal import archive
    from scripts.build_station_one import digest, encode
    from scripts.institution_receiving import receive
    from scripts.portal_update import ide_release as release
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = _original


VERSION = release.VERSION
SERVER = "Autograde-Server-" + VERSION
SOURCE = "86b0266418adb123289c28fa744260628a01fedc167444b5858bbe1729b5b35e"
FINAL_QA = "fbb650a42b4b52242bfc53b66acbc3631c1f7a4ffc77419e075025407e33875c"
LIBRARIES = ("station_one_entry", "station61_report", "maintenance/qa_run", "delivery_signature/verify",
             "station61_validate", "station61_capacity_report")


def expected(edition, cpu):
    """Same tests as the detached recovery VM, without any software emulator override."""
    entry = gate.expected(edition, "final", 61)
    if cpu == "amd64":
        key = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
        entry.update(target="ubuntu-amd64", grader=station_media.station.image_for(cpu),
                     kit_sha256=gate.base._compact(release)[key])
    _require(entry.pop("elapsed_seconds") is gate.base._elapsed and "tcg" not in entry,
             "Review receipt timing and architecture")
    return digest(encode(entry))


def library(media, cpu):
    """Read the reviewed Python library used by the QA client, never a development checkout."""
    name = f"{SERVER}-standard-ubuntu-{cpu}.zip"
    raw = accounts.checked(media / SERVER / name, release.DELIVERIES[name], 160 << 20)
    with ZipFile(BytesIO(raw)) as server:
        with ZipFile(BytesIO(server.read(f"Autograde-Compact-standard-ubuntu-{cpu}.zip"))) as compact:
            tar = compact.read("server.tar.gz")
    _require(digest(tar) == release.ARCHIVES["standard"], "Review the .61 installation source")
    result = {}
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(mode="r:gz", fileobj=BytesIO(tar)) as bundle:
        for file in bundle:
            if not file.name.startswith(prefix + "src/"):
                continue
            key = file.name[len(prefix):]
            _require(file.isfile() and ".." not in Path(key).parts and key not in result, "QA source inventory")
            result[key] = bundle.extractfile(file).read()
    _require(station_media.digest(result) == SOURCE, "Unexpected .61 QA library")
    return result


def capacity_drivers():
    """Retain the .61 queue instrumentation and the installed timer checks on both CPUs."""
    path = ROOT / "tests/isolated"
    driver = first_class.capacity_driver(61)
    _require(digest(driver) == "4a63de6dd46b9c8626b0444a64338fb9fa8ca7c68e557c5a9e59384753c99b20"
             and driver.count(b'target = "ubuntu-arm64"') == 1, "Review the latency driver")
    source = _read(path / "check_capacity_release.py", 64 << 10)
    eager = b'if __name__ != "__main__":\n    set_up_modules()\n'
    source = source.replace(eager, b"")
    _require(digest(source) == "3eead3609f067108db950ec07ab2e2fab34678a10b8a9d54ccbee41d20f7e08b"
             and source.count(b'target == "ubuntu-arm64"') == 2, "Review the Ubuntu capacity driver")
    files = {
        "refresh_capacity.py": driver.replace(b'target = "ubuntu-arm64"', b'target = args.target'),
        "check_capacity_release.py": source.replace(b'target == "ubuntu-arm64"',
                                                    b'target in ("ubuntu-arm64", "ubuntu-amd64")'),
        "portal_active_results.py": accounts.checked(path / "portal_active_results.py",
            "b71f3ce9f3e8719c7e62ceb14ce0b3edaf5bbd4af3d7830f8c0e6c1a13288e75", 64 << 10),
        "check_portal_latency.py": accounts.checked(path / "check_portal_latency.py",
            "ea99c289e9e70410aa3b868ddc368ac090ab99ef4c6d966afe5d43cbe2acfaf5", 64 << 10),
    }
    return {"tests/isolated/" + name: blob for name, blob in files.items()}


def drivers(media, cpu):
    # The ARM detached probe is the reviewed common baseline for both editions.
    files = dict(first_class.recovery_files(media, accounts.qa_sources(61, arm64=True, mode="install")))
    _require(station_media.digest(files) == FINAL_QA, "Review changes to the detached test inputs")
    operator = files.pop("media/Autograde-Continuity.pyz")
    if cpu == "amd64":
        entry = "tests/isolated/ide_vm_install.py"
        before = b"assert target == 'ubuntu-arm64'"
        _require(files[entry].count(before) == 1, "Review native platform selection")
        files[entry] = files[entry].replace(before, b"assert target == 'ubuntu-amd64'")
    files.update(library(media, cpu))
    files.update(capacity_drivers())
    for path in ("scripts/station61_trial.py", "scripts/station61_capacity.py"):
        files[path] = _read(ROOT / path, 32 << 10)
    inventory = "docs/testing/assets/compact61/SHA256SUMS"
    files[inventory] = accounts.checked(ROOT / inventory, release.SUMS_PIN, 4096)
    _require(sum(map(len, files.values())) < 16 << 20, "Review the QA source size")
    return {"qa.zip": archive(files), "Autograde-Continuity.pyz": operator}


def kit(media, cpu):
    _require(cpu in station_media.MEDIA_PINS and VERSION == "R10.49.61", "Unsupported CPU or release")
    runtime = station_media.material(media, cpu)
    _require(station_media.digest(runtime) == station_media.MEDIA_PINS[cpu], "Review the runtime")
    details = station_media.describe(runtime, cpu)
    _require(digest(encode(details)) == package.DETAIL_PINS[cpu], "Review runtime attribution")
    details = encode(dict(details, release=VERSION))
    payload = {**drivers(media, cpu), "components.json": details, **runtime}
    modules = {"scripts/__init__.py": b"", "scripts/maintenance/__init__.py": b"",
               "scripts/delivery_signature/__init__.py": b""}
    for key in LIBRARIES:
        name = "scripts/" + key + ".py"
        modules[name] = _read(ROOT / name, 64 << 10)
    from scripts.station61_validate import packed_rules
    modules["scripts/station61_rules.py"] = packed_rules(
        _read(ROOT / "tests/isolated/capacity_report.py", 64 << 10),
        _read(ROOT / "tests/isolated/classroom_vm/first_class_verify.py", 64 << 10))
    sums = gate.base._compact(release)
    spec = dict(cpu=cpu, release=VERSION, runner_image=station_media.station.image_for(cpu),
                capacity=dict(wheel=release.WHEEL, setup=release.SETUP_PIN, kits={}),
                file=f"Autograde-Station-{VERSION}-ubuntu-{cpu}.pyz",
                pins={name: [len(data), digest(data)] for name, data in (modules | payload).items()},
                servers={}, receipts={})
    for edition in ("standard", "google"):
        name = f"{SERVER}-{edition}-ubuntu-{cpu}.zip"
        spec["servers"][name] = dict(edition=edition, sha256=release.DELIVERIES[name])
        spec["receipts"][edition] = expected(edition, cpu)
        spec["capacity"]["kits"][edition] = sums[f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip"]
    source = _read(ROOT / "scripts/station61.py", 48 << 10)
    _require(source.count(b"PACK = None") == 1, "Review the .61 field program")
    source = source.replace(b"PACK = None", b"PACK = " + encode(spec).strip())
    compile(source, "__main__.py", "exec")
    output = package.stored({"__main__.py": source, **dict(sorted((modules | payload).items()))})
    _require(len(output) <= 110 << 20, "Review station size")
    return spec, output, details


def build(media, output, cpu, *, check=False):
    media, output = _cli_path(media), _cli_path(output)
    _require(media.is_dir() and media.resolve(strict=True) == media
             and output.parent.resolve(strict=True) == output.parent
             and not any(output.is_relative_to(media / source) for source in (SERVER, station_media.station.FIELD)),
             "Use physical paths outside the original kits")
    if cpu == "both":
        if not check:
            output.mkdir(mode=0o700)
        records = {arch: build(media, output / arch, arch, check=check) for arch in ("amd64", "arm64")}
        return index(output, records, check=check)
    spec, raw, details = kit(media, cpu)
    files = {spec["file"]: raw, "components.json": details,
             "README.md": _read(ROOT / "docs/operations/ubuntu-station-61.md", 32 << 10)}
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    if not check:
        output.mkdir(mode=0o700)
        for name, data in files.items():
            receive._write(output / name, data)
    _require(output.resolve(strict=True) == output, "Review the station directory")
    package.compare(output, {key: digest(data) for key, data in files.items()})
    return dict(**package.FLAGS, release=VERSION, cpu=cpu, checked=check, file=spec["file"],
                sha256=digest(raw), size=len(raw), receipt_shapes=spec["receipts"],
                qa_zip_sha256=spec["pins"]["qa.zip"][1], runtime_sha256=station_media.MEDIA_PINS[cpu],
                components_sha256=digest(details))


def index(folder, records, *, check):
    """Bind the offline instructions to the same CPU kits, without duplicating the server archives."""
    from scripts import station61_start
    from scripts.delivery_signature.verify import _regular
    from hashlib import file_digest

    _require(set(records) == {"arm64", "amd64"} and folder.resolve(strict=True) == folder, "Expected two CPU kits")
    details = {cpu: dict(row, checked=True) for cpu, row in records.items()}
    guide = station61_start.render(details, release.DELIVERIES)
    pins = {"START.html": digest(guide)}
    for cpu, row in details.items():
        names = {row["file"], "components.json", "README.md", "SHA256SUMS"}
        receive._directory(folder / cpu, names)
        for name in names:
            with _regular(folder / cpu / name) as (stream, size):
                _require(0 < size <= 110 << 20, "Check the size of " + name)
                pins[cpu + "/" + name] = file_digest(stream, "sha256").hexdigest()
        _require(pins[cpu + "/" + row["file"]] == row["sha256"]
                 and pins[cpu + "/components.json"] == row["components_sha256"], "Changed CPU kit")
    sums = "".join(f"{pin}  {key}\n" for key, pin in sorted(pins.items())).encode()
    if not check:
        receive._write(folder / "START.html", guide)
        receive._write(folder / "SHA256SUMS", sums)
    _require({p.name for p in folder.iterdir() if p.name != ".DS_Store"} ==
             {*records, "START.html", "SHA256SUMS"}
             and _read(folder / "START.html", 512 << 10) == guide
             and _read(folder / "SHA256SUMS", 2048) == sums, "Review the station guide and file inventory")
    return dict(**package.FLAGS, release=VERSION, checked=check, kits=details,
                start_sha256=pins["START.html"], checksums_sha256=digest(sums))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--cpu", choices=("amd64", "arm64", "both"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(build(opts.media, opts.output, opts.cpu, check=opts.check), sort_keys=True))
