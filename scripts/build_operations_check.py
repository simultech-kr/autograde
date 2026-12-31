"""Build or check the offline schema-29 diagnostic for three reviewed releases."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_grading_check as baseline
from scripts.build_readiness_update import _archive
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Grading-Check-29-v2"
PROGRAM = baseline.PROGRAM
FILES = (*baseline.FILES, *("scripts/operations_check/" + name + ".py" for name in
                           ("__init__", "profile", "guidance", "cli")))
PROBLEM = "제출 점검기 2판의 경로와 이름, 구성 파일을 확인하세요. 기존 파일을 덮어쓰지 않습니다."


def program():
    data = {name: _read(ROOT / name, 128 << 10) for name in FILES}
    for name in ("scripts", "scripts/portal_setup", "scripts/portal_update"):
        data[name + "/__init__.py"] = b""
    entry = "from scripts.grading_check.cli import main"
    _require(baseline.MAIN.count(entry) == 1, PROBLEM)
    data["__main__.py"] = baseline.MAIN.replace(entry, "from scripts.operations_check.cli import main").encode()
    return _archive(data, python=True)


def assemble():
    files = {PROGRAM: program(), "START.txt": _read(ROOT / "scripts/operations_check/START.txt", 32 << 10)}
    files["SHA256SUMS"] = "".join(
        f"{sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files)).encode()
    archive = _archive({NAME + "/" + k: data for k, data in files.items()})
    return archive, dict(archive_sha256=sha256(archive).hexdigest(), tool_sha256=sha256(files[PROGRAM]).hexdigest(),
                         bytes=len(archive), verified=True, production_approved=False)


def build(path, *, check=False):
    _require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
             and path.name == NAME + ".zip", PROBLEM)
    raw, result = assemble()
    if not check:
        _require(not os.path.lexists(path), PROBLEM)
        _write(path, raw)
    _require(_read(path, 1 << 20) == raw, PROBLEM)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (ValueError, OSError, RuntimeError):
        parser.error(PROBLEM)
