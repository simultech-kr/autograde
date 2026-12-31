"""Reproduce the status receiver from the pinned receiver. Ship only one small ZIP."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts import build_school_dispatch as kit
from scripts.school_ledger import gate
from scripts.qa_files import _read, _cli_path, _require

PIN = "8e770be22c26a87e76a5fe2609fb2560e4797dbc526dbe838acc46ae518b71a3"
NAME = "School-Status.pyz"
ZIP = "Autograde-Dispatch-Status-" + kit.receipt.VERSION + ".zip"


def inputs(media):
    receiver, config, base, supplement = kit.inputs(media)
    _require(kit.order.digest(receiver) == PIN and _read(media / kit.FOLDER / kit.TOOL, 512 << 10) == receiver,
             kit.ERROR)
    return base, supplement, config, _read(kit.SOURCES / "start.html", 64 << 10).decode(), PIN


def build(media, output, *, check=False):
    _require(output.is_absolute() and output.resolve() == output and output.suffix == ".zip"
             and not media.is_relative_to(output)
             and (not output.is_relative_to(media) or output == media / ZIP), kit.ERROR)
    args = inputs(media)
    with ZipFile(BytesIO(_read(media / kit.FOLDER / kit.TOOL, 512 << 10))) as z:
        modules = {n: z.read(n) for n in z.namelist() if n != "__main__.py"}
    modules.update({n: _read(HERE / n, 64 << 10) for n in ("gate.py", "status.py")})
    modules["__main__.py"] = (
        "import sys\ntry:\n    from gate import main\nexcept ImportError:\n"
        "    sys.exit('Python 3.12 전체 패키지와 발급 확인 도구를 확인하세요.')\n"
        f"raise SystemExit(main(*{args!r}))\n").encode()
    for name, raw in modules.items():
        compile(raw, name, "exec", dont_inherit=True)
    tool = kit._bundle(modules)
    files = {NAME: tool, "README.md": _read(HERE / "README.md", 32 << 10)}
    files["SHA256SUMS"] = "".join(f"{kit.order.digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    contents = {"tool/" + k: v for k, v in files.items()}
    raw = kit._bundle(contents)
    with ZipFile(BytesIO(raw)) as z:
        _require(sorted(z.namelist()) == sorted(contents)
                 and all(z.read(k) == v for k, v in contents.items()), kit.ERROR)
    if not check:
        gate.publish(output, raw)
    _require(_read(output, 1 << 20) == raw, kit.ERROR)
    return dict(ok=True, release=kit.receipt.VERSION, zip_sha256=kit.order.digest(raw),
                tool_sha256=kit.order.digest(tool), zip_bytes=len(raw), receiver_sha256=PIN,
                includes_order=False, includes_ledger=False, **kit.receipt.FLAGS)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    try:
        kit.offline.intake.environment()
        result = build(**vars(options))
    except (OSError, KeyError, ValueError, RuntimeError, kit.TarError, kit.BadZipFile):
        parser.error(kit.ERROR)
    print(json.dumps(result, sort_keys=True))
