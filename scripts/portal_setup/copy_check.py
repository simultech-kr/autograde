"""최종 백업 복사본 대조 · R10.49.61 내부 평가용. 압축을 풀거나 서버를 실행하지 않습니다."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

from scripts.delivery_signature.verify import _regular
from scripts.deploy import deployment_config as config
from scripts.portal_setup import continuity, driver, operations as ops


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "입력값과 중복 옵션을 확인하세요. --help로 사용법을 볼 수 있습니다.\n")


def arguments(argv):
    parser = Parser(prog="python3.12 -ISB Autograde-CheckCopy.pyz", description=__doc__, allow_abbrev=False)
    for name, text, kind in (
            ("profile", "설치할 때 보관한 classroom.json", Path),
            ("archive", "복사해 둔 백업 파일", Path), ("record", "복사해 둔 최종 기록 폴더", Path),
            ("snapshot-id", "독립 대장의 백업 ID", str), ("archive-sha256", "독립 대장의 백업 파일 지문", str),
            ("record-sha256", "독립 대장의 최종 기록 지문", str)):
        parser.add_argument("--" + name, required=True, action="append", type=kind, help=text)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    for key, values in vars(args).items():
        if isinstance(values, list):
            if len(values) != 1:
                parser.error("duplicate")
            setattr(args, key, values[0])
    return args


HINTS = {
    "profile": "처음 설치할 때 별도로 보관한 기관 설정 파일을 확인하세요.",
    "ledger": "독립 대장에서 같은 건의 백업 ID와 두 SHA-256 값을 확인하세요.",
    "record": "기록 폴더의 소유자 권한, proof.json과 closures.json 및 기록 지문을 확인하세요.",
    "mismatch": "최종 기록이 맞지 않습니다. 기관 ID, 설치판, 백업 ID와 지문을 확인하세요.",
    "archive": "백업 사본의 위치, 소유자 전용 권한과 파일 손상을 확인하세요. 원본을 보존하세요.",
    "changed": "대조 도중 파일이나 기록이 바뀌었습니다. 복사가 끝난 뒤 다시 확인하세요.",
    "interrupted": "대조를 중단했습니다. 복사본을 확인한 뒤 다시 실행하세요.",
    "matched": "세 파일이 대장과 일치합니다. 원본을 유지한 채 격리된 새 설치에서 복원 연습을 진행하세요.",
}


def check(args):
    """The ledger is independent. Do not read expected digests from the transfer media."""
    phase = "ledger"
    try:
        sid = args.snapshot_id
        digest, pin = args.archive_sha256.lower(), args.record_sha256.lower()
        continuity.require(ops.ID.fullmatch(sid) and ops.HASH.fullmatch(digest) and ops.HASH.fullmatch(pin))
        phase = "profile"
        with _regular(args.profile.absolute()) as (stream, length):
            continuity.require(0 < length <= config.MAX_PROFILE_BYTES)
            raw = stream.read(length + 1)
        settings = config.validate_profile(ops._object(raw))
        continuity.require(settings["deployment"] == "institution" and settings["platform"] in ("ubuntu", "macos"))
        edition = "google" if settings.get("google_client_enabled") else "standard"
        release = settings["installation_id"] + "-" + ops.MANIFESTS[edition][:16]
        phase = "record"
        folder = args.record.absolute()
        proof = continuity._load(folder, pin)
        phase = "mismatch"
        continuity.validate(proof, sid, digest, release)
        phase = "archive"
        path = args.archive.absolute()
        continuity.require(ops._private(path.parent) and not path.is_relative_to(folder))
        with _regular(path) as (stream, size):
            ops._stamp(path, stream, size, digest)
            phase = "changed"
            continuity.require(continuity._load(folder, pin) == proof)
        return "matched"
    except KeyboardInterrupt:
        return "interrupted"
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        # No paths, database counts, contents of the ledger or raw exceptions in the receipt.
        return phase


def main():
    args = arguments(sys.argv[1:])
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or os.getuid() == 0 or os.geteuid() != os.getuid()):
        print("일반 계정에서 python3.12 -ISB Autograde-CheckCopy.pyz 명령을 사용하세요.", file=sys.stderr)
        return 2
    code = check(args)
    result = dict(ok=code == "matched", code=code, action="check_copy", release=driver.VERSION,
                  latest_data_compared=False, restore_tested=False, production_approved=False,
                  signed=False, message=HINTS[code])
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        print(result["message"])
        if result["ok"]:
            print("최신 변경과 권한 검토, 복원 시험이 별도로 필요합니다.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
