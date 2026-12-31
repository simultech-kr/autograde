"""Package only the independent offline receiver, its user guide and checksums."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts import build_school_dispatch as kit
from scripts.qa_files import _cli_path, _read, _require


def package(media, output, *, check=False):
    folder = media / kit.FOLDER
    _require(output.is_absolute() and output.suffix == ".zip" and output.resolve() == output
             and output.parent.is_dir() and not output.is_relative_to(folder)
             and (not output.is_relative_to(media) or output == media / (kit.FOLDER + ".zip"))
             and (check or not os.path.lexists(output)), kit.ERROR)
    result = kit.tool(media, folder, check=True)
    files = {name: _read(folder / name, 512 << 10) for name in (kit.TOOL, "README.md", "SHA256SUMS")}
    sums = "".join(f"{kit.order.digest(files[name])}  {name}\n" for name in ("README.md", kit.TOOL)).encode()
    _require(sums == files["SHA256SUMS"] and kit.order.digest(sums) == result["sums_sha256"]
             and kit.order.digest(files[kit.TOOL]) == result["tool_sha256"], kit.ERROR)
    contents = {"tool/" + name: body for name, body in files.items()}
    raw = kit._bundle(contents)
    with ZipFile(BytesIO(raw)) as archive:
        _require(sorted(archive.namelist()) == sorted(contents)
                 and all(archive.read(n) == b for n, b in contents.items()), kit.ERROR)
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".receiver-") as tmp:
            stage = Path(tmp) / "archive.zip"
            kit.order.io._write(stage, raw)
            _require(_read(stage, 1 << 20) == raw, kit.ERROR)
            kit.order.io._publish(stage, output)
    _require(_read(output, 1 << 20) == raw, kit.ERROR)
    return dict(result, action="archive", zip_bytes=len(raw), zip_sha256=kit.order.digest(raw),
                includes_order=False, includes_grader=False, includes_server=False, verified=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        record = package(args.media, args.output, check=args.check)
    except (KeyError, OSError, ValueError, RuntimeError, BadZipFile):
        parser.error(kit.ERROR)
    print(json.dumps(record, sort_keys=True, indent=2))
