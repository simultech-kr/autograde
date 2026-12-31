"""Internal portable Ubuntu rehearsal. Trust the outer SHA-256 through a separate channel first."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


def unpack(package, root):
    with ZipFile(package) as bundle:
        names = bundle.namelist()
        if not 1 < len(names) < 600 or len(names) != len(set(names)):
            raise ValueError("Invalid station layout")
        if sum(i.file_size for i in bundle.infolist()) > 32 << 20:
            raise ValueError("Station size")
        pins = json.loads(bundle.read("inventory.json"))
        if sorted(names) != sorted(["__main__.py", "inventory.json", *pins]):
            raise ValueError("Invalid station files")
        for name, pin in pins.items():
            path = Path(name)
            if (not path.parts or path.parts[0] not in ("scripts", "tests", "src", "docs")
                    or path.as_posix() != name or ".." in path.parts or "\\" in name):
                raise ValueError("Invalid station path")
            body = bundle.read(name)
            if sha256(body).hexdigest() != pin:
                raise ValueError("Unexpected station component")
            target = root / path
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(body)


def main():
    if (not __debug__ or sys.platform not in ("linux", "darwin") or sys.version_info[:2] != (3, 12)
            or not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
            or os.getuid() == 0 or os.getuid() != os.geteuid()):
        sys.exit("일반 계정에서 python3.12 -ISB로 실행하세요.")
    os.umask(0o077)
    package = Path(sys.argv[0]).absolute()
    if package.is_symlink() or not package.is_file() or package.resolve() != package:
        sys.exit("원본 도구의 실제 경로를 지정하세요.")
    with TemporaryDirectory(prefix="ag-tools-", dir="/tmp") as work:
        root = Path(work).resolve(strict=True)
        try:
            unpack(package, root)
        except (OSError, KeyError, TypeError, ValueError, BadZipFile):
            sys.exit("점검 도구가 올바르지 않습니다. 원본 지문과 임시 저장 공간을 확인하세요.")
        runpy.run_path(str(root / "scripts/check_portal_classroom.py"), run_name="__main__")


if __name__ == "__main__":
    main()
