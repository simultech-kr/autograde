"""Build or verify the offline Ubuntu replacement-server check without touching a service."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_ubuntu_boot import releases
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Transfer.pyz"
KIT = "Autograde-Ubuntu-Transfer"
DOC = ROOT / "docs/operations/ubuntu-transfer.md"
SOURCES = {
    "__main__.py": ROOT / "scripts/portal_installer/transfer_check.py",
    "transfer_content.py": ROOT / "scripts/portal_installer/transfer_content.py",
    "relocation.py": ROOT / "scripts/portal_installer/relocation.py",
    "portal_boot.py": ROOT / "scripts/ubuntu_boot/portal_boot.py",
    "reboot_check.py": ROOT / "scripts/ubuntu_boot/reboot_check.py",
}


def _archive(contents, prefix=""):
    # Same fixed metadata as the boot kit, with a flat root for Python's zip importer.
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(contents.items()):
            item = ZipInfo(prefix + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            archive.writestr(item, data)
    return stream.getvalue()


def tool() -> bytes:
    """Produce a self-contained Python zipapp without importing the enclosed programs."""
    sources = {}
    for name, path in SOURCES.items():
        source = _read(path, 128 << 10)
        _require(source.strip(), "Empty transfer source")
        compile(source, name, "exec", dont_inherit=True)
        sources[name] = source
    return _archive(sources)


def files():
    contents = {TOOL: tool(), "README.md": _read(DOC, 64 << 10)}
    contents["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                      for name, data in sorted(contents.items())).encode()
    return contents


def package(contents):
    return _archive(contents, KIT + "/")


def publish(media, folder, *, verify, bundle=None):
    # Check both editions of each supported server release before writing anything.
    releases(media)
    contents = files()
    _require(folder.resolve(strict=False) == folder, "Check transfer kit location")
    if bundle is not None:
        _require(bundle.suffix == ".zip" and not bundle.is_relative_to(folder)
                 and bundle.parent.resolve(strict=True) == bundle.parent and bundle.parent.is_dir()
                 and (verify or not os.path.lexists(bundle)), "Use a separate transfer ZIP path")
    if not verify:
        folder.mkdir(mode=0o700)
        for name, data in contents.items():
            _write(folder / name, data)
    _require({f.name for f in folder.iterdir()} == set(contents)
             and all(_read(folder / key, len(data)) == data for key, data in contents.items()),
             "Check transfer kit files")
    if bundle is not None:
        expected = package(contents)
        if not verify:
            _write(bundle, expected)
        _require(_read(bundle, len(expected)) == expected, "Review transfer ZIP")
    return sha256(contents["SHA256SUMS"]).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    parser.add_argument("--zip", type=_cli_path, help=f"Also write or verify {KIT}.zip")
    args = parser.parse_args()
    os.umask(0o077)
    pin = publish(args.media, args.verify or args.output, verify=args.verify is not None, bundle=args.zip)
    print(pin, " SHA256SUMS")


if __name__ == "__main__":
    main()
