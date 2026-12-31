"""Issue the .63 final-backup tools only for an institution retaining the exact .63 replacement."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_receipt_continuity as base
from scripts.portal_update import lookup_install as release
from scripts.qa_files import _cli_path, _read, _require

TOOL, COPY = base.TOOL, base.COPY
NAME = f"Autograde-Continuity-{release.VERSION}.zip"
REPLACEMENT = f"Autograde-Replacement-{release.VERSION}"
PINS = {
    TOOL: "a410ad185d6e24a67b5e863f92347355e18832b2b5c699c84fef79b2bfed51d2",
    COPY: "30f06699309e3156a81be6f1c9b7f3fb73532a45a4160bf49adad6685cfe1537",
}
ARCHIVE_PIN = "37e7124f08c8f9a7fde9969a8ccffc48e17edcb6efe42d089da3acf810b67837"


def tools(media):
    files = base.tools(media, release)
    _require({name: sha256(raw).hexdigest() for name, raw in files.items()} == PINS,
             "최종 백업 도구와 사본 대조 도구가 검토한 .63 원본과 일치하지 않습니다.")
    return files


def contents(media):
    files = tools(media)
    files["README.md"] = _read(ROOT / "docs/operations/final-backup-63.md", 64 << 10)
    files["CHECKLIST.html"] = _read(ROOT / "scripts/receipt_source/lookup-final-review.html", 64 << 10)
    files["SHA256SUMS"] = base.sums({name: sha256(data).hexdigest() for name, data in files.items()})
    files[NAME] = base._archive(files)
    _require(sha256(files[NAME]).hexdigest() == ARCHIVE_PIN, "복구 안내서와 배포 원본을 대조하세요.")
    return files


def build(media, output, *, check=False):
    return base.publish(media, output, release, contents, check=check)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(cli.parse_args())), sort_keys=True))
    except (OSError, ValueError, KeyError, BadZipFile, RuntimeError):
        cli.exit(1, "교체 도구와 최종 백업 원본의 지문, 별도 출력 폴더를 확인하세요.\n")
