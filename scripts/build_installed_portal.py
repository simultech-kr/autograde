"""Build a local-only comparison tool for six .50 server profiles from pinned media."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as kit
from scripts.installed_portal import baseline, scan

SOURCE = ROOT / "scripts" / "installed_portal"
TOOL = f"Autograde-Inspect-{scan.RELEASE}.pyz"
ARCHIVE = f"Autograde-Portal-Inspect-{scan.RELEASE}.zip"


def package(raw):
    if sha256(raw).hexdigest() != scan.REFERENCE:
        raise ValueError("기준 파일의 지문이 고정한 원본과 다릅니다.")
    modules = {"__main__.py": SOURCE / "main.py", "scan.py": SOURCE / "scan.py", "view.py": SOURCE / "view.py",
               "receive.py": SOURCE.parent / "institution_receiving" / "receive.py",
               "verifier.py": SOURCE.parent / "delivery_signature" / "verify.py"}
    files = {"reference.json": raw}
    for name, path in modules.items():
        files[name] = kit._read(path, 96 << 10)
        compile(files[name], name, "exec")
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def build(media, output, *, check=False):
    raw = json.dumps(baseline.build(media), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    files = {TOOL: package(raw), "README.md": kit._read(SOURCE / "README.md", 16 << 10)}
    return kit.write_bundle(output, files, ARCHIVE, check=check)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.media, args.output, check=args.check), indent=2))
