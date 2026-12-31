"""Build a separate, build-only diagnostic tool for the reviewed first-class Ubuntu kits."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_install as installer, build_publication_operations as portal
from scripts import first_class_receiving as receiving
from scripts.build_publication_handoff import _new
from scripts.institution_receiving.receive import _directory, _write, destination
from scripts.portal_installer import first_class_doctor_guide as guide
from scripts.portal_installer import first_class_doctor as doctor
from scripts.portal_installer.field_report import image
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import FIRST_CLASS, PROFILES, resolve

NAME = "Autograde-Build-Check.pyz"
FOLDER = f"Autograde-Ubuntu-Build-Check-{FIRST_CLASS}"
ERROR = "첫 수업판 원본과 독립 점검 도구의 지문, 출력 위치를 확인하세요."


def build(media: Path) -> bytes:
    """Check the original media. Embed only approved digests, never install or retry actions."""
    profile = resolve(FIRST_CLASS)
    _require(FIRST_CLASS == doctor.RELEASE, ERROR)
    approved = installer.build(release=FIRST_CLASS)
    _require(sha256(approved).hexdigest() == profile.installer, ERROR)
    archives = portal.reviewed(media, release=FIRST_CLASS)
    pins = {key: value["members"] for key, value in receiving.profiles().items()}
    _require(pins.keys() == doctor.CHOICES, ERROR)
    for key, row in pins.items():
        edition, arch = key.split("-")
        _require(row.keys() == doctor.members(edition, arch).keys()
                 and row[installer.NAME] == profile.installer
                 and row[installer.RUNTIME.format(arch)] == installer.PINS[arch]
                 and row[f"Autograde-Portal-{edition}.zip"] == sha256(archives[edition]).hexdigest()
                 and row[profile.kit + ".zip"] == profile.operations, ERROR)
    images = {arch: image(arch) for arch in installer.PINS}
    files = {"scripts/__init__.py": b"", "scripts/delivery_signature/__init__.py": b"",
             "scripts/portal_installer/__init__.py": b""}
    for key in ("delivery_signature/verify.py", "portal_installer/install_diagnosis.py",
                "portal_installer/first_class_doctor.py"):
        files["scripts/" + key] = _read(ROOT / "scripts" / key, 65536)
    files["__main__.py"] = (
        "from scripts.portal_installer.first_class_doctor import main\n"
        f"raise SystemExit(main({json.dumps(pins, sort_keys=True)}, {json.dumps(images, sort_keys=True)}))\n"
    ).encode()
    for name, body in files.items():
        compile(body, name, "exec", dont_inherit=True)
    return installer._bundle(files)


def bundle(media, path, *, verify):
    """Build the original tool once. Publish the guide and executable together, away from the signed kit."""
    program = build(media)
    files = {NAME: program, "START.html": guide.render(sha256(program).hexdigest())}
    files["SHA256SUMS"] = "".join(f"{sha256(body).hexdigest()}  {name}\n"
                                 for name, body in sorted(files.items())).encode()

    def compare(folder):
        before = _directory(folder, set(files))
        _require({p.name for p in folder.iterdir()} == set(files), ERROR)
        for name, body in files.items():
            _require(_read(folder / name, len(body)) == body, ERROR)
        _require(before == _directory(folder, set(files)), ERROR)

    if not verify:
        with destination(path, media / ("Autograde-Portal-Review-" + FIRST_CLASS)) as stage:
            for name, body in files.items():
                _write(stage / name, body)
            compare(stage)
    compare(path)
    return sha256(files["SHA256SUMS"]).hexdigest()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path, action="append")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=_cli_path, action="append")
    group.add_argument("--verify", type=_cli_path, action="append")
    args = parser.parse_args()
    paths = args.output or args.verify
    if len(paths) != 1 or len(args.media) != 1:
        parser.error("각 경로는 한 번씩만 지정하세요.")
    media, path = args.media[0], paths[0]
    if path.name not in (NAME, FOLDER):
        parser.error(f"도구 한 개는 {NAME}, 오프라인 안내 포함 폴더는 {FOLDER}로 지정하세요.")
    os.umask(0o077)
    try:
        _require(path.parent == path.parent.resolve(strict=True), ERROR)
        if args.output:
            protected = [media / f"Autograde-Ubuntu-{name}-{release}" for release in PROFILES
                         for name in ("Recovery", "Intake")]
            _new(media, path, *protected)
        if path.name == FOLDER:
            print(bundle(media, path, verify=bool(args.verify)), " SHA256SUMS")
            return
        content = build(media)
        if args.output:
            _write(path, content)
        _require(_read(path, len(content)) == content, ERROR)
    except (OSError, ValueError, RuntimeError):
        parser.exit(1, ERROR + "\n")
    print(sha256(content).hexdigest(), NAME)


if __name__ == "__main__":
    main()
