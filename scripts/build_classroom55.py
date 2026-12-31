"""Prepare an offline, per-host server with its Python grader. Internal evaluation only."""

import json
import os
import sys
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from pathlib import Path
from zipfile import BadZipFile, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.classroom55 import guide, pages
from scripts.classroom_trial import GRADERS, IMAGES
from scripts.delivery_signature.verify import _regular, _require
from scripts.institution_receiving import receive
from scripts.portal_intake import catalog
from scripts.portal_update import account_release as release
from scripts.qa_files import _cli_path, _read

VERSION = release.VERSION
NAME = f"Autograde-Classroom-{VERSION}"
INTAKE = f"Autograde-Intake-{VERSION}"
INTAKE_PIN = "dec6ee6112190881d03868addbebe0f346fee91ed55ae6109923b59bd4a88850"
CLASS_PIN = "32a2ff5f5c49fbcf3c6a1cf6f72bad5cc7fe97e9359214025154363c121e25ae"
SEAT_ZIP = f"Autograde-Seats-{VERSION}"
SEAT_PIN = "9a065a2e0d7b70dd233ab9ee3d822fcb096775d88ba7e2749177496895b2e5d6"
PRACTICE_PIN = "29b78546ddafab80ad46b57c29cf041111e58d4e46cf6dae9d13e426815801b3"
HERE = ROOT / "scripts/classroom55"
SEATS = {
    55: SEAT_PIN,
    56: "e0314545d4b6d9ec047fe80fa5d6a01ef8496b0699ea1018e9dde83aed568ebd",
    57: "044fa4d0d9fef7b26c8b5a593a43b0c006dd7afb70b80dd57d0254664332efb0",
    58: "41b4c4e33837e9a7038978281daf896e2ee12a3b4f1d874083ac160ee289e7f8",
    59: "85ddd35a509c3da6b0a234d877a432110003bcbd411f85bc5333f156a554b86b",
    60: "7d0f4dbdcc4d0fa5f3877403c3ba677b9f52d8cdd064da6cf413b66d12458ab2",
}


def selected(number):
    _require(type(number) is int and number in SEATS, "지원하지 않는 통합 설치판입니다.")
    from scripts.build_portal_trial import selected as trial
    board = trial(number)
    _require(board.release is catalog.SERIES[number], "통합 설치판 원본을 확인하세요.")
    return board


def digest(data):
    return sha256(data).hexdigest()


def checked(path, pin, limit):
    raw = _read(path, limit)
    _require(digest(raw) == pin, f"{path.name} 지문이 다릅니다.")
    return raw


def sums(files):
    return "".join(
        f"{digest(data)}  {name}\n"
        for name, data in sorted(files.items())
        if name != "SHA256SUMS"
    ).encode()


def members(path, pin, names, limit):
    # Read an independently identified source only. Never expand arbitrary input paths.
    with _regular(path) as (source, size):
        _require(
            0 < size <= limit and file_digest(source, "sha256").hexdigest() == pin,
            "원본 ZIP의 크기와 지문을 확인하세요.",
        )
        source.seek(0)
        with ZipFile(source) as z:
            _require(sorted(z.namelist()) == sorted(names), "원본 ZIP 목록이 다릅니다.")
            files = {k: z.read(k) for k in sorted(names)}
    _require(files["SHA256SUMS"] == sums(files), "원본 내부 목록이 다릅니다.")
    return files


def grader(media, cpu):
    # The same reviewed Linux payload is used on Apple Silicon Docker and Ubuntu ARM64.
    # Do not copy the rehearsal runner, the old server, or any QA dependencies.
    base = f"Autograde-Practice-{VERSION}"
    package = f"{base}-standard-ubuntu-{cpu}.pyz"
    listing = checked(media / base / "SHA256SUMS", PRACTICE_PIN, 4096)
    pins = {
        name: pin
        for pin, name in (line.split("  ") for line in listing.decode().splitlines())
    }
    with _regular(media / base / package) as (source, size):
        _require(
            0 < size < 210 << 20
            and file_digest(source, "sha256").hexdigest() == pins[package],
            "채점기 원본의 지문이 다릅니다.",
        )
        source.seek(0)
        with ZipFile(source) as z:
            raw = z.read("grader.pyz")
    _require(digest(raw) == GRADERS[cpu], "채점기와 장비 구성이 다릅니다.")
    return raw


