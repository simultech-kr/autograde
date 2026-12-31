"""Build the private Mac faculty handoff from one tested classroom and exact materials."""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__:
    from . import build_scheduled_classroom as kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from scripts import build_scheduled_classroom as kit
    finally:
        sys.path.pop(0)


SETUP = "Autograde-Python-Classroom-Setup-10.49.14-arm64.zip"
PROFESSOR = "Autograde-Python-Professor-10.49.14-arm64.zip"
FACULTY = "262839e3ac85903f3c7bfbbd78cdd98297697c3f6aab237a7aa2c6cead966e90"
INSTALLER = "9c10b52bf33acc3459f6479f02bc60e4cdf2c79008d1429a1c9525355b07328a"
PREVIEW = "feb04fba8246f367c8c425121790e4858325ea504b95dce2f5d571ffe50566c4"
START = "0932563a399e3a79abedea7c4f0f7572bf1fa680cd270c8f16a6d84f44b5df45"
GUIDE = "25d2e30065654402c447aa900e0befc6e4ef571bfbf787ad83d35b95b3d15583"


def build(setup, faculty, preview, output):
    dest = kit.offline._new(output)
    if dest.name != PROFESSOR:
        raise ValueError(f"교수자 전용 파일명은 {PROFESSOR}입니다.")
    # Only open this exact previously tested ZIP. Do not scan a folder that
    # might also contain answers or scores from the instructor's own class.
    with ZipFile(BytesIO(kit.read(faculty, FACULTY, 48))) as verified:
        content = {name: verified.read(name) for name in verified.namelist() if name != "SHA256SUMS"}
        manifest = verified.read("SHA256SUMS")
        if len(content) + 1 != len(verified.infolist()) or kit.checksums(content) != manifest:
            raise ValueError("교수자 실습 자료 목록이 일치하지 않습니다.")
    items = {"faculty/" + name: data for name, data in content.items()}
    items["faculty/SHA256SUMS"] = manifest
    items["START.html"] = kit.read(kit.HERE / "faculty_tryout/mac-live-start.html", START)
    items["README.md"] = kit.read(kit.DOCS / "python-mac-live-1049-14.md", GUIDE)
    items["preview.png"] = kit.read(preview, PREVIEW, 2)
    items["mac/" + SETUP] = kit.read(setup, INSTALLER, 144)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / PROFESSOR
        kit.pack(path, items)
        path.chmod(0o600)
        with ZipFile(path) as archive:
            expected = {**items, "SHA256SUMS": kit.checksums(items)}
            if archive.namelist() != sorted(expected) or any(archive.read(k) != v for k, v in expected.items()):
                raise ValueError("교수자 묶음을 검증할 수 없습니다.")
        digest = sha256()
        with path.open("rb") as data:
            while block := data.read(1024 * 1024):
                digest.update(block)
        os.link(path, dest)
    return digest.hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("setup", "faculty", "preview", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    print(build(**vars(parser.parse_args())), PROFESSOR)
