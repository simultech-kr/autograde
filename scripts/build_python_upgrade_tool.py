"""Prepare a self-contained, external R10.49.6 → R10.49.7 maintenance tool."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import stat
import tempfile
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("deploy", "deployment_config", "supervisor", "upgrade_backup",
           "upgrade_compatibility", "upgrade_release")
GUIDE = "docs/operations/python-upgrade-1049-7.md"


def _read(name):
    path = ROOT / name
    info = path.lstat()
    if (path.resolve(strict=True) != path or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1 or not 0 < info.st_size < 1 << 20):
        raise ValueError(f"원본 파일을 확인하세요. {name}")
    return path.read_bytes()


def build(output: Path) -> str:
    if output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
        raise ValueError("기존 폴더 안의 새 ZIP 파일 이름을 지정하세요.")
    assets = {}
    for stem in SOURCES:
        name = f"scripts/deploy/{stem}.py"
        data = _read(name)
        compile(data, name, "exec")
        assets[name] = data
    manual, marker, _ = _read(GUIDE).partition(b"\n## 5. ")
    if not marker or b"python-live-room-r10.49.6-r10.49.7" not in manual or b"rollback-plan" not in manual:
        raise ValueError("전환 절차와 이전 버전 복귀 절차를 확인하세요.")
    assets["README.md"] = manual
    assets["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(assets.items())
    ).encode()
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / "upgrade.zip"
        # Fixed ZIP metadata and stored bytes make the review hash reproducible.
        with ZipFile(archive, "x") as z:
            for name, data in sorted(assets.items()):
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | 0o600) << 16
                z.writestr(item, data)
        pin = sha256(archive.read_bytes()).hexdigest()
        os.link(archive, output)
        return pin


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(build(args.output), args.output.name)
    except (OSError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))
