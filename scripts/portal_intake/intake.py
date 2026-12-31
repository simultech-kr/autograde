"""One server install OR the program-only update, with no dependency on the other six files."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __package__:
    from scripts.delivery_signature import verify
    from scripts.institution_receiving import receive as transfer
else:
    import verifier as verify
    import receive as transfer


RELEASE = "R10.49.52"
PIN = "34172d7afbdcfbf1a7a04d01e04542705a413b95b15a026a31a9ce639a5b068d"
UPDATE = f"Autograde-Portal-Update-{RELEASE}.zip"
EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")


def install(edition, target):
    if edition not in EDITIONS or target not in TARGETS:
        raise ValueError("계정 방식과 대상 장비를 확인하세요.")
    return f"Autograde-Server-{RELEASE}-{edition}-{target}.zip"


def names():
    return {install(ed, target) for ed in EDITIONS for target in TARGETS} | {UPDATE}


def selected(raw, name):
    """Validate the fixed catalog, then bind verification to a human-selected task."""
    verify._require(sha256(raw).hexdigest() == PIN, "수령 검사 도구의 원본 목록을 확인하세요.")
    row = verify._select(raw, name, "institution")
    entries = json.loads(raw)["artifacts"]
    verify._require({entry["name"] for entry in entries} == names()
                    and all(entry["audience"] == "institution" and entry["release"] == RELEASE
                            and "chunks" in entry for entry in entries), "기관 평가판 목록이 다릅니다.")
    return row


def _artifact(path, row, dest=None):
    with verify._regular(path) as (source, size):
        verify._require(size == row["size"], "배포 파일 크기가 다릅니다. 같은 판의 원본을 다시 받으세요.")
        if dest is None:
            transfer._transfer(source, row, None)
        else:
            with transfer._file(dest) as output:
                transfer._transfer(source, row, output)
            verify._check_content(dest, row)


def _inspect(raw, root, fingerprint, row, dest=None):
    assets = root / "artifacts"
    original = transfer._directory(root, transfer.HEAD | {"artifacts"}, "artifacts")
    before = transfer._directory(assets, {row["name"]})
    with ExitStack() as stack:
        header = {}
        for name in sorted(transfer.HEAD):
            stream, size = stack.enter_context(verify._regular(root / name))
            limit = len(raw) if name == "delivery.json" else 4096
            verify._require(0 < size <= limit, f"{name} 크기가 다릅니다.")
            header[name] = stream.read(size + 1)
            verify._require(len(header[name]) == size, "검사 중 전달 파일이 변경되었습니다.")
        verify._require(raw == header["delivery.json"], "전달받은 목록이 독립 검증 도구와 다릅니다.")
        transfer.authorize(raw, header["delivery.json.sig"], header["publisher.pub"], fingerprint)
        copy = None
        if dest is not None:
            (dest / "artifacts").mkdir(mode=0o700, parents=True)
            for name, data in header.items():
                transfer._write(dest / name, data)
            copy = dest / "artifacts" / row["name"]
        _artifact(assets / row["name"], row, copy)
    verify._require(transfer._directory(root, transfer.HEAD | {"artifacts"}, "artifacts") == original
                    and transfer._directory(assets, {row["name"]}) == before, "검사 중 원본 자료가 변경되었습니다.")
    return sha256(header["delivery.json.sig"]).hexdigest()


def receive(raw, received, name, fingerprint, output=None):
    root = received.absolute()
    row = selected(raw, name)
    with transfer.destination(output, root) as stage:
        signature = _inspect(raw, root, fingerprint, row, stage / "verified" if stage else None)
        if stage:
            verify._require(_inspect(raw, stage / "verified", fingerprint, row) == signature,
                            "복사한 자료가 원본과 다릅니다.")
        receipt = dict(schema="autograde.institution-receipt.v1", release=RELEASE,
                       verified_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       artifacts=[{k: v for k, v in row.items() if k != "chunks"}],
                       signer_fingerprint=fingerprint, manifest_sha256=PIN, signature_sha256=signature,
                       signature_verified=True, receipt_signed=False, production_approved=False)
        if stage:
            transfer._write(stage / "receipt.json", (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode())
    return receipt


def add_choice(parser):
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--install", nargs=2, action="append", metavar=("EDITION", "TARGET"),
                        help="standard 또는 google, macos-arm64 / ubuntu-amd64 / ubuntu-arm64")
    choice.add_argument("--update", action="append_const", const=True, help="기존 .51을 .52로 갱신")


def parse_options(parser, opts):
    values = vars(opts).copy()
    if any(len(v) != 1 for v in values.values() if isinstance(v, list)):
        parser.error("각 인자를 한 번만 지정하세요.")
    if "install" in values:
        pair, update = values.pop("install"), values.pop("update")
        values["name"] = UPDATE if update else install(*pair[0])
    return {key: value[0] if isinstance(value, list) else value for key, value in values.items()}


def main(raw, argv=None):
    os.umask(0o077)
    parser = verify._Parser(description="기관 시험용 설치 또는 갱신 ZIP 한 개의 발행자와 내용을 확인합니다.",
                            allow_abbrev=False)
    add_choice(parser)
    parser.add_argument("--received", required=True, type=Path, action="append")
    parser.add_argument("--fingerprint", required=True, action="append", help="별도 경로로 확인한 발행자 지문")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="append_const", const=True, help="검사만 진행")
    mode.add_argument("--output", action="append", type=Path, help="검사한 자료와 대조 기록을 복사할 새 폴더")
    try:
        options = parse_options(parser, parser.parse_args(argv))
        options.pop("check")
        result = receive(raw, **options)
    except (ValueError, OSError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "원본과 출력 경로, 권한, 공간을 확인하세요."
        print(f"수령 확인 중단 · {reason}", file=sys.stderr)
        return 1
    print("발행자 서명과 선택한 파일 일치 · " + result["artifacts"][0]["name"])
    print("실수업 및 재배포 승인은 별도입니다.")
    if options["output"]:
        print("새 폴더의 verified/artifacts에서 ZIP을 확인하세요. 대조 기록은 receipt.json입니다.")
    else:
        print("검사만 완료했습니다. 보관할 때는 --output으로 새 복사본을 만드세요.")
    return 0
