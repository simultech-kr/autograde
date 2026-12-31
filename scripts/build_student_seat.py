"""Reproducible, stdlib-only student seat launcher. No browser or login data bundled."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "__main__.py": "scripts/student_seat.py",
    "public_check_entry.py": "scripts/public_check_entry.py",
    "autograde/operations_public.py": "src/autograde/operations_public.py",
    "autograde/operations_probe.py": "src/autograde/operations_probe.py",
}


def build(path: Path):
    if path.suffix != ".pyz":
        raise ValueError("새 pyz 파일을 지정하세요.")
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr(ZipInfo("autograde/__init__.py"), b"")
        for name, source in FILES.items():
            item = ROOT / source
            if item.resolve() != item or not item.is_file():
                raise ValueError("빌드에 필요한 원본 파일을 확인하세요.")
            data = item.read_bytes().replace(b"\r\n", b"\n")
            compile(data, name, "exec")
            archive.writestr(ZipInfo(name), data)
    data = out.getvalue()
    with path.open("xb") as dest:
        dest.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(build(args.output), args.output.name)
