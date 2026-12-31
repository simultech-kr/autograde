"""Check the .62 → .63 lookup update and reproduce its ZIP without installing it."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_python_institution as builder
from scripts import check_ide_update as base
from scripts import check_receipt_update as receipt
from scripts.build_compact_portal import sums
from scripts.build_operations_update import PORTAL_63
from scripts.check_institution_release import compare_sources, SourceDrift
from scripts.delivery_signature.verify import _require, _unique
from scripts.maintenance import qa_run
from scripts.portal_followup import first_party
from scripts.portal_update import lookup_release as current
from scripts.qa_files import _cli_path, _read
from scripts.receipt_source import replay, repository as repo

DELTA = ROOT / "docs/testing/assets/ide-receipt86/delta.json"
DELTA_PIN = "bec49cf12bc9341c024515ab7d30a9e21acfb4ac8c8caff5ea1354a59cce78e7"
SERVER = frozenset(f"autograde/platform_{name}.py" for name in ("http", "portal", "service", "state"))
INPUTS = {"src/" + name for name in SERVER}


def reviewed():
    _require(current.previous is receipt.current and current.previous.VERSION == repo.RELEASE
             and current.previous.ARCHIVES == replay.ORIGINALS
             and current.previous.DELIVERIES[current.previous.UPDATE] == replay.UPDATE
             and current.VERSION == "R10.49.63" and PORTAL_63.release is current,
             "기준판과 갱신 대상이 다릅니다.")
    evidence = json.loads(repo.pinned(DELTA, 32 << 10, DELTA_PIN), object_pairs_hook=_unique)
    before = repo.entries(_read(ROOT / "scripts/receipt_source" / repo.LIST, 64 << 10))
    changes = evidence["changes"]
    _require(evidence["base_release"] == repo.RELEASE and evidence["base_inputs_sha256"] == repo.LIST_PIN
             and evidence["passed"] is True and changes.keys() == INPUTS
             and all(before[name] == pair["previous_sha256"] for name, pair in changes.items()),
             "개발 검토 기록과 .62 기준 소스가 다릅니다.")
    after = before | {name: pair["sha256"] for name, pair in changes.items()}
    _require(sha256(sums(after)).hexdigest() == evidence["inputs_sha256"], "검토한 소스 지문 목록이 다릅니다.")
    return changes, after


def compare(old, new, changes, checkout=None):
    """Verify exact members as well as the exact bytes selected for development 86."""
    receipt._changes(old["checks"]["member_sha256"], new["checks"]["member_sha256"],
                     SERVER | {first_party.INFO + "RECORD"})
    receipt._changes(old["source"], new["source"], INPUTS | {first_party.WHEEL.removeprefix("source/")})
    for name in INPUTS:
        for program, key in ((old, "previous_sha256"), (new, "sha256")):
            _require(program["source"][name] == program["checks"]["member_sha256"][name.removeprefix("src/")]
                     == changes[name][key], "서버와 wheel의 네 변경 파일이 검토 기록과 다릅니다.")
    return compare_sources(checkout, new["source"]) if checkout is not None else None


def _snapshot(expected):
    selected, head, dirty = builder.snapshot(ROOT, trial=True)
    _require(selected.keys() == {n for n in expected if builder.deploy._source_name(n)}, "빌드 입력 목록이 다릅니다.")
    changed = [n for n, pin in expected.items() if
               (selected[n] if n in selected else sha256(_read(ROOT / n, 5 << 20)).hexdigest()) != pin]
    if changed:
        raise SourceDrift(changed)
    return selected, head, dirty


def check(media, update_media, work, *, from_source=False):
    changes, expected = reviewed()
    baseline = _snapshot(expected) if from_source else None
    old = {ed: receipt._program(raw, current.previous, ed) for ed, raw in base._archives(media, current.previous)}
    editions = {}
    for ed, raw in base._archives(update_media, current):
        program = receipt._program(raw, current, ed)
        count = compare(old[ed], program, changes, baseline[0] if baseline else None)
        checks = program["checks"]
        editions[ed] = dict(checkout_inputs=count, wheel_sources=checks["matched_source_files"],
                            wheel_files_checked=checks["record_verified_files"], wheel_metadata=checks["metadata_sha256"],
                            wheel_sha256=checks["sha256"], requirements_unchanged=True)
    _require(old.keys() == editions.keys() == {"standard", "google"} and editions["standard"] == editions["google"],
             "표준판과 Google판을 모두 대조해야 합니다.")
    result = base.reproduce(media, work, from_source=from_source, updater=PORTAL_63, update_media=update_media)
    for folder, release in ((media, current.previous), (update_media, current)):
        repo.pinned(folder / Path(release.UPDATE).stem / release.UPDATE, 24 << 20, release.DELIVERIES[release.UPDATE])
    _require(reviewed() == (changes, expected) and (not baseline or _snapshot(expected) == baseline),
             "검사 중 소스 또는 검토 기록이 변경됐습니다.")
    return dict(result, release=current.VERSION, previous=current.previous.VERSION, previous_update_sha256=replay.UPDATE,
                signed=False, redistribution_approved=False, checkout_compared=from_source, delta_sha256=DELTA_PIN,
                changed_inputs=sorted(INPUTS), changes=changes, editions=editions)


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True, help="Parent of the .62 and .63 update folders")
    cli.add_argument("--update-media", type=_cli_path, help="Alternate parent for the staged .63 update")
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--from-source", action="store_true", help="Compare 457 checkout inputs and rebuild both editions")
    args = cli.parse_args(argv)
    updates = args.update_media or args.media
    if (not __debug__ or sys.version_info[:2] != (3, 12) or os.name != "posix" or os.geteuid() == 0
            or any(not p.is_dir() or p.resolve() != p for p in (args.media, updates))
            or args.output.is_relative_to(updates / Path(current.UPDATE).stem)):
        cli.error("일반 계정의 Python 3.12에서 두 원본 폴더와 별도 검사 위치를 확인하세요.")
    try:
        with qa_run.attempt(args.output, args.media) as (work, report):
            result = check(args.media, updates, work, from_source=args.from_source)
            size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
            report.update(result, passed=True, production_approved=False, temporary_file_bytes=size)
    except SourceDrift as exc:
        cli.exit(1, f"소스 대조 실패 · 변경된 파일 {exc.count}개. 검사 자료를 보존합니다.\n")
    except (OSError, KeyError, ValueError, RuntimeError, BadZipFile, tarfile.TarError,
            subprocess.SubprocessError, KeyboardInterrupt):
        cli.exit(1, "검사 중단 · .62와 .63 갱신본과 제작 환경을 확인하세요. 생성한 자료를 보존합니다.\n")
    print(args.output / "summary.json")


if __name__ == "__main__":
    os.umask(0o077)
    main()
