"""Prepare or check the two offline recovery applications for a first-class Ubuntu deployment."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_install as installer, build_publication_operations as operations
from scripts.institution_receiving.receive import _directory, _write, destination
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, FIRST_CLASS, resolve

SETUP = f"Autograde-Restore-Setup-{FIRST_CLASS}.pyz"
NAME = f"Autograde-Recovery-{FIRST_CLASS}.pyz"
GUIDE = ROOT / "docs/operations/first-class-recovery.md"
ERROR = "첫 수업 검토판과 복원 도구의 버전, 지문, 경로와 구성 파일을 확인하세요."


def _modules(bundle):
    with ZipFile(BytesIO(bundle)) as archive:
        result = {name: archive.read(name) for name in archive.namelist()}
        _require(len(result) == len(archive.namelist()) and "__main__.py" in result, ERROR)
    return result


def _template(name, pin):
    body = _read(ROOT / "scripts/portal_installer" / name, 65536)
    _require(sha256(body).hexdigest() == pin, ERROR)
    return body


def tools():
    """Reuse reviewed application inputs in memory. No earlier server is admitted."""
    profile = resolve(FIRST_CLASS)
    profile.check_evidence()
    install = installer.build(release=FIRST_CLASS)
    _require(sha256(install).hexdigest() == profile.installer, ERROR)
    setup = _modules(install)
    key = "scripts/portal_installer/restore_setup.py"
    _require(key not in setup, ERROR)
    setup[key] = _template("restore_setup.py", "124a8b19580fb08b95598a99d15684a538502176111322349e905d7422d795d4")
    setup["__main__.py"] = (
        'from scripts.portal_installer.restore_setup import main\n'
        f'raise SystemExit(main({FIRST_CLASS!r}, {dict(sorted(profile.manifests.items()))!r}))\n'
    ).encode()

    contents = operations.contents(release=FIRST_CLASS)
    bundle = operations.review.first._archive(contents, profile.kit + "/")
    _require(sha256(bundle).hexdigest() == profile.operations, ERROR)
    recovery = _modules(contents[operations.TOOL])
    _require(set(recovery) == {"__main__.py", "transfer_check.py", "transfer_content.py",
                               "relocation.py", "transfer_publications.py", "portal_boot.py", "reboot_check.py"}, ERROR)
    recovery["transfer_review.py"] = recovery.pop("__main__.py")
    core = _template("emergency.py", "6873b464167077bb80c8fff0bc6c0168c3824435666a7e61121aa3409af8df46")
    slot = f'RELEASE = "{BOARD}"'.encode()
    _require(core.count(slot) == 1, ERROR)
    # The normal exporter supports a running server. A read-only SQLite
    # connection can still create sidecars and invalidate a stopped source.
    # Keep the independent ledger and the strict final inventory comparison.
    reader = _template("stopped_closure.py", "6e640cd633daffde9ff2e2ddef05c5002cdfc767d0a767b3166d76c3139f75c7")
    compile(reader, "stopped_closure.py", "exec", dont_inherit=True)
    live = (b'"-IB", "-m", "autograde.operations_cli",\n'
            b'                     "export-closure-history", "--config", args.root / "pilot.csv", "--output", ledger')
    _require(core.count(live) == 1, ERROR)
    stopped = b'"-IB", "-c", ' + repr(reader.decode("utf-8")).encode() + b', ledger'
    recovery["__main__.py"] = core.replace(slot, f'RELEASE = "{FIRST_CLASS}"'.encode()).replace(live, stopped)
    for files in (setup, recovery):
        for name, code in files.items():
            compile(code, name, "exec", dont_inherit=True)
    return {SETUP: installer._bundle(setup), NAME: operations.review.first._archive(recovery)}


def contents(media):
    _require(media.resolve(strict=True) == media and media.is_dir(), ERROR)
    operations.reviewed(media, release=FIRST_CLASS)
    files = tools()
    manual = _read(GUIDE, 65536)
    _require(all(value.encode() in manual for value in files)
             and FIRST_CLASS.encode() in manual and BOARD.encode() not in manual, ERROR)
    files["README.md"] = manual
    files["SHA256SUMS"] = "".join(f"{sha256(body).hexdigest()}  {name}\n"
                                    for name, body in sorted(files.items())).encode()
    return files


def _compare(target, files):
    expected = set(files)
    before = _directory(target, expected)
    _require({item.name for item in target.iterdir()} == expected, ERROR)
    for name, body in files.items():
        _require(_read(target / name, len(body)) == body, ERROR)
    _require(_directory(target, expected) == before, ERROR)


def publish(media, target, *, verify=False):
    """Atomically publish once, or compare existing files without reinstallation."""
    files = contents(media)
    source = media / ("Autograde-Portal-Review-" + FIRST_CLASS)
    if not verify:
        with destination(target, source) as stage:
            for name, body in files.items():
                _write(stage / name, body)
            _compare(stage, files)
    _compare(target, files)
    return sha256(files["SHA256SUMS"]).hexdigest()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True, action="append")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, action="append")
    mode.add_argument("--verify", type=_cli_path, action="append")
    args = parser.parse_args()
    targets = args.output or args.verify
    if len(args.media) != 1 or len(targets) != 1:
        parser.error("각 경로는 한 번씩만 지정하세요.")
    os.umask(0o077)
    try:
        pin = publish(args.media[0], targets[0], verify=bool(args.verify))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{ERROR} ({type(exc).__name__})\n")
    print(pin, " SHA256SUMS")


if __name__ == "__main__":
    main()