def server(media, target, edition, image, number=55):
    spec = selected(number).release
    return server_files(media, target, edition, image, number, spec)


def server_files(media, target, edition, image, number, spec):
    """Validate one existing server against its own release, independent of the guide edition."""
    _require(spec is catalog.SERIES[number], "서버 원본과 선택한 판이 다릅니다.")
    archive = catalog.install(edition, target, number)
    compact = f"Autograde-Compact-{edition}-{target}.zip"
    names = {
        compact,
        "Autograde-Setup.pyz",
        "Autograde-Operate.pyz",
        "START.html",
        "OPERATE.html",
        "OPERATE.md",
        "NOTICES.txt",
        "README.md",
        "review.json",
        "SHA256SUMS",
    }
    files = members(
        catalog.source(media, archive, number),
        spec.DELIVERIES[archive],
        names,
        150 << 20,
    )
    pins = {
        name: pin
        for pin, name in (
            line.split("  ")
            for line in catalog.reference(f"compact{number}/SHA256SUMS").decode().splitlines()
        )
    }
    _require(
        digest(files[compact]) == pins[compact]
        and digest(files["Autograde-Setup.pyz"]) == spec.SETUP_PIN
        and digest(files["Autograde-Operate.pyz"]) == spec.OPERATIONS_PIN,
        "내부 서버 파일이 다릅니다.",
    )
    files["START.html"] = pages.setup(files["START.html"], image)
    files["SHA256SUMS"] = sums(files)
    return files


def assemble(media, target, edition, number=55):
    board = selected(number)
    version = board.release.VERSION
    seat_zip = f"Autograde-Seats-{version}"
    _require(
        target in guide.TARGETS and edition in guide.EDITIONS,
        "장비와 설치판을 확인하세요.",
    )
    cpu = target.split("-")[1]
    image = f"docker.io/library/autograde-kit-python-312-{IMAGES[cpu][:16]}@sha256:{IMAGES[cpu]}"
    name = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    seats = members(
        media / seat_zip / (seat_zip + ".zip"),
        SEATS[number],
        {seat_zip + ".pyz", "START.html", "SHA256SUMS"},
        256 << 10,
    )
    first = checked(
        media / f"Autograde-Guide-{version}/START.html", board.guide, 64 << 10
    )
    files = {
        "START.html": guide.render(target, edition, image, number=number),
        "classroom/START.html": pages.first_class(first, edition, number=number),
        name: grader(media, cpu),
        **{"seats/" + k: v for k, v in seats.items()},
        **{"server/" + k: v for k, v in server(media, target, edition, image, number).items()},
    }
    config = {
        "target": target,
        "edition": edition,
        "release": version,
        "grader": name,
        "runner_image": image,
        "files": {k: [len(v), digest(v)] for k, v in sorted(files.items())},
    }
    template = checker_template(number)
    files["check.py"] = pages.once(
        template, "SPEC = None", "SPEC = " + repr(config)
    ).encode()
    compile(files["check.py"], "check.py", "exec", dont_inherit=True)
    files["SHA256SUMS"] = sums(files)
    return files


def checker_template(number):
    version = selected(number).release.VERSION
    return checker_source(number, version)


def checker_source(number, version):
    _require(catalog.version(number) == version, "설치 점검기와 선택한 판이 다릅니다.")
    template = _read(HERE / "check.py", 64 << 10).decode()
    return template.replace(VERSION, version).replace("ag55-", f"ag{number}-")


class HashWriter:
    """Use the same forward-only ZIP writer to copy and to reproduce a digest."""

    def __init__(self, output=None):
        self.output = output
        self.digest = sha256()
        self.size = 0

    def write(self, block):
        if self.output is not None:
            _require(self.output.write(block) == len(block), "쓰기 실패")
        self.digest.update(block)
        self.size += len(block)
        return len(block)

    def flush(self):
        if self.output is not None:
            self.output.flush()


def serialize(files, destination=None):
    writer = HashWriter(destination)
    with ZipFile(writer, "w") as z:
        for name, data in sorted(files.items()):
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            # Compact and grader are already compressed.
            z.writestr(item, data)
    return writer.digest.hexdigest(), writer.size


def output_zip(path, files):
    with receive._file(path) as stream:
        serialize(files, stream)
        os.fsync(stream.fileno())


