"""Offline npm registry signature check for the R10.49.28 supply inventory.

Only npm tarball identity and integrity are signed. The registry's public-key
snapshot is pinned independently of the supplied JSON. A matching signature
under an expired key is only historical evidence, with no trusted signing time.
This is neither publisher identity, license approval, nor an Autograde signature.
Requires Python 3.10+ and cryptography. No network or package execution.
"""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from collections import Counter
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
import stat
from zipfile import ZipFile

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_der_public_key
except ModuleNotFoundError as exc:
    if __name__ == "__main__" and exc.name == "cryptography":
        raise SystemExit("cryptography가 설치된 Python 환경에서 실행하세요. -S 옵션은 사용하지 마세요.") from exc
    raise

RELEASE = "R10.49.28"
REGISTRY = "https://registry.npmjs.org/"
REVIEW = "29377242c240d09e1375ed8c9f25ac2d8d6e331cbd01677755602a2ca804ce7c"
OPERATIONS = "0445f349977e2d9ada6d34d28011320964a439b6e1a6da7ea533a0ff16060768"
WEB = "9908234c88901059223770b62be7b26fcc6997101c464a97ce6b123489722158"
KEYS = "faf23d8753d5bb79df250f10391ac89b63ecf7743e48487a544a99c847f9c8df"
EVIDENCE = "a7663955b9f6177901bb4c6fae42ef57e4fe881212a2c366da44515546d499c3"
SCOPES = {f"{e}/{p}" for e in ("standard", "google") for p in ("macos-arm64", "ubuntu-amd64")}


def _require(value, message):
    if not value:
        raise ValueError(message)


def _sha(data):
    return sha256(data).hexdigest()


