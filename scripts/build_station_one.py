"""Assemble R10.49.54 single-file Ubuntu classroom trials on the publisher's offline machine."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import check_portal_classroom as station, station_media, station_one_guide
from scripts.delivery_signature.verify import _regular, _require
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read

VERSION = station.release.VERSION
STATION = f"Autograde-Station-{VERSION}"
STATION_PIN = "1b60ed4112a6011eded3205ff66ffa52ba110e72e5f17ebf64149affc2aa76d1"
DETAIL_PINS = {
    "amd64": "aaf1a61cd3f83e0509a27a4f1b289e18a557ad379372a55dee4fe8506f6facc1",
    "arm64": "99f5b99055701f8baf90643856fa1141b477bd47fd8d88494a6e4ef5b9e8022d",
}
FLAGS = dict(trial=True, signed=False, production_approved=False, redistribution_approved=False,
             license_review_complete=False, full_sbom=False, external_google_account_tested=False)


def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def stored(files):
    # The child .zip, .whl and .pyz files are already compressed. Keep entries portable and reproducible.
    raw = BytesIO()
    with ZipFile(raw, "w", compression=ZIP_STORED) as z:
        for path, data in files.items():
            meta = ZipInfo(path)
            meta.create_system = 3
            meta.external_attr = 0o100600 << 16
            z.writestr(meta, data)
    return raw.getvalue()


def profile(media, cpu, edition, tool, qa, details):
    _require((edition, cpu) in station_one_guide.PROFILES and digest(tool) == STATION_PIN, "시험 도구 지문을 확인하세요.")
    _require(station_media.digest(qa) == station_media.MEDIA_PINS[cpu], "시험 패키지와 CPU가 다릅니다.")
    _require(digest(details) == DETAIL_PINS[cpu], "구성 명세와 CPU를 대조하세요.")
    name = f"Autograde-Practice-{VERSION}-{edition}-ubuntu-{cpu}.pyz"
    server = f"Autograde-Server-{VERSION}-{edition}-ubuntu-{cpu}.zip"
    installer = _read(media / f"Autograde-Server-{VERSION}" / server, 160 << 20)
    _require(digest(installer) == station.release.DELIVERIES[server], "서버 ZIP 지문을 확인하세요.")
    payload = {"station.pyz": tool, server: installer, "components.json": details, **qa}
    spec = dict(file=name, edition=edition, cpu=cpu, installer=server, release=VERSION,
                runner_image=station.image_for(cpu), pins={p: [len(b), digest(b)] for p, b in payload.items()})
    entry = _read(ROOT / "scripts/station_one_entry.py", 64 << 10)
    _require(entry.count(b"PACK = None") == 1, "실행기 양식을 확인하세요.")
    main = entry.replace(b"PACK = None", b"PACK = " + encode(spec).strip())
    compile(main, "__main__.py", "exec")
    raw = stored({"__main__.py": main, **dict(sorted(payload.items()))})
    _require(len(raw) < 210 << 20, "시험 프로그램 크기를 확인하세요.")
    return dict(edition=edition, cpu=cpu, file=name, size=len(raw), sha256=digest(raw)), raw


def compare(directory, pins):
    snapshot = receive._directory(directory, set(pins))
    for name, pin in pins.items():
        with _regular(directory / name) as (f, size):
            _require(0 < size < 210 << 20 and file_digest(f, "sha256").hexdigest() == pin,
                     f"{name} 원본과 지문을 확인하세요.")
    _require(snapshot == receive._directory(directory, set(pins)), "검사 중 파일이 바뀌었습니다.")


def assemble(media, directory, verify):
    pins, records, sizes = {}, [], {}

    def emit(name, data):
        _require(name not in pins, "중복 파일을 확인하세요.")
        pins[name] = digest(data)
        if not verify:
            receive._write(directory / name, data)

    tool = _read(media / STATION / (STATION + ".pyz"), 4 << 20)
    _require(digest(tool) == STATION_PIN, "검증된 .54 점검 도구가 필요합니다.")
    for cpu in ("amd64", "arm64"):
        qa = station_media.material(media, cpu)
        details = encode(station_media.describe(qa, cpu))
        emit(f"components-{cpu}.json", details)
        sizes[cpu] = sum(map(len, qa.values()))
        for edition in ("standard", "google"):
            item, raw = profile(media, cpu, edition, tool, qa, details)
            emit(item["file"], raw)
            records.append(item)
            del raw
    summary = dict(release=VERSION, files=records, qa_bytes=sizes, qa_sha256=station_media.MEDIA_PINS,
                   station_sha256=STATION_PIN, field_sha256=station.FIELD_PIN, **FLAGS)
    emit("START.html", station_one_guide.render(records))
    emit("manifest.json", encode(summary))
    emit("SHA256SUMS", "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode())
    compare(directory, pins)
    return {**summary, "checked": verify, "checksums_sha256": pins["SHA256SUMS"]}


def build(media, output, check=False):
    media, output = _cli_path(media), _cli_path(output)
    _require(media.is_dir() and media.resolve(strict=True) == media and output.parent.resolve(strict=True) == output.parent,
             "실제 입력·출력 경로를 사용하세요.")
    sources = (STATION, f"Autograde-Server-{VERSION}", station.FIELD)
    _require(not any(output.is_relative_to(media / source) for source in sources), "원본 밖의 경로를 선택하세요.")
    if check:
        return assemble(media, output, True)
    with receive.destination(output, media / STATION) as stage:
        return assemble(media, stage, False)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="재생성한 내용과 기존 폴더의 모든 파일 대조")
    args = parser.parse_args(argv)
    try:
        result = build(args.media, args.output, args.check)
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, BadZipFile) as error:
        detail = str(error) if type(error) is ValueError else type(error).__name__
        parser.exit(1, f"시험 자료 조립 중단 · {detail}\n")
    print(encode(result).decode(), end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
