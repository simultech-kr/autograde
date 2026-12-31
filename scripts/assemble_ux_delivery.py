"""Collect the reviewed R10.49.50 trial operator files. Do not collect the working tree."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.assemble_portal_delivery import CHECK, write_delivery
from scripts.classroom_maintenance import checked
from scripts.portal_update import ux_release as release

FOLDER = f"Autograde-Portal-{release.VERSION}"
UPDATE = f"Autograde-Portal-Update-{release.VERSION}.zip"
UX_TEMPLATE_SHA256 = "80427c302ad5a0f4bd5395cb24c0e124550159c935b87f8208f353780b5ce9ba"
PINS = {
    **{f"Autograde-Portal-{key}.zip": value for key, value in release.OPERATORS.items()},
    "START.html": "f9349b9a45a30139defc0bde31d3993dfd21b7ea924bb8bac40aa3551f8f9196",
    "release.json": "ced2b2a57ab235e39f952a89baa37bf92b696034b2e25911eedaf219f1e6a5ef",
    UPDATE: "f6e795cee63a19c1d595705fac12c85cd6d88d383d9450210a18acaa38d3663c",
    CHECK: "f107ac7bedcb42ed42725efa574d956819eda773c8e7cca90a95ec3cbc2edfca",
}


def landing():
    template = checked(ROOT / "scripts/portal_installer/ux.html", UX_TEMPLATE_SHA256).decode()
    if (template.count("{{CHECKSUMS}}") != 1 or release.VERSION not in template or
            not all(f'href="{name}"' in template for name in ("START.html", UPDATE, CHECK, "SHA256SUMS"))):
        raise ValueError("기관용 첫 화면의 버전과 파일 링크를 점검하세요.")
    rows = "\n".join(f"<p>{name}<code>{pin}</code></p>" for name, pin in PINS.items() if name.endswith(".zip"))
    return template.replace("{{CHECKSUMS}}", rows).encode()


def assemble(install, update, check, output):
    inputs = {name: install / name for name in PINS}
    inputs[UPDATE], inputs[CHECK] = update, check
    write_delivery(inputs, PINS, landing(), output)


def verified_files(folder):
    pins = {**PINS, "index.html": sha256(landing()).hexdigest()}
    sums = "".join(f"{digest}  {name}\n" for name, digest in sorted(pins.items())).encode("ascii")
    pins["SHA256SUMS"] = sha256(sums).hexdigest()
    if folder.resolve(strict=True) != folder or {f.name for f in folder.iterdir()} != set(pins):
        raise ValueError("파일이 추가되거나 빠졌습니다. 기관용 배포 폴더를 다시 확인하세요.")
    return {name: checked(folder / name, pins[name], 32 << 20) for name in sorted(pins)}


def archive(folder, dest):
    if (dest.parent.resolve(strict=True) != dest.parent or folder in dest.parents or
            dest.exists() or dest.is_symlink()):
        raise ValueError("배포 폴더 밖의 새 ZIP 파일 경로를 지정하세요.")
    files = verified_files(folder)
    # Publish only the checked bytes. A stopped write or a competing publisher
    # cannot leave a partial ZIP under the delivery name or replace another ZIP.
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "operator.zip"
        with ZipFile(stage, "x") as bundle:
            for name, data in files.items():
                item = ZipInfo(f"{FOLDER}/{name}", date_time=(2026, 12, 27, 0, 0, 0))
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                bundle.writestr(item, data)
        stage.chmod(0o600)
        digest = sha256(stage.read_bytes()).hexdigest()
        os.link(stage, dest)
    return digest


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("install", "update", "check", "output"):
        parser.add_argument("--" + arg, type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument("--operator-zip", type=lambda p: Path(p).absolute())
    args = parser.parse_args()
    target = args.operator_zip
    os.umask(0o077)
    try:
        if target and (target.exists() or target.is_symlink() or target == args.output
                       or args.output in target.parents or target.parent.resolve(strict=True) != target.parent):
            raise ValueError("운영자 ZIP은 배포 폴더 밖의 새 경로에 저장하세요.")
        assemble(args.install, args.update, args.check, args.output)
        if target:
            print(archive(args.output, target), target.name, sep="  ")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(args.output / "index.html")


if __name__ == "__main__":
    main()
