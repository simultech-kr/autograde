"""Pack only the four reviewed maintenance files, without the server installers."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_assisted_update as kit
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require


def pack(folder, *, check=False):
    kit.build(folder, check=True)
    out = folder.with_suffix(".zip")
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, payload in sorted(kit.files().items()):
            entry = ZipInfo(kit.FOLDER + "/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, payload)
    blob = data.getvalue()
    if not check:
        _write(out, blob)
    _require(_read(out, len(blob)) == blob, "진단판 ZIP과 원본 파일이 다릅니다.")
    return sha256(blob).hexdigest(), out.name


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--guide", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(*pack(args.guide, check=args.check), sep="  ")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
