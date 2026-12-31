"""Offline, audience-specific receipt for the embedded R10.49.24 handoff."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import NamedTemporaryFile

import verifier


RELEASE = "R10.49.24"
ROLES = {
    f"Autograde-Python-Portable-{RELEASE}.zip": "instructor",
    f"Autograde-Python-Cohort-{RELEASE}.zip": "institution",
    f"Autograde-Compare-{RELEASE}.zip": "institution",
    f"Autograde-Classroom-Readiness-{RELEASE}.zip": "institution",
}
NAMESPACE = "autograde-evaluation-v1@simultech-kr"


def _items(manifest, audience):
    # _select strictly parses the full embedded manifest, including duplicate
    # fields and filenames. Check every role even when receiving only one ZIP.
    for name, role in ROLES.items():
        row = verifier._select(manifest, name, role)
        verifier._require(row["release"] == RELEASE and "chunks" not in row,
                          "같은 판의 수업 배포 목록을 확인하세요.")
    rows = json.loads(manifest)["artifacts"]
    verifier._require(len(rows) == len(ROLES) and audience in ROLES.values(),
                      "교수자용 1개와 전산 담당자용 3개가 등록된 목록이 필요합니다.")
    return [row for row in rows if row["audience"] == audience]


def _contents(directory, expected):
    error = "수령 대상별 ZIP만 새 폴더에 모으세요. 누락되거나 추가된 파일과 링크를 확인하세요."
    before = directory.lstat()
    verifier._require(stat.S_ISDIR(before.st_mode) and directory.resolve(strict=True) == directory, error)
    found = set()
    for entry in directory.iterdir():
        info = entry.lstat()
        verifier._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, error)
        if entry.name != ".DS_Store":
            verifier._require(entry.name in expected, error)
            found.add(entry.name)
    verifier._require(found == expected, error)
    return verifier._stamp(before)


def _verify(manifest, audience, directory, signature, public_key, fingerprint):
    rows = _items(manifest, audience)
    key = verifier._public_key(verifier._read(public_key), fingerprint)
    proof = verifier._read(signature)
    verifier._authenticate(manifest, verifier._signature(proof, key, NAMESPACE), key, NAMESPACE)

    # Keep all payloads open until the final hash is checked. _regular rejects
    # replacement, writes and link changes to any earlier file on exit.
    expected = {row["name"] for row in rows}
    original = _contents(directory, expected)
    with ExitStack() as stack:
        files = [stack.enter_context(verifier._regular(directory / row["name"])) for row in rows]
        for row, (stream, size) in zip(rows, files, strict=True):
            verifier._require(size == row["size"] and file_digest(stream, "sha256").hexdigest() == row["sha256"],
                              f'{row["name"]} 파일의 크기 또는 내용이 다릅니다. 원본을 다시 받으세요.')
    verifier._require(_contents(directory, expected) == original, "검사 중 수령 폴더가 변경되었습니다.")
    return {
        "schema": "autograde.cohort-receipt.v1", "release": RELEASE, "audience": audience,
        "verification_mode": "signature", "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "artifacts": rows, "signer_fingerprint": fingerprint, "manifest_sha256": sha256(manifest).hexdigest(),
        "signature_sha256": sha256(proof).hexdigest(), "signature_verified": True,
        "production_approved": False, "receipt_signed": False,
    }


def _save(dest, directory, result):
    error = "수령 폴더 밖의 실제 경로에 새 .json 파일을 지정하세요."
    verifier._require(dest.suffix == ".json" and dest.parent.resolve(strict=True) == dest.parent
                      and not dest.parent.samefile(directory), error)
    # Publish a complete 0600 receipt in one no-overwrite step. A partial write
    # or disk-full error must not leave a success receipt at the requested path.
    with NamedTemporaryFile(dir=dest.parent) as temporary:
        temporary.write((json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii"))
        temporary.flush()
        os.fsync(temporary.fileno())
        try:
            os.link(temporary.name, dest)
        except FileExistsError:
            raise ValueError(error) from None


def main(manifest, argv=None):
    parser = verifier._Parser(allow_abbrev=False, description=f"{RELEASE} 수령 대상별 ZIP 서명 확인")
    parser.add_argument("--audience", choices=("instructor", "institution"), action="append", required=True)
    for flag, help_text in (
        ("directory", "수령 대상별 ZIP만 들어 있는 폴더"),
        ("signature", "배포 목록의 SSH 서명 파일"),
        ("public-key", "배포자 Ed25519 공개키 파일"),
        ("fingerprint", "다른 경로로 확인한 SHA256 공개키 지문"),
        ("receipt", "ZIP 폴더 밖에 만들 새 .json 파일"),
    ):
        parser.add_argument("--" + flag, type=str if flag == "fingerprint" else Path, required=True,
                            action="append", help=help_text)
    values = vars(parser.parse_args(argv))
    if any(len(entries) != 1 for entries in values.values()):
        parser.error("duplicate option")
    args = {key: entries[0] for key, entries in values.items()}
    try:
        verifier._require(os.name == "posix", "Ubuntu 또는 macOS에서 실행하세요.")
        dest = args.pop("receipt").absolute()
        args["directory"] = args["directory"].absolute()
        result = _verify(manifest, **args)
        _save(dest, args["directory"], result)
    except (OSError, ValueError, RuntimeError) as exc:
        reason = str(exc) if type(exc) is ValueError else "입력 파일, 수령 기록 저장 위치와 권한을 확인하세요."
        print(f"수령 확인 실패 · {reason}", file=sys.stderr)
        return 1
    role = "교수자" if result["audience"] == "instructor" else "전산 담당자"
    print(f'{RELEASE} {role}용 ZIP {len(result["artifacts"])}개 서명과 내용 확인 완료 · 수령 기록 저장')
    print("수령 기록은 서명되지 않았습니다. 기관 운영 승인은 별도입니다.")
    return 0
