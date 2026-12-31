"""Verify one institutional ZIP against a fixed, independently distributed catalog."""

import json
import os
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

if __package__:
    from scripts.delivery_signature import verify
    from scripts.institution_receiving import receive as transfer
    from scripts.portal_intake import intake
else:
    import intake
    import receive as transfer
    import verifier as verify


VERSION = "R10.49.55"
PINS = {
    "classroom": "ab7cd962c4c49dd283e65d9e06c150cef2fcbd98d887e22970d64a74a4fef099",
    "server": "701138d54830ae4d29732d863beefdc8303427cad3b10ce24a5ee0257eca2f9a",
}
UPDATE = f"Autograde-Portal-Update-{VERSION}.zip"


def choose(kind, edition=None, target=None):
    if kind == "update" and edition is None and target is None:
        return "server", UPDATE
    verify._require(
        kind in PINS and edition in intake.EDITIONS and target in intake.TARGETS,
        "설치 종류, 설치판과 서버 장비를 다시 선택하세요.",
    )
    return kind, f"Autograde-{kind.title()}-{VERSION}-{edition}-{target}.zip"


def select(raw, group, name):
    verify._require(
        group in PINS and sha256(raw).hexdigest() == PINS[group],
        "검증 도구의 기준 목록을 다시 확인하세요.",
    )
    return verify._select(raw, name, "institution")


def add_choice(parser):
    choices = parser.add_mutually_exclusive_group(required=True)
    for kind, label in (("classroom", "채점기 포함"), ("server", "서버 전용")):
        choices.add_argument(
            "--" + kind,
            action="append",
            nargs=2,
            metavar=("EDITION", "TARGET"),
            help=f"{label} 설치. standard 또는 google, ubuntu-amd64 / ubuntu-arm64 / macos-arm64",
        )
    choices.add_argument(
        "--update", action="append_const", const=True, help=".54에서 .55로 갱신"
    )
    parser.add_argument(
        "--fingerprint",
        action="append",
        required=True,
        help="별도 경로로 확인한 공개키 지문",
    )


def options(parser, parsed):
    args = intake.parse_options(parser, parsed)
    if "update" in args:
        classroom, server, update = (
            args.pop(k) for k in ("classroom", "server", "update")
        )
        if update:
            args["choice"] = choose("update")
        elif classroom:
            args["choice"] = choose("classroom", *classroom)
        else:
            args["choice"] = choose("server", *server)
    return args


def receive(catalogs, choice, received, fingerprint, output=None):
    group, name = choice
    raw = catalogs[group]
    row = select(raw, group, name)
    source = received.absolute()
    with transfer.destination(output, source) as work:
        copy = work / "verified" if work else None
        proof = intake._inspect(raw, source, fingerprint, row, copy)
        if copy:
            verify._require(
                intake._inspect(raw, copy, fingerprint, row) == proof,
                "검사한 사본이 원본과 다릅니다.",
            )
        receipt = {
            "schema": "autograde.institution-receipt.v1",
            "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "release": VERSION,
            "artifacts": [{k: v for k, v in row.items() if k != "chunks"}],
            "signer_fingerprint": fingerprint,
            "manifest_sha256": PINS[group],
            "signature_sha256": proof,
            "signature_verified": True,
            "receipt_signed": False,
            "production_approved": False,
        }
        if work:
            transfer._write(
                work / "receipt.json",
                (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode(),
            )
    return receipt


def main(catalogs, argv=None):
    os.umask(0o077)
    parser = verify._Parser(
        allow_abbrev=False,
        description="기관용 신규 설치 또는 .54 갱신 ZIP 한 개를 검사합니다.",
    )
    add_choice(parser)
    parser.add_argument(
        "--received",
        type=Path,
        action="append",
        required=True,
        help="발행자가 전달한 폴더",
    )
    result = parser.add_mutually_exclusive_group(required=True)
    result.add_argument(
        "--output",
        type=Path,
        action="append",
        help="검사한 사본과 기록을 저장할 새 폴더",
    )
    result.add_argument(
        "--check", action="append_const", const=True, help="검사만 진행"
    )
    try:
        args = options(parser, parser.parse_args(argv))
        args.pop("check")
        receipt = receive(catalogs, **args)
    except (OSError, RuntimeError, ValueError) as exc:
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "전달 폴더의 파일과 경로, 권한, 저장 공간을 확인하세요."
        )
        print(f"수령 확인 중단 · {message}", file=sys.stderr)
        return 1
    print("발행자 서명과 선택한 파일 일치 · " + receipt["artifacts"][0]["name"])
    print("실수업 및 재배포 승인은 별도입니다.")
    if args["output"]:
        print(
            "새 폴더의 verified/artifacts에서 ZIP을 확인하세요. 대조 기록은 receipt.json입니다."
        )
    else:
        print("검사만 완료했습니다. 보관할 때는 --output으로 새 복사본을 만드세요.")
    return 0
