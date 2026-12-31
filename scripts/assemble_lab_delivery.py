"""Assemble and reproduce the R10.49.49 operator handoff with a separate .48 proxy tool."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import os
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.assemble_portal_delivery import CHECK, write_delivery
from scripts.classroom_maintenance import checked, read_file
from scripts.portal_update import lab_release as release

UPDATE = f"Autograde-Portal-Update-{release.VERSION}.zip"
PROXY = "Autograde-Portal-Lab-Proxy-R10.49.48.zip"
FOLDER = "Autograde-Portal-" + release.VERSION
PINS = {
    **{f"Autograde-Portal-{name}.zip": value for name, value in release.OPERATORS.items()},
    "START.html": "ad9ad3789f65b6b26904c32b6a9923c0683bdf57c677fd51db7c306b3d7e7197",
    "release.json": "29398ae40a64dd86f09c27f930fc6a31531eb2bc0048c7080f75941be1a06ed9",
    UPDATE: "06275a6e5dcb45b7ffaa95963cc9957de3ce91d11c5915230c292b617c7cd79f",
    CHECK: "f107ac7bedcb42ed42725efa574d956819eda773c8e7cca90a95ec3cbc2edfca",
    PROXY: "684bec7d36e299a3f2bfd9655c45a2459530dacf99f1748d10b9fc49c01e918f",
}


def landing():
    base = read_file(ROOT / "scripts/portal_installer/classroom.html").decode()
    page = base.replace("R10.49.48", release.VERSION).replace("R10.49.47", "R10.49.48")
    panel = read_file(ROOT / "scripts/portal_installer/lab-panel.html").decode()
    if page.count("{{CHECKSUMS}}") != 1 or page.count("</nav>") != 1 or any(
            name not in page for name in (CHECK, UPDATE, release.VERSION)) or PROXY not in panel:
        raise ValueError("포털 버전과 실습실 안내 파일을 확인하세요.")
    rows = "\n".join(f"<p>{name}<code>{pin}</code></p>" for name, pin in PINS.items() if name.endswith(".zip"))
    return page.replace("</nav>", "</nav>\n" + panel).replace("{{CHECKSUMS}}", rows).encode()


def assemble(install, update, check, proxy, output):
    inputs = {name: install / name for name in PINS}
    inputs[UPDATE], inputs[CHECK], inputs[PROXY] = update, check, proxy
    write_delivery(inputs, PINS, landing(), output)


def archive(folder, dest):
    index = landing()
    pins = {**PINS, "index.html": sha256(index).hexdigest()}
    manifest = "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode("ascii")
    pins["SHA256SUMS"] = sha256(manifest).hexdigest()
    if (folder.is_symlink() or set(p.name for p in folder.iterdir()) != set(pins)
            or dest.parent.resolve() == folder.resolve()):
        raise ValueError("운영자 폴더는 발행 목록의 파일 9개만 포함해야 합니다.")
    files = {name: checked(folder / name, pins[name], 32 << 20) for name in sorted(pins)}
    with dest.open("xb") as stream:
        with ZipFile(stream, "w") as package:
            for name, data in files.items():
                info = ZipInfo(FOLDER + "/" + name, date_time=(2026, 12, 27, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                package.writestr(info, data)
    return sha256(dest.read_bytes()).hexdigest()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("install", "update", "check", "proxy", "output"):
        parser.add_argument("--" + arg, type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument("--operator-zip", type=lambda p: Path(p).absolute())
    args = vars(parser.parse_args())
    target = args.pop("operator_zip")
    os.umask(0o077)
    try:
        if target and (target.exists() or target.is_symlink()):
            raise ValueError("운영자 ZIP에 새 경로를 사용하세요.")
        assemble(**args)
        if target:
            print(archive(args["output"], target), target.name)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(args["output"] / "index.html")


if __name__ == "__main__":
    main()
