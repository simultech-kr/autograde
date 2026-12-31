"""Recheck the internal server media, adjacent update and rollback tests without retaining test copies."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_trial as trial, check_institution_release as release
from scripts.delivery_signature.verify import _require
from scripts.maintenance.qa_run import attempt, run_tests
from scripts.portal_compact import rebuild
from scripts.portal_followup import first_party
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog
from scripts.qa_files import _cli_path


TESTS = ("account_update", "menu_release", "start_update", "portal_reassemble", "portal_trial",
         "account_handbook", "followup_first_party", "institution_release_check", "portal_intake_access")


def check_history(media, root):
    """The complete regression suite needs earlier releases too. Never accept a skipped test."""
    return run_tests(ROOT, media, root, TESTS)


def inspect_updater(media, board, root):
    """Exercise the pinned offline rebuilder, one platform at a time, without installing anything."""
    number, spec = board.number, board.release
    previous = spec.previous
    folder = trial.folder(media, "Intake", number)
    helper = root / "Autograde-Rebuild.pyz"
    with helper.open("xb") as dest:
        dest.write(trial.verified(folder / helper.name, spec.REBUILD_PIN, 16 << 20))
    update = catalog.source(media, spec.UPDATE, number)
    pins = rebuild._pins(spec)
    previous_pins = rebuild._pins(previous)
    _require(len(pins) == 6 and pins.keys() == previous_pins.keys(), "직전 설치본 목록이 다릅니다.")
    checked = {}
    for name, expected in sorted(pins.items()):
        outer = name.replace("Compact-", f"Server-{previous.VERSION}-")
        source = catalog.source(media, outer, number - 1)
        archive = trial.verified(source, previous.DELIVERIES[outer], 160 << 20)
        with ZipFile(BytesIO(archive)) as opened:
            data = opened.read(name)
        del archive
        _require(sha256(data).hexdigest() == previous_pins[name], "직전 설치본 내용이 다릅니다.")
        local = root / name
        with local.open("xb") as out:
            out.write(data)
        del data
        dest = root / "result"
        command = [sys.executable, "-ISB", helper, "--previous", local, "--update", update, "--output", dest]
        proc = subprocess.run(command, check=True, capture_output=True, timeout=180)
        answer = json.loads(proc.stdout)
        _require(answer == dict(ok=True, release=spec.VERSION, file=name, sha256=expected,
                                installation_changed=False, production_approved=False),
                 "재구성 도구의 결과가 다릅니다.")
        trial.verified(dest / name, expected, 160 << 20)
        checked[name] = expected
        (dest / name).unlink()
        dest.rmdir()
        local.unlink()
    return checked


def verify_graders(media, number):
    """Stream each classroom ZIP into a digest. Do not keep six copies of the same server."""
    from scripts import build_classroom55 as kits, build_classroom55_receipt as receipt

    expected = json.loads(receipt.manifests(number)["classroom"])["artifacts"]
    pins = {row["name"]: (row["sha256"], row["size"]) for row in expected}
    version = kits.selected(number).release.VERSION
    _require(len(pins) == len(expected) == 6, "채점기 포함판 6종의 기준을 확인하세요.")
    for platform in kits.guide.TARGETS:
        for edition in kits.guide.EDITIONS:
            name = f"Autograde-Classroom-{version}-{edition}-{platform}.zip"
            observed = kits.serialize(kits.assemble(media, platform, edition, number))
            _require(observed == pins.get(name), f"{name} 재조립 결과가 수령 목록과 다릅니다.")
    return dict(archives=len(pins), bytes=sum(size for _, size in pins.values()),
                written_to_disk=False, installed=False)


def verify(media, output, number, *, compare=False, history=False, graders=False):
    _require(media.resolve(strict=True) == media and media.is_dir(), "원본의 실제 폴더를 확인하세요.")
    board = for_number(number)
    with attempt(output, media) as (scratch, result):
        issued = trial.check(media, number=number)
        inputs = release.inspect_source(media, board, compare)
        own = first_party.collect(media, number=number)["comparison"]
        installation = inspect_updater(media, board, scratch)
        if graders:
            result["grader_rebuild"] = verify_graders(media, number)
        release.reproduce(media, board, issued)
        count = check_history(media, scratch) if history else None
        _require(issued == trial.check(media, number=number), "검사 도중 설치 자료가 바뀌었습니다.")
        if compare:
            _require(inputs == release.inspect_source(media, board, True), "검사 도중 서버 소스가 바뀌었습니다.")
        result.update(issued, source=inputs, history_passed=count, reconstructed=installation,
                      changed_modules=len(own["changed_payload_members"]), added=own["added_members"],
                      previous=board.release.previous.VERSION, reproduced=True, passed=True)
    return json.loads((output / "summary.json").read_bytes())


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--release", type=int, choices=tuple(n for n in trial.TRIALS if n >= 55), required=True)
    cli.add_argument("--compare-source", action="store_true")
    cli.add_argument("--with-grader", action="store_true", help="채점기 포함판 6종을 파일 저장 없이 재조립합니다.")
    cli.add_argument("--with-history", action="store_true", help="이전 판 원본과 pytest가 필요합니다.")
    args = cli.parse_args()
    if os.name != "posix" or os.geteuid() == 0 or sys.version_info[:2] != (3, 12) or not __debug__:
        cli.error("일반 사용자로 Python 3.12를 사용하세요.")
    os.umask(0o077)
    try:
        result = verify(args.media, args.output, args.release, compare=args.compare_source,
                        history=args.with_history, graders=args.with_grader)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
        cli.exit(1, f"검사 중단 · {exc}\n새로 생성한 검사 폴더가 있다면 보존됩니다.\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
