"""A post-receipt, offline school desk for signed first installations."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_desk as writer, build_service_first as first, build_service_lab as lab
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _cli_path, _read, _require

RELEASE = "81c570880dc0"
FOLDER = "Autograde-School-" + RELEASE
ARCHIVE = "786669b14b334952e3793ce8a300115fee8607fd0f89319f1a757c076e533346"
FIELD = "5daf83b358c7c14b05834276a4d1c214d7fc09093c9dcee6fc05ca2fa5b482ae"
STYLE = "29fe0b135bbee38399b094aea385a0210df91266db8f666576411048eabb14c3"
ERROR = "학교 최초 설치 안내, 오프라인 점검기, 서버·좌석 점검 자료와 새 출력 경로를 확인하세요."


def digest(body):
    return sha256(body).hexdigest()


def _page():
    # Reuse the reviewed visual tokens only. This desk is opened after receipt.
    reference = _read(first.HERE / "START.html", 32 << 10).replace(b"\r\n", b"\n")
    _require(digest(reference) == STYLE, ERROR)
    css = reference.decode().split("<style>")[1].split("</style>")[0]
    page = _read(ROOT / "scripts/service_opening/START.html", 32 << 10).decode().replace("\r\n", "\n")
    return replace_once(page, "@BASE@", css.strip()).encode()


def files(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and RELEASE == lab.RELEASE == first.order.intake.RELEASE, ERROR)
    inspector = _read(media / first.order.FOLDER / first.order.TOOL, 256 << 10)
    _require(digest(inspector) == first.TOOL_PIN, ERROR)
    body = _read(media / lab.ZIP, lab.LIMIT)
    _require(digest(body) == FIELD, ERROR)
    result = {"START.html": _page(), "Offline-Intake.pyz": inspector}
    with ZipFile(BytesIO(body)) as archive:
        for name in ("Lab.pyz", "Seat.pyz"):
            payload = archive.read("lab/" + name)
            _require(digest(payload) == lab.PINS[name], ERROR)
            result[name] = payload
    result["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(result.items())).encode()
    return result


def _writer(payload):
    engine = _private(writer, "fc13c7a349289d6e95030541ebbda04972b281dc64002c1b11c0a405171ebf5e")
    engine.FOLDER, engine.VERSION, engine.KITS = FOLDER, RELEASE, {}
    engine.files = lambda _: payload
    return engine


def build(media, folder, *, check=False):
    payload = files(media)
    engine = _writer(payload)
    archive = engine.archive(payload)
    _require(len(archive) <= 512 << 10 and digest(archive) == ARCHIVE, ERROR)
    result = engine.build(media, folder, check=check)
    _require(result["zip_sha256"] == ARCHIVE, ERROR)
    return dict(result, orders_created=0, zip_bytes=len(archive), redistribution_approved=False,
                entries={name: digest(body) for name, body in payload.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output or args.media / FOLDER, check=args.check)
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile):
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
