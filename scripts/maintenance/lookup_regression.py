"""Check the .63 server transition and recovery with only one active batch of fixtures."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import check_lookup_handoff as handoff
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run
from scripts.maintenance.lab_regression62 import _bytes, _free
from scripts.qa_files import _cli_path, _read, _require


GROUPS = {
    "update": ("lookup_ubuntu", "ubuntu_receipt_release", "ubuntu_ide_release", "receipt_amd64",
               "ide_rehearsal", "qa_run", "lookup_update", "lookup_switch", "lookup_update_guide"),
    "replacement": ("lookup_replacement", "receipt_replacement", "server_setup", "server_operations",
                    "receipt_scope", "receipt_institution", "ide_recovery_intake"),
    "continuity": ("lookup_continuity", "receipt_continuity"),
    "records": ("continuity_records", "final_backup_tool"),
    "handoff": ("lookup_handoff",),
}


def _originals(media):
    """This developer suite expects the retained standard x86-64 classroom ZIP and both release lines."""
    kits = handoff.classroom
    previous = media / kits.BASENAME / kits.filename("ubuntu-amd64", "standard")
    pins = handoff.check(media, previous, edition="standard", target="ubuntu-amd64")["sha256"]
    for name, expected in ((kits.release.UPDATE, kits.release.DELIVERIES[kits.release.UPDATE]),
                           (kits.HELPER + ".zip", kits.release.REPLACEMENT_ZIP_PIN)):
        actual = sha256(_read(media / Path(name).stem / name, 24 << 20)).hexdigest()
        _require(actual == expected, ".62 기준 갱신·교체 ZIP을 확인하세요.")
        pins[name] = actual
    files = [f"tests/unit/test_{module}.py" for modules in GROUPS.values() for module in modules]
    _require(files and len(set(files)) == len(files), "회귀시험 목록을 확인하세요.")
    return dict(archives=pins, tests={name: sha256(_read(ROOT / name, 1 << 20)).hexdigest() for name in files})


def _completed(folder):
    _require({p.name for p in folder.iterdir()} == {"verified.json", "summary.json"},
             "검사 기록 두 개와 작업 폴더 정리 상태를 확인하세요.")
    proof, summary = (json.loads(_read(folder / name, 32 << 10), object_pairs_hook=_unique)
                      for name in ("verified.json", "summary.json"))
    _require(type(proof) is dict and type(summary) is dict and proof.get("passed") is True
             and proof.get("production_approved") is False and "scratch_removed" not in proof
             and summary.get("scratch_removed") is True and summary == dict(proof, scratch_removed=True),
             "통과 기록과 정리 결과가 일치하지 않습니다.")
    return summary


def _batch(media, output, originals, modules):
    with qa_run.attempt(output, media) as (work, result):
        tests = qa_run.run_tests(ROOT, media, work, modules)
        _require(type(tests) is int and tests > 0 and originals == _originals(media),
                 "검사 중 원본이나 시험 파일이 바뀌었거나 완료된 시험이 없어 현재 자료를 보존합니다.")
        result.update(passed=True, production_approved=False, tests=tests, modules=list(modules),
                      temporary_file_bytes=_bytes(work))
        before = _free(output)
    after = _free(output)
    receipt = _completed(output)
    _require(receipt == dict(result, scratch_removed=True), "묶음의 검사 기록이 변경됐습니다.")
    return dict(receipt, free_bytes_before_cleanup=before, free_bytes_after_cleanup=after)


def run(media, output):
    """Retain failed fixtures and earlier receipts, never reuse an old or nested output."""
    _require(not os.environ.get("AUTOGRADE_LOOKUP_TEST_KITS"), "별도 시험 경로 지정을 해제하세요.")
    with qa_run.attempt(output, media) as (work, result):
        originals = _originals(media)
        batches = {key: _batch(media, work / key, originals, modules) for key, modules in GROUPS.items()}
        _require({p.name for p in work.iterdir()} == set(GROUPS), "작업 폴더에 알 수 없는 파일이 있습니다.")
        for key, item in batches.items():
            expected = {k: v for k, v in item.items() if not k.startswith("free_bytes_")}
            _require(_completed(work / key) == expected, "앞선 묶음의 검사 기록이 바뀌었습니다.")
        result.update(passed=True, production_approved=False, release=handoff.release.VERSION,
                      tests=sum(b["tests"] for b in batches.values()), batches=batches, originals=originals,
                      largest_batch_bytes=max(b["temporary_file_bytes"] for b in batches.values()),
                      temporary_file_bytes=sum(b["temporary_file_bytes"] for b in batches.values()) + _bytes(work))
    return _completed(output)


def verify(media, output):
    """Re-read the two receipts and original pins without running tests or deleting any files."""
    receipt = _completed(output)
    batches = receipt.get("batches")
    _require(receipt.get("release") == handoff.release.VERSION and receipt.get("originals") == _originals(media)
             and type(batches) is dict and batches.keys() == GROUPS.keys(), "기관 원본과 시험 묶음을 확인하세요.")
    for key, modules in GROUPS.items():
        item = batches[key]
        _require(type(item) is dict and item.get("passed") is True and item.get("scratch_removed") is True
                 and item.get("production_approved") is False and item.get("modules") == list(modules)
                 and type(item.get("tests")) is int and item["tests"] > 0
                 and type(item.get("temporary_file_bytes")) is int and item["temporary_file_bytes"] >= 0,
                 "묶음별 완료 기록을 확인하세요.")
    sizes = [b["temporary_file_bytes"] for b in batches.values()]
    _require(receipt.get("tests") == sum(b["tests"] for b in batches.values())
             and receipt.get("largest_batch_bytes") == max(sizes)
             and type(receipt.get("temporary_file_bytes")) is int and receipt["temporary_file_bytes"] >= sum(sizes),
             "전체 완료 기록을 확인하세요.")
    return receipt


def main(argv=None):
    cli = ArgumentParser(description="R10.49.63 갱신·복원 회귀시험과 묶음별 자동 정리", allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path, help="새 결과 폴더 또는 대조할 기존 검사 폴더")
    cli.add_argument("--verify", action="store_true", help="기존 검사 기록과 원본만 대조")
    args = cli.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.name == "posix" and os.getuid() == os.geteuid() != 0):
        cli.error("Mac 또는 Linux 일반 계정에서 Python 3.12 시험 환경의 python -IB를 사용하세요.")
    os.umask(0o077)
    try:
        result = (verify if args.verify else run)(args.media, args.output)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError, ParseError, BadZipFile, RecursionError):
        cli.exit(1, "검사 중단 · 원본과 결과 경로, 중단된 묶음의 tests.log를 확인하세요. 기존 자료는 보존됩니다.\n")
    print(json.dumps({k: result[k] for k in ("release", "tests", "largest_batch_bytes", "temporary_file_bytes",
                                           "passed", "scratch_removed", "production_approved")}, sort_keys=True))


if __name__ == "__main__":
    main()
