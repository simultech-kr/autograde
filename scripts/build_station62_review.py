"""Package a read-only reviewer with the exact .62 receipt rules and renderer, without wheels or graders."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import station62_review as review
from scripts.build_compact_portal import archive
from scripts.qa_files import _cli_path, _read, _require

ISSUED = {
    "amd64": "3b344d2870bc543524e60a3ffd1373eb76391fa86dfd49c09703819b5c5cbb75",
    "arm64": "820656c07a72f8ccf15beee07c43fa3c6361298a81d1a20867899439f73efea2",
}
NAME = f"Autograde-Station-Review-{review.RELEASE}.pyz"


def reader(raw, pin):
    """Only the pinned station's importable report reader is retained. Never execute a received tool."""
    _require(review.digest(raw) == pin, "발행한 점검 도구의 지문과 다릅니다.")
    with ZipFile(BytesIO(raw)) as source:
        code = source.read("__main__.py")
        spec = json.loads(code.split(b"PACK = ")[1].split(b"REPORT_LIMIT = ")[0])
        modules = {name: source.read(name) for name in source.namelist() if name.startswith("scripts/")}
    # Leave out installation, cleanup, Docker, and the CLI entry point.
    head = code[:code.index(b"PACK = ")]
    head = head.replace(b"from scripts.maintenance import qa_run\n", b"")
    modules["scripts/station62_reader.py"] = (
        head + code[code.index(b"REPORT_LIMIT = "):code.index(b"def unpack(")]
        + code[code.index(b"def receipt("):code.index(b"def child(")])
    for name in ("scripts/maintenance/__init__.py", "scripts/maintenance/qa_run.py", "scripts/station62_media.py"):
        del modules[name]
    compile(modules["scripts/station62_reader.py"], "station62_reader.py", "exec")
    return {key: spec[key] for key in ("cpu", "release", "capacity", "servers", "receipts")}, modules


def contents(station):
    catalog, files = {}, {}
    for cpu, pin in ISSUED.items():
        name = f"Autograde-Station-{review.RELEASE}-ubuntu-{cpu}.pyz"
        spec, modules = reader(_read(station / cpu / name, 12 << 20), pin)
        _require(not files or files == modules, "두 CPU의 검사 기준이 다릅니다.")
        files = modules
        catalog[cpu] = dict(sha256=pin, spec=spec)
    files["__main__.py"] = ("from scripts.station62_review import main\nraise SystemExit(main("
                            + json.dumps(catalog, sort_keys=True, separators=(",", ":")) + "))\n").encode()
    for module in ("station62_review", "station62_review_page"):
        files["scripts/" + module + ".py"] = _read(HERE / (module + ".py"), 32 << 10)
    _require(all(name.endswith(".py") for name in files), "검토 도구에 실행 환경이 포함되었습니다.")
    return files


def build(station, path, check=False):
    _require(path.name == NAME and not path.is_relative_to(station), "원본과 분리해 " + NAME + " 이름으로 저장하세요.")
    raw = archive(contents(station))
    _require(len(raw) <= 128 << 10, "검토 도구의 크기를 확인하세요.")
    review.output(path, raw, check)
    return dict(checked=check, file=path.name, release=review.RELEASE, sha256=review.digest(raw),
                size=len(raw), stations=ISSUED, signed=False, production_approved=False)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--station", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(build(args.station, args.output, args.check), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
