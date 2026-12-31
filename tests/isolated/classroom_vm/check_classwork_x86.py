"""Preflight, run or compare the two classwork trials on emulated Ubuntu AMD64."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classwork_x86 as trial
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require


OUTPUT = HERE.parents[2] / "build/grade219/x86"
ERROR = "AMD64 두 시험의 준비 결과와 전용 작업 경로를 확인하세요."


def check(media, output=None, work=None, node=None, *, preflight=False, verify_preflight=None,
          verify=False, run=False):
    _require(sum((preflight, verify_preflight is not None, verify, run)) == 1, ERROR)
    if run or preflight:
        _require(work and node and output == (OUTPUT if run else None), ERROR)
    else:
        _require(work is None and node is None and (bool(output) == verify), ERROR)
    host = trial.amd64()
    if run or preflight:
        host.runner.check_runtime(node)
        host.runner.profile.trusted(work)
    if not verify:
        prepared = trial.preparation(host, media)
        if preflight:
            return dict(prepared, builder_checked=True)
        if verify_preflight is not None:
            previous = json.loads(_read(verify_preflight, 32768), object_pairs_hook=_unique)
            _require(host.encode(previous) == host.encode(dict(prepared, builder_checked=True)), ERROR)
            return dict(previous=trial.PREVIOUS, release=trial.RELEASE, inputs_verified=True, builder_checked_now=False,
                        guest_started=False, installation_verified=False, production_approved=False)
    host.pair(media, output, work, node, verify=verify)
    return dict(previous=trial.PREVIOUS, release=trial.RELEASE, checked=True,
                architecture="x86_64", ubuntu="24.04", emulated=True, physical_server=False, production_approved=False,
                records={ed: sha256(_read(output / ed / "summary.json", 65536)).hexdigest()
                         for ed in trial.lesson.EDITIONS})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key == "media")
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--preflight", action="store_true", help="두 판과 기존 실행 환경 확인. 기동하지 않음")
    modes.add_argument("--verify-preflight", type=_cli_path, help="보관한 준비 기록과 원본만 대조")
    modes.add_argument("--verify", action="store_true", help="두 판의 설치 기록 대조")
    modes.add_argument("--run", action="store_true", help="두 판의 가상 서버 시험을 순서대로 실행")
    options = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(options)), sort_keys=True, indent=2))
