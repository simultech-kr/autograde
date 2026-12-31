"""Build or verify the offline Ubuntu 24.04 checkers for the d833beb51633 Python trial."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom55 as assets
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import field_check as app, field_cache, field_guide
from scripts.qa_files import _cli_path, _read, _require

RELEASE = "d833beb51633"
FOLDER = "Autograde-Portal-Python-" + RELEASE
PINS = {"arm64": "eb9284716e8251c1196a54094ea4084afcfa5cb4431ddefb8df96de6bb05c052",
        "amd64": "81eb32c8520ed3ccbf8a565c6f07d290ef0dec62c8fe86f94afebe92ead0b1a9"}


def sources():
    src = {p: p for p in app.trial.DRIVER}
    src.update({"__main__.py": "scripts/portal_installer/field_check.py",
                "institution_guard.py": "tests/isolated/institution_guard.py",
                "scripts/classroom_trial.py": "scripts/classroom_trial.py"})
    for name in ("arm_cache", "field_cache", "field_report", "rehearsal", "rehearsal_report"):
        path = f"scripts/portal_installer/{name}.py"
        src[path] = path
    files = {name: _read(ROOT / src[name], 1 << 20) for name in src}
    for name, raw in list(files.items()):
        compile(raw, name, "exec")
        for parent in Path(name).parents:
            if parent != Path("."):
                files[str(parent / "__init__.py")] = b""
    return files


def build(media, arch):
    _require(arch in app.MACHINES, "Unsupported architecture")
    files = sources()
    files["code.json"] = app.trial._encode({name: sha256(raw).hexdigest() for name, raw in files.items()})
    files["target"] = arch.encode("ascii")
    files.update(field_cache.payload(media, arch))
    files["grader.pyz"] = assets.grader(media, arch)
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name in sorted(files):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            z.writestr(entry, files[name])
    raw = buf.getvalue()
    _require(len(raw) <= app.LIMIT and app.payload(raw)[0] == arch, "Check staged files")
    return raw


def metadata(*, version=RELEASE, pins=PINS, installers=app.PINS):
    page = field_guide.render(pins, installers)
    _require(page.count(RELEASE.encode()) == 2, "Review the Ubuntu guide version markers")
    page = page.replace(RELEASE.encode(), version.encode("ascii"))
    rows = {app.PACKAGE.format(k): v for k, v in pins.items()}
    rows["START.html"] = sha256(page).hexdigest()
    return {"START.html": page,
            "SHA256SUMS": "".join(f"{pin}  {name}\n" for name, pin in sorted(rows.items())).encode()}


def check(media, directory, *, pins=PINS, folder=FOLDER, installers=app.PINS, description=metadata):
    for name, data in description().items():
        _require(_read(directory / name, 128 << 10) == data, "Review the field guide and delivery checksums")
    for arch, digest in pins.items():
        file = directory / app.PACKAGE.format(arch)
        _require(sha256(_read(file, app.LIMIT)).hexdigest() == digest, "Review the checker digest")
        for edition in installers:
            subprocess.run([sys.executable, "-ISB", file, "--archive",
                            media / folder / f"Autograde-Portal-{edition}.zip", "--verify-only"],
                           stdin=subprocess.DEVNULL, check=True, timeout=120)


def publish(media, directory, *, pins=PINS, assemble=build, description=metadata, verify=check):
    _require(directory.parent.resolve(strict=True) == directory.parent and not os.path.lexists(directory),
             "Use a new directory outside the source packages")
    directory.mkdir(mode=0o700)
    for arch, expected in pins.items():
        raw = assemble(media, arch)
        _require(sha256(raw).hexdigest() == expected, "Review the new checker separately before release")
        _write(directory / app.PACKAGE.format(arch), raw)
        del raw
    for name, data in description().items():
        _write(directory / name, data)
    verify(media, directory)


def main(*, verify=check, release=publish, description=__doc__):
    parser = ArgumentParser(allow_abbrev=False, description=description)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    os.umask(0o077)
    if args.verify:
        verify(args.media, args.verify)
    else:
        release(args.media, args.output)
    print("Both Ubuntu checker archives and both operator ZIPs verified (no services started).")


if __name__ == "__main__":
    main()