def _read(path, digest, limit):
    _require(stat.S_ISREG(path.lstat().st_mode), f"일반 파일이 필요합니다. {path.name}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit and _sha(data) == digest, f"원본 지문이 다릅니다. {path.name}")
    return data


def _encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("ascii")


def _b64(data):
    return b64encode(data).decode("ascii")


def _decode(text):
    _require(type(text) is str, "base64 문자열이 필요합니다.")
    data = b64decode(text, validate=True)
    _require(_b64(data) == text, "base64 표기가 다릅니다.")
    return data


def _keys(keys):
    # Reconstruct the exact original npm endpoint body (field order included).
    fields = ("expires", "keyid", "keytype", "scheme", "key")
    _require(type(keys) is list and len(keys) == 2 and all(
        type(k) is dict and k.keys() == set(fields) for k in keys), "공식 키 목록을 확인하세요.")
    snapshot = {"keys": [{field: key[field] for field in fields} for key in keys]}
    _require(_sha(json.dumps(snapshot, separators=(",", ":")).encode("ascii")) == KEYS,
             "고정한 npm 키 목록 또는 만료 정보와 다릅니다.")
    result = {}
    for key in keys:
        public = load_der_public_key(_decode(key["key"]))
        _require(isinstance(public, ec.EllipticCurvePublicKey) and isinstance(public.curve, ec.SECP256R1),
                 "지원하지 않는 npm 키입니다.")
        ssh = public.public_bytes(Encoding.OpenSSH, PublicFormat.OpenSSH).split()[1]
        fingerprint = _b64(sha256(b64decode(ssh, validate=True)).digest()).rstrip("=")
        _require("SHA256:" + fingerprint == key["keyid"], "npm 키 식별자가 다릅니다.")
        result[key["keyid"]] = (public, "current" if key["expires"] is None else "historical")
    return result


def _status(keys, name, version, integrity, signatures):
    _require(type(signatures) is list and len(signatures) <= 2, "npm 서명 목록을 확인하세요.")
    if not signatures:
        return "unsigned"
    message = f"{name}@{version}:{integrity}".encode("utf-8")
    seen, states = set(), set()
    for pair in signatures:
        _require(type(pair) is dict and pair.keys() == {"keyid", "sig"}
                 and isinstance(pair["keyid"], str) and pair["keyid"] in keys, "알 수 없는 npm 서명 키입니다.")
        signature = _decode(pair["sig"])
        _require(signature not in seen, "중복된 npm 서명입니다.")
        seen.add(signature)
        key, status = keys[pair["keyid"]]
        try:
            key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature as exc:
            raise ValueError(f"npm 서명이 일치하지 않습니다. {name}@{version}") from exc
        states.add(status)
    return "current" if "current" in states else "historical"


def _reference(review_zip):
    with ZipFile(BytesIO(_read(review_zip, REVIEW, 2 << 20))) as bundle:
        pair = json.loads(bundle.read("rows.json"))["pair_sha256"]
        report = json.loads(bundle.read("report.json"))
        cases = json.loads(bundle.read("comparison.json"))["cases"]
        web_zip = bundle.read("supplements/web-notices.zip")
    _require(pair == {f"Autograde-Python-Operations-{RELEASE}.zip": OPERATIONS}
             and _sha(web_zip) == WEB, "운영 ZIP 또는 웹 부록의 지문이 다릅니다.")
    with ZipFile(BytesIO(web_zip)) as bundle:
        web = json.loads(bundle.read("report.json"))
    _require(web["release"] == report["release"] == RELEASE and cases.keys() == web["scopes"].keys() == SCOPES,
             "검토 대상과 설치 환경이 다릅니다.")
    for scope, ref in web["scopes"].items():
        edition = scope.split("/")[0]
        _require(ref["kit_sha256"] == cases[scope]["kit"] == report["kits"][edition]["archive_sha256"]
                 and ref["transfer_sha256"] == cases[scope]["transfer"] == report["transfers"][scope]["sha256"],
                 f"공급 원본 정보가 다릅니다. {scope}")
    rows = [row for row in web["components"] if row["group"] == "npm"]
    main = [r for r in report["components"] if r["group"] == "npm"]
    _require(len(rows) == len(main) == 71 and len({(r["name"], r["version"]) for r in rows}) == len(rows),
             "npm 패키지와 버전 목록을 확인하세요.")
    fields = ("name", "version", "integrity", "origin", "targets", "evidence")
    _require(all(row[k] == ref[k] for row, ref in zip(rows, main, strict=True) for k in fields),
             "상위 명세와 웹 부록의 npm 항목이 다릅니다.")
    return rows, web["scopes"]


def _package(row, signatures, keys):
    name, version, integrity = row["name"], row["version"], row["integrity"]
    return {"name": name, "version": version, "registry_url": REGISTRY + name + "/" + version,
            "tarball": row["source_url"], "integrity": integrity, "sha256": row["evidence"],
            "status": _status(keys, name, version, integrity, signatures), "signatures": signatures}


def _document(rows, keys, signatures):
    trusted = _keys(keys)
    packages = [_package(r, sigs, trusted) for r, sigs in zip(rows, signatures, strict=True)]
    counts = Counter(p["status"] for p in packages)
    summary = dict(packages=len(packages), signatures=sum(len(p["signatures"]) for p in packages),
                   current=counts["current"], historical=counts["historical"], unsigned=counts["unsigned"],
                   scopes=len(SCOPES), license_review_complete=False, production_approved=False)
    return dict(schema="autograde.registry-evidence.v1", release=RELEASE, review_sha256=REVIEW,
                operations_sha256=OPERATIONS, web_notices_sha256=WEB,
                registry_keys_url=REGISTRY + "-/npm/v1/keys", registry_keys_sha256=KEYS,
                keys=keys, packages=packages, summary=summary)


def verify(review_zip: Path, evidence: Path) -> dict:
    """Recalculate all 71 statuses from the fixed inventory and the exact receipt."""
    rows, _ = _reference(review_zip)
    data = _read(evidence, EVIDENCE, 128 << 10)
    receipt = json.loads(data)
    expected = _document(rows, receipt["keys"], [p["signatures"] for p in receipt["packages"]])
    _require(data == _encode(expected), "공급 목록과 npm 서명 근거가 다릅니다.")
    return expected["summary"]


def verify_materials(review_zip: Path, operations: Path, macos: Path, ubuntu: Path) -> int:
    """Optional full check with the four offline transfers. Never unpack to disk."""
    rows, scopes = _reference(review_zip)
    with ZipFile(BytesIO(_read(operations, OPERATIONS, 40 << 20))) as ops:
        for edition in ("standard", "google"):
            archive = ops.read(f"server/{edition}.tar.gz")
            _require(_sha(archive) == scopes[edition + "/macos-arm64"]["kit_sha256"], "서버 지문이 다릅니다.")
    return _compare_transfers(rows, scopes, macos, ubuntu)


def _compare_transfers(rows, scopes, macos, ubuntu):
    """Call only with a reviewed inventory and its pinned transfer hashes."""
    checked = 0
    for scope, ref in scopes.items():
        root = macos if scope.endswith("macos-arm64") else ubuntu
        data = _read(root / (scope + ".zip"), ref["transfer_sha256"], 120 << 20)
        with ZipFile(BytesIO(data)) as bundle:
            found = [n for n in bundle.namelist() if n.startswith("npm/") and n.endswith(".tgz")]
            expected = {f'npm/{r["origin"].removeprefix("node_modules/")}/{r["source_url"].rsplit("/", 1)[1]}': r
                        for r in rows if scope in r["targets"]}
            _require(sorted(found) == sorted(expected) and len(found) == ref["npm"], "npm 공급 목록이 다릅니다.")
            for name, row in expected.items():
                blob = bundle.read(name)
                _require(_sha(blob) == row["evidence"] and "sha512-" + _b64(sha512(blob).digest()) == row["integrity"],
                         f"npm 파일 지문이 다릅니다. {name}")
                checked += 1
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    for name in ("operations", "macos", "ubuntu"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    inputs = (args.operations, args.macos, args.ubuntu)
    if any(inputs) and not all(inputs):
        parser.error("--operations, --macos, --ubuntu 세 경로를 함께 지정하세요.")
    try:
        result = verify(args.review, args.evidence)
        if all(inputs):
            result["verified_tarball_copies"] = verify_materials(args.review, *inputs)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
