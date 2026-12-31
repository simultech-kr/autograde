"""Create compact offline Ubuntu station tools using the .62 classroom ZIP as the only installer."""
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
    import fresh_arm64 as fresh
    from scripts import build_classroom62 as room, build_station_one as package, station_media
    from scripts import station62 as field, station62_drivers, station62_validate
    from scripts.build_compact_portal import archive
    from scripts.build_station_one import digest, encode
    from scripts.institution_receiving import receive
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = _original


release = room.release
VERSION = release.VERSION
QA_PIN = "3c0137f41d998e621d675a7e3741263ebc527627dc488eb0c1cd7913dd4b623b"
SOURCE = "c40002089910478a3f92b2c30a1b03a93341614abafdc91a998762b64925bdc2"
LIBRARIES = ("station_one_entry", "station62_media", "maintenance/qa_run",
             "delivery_signature/verify", "station61_validate", "station62_validate")


def approved(edition, cpu):
    raw = room.common.checked(room.DELIVERY, room.DELIVERY_PIN, 16 << 10)
    return room.base.delivery._select(raw, room.filename("ubuntu-" + cpu, edition), "institution")


def expected(edition, cpu):
    entry = fresh.expected(edition)
    item = approved(edition, cpu)
    if cpu == "amd64":
        key = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
        entry.update(target="ubuntu-amd64", grader=room.image_for("ubuntu-amd64"),
                     kit_sha256=fresh.gate.base._compact(release)[key])
    entry["classroom"] = dict(sha256=item["sha256"], grader_sha256=room.GRADERS[cpu])
    _require(entry.pop("elapsed_seconds") is fresh.gate.base._elapsed and "tcg" not in entry,
             "Review .62 receipt timing and architecture")
    return digest(encode(entry))


def library(media):
    """Use only the QA client source from the issued .62 server, checked down to each byte."""
    key = release.UPDATE
    raw = room.common.checked(media / Path(key).stem / key, release.DELIVERIES[key], 24 << 20)
    with ZipFile(BytesIO(raw)) as package:
        tar = package.read("server/standard.tar.gz")
    _require(digest(tar) == release.ARCHIVES["standard"], "Review the approved .62 server")
    result = {}
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(mode="r:gz", fileobj=BytesIO(tar)) as bundle:
        for file in bundle:
            if not file.name.startswith(prefix + "src/"):
                continue
            name = file.name[len(prefix):]
            _require(file.isfile() and ".." not in Path(name).parts and name not in result, "QA source inventory")
            result[name] = bundle.extractfile(file).read()
    _require(station_media.digest(result) == SOURCE, "Unexpected .62 QA client")
    return result


def drivers(media, cpu):
    files = dict(fresh._fixtures())
    _require(station_media.digest(files) == QA_PIN, "Review the fresh detached installation driver")
    del files["fast_update_trial"], files["tests/isolated/fresh_arm64_guest.py"]
    if cpu == "amd64":
        entry = "tests/isolated/ide_vm_install.py"
        before = b"assert target == 'ubuntu-arm64'"
        _require(files[entry].count(before) == 1, "Review native platform selection")
        files[entry] = files[entry].replace(before, b"assert target == 'ubuntu-amd64'")
    files.update(library(media))
    files.update(station62_drivers.capacity_drivers())
    for path in ("scripts/station61_trial.py", "scripts/station62_trial.py", "scripts/station62_capacity.py"):
        files[path] = _read(ROOT / path, 32 << 10)
    name = "scripts/station62_trial.py"
    identities = {ed: dict(sha256=approved(ed, cpu)["sha256"], grader_sha256=room.GRADERS[cpu])
                  for ed in ("standard", "google")}
    _require(files[name].count(b"CLASSROOMS = None") == 1, "Review .62 classroom bindings")
    files[name] = files[name].replace(b"CLASSROOMS = None", b"CLASSROOMS = " + encode(identities).strip())
    path = "docs/testing/assets/compact62/SHA256SUMS"
    files[path] = room.common.checked(ROOT / path, release.SUMS_PIN, 4096)
    _require(sum(map(len, files.values())) < 16 << 20, "Review QA source size")
    raw = room.common.checked(media / fresh.CONTINUITY / (fresh.CONTINUITY + ".zip"), fresh.ZIP_PIN, 1 << 20)
    with ZipFile(BytesIO(raw)) as bundle:
        tool = bundle.read("Autograde-Continuity.pyz")
    _require(digest(tool) == fresh.TOOL_PIN, "Review detached recovery tool")
    return {"qa.zip": archive(files), "Autograde-Continuity.pyz": tool}


