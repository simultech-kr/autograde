"""Produce separate instructor and student folders for the three classroom defaults."""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "src")]

from scripts.score_workshop.build import collect

DEFAULTS = {"count": 70, "streak": 70, "best": 3}


def practice_zip(public_html: bytes) -> bytes:
    buffer = BytesIO()
    member = ZipInfo("Autograde-Python-Lab.html")
    member.compress_type = ZIP_DEFLATED
    member.external_attr = 0o100644 << 16
    member.create_system = 3
    with ZipFile(buffer, "w") as archive:
        archive.writestr(member, public_html)
    return buffer.getvalue()


def samples(lab: Path, folder: Path, cases: Path | None = None):
    for target in [folder] + ([cases] if cases is not None else []):
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        if target.parent.resolve(strict=True) != target.absolute().parent:
            raise ValueError("Choose a direct output directory")
    if cases is not None and cases.absolute() == folder.absolute():
        raise ValueError("Keep internal checks separate from classroom handouts")
    data = collect(lab)
    folder.mkdir(mode=0o700)
    if cases is not None:
        cases.mkdir(mode=0o700)
    for area in ("student", "instructor"):
        (folder / area).mkdir(mode=0o700)
    entries = {}

    def write(path, raw):
        with path.open("xb") as stream:
            stream.write(raw)

    for row in data["rows"]:
        if row["value"] != DEFAULTS[row["kind"]]:
            continue
        name = f"{row['kind']}-{row['value']}"
        prefix = f"{list(DEFAULTS).index(row['kind']) + 1:02d}-{name}-"
        teacher, starter = b64decode(row["instructor"]), b64decode(row["starter"])
        html = (data["before"] + row["studentJson"] + data["tail"] + data["footer"]).encode()
        for area, suffix, raw in (
            ("instructor", "instructor", teacher),
            ("student", "starter", starter),
            ("student", "practice", practice_zip(html)),
        ):
            key = area + "/" + prefix + suffix + ".zip"
            write(folder / key, raw)
            entries[key] = sha256(raw).hexdigest()
        if cases is not None:
            case = cases / name
            case.mkdir(mode=0o700)
            write(case / "instructor.zip", teacher)
            write(case / "starter.zip", starter)
            for role in ("solution", "negative"):
                write(case / f"{role}.py", row[role].encode())
    write(folder / "SHA256SUMS", "".join(f"{digest}  {path}\n" for path, digest in sorted(entries.items())).encode())
    return entries


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", type=Path, help="Optional separate private directory for Mac integration checks")
    args = parser.parse_args()
    print(json.dumps(samples(args.lab, args.output, args.cases), indent=2))
