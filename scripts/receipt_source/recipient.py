"""Offline receipt for the six .62 administrator files, bound to the reviewed manifest.

Only the signed branch can publish a receipt or a copy. The supplied HTML,
Markdown and archives are treated as opaque bytes even on successful receipt.
"""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __package__:
    from scripts.delivery_signature import verify
    from scripts.institution_receiving import receive
else:
    import verifier as verify
    import receive

VERSION = "R10.49.62"
PIN = "8b82f8f632452dfaddd364b5f4d159ab47c0ea9bb95d41ec1b82c9c7cd0c7db3"
require = verify._require


def catalog(raw):
    require(sha256(raw).hexdigest() == PIN, "검증기의 기준 목록이 다릅니다. 별도 경로로 다시 받으세요.")
    records = json.loads(raw)["artifacts"]
    rows = [verify._select(raw, row["name"], "institution") for row in records]
    require(len(rows) == 6 and all(r["release"] == VERSION and "chunks" in r for r in rows),
            "같은 판의 전산 담당자용 파일 여섯 개가 필요합니다.")
    return rows


def inspect(rows, folder, target=None):
    names = {r["name"] for r in rows}
    stamp = receive._directory(folder, names)
    with ExitStack() as opened:
        for row in rows:
            name = row["name"]
            stream, size = opened.enter_context(verify._regular(folder / name))
            require(size == row["size"], f"{name}의 크기가 다릅니다. 원본을 다시 받으세요.")
            if target is None:
                receive._transfer(stream, row, None)
            else:
                with receive._file(target / name) as dest:
                    receive._transfer(stream, row, dest)
        if target is not None:
            inspect(rows, target)
    require(receive._directory(folder, names) == stamp, "검사 도중 전달 폴더가 바뀌었습니다.")


def accept(raw, folder, *, files_only, signature=None, public_key=None, fingerprint=None, output=None):
    rows = catalog(raw)
    require(os.name == "posix" and type(files_only) is bool,
            "macOS 또는 Ubuntu에서 검사 방식을 선택하세요.")
    args = (signature, public_key, fingerprint)
    if files_only:
        require(all(x is None for x in args) and output is None,
                "파일 대조만으로는 서명 확인서나 사본을 만들 수 없습니다.")
    else:
        require(all(args), "서명, 공개키, 별도 경로로 받은 지문이 모두 필요합니다.")
    root = folder.absolute()
    result = dict(schema="autograde.admin-receipt.v1", release=VERSION, manifest_sha256=PIN,
                  internal_only=True, signature_verified=False, receipt_signed=False,
                  redistribution_approved=False, production_approved=False,
                  includes_server_source=True, includes_private_grading_material=True,
                  files=len(rows), bytes=sum(r["size"] for r in rows))
    with receive.destination(output, root) as stage:
        with ExitStack() as headers:
            if not files_only:
                proof = []
                for path in (signature, public_key):
                    stream, length = headers.enter_context(verify._regular(path.absolute()))
                    require(0 < length <= 4096, "서명이나 공개키 파일의 크기를 확인하세요.")
                    proof.append(stream.read(length + 1))
                    require(len(proof[-1]) == length, "검사 중 서명 또는 공개키가 변경되었습니다.")
                checked = receive.authorize(raw, *proof, fingerprint)
                result.update(signature_verified=True, signer_fingerprint=fingerprint,
                              received_signature_sha256=sha256(proof[0]).hexdigest(),
                              signature_sha256=sha256(checked["delivery.json.sig"]).hexdigest())
            if stage:
                (stage / "artifacts").mkdir(mode=0o700)
            inspect(rows, root, stage / "artifacts" if stage else None)
        result.update(files_matched=True, copied=bool(stage),
                      checked_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        if stage:
            for name, data in checked.items():
                receive._write(stage / name, data)
                require(verify._read(stage / name) == data, "저장된 서명 자료가 다릅니다.")
            receipt = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
            receive._write(stage / "receipt.json", receipt)
            require(verify._read(stage / "receipt.json") == receipt, "저장된 확인서가 다릅니다.")
    return result


def main(raw, argv=None):
    os.umask(0o077)
    parser = verify._Parser(description="Autograde 전산 담당자용 수령 확인 · 내부 시험 전용", allow_abbrev=False)
    parser.add_argument("--folder", required=True, type=Path, action="append", help="여섯 파일을 받은 폴더")
    method = parser.add_mutually_exclusive_group(required=True)
    method.add_argument("--files-only", action="count", help="서명 없이 내용만 대조. 사본 저장 불가")
    method.add_argument("--signature", type=Path, action="append", help="발행자가 서명한 delivery.json.sig")
    parser.add_argument("--public-key", type=Path, action="append", help="발행자의 Ed25519 공개키")
    parser.add_argument("--fingerprint", action="append", help="별도 경로로 받은 SHA256 공개키 지문")
    parser.add_argument("--output", type=Path, action="append", help="서명 검증 후에만 사본을 보관할 새 폴더")
    parser.add_argument("--json", action="store_true", help="자동 점검용 결과 출력")
    args = vars(parser.parse_args(argv))
    machine = args.pop("json")
    only = args.pop("files_only") or 0
    if only > 1 or any(v is not None and len(v) != 1 for v in args.values()):
        parser.error("duplicate option")
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
                "python3.12 -ISB 옵션으로 실행하세요.")
        result = accept(raw, files_only=bool(only), **{k: v[0] for k, v in args.items() if v})
    except (ValueError, OSError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "파일 경로, 접근 권한과 남은 공간을 확인하세요."
        print(f"확인 중단 · {reason}", file=sys.stderr)
        return 1
    if machine:
        print(json.dumps(result, sort_keys=True))
    else:
        label = "파일 6개 일치 · 발행자 서명 미확인" if only else "파일 6개 일치 · 발행자 서명 확인"
        print(f"{VERSION} · {label}\n내부 시험 전용입니다. 운영·재배포 승인은 별도입니다.")
        if result["copied"]:
            print("새 폴더의 receipt.json을 보관하고 artifacts/START.html에서 절차를 확인하세요.")
    return 0