def kit(media, cpu):
    _require(cpu in ("arm64", "amd64") and VERSION == "R10.49.62", "Unsupported CPU or release")
    runtime = station_media.material(media, cpu)
    details = station_media.describe(runtime, cpu)
    _require(digest(encode(details)) == package.DETAIL_PINS[cpu], "Review upstream components")
    grader = runtime.pop("grader.pyz")
    _require(digest(grader) == room.GRADERS[cpu], "Wrong classroom grader")
    details.update(release=VERSION, schema="autograde.station-media.v2",
                   qa_sha256=station_media.digest(runtime), size=sum(map(len, runtime.values())))
    details["classroom_grader"] = dict(details.pop("grader"), included_in_tool=False,
                                      path=f"grader/Autograde-Python-Grader-linux-{cpu}.pyz")
    details = encode(details)
    payload = {**drivers(media, cpu), "components.json": details, **runtime}
    modules = {"scripts/__init__.py": b"", "scripts/maintenance/__init__.py": b"",
               "scripts/delivery_signature/__init__.py": b"", **field.reports()}
    for key in LIBRARIES:
        path = "scripts/" + key + ".py"
        modules[path] = _read(ROOT / path, 64 << 10)
    modules["scripts/station61_rules.py"] = station62_validate.packed_rules(
        _read(ROOT / "tests/isolated/capacity_report.py", 64 << 10),
        _read(ROOT / "tests/isolated/classroom_vm/first_class_verify.py", 64 << 10))
    sums = fresh.gate.base._compact(release)
    spec = dict(cpu=cpu, release=VERSION, runner_image=room.image_for("ubuntu-" + cpu),
                grader_sha256=room.GRADERS[cpu], operations_sha256=release.OPERATIONS_PIN,
                capacity=dict(wheel=release.WHEEL, setup=release.SETUP_PIN, kits={}),
                file=f"Autograde-Station-{VERSION}-ubuntu-{cpu}.pyz",
                pins={name: [len(data), digest(data)] for name, data in (modules | payload).items()},
                servers={}, receipts={})
    for edition in ("standard", "google"):
        item = approved(edition, cpu)
        spec["servers"][item["name"]] = dict(edition=edition, sha256=item["sha256"], size=item["size"])
        spec["receipts"][edition] = expected(edition, cpu)
        spec["capacity"]["kits"][edition] = sums[f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip"]
    source = field.launcher()
    _require(source.count(b"PACK = None") == 1, "Review the field program")
    source = source.replace(b"PACK = None", b"PACK = " + encode(spec).strip())
    compile(source, "__main__.py", "exec")
    output = package.stored({"__main__.py": source, **dict(sorted((modules | payload).items()))})
    _require(len(output) <= 24 << 20, "Review station size")
    return spec, output, details


def delivery(media, cpu):
    spec, raw, details = kit(media, cpu)
    files = {spec["file"]: raw, "components.json": details,
             "README.md": _read(ROOT / "docs/operations/ubuntu-station-62.md", 32 << 10)}
    files["SHA256SUMS"] = _sums(files)
    record = dict(**package.FLAGS, release=VERSION, cpu=cpu, checked=True, file=spec["file"],
                  sha256=digest(raw), size=len(raw), receipt_shapes=spec["receipts"],
                  qa_zip_sha256=spec["pins"]["qa.zip"][1], components_sha256=digest(details),
                  grader_source="classroom", grader_sha256=spec["grader_sha256"])
    return record, files


def _sums(files):
    return "".join(f"{digest(body)}  {name}\n" for name, body in sorted(files.items())).encode("ascii")


def _build(media, folder, cpu, *, publish):
    from scripts import station61_start
    records, files = {}, {}
    for arch in (("amd64", "arm64") if cpu == "both" else (cpu,)):
        entry, payload = delivery(media, arch)
        records[arch] = entry
        directory = folder / arch if cpu == "both" else folder
        if publish and cpu == "both":
            directory.mkdir(mode=0o700)
        for name, body in payload.items():
            if publish:
                receive._write(directory / name, body)
            files[arch + "/" + name] = body
        package.compare(directory, {key: digest(data) for key, data in payload.items()})
    if cpu != "both":
        return dict(records[cpu], checked=not publish)
    catalog = (approved(edition, arch) for arch in records for edition in ("standard", "google"))
    pins = {row["name"]: row["sha256"] for row in catalog}
    files["START.html"] = station61_start.render(records, pins, classroom=True)
    files["SHA256SUMS"] = _sums(files)
    if publish:
        for name in ("START.html", "SHA256SUMS"):
            receive._write(folder / name, files[name])
    _require({p.name for p in folder.iterdir() if p.name != ".DS_Store"} ==
             {*records, "START.html", "SHA256SUMS"}, "Review the Ubuntu station filenames")
    for name, body in files.items():
        _require(_read(folder / name, len(body)) == body, "Review the Ubuntu station file: " + name)
    return dict(**package.FLAGS, release=VERSION, checked=not publish, kits=records,
                start_sha256=digest(files["START.html"]), checksums_sha256=digest(files["SHA256SUMS"]))


def build(media, output, cpu, *, check=False):
    protected = (*room.PROTECTED, station_media.station.FIELD, fresh.CONTINUITY, room.BASENAME)
    media, output = room.base.locations(media, output, protected, check)
    if check:
        return _build(media, output, cpu, publish=False)
    with receive.destination(output, ROOT / "scripts") as path:
        return _build(media, path, cpu, publish=True)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--cpu", choices=("amd64", "arm64", "both"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true", help="기존 파일을 다시 대조합니다. 수정하지 않습니다.")
    args = parser.parse_args(argv)
    result = build(args.media, args.output, args.cpu, check=args.check)
    print(encode(result).decode(), end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
