"""Generate an independent read-only first start check and a synthetic two-seat exercise."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from autograde.instructor_trial_pack import KIT, build_bundle
from scripts import build_guided_delivery as intake, build_publication_operations as operations
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import SEAT, resolve

APP = "Autograde-First-Start.pyz"
RECEIVER = "bcd37f7dcdab93c7074421d9c79cfb8d283cd31ac68736ce3783f8c838a2b36f"
ERROR = "첫 시작 도구와 수령 자료의 버전을 확인하세요. 기존 파일을 변경하지 마세요."


def files(media):
    profile = resolve(SEAT)
    folder = media / ("Autograde-Ubuntu-Intake-" + SEAT)
    intake.catalog(media, folder, check=True, release=SEAT)
    raw = _read(folder / "Receive.pyz", 1 << 20)
    _require(sha256(raw).hexdigest() == RECEIVER, ERROR)
    with ZipFile(BytesIO(raw)) as receiver:
        modules = {name: receiver.read(name) for name in ("installed_check.py", "operations_identity.py")}
    for edition, data in operations.reviewed(media, release=SEAT).items():
        source = operations.verified_server(BytesIO(data), edition, profile.servers[edition])
        for name in ("installation_profile.py", "deployment_config.py"):
            body = source["source/scripts/deploy/" + name]
            _require(modules.setdefault(name, body) == body, ERROR)
    modules["first_admin.py"] = _read(ROOT / "scripts/deploy/first_admin.py", 64 << 10)
    modules["first_start.py"] = _read(ROOT / "scripts/portal_installer/first_start.py", 64 << 10)
    manifests = json.dumps(dict(profile.manifests), sort_keys=True)
    modules["__main__.py"] = f'from first_start import main\nraise SystemExit(main("{SEAT}", {manifests}))\n'.encode()
    output = {APP: intake.installer._bundle(modules), KIT: build_bundle(),
              "README.md": _read(ROOT / "docs/operations/first-start.md", 32 << 10)}
    output["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(output.items())).encode()
    return output


def build(media, *, check=False):
    expected = files(media)
    folder = media / ("Autograde-First-Start-" + SEAT)
    if not os.path.lexists(folder):
        _require(not check, ERROR)
        with intake.io.destination(folder, media / ("Autograde-Ubuntu-Intake-" + SEAT)) as stage:
            for name, data in expected.items():
                intake.io._write(stage / name, data)
            intake._verify(stage, expected)
    intake._verify(folder, expected)
    return {"release": SEAT, "folder": folder.name, "production_approved": False,
            "sha256": {k: sha256(v).hexdigest() for k, v in expected.items()}}


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.media, check=args.check), sort_keys=True, indent=2))
    except (KeyError, ValueError, OSError, RuntimeError, BadZipFile):
        print(ERROR, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
