"""Verify .61 → .62 against both source archives and reproduce the offline updater.

Read only the .61 and .62 update ZIPs. Do not install or import packaged code.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_python_institution as builder
from scripts import check_ide_update as base
from scripts.build_operations_update import PORTAL_62
from scripts.check_institution_release import compare_sources, SourceDrift
from scripts.delivery_signature.verify import _require, _unique
from scripts.maintenance import qa_run
from scripts.portal_followup import first_party
from scripts.portal_update import receipt_release as current
from scripts.qa_files import _cli_path


SERVER = frozenset(f"autograde/{module}.py" for module in (
    "asgi_server", "operations", "operations_live_browser", "operations_live_view", "platform_http"
))
WEB = frozenset(("web/src/features/student/PythonSubmission.tsx", "web/src/features/student/StudentPortal.tsx",
                 "web/tests/student-continuity.test.ts"))


def _program(data, release, edition):
    files, _ = first_party._server(data, SimpleNamespace(release=release), edition)
    with ZipFile(BytesIO(files[first_party.WHEEL])) as wheel:
        metadata = wheel.read(first_party.INFO + "METADATA")
    checks = first_party._wheel(files, metadata)
    source = json.loads(files[first_party.MANIFEST], object_pairs_hook=_unique)
    _require(len(source) == 447 and all(sha256(files["source/" + name]).hexdigest() == pin
                                        for name, pin in source.items()), "서버 소스 대조가 실패했습니다.")
    return dict(checks=checks, source=source)


def _changes(before, after, allowed):
    _require(before.keys() == after.keys(), "파일 추가 또는 누락을 확인하세요.")
    actual = {name for name, pin in before.items() if after[name] != pin}
    _require(actual == allowed, "검토한 웹 제출 변경 범위와 다릅니다.")


def compare(old, new, checkout):
    _changes(old["checks"]["member_sha256"], new["checks"]["member_sha256"],
             SERVER | {first_party.INFO + "RECORD"})
    _changes(old["source"], new["source"],
             {"src/" + name for name in SERVER} | WEB | {first_party.WHEEL.removeprefix("source/")})
    return compare_sources(checkout, new["source"]) if checkout is not None else None


def check(media, update_media, work, *, from_source=False):
    """Verify both editions before reporting one result. Prior installer pins remain immutable."""
    baseline = builder.snapshot(ROOT, trial=True) if from_source else None
    old = {ed: _program(raw, current.previous, ed) for ed, raw in base._archives(media, current.previous)}
    editions = {}
    for ed, raw in base._archives(update_media, current):
        new = _program(raw, current, ed)
        count = compare(old[ed], new, baseline[0] if baseline else None)
        checks = new["checks"]
        editions[ed] = dict(checkout_inputs=count, wheel_sources=checks["matched_source_files"],
                            wheel_files_checked=checks["record_verified_files"],
                            wheel_metadata=checks["metadata_sha256"], requirements_unchanged=True)
    _require(set(editions) == set(old) == {"standard", "google"}
             and editions["standard"] == editions["google"], "두 판의 서버 구성품이 다릅니다.")
    result = base.reproduce(media, work, from_source=from_source, updater=PORTAL_62, update_media=update_media)
    if baseline:
        _require(builder.snapshot(ROOT, trial=True) == baseline, "대조 중 작업 폴더가 변경됐습니다.")
    return dict(result, release=current.VERSION, previous=current.previous.VERSION,
                signed=False, redistribution_approved=False, checkout_compared=from_source,
                changed_inputs=sorted({"src/" + s for s in SERVER} | WEB), editions=editions)


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True, help="Parent of the .61 and .62 update folders")
    cli.add_argument("--update-media", type=_cli_path, help="Alternate folder containing only the .62 update")
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--from-source", action="store_true", help="Compare the checkout and rebuild both server archives")
    args = cli.parse_args(argv)
    updates = args.update_media or args.media
    if (not __debug__ or sys.version_info[:2] != (3, 12) or os.name != "posix" or os.geteuid() == 0
            or any(not p.is_dir() or p.resolve() != p for p in (args.media, updates))
            or args.output.is_relative_to(updates / Path(current.UPDATE).stem)):
        cli.error("일반 계정의 Python 3.12에서 두 원본 폴더와 별도 검사 위치를 확인하세요.")
    try:
        with qa_run.attempt(args.output, args.media) as (work, report):
            result = check(args.media, updates, work, from_source=args.from_source)
            size = sum(p.stat().st_size for p in work.iterdir() if p.is_file() and not p.is_symlink())
            report.update(result, passed=True, production_approved=False, temporary_file_bytes=size)
    except SourceDrift as exc:
        cli.exit(1, f"소스 대조 실패 · 변경된 파일 {exc.count}개. 검사 자료를 보존합니다.\n")
    except (OSError, KeyError, ValueError, RuntimeError, BadZipFile, subprocess.SubprocessError):
        cli.exit(1, "검사 중단 · 두 갱신본과 제작 환경을 확인하세요. 기존 파일을 보존합니다.\n")
    print(args.output / "summary.json")


if __name__ == "__main__":
    os.umask(0o077)
    main()
