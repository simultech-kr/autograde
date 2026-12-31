"""Issue the second Ubuntu transfer checker independently from the original receipt format."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_transfer_check as first
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

KIT = "Autograde-Ubuntu-Transfer-2"
DOC = ROOT / "docs/operations/ubuntu-transfer-review.md"


def tool():
    sources = dict(first.SOURCES)
    sources["transfer_check.py"] = sources.pop("__main__.py")
    folder = ROOT / "scripts/portal_installer"
    files = {}
    sources.update({"__main__.py": folder / "transfer_review.py",
                    "transfer_publications.py": folder / "transfer_publications.py"})
    for name, path in sources.items():
        files[name] = _read(path, 128 << 10)
        compile(files[name], name, "exec", dont_inherit=True)
    return first._archive(files)


def package():
    contents = {first.TOOL: tool(), "README.md": _read(DOC, 64 << 10)}
    contents["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                      for name, data in sorted(contents.items())).encode()
    return first._archive(contents, KIT + "/")


def publish(media, target, verify):
    _require(target.suffix == ".zip" and target.parent.resolve(strict=True) == target.parent, "Check output location")
    first.releases(media)
    expected = package()
    if not verify:
        _require(not os.path.lexists(target), "Use a new output file")
        _write(target, expected)
    _require(_read(target, len(expected)) == expected, "Check second edition ZIP")
    return sha256(expected).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    os.umask(0o077)
    target = args.output or args.verify
    print(publish(args.media, target, args.verify is not None), "", target.name)


if __name__ == "__main__":
    main()
