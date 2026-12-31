"""Build or verify the standalone on-site operator checklist for the reviewed gradebook release."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

VERSION = "abc69d6ee0b9"
FOLDER = "Autograde-Portal-Site-Check-" + VERSION
COMMAND = "check_gradebook_site.py"
PIN = "e650c32942d30b958a6e4b86fda8097d575caa49ce885e52a0a292c7b311e58b"
ERROR = "기관 현장 점검 도구의 버전과 검사 파일을 확인하세요."


def files():
    script = _read(ROOT / "scripts" / COMMAND, 32 << 10)
    _require(sha256(script).hexdigest() == PIN, ERROR)
    base = ROOT / "scripts/gradebook_site"
    page = _read(base / "index.html", 32 << 10).decode().replace("@PIN@", PIN).replace("@VERSION@", VERSION)
    for name, label in [("style.css", "STYLE"), ("app.js", "APP")]:
        text = _read(base / name, 64 << 10).decode().replace("@VERSION@", VERSION).replace("\r\n", "\n")
        pin = b64encode(sha256(text.encode()).digest()).decode("ascii")
        for marker, value in [(f"@{label}@", text), (f"@{label}_HASH@", pin)]:
            _require(page.count(marker) == 1, ERROR)
            page = page.replace(marker, value)
    payloads = {"START.html": page.encode(), COMMAND: script}
    payloads["SHA256SUMS"] = "".join(f"{sha256(body).hexdigest()}  {name}\n"
                                      for name, body in sorted(payloads.items())).encode()
    return payloads


def build(folder, *, check=False):
    _require(folder.is_absolute() and folder.name == FOLDER and folder.parent.resolve(strict=True) == folder.parent,
             ERROR)
    expected = files()
    zip_path = folder.with_suffix(".zip")
    if not check:
        _require(not os.path.lexists(zip_path), ERROR)
        folder.mkdir(mode=0o700)
        for name, body in expected.items():
            _write(folder / name, body)
    _require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == expected.keys()
             and all(_read(folder / name, len(buf)) == buf for name, buf in expected.items()), ERROR)
    stream = BytesIO()
    with ZipFile(stream, "w") as package:
        for name, body in sorted(expected.items()):
            item = ZipInfo(FOLDER + "/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            package.writestr(item, body)
    raw = stream.getvalue()
    if not check:
        _write(zip_path, raw)
    _require(_read(zip_path, len(raw)) == raw, ERROR)
    return dict(verified=True, production_approved=False, release=VERSION, cli_sha256=PIN,
                zip_sha256=sha256(raw).hexdigest(), sums_sha256=sha256(expected["SHA256SUMS"]).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        data = build(args.output, check=args.check)
    except (OSError, ValueError):
        parser.error(ERROR)
    print(json.dumps(data, sort_keys=True, indent=2))
