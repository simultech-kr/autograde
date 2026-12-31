"""Build the read-only queue observer for the two d833beb51633 Ubuntu portal packages."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_compact_portal import archive
from scripts.institution_receiving.receive import _write
from scripts.portal_installer.field_queue import VERSION
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Queue-" + VERSION
TOOL = NAME + ".pyz"
GUIDE = ROOT / "docs/operations/field-queue.md"
MODULES = ("qa_files", "delivery_signature/verify", "portal_installer/field_identity",
           "portal_installer/field_queue", "portal_setup/queue_db", "portal_setup/queue_page")


def program():
    files = {"__main__.py": b"from scripts.portal_installer.field_queue import main\nraise SystemExit(main())\n"}
    for module in MODULES:
        path = Path("scripts") / (module + ".py")
        source = _read(ROOT / path, 64 << 10)
        if module == "portal_setup/queue_page":
            # This renderer is also shipped in a sealed older kit. Bind only this copy.
            marker = b'_RELEASE = "R10.49.62"'
            _require(source.count(marker) == 1, "Review the report version")
            source = source.replace(marker, f'_RELEASE = "{VERSION}"'.encode())
        files[path.as_posix()] = source
        for parent in path.parents:
            if parent != Path("."):
                files[(parent / "__init__.py").as_posix()] = b""
    for filename, body in files.items():
        compile(body, filename, "exec")
    return archive(files)


def package():
    files = {TOOL: program(), "README.md": _read(GUIDE, 64 << 10)}
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(files.items())).encode()
    return files


def publish(directory, *, check):
    _require(directory.is_absolute() and directory.resolve(strict=True) == directory and directory.is_dir(),
             "Use an existing physical output directory")
    files = package()
    dest = directory / NAME
    if not check:
        dest.mkdir(mode=0o700)
        for name, data in files.items():
            _write(dest / name, data)
    _require(dest.resolve(strict=True) == dest and {p.name for p in dest.iterdir()} == files.keys()
             and all(_read(dest / name, 1 << 20) == data for name, data in files.items()), "Review the delivery")
    return dict(package=NAME, bytes=sum(map(len, files.values())), production_approved=False,
                files={k: sha256(v).hexdigest() for k, v in sorted(files.items())})


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True, help="Existing parent directory")
    parser.add_argument("--check", action="store_true", help="Verify only")
    args = parser.parse_args()
    print(json.dumps(publish(args.output, check=args.check), sort_keys=True))


if __name__ == "__main__":
    main()