def review_zip(path, files):
    with _regular(path) as (stream, size):
        _require(0 < size <= 200 << 20, "키트의 크기를 확인하세요.")
        pin = file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with ZipFile(stream) as z:
            _require(
                z.namelist() == sorted(files) and not z.comment,
                "키트 파일 목록을 확인하세요.",
            )
            for item in z.infolist():
                data = files[item.filename]
                _require(
                    item.file_size == len(data) == item.compress_size
                    and not item.compress_type
                    and item.external_attr == 0o100600 << 16,
                    "키트 파일 형식이 다릅니다.",
                )
                with z.open(item) as file:
                    _require(
                        file_digest(file, "sha256").hexdigest() == digest(data),
                        "키트 파일을 다시 확인하세요.",
                    )
        # Verify all bytes including ZIP metadata, prepended/trailing bytes and archive ordering.
        _require(serialize(files) == (pin, size), "키트 원문과 다릅니다.")
    return {"sha256": pin, "bytes": size}


def build(media, output, *, target=None, edition=None, with_update=False, check=False, number=55):
    from scripts.classroom55.selector import render

    board = selected(number)
    spec = board.release
    intake = f"Autograde-Intake-{spec.VERSION}"
    media, output = _cli_path(media), _cli_path(output)
    _require(
        (target is None or target in guide.TARGETS)
        and (edition is None or edition in guide.EDITIONS),
        "대상 장비 또는 판이 올바르지 않습니다.",
    )
    records = {}

    def process(folder):
        def publish(name, raw):
            if not check:
                receive._write(folder / name, raw)
            _require(
                _read(folder / name, len(raw)) == raw, "안내 또는 갱신 파일이 다릅니다."
            )
            return {"bytes": len(raw), "sha256": digest(raw)}

        for host in [target] if target else guide.TARGETS:
            for variant in [edition] if edition else guide.EDITIONS:
                filename = f"Autograde-Classroom-{spec.VERSION}-{variant}-{host}.zip"
                files = assemble(media, host, variant, number)
                if not check:
                    output_zip(folder / filename, files)
                identity = review_zip(folder / filename, files)
                records[filename] = dict(
                    **identity,
                    target=host,
                    edition=variant,
                    kind="install",
                    source=spec.DELIVERIES[catalog.install(variant, host, number)],
                    grader=GRADERS[host.split("-")[1]],
                )
                del files
        if with_update:
            for kind, name, path, pin in (
                (
                    "update",
                    spec.UPDATE,
                    catalog.source(media, spec.UPDATE, number),
                    spec.DELIVERIES[spec.UPDATE],
                ),
                (
                    "intake",
                    intake + ".zip",
                    media / intake / (intake + ".zip"),
                    board.intake,
                ),
            ):
                records[name] = dict(
                    kind=kind, **publish(name, checked(path, pin, 32 << 20))
                )
        manifest = {
            "release": spec.VERSION,
            "production_approved": False,
            "signed": False,
            "internal_only": True,
            "files": records,
        }
        publish(
            "manifest.json",
            (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode(),
        )
        publish("START.html", render(records, number=number))
        pins = {k: v["sha256"] for k, v in records.items()}
        pins.update(
            {
                name: digest(_read(folder / name, 192 << 10))
                for name in ("START.html", "manifest.json")
            }
        )
        listing = "".join(
            f"{pin}  {name}\n" for name, pin in sorted(pins.items())
        ).encode()
        publish("SHA256SUMS", listing)
        receive._directory(folder, set(pins) | {"SHA256SUMS"})
        return dict(manifest, verified=True, sums_sha256=digest(listing), checked=check)

    if check:
        return process(output)
    with receive.destination(output, HERE) as stage:
        return process(stage)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--release", dest="number", type=int, choices=tuple(SEATS), default=55)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", choices=tuple(guide.TARGETS))
    parser.add_argument("--edition", choices=tuple(guide.EDITIONS))
    parser.add_argument(
        "--with-update",
        action="store_true",
        help="Include the selected release's update and intake ZIPs",
    )
    parser.add_argument("--check", action="store_true", help="Compare without writing")
    flags = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(flags)), indent=2, sort_keys=True))
    except (OSError, ValueError, RuntimeError, BadZipFile) as error:
        parser.exit(1, f"신규 설치 키트 조립을 중단했습니다. {error}\n")
