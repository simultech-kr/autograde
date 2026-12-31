"""Reproduce the small, unsigned offline switch checker for .62 and .63 test installations."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_admin_verifier as kit
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Switch-Check-R10.49.63.zip"
CHECKER = "check_portal_switch.py"


def contents():
    files = {CHECKER: _read(ROOT / "scripts" / CHECKER, 32 << 10),
             "README.md": _read(ROOT / "docs/operations/switch-check-63.md", 32 << 10)}
    compile(files[CHECKER], CHECKER, "exec", dont_inherit=True)
    files["SHA256SUMS"] = kit.sums({k: sha256(v).hexdigest() for k, v in files.items()})
    files[TOOL] = kit._archive(files)
    return files


def build(output, *, check=False):
    files = contents()
    if not check:
        with receive.destination(output, ROOT) as stage:
            for name, raw in files.items():
                receive._write(stage / name, raw)
            kit.check_files(stage, files)
            _require(contents() == files, "점검 도구 원본이 바뀌어 배포본 생성을 중단했습니다.")
    kit.check_files(output, files)
    _require(contents() == files, "점검 도구 원본이 바뀌었습니다.")
    return dict(checked=check, internal_only=True, production_approved=False, publisher_verified=False,
                sha256={k: sha256(v).hexdigest() for k, v in files.items()}, archive_bytes=len(files[TOOL]))


def main():
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", required=True, type=_cli_path, help="저장소 외부의 새 폴더")
    cli.add_argument("--check", action="store_true", help="기존 결과를 변경 없이 대조")
    args = cli.parse_args()
    try:
        result = build(args.output, check=args.check)
    except (ValueError, OSError, SyntaxError) as exc:
        error = str(exc) if isinstance(exc, ValueError) else "도구 소스와 폴더 경로·권한을 확인하세요."
        cli.exit(1, f"점검 도구 준비 중단 · {error}\n")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
