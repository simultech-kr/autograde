"""Assemble a read-only web comparison tool from the exact reviewed offline delivery."""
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

from scripts import build_prebuilt_portal as portal
from scripts.institution_receiving.receive import _directory, _write, destination
from scripts.portal_installer import prebuilt_audit_guide
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Check-Web.pyz"
RECEIVER = "a91dd56d6c77b33c69854f79c8f4ba1dd6887cc856cceb07687a36e83781f010"
RELEASE = portal.FIRST_CLASS
TOOLS = {
    "standard": "da5b4d341821dd4472c4416dca2d31198e3a1da1227c805289f83a8b15034677",
    "google": "b76f9c7f6db919ace675763c1955b71e3ce822853967ee321b959dab0a525d42",
}
ERROR = "첫 수업 검토판의 원본, 인수 도구, 사전 빌드 지문을 확인하세요."


def profiles(media):
    _require(media.resolve(strict=True) == media and RELEASE == "7b9bba1fb0d4", ERROR)
    base = media / ("Autograde-Ubuntu-Web-Review-" + RELEASE)
    result = {}
    for edition, pin in TOOLS.items():
        meta, _ = portal.inputs(media, edition)
        app = _read(base / edition / "Autograde-Web.pyz", 65 << 20)
        _require(sha256(app).hexdigest() == pin, ERROR)
        with ZipFile(BytesIO(app)) as bundle:
            payload = bundle.read("portal.bin")
        files = portal.prebuilt_files.inspect(payload, meta)
        result[edition] = dict(release=RELEASE, manifest_sha256=portal.resolve(RELEASE).manifests[edition],
                               files=files, payload_sha256=sha256(payload).hexdigest())
    return result


def assemble(media):
    checks = profiles(media)
    receiver = _read(media / ("Autograde-Ubuntu-Intake-" + RELEASE) / "Classroom.pyz", 1 << 20)
    _require(sha256(receiver).hexdigest() == RECEIVER, ERROR)
    with ZipFile(BytesIO(receiver)) as archive:
        modules = {name: archive.read(name) for name in ("operations_identity.py", "installed_check.py")}
    for name in ("prebuilt_files.py", "prebuilt_audit.py"):
        modules[name] = _read(ROOT / "scripts/portal_installer" / name, 32768)
    modules["__main__.py"] = ("from prebuilt_audit import main\n"
                              f"raise SystemExit(main({checks!r}))\n").encode()
    for name, body in modules.items():
        compile(body, name, "exec", dont_inherit=True)
    return portal.installer._bundle(modules)


def handout(app):
    files = {NAME: app, "START.html": prebuilt_audit_guide.render(sha256(app).hexdigest())}
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode()
    return files


def compare(folder, files):
    stamp = _directory(folder, files.keys())
    for name, data in files.items():
        _require(_read(folder / name, len(data)) == data, ERROR)
    _require(stamp == _directory(folder, files.keys()), ERROR)


def deliver(media, folder, *, verify):
    # Preserve prior review and operator tools. A handout can only be
    # published in a new directory alongside the originals or outside media.
    _require(folder.resolve() == folder and media.resolve(strict=True) == media
             and not media.is_relative_to(folder) and (not folder.is_relative_to(media)
             or folder == media / ("Autograde-Ubuntu-Web-Audit-" + RELEASE)), ERROR)
    app = assemble(media)
    files = handout(app)
    if not verify:
        source = media / ("Autograde-Ubuntu-Web-Review-" + RELEASE)
        with destination(folder, source) as stage:
            for name, body in files.items():
                _write(stage / name, body)
            compare(stage, files)
    compare(folder, files)
    print(sha256(app).hexdigest(), NAME)
    print(sha256(files["SHA256SUMS"]).hexdigest(), "SHA256SUMS")


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    output = cli.add_mutually_exclusive_group(required=True)
    for key in ("output", "verify"):
        output.add_argument("--" + key, type=_cli_path)
    args = cli.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, ERROR)
    os.umask(0o077)
    deliver(args.media, args.output or args.verify, verify=bool(args.verify))
