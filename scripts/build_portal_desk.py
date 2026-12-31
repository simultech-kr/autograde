"""Build one customer tool ZIP. Server media and publisher keys travel separately."""
import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.field_review.desk_site import adapt
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_desk.commands import commands
from scripts.qa_files import _cli_path, _read, _require

VERSION = "e0d6c0c18db4"
FOLDER = "Autograde-Portal-Desk-" + VERSION
ERROR = "현재판 인수·현장 점검 2판·설치 중단 도구의 ZIP과 출력 경로를 확인하세요."
ASSETS = ROOT / "scripts/portal_desk"
# Whole ZIPs are fixed by the independent intake, R2, and installation checks.
# Never enumerate the media root or execute files read from it.
KITS = {
    "intake": ("Autograde-Portal-Intake-" + VERSION,
               "77155c4bc42ef3919dbbdf8b72490961180c18e69bde420146071779b5f17540",
               ("delivery.json", "Update-Intake.pyz")),
    "site": ("Autograde-Portal-Site-Check-" + VERSION + "-r2",
             "3b15f5399137f5f3a6bef73b2ddd9bcbfac17915d4c248b354a10fa6d24d3812",
             ("check_readiness_site.py", "START.html")),
    "help": ("Autograde-Portal-Install-Check-" + VERSION,
             "c1ce0a480292e23c0beb9d04880980f6a751cb5cea4f6bc51e9bebaa7df87f35",
             ("Install-Check.pyz", "START-HERE.md")),
}


def start():
    html = _read(ASSETS / "start.html", 32 << 10).decode()
    for name, token in (("desk.css", "STYLE"), ("desk.js", "SCRIPT")):
        text = _read(ASSETS / name, 32 << 10).decode().replace("\r\n", "\n")
        if token == "SCRIPT":
            _require(text.count("@COMMANDS@") == 1, ERROR)
            text = text.replace("@COMMANDS@", json.dumps(commands(), ensure_ascii=False, sort_keys=True))
        digest = b64encode(sha256(text.encode()).digest()).decode()
        for marker, value in ((f"@{token}@", text), (f"@{token}_HASH@", digest)):
            _require(html.count(marker) == 1, ERROR)
            html = html.replace(marker, value)
    return html.replace("@VERSION@", VERSION).encode()


def files(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), ERROR)
    payload = {}
    for area, (folder, digest, members) in KITS.items():
        raw = _read(media / (folder + ".zip"), 128 << 10)
        _require(sha256(raw).hexdigest() == digest, ERROR)
        with ZipFile(BytesIO(raw)) as package:
            for name in members:
                body = package.read(folder + "/" + name)
                payload[area + "/" + name] = adapt(body) if area == "site" and name == "START.html" else body
    payload["Start.py"] = _read(ASSETS / "start.py", 8 << 10)
    payload["START.html"] = start()
    payload["SHA256SUMS"] = "".join(
        f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(payload.items())).encode()
    return payload


def archive(payload):
    stream = BytesIO()
    with ZipFile(stream, "w") as package:
        for name, data in sorted(payload.items()):
            info = ZipInfo(FOLDER + "/" + name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            package.writestr(info, data)
    return stream.getvalue()


def verify(folder, payload):
    _require(folder.resolve(strict=True) == folder and folder.is_dir(), ERROR)
    root = {name.split("/")[0] for name in payload}
    _require(set(os.listdir(folder)) == root, ERROR)
    for name in root - payload.keys():
        child = folder / name
        _require(child.resolve(strict=True) == child and child.is_dir()
                 and set(os.listdir(child)) == {k.split("/")[1] for k in payload if k.startswith(name + "/")}, ERROR)
    for name, body in payload.items():
        _require(_read(folder / name, len(body)) == body, ERROR)


def build(media, folder, *, check=False):
    _require(folder.is_absolute() and folder.name == FOLDER and folder.parent.resolve(strict=True) == folder.parent
             and (folder.parent == media or not folder.is_relative_to(media)), ERROR)
    payload = files(media)
    raw = archive(payload)
    bundle = folder.with_suffix(".zip")
    if not check:
        _require(not os.path.lexists(folder) and not os.path.lexists(bundle), ERROR)
        with TemporaryDirectory(prefix=".ag-desk-", dir=folder.parent) as temp:
            stage = Path(temp) / FOLDER
            stage.mkdir(mode=0o700)
            for area in KITS:
                (stage / area).mkdir(mode=0o700)
            for name, data in payload.items():
                _write(stage / name, data)
            verify(stage, payload)
            sibling = stage.with_suffix(".zip")
            _write(sibling, raw)
            _require(_read(sibling, len(raw)) == raw, ERROR)
            _publish(stage, folder)
            _publish(sibling, bundle)
    verify(folder, payload)
    _require(_read(bundle, len(raw)) == raw, ERROR)
    return dict(verified=True, release=VERSION, tool_files=len(payload), includes_server=False,
                production_approved=False, delivery_signature_checked=False, installed=False,
                zip_sha256=sha256(raw).hexdigest(), sums_sha256=sha256(payload["SHA256SUMS"]).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output, check=args.check)
    except (OSError, ValueError, RuntimeError, KeyError):
        cli.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
