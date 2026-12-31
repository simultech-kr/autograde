"""Build one .61 internal classroom archive on demand, or verify all inputs without writing six ZIPs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom55 as common
from scripts.classroom55 import pages
from scripts.classroom_trial import GRADERS, IMAGES
from scripts.delivery_signature import verify as delivery
from scripts.institution_receiving import receive
from scripts.portal_intake import catalog
from scripts.portal_update import ide_release as release
from scripts.qa_files import _cli_path, _read, _require

NUMBER = 61
VERSION = release.VERSION
BASENAME = f"Autograde-Classroom-{VERSION}"
SEATS = f"Autograde-Seats-{VERSION}"
SEAT_PIN = "133489c21984c4d3901ed1857d192baaee0143fa42685c161c6ec22db2c3c29a"
DELIVERY_PIN = "a2d9d0b774f9e415f703efedaa2e5a305c6898f3f6dd168a5f11e00e131ca9aa"
DELIVERY = ROOT / "scripts/classroom55/receipt/delivery61.json"
TARGETS = catalog.intake.TARGETS
EDITIONS = catalog.intake.EDITIONS


def filename(target, edition):
    _require(target in TARGETS and edition in EDITIONS, "장비와 로그인 방식을 확인하세요.")
    return f"{BASENAME}-{edition}-{target}.zip"


def image_for(target):
    _require(target in TARGETS, "설치 대상 장비를 확인하세요.")
    pin = IMAGES[target.split("-")[1]]
    return f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"


def components(media, target, edition):
    """Use the exact released ZIPs. Only the setup form and its checksum list are adapted."""
    filename(target, edition)
    base = _cli_path(media)
    cpu = target.split("-")[1]
    seats = common.members(
        base / SEATS / (SEATS + ".zip"), SEAT_PIN,
        {SEATS + ".pyz", "START.html", "PAIR.html", "SHA256SUMS"}, 256 << 10,
    )
    image = image_for(target)
    server = common.server_files(base, target, edition, image, NUMBER, release)
    return {
        f"grader/Autograde-Python-Grader-linux-{cpu}.pyz": common.grader(base, cpu),
        **{"server/" + name: data for name, data in server.items()},
        **{"seats/" + name: data for name, data in seats.items()},
    }


def assemble(media, target, edition):
    from scripts.classroom61 import lesson, start

    files = components(media, target, edition)
    image = image_for(target)
    files["START.html"] = start.render(target, edition, image)
    files["classroom/START.html"] = lesson.render(edition)
    grader, = (name for name in files if name.startswith("grader/"))
    config = dict(target=target, edition=edition, release=VERSION, grader=grader, runner_image=image,
                  files={name: [len(data), common.digest(data)] for name, data in sorted(files.items())})
    checker = common.checker_source(NUMBER, VERSION)
    files["check.py"] = pages.once(checker, "SPEC = None", "SPEC = " + repr(config)).encode()
    compile(files["check.py"], "check.py", "exec", dont_inherit=True)
    files["SHA256SUMS"] = common.sums(files)
    return files


class ChunkDigests:
    """Measure the receiver's chunk boundaries while writing the actual ZIP stream."""
    def __init__(self):
        self.full = []
        self.tail = sha256()
        self.used = 0

    def write(self, data):
        rest = memoryview(data)
        while rest:
            piece = rest[:delivery._CHUNK - self.used]
            self.tail.update(piece)
            self.used += len(piece)
            rest = rest[len(piece):]
            if self.used == delivery._CHUNK:
                self.full.append(self.tail.hexdigest())
                self.tail = sha256()
                self.used = 0
        return len(data)

    def flush(self):
        # The stream updates digests directly, with no pending writes.
        pass

    def chunks(self):
        return self.full + ([self.tail.hexdigest()] if self.used else [])


def describe(target, edition, files):
    name = filename(target, edition)
    chunks = ChunkDigests()
    pin, size = common.serialize(files, chunks)
    _require(0 < size <= 200 << 20, "설치 ZIP 크기를 확인하세요.")
    members = {key: common.digest(data) for key, data in sorted(files.items())}
    cpu = target.split("-")[1]
    server = catalog.install(edition, target, NUMBER)
    return dict(name=name, target=target, edition=edition, sha256=pin, bytes=size,
                server=server, server_sha256=release.DELIVERIES[server],
                grader_sha256=GRADERS[cpu], runner_image=image_for(target),
                seats_sha256=SEAT_PIN, members=members, chunks=chunks.chunks())


def inventory(media):
    """Compute the same forward-only ZIP stream one variant at a time, with no on-disk copies."""
    archives = []
    for target in TARGETS:
        for edition in EDITIONS:
            archives.append(describe(target, edition, assemble(media, target, edition)))
    return dict(release=VERSION, internal_only=True, production_approved=False, signed=False, archives=archives)


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("ascii")


def delivery_row(row):
    return dict(name=row["name"], release=VERSION, audience="institution", size=row["bytes"],
                sha256=row["sha256"], chunks=row["chunks"])


def approved_bytes(row):
    """Refuse local source drift, including a changed guide or ZIP serialization."""
    raw = common.checked(DELIVERY, DELIVERY_PIN, 16 << 10)
    _require(delivery._select(raw, row["name"], "institution") == delivery_row(row),
             "선택한 설치본과 수령 도구에 등록한 배포 정보가 다릅니다.")


