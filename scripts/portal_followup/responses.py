"""Bind documentary replies to a release-specific immutable review. No release approval."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature import verify
from scripts.portal_followup.releases import BOARDS, for_number


NAMESPACE = "autograde-component-review-v1@simultech-kr"
RECEIPT = "responses.json"
_SUPPORTED = {item.version: item for item in BOARDS.values()}
# Retain the original .53 constants for consumers of the first review kit.
release = for_number(53).release
REVIEW = for_number(53).review_sha256
SCOPE = for_number(53).scope
LABELS = {"missing": "자료 미접수", "received": "자료 접수", "needs-info": "추가 확인", "reviewed": "자료 검토 완료"}
FLAGS = {"production_approved": False, "redistribution_approved": False, "license_review_complete": False}
require = verify._require


def _encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _read(path, limit):
    with verify._regular(path) as (stream, size):
        require(0 < size <= limit, "파일이 비어 있거나 허용 크기를 넘었습니다.")
        raw = stream.read(size + 1)
        require(len(raw) == size, "읽는 중에 파일이 바뀌었습니다.")
    return raw


def _index(path, pin):
    raw = _read(path, 4 << 20)
    require(sha256(raw).hexdigest() == pin, "별도로 전달받은 검토 목록 지문과 다릅니다.")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=verify._unique)
    # Choose the edition from the independently pinned index, never from a reply.
    spec = _SUPPORTED.get(doc.get("release")) if isinstance(doc, dict) else None
    require(spec is not None and doc.get("review_sha256") == spec.review_sha256
            and all(doc.get(k) is False for k in FLAGS), "해당 판의 출처 검토 목록을 확인하세요.")
    cases = {r["id"]: r for r in doc["cases"]}
    scope = sorted([r["id"], r["sha256"], sorted(r["targets"]), r["update"]] for r in cases.values())
    scope_sha256 = sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
    expected_scope = SCOPE if spec.number == 53 else spec.scope
    require(len(cases) == len(doc["cases"]) == 43 and scope_sha256 == expected_scope,
            "검토 대상 43건과 적용 범위를 확인하세요.")
    for entry in cases.values():
        require(isinstance(entry["title"], str) and 0 < len(entry["title"]) <= 256
                and entry["title"].isprintable(), "항목 이름을 확인하세요.")
    profiles = {p["key"]: p for p in doc["profiles"]}
    keys = {target for r in cases.values() for target in r["targets"]} | {"update"}
    require(profiles.keys() == keys and len(doc["profiles"]) == 7, "설치와 갱신 파일 7개를 확인하세요.")
    for key, row in profiles.items():
        name = spec.release.UPDATE if key == "update" else f"Autograde-Server-{spec.version}-{key.replace('/', '-')}.zip"
        ids = [k for k, r in cases.items() if (r["update"] if key == "update" else key in r["targets"])]
        require(row["file"] == name and row["sha256"] == spec.release.DELIVERIES[name]
                and sorted(row["cases"]) == sorted(ids), "배포 대상과 검토 항목 연결을 확인하세요.")
    return spec.version, cases, profiles


def _document(path):
    with verify._regular(path) as (stream, size):
        require(0 < size <= 128 << 20, "각 회신 파일은 1바이트 이상 128 MiB 이하여야 합니다.")
        return dict(bytes=size, sha256=file_digest(stream, "sha256").hexdigest())


def _batch(directory, fingerprint, items, cases, pin, version):
    require(re.fullmatch(r"SHA256:[a-zA-Z0-9+/]{43}", fingerprint), "담당자 공개키 지문을 확인하세요.")
    require(1 <= len(items) <= len(cases), "검토할 항목을 한 건 이상 선택하세요.")
    documents, decisions = {}, {}
    for identity, state, filename in items:
        require(identity in cases and identity not in decisions, "중복되거나 알 수 없는 검토 항목입니다.")
        require(state in LABELS and state != "missing", "자료 검토 상태를 확인하세요.")
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}", filename)
                and filename.casefold() not in (RECEIPT, RECEIPT + ".sig"), "회신 파일 이름만 지정하세요.")
        if filename not in documents:
            require(filename.casefold() not in {n.casefold() for n in documents}, "대소문자만 다른 파일이 있습니다.")
            documents[filename] = _document(directory / filename)
        decisions[identity] = dict(case_sha256=cases[identity]["sha256"], state=state, document=filename)
    return dict(schema="autograde.document-review.v1", release=version, index_sha256=pin,
                inspector=fingerprint, decisions=decisions, documents=documents, **FLAGS)


def _directory(path, index):
    directory = Path(path).absolute()
    require(directory.is_dir() and directory.resolve(strict=True) == directory
            and not directory.is_relative_to(index.absolute().parent),
            "검토 목록 밖에 별도 회신 폴더를 준비하세요. 연결 경로는 사용할 수 없습니다.")
    return directory


def prepare(index, pin, directory, fingerprint, items):
    version, cases, _ = _index(index, pin)
    directory = _directory(directory, index)
    target = directory / RECEIPT
    require(not os.path.lexists(target) and not os.path.lexists(directory / (RECEIPT + ".sig")),
            "기존 서명이나 회신 기록이 없는 별도 폴더를 사용하세요.")
    payload = _batch(directory, fingerprint, items, cases, pin, version)
    raw = _encode(payload)
    with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "wb") as out:
        out.write(raw)
    return dict(unsigned=True, manifest_sha256=sha256(raw).hexdigest(), items=len(items), **FLAGS)


def status(index, pin, batches):
    version, cases, profiles = _index(index, pin)
    require(len(batches) <= len(cases), "검토 묶음이 너무 많습니다.")
    entries = {}
    for path, public_key, fingerprint in batches:
        directory = _directory(path, index)
        raw = _read(directory / RECEIPT, 128 << 10)
        key = verify._public_key(verify._read(public_key), fingerprint)
        signature = verify._signature(verify._read(directory / (RECEIPT + ".sig")), key, NAMESPACE)
        verify._authenticate(raw, signature, key, NAMESPACE)
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=verify._unique)
        require(doc.get("release") == version and doc["index_sha256"] == pin and doc["inspector"] == fingerprint,
                "회신의 대상 판, 검토 목록 또는 담당자 지문이 다릅니다.")
        items = [(k, v["state"], v["document"]) for k, v in doc["decisions"].items()]
        require(not entries.keys() & doc["decisions"].keys(), "서명 묶음 간에 같은 항목이 있습니다. 중복을 해소하세요.")
        require(raw == _encode(_batch(directory, fingerprint, items, cases, pin, version)),
                "회신 원문 또는 서명한 검토 항목이 다릅니다.")
        for identity, state, file in items:
            entries[identity] = dict(state=state, inspector=fingerprint, manifest_sha256=sha256(raw).hexdigest(),
                                     document_sha256=doc["documents"][file]["sha256"])
    rows = [{"id": k, "title": case["title"], **entries.get(k, {"state": "missing"})} for k, case in cases.items()]
    pending = [r["id"] for r in rows if r["state"] != "reviewed"]
    results = [{"key": k, "file": p["file"], "total": len(p["cases"]),
                "pending": [i for i in p["cases"] if i in pending]} for k, p in profiles.items()]
    return dict(release=version, index_sha256=pin, verified_batches=len(batches), cases=rows,
                pending=pending, profiles=results, **FLAGS)


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="공급자 회신과 해당 배포판 검토 서명 확인")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "status"):
        cli = commands.add_parser(action, allow_abbrev=False)
        cli.add_argument("--index", type=Path, required=True, action="append")
        cli.add_argument("--index-sha256", required=True, action="append")
        if action == "prepare":
            cli.add_argument("--directory", type=Path, required=True, action="append")
            cli.add_argument("--fingerprint", required=True, action="append")
            cli.add_argument("--item", nargs=3, metavar=("ID", "STATE", "FILENAME"), action="append", required=True)
        else:
            cli.add_argument("--batch", nargs=3, metavar=("DIR", "PUBLIC_KEY", "FINGERPRINT"), action="append", default=[])
            cli.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        values = [v for k, v in vars(args).items() if k in {"index", "index_sha256", "directory", "fingerprint"}]
        require(os.name == "posix" and all(len(v) == 1 for v in values), "macOS·Ubuntu에서 각 필수 값을 한 번씩 지정하세요.")
        if args.action == "prepare":
            result = prepare(args.index[0], args.index_sha256[0], args.directory[0], args.fingerprint[0], args.item)
            print(f"미서명 회신 {result['items']}건 · {RECEIPT} SHA-256 {result['manifest_sha256']}")
        else:
            result = status(args.index[0], args.index_sha256[0], args.batch)
            if args.json:
                print(_encode(result).decode(), end="")
                return 0
            print(f"{result['release']} · 검증된 묶음 {len(args.batch)}개 · 검토 필요 {len(result['pending'])} / 43건")
            for profile in result["profiles"]:
                print(f"{profile['key']} · 미완료 {len(profile['pending'])} / {profile['total']}건")
            for row in result["cases"]:
                if row["state"] != "reviewed":
                    print(f"{row['id']} · {row['title']} · {LABELS[row['state']]}")
        print("회신 기록만 확인합니다. 재배포·출시 승인은 별도 절차가 필요합니다.")
    except (KeyError, RecursionError, TypeError, AttributeError, OSError, UnicodeError, json.JSONDecodeError, RuntimeError):
        print("검사 중단 · 파일 경로·권한·JSON 형식을 확인하세요.", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"검사 중단 · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
