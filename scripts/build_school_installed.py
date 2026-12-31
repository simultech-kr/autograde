"""Prepare a portable inventory reader from the deadline school's verified field inspector."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import deadlines_components as inputs, deadlines_match, build_deadlines_opening as school
from scripts.build_installed_pack import archive, BASELINE, ASSETS, catalogue
from scripts.deadlines_school import distribution
from scripts.qa_files import _cli_path, _read, _require

VERSION = school.RELEASE
RESOURCES = ROOT / "scripts/school_installed"
PROGRAM = "Installed-Pack.pyz"
FOLDER = "Autograde-Installed-Pack-" + VERSION
ZIP = FOLDER + ".zip"
ERROR = "학교 수령 도구와 포털 설치 파일, 기종별 구성 명세, 점검 도구를 확인하세요."
DEST = "원본과 별도인 새 검증 경로 또는 배포 매체의 최상위에 ZIP을 저장하세요. 기존 파일은 --check로 대조하세요."
digest = school.digest
FLAGS = dict(inputs.base.FLAGS, document_signed=False)


def _inspector(media):
    """Read the exact school ZIP and the local copy. Do not import either."""
    record = distribution._index()
    name = "site/Inspect.pyz"
    payload = _read(media / (school.FOLDER + ".zip"), 512 << 10)
    _require(VERSION == record["release"] == inputs.VERSION == "3d1ca87cd4ba"
             and digest(payload) == record["profile"]["school"]["sha256"] == school.ARCHIVE, ERROR)
    shipping = _read(media / school.FOLDER / name, 512 << 10)
    with ZipFile(BytesIO(payload)) as kit:
        _require(len(kit.namelist()) == 12 and kit.read(school.FOLDER + "/" + name) == shipping, ERROR)
    _require(digest(shipping) == record["profile"]["entries"][name] == school.INSPECTOR, ERROR)
    return shipping


def application(media):
    """Preserve the field reader and all six locked selections. Change only its entry point."""
    scanner = _inspector(media)
    with ZipFile(BytesIO(scanner)) as previous:
        parts = {name: previous.read(name) for name in previous.namelist()}
    _require(len(parts) == 21 and "__main__.py" in parts, ERROR)
    baseline = _read(ASSETS / "baseline.json", 32 << 10)
    _require(digest(baseline) == BASELINE, ERROR)
    selections = inputs.sources.select(media, json.loads(baseline))
    expected = json.dumps(selections, sort_keys=True, separators=(",", ":"))
    _require(parts["selections.py"] == ("import json\nPROFILES = json.loads(" + repr(expected) + ")\n").encode()
             and VERSION.encode() in parts["current_site.py"] and VERSION.encode() in parts["scripts/installed_pack/cli.py"], ERROR)
    parts["__main__.py"] = _read(RESOURCES / "command.py", 32 << 10)
    for filename, body in parts.items():
        compile(body, filename, "exec", dont_inherit=True)
    return archive(parts)


def reference(media, *, recompute=False):
    inv = inputs.inventory(media)
    catalog = inputs.sources.catalogue(media)
    _require(catalog == catalogue(), ERROR)
    if recompute:
        # Regenerate payload fingerprints from the pinned Mac and Ubuntu ZIPs.
        _require(digest(inputs.sources.compute(media)) == BASELINE, ERROR)
    results = {}
    for key, profile in inv["profiles"].items():
        doc = deadlines_match.installed_reference.reference(media, inv, key)
        props = {p["name"]: p["value"] for p in doc["metadata"]["properties"]}
        _require(props["autograde:release"] == VERSION
                 and props["autograde:input-bom-sha256"] == profile["bom_sha256"]
                 and props["autograde:kit-sha256"] == profile["installer_sha256"]
                 and len(set(c["purl"] for c in doc["components"])) == profile["python"] + 68, ERROR)
        results[key] = doc
    _require(len(results) == 6, ERROR)
    return dict(release=VERSION, catalogue=json.loads(catalog), expected=results)


def page(data, pin):
    content = _read(RESOURCES / "index.html", 48 << 10).decode()
    for kind in ("js", "css"):
        body = _read(RESOURCES / ("index." + kind), 64 << 10).decode().replace("\r\n", "\n").strip()
        if kind == "js":
            _require(body.count("/* MODEL */") == 1, ERROR)
            model = _read(RESOURCES / "model.js", 64 << 10).decode().replace("\r\n", "\n").strip()
            body = body.replace("/* MODEL */", model)
        _require(content.count("{{" + kind + "}}") == content.count("{{" + kind + "_hash}}") == 1, ERROR)
        content = content.replace("{{" + kind + "}}", body).replace(
            "{{" + kind + "_hash}}", b64encode(sha256(body.encode()).digest()).decode())
    _require(content.count("{{packet}}") == 1, ERROR)
    raw = json.dumps(dict(data, tool=pin), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return content.replace("{{packet}}", b64encode(raw).decode()).encode()


def files(media, *, recompute=False):
    app = application(media)
    parts = {PROGRAM: app, "START.html": page(reference(media, recompute=recompute), digest(app))}
    parts["SHA256SUMS"] = "".join(f"{digest(body)}  {name}\n" for name, body in sorted(parts.items())).encode()
    return parts


def run(media, *, check, output=None, recompute=False):
    path = media / ZIP if output is None else output
    _require(media.resolve(strict=True) == media and path.resolve() == path
             and path.parent.is_dir() and path.name == ZIP
             and (not path.is_relative_to(media) or path.parent == media)
             and (check or not os.path.lexists(path)), DEST)
    parts = files(media, recompute=recompute)
    data = archive({FOLDER + "/" + name: body for name, body in parts.items()})
    _require(len(data) <= 1 << 20, ERROR)
    if not check:
        with TemporaryDirectory(dir=path.parent, prefix=".installed-") as area:
            candidate = Path(area) / ZIP
            distribution.order.io._write(candidate, data)
            _require(_read(candidate, 1 << 20) == data, ERROR)
            distribution.order.io._publish(candidate, path)
    _require(_read(path, 1 << 20) == data, ERROR)
    return dict(name=ZIP, release=VERSION, zip_sha256=digest(data), zip_bytes=len(data),
                entries={name:digest(body) for name, body in parts.items()}, verified=True,
                inventory_sha256=inputs.INVENTORY, source_inspector_sha256=school.INSPECTOR,
                payloads_recomputed=recompute, **FLAGS)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--recompute", action="store_true")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--check", action="store_true")
    options = cli.parse_args()
    os.umask(0o077)
    try:
        result = run(options.media, check=options.check, output=options.output, recompute=options.recompute)
    except (KeyError, ValueError, OSError, BadZipFile, TarError, RuntimeError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
    sys.stdout.buffer.write(distribution.receipt.encode(result))
