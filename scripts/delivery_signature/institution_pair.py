"""Extra command embedded only in an independently obtained two-file verifier."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys

import verifier


def _pair(manifest, directory, signature, public_key, fingerprint):
    rows = json.loads(manifest)["artifacts"]
    verifier._require(os.name == "posix" and len(rows) == 2 and rows[0]["release"] == rows[1]["release"],
                      "같은 판의 기관용 ZIP 두 개가 필요합니다.")
    items = [verifier._select(manifest, item["name"], "institution") for item in rows]
    with ExitStack() as checked:
        # Keep both files open for the entire operation, including the check
        # that neither identity nor contents changed during verification.
        key = verifier._public_key(verifier._read(public_key), fingerprint)
        proof = verifier._read(signature)
        namespace = "autograde-evaluation-v1@simultech-kr"
        verifier._authenticate(manifest, verifier._signature(proof, key, namespace), key, namespace)
        for item in items:
            path = directory / item["name"]
            try:
                stream, size = checked.enter_context(verifier._regular(path))
                verifier._require(size == item["size"] and file_digest(stream, "sha256").hexdigest() == item["sha256"],
                                  "배포 목록의 크기 또는 내용과 다릅니다.")
            except (OSError, ValueError) as exc:
                raise ValueError(f'{item["name"]} 파일의 위치, 링크 여부와 내용을 확인하세요.') from exc
    return {"schema": "autograde.institution-receipt.v1", "release": items[0]["release"],
            "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "artifacts": items, "signer_fingerprint": fingerprint,
            "manifest_sha256": sha256(manifest).hexdigest(), "signature_sha256": sha256(proof).hexdigest(),
            "signature_verified": True, "production_approved": False, "receipt_signed": False}


def main(manifest, *, practice):
    if sys.argv[1:2] != ["pair"]:
        return verifier.main(manifest, practice=practice)
    parser = verifier._Parser(allow_abbrev=False, description="기관용 ZIP 두 개를 확인하고 수령 기록을 새 파일에 저장합니다.")
    for flag in ("directory", "signature", "public-key", "fingerprint", "receipt"):
        parser.add_argument("--" + flag, type=str if flag == "fingerprint" else Path, required=True, action="append")
    values = vars(parser.parse_args(sys.argv[2:]))
    if practice or any(len(items) != 1 for items in values.values()):
        parser.error("invalid arguments")
    args = {k: v[0] for k, v in values.items()}
    dest = args.pop("receipt").absolute()
    try:
        result = _pair(manifest, **args)
        verifier._require(dest.suffix == ".json" and dest.parent.resolve(strict=True) == dest.parent,
                          "수령 기록은 실제 디렉터리의 새 .json 파일로 지정하세요.")
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
            f.write((json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii"))
    except (OSError, ValueError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "공개키, 서명 파일과 수령 기록 경로를 확인하세요."
        print(f"기관용 ZIP 확인 실패 · {reason}", file=sys.stderr)
        return 1
    print(f'{result["release"]} 기관용 ZIP 두 개의 서명과 내용 확인 완료 · 운영 배포 승인은 별도입니다.')
    return 0