def delivery_bytes(report):
    rows = [delivery_row(r) for r in sorted(report["archives"], key=lambda r: r["name"])]
    _require([r["name"] for r in rows] == sorted(filename(t, e) for t in TARGETS for e in EDITIONS),
             "검토 대상 설치본 6종을 모두 확인하세요.")
    raw = encode(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows))
    delivery._select(raw, rows[0]["name"], "institution")
    return raw


def build(media, output, target, edition, *, check=False):
    filename(target, edition)
    protected = (SEATS, f"Autograde-Server-{VERSION}", "Autograde-Practice-R10.49.55")
    source, dest = locations(media, output, protected, check)
    files = assemble(source, target, edition)
    row = describe(target, edition, files)
    approved_bytes(row)
    return publish(dest, files, row, VERSION, check)


def locations(media, output, protected, check):
    """Resolve the source and a new, non-overlapping destination before any expensive reads."""
    source, dest = _cli_path(media), _cli_path(output)
    _require(source.resolve(strict=True) == source and source.is_dir(), "원본 폴더를 확인하세요.")
    _require(dest.parent.resolve(strict=True) == dest.parent and dest.name not in ("", ".", "..") and
             not (dest == source or dest in source.parents or
                  any(dest.is_relative_to(source / item) for item in protected)),
             "원본과 분리된 새 출력 폴더를 지정하세요.")
    if not check:
        _require(not os.path.lexists(dest), "기존 폴더는 보존합니다. 새 폴더를 지정하거나 --check를 사용하세요.")
    return source, dest


def publish(dest, files, row, version, check):
    """Publish a complete private folder or re-read one without ever replacing a file."""
    name = row["name"]
    _require(Path(name).name == name and name.endswith(".zip"), "설치 파일 이름을 확인하세요.")
    manifest = encode(dict(release=version, internal_only=True, production_approved=False, signed=False,
                           archive=row))
    listing = (f"{row['sha256']}  {name}\n{common.digest(manifest)}  manifest.json\n").encode()
    expected = {name, "manifest.json", "SHA256SUMS"}

    def verify(folder):
        before = receive._directory(folder, expected)
        _require(_read(folder / "manifest.json", 64 << 10) == manifest and
                 _read(folder / "SHA256SUMS", 4096) == listing, "대조 목록이 일치하지 않습니다.")
        _require(common.review_zip(folder / name, files) == dict(sha256=row["sha256"], bytes=row["bytes"]),
                 "설치 ZIP 지문이 다릅니다.")
        _require(receive._directory(folder, expected) == before, "검사 중 폴더 내용이 바뀌었습니다.")

    if check:
        verify(dest)
    else:
        with receive.destination(dest, ROOT / "scripts") as stage:
            common.output_zip(stage / name, files)
            receive._write(stage / "manifest.json", manifest)
            receive._write(stage / "SHA256SUMS", listing)
            verify(stage)
    return dict(release=version, archive=name, sha256=row["sha256"], bytes=row["bytes"],
                verified=True, checked=check, signed=False, production_approved=False)


def guides(media, *, check=False):
    """Handouts beside the offline index, without copying a server or a grader."""
    from scripts.classroom61 import lesson

    dest = _cli_path(media) / f"Autograde-Guide-{VERSION}"
    files = {}
    for edition in EDITIONS:
        text = pages.once(lesson.render(edition).decode(),
                          'href="../START.html#classroom"', f'href="../Autograde-Start-{VERSION}.html#classroom"')
        files[edition + ".html"] = pages.once(text, "← 수업 점검으로 돌아가기", "← 수업 준비로 돌아가기").encode()
    files["SHA256SUMS"] = common.sums(files)

    def verify(folder):
        snapshot = receive._directory(folder, set(files))
        for name, data in files.items():
            _require(_read(folder / name, len(data)) == data, "첫 수업 안내 자료를 확인하세요.")
        _require(receive._directory(folder, set(files)) == snapshot, "검사 중 수업 안내가 변경되었습니다.")

    if check:
        verify(dest)
    else:
        with receive.destination(dest, ROOT / "scripts") as stage:
            for name, data in files.items():
                receive._write(stage / name, data)
            verify(stage)
    return dict(release=VERSION, checked=check, production_approved=False,
                files={name: common.digest(data) for name, data in files.items()})


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=Path)
    parser.add_argument("--catalog", action="store_true", help="Calculate all six identities without writing ZIPs")
    parser.add_argument("--guides", action="store_true", help="Build the two small guides beside the evaluation home")
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--edition", choices=EDITIONS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    selected = (args.target, args.edition, args.output)
    if args.catalog and (any(selected) or args.check or args.guides):
        parser.error("--catalog는 --media와 함께 단독으로 실행하세요.")
    if args.guides and any(selected):
        parser.error("--guides를 사용하면 원본 옆에 두 안내 파일을 만듭니다. --media를 지정하세요.")
    if not args.catalog and not args.guides and not all(selected):
        parser.error("--target, --edition과 --output을 모두 지정하세요.")
    try:
        if args.catalog:
            result = inventory(args.media)
            _require(common.digest(delivery_bytes(result)) == DELIVERY_PIN, "설치본과 수령 목록이 다릅니다.")
        elif args.guides:
            result = guides(args.media, check=args.check)
        else:
            result = build(args.media, args.output, args.target, args.edition, check=args.check)
    except ValueError as exc:
        parser.exit(1, f"조립 또는 대조를 중단했습니다. {exc}\n")
    except (OSError, RuntimeError, BadZipFile) as exc:
        parser.exit(1, f"조립 또는 대조를 중단했습니다. 원본과 출력 경로를 확인하세요. ({type(exc).__name__})\n")
    print(encode(result).decode(), end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
