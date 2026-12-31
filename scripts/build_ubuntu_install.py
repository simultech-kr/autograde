"""Build a reproducible Python 3.12 operator command without any cache, key or account."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require


NAME = "Autograde-Install.pyz"
FILES = ("scripts/portal_installer/offline_install.py", "scripts/portal_installer/offline_inputs.py",
         "scripts/portal_installer/prepare.py", "scripts/delivery_signature/verify.py",
         "scripts/institution_receiving/receive.py")


def build():
    items = {name: _read(ROOT / name, 1 << 20) for name in FILES}
    for name in FILES:
        for parent in Path(name).parents:
            if parent.name:
                items[str(parent / "__init__.py")] = b""
    items["__main__.py"] = b"from scripts.portal_installer.offline_install import main\nraise SystemExit(main())\n"
    buffer = BytesIO()
    with ZipFile(buffer, "w") as out:
        for name, raw in sorted(items.items()):
            compile(raw, name, "exec")
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            out.writestr(entry, raw)
    return buffer.getvalue()


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    dest = cli.add_mutually_exclusive_group(required=True)
    dest.add_argument("--output", type=_cli_path)
    dest.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    path = args.output or args.verify
    _require(path.name == NAME and path.parent.resolve(strict=True) == path.parent, "Use a physical path and " + NAME)
    data = build()
    if args.output:
        _write(path, data)
    _require(_read(path, 4 << 20) == data, "Review the offline installer and original inputs")
    print(sha256(data).hexdigest(), NAME)


if __name__ == "__main__":
    main()
