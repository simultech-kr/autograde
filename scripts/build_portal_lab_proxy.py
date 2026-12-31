"""Build the R10.49.48 Nginx review tool. No configuration or private key is packaged."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "Autograde-Portal-Lab-Proxy-R10.49.48"


def package():
    files = {"README.md": (ROOT / "docs/operations/portal-shared-ip.md").read_bytes(),
             "portal_lab_proxy.py": (ROOT / "scripts/portal_lab_proxy.py").read_bytes()}
    files["SHA256SUMS"] = "".join(f"{sha256(buf).hexdigest()}  {name}\n" for name, buf in files.items()).encode()
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name, buf in files.items():
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, buf)
    return stream.getvalue()


def build(folder: Path, *, check=False):
    data = package()
    pin = sha256(data).hexdigest()
    name = NAME + ".zip"
    checksum = f"{pin}  {name}\n"
    entries = {name: data, name + ".sha256": checksum.encode()}
    if check:
        if folder.is_symlink() or set(file.name for file in folder.iterdir()) != set(entries):
            raise ValueError("확인할 배포 폴더와 파일 목록을 점검하세요.")
        for key, value in entries.items():
            item = folder / key
            if item.is_symlink() or not item.is_file() or item.stat().st_size != len(value) or item.read_bytes() != value:
                raise ValueError("배포 파일이 원본과 다릅니다.")
    else:
        folder.mkdir(mode=0o700)
        for key, value in entries.items():
            with (folder / key).open("xb") as stream:
                stream.write(value)
    return checksum.strip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(build(args.output, check=args.check))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"검토 도구 제작 중단 · {exc}\n")
