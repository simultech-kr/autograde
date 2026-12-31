"""Build a separate lab ZIP for an existing school's verified maintenance transition."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_service_kit as kit, build_service_lab_tools as tools, build_service_review as review
from scripts.build_readiness_update import _archive
from scripts.institution_receiving.receive import _publish, _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.service_lab import page

RELEASE = tools.RELEASE
MANIFESTS = tools.MANIFESTS
ZIP = "Autograde-Service-Lab-" + RELEASE + ".zip"
LIMIT = 4 << 20
ERROR = "기존 학교판과 갱신판 자료, 점검기 지문, 비어 있는 출력 경로를 확인하세요."
PINS = {
    "Lab.pyz": "ad1dc8429ff53a4abc21ac06e8ae1533dd44f70c857de411a5178baacc024acb",
    "Seat.pyz": "5e6b8d15e8832b30674b167d5692fd7cfa790d96776177e38181084fb9fa622e",
    "Review.html": "98bca3d15d75cc4f042b603ee02ac11bc7351e94889e6a978dbb6c8170cc5a11",
}
KITS = {
    "standard": "708d618060305c9888145328cacad1a8118066f47393e829b00906949241a6cd",
    "google": "38aa269ac09d00f15c45932388a82ae9f336832283f1ed523dd45a581d6403e8",
}


def digest(body):
    return sha256(body).hexdigest()


def contents(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media
             and kit.release.COMMITS[1][:12] == page.PREVIOUS
             and kit.release.COMMITS[2][:12] == RELEASE, ERROR)
    comparison = _read(media / review.NAME, 128 << 10)
    _require(comparison == review.page(media), ERROR)
    options = {}
    for ed, pin in KITS.items():
        name = kit.name(ed) + ".zip"
        body = _read(media / name, kit.MAX)
        _require(digest(body) == pin, ERROR)
        options[ed] = dict(bytes=len(body), filename=name, sha256=pin)
    lab, seat = tools.tools(media)
    core = {"Lab.pyz": lab, "Seat.pyz": seat, "Review.html": comparison}
    _require({k: digest(v) for k, v in core.items()} == PINS, ERROR)
    entries = {"lab/" + key: body for key, body in core.items()}
    entries["lab/START.html"] = page.render(media, RELEASE, options, PINS, MANIFESTS)
    boms = tools.input_boms(media)
    expected = {ed + "-" + target for ed in KITS for target in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")}
    _require(set(boms) == expected and {k: digest(v) for k, v in boms.items()} == tools.BOM_PINS, ERROR)
    entries.update({"sbom/" + key + ".cdx.json": body for key, body in boms.items()})
    entries["README.txt"] = _read(page.HERE / "README.txt", 16 << 10).replace(b"\r\n", b"\n")
    entries["SHA256SUMS"] = "".join(f"{digest(raw)}  {k}\n" for k, raw in sorted(entries.items())).encode()
    return entries


def build(media, output, *, check=False):
    _require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
             and output.name == ZIP and (check or not os.path.lexists(output)), ERROR)
    files = contents(media)
    raw = _archive(files)
    _require(0 < len(raw) <= LIMIT, ERROR)
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".lab-") as stage:
            temp = Path(stage) / ZIP
            _write(temp, raw)
            _require(_read(temp, LIMIT) == raw, ERROR)
            _publish(temp, output)
    _require(_read(output, LIMIT) == raw, ERROR)
    return dict(source=page.PREVIOUS, release=RELEASE, zip_sha256=digest(raw), zip_bytes=len(raw),
                lab_sha256=PINS["Lab.pyz"], seat_sha256=PINS["Seat.pyz"], page_sha256=digest(files["lab/START.html"]),
                review_sha256=PINS["Review.html"], kits=KITS, input_boms=tools.BOM_PINS, entries=len(files),
                production_approved=False, redistribution_approved=False, verified=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.media, args.output or args.media / ZIP, check=args.check), sort_keys=True))
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, BadZipFile):
        cli.error(ERROR)
