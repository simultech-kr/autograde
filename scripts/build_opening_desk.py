"""Make one institution handover ZIP. Does not issue an order or include any school data."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_inspection_desk as previous, build_portal_desk as writer
from scripts.build_gradebook_delivery import _private
from scripts.opening import entry, pages
from scripts.qa_files import _cli_path, _read, _require


RELEASE = previous.desk.VERSION
FOLDER = "Autograde-School-" + RELEASE
REVIEWED = "9364c04cd21b075ad9fd7a3f0ff37827a79e3b26557049fb6c096c4ec9b9a27e"
ERROR = "검증한 설치 도우미·오프라인 인수 도구·첫 수업 안내 파일과 출력 폴더를 확인하세요."


def files(media):
    reference = previous.build(media, media / previous.FOLDER, check=True)
    archive = _read(media / (previous.FOLDER + ".zip"), 512 << 10)
    _require(reference["zip_sha256"] == REVIEWED == previous.digest(archive), ERROR)
    with ZipFile(BytesIO(archive)) as z:
        payload = {name.removeprefix(previous.FOLDER + "/"): z.read(name) for name in z.namelist()}
    del payload["SHA256SUMS"]
    payload["prepare.html"] = pages.prepare(payload["START.html"])
    payload["START.html"] = pages.opening()
    payload["site/START.html"] = pages.field(payload["site/START.html"])
    payload.update(entry.intake(media))
    _require(len(payload) == 11 and previous.digest(payload["site/Inspect.pyz"]) == reference["inspector_sha256"], ERROR)
    payload["SHA256SUMS"] = "".join(f"{previous.digest(data)}  {name}\n" for name, data in sorted(payload.items())).encode()
    return payload


def build(media, folder, *, check=False):
    payload = files(media)
    output = _private(writer, "fc13c7a349289d6e95030541ebbda04972b281dc64002c1b11c0a405171ebf5e")
    output.FOLDER, output.VERSION = FOLDER, RELEASE
    output.KITS = previous.desk.KITS
    output.files = lambda _: payload
    result = output.build(media, folder, check=check)
    return dict(result, orders_created=0, previous=REVIEWED, zip_bytes=len(output.archive(payload)),
                entries={name: sha256(body).hexdigest() for name, body in payload.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        report = build(args.media, args.output, check=args.check)
    except (OSError, ValueError, RuntimeError, KeyError):
        parser.error(ERROR)
    print(json.dumps(report, sort_keys=True, indent=2))
