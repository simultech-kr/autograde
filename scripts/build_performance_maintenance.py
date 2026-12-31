"""Pack the released .39 update, offline selection guide and optional receipt tool."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom_update as builder, build_performance_start as start, performance_receipt as checks
from scripts.build_bicycle_review import manifest, publish


def build(server, output):
    if output.is_symlink() or output.parent.resolve(strict=True) != output.absolute().parent:
        raise ValueError("실제 상위 폴더의 새 경로를 지정하세요.")
    with TemporaryDirectory(dir=output.parent) as work:
        archive = Path(work) / start.ARCHIVE
        page = Path(work) / "START.html"
        digest = builder.build(server, archive, target=39)
        if digest != start.ARCHIVE_SHA256:
            raise ValueError("검토한 갱신 ZIP과 일치하지 않습니다.")
        start.build(archive, page)
        template = Path(checks.__file__).with_name("performance_receipt.html").read_bytes()
        if sha256(template).hexdigest() != checks.TEMPLATE_SHA256:
            raise ValueError("검토한 수업 결과 대조표 서식이 아닙니다.")
        files = {
            archive.name: archive.read_bytes(),
            page.name: page.read_bytes(),
            "receipt/performance_receipt.py": Path(checks.__file__).read_bytes(),
            "receipt/performance_receipt.html": template,
            "REPORT.md": (ROOT / "docs/operations/python-performance-receipt.md").read_bytes(),
        }
        files["SHA256SUMS"] = manifest(files)
        return publish(files, output)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.server, args.output)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
