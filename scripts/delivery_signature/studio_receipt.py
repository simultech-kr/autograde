"""Explicit inspection of unsigned demos. By default require a full publisher signature."""
from contextlib import ExitStack
from hashlib import file_digest
import os
from pathlib import Path
import sys

import cohort_receipt as signed
import verifier


def _inspect(manifest, audience, directory):
    verifier._require(os.name == "posix", "Ubuntu 또는 macOS에서 실행하세요.")
    rows = signed._items(manifest, audience)
    names = {row["name"] for row in rows}
    original = signed._contents(directory, names)
    with ExitStack() as stack:
        # Keep every input guarded until the last hash is checked.
        for row in rows:
            stream, size = stack.enter_context(verifier._regular(directory / row["name"]))
            verifier._require(size == row["size"] and file_digest(stream, "sha256").hexdigest() == row["sha256"],
                              f'{row["name"]} 파일의 크기 또는 내용이 다릅니다. 원본을 다시 받으세요.')
    verifier._require(original == signed._contents(directory, names), "검사 중 수령 폴더가 변경되었습니다.")
    return len(rows)


def main(manifest):
    if "--contents-only" not in sys.argv[1:]:
        return signed.main(manifest)
    parser = verifier._Parser(allow_abbrev=False, description="서명 없는 시연용 ZIP 대조 · 발행자 미확인")
    parser.add_argument("--contents-only", action="count", required=True)
    parser.add_argument("--audience", choices=("instructor", "institution"), action="append", required=True)
    parser.add_argument("--directory", type=Path, action="append", required=True)
    args = parser.parse_args()
    if args.contents_only != 1 or len(args.audience) != 1 or len(args.directory) != 1:
        parser.error("duplicate option")
    try:
        count = _inspect(manifest, args.audience[0], args.directory[0].absolute())
    except (OSError, RuntimeError, ValueError) as exc:
        reason = str(exc) if type(exc) is ValueError else "ZIP 폴더와 접근 권한을 확인하세요."
        print(f"시연 자료 대조 실패 · {reason}", file=sys.stderr)
        return 1
    print(f"{signed.RELEASE} ZIP {count}개 내용 일치 · 발행자 미확인 · 수령 기록을 발급하지 않습니다.")
    return 0
