"""Build a standalone evaluator without modifying the pinned .61 installer or operator."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as bundle
from scripts.build_compact_portal import archive
from scripts.portal_update import ide_release as release
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Continuity.pyz"
NAME = "Autograde-Continuity-" + release.VERSION + ".zip"


def tool(operations):
    source = _read(operations, 1 << 20)
    _require(sha256(source).hexdigest() == release.OPERATOR_ZIP_PIN, "원본 .61 운영 도구 ZIP을 확인하세요.")
    with ZipFile(BytesIO(source)) as outer:
        with ZipFile(BytesIO(outer.read("Autograde-Operate.pyz"))) as archive_in:
            parts = {name: archive_in.read(name) for name in archive_in.namelist() if name != "__main__.py"}
    for name in ("continuity", "frozen_source", "continuity_cli"):
        path = f"scripts/portal_setup/{name}.py"
        data = _read(ROOT / path, 64 << 10)
        compile(data, path, "exec")
        parts["__main__.py" if name == "continuity_cli" else path] = data
    return archive(parts)


def build(operations, output, check=False):
    files = {TOOL: tool(operations), "README.md": _read(ROOT / "docs/operations/final-backup-61.md", 64 << 10),
             "CHECKLIST.html": _read(ROOT / "scripts/portal_setup/final_review.html", 32 << 10)}
    return dict(release=release.VERSION, checked=check, production_approved=False, signed=False,
                sha256=bundle.write_bundle(output, files, NAME, check=check))


def build_copy_check(operations, output, check=False):
    """Keep the previous operator and its packaging byte-for-byte reproducible."""
    source = tool(operations)
    _require(sha256(source).hexdigest() == "69fd2418acaf92c5f145ee4d7db39c8a18ef81af181fd98d25be13788aab34b4",
             "기존 .61 최종 백업 도구를 확인하세요.")
    with ZipFile(BytesIO(source)) as original:
        parts = {name: original.read(name) for name in original.namelist() if name != "__main__.py"}
    main = _read(ROOT / "scripts/portal_setup/copy_check.py", 32 << 10)
    compile(main, "__main__.py", "exec")
    parts["__main__.py"] = main
    files = {"Autograde-CheckCopy.pyz": archive(parts),
             "README.md": _read(ROOT / "docs/operations/backup-copy-61.md", 32 << 10)}
    name = f"Autograde-CheckCopy-{release.VERSION}.zip"
    return dict(release=release.VERSION, checked=check, production_approved=False, signed=False,
                sha256=bundle.write_bundle(output, files, name, check=check))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operations", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--copy-check", action="store_true", help="복사본 대조 전용 도구 조립")
    args = parser.parse_args()
    os.umask(0o077)
    selected = build_copy_check if args.copy_check else build
    print(json.dumps(selected(args.operations, args.output, args.check), sort_keys=True))
