"""Package the resumable school intake using only the already reviewed status checker."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts.qa_files import _cli_path, _read, _require
from scripts.school_ledger import bundle, gate

RELEASE = bundle.kit.receipt.VERSION
NAME = "School-Intake.pyz"
ZIP = "Autograde-School-Intake-" + RELEASE + ".zip"
SOURCE = "ff971b46e0f3b6fd01023d0b57bd404aae90b1d70af031a69d95b2210a20e4a7"
TOOL = "00f4b0b038e72167224689c03ce40368f89aff8ab4cdea61279b1cdc1baca4f1"
ERROR = "이전 확인 도구와 보관 원본, 학교용 안내서, 출력 경로를 확인하세요."
digest = bundle.kit.order.digest


def modules(media):
    prior = media / bundle.ZIP
    proof = bundle.build(media, prior, check=True)
    raw = _read(prior, 1 << 20)
    _require(digest(raw) == proof["zip_sha256"] == SOURCE, ERROR)
    with ZipFile(BytesIO(raw)) as archive:
        tool = archive.read("tool/" + bundle.NAME)
    _require(digest(tool) == proof["tool_sha256"] == TOOL, ERROR)
    with ZipFile(BytesIO(tool)) as z:
        files = {n: z.read(n) for n in z.namelist()}
    # The embedded inputs, manifest, signature and snapshot checks remain byte-identical.
    entry = b"from gate import main\n"
    _require(files["__main__.py"].count(entry) == 1 and "desk.py" not in files, ERROR)
    files["__main__.py"] = files["__main__.py"].replace(entry, b"from desk import main\n")
    files["desk.py"] = _read(HERE / "desk.py", 64 << 10)
    for name, code in files.items():
        compile(code, name, "exec", dont_inherit=True)
    return files


def build(media, output, *, check=False):
    _require(output.is_absolute() and output.resolve() == output and output.suffix == ".zip"
             and not media.is_relative_to(output) and
             (not output.is_relative_to(media) or output == media / ZIP), ERROR)
    code = modules(media)
    tool = bundle.kit._bundle(code)
    page = _read(HERE / "START.html", 128 << 10)
    marker = b"{{TOOL_SHA256}}"
    _require(page.count(marker) == 1, ERROR)
    files = {NAME: tool, "START.html": page.replace(marker, digest(tool).encode())}
    files["SHA256SUMS"] = "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    entries = {"tool/" + k: v for k, v in files.items()}
    raw = bundle.kit._bundle(entries)
    with ZipFile(BytesIO(raw)) as archive:
        _require(sorted(archive.namelist()) == sorted(entries)
                 and all(archive.read(k) == body for k, body in entries.items()), ERROR)
    if not check:
        gate.publish(output, raw)
    _require(_read(output, 1 << 20) == raw, ERROR)
    return dict(ok=True, release=RELEASE, zip_sha256=digest(raw), zip_bytes=len(raw), source_sha256=SOURCE,
                tool_sha256=digest(tool), guide_sha256=digest(files["START.html"]), includes_order=False,
                includes_ledger=False, **bundle.kit.receipt.FLAGS)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    try:
        bundle.kit.offline.intake.environment()
        result = build(**vars(options))
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile, bundle.kit.TarError):
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True))
