"""Assemble the internal Ubuntu .55 rehearsal from reviewed server and offline QA media."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    import accounts
    from scripts import build_classroom_station as inner, build_station_one as outer, station_media
    from scripts import station55_check as runner, station55_guide as guide, station55_receipts as receipts
    from scripts.build_station_one import digest, encode
    from scripts.delivery_signature.verify import _require
    from scripts.institution_receiving import receive
    from scripts.qa_files import _cli_path, _read
    from scripts.station55_diagnostics import GUIDANCE
    from scripts.station_one_entry import ERRORS
finally:
    del sys.path[:2]

VERSION = runner.release.VERSION
SERVER = runner.FOLDER
MODULES = ("station55_receipts", "station55_diagnostics", "station55_trial", "station55_check")
STATION_PIN = "4e9ad4743bf64524157ebd0b781bd16c44ecff5dbee6c9d0c725b604b2c780f2"
LAUNCHER_PIN = "c1a77f4c8a5699e43c120b21df2366d55c4adb22b2d1e9577f5d42db0bf95d3e"


def source(media):
    archive = media / SERVER / f"{SERVER}-standard-ubuntu-amd64.zip"
    target, raw = runner.installer(archive, "standard")
    with ZipFile(BytesIO(raw)) as z:
        with ZipFile(BytesIO(z.read(f"Autograde-Compact-standard-{target}.zip"))) as kit:
            server = kit.read("server.tar.gz")
    _require(digest(server) == runner.release.ARCHIVES["standard"], "서버 원본 지문을 확인하세요.")
    files = {}
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(mode="r:gz", fileobj=BytesIO(server)) as stream:
        for entry in stream:
            if entry.name.startswith(prefix + "src/"):
                name = entry.name[len(prefix):]
                _require(entry.isfile() and ".." not in Path(name).parts and name not in files, "Source layout")
                files[name] = stream.extractfile(entry).read()
    _require(len(files) == 282 and "src/autograde/instructor_sessions.py" in files, "Review .55 sources")
    return files


def bundle(media):
    files = source(media)
    # Recheck the exact QA sources tested in a fresh .55 Ubuntu installation.
    for line in accounts.manifest(media, "install").decode("ascii").splitlines():
        pin, path = line.split("  ")
        if path.startswith(("tests/", "scripts/", "docs/")):
            files[path] = accounts.checked(ROOT / path, pin, 2 << 20)
    for folder, modules in inner.EXTRA.items():
        for module in modules:
            path = f"{folder}/{module}.py"
            if path not in files:
                files[path] = _read(ROOT / path, 2 << 20)
    for module in MODULES:
        path = f"scripts/{module}.py"
        files[path] = _read(ROOT / path, 128 << 10)
    pins = {p: digest(b) for p, b in files.items()}
    files["inventory.json"] = json.dumps(pins, sort_keys=True, separators=(",", ":")).encode()
    loader = _read(ROOT / "scripts/classroom_station_entry.py", 16 << 10)
    _require(loader.count(b"scripts/check_portal_classroom.py") == 1, "Check QA entry")
    files["__main__.py"] = loader.replace(b"scripts/check_portal_classroom.py", b"scripts/station55_check.py")
    _require(sum(map(len, files.values())) <= 32 << 20, "Review QA size limit")
    output = BytesIO()
    with ZipFile(output, "w") as z:
        for name, contents in sorted(files.items()):
            entry = ZipInfo(name)
            entry.external_attr = 0o100600 << 16
            z.writestr(entry, contents, compress_type=ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def entry(spec):
    template = _read(ROOT / "scripts/station_one_entry.py", 64 << 10)
    _require(digest(template) == LAUNCHER_PIN
             and template.count(b"PACK = None") == template.count(b"class Stop(") == 1
             and not ERRORS.keys() & GUIDANCE.keys(), "실행기와 오류 코드가 일치하지 않습니다.")
    main = template.replace(b"PACK = None", b"PACK = " + encode(spec).strip())
    main = main.replace(b"class Stop(", b"ERRORS.update(" + encode(GUIDANCE).strip() + b")\n\nclass Stop(")
    _require(len(main) < 64 << 10, "Check launcher size")
    compile(main, "__main__.py", "exec")
    return main


def profile(media, cpu, edition, tool, qa, details):
    name = f"Autograde-Practice-{VERSION}-{edition}-ubuntu-{cpu}.pyz"
    server = f"{SERVER}-{edition}-ubuntu-{cpu}.zip"
    _, installer = runner.installer(media / SERVER / server, edition)
    payload = {"station.pyz": tool, server: installer, "components.json": details, **qa}
    spec = dict(file=name, edition=edition, cpu=cpu, installer=server, release=VERSION,
                runner_image=runner.base.image_for(cpu), pins={p: [len(b), digest(b)] for p, b in payload.items()})
    raw = outer.stored({"__main__.py": entry(spec), **dict(sorted(payload.items()))})
    _require(len(raw) < 210 << 20, "Check kit size")
    return dict(edition=edition, cpu=cpu, file=name, size=len(raw), sha256=digest(raw)), raw


def assemble(media, directory, verify):
    pins, records, sizes = {}, [], {}

    def emit(name, data):
        _require(name not in pins, "중복 파일을 확인하세요.")
        pins[name] = digest(data)
        if not verify:
            receive._write(directory / name, data)

    tool = bundle(media)
    _require(digest(tool) == STATION_PIN, "검증된 .55 시험 도구 지문을 확인하세요.")
    for cpu in ("amd64", "arm64"):
        qa = station_media.material(media, cpu)
        _require(station_media.digest(qa) == station_media.MEDIA_PINS[cpu], "시험 패키지와 CPU가 다릅니다.")
        data = station_media.describe(qa, cpu)
        _require(digest(encode(data)) == outer.DETAIL_PINS[cpu], "시험 구성 명세를 확인하세요.")
        details = encode(dict(data, release=VERSION))
        emit(f"components-{cpu}.json", details)
        sizes[cpu] = sum(map(len, qa.values()))
        for edition in ("standard", "google"):
            item, raw = profile(media, cpu, edition, tool, qa, details)
            emit(item["file"], raw)
            records.append(item)
            del raw
    summary = dict(release=VERSION, files=records, qa_bytes=sizes, qa_sha256=station_media.MEDIA_PINS,
                   station_sha256=digest(tool), field_sha256=runner.base.FIELD_PIN, **outer.FLAGS)
    emit("START.html", guide.render(records, receipts.result_pins(), ERRORS | GUIDANCE))
    emit("manifest.json", encode(summary))
    emit("SHA256SUMS", "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode())
    outer.compare(directory, pins)
    return {**summary, "checked": verify, "checksums_sha256": pins["SHA256SUMS"]}


def build(media, output, check=False):
    media, output = _cli_path(media), _cli_path(output)
    _require(media.is_dir() and media.resolve(strict=True) == media and output.parent.resolve(strict=True) == output.parent,
             "실제 입력·출력 경로를 사용하세요.")
    _require(not any(output.is_relative_to(media / f) for f in (SERVER, runner.base.FIELD)), "원본 밖의 경로를 선택하세요.")
    if check:
        return assemble(media, output, True)
    with receive.destination(output, media / SERVER) as stage:
        return assemble(media, stage, False)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="재생성한 내용과 기존 폴더의 모든 파일 대조")
    args = parser.parse_args(argv)
    try:
        result = build(args.media, args.output, args.check)
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, BadZipFile, runner.base.Stop) as error:
        detail = str(error) if type(error) is ValueError else type(error).__name__
        parser.exit(1, f"시험 자료 조립 중단 · {detail}\n")
    print(encode(result).decode(), end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
