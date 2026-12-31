"""Collect only the verified operator files, without source, internal records or credentials."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.classroom_maintenance import checked, read_file
from scripts.portal_update import next_release as release

UPDATE = f"Autograde-Portal-Update-{release.VERSION}.zip"
CHECK = "Autograde-Portal-Check.zip"
PINS = {
    **{f"Autograde-Portal-{name}.zip": value for name, value in release.OPERATORS.items()},
    "START.html": "0ad66dafe1960fe6db011456c2f13145578cee80f8393d798c75f9d05b361816",
    "release.json": "be0c0e50eb91a019c5e3c355828526a4d19ee389d5e5162135e8efa7c9a02b2f",
    UPDATE: "fffd5eec413c197c116e801975b29e736ca76a34ad72673ce5e409de0e6650a6",
    CHECK: "f107ac7bedcb42ed42725efa574d956819eda773c8e7cca90a95ec3cbc2edfca",
}


def landing():
    page = read_file(ROOT / "scripts/portal_installer/classroom.html").decode()
    if page.count("{{CHECKSUMS}}") != 1 or any(name not in page for name in (CHECK, UPDATE, release.VERSION)):
        raise ValueError("시작 화면과 배포 버전이 일치하지 않습니다.")
    rows = "\n".join(f"<p>{name}<code>{pin}</code></p>" for name, pin in PINS.items() if name.endswith(".zip"))
    return page.replace("{{CHECKSUMS}}", rows).encode()


def assemble(install, update, check, output):
    inputs = {name: install / name for name in PINS}
    inputs[UPDATE], inputs[CHECK] = update, check
    write_delivery(inputs, PINS, landing(), output)


def write_delivery(inputs, pins, index, output):
    if output.exists() or output.is_symlink() or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("배포용으로 새 폴더 경로를 지정하세요.")
    if inputs.keys() != pins.keys() or any(
            Path(name).name != name or name in {"", "..", "index.html", "SHA256SUMS"} for name in pins):
        raise ValueError("발행할 파일과 검증 목록이 일치하지 않습니다.")
    sums = {**pins, "index.html": sha256(index).hexdigest()}
    with TemporaryDirectory(dir=output.parent) as work:
        stage = Path(work) / "verified"
        stage.mkdir(mode=0o700)
        for name, path in inputs.items():
            (stage / name).write_bytes(checked(path, pins[name], 32 << 20))
        (stage / "index.html").write_bytes(index)
        (stage / "SHA256SUMS").write_text("".join(
            f"{pin}  {name}\n" for name, pin in sorted(sums.items())), encoding="ascii")
        # Reserve the destination exclusively before publishing the complete set.
        output.mkdir(mode=0o700)
        stage.replace(output)


def main():
    parser = ArgumentParser(description=__doc__)
    for arg in ("install", "update", "check", "output"):
        parser.add_argument("--" + arg, type=lambda p: Path(p).absolute(), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        assemble(**vars(args))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(args.output / "index.html")


if __name__ == "__main__":
    main()
