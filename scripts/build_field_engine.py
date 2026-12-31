"""Build or compare the small Ubuntu engine supplement without duplicating the offline checker."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_engine83 as original, build_field_check as field
from scripts.portal_installer import field_engine as app
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Engine-" + app.VERSION
TOOL = NAME + ".pyz"
COMPARE = "Autograde-Compare.pyz"
GUIDE = ROOT / "docs/operations/field-engine.md"
SERVICE = original.SERVICE
SERVICE_SHA = "8944c7ced5db92421f1bcccb886af794fc700f1d5734a6fc2767dbc006f28f2f"


def bundle(*, compare_pin=None):
    _require(field.PINS == app.CHECKERS and field.RELEASE == app.VERSION, "Check original checker pins")
    files = {"__main__.py": b"from scripts.portal_installer.field_engine import main\nraise SystemExit(main())\n",
             "institution_guard.py": _read(ROOT / "tests/isolated/institution_guard.py", 16 << 10),
             app.DRIVER: _read(ROOT / app.DRIVER, 32 << 10)}
    for stem in ("delivery_signature/verify", "qa_files", "engine83", "engine83_media", "classroom_trial",
                 "maintenance/qa_run", *("portal_installer/" + k for k in (
                     "prepare", "arm_cache", "rehearsal", "rehearsal_report", "field_check",
                     "field_cache", "field_engine", "field_report"))):
        name = f"scripts/{stem}.py"
        files[name] = _read(ROOT / name, 128 << 10)
        for parent in Path(name).parents:
            if parent != Path("."):
                files[str(parent / "__init__.py")] = b""
    if compare_pin is not None:
        for name in (app.DRIVER, "institution_guard.py"):
            del files[name]
        files["__main__.py"] = ("from scripts.portal_installer.field_compare import main\n"
                                f"main({compare_pin!r})\n").encode()
        source = "scripts/portal_installer/field_compare.py"
        files[source] = _read(ROOT / source, 32 << 10)
    for name, data in files.items():
        compile(data, name, "exec")
    return original.archive(files)


def package():
    config = _read(original.SOURCE / "daemon.json", 4096)
    unit = _read(original.SOURCE / SERVICE, 8192)
    _require(sha256(config).hexdigest() == app.engine.CONFIG_SHA and sha256(unit).hexdigest() == SERVICE_SHA,
             "Use the reviewed engine configuration and service unit")
    manual = _read(GUIDE, 64 << 10)
    page = original.page(manual)
    _require(page.count(b"R10.49.62") == 1 and page.count(b"</style>") == 1, "Review the guide template")
    # Keep short tokens whole on narrow displays. Long digests and paths can still wrap.
    page = page.replace(b"</style>", b"code{display:inline-block;max-width:100%;box-sizing:border-box;"
                        b"word-break:normal;overflow-wrap:anywhere;vertical-align:baseline}"
                        b"pre{word-break:normal;overflow-wrap:anywhere}</style>")
    files = {TOOL: bundle(), SERVICE: unit, "daemon.json": config, "README.md": manual,
             "START.html": page.replace(b"R10.49.62", app.VERSION.encode())}
    files[COMPARE] = bundle(compare_pin=sha256(files[TOOL]).hexdigest())
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {name}\n" for name, v in sorted(files.items())).encode()
    return files


def publish(directory, *, check):
    _require(directory.is_absolute() and directory.resolve(strict=True) == directory and directory.is_dir(),
             "Use an existing physical output directory")
    files = package()
    dest = directory / NAME
    if not check:
        dest.mkdir(mode=0o700)
        for name, data in files.items():
            original.receive._write(dest / name, data)
    _require(dest.resolve(strict=True) == dest and {p.name for p in dest.iterdir()} == files.keys()
             and all(_read(dest / name, 1 << 20) == data for name, data in files.items()), "Review the delivery")
    return dict(package=NAME, bytes=sum(map(len, files.values())), production_approved=False,
                files={k: sha256(v).hexdigest() for k, v in sorted(files.items())})


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True, help="Existing parent directory")
    parser.add_argument("--check", action="store_true", help="Compare only, never write")
    args = parser.parse_args()
    print(json.dumps(publish(args.output, check=args.check), sort_keys=True))


if __name__ == "__main__":
    main()
