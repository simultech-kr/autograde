"""Build the optional Ubuntu install assistant without changing a reviewed handout."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_install as installer, build_publication_operations as portal
from scripts.build_publication_handoff import _new
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, COURSE, SEAT, resolve

NAME = "Autograde-Install-Assist.pyz"
ERROR = "설치 보조 도구와 원본 지문을 확인하세요."


RELEASES = (COURSE, BOARD, SEAT)


def _protected(media):
    return [media / f"Autograde-Ubuntu-{prefix}-{release}" for release in RELEASES
            for prefix in ("Recovery", "Intake")]


def build(media: Path, *, release=COURSE) -> bytes:
    """Use the exact reviewed readers and renderers, never a user's extracted files."""
    _require(release in RELEASES, ERROR)
    profile = resolve(release)
    approved = installer.build(release=release)
    _require(sha256(approved).hexdigest() == profile.installer, ERROR)
    with ZipFile(BytesIO(approved)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["scripts/deploy/__init__.py"] = b""
    for edition, raw in portal.reviewed(media, release=release).items():
        source = portal.verified_server(BytesIO(raw), edition, profile.servers[edition])
        for name in ("deployment_config", "installation_profile"):
            key = f"scripts/deploy/{name}.py"
            body = source["source/" + key]
            _require(files.setdefault(key, body) == body, ERROR)
    for name in ("install_diagnosis", "install_assist"):
        key = f"scripts/portal_installer/{name}.py"
        files[key] = _read(ROOT / key, 65536)
    files["__main__.py"] = (
        "from scripts.portal_installer.install_assist import main\n"
        f"raise SystemExit(main({profile.installer!r}, {json.dumps(dict(profile.manifests), sort_keys=True)}))\n"
    ).encode()
    for name, code in files.items():
        compile(code, name, "exec", dont_inherit=True)
    return installer._bundle(files)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--release", action="append", choices=RELEASES)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=_cli_path)
    group.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if args.release and len(args.release) != 1:
        cli.error("--release는 한 번만 지정하세요.")
    release = args.release[0] if args.release else COURSE
    os.umask(0o077)
    target = args.output or args.verify
    _require(target.name == NAME and target.parent == target.parent.resolve(strict=True)
             and not target.is_relative_to(args.media / resolve(release).catalog), ERROR)
    if args.output:
        _new(args.media, target, *_protected(args.media))
    data = build(args.media, release=release)
    if args.output:
        _write(target, data)
    _require(_read(target, len(data)) == data, ERROR)
    print(sha256(data).hexdigest(), NAME)
